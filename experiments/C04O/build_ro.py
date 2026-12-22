"""Build Real-Donor-Plus (R) and Joint Real-Texture + Geometric-Structure (O) atlases for C-04O.

Strict guarantees:
  - Starts from isolated C-04N (N) and strictly TRAIN-only dense step-2 frames (zero clamping).
  - Never uses sample-specific coordinates, C04L manual masks, or per-frame re-drawing.
  - Restricts recovery strictly to true foreground-occluded background zones (`dil(fg_strict, 8)`),
    eliminating false drift/smearing in single-depth-slope scenes (e.g. 14/17/10).
  - Strictly distinguishes types: 0=unsupported, 1=real measured TRAIN donor, 2=structure-consistent inference/smoothing, 3=refused.
  - Outputs data/{id}_R.npz, data/{id}_O.npz, and data/donor_manifest.json (strict AG02E schema).
"""
from __future__ import annotations

import json
import sys

import cv2
import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from isolation_o import (
    C04N_DIR,
    C04O_DIR,
    IDS,
    SPLITS,
    IsolatedSequenceReader,
    assert_train_only,
    filter_train_candidates,
    sha256_file,
)
from probe_local_align import local_refine_warp

cv2.setNumThreads(4)


def dil(m: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return m.astype(bool)
    return cv2.dilate(m.astype(np.uint8), np.ones((2 * r + 1, 2 * r + 1), np.uint8)) > 0


def erode(m: np.ndarray, r: int) -> np.ndarray:
    return ~dil(~m, r)


def components(m: np.ndarray, min_area: int) -> np.ndarray:
    _, lab, s, _ = cv2.connectedComponentsWithStats(m.astype("uint8"))
    return m & (s[:, 4][lab] >= min_area)


def compatible_bg(ref: np.ndarray, bg: np.ndarray, candidate: np.ndarray, query: np.ndarray, bound: float = 1.05) -> np.ndarray:
    def vectors(im, m):
        lab = cv2.cvtColor(cv2.GaussianBlur(im, (3, 3), 0.85), cv2.COLOR_RGB2LAB)
        u, v = np.where(m)
        return np.column_stack([u / 52.0, v / 62.0, lab[m] / [16.0, 7.0, 7.0]])

    if not query.any() or not bg.any():
        return np.zeros_like(query, dtype=bool)
    near = cKDTree(vectors(ref, bg))
    dist, _ = near.query(vectors(candidate, query), distance_upper_bound=bound)
    ok = np.zeros_like(query, dtype=bool)
    ok[query] = np.isfinite(dist)
    return ok


def bilateral_lab_edge(col_u8: np.ndarray, dL_thr: float = 16.0, dAB_thr: float = 7.0) -> np.ndarray:
    lab = cv2.cvtColor(cv2.GaussianBlur(col_u8, (3, 3), 0.7), cv2.COLOR_RGB2LAB).astype(np.int16)
    edge = np.zeros(col_u8.shape[:2], dtype=bool)
    for axis in (0, 1):
        d = np.abs(lab - np.roll(lab, 1, axis))
        e = (d[:, :, 0] > dL_thr) | (d[:, :, 1:].max(2) > dAB_thr)
        edge |= e | np.roll(e, -1, axis)
    edge[0] = edge[-1] = edge[:, 0] = edge[:, -1] = False
    return edge


def geodesic_dilate(seed: np.ndarray, allowed: np.ndarray, max_steps: int):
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
    fy, fx = ys, xs
    for step in range(1, max_steps + 1):
        if len(fy) == 0:
            break
        ny_l, nx_l, sy_l, sx_l = [], [], [], []
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny, nx = fy + dy, fx + dx
            ok = (ny >= 0) & (ny < h) & (nx >= 0) & (nx < w)
            ny, nx, py, px = ny[ok], nx[ok], fy[ok], fx[ok]
            free = allowed[ny, nx] & (dist[ny, nx] < 0)
            if free.any():
                ny_l.append(ny[free])
                nx_l.append(nx[free])
                sy_l.append(src_y[py[free], px[free]])
                sx_l.append(src_x[py[free], px[free]])
        if not ny_l:
            break
        ny = np.concatenate(ny_l)
        nx = np.concatenate(nx_l)
        dist[ny, nx] = step
        src_y[ny, nx] = np.concatenate(sy_l)
        src_x[ny, nx] = np.concatenate(sx_l)
        mask = np.zeros((h, w), dtype=bool)
        mask[ny, nx] = True
        fy, fx = np.nonzero(mask)
    return dist, src_y, src_x


def _seg_support(gm, gx, gy, x1, y1, x2, y2, n_pts=20):
    h, w = gm.shape
    ts = np.linspace(0.05, 0.95, n_pts)
    xs = np.clip(np.round(x1 + ts * (x2 - x1)).astype(int), 0, w - 1)
    ys = np.clip(np.round(y1 + ts * (y2 - y1)).astype(int), 0, h - 1)
    length = max(float(np.hypot(x2 - x1, y2 - y1)), 1e-6)
    nx, ny = -(y2 - y1) / length, (x2 - x1) / length
    best_mag = np.zeros(n_pts, dtype=np.float32)
    best_align = np.zeros(n_pts, dtype=np.float32)
    for off in (-1.0, 0.0, 1.0):
        ox = np.clip(np.round(xs + off * nx).astype(int), 0, w - 1)
        oy = np.clip(np.round(ys + off * ny).astype(int), 0, h - 1)
        g = gm[oy, ox]
        proj = np.abs(gx[oy, ox] * nx + gy[oy, ox] * ny)
        better = g > best_mag
        best_mag = np.where(better, g, best_mag)
        best_align = np.where(better, proj / np.maximum(g, 1e-6), best_align)
    return float(((best_mag >= 10.5) & (best_align >= 0.62)).mean()), float(np.median(best_mag))


def _bilateral_lab(lab_img, x1, y1, x2, y2, stable_mask, offsets=(4, 7, 10)):
    h, w = lab_img.shape[:2]
    length = max(float(np.hypot(x2 - x1, y2 - y1)), 1e-6)
    nx, ny = -(y2 - y1) / length, (x2 - x1) / length
    ts = np.linspace(0.10, 0.90, 18)
    sides = []
    for sgn in (-1.0, 1.0):
        vals = []
        for off in offsets:
            xs = np.clip(np.round(x1 + ts * (x2 - x1) + sgn * off * nx).astype(int), 0, w - 1)
            ys = np.clip(np.round(y1 + ts * (y2 - y1) + sgn * off * ny).astype(int), 0, h - 1)
            ok = stable_mask[ys, xs]
            if ok.any():
                vals.append(lab_img[ys[ok], xs[ok]])
        sides.append(np.median(np.vstack(vals).astype(np.float32), axis=0) if vals else None)
    if sides[0] is None or sides[1] is None:
        return None, None, 0.0
    return sides[0], sides[1], float(np.linalg.norm(sides[0] - sides[1]))


def detect_clean_bg_lines(imgs_u8, col_u8, stable, center_bg_anchor: np.ndarray, extra_ref_grads=None, min_len=28.0):
    """Detect straight structural lines strictly grounded in static same-layer background (never moving FG contours)."""
    h, w = stable.shape
    lsd = cv2.createLineSegmentDetector()
    gray = cv2.cvtColor(col_u8, cv2.COLOR_RGB2GRAY)
    lab = cv2.cvtColor(cv2.GaussianBlur(col_u8, (3, 3), 0.7), cv2.COLOR_RGB2LAB)
    raw_lines = lsd.detect(gray)[0]
    if raw_lines is None:
        return [], np.zeros((h, w), bool), np.zeros((h, w), bool)

    f_grads = []
    for im in imgs_u8:
        g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32)
        gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3) / 4.0
        gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3) / 4.0
        f_grads.append((np.hypot(gx, gy), gx, gy))

    stab_dil = dil(stable, 2)
    bg_dil = dil(center_bg_anchor, 4)
    lines_out = []
    barrier = np.zeros((h, w), dtype=bool)
    protect = np.zeros((h, w), dtype=bool)
    for x1, y1, x2, y2 in raw_lines[:, 0]:
        x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
        length = float(np.hypot(x2 - x1, y2 - y1))
        if length < min_len:
            continue
        ts = np.linspace(0.05, 0.95, 20)
        xs = np.clip(np.round(x1 + ts * (x2 - x1)).astype(int), 0, w - 1)
        ys = np.clip(np.round(y1 + ts * (y2 - y1)).astype(int), 0, h - 1)
        if float(stab_dil[ys, xs].mean()) < 0.75:
            continue
        ok_f = sum(1 for gm, gx, gy in f_grads if _seg_support(gm, gx, gy, x1, y1, x2, y2)[0] >= 0.58)
        if ok_f < len(f_grads):
            # Require ALL frames in the 3-frame window to support the line edge, or at least >=2 + static bg overlap
            if ok_f < 2 or int(bg_dil[ys, xs].sum()) < 5:
                continue
        # Reject lines that sit purely inside foreground without touching/crossing static background or cross-window match
        touches_bg = int(bg_dil[ys, xs].sum()) >= 3
        cross_ok = 0
        if extra_ref_grads:
            cross_ok = sum(1 for gm, gx, gy in extra_ref_grads if _seg_support(gm, gx, gy, x1, y1, x2, y2)[0] >= 0.50)
        if not touches_bg and cross_ok == 0:
            continue

        s0, s1, dlab = _bilateral_lab(lab, x1, y1, x2, y2, stable)
        if dlab < 8.5:
            continue
        ang = float(np.degrees(np.arctan2(y2 - y1, x2 - x1)) % 180.0)
        lines_out.append({
            "x1": x1, "y1": y1, "x2": x2, "y2": y2, "len": length, "ang": ang,
            "dlab": dlab, "touches_bg": touches_bg, "cross_ok": cross_ok,
        })
        cv2.line(barrier.view(np.uint8), (int(round(x1)), int(round(y1))), (int(round(x2)), int(round(y2))), 1, thickness=2)
        cv2.line(protect.view(np.uint8), (int(round(x1)), int(round(y1))), (int(round(x2)), int(round(y2))), 1, thickness=4)
    return lines_out, barrier, protect


def fit_dense_train_frames(a_u8: np.ndarray, seq: IsolatedSequenceReader, k: str, support: np.ndarray, existing_fits: list[dict]):
    m = SPLITS[k]["center"]
    raw_cand = [m + j for j in range(-45, 46, 2) if abs(j) > 3]
    allowed_ix, dropped_ix = filter_train_candidates(k, raw_cand)
    assert_train_only(k, [m] + allowed_ix, f"dense_fit[{k}]")

    existing_map = {int(f["frame"]): f for f in existing_fits}
    need_ix = [idx for idx in allowed_ix if idx not in existing_map]
    new_fits = {}
    if need_ix and support.sum() >= 500:
        gray_a = cv2.cvtColor(a_u8, cv2.COLOR_RGB2GRAY)
        feats = cv2.goodFeaturesToTrack(gray_a, 3000, 0.002, 5, blockSize=5)
        if feats is not None and len(feats) >= 12:
            opt = dict(winSize=(21, 21), maxLevel=4)
            p = feats[:, 0]
            for idx in need_ix:
                b = seq[idx]
                g = cv2.cvtColor(b, cv2.COLOR_RGB2GRAY)
                f, ok, err = cv2.calcOpticalFlowPyrLK(gray_a, g, feats, None, **opt)
                r, back, _ = cv2.calcOpticalFlowPyrLK(g, gray_a, f, None, **opt)
                good = (ok * back)[:, 0].astype(bool) & (err[:, 0] < 22) & (np.linalg.norm(r[:, 0] - p, axis=1) < 1.25)
                p_g, q_g = p[good], f[good, 0]
                if len(p_g) < 12:
                    continue
                xy = p_g.round().astype(int)
                xy[:, 0] = np.clip(xy[:, 0], 0, 575)
                xy[:, 1] = np.clip(xy[:, 1], 0, 767)
                keep = support[xy[:, 1], xy[:, 0]]
                if keep.sum() < 12:
                    continue
                mat, inlier = cv2.estimateAffinePartial2D(p_g[keep], q_g[keep], method=cv2.RANSAC, ransacReprojThreshold=3.0, maxIters=2000)
                if mat is None or inlier.sum() < 10 or inlier.mean() < 0.25:
                    continue
                pts = p_g[keep][inlier[:, 0] > 0]
                if np.ptp(pts, axis=0).min() < 42:
                    continue
                warped = cv2.warpAffine(b, mat, (576, 768), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
                gd = support & (warped.max(2) > 12)
                if gd.sum() < 20:
                    continue
                bias = np.clip(np.median((a_u8.astype("i2") - warped)[gd], axis=0), -15, 15)
                w_corr = (warped + bias).clip(0, 255).astype("uint8")
                err_m = np.abs(w_corr.astype("i2") - a_u8).mean(2)
                if np.median(err_m[gd]) > 15:
                    continue
                new_fits[idx] = {"frame": idx, "matrix": mat.tolist(), "bias": bias.tolist(), "mae": float(err_m[gd].mean())}

    all_frames = []
    for idx in allowed_ix:
        f = existing_map.get(idx) or new_fits.get(idx)
        if f is None:
            continue
        wim = cv2.warpAffine(seq[idx], np.array(f["matrix"]), (576, 768), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        wim = np.clip(wim + f["bias"], 0, 255).astype("uint8")
        refined, mae_b, mae_a = local_refine_warp(a_u8, wim, support)
        # `mae_a` is now robust median background error; allow global parallax frames up to median <= 15.0 (same as C04M fit!)
        if mae_a > 15.0:
            continue
        all_frames.append({"frame": idx, "img": refined, "mae_before": round(mae_b, 2), "mae_after": round(mae_a, 2)})
    all_frames.sort(key=lambda r: r["frame"])
    return all_frames, allowed_ix, dropped_ix


def recover_real_donors_layer(
    a_u8: np.ndarray,
    z: np.ndarray,
    d: float,
    n_col: np.ndarray,
    n_wt: np.ndarray,
    n_types: np.ndarray,
    aligned_frames: list[dict],
    center_bg: np.ndarray,
    support: np.ndarray,
    m_center: int,
):
    """Expand verified real measured TRAIN donors strictly inside true foreground-disocclusion zones."""
    h, w = z.shape
    # Match C04M/N depth jump foreground definition so continuous single-layer slopes don't smear!
    fg_strict = components(z < 0.77 * d, 300)
    if support.sum() < 2000 or not fg_strict.any():
        return {
            "color": n_col.copy(),
            "wt": n_wt.copy(),
            "types": n_types.copy(),
            "source_frame": np.where(n_types == 1, m_center, -1).astype(np.int16),
            "line_barrier": np.zeros((h, w), bool),
            "line_protect": np.zeros((h, w), bool),
            "fg_zone": np.zeros((h, w), bool),
            "used_donor_frames": [],
            "clean_lines": [],
        }

    fg_zone = dil(fg_strict, 11) & dil(support, 64) & (z < 0.90 * d)
    fg_zone[:10] = fg_zone[-10:] = fg_zone[:, :10] = fg_zone[:, -10:] = False

    color = n_col.copy()
    wt = n_wt.copy()
    types = n_types.copy()
    src_frame = np.full((h, w), -1, dtype=np.int16)
    src_frame[types == 1] = m_center

    left_f = [f for f in aligned_frames if f["frame"] < m_center]
    right_f = [f for f in aligned_frames if f["frame"] > m_center]
    windows = []
    # Use sliding 3-frame windows separated by >=2 steps for wider parallax coverage
    for group in (right_f, left_f):
        if len(group) < 3:
            continue
        for i in range(len(group) - 2):
            windows.append(group[i : i + 3])

    # Cross-side gradient bank for filtering foreground contours out of background structural lines
    def grad_pair(im):
        g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32)
        gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3) / 4.0
        gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3) / 4.0
        return (np.hypot(gx, gy), gx, gy)

    center_grad = grad_pair(a_u8)
    bg_eroded = erode(center_bg, 2) & dil(fg_zone, 28)

    best_score = np.full((h, w), -1.0, dtype=np.float32)
    best_col = np.zeros((h, w, 3), dtype=np.uint8)
    best_fid = np.full((h, w), -1, dtype=np.int16)
    used_donor_frames = set()
    clean_lines_all = []
    line_barrier_all = np.zeros((h, w), dtype=bool)
    line_protect_all = np.zeros((h, w), dtype=bool)

    for win in windows:
        fids = [r["frame"] for r in win]
        imgs = np.stack([r["img"] for r in win], axis=0)
        med_f = np.median(imgs.astype(np.float32), axis=0)
        med_u8 = np.clip(med_f, 0, 255).astype(np.uint8)
        ptp = np.ptp(imgs.astype(np.float32), axis=0).max(2)

        stable = (ptp < 20.0) & (med_f.max(2) > 48.0)
        if stable.sum() < 500:
            continue

        # Static background consistency error in this window
        err_a = np.abs(med_f - a_u8.astype(np.float32)).mean(2)
        anchor_bg = support & stable & (err_a < 14.0)
        anchor_n1 = (n_types == 1) & stable & (np.abs(med_f - n_col.astype(np.float32)).max(2) < 16.0)
        seed = anchor_bg | anchor_n1
        if seed.sum() < 120:
            continue

        w_lines, w_bar, w_prot = detect_clean_bg_lines(imgs, med_u8, stable, anchor_bg, [center_grad], min_len=28.0)
        bilat = bilateral_lab_edge(med_u8, dL_thr=20.0, dAB_thr=8.5)
        hard_bar = w_bar | bilat

        # Require candidate pixel in foreground zone to be DIFFERENT enough from occluded center FG (`err_a > 16` OR blurred distinctness)
        diff_mean = cv2.blur(err_a.astype(np.float32), (7, 7))
        fg_diff_ok = (err_a > 16.0) | ((diff_mean > 14.0) & (err_a > 10.0))

        # Geodesic propagation strictly inside stable & ~hard_bar from anchor_bg / n_t1 seeds
        seed_clean = seed & (~w_bar)
        if not seed_clean.any():
            seed_clean = seed
        dist_g, sy, sx = geodesic_dilate(seed_clean, (stable & (~hard_bar) & fg_zone) | seed_clean, max_steps=145)
        reached = (dist_g > 0) & fg_zone & fg_diff_ok

        lab_med = cv2.cvtColor(cv2.GaussianBlur(med_u8, (3, 3), 0.6), cv2.COLOR_RGB2LAB).astype(np.float32)
        seed_lab = lab_med[np.maximum(sy, 0), np.maximum(sx, 0)]
        same_mat = reached & (np.linalg.norm(lab_med - seed_lab, axis=2) < 22.0) & (
            np.abs(med_f - med_f[np.maximum(sy, 0), np.maximum(sx, 0)]).max(2) < 30.0
        )

        compat = compatible_bg(a_u8, bg_eroded, med_u8, same_mat, bound=1.02)

        # Require physical adjacency to anchor_bg / n_t1 (no isolated floating patches inside a face/garment!)
        valid = same_mat & compat
        _, clab = cv2.connectedComponents(valid.astype(np.uint8))
        adj = np.bincount(clab[valid & dil(seed, 4)], minlength=clab.max() + 1)
        valid &= adj[clab] >= 12
        valid = components(valid, 24)
        if not valid.any():
            continue

        snap = dil(valid, 1) & (~valid) & stable & (~w_bar) & fg_zone & fg_diff_ok & compat
        if snap.any():
            _, nidx = ndi.distance_transform_edt(~valid, return_indices=True)
            near_lab = lab_med[tuple(nidx)]
            snap &= np.linalg.norm(lab_med - near_lab, axis=2) < 14.0
        valid |= snap

        # Score: prefer tight temporal stability + genuine parallax offset
        offset_bonus = 0.04 * abs(fids[1] - m_center)
        score = np.where(valid, (20.0 - ptp) + offset_bonus, -1.0)
        take = valid & (score > best_score)
        if take.any():
            best_score[take] = score[take]
            best_col[take] = med_u8[take]
            best_fid[take] = int(fids[1])
            used_donor_frames.update(int(x) for x in fids)
            clean_lines_all.extend(w_lines)
            line_barrier_all |= w_bar
            line_protect_all |= w_prot

    new_real = (best_score > 0.0) & fg_zone
    upgrade = new_real & ((types != 1) | (wt < 0.90))
    color[upgrade] = best_col[upgrade]
    wt[upgrade] = 1.0
    types[upgrade] = 1
    src_frame[upgrade] = best_fid[upgrade]

    # Clean tiny stray specks on upgraded mask
    clean_r1 = components(types == 1, 16)
    drop_r1 = (types == 1) & (~clean_r1) & (n_types != 1)
    wt[drop_r1] = n_wt[drop_r1]
    color[drop_r1] = n_col[drop_r1]
    types[drop_r1] = n_types[drop_r1]

    return {
        "color": color,
        "wt": wt.astype(np.float32),
        "types": types.astype(np.uint8),
        "source_frame": src_frame,
        "line_barrier": line_barrier_all,
        "line_protect": line_protect_all,
        "fg_zone": fg_zone,
        "used_donor_frames": sorted(used_donor_frames),
        "clean_lines": clean_lines_all,
    }


def structural_bridge_o(a_u8: np.ndarray, z: np.ndarray, d: float, r_res: dict, center_bg: np.ndarray):
    """Stage O: Short-gap structural line continuation + bilateral separate coloring + gentle seam smoothing."""
    h, w = z.shape
    color = r_res["color"].copy()
    wt = r_res["wt"].copy()
    types = r_res["types"].copy()
    line_barrier = r_res["line_barrier"].copy()
    line_protect = r_res["line_protect"].copy()
    fg_zone = r_res["fg_zone"]

    if not fg_zone.any():
        return {
            "color": color,
            "wt": wt.astype(np.float32),
            "types": types.astype(np.uint8),
            "line_barrier": line_barrier,
            "line_protect": line_protect,
            "bridged_mask": np.zeros((h, w), dtype=bool),
            "bridged_count": 0,
            "bridge_records": [],
        }

    real_bg = (types == 1) | center_bg
    need_gap = fg_zone & (wt < 0.25)

    work_img = a_u8.copy()
    work_img[types == 1] = color[types == 1]
    lab_work = cv2.cvtColor(cv2.GaussianBlur(work_img, (3, 3), 0.6), cv2.COLOR_RGB2LAB).astype(np.float32)

    gray_w = cv2.cvtColor(work_img, cv2.COLOR_RGB2GRAY)
    lsd = cv2.createLineSegmentDetector()
    raw_lines = lsd.detect(gray_w)[0]
    segs = []
    if raw_lines is not None:
        for x1, y1, x2, y2 in raw_lines[:, 0]:
            x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
            L = float(np.hypot(x2 - x1, y2 - y1))
            if L < 18.0:
                continue
            ts = np.linspace(0.05, 0.95, 16)
            xs = np.clip(np.round(x1 + ts * (x2 - x1)).astype(int), 0, w - 1)
            ys = np.clip(np.round(y1 + ts * (y2 - y1)).astype(int), 0, h - 1)
            if float(dil(real_bg, 2)[ys, xs].mean()) < 0.80:
                continue
            dx, dy = (x2 - x1) / L, (y2 - y1) / L
            nx, ny = -dy, dx
            if abs(dy) >= abs(dx) and dy < 0:
                x1, y1, x2, y2, dx, dy, nx, ny = x2, y2, x1, y1, -dx, -dy, -nx, -ny
            elif abs(dx) > abs(dy) and dx < 0:
                x1, y1, x2, y2, dx, dy, nx, ny = x2, y2, x1, y1, -dx, -dy, -nx, -ny

            def side_stats(sgn):
                pts, dists = [], []
                for t_val in ts:
                    bx, by = x1 + t_val * (x2 - x1), y1 + t_val * (y2 - y1)
                    found_col = []
                    for off in range(3, 13):
                        px = int(round(bx + sgn * off * nx))
                        py = int(round(by + sgn * off * ny))
                        if 0 <= px < w and 0 <= py < h and real_bg[py, px]:
                            found_col.append(lab_work[py, px])
                    if found_col:
                        pts.append(np.median(found_col, axis=0))
                        ref_l = pts[-1]
                        wd = 0
                        for off in range(3, 16):
                            px = int(round(bx + sgn * off * nx))
                            py = int(round(by + sgn * off * ny))
                            if 0 <= px < w and 0 <= py < h and real_bg[py, px] and np.linalg.norm(lab_work[py, px] - ref_l) < 16.0:
                                wd += 1
                            else:
                                break
                        dists.append(wd)
                if len(pts) < 5:
                    return None, 0.0
                return np.median(pts, axis=0), float(np.median(dists))

            lab_pos, w_pos = side_stats(1.0)
            lab_neg, w_neg = side_stats(-1.0)
            # Keep segment if AT LEAST ONE side has valid real_bg material OR both differ strongly!
            if lab_pos is None and lab_neg is None:
                continue
            if lab_pos is not None and lab_neg is not None and np.linalg.norm(lab_pos - lab_neg) < 8.5:
                continue
            segs.append({
                "p1": np.array([x1, y1], dtype=np.float32),
                "p2": np.array([x2, y2], dtype=np.float32),
                "t": np.array([dx, dy], dtype=np.float32),
                "n": np.array([nx, ny], dtype=np.float32),
                "len": L,
                "lab_pos": lab_pos,
                "lab_neg": lab_neg,
                "w_pos": w_pos,
                "w_neg": w_neg,
            })

    bridged_mask = np.zeros((h, w), dtype=bool)
    bridged_count = 0
    bridge_records = []
    yy, xx = np.mgrid[0:h, 0:w]

    for i in range(len(segs)):
        s1 = segs[i]
        for j in range(i + 1, len(segs)):
            s2 = segs[j]
            if float(np.dot(s1["t"], s2["t"])) < np.cos(np.radians(7.0)):
                continue
            t_avg = s1["t"] + s2["t"]
            t_avg /= max(float(np.linalg.norm(t_avg)), 1e-6)
            n_avg = np.array([-t_avg[1], t_avg[0]], dtype=np.float32)

            p1_end, p2_start = s1["p2"], s2["p1"]
            s_a, s_b = s1, s2
            if float(np.dot(s2["p1"] - s1["p2"], t_avg)) < 0:
                p1_end, p2_start = s2["p2"], s1["p1"]
                s_a, s_b = s2, s1

            gap_vec = p2_start - p1_end
            gap_len = float(np.dot(gap_vec, t_avg))
            lat_off = abs(float(np.dot(gap_vec, n_avg)))
            # Short gap (3..85 px), colinear within slight perspective tilt (<=4.5 px), consistent direction & material side
            if not (3.0 <= gap_len <= 85.0) or lat_off > 4.5:
                continue

            pos_ok = (
                s_a["lab_pos"] is not None
                and s_b["lab_pos"] is not None
                and float(np.linalg.norm(s_a["lab_pos"] - s_b["lab_pos"])) <= 17.5
                and abs(s_a["w_pos"] - s_b["w_pos"]) <= 4.0
                and s_a["w_pos"] >= 3.0
                and s_b["w_pos"] >= 3.0
            )
            neg_ok = (
                s_a["lab_neg"] is not None
                and s_b["lab_neg"] is not None
                and float(np.linalg.norm(s_a["lab_neg"] - s_b["lab_neg"])) <= 17.5
                and abs(s_a["w_neg"] - s_b["w_neg"]) <= 4.0
                and s_a["w_neg"] >= 3.0
                and s_b["w_neg"] >= 3.0
            )
            if not (pos_ok or neg_ok):
                continue

            cv2.line(line_barrier.view(np.uint8), (int(round(p1_end[0])), int(round(p1_end[1]))), (int(round(p2_start[0])), int(round(p2_start[1]))), 1, thickness=2)
            cv2.line(line_protect.view(np.uint8), (int(round(p1_end[0])), int(round(p1_end[1]))), (int(round(p2_start[0])), int(round(p2_start[1]))), 1, thickness=4)

            pad = 16
            x0 = max(0, int(min(p1_end[0], p2_start[0])) - pad)
            x1_b = min(w, int(max(p1_end[0], p2_start[0])) + pad + 1)
            y0 = max(0, int(min(p1_end[1], p2_start[1])) - pad)
            y1_b = min(h, int(max(p1_end[1], p2_start[1])) + pad + 1)
            sub_x = xx[y0:y1_b, x0:x1_b]
            sub_y = yy[y0:y1_b, x0:x1_b]
            rel_x = sub_x - p1_end[0]
            rel_y = sub_y - p1_end[1]
            s_coord = rel_x * t_avg[0] + rel_y * t_avg[1]
            n_coord = rel_x * n_avg[0] + rel_y * n_avg[1]
            in_span = (s_coord >= -1.5) & (s_coord <= gap_len + 1.5) & need_gap[y0:y1_b, x0:x1_b]
            if not in_span.any():
                continue

            def endpoint_side_rgb(pt, sgn_n, max_w):
                cols = []
                for ds in range(-14, 2):
                    for dn in range(2, min(14, max(4, int(round(max_w)) + 2))):
                        px = int(round(pt[0] + ds * t_avg[0] + sgn_n * dn * n_avg[0]))
                        py = int(round(pt[1] + ds * t_avg[1] + sgn_n * dn * n_avg[1]))
                        if 0 <= px < w and 0 <= py < h and real_bg[py, px]:
                            cols.append(work_img[py, px])
                return np.median(cols, axis=0).astype(np.float32) if len(cols) >= 4 else None

            c_pos_a = endpoint_side_rgb(p1_end, 1.0, s_a["w_pos"]) if pos_ok else None
            c_pos_b = endpoint_side_rgb(p2_start, 1.0, s_b["w_pos"]) if pos_ok else None
            c_neg_a = endpoint_side_rgb(p1_end, -1.0, s_a["w_neg"]) if neg_ok else None
            c_neg_b = endpoint_side_rgb(p2_start, -1.0, s_b["w_neg"]) if neg_ok else None

            t_frac = np.clip(s_coord / max(gap_len, 1e-3), 0.0, 1.0)
            w_pos_cap = float(np.clip(0.5 * (s_a["w_pos"] + s_b["w_pos"]), 4.0, 12.0)) if pos_ok else 0.0
            w_neg_cap = float(np.clip(0.5 * (s_a["w_neg"] + s_b["w_neg"]), 4.0, 12.0)) if neg_ok else 0.0

            local_filled = 0
            # Also check bounded structural ribbon continuation when ONE side (e.g. door panel) is dual-end verified
            # and the opposite side at `s_a` is a finite bounded strip (4..14 px) matching the opposing color at `s_b` within 18 Lab!
            pos_ribbon_ok = (
                (not pos_ok)
                and neg_ok
                and s_a["lab_pos"] is not None
                and 4.0 <= s_a["w_pos"] <= 14.0
                and gap_len <= 42.0
                and float(np.linalg.norm(s_a["lab_pos"] - s_b["lab_neg"])) <= 18.0
            )
            neg_ribbon_ok = (
                (not neg_ok)
                and pos_ok
                and s_a["lab_neg"] is not None
                and 4.0 <= s_a["w_neg"] <= 14.0
                and gap_len <= 42.0
                and float(np.linalg.norm(s_a["lab_neg"] - s_b["lab_pos"])) <= 18.0
            )
            if pos_ribbon_ok:
                c_a_rib = endpoint_side_rgb(p1_end, 1.0, s_a["w_pos"])
                if c_a_rib is not None and c_neg_b is not None:
                    c_pos_a, c_pos_b = c_a_rib, (0.65 * c_a_rib + 0.35 * c_neg_b)
                    w_pos_cap = float(np.clip(s_a["w_pos"], 4.0, 12.0))
                    pos_ok = True
            elif neg_ribbon_ok:
                c_a_rib = endpoint_side_rgb(p1_end, -1.0, s_a["w_neg"])
                if c_a_rib is not None and c_pos_b is not None:
                    c_neg_a, c_neg_b = c_a_rib, (0.65 * c_a_rib + 0.35 * c_pos_b)
                    w_neg_cap = float(np.clip(s_a["w_neg"], 4.0, 12.0))
                    neg_ok = True

            for ok_s, c_a, c_b, mask_side in (
                (pos_ok, c_pos_a, c_pos_b, (n_coord > 0.0) & (n_coord <= w_pos_cap)),
                (neg_ok, c_neg_a, c_neg_b, (n_coord <= 0.0) & (n_coord >= -w_neg_cap)),
            ):
                if not ok_s or c_a is None or c_b is None:
                    continue
                fill_m = in_span & mask_side
                if not fill_m.any():
                    continue
                interp = ((1.0 - t_frac[fill_m, None]) * c_a[None, :] + t_frac[fill_m, None] * c_b[None, :]).clip(0, 255).astype(np.uint8)
                end_dist = np.minimum(np.abs(s_coord[fill_m]), np.abs(gap_len - s_coord[fill_m]))
                conf = np.clip(0.84 - 0.012 * end_dist, 0.35, 0.84).astype(np.float32)
                sub_col = color[y0:y1_b, x0:x1_b]
                sub_wt = wt[y0:y1_b, x0:x1_b]
                sub_typ = types[y0:y1_b, x0:x1_b]
                take = conf > sub_wt[fill_m]
                if take.any():
                    ys_f, xs_f = np.nonzero(fill_m)
                    ys_f, xs_f = ys_f[take], xs_f[take]
                    sub_col[ys_f, xs_f] = interp[take]
                    sub_wt[ys_f, xs_f] = conf[take]
                    sub_typ[ys_f, xs_f] = 2
                    bridged_mask[y0:y1_b, x0:x1_b][ys_f, xs_f] = True
                    local_filled += int(take.sum())
            if local_filled > 0:
                bridged_count += local_filled
                bridge_records.append({
                    "p1_end": [round(float(p1_end[0]), 1), round(float(p1_end[1]), 1)],
                    "p2_start": [round(float(p2_start[0]), 1), round(float(p2_start[1]), 1)],
                    "gap_len": round(gap_len, 1),
                    "filled_px": local_filled,
                })

    # Tiny isolated gap smoothing (<= 3 px ONLY inside fg_zone and NOT across line barriers!)
    seed_all = ((types == 1) | ((types == 2) & (wt >= 0.35))) & fg_zone
    if seed_all.any():
        b_edge = bilateral_lab_edge(color, dL_thr=16.0, dAB_thr=7.0)
        allowed_gap = (~line_barrier) & (~b_edge) & fg_zone
        gd, gsy, gsx = geodesic_dilate(seed_all, allowed_gap | seed_all, max_steps=3)
        small_gap = (gd > 0) & (gd <= 3) & (wt < 0.25) & fg_zone
        if small_gap.any():
            conf_s = np.clip(0.70 * (1.0 - gd[small_gap] / 4.0), 0.26, 0.68).astype(np.float32)
            color[small_gap] = color[gsy[small_gap], gsx[small_gap]]
            wt[small_gap] = conf_s
            types[small_gap] = 2

    if (types == 2).any():
        soft = cv2.bilateralFilter(color, d=5, sigmaColor=15, sigmaSpace=3)
        seam_t2 = (types == 2) & (~line_protect)
        color[seam_t2] = soft[seam_t2]

    low_conf = wt < 0.25
    wt[low_conf] = 0.0
    types[(types != 1) & (types != 2)] = 0
    types[fg_zone & (wt == 0.0)] = 3

    return {
        "color": color,
        "wt": wt.astype(np.float32),
        "types": types.astype(np.uint8),
        "line_barrier": line_barrier,
        "line_protect": line_protect,
        "bridged_mask": bridged_mask,
        "bridged_count": bridged_count,
        "bridge_records": bridge_records,
    }


def build_sample(k: str) -> dict:
    n_npz = np.load(C04N_DIR / "data" / f"{k}_N.npz")
    fits_meta = json.loads((C04N_DIR / "data" / f"{k}_fits.json").read_text(encoding="utf-8"))
    z = np.load(C04N_DIR / "data" / f"z{k}.npy")
    seq = IsolatedSequenceReader(k)
    m = SPLITS[k]["center"]
    a_u8 = seq[m]

    r_colors, r_wts, r_types, r_srcs = [], [], [], []
    o_colors, o_wts, o_types, o_srcs, o_lines, o_bridges = [], [], [], [], [], []
    used_train_all = {m}
    used_donors_all = set()
    layer_reports = []

    for li, d in enumerate(n_npz["depth"]):
        d = float(d)
        n_col = n_npz["color"][li]
        n_wt = n_npz["wt"][li]
        n_typ = n_npz["types"][li]

        layer_mask = np.abs(z / d - 1.0) < 0.18
        fg_rough = components(z < d * 0.77, 300)
        center_bg = layer_mask & (~fg_rough)
        support = erode(layer_mask, 3)

        fits_l = next((q["fits"] for q in fits_meta["layers"] if abs(q["depth"] - d) < 1e-4), [])
        aligned_frames, allowed_ix, _ = fit_dense_train_frames(a_u8, seq, k, support, fits_l)
        used_train_all.update(allowed_ix)

        r_res = recover_real_donors_layer(a_u8, z, d, n_col, n_wt, n_typ, aligned_frames, center_bg, support, m)
        o_res = structural_bridge_o(a_u8, z, d, r_res, center_bg)

        used_donors_all.update(r_res["used_donor_frames"])
        for v in np.unique(n_npz["source_frame"][li]):
            if int(v) >= 0:
                used_donors_all.add(int(v))

        r_colors.append(r_res["color"])
        r_wts.append(r_res["wt"])
        r_types.append(r_res["types"])
        r_srcs.append(r_res["source_frame"])

        o_colors.append(o_res["color"])
        o_wts.append(o_res["wt"])
        o_types.append(o_res["types"])
        o_src = r_res["source_frame"].copy()
        o_src[o_res["types"] == 2] = -3
        o_src[o_res["types"] == 3] = -1
        o_srcs.append(o_src)
        o_lines.append(o_res["line_protect"])
        o_bridges.append(o_res["bridged_mask"])

        n_ref_mask = n_npz["refused_mask"][li]
        rec_real = int((n_ref_mask & (r_res["types"] == 1)).sum())
        rec_inf = int((n_ref_mask & (o_res["types"] == 2)).sum())
        still_ref = int((n_ref_mask & (o_res["wt"] < 0.25)).sum())

        l_rep = {
            "layer": li,
            "depth": d,
            "dense_aligned_frames": [f["frame"] for f in aligned_frames],
            "n_wt_gt25": int((n_wt > 0.25).sum()),
            "r_wt_gt25": int((r_res["wt"] > 0.25).sum()),
            "o_wt_gt25": int((o_res["wt"] > 0.25).sum()),
            "n_t1": int((n_typ == 1).sum()),
            "r_t1": int((r_res["types"] == 1).sum()),
            "o_t1": int((o_res["types"] == 1).sum()),
            "o_t2": int((o_res["types"] == 2).sum()),
            "o_t3": int((o_res["types"] == 3).sum()),
            "n_refused_total": int(n_ref_mask.sum()),
            "n_ref_recovered_by_real": rec_real,
            "n_ref_taken_by_infer": rec_inf,
            "n_ref_still_fallback": still_ref,
            "bridged_struct_px": int(o_res["bridged_count"]),
            "bridge_segments": o_res["bridge_records"],
        }
        layer_reports.append(l_rep)
        print(
            f"[{k} L{li} d={d:.2f}] N_t1={l_rep['n_t1']} -> R_t1={l_rep['r_t1']} | "
            f"O(t1={l_rep['o_t1']}, t2={l_rep['o_t2']}, ref={l_rep['o_t3']}) | "
            f"from_N_ref: real={rec_real}, infer={rec_inf}, fallback={still_ref}",
            flush=True,
        )

    iso_summary = seq.summary()
    train_used = assert_train_only(k, sorted(set(iso_summary["read_indices"]) | used_train_all), f"train_used[{k}]")
    donors_used = assert_train_only(k, sorted(used_donors_all | {m}), f"donors_used[{k}]")

    r_path = C04O_DIR / "data" / f"{k}_R.npz"
    o_path = C04O_DIR / "data" / f"{k}_O.npz"
    np.savez_compressed(
        r_path,
        depth=n_npz["depth"].astype(np.float64),
        color=np.array(r_colors, dtype=np.uint8),
        wt=np.array(r_wts, dtype=np.float32),
        types=np.array(r_types, dtype=np.uint8),
        source_frame=np.array(r_srcs, dtype=np.int16),
        donor_frames=np.array(donors_used, dtype=np.int32),
        coord_convention=n_npz["coord_convention"],
        source_notes=np.array(f"C-04O Real-Donor-Plus (R) v2: local alignment + clean-bg-lines + strict fg_zone, center={m}"),
    )
    np.savez_compressed(
        o_path,
        depth=n_npz["depth"].astype(np.float64),
        color=np.array(o_colors, dtype=np.uint8),
        wt=np.array(o_wts, dtype=np.float32),
        types=np.array(o_types, dtype=np.uint8),
        source_frame=np.array(o_srcs, dtype=np.int16),
        struct_lines_mask=np.array(o_lines, dtype=bool),
        bridged_mask=np.array(o_bridges, dtype=bool),
        donor_frames=np.array(donors_used, dtype=np.int32),
        coord_convention=n_npz["coord_convention"],
        source_notes=np.array(f"C-04O Joint Real + Struct (O) v2, center={m}"),
    )

    return {
        "sample": k,
        "train_indices_used": train_used,
        "donor_frames_used": donors_used,
        "atlas_sha256": sha256_file(o_path),
        "r_atlas_sha256": sha256_file(r_path),
        "isolation": iso_summary,
        "layers": layer_reports,
    }


def main():
    targets = sys.argv[1:] or IDS
    donor_manifest = {}
    all_logs = {}
    for k in targets:
        res = build_sample(k)
        donor_manifest[k] = {
            "train_indices_used": res["train_indices_used"],
            "donor_frames_used": res["donor_frames_used"],
            "atlas_sha256": res["atlas_sha256"],
        }
        all_logs[k] = res
    (C04O_DIR / "data" / "donor_manifest.json").write_text(
        json.dumps(donor_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (C04O_DIR / "logs" / "build_ro_log.json").write_text(
        json.dumps(all_logs, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Saved data/{id}_R.npz, data/{id}_O.npz, and data/donor_manifest.json")


if __name__ == "__main__":
    main()
