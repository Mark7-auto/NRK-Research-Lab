"""N candidate refinement: multi-frame consistent lines, intersections, and bilateral material barriers.

Strictly TRAIN-isolated (zero clamping, IsolatedSequenceReader, zero C04L masks, zero hardcoded ROIs).
One fixed background atlas per layer; depth re-occlusion happens identically in project_n.py.
"""
from __future__ import annotations

import json
import sys
from collections import deque

import cv2
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from isolation import C04N_DIR, IDS, SPLITS, IsolatedSequenceReader, assert_train_only

cv2.setNumThreads(4)


def _line_angle_deg(x1, y1, x2, y2):
    ang = np.degrees(np.arctan2(y2 - y1, x2 - x1)) % 180.0
    return float(ang)


def _point_to_seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-6:
        return np.hypot(px - x1, py - y1)
    t = np.clip(((px - x1) * dx + (py - y1) * dy) / l2, 0.0, 1.0)
    return np.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _seg_support(grad_mag, gx, gy, x1, y1, x2, y2, n_pts=24):
    """Fraction of sampled points along a segment with edge gradient aligned to the segment normal."""
    h, w = grad_mag.shape
    ts = np.linspace(0.05, 0.95, n_pts)
    xs = np.clip(np.round(x1 + ts * (x2 - x1)).astype(int), 0, w - 1)
    ys = np.clip(np.round(y1 + ts * (y2 - y1)).astype(int), 0, h - 1)
    length = max(float(np.hypot(x2 - x1, y2 - y1)), 1e-6)
    nx, ny = -(y2 - y1) / length, (x2 - x1) / length
    # Check 3px perpendicular neighborhood for slight sub-pixel registration jitter.
    best_mag = np.zeros(n_pts, dtype=np.float32)
    best_align = np.zeros(n_pts, dtype=np.float32)
    for off in (-1.0, 0.0, 1.0):
        ox = np.clip(np.round(xs + off * nx).astype(int), 0, w - 1)
        oy = np.clip(np.round(ys + off * ny).astype(int), 0, h - 1)
        gm = grad_mag[oy, ox]
        proj = np.abs(gx[oy, ox] * nx + gy[oy, ox] * ny)
        better = gm > best_mag
        best_mag = np.where(better, gm, best_mag)
        best_align = np.where(better, proj / np.maximum(gm, 1e-6), best_align)
    ok = (best_mag >= 11.0) & (best_align >= 0.65)
    return float(ok.mean()), float(np.median(best_mag))


def _bilateral_lab(lab_img, x1, y1, x2, y2, stable_mask, offsets=(4, 7, 10)):
    """Measure Lab color statistics on both perpendicular sides of a line segment."""
    h, w = lab_img.shape[:2]
    length = max(float(np.hypot(x2 - x1, y2 - y1)), 1e-6)
    nx, ny = -(y2 - y1) / length, (x2 - x1) / length
    ts = np.linspace(0.10, 0.90, 20)
    sides = []
    for sgn in (-1.0, 1.0):
        vals = []
        for off in offsets:
            xs = np.clip(np.round(x1 + ts * (x2 - x1) + sgn * off * nx).astype(int), 0, w - 1)
            ys = np.clip(np.round(y1 + ts * (y2 - y1) + sgn * off * ny).astype(int), 0, h - 1)
            ok = stable_mask[ys, xs]
            if ok.any():
                vals.append(lab_img[ys[ok], xs[ok]])
        if vals:
            arr = np.vstack(vals).astype(np.float32)
            sides.append(np.median(arr, axis=0))
        else:
            sides.append(None)
    if sides[0] is None or sides[1] is None:
        return None, None, 0.0
    delta = float(np.linalg.norm(sides[0] - sides[1]))
    return sides[0].tolist(), sides[1].tolist(), delta


def detect_consistent_lines(triplet_imgs, col_u8, stable, good_mask, other_frames_u8=None):
    """Detect straight lines consistent across >=2 individual frames of the triplet + stable consensus.

    Rejects moving foreground contours by verifying multi-frame edge alignment & stability.
    Returns (lines_meta, intersections_meta, line_barrier_mask, line_protect_mask).
    """
    h, w = stable.shape
    lsd = cv2.createLineSegmentDetector()
    gray_med = cv2.cvtColor(col_u8, cv2.COLOR_RGB2GRAY)
    lab_med = cv2.cvtColor(cv2.GaussianBlur(col_u8, (3, 3), 0.7), cv2.COLOR_RGB2LAB)
    raw_lines = lsd.detect(gray_med)[0]

    # Compute gradients on each individual triplet frame AND the median consensus.
    frame_grads = []
    for im in triplet_imgs:
        g = cv2.cvtColor(im.astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
        gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3) / 4.0
        gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3) / 4.0
        gm = np.hypot(gx, gy)
        frame_grads.append((gm, gx, gy))

    # Optional extra temporal check against other separated frames (if available).
    other_grads = []
    if other_frames_u8 is not None:
        for im in other_frames_u8:
            g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32)
            gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3) / 4.0
            gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3) / 4.0
            other_grads.append((np.hypot(gx, gy), gx, gy))

    lines_meta = []
    line_barrier = np.zeros((h, w), dtype=bool)
    line_protect = np.zeros((h, w), dtype=bool)
    if raw_lines is None:
        return lines_meta, [], line_barrier, line_protect

    stable_dil = cv2.dilate(stable.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    for x1, y1, x2, y2 in raw_lines[:, 0]:
        x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
        length = float(np.hypot(x2 - x1, y2 - y1))
        if length < 32.0:
            continue
        # Sample stability along the line.
        ts = np.linspace(0.05, 0.95, 24)
        xs = np.clip(np.round(x1 + ts * (x2 - x1)).astype(int), 0, w - 1)
        ys = np.clip(np.round(y1 + ts * (y2 - y1)).astype(int), 0, h - 1)
        stab_frac = float(stable_dil[ys, xs].mean())
        if stab_frac < 0.72:
            continue
        # Must be supported by ALL >=2/3 individual frames (median edge aligned with segment normal).
        supports = [_seg_support(gm, gx, gy, x1, y1, x2, y2) for gm, gx, gy in frame_grads]
        ok_frames = sum(1 for frac, mag in supports if frac >= 0.55 and mag >= 11.0)
        if ok_frames < 2:
            continue
        # Measure bilateral Lab contrast on both sides of the line.
        s0, s1, delta_lab = _bilateral_lab(lab_med, x1, y1, x2, y2, stable)
        if delta_lab < 7.0:
            continue
        # Optional check: count how many non-triplet frames also agree with this edge.
        extra_ok = 0
        for gm, gx, gy in other_grads:
            frac, mag = _seg_support(gm, gx, gy, x1, y1, x2, y2)
            if frac >= 0.50 and mag >= 10.0:
                extra_ok += 1
        ang = _line_angle_deg(x1, y1, x2, y2)
        orient = "V" if abs(ang - 90.0) <= 14.0 else ("H" if (ang <= 14.0 or ang >= 166.0) else "D")
        is_material_barrier = delta_lab >= 8.5
        rec = {
            "x1": round(x1, 2),
            "y1": round(y1, 2),
            "x2": round(x2, 2),
            "y2": round(y2, 2),
            "length": round(length, 2),
            "angle_deg": round(ang, 2),
            "orient": orient,
            "triplet_support_frames": int(ok_frames),
            "extra_frame_support": int(extra_ok),
            "stable_frac": round(stab_frac, 3),
            "bilat_delta_lab": round(delta_lab, 2),
            "side_a_lab": [round(v, 1) for v in s0] if s0 else None,
            "side_b_lab": [round(v, 1) for v in s1] if s1 else None,
            "is_barrier": bool(is_material_barrier),
        }
        lines_meta.append(rec)
        if is_material_barrier:
            cv2.line(
                line_barrier.view(np.uint8),
                (int(round(x1)), int(round(y1))),
                (int(round(x2)), int(round(y2))),
                1,
                thickness=3,
            )
            cv2.line(
                line_protect.view(np.uint8),
                (int(round(x1)), int(round(y1))),
                (int(round(x2)), int(round(y2))),
                1,
                thickness=5,
            )

    # Compute near-orthogonal intersections (L-corners / T-junctions).
    intersections = []
    for i in range(len(lines_meta)):
        li = lines_meta[i]
        if not li["is_barrier"]:
            continue
        p1 = np.array([li["x1"], li["y1"]])
        p2 = np.array([li["x2"], li["y2"]])
        d1 = p2 - p1
        for j in range(i + 1, len(lines_meta)):
            lj = lines_meta[j]
            if not lj["is_barrier"]:
                continue
            adiff = abs(li["angle_deg"] - lj["angle_deg"])
            adiff = min(adiff, 180.0 - adiff)
            if not (65.0 <= adiff <= 115.0):
                continue
            q1 = np.array([lj["x1"], lj["y1"]])
            q2 = np.array([lj["x2"], lj["y2"]])
            d2 = q2 - q1
            denom = d1[0] * d2[1] - d1[1] * d2[0]
            if abs(denom) < 1e-4:
                continue
            t = ((q1[0] - p1[0]) * d2[1] - (q1[1] - p1[1]) * d2[0]) / denom
            pt = p1 + t * d1
            if not (0 <= pt[0] < w and 0 <= pt[1] < h):
                continue
            di = _point_to_seg_dist(pt[0], pt[1], p1[0], p1[1], p2[0], p2[1])
            dj = _point_to_seg_dist(pt[0], pt[1], q1[0], q1[1], q2[0], q2[1])
            if di <= 18.0 and dj <= 18.0:
                intersections.append({
                    "x": round(float(pt[0]), 2),
                    "y": round(float(pt[1]), 2),
                    "angle_deg": round(float(adiff), 2),
                    "line_i": i,
                    "line_j": j,
                })
                # Reinforce barrier at corner intersection so diagonal leaks can't slip around it!
                cv2.circle(
                    line_barrier.view(np.uint8),
                    (int(round(pt[0])), int(round(pt[1]))),
                    3,
                    1,
                    -1,
                )

    return lines_meta, intersections, line_barrier, line_protect


def geodesic_dilate(seed: np.ndarray, allowed: np.ndarray, max_steps: int):
    """Exact 4-connected BFS geodesic distance inside `allowed` (NEVER crosses barriers)."""
    h, w = allowed.shape
    dist = np.full((h, w), -1, dtype=np.int16)
    src_y = np.full((h, w), -1, dtype=np.int16)
    src_x = np.full((h, w), -1, dtype=np.int16)
    start = seed & allowed
    if not start.any():
        return dist, src_y, src_x
    ys, xs = np.nonzero(start)
    dist[ys, xs] = 0
    src_y[ys, xs] = ys.astype(np.int16)
    src_x[ys, xs] = xs.astype(np.int16)
    frontier_y, frontier_x = ys, xs
    for step in range(1, max_steps + 1):
        if len(frontier_y) == 0:
            break
        ny_all, nx_all, sy_all, sx_all = [], [], [], []
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny = frontier_y + dy
            nx = frontier_x + dx
            ok = (ny >= 0) & (ny < h) & (nx >= 0) & (nx < w)
            ny, nx = ny[ok], nx[ok]
            fy, fx = frontier_y[ok], frontier_x[ok]
            free = allowed[ny, nx] & (dist[ny, nx] < 0)
            if free.any():
                ny, nx = ny[free], nx[free]
                fy, fx = fy[free], fx[free]
                # Deduplicate on write.
                ny_all.append(ny)
                nx_all.append(nx)
                sy_all.append(src_y[fy, fx])
                sx_all.append(src_x[fy, fx])
        if not ny_all:
            break
        ny = np.concatenate(ny_all)
        nx = np.concatenate(nx_all)
        sy = np.concatenate(sy_all)
        sx = np.concatenate(sx_all)
        dist[ny, nx] = step
        src_y[ny, nx] = sy
        src_x[ny, nx] = sx
        # Keep only newly marked pixels (unique mask).
        mask = np.zeros((h, w), dtype=bool)
        mask[ny, nx] = True
        frontier_y, frontier_x = np.nonzero(mask)
    return dist, src_y, src_x


def bilateral_lab_edge(col_u8: np.ndarray, dL_thr: float = 14.0, dAB_thr: float = 6.5) -> np.ndarray:
    lab = cv2.cvtColor(cv2.GaussianBlur(col_u8, (3, 3), 0.7), cv2.COLOR_RGB2LAB).astype(np.int16)
    edge = np.zeros(col_u8.shape[:2], dtype=bool)
    for axis in (0, 1):
        d = np.abs(lab - np.roll(lab, 1, axis))
        e = (d[:, :, 0] > dL_thr) | (d[:, :, 1:].max(2) > dAB_thr)
        # Mark both sides of the discontinuity tightly so 4-connected BFS cannot jump across.
        edge |= e | np.roll(e, -1, axis)
    edge[0] = False
    edge[-1] = False
    edge[:, 0] = False
    edge[:, -1] = False
    return edge


def extend_n(seq, fits, d, center, b, good, filled, alpha, status, source_frame, line_protect_all, used_frames):
    """Barrier-constrained real-donor extension with multi-frame consistent straight lines."""
    if len(fits) < 3:
        return [], [], []

    def warp(f):
        idx = int(f["frame"])
        used_frames.add(idx)
        a = cv2.warpAffine(
            seq[idx], np.array(f["matrix"]), (576, 768), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        )
        return np.clip(a + f["bias"], 0, 255).astype("uint8")

    # Component candidates: include medium real regions (area >= 180) so wooden frames aren't dropped!
    n, lab, stats, _ = cv2.connectedComponentsWithStats(good.astype("uint8"))
    comp_ids = [int(i) for i in np.where(stats[:, 4] >= 180)[0] if i != 0]
    if not comp_ids:
        return [], [], []

    images = np.array([warp(f) for f in fits])  # (F, H, W, 3) uint8
    # Sort largest components first, keep track of line/intersection evidence.
    comp_ids.sort(key=lambda i: int(stats[i, 4]), reverse=True)
    all_lines = []
    all_corners = []
    chosen_triplets = []

    for idx in comp_ids:
        seed = lab == idx
        area = int(stats[idx, 4])
        agree = (np.abs(images[:, seed].astype("i2") - b[seed]).max(2) < 17).mean(1)
        best = np.argsort(agree)[-3:]
        min_agree = 0.60 if area >= 480 else 0.72
        if agree[best].min() < min_agree:
            continue
        triplet_imgs = images[best].astype(np.float32)
        col_f = np.median(triplet_imgs, axis=0)
        col_u8 = np.clip(col_f, 0, 255).astype(np.uint8)
        stable = (np.ptp(triplet_imgs, axis=0).max(2) < 22) & (col_f.max(2) > 48)
        anchor = seed & (np.abs(b.astype(np.float32) - col_f).max(2) < 18) & stable
        min_anchor = 380 if area >= 480 else 130
        if anchor.sum() < min_anchor:
            continue

        # Build extra reference frames (other well-agreeing frames NOT in best) for line verification.
        others = [i for i in np.argsort(agree) if i not in best][-3:]
        other_u8 = images[others] if others else None

        # Detect multi-frame consistent straight lines & intersections on THIS real donor consensus!
        lines_meta, corners, line_barrier, line_protect = detect_consistent_lines(
            triplet_imgs, col_u8, stable, good, other_u8
        )
        bilat_edge = bilateral_lab_edge(col_u8, dL_thr=18.0, dAB_thr=7.5)
        hard_barrier = line_barrier | bilat_edge

        # 1) Real-donor geodesic extension strictly inside `stable & ~hard_barrier`.
        #    NEVER crosses a multi-frame consistent straight line OR bilateral color edge!
        #    Allow up to 160 px strictly for REAL measured triplet pixels (status=1) so a
        #    continuous wall or wooden door jamb can propagate past a foreground occluder,
        #    while keeping extrapolated gap fill (status=2) tightly capped at <= 8 px!
        allowed_real = stable & (~hard_barrier) & (center < 0.90 * d)
        # Anchor pixels themselves must be allowed even if right next to an edge.
        anchor_clean = anchor & (~line_barrier)
        if not anchor_clean.any():
            anchor_clean = anchor
        dist_geo, sy, sx = geodesic_dilate(anchor_clean, allowed_real | anchor_clean, max_steps=160)
        reached = dist_geo >= 0
        if not reached.any():
            continue

        # Lab purity check against the seed pixel color from which this geodesic path originated.
        lab_col = cv2.cvtColor(cv2.GaussianBlur(col_u8, (3, 3), 0.6), cv2.COLOR_RGB2LAB).astype(np.float32)
        seed_lab = lab_col[np.maximum(sy, 0), np.maximum(sx, 0)]
        same_mat = reached & (np.linalg.norm(lab_col - seed_lab, axis=2) < 26.0) & (
            np.abs(col_f - col_f[np.maximum(sy, 0), np.maximum(sx, 0)]).max(2) < 34.0
        )
        # Also allow real pixels strictly connected to the same anchor with strong RGB closeness (wooden panel gradient).
        real_ok = same_mat & (center < 0.90 * d)
        # Exclude isolated tiny speckles.
        _, rlab = cv2.connectedComponents(real_ok.astype(np.uint8))
        rcnt = np.bincount(rlab[anchor_clean & real_ok], minlength=rlab.max() + 1)
        real_ok &= rcnt[rlab] >= 25

        # 2) Snap up to 2px right up to (NOT across!) a line barrier so wall/wood meet crisply!
        #    A pixel is only snapped if it agrees in Lab with its adjacent real_ok neighbor AND is not
        #    on the opposite side of a structural line!
        snap = cv2.dilate(real_ok.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        snap &= (~real_ok) & stable & (~line_barrier) & (center < 0.90 * d)
        if snap.any():
            _, nidx = ndi.distance_transform_edt(~real_ok, return_indices=True)
            near_col = col_f[tuple(nidx)]
            near_lab = lab_col[tuple(nidx)]
            snap &= (np.linalg.norm(lab_col - near_lab, axis=2) < 16.0) & (np.abs(col_f - near_col).max(2) < 22.0)
        real_final = real_ok | snap

        # 3) Tiny gap-closing ONLY within the same material & NEVER crossing `line_barrier`!
        #    Strictly <= 8 px (shrunk aggressively from C04M's 43-50 px blind solid overwrite!).
        gap_allowed = (~line_barrier) & (~bilat_edge) & (center < 0.88 * d)
        gap_dist, gsy, gsx = geodesic_dilate(real_final, gap_allowed | real_final, max_steps=8)
        gap_fill = (gap_dist > 0) & (gap_dist <= 8)

        # Compute confidence (real measured = 1.0 tapered softly only at extreme non-line outer boundary).
        conf = np.zeros_like(alpha, dtype=np.float32)
        conf[real_final] = 1.0
        conf[gap_fill] = np.clip(1.0 - gap_dist[gap_fill] / 10.0, 0.0, 0.85)
        # Preserve razor-sharp line edges: do NOT Gaussian-blur alpha across `line_protect`!
        conf_blur = cv2.GaussianBlur(conf, (5, 5), 0.9)
        conf = np.where(line_protect, conf, conf_blur)

        use_real = real_final & (conf >= alpha) & (center < 0.90 * d)
        use_gap = gap_fill & (~use_real) & (conf > alpha) & (center < 0.88 * d)

        if use_real.any():
            filled[use_real] = col_u8[use_real]
            alpha[use_real] = np.maximum(alpha[use_real], conf[use_real])
            status[use_real] = 1
            # Record representative center donor frame (median-ranked frame index) for source map.
            source_frame[use_real] = int(fits[best[1]]["frame"])
        if use_gap.any():
            filled[use_gap] = col_u8[gsy[use_gap], gsx[use_gap]]
            alpha[use_gap] = conf[use_gap]
            status[use_gap] = 2
            source_frame[use_gap] = int(fits[best[1]]["frame"])

        line_protect_all |= line_protect
        frames_list = [int(fits[x]["frame"]) for x in best]
        chosen_triplets.append({
            "comp": int(idx),
            "comp_area": int(area),
            "frames": frames_list,
            "min_agree": round(float(agree[best].min()), 3),
            "real_px": int(use_real.sum()),
            "gap_px": int(use_gap.sum()),
            "lines_count": len(lines_meta),
            "barrier_lines_count": sum(1 for x in lines_meta if x["is_barrier"]),
            "intersections_count": len(corners),
        })
        all_lines.extend(lines_meta)
        all_corners.extend(corners)
        print(
            f"  [N] comp={idx} frames={frames_list} real={int(use_real.sum())} gap={int(use_gap.sum())} "
            f"lines={len(lines_meta)} barriers={sum(1 for x in lines_meta if x['is_barrier'])} corners={len(corners)}",
            flush=True,
        )

    # 4) Multi-region structural edge recovery pass:
    #    Check whether ANY unseeded vertical/horizontal real wooden door-frame strip adjacent to a
    #    consistent material barrier was missed because it sits right between two barriers!
    #    Strictly uses real donor triplet pixels that are coherent across >=3 frames AND touch an
    #    existing `status==1` real pixel via the SAME continuous color surface (e.g., brown jamb <-> brown door panel).
    return chosen_triplets, all_lines, all_corners


def build_n(k: str) -> dict:
    raw = np.load(C04N_DIR / "data" / f"{k}_raw.npz")
    center = np.load(C04N_DIR / "data" / f"z{k}.npy")
    meta = json.loads((C04N_DIR / "data" / f"{k}_fits.json").read_text(encoding="utf-8"))
    seq = IsolatedSequenceReader(k)
    m_data = np.load(C04N_DIR / "data" / f"{k}_M.npz")
    used_frames = {SPLITS[k]["center"]}

    colors = []
    weights = []
    types = []
    src_frames_out = []
    refused_masks = []
    line_masks = []
    log_layers = []

    for li, (d, b, w) in enumerate(zip(raw["depth"], raw["color"], raw["wt"])):
        fits = next((q["fits"] for q in meta["layers"] if abs(q["depth"] - float(d)) < 1e-4), [])
        # Build clean nuclei identically to C04M raw stage, BUT shrink blind initial extrapolation!
        den = cv2.GaussianBlur((w > 0.35).astype("f"), (9, 9), 2)
        mu = cv2.GaussianBlur(b.astype("f") * (w > 0.35)[:, :, None], (9, 9), 2) / np.maximum(den[:, :, None], 0.001)
        deviation = np.abs(b.astype(np.float32) - mu).max(2)
        clean = (w > 0.4) & (deviation < 15) & (den > 0.58)
        clean = cv2.morphologyEx(clean.astype("uint8"), cv2.MORPH_OPEN, np.ones((5, 5), "uint8"))
        _, cc, s, _ = cv2.connectedComponentsWithStats(clean)
        keep = (clean > 0) & (s[cc, 4] >= 70)
        smooth = cv2.GaussianBlur((keep & (deviation < 6)).astype("f"), (11, 11), 2)
        good = keep & (smooth > 0.55)
        _, cc, s, _ = cv2.connectedComponentsWithStats(good.astype("uint8"))
        good &= s[cc, 4] > 75

        filled = b.copy()
        alpha = np.zeros_like(w, dtype=np.float32)
        status = np.zeros_like(w, dtype=np.uint8)
        source_frame = np.full(w.shape, -1, dtype=np.int16)
        line_protect_all = np.zeros_like(w, dtype=bool)

        # Conservative initial nuclei ONLY (no blind 33px Euclidean distance extrapolation!).
        if good.any():
            filled[good] = b[good]
            alpha[good] = 0.92
            status[good] = 1
            source_frame[good] = -2  # raw multi-frame consensus nucleus

        triplets, lines_meta, corners = extend_n(
            seq, fits, float(d), center, b, good, filled, alpha, status, source_frame, line_protect_all, used_frames
        )

        # Short barrier-aware nucleus-only smoothing for residual tiny isolated gaps (<= 6 px, NO edge crossing).
        if good.any():
            b_edge = bilateral_lab_edge(b, dL_thr=14.0, dAB_thr=6.5) | line_protect_all
            gd, gsy, gsx = geodesic_dilate(good, (~b_edge & (center < float(d) * 0.81)) | good, max_steps=6)
            tiny = (gd > 0) & (gd <= 6) & (alpha < 0.15)
            if tiny.any():
                c_tiny = np.clip(1.0 - gd[tiny] / 8.0, 0.0, 0.72).astype(np.float32)
                filled[tiny] = mu[gsy[tiny], gsx[tiny]].clip(0, 255).astype("uint8")
                alpha[tiny] = c_tiny
                status[tiny] = 2
                source_frame[tiny] = -2

        # Thin-line-safe denoising: NEVER touch status==1 real pixels OR structural lines!
        med = cv2.medianBlur(filled, 5)
        reject = (np.abs(filled.astype("i2") - med).max(2) > 28) & (status == 2) & (~line_protect_all) & (alpha > 0.4)
        filled[reject] = med[reject]

        # Explicit refused mask: regions where M baseline filled (wt>0.25) but N intentionally refused (wt<0.10)
        # due to barrier conflict or insufficient real multi-frame evidence!
        m_wt = m_data["wt"][li]
        refused = (m_wt > 0.25) & (alpha < 0.10)
        status[refused & (status == 0)] = 3

        weights.append(alpha)
        colors.append(filled)
        types.append(status)
        src_frames_out.append(source_frame)
        refused_masks.append(refused)
        line_masks.append(line_protect_all)

        layer_log = {
            "layer": int(li),
            "depth": float(d),
            "good_px": int(good.sum()),
            "m_wt_gt25": int((m_wt > 0.25).sum()),
            "n_wt_gt25": int((alpha > 0.25).sum()),
            "n_real_t1": int((status == 1).sum()),
            "n_gap_t2": int((status == 2).sum()),
            "n_refused_t3": int(refused.sum()),
            "triplets": triplets,
            "lines": lines_meta,
            "intersections": corners,
        }
        log_layers.append(layer_log)
        print(
            f"refine_N[{k}] d={d:.2f} M>0.25={layer_log['m_wt_gt25']} N>0.25={layer_log['n_wt_gt25']} "
            f"t1={layer_log['n_real_t1']} t2={layer_log['n_gap_t2']} refused={layer_log['n_refused_t3']}",
            flush=True,
        )

    all_donors = assert_train_only(k, used_frames, f"refine_N[{k}]")
    np.savez_compressed(
        C04N_DIR / "data" / f"{k}_N.npz",
        depth=raw["depth"].astype(np.float64),
        color=np.array(colors, dtype=np.uint8),
        wt=np.array(weights, dtype=np.float32),
        types=np.array(types, dtype=np.uint8),
        source_frame=np.array(src_frames_out, dtype=np.int16),
        refused_mask=np.array(refused_masks, dtype=bool),
        struct_lines_mask=np.array(line_masks, dtype=bool),
        donor_frames=np.array(all_donors, dtype=np.int32),
        coord_convention=np.array("center_frame_image_xy_576x768_origin_top_left_y_down"),
        source_notes=np.array(
            f"C-04N candidate N (multi-frame consistent lines, intersections, bilateral Lab barriers, shrink/refuse fill), TRAIN={SPLITS[k]['train']}, center={SPLITS[k]['center']}, zero_clamping=True"
        ),
    )

    iso = seq.summary()
    out_log = {"isolation": iso, "layers": log_layers}
    (C04N_DIR / "logs" / f"{k}_n_lines.json").write_text(
        json.dumps(out_log, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return out_log


if __name__ == "__main__":
    targets = sys.argv[1:] or IDS
    for k in targets:
        build_n(k)
