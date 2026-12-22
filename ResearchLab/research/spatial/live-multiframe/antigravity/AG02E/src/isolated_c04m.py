"""Zero-side-effect isolated port of C04M auto_layer + refine.

Strict rules:
- Zero imports from experiments/C04M or experiments/C04J.
- Filters raw candidate frame indices strictly to `split.train_set` BEFORE reading.
  NEVER clamps out-of-range indices to train endpoints.
- Records exact train frames read and per-layer donor frames used.
- Exports C04M-compatible NPZ schema: depth, color, wt, types.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
from scipy import ndimage as ndi, signal
from scipy.spatial import cKDTree

from .protocol import SampleSplit, c04m_raw_candidate_indices

cv2.setNumThreads(4)


def _dil(m: np.ndarray, r: int) -> np.ndarray:
    return cv2.dilate(m.astype(np.uint8), np.ones((2 * r + 1, 2 * r + 1), np.uint8)) > 0


def _erode(m: np.ndarray, r: int) -> np.ndarray:
    return ~_dil(~m, r)


def _components(m: np.ndarray, n: int) -> np.ndarray:
    _, lab, s, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    return m & (s[:, 4][lab] >= n)


def depth_peaks(z: np.ndarray) -> np.ndarray:
    a = np.log(np.maximum(z.astype(np.float32), 1e-4))
    low, high = np.percentile(a, [0.2, 99.8])
    edges = np.arange(low - 0.2, high + 0.23, 0.03)
    hist = ndi.gaussian_filter1d(np.histogram(a, edges)[0].astype(float), 1.65)
    p = signal.find_peaks(hist, distance=6, prominence=hist.max() * 0.035)[0]
    return np.exp(edges[p] + 0.015)


def compute_layers(z: np.ndarray) -> tuple[list[float], np.ndarray]:
    modes = depth_peaks(z).tolist()
    if len(modes) < 2:
        modes = np.percentile(z, [20, 80]).tolist()
    labels = np.argmin(np.abs(np.log(np.maximum(z[:, :, None], 1e-4) / np.array(modes))), axis=2)
    return modes, labels


def _compatible(ref: np.ndarray, bg: np.ndarray, candidate: np.ndarray, query: np.ndarray) -> np.ndarray:
    def vectors(im: np.ndarray, m: np.ndarray) -> np.ndarray:
        lab = cv2.cvtColor(cv2.GaussianBlur(im, (3, 3), 0.85), cv2.COLOR_RGB2LAB)
        u, v = np.where(m)
        return np.column_stack([u / 50.0, v / 60.0, lab[m] / np.array([18.0, 8.0, 8.0])])

    if not query.any() or not bg.any():
        return np.zeros_like(query, dtype=bool)
    near = cKDTree(vectors(ref, bg))
    distance, _ = near.query(vectors(candidate, query), distance_upper_bound=1.05)
    passed = np.zeros_like(query, dtype=bool)
    passed[query] = np.isfinite(distance)
    return passed


def _grow(color: np.ndarray, mask: np.ndarray, seed: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    lab = cv2.cvtColor(cv2.GaussianBlur(color, (3, 3), 0), cv2.COLOR_RGB2LAB).astype(np.int16)
    edge = np.zeros(mask.shape, dtype=bool)
    for axis in (0, 1):
        d = np.abs(lab - np.roll(lab, 1, axis))
        edge |= (d[:, :, 0] > 20) | (d[:, :, 1:].max(axis=2) > 9)
    inside = mask & ~edge
    _, g = cv2.connectedComponents(inside.astype(np.uint8), connectivity=4)
    n = np.bincount(g[inside & seed], minlength=g.max() + 1)
    return _dil((n[g] >= 12) & inside, 1) & mask, edge


def _get_tracks(
    a: np.ndarray,
    frames: list[np.ndarray],
    params: dict[str, Any],
    feature_exclude_mask: np.ndarray | None = None,
) -> list[tuple[np.ndarray, np.ndarray]]:
    gray = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    feat_mask = None
    if feature_exclude_mask is not None and np.any(feature_exclude_mask):
        # Dilate exclusion slightly so LK patches never read corrupted masked pixels
        r_excl = int(params.get("lk_win_size", 21)) // 2 + 2
        feat_mask = (~_dil(feature_exclude_mask, r_excl)).astype(np.uint8) * 255
    features = cv2.goodFeaturesToTrack(gray, 3000, 0.002, 5, mask=feat_mask, blockSize=5)
    if features is None or len(features) == 0:
        return [(np.zeros((0, 2), np.float32), np.zeros((0, 2), np.float32)) for _ in frames]
    ws = int(params.get("lk_win_size", 21))
    opt = dict(winSize=(ws, ws), maxLevel=int(params.get("lk_max_level", 4)))
    fb_thr = float(params.get("lk_fb_thresh_px", 1.25))
    err_thr = float(params.get("lk_err_thresh", 22.0))
    p = features[:, 0]
    tracks = []
    for b in frames:
        g = cv2.cvtColor(b, cv2.COLOR_RGB2GRAY)
        f, ok, err = cv2.calcOpticalFlowPyrLK(gray, g, features, None, **opt)
        r, back, _ = cv2.calcOpticalFlowPyrLK(g, gray, f, None, **opt)
        good = (ok * back)[:, 0].astype(bool) & (err[:, 0] < err_thr) & (np.linalg.norm(r[:, 0] - p, axis=1) < fb_thr)
        tracks.append((p[good], f[good, 0]))
    return tracks


def _fit(
    a: np.ndarray,
    b: np.ndarray,
    pair: tuple[np.ndarray, np.ndarray],
    support: np.ndarray,
    params: dict[str, Any],
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]] | None:
    p, q = pair
    if len(p) < 12:
        return None
    H, W = support.shape
    xi, yi = p.round().astype(int).T
    in_b = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
    p, q, xi, yi = p[in_b], q[in_b], xi[in_b], yi[in_b]
    keep = support[yi, xi]
    if int(keep.sum()) < 12:
        return None
    p, q = p[keep], q[keep]
    mat, inlier = cv2.estimateAffinePartial2D(
        p, q, method=cv2.RANSAC, ransacReprojThreshold=float(params.get("ransac_thresh_px", 3.0)), maxIters=2000
    )
    if mat is None or inlier is None or int(inlier.sum()) < int(params.get("min_inliers", 10)):
        return None
    if float(inlier.mean()) < float(params.get("min_inlier_ratio", 0.25)):
        return None
    pts = p[inlier[:, 0] > 0]
    if float(np.ptp(pts, axis=0).min()) < float(params.get("min_spread_px", 42.0)):
        return None
    warped = cv2.warpAffine(b, mat, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    good = support & (warped.max(axis=2) > 12)
    if int(good.sum()) < 40:
        return None
    bclip = float(params.get("max_bias_clip", 15.0))
    bias = np.clip(np.median((a.astype(np.int16) - warped.astype(np.int16))[good], axis=0), -bclip, bclip)
    warped = (warped.astype(np.float32) + bias).clip(0, 255).astype(np.uint8)
    error = np.abs(warped.astype(np.int16) - a.astype(np.int16)).mean(axis=2)
    if float(np.median(error[good])) > float(params.get("max_align_med_err", 15.0)):
        return None

    anchors = np.zeros_like(support, dtype=np.uint8)
    ax, ay = pts.round().astype(int).T
    ax = np.clip(ax, 0, W - 1)
    ay = np.clip(ay, 0, H - 1)
    anchors[ay, ax] = 1
    near = cv2.distanceTransform(1 - anchors, cv2.DIST_L2, 5) < 130.0
    light = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    contrast = cv2.dilate(light, np.ones((5, 5), np.uint8)) - cv2.erode(light, np.ones((5, 5), np.uint8))
    align = good & (contrast > 24) & (error < 12)
    cells = cv2.boxFilter(align.astype(np.float32), -1, (101, 101), normalize=False) > 32
    near |= _dil(cells, 36)
    return warped, near, {
        "matrix": mat.tolist(),
        "bias": bias.tolist(),
        "mae": float(error[good].mean()),
        "inliers": int(len(pts)),
    }


def _extend(
    seq_map: dict[int, np.ndarray],
    fits: list[dict[str, Any]],
    d: float,
    center_z: np.ndarray,
    b: np.ndarray,
    good: np.ndarray,
    filled: np.ndarray,
    alpha: np.ndarray,
    status: np.ndarray,
    excl_mask: np.ndarray | None = None,
) -> tuple[tuple[np.ndarray, np.ndarray] | None, list[int]]:
    H, W = center_z.shape
    if len(fits) < 3:
        return None, []
    n, lab, stats, _ = cv2.connectedComponentsWithStats(good.astype(np.uint8))
    large = np.where(stats[:, 4] > 480)[0]
    if len(large) < 2:
        return None, []

    def warp(f: dict[str, Any]) -> np.ndarray:
        a = cv2.warpAffine(
            seq_map[int(f["frame"])],
            np.array(f["matrix"], dtype=np.float64),
            (W, H),
            flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
        )
        return np.clip(a.astype(np.float32) + np.array(f["bias"], dtype=np.float32), 0, 255).astype(np.uint8)

    images = np.array([warp(f) for f in fits])
    dominant = None
    bestscore = 0
    used_triplet_frames: set[int] = set()

    for idx in large:
        if idx == 0:
            continue
        seed = lab == idx
        if excl_mask is not None:
            seed = seed & ~excl_mask
        if int(seed.sum()) < 400:
            continue
        agree = (np.abs(images[:, seed].astype(np.int16) - b[seed].astype(np.int16)).max(axis=2) < 17).mean(axis=1)
        best = np.argsort(agree)[-3:]
        if float(agree[best].min()) < 0.60:
            continue
        data = images[best].astype(np.float32)
        col = np.median(data, axis=0)
        stable = (np.ptp(data, axis=0).max(axis=2) < 22) & (col.max(axis=2) > 50)
        anchor = seed & (np.abs(b.astype(np.float32) - col).max(axis=2) < 18) & stable
        if int(anchor.sum()) < 400:
            continue
        score = int((np.abs(b[good].astype(np.float32) - col[good]).max(axis=1) < 16).sum())
        if score > bestscore:
            bestscore = score
            dominant = (col, stable)
        dist, ix = ndi.distance_transform_edt(~anchor, return_indices=True)
        same = np.abs(col - col[tuple(ix)]).max(axis=2) < 20
        ok = (stable & same) & (dist < 50)
        _, lab2 = cv2.connectedComponents(ok.astype(np.uint8))
        connected = np.bincount(lab2[anchor & ok], minlength=lab2.max() + 1)
        ok &= connected[lab2] > 30
        keep = ok & (center_z < 0.82 * d)
        core = cv2.morphologyEx(keep.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
        core = ndi.binary_fill_holes(core)
        if not keep.any():
            continue
        gap, near = ndi.distance_transform_edt(~keep, return_indices=True)
        valid = core | (gap < 13)
        reliable = stable & (dist < 28) & (col.max(axis=2) > 70)
        value = col[tuple(near)]
        value[reliable] = col[reliable]
        confidence = np.clip(1.0 - gap / 14.0, 0.0, 1.0)
        confidence[core] = 1.0
        confidence = cv2.GaussianBlur(confidence.astype(np.float32), (7, 7), 1.0)
        use = valid & (confidence > alpha) & (center_z < 0.91 * d)
        if excl_mask is not None:
            # Allow filling INSIDE excluded target mask from donor triplet (never using excluded pixels as seed/anchor!)
            pass
        filled[use] = value[use]
        alpha[use] = confidence[use]
        status[use] = 2
        status[use & (reliable | keep)] = 1
        for bi in best:
            used_triplet_frames.add(int(fits[int(bi)]["frame"]))
    return dominant, sorted(used_triplet_frames)


def build_isolated_c04m_atlas(
    seq_mmap: np.ndarray,
    center_z: np.ndarray,
    split: SampleSplit,
    params: dict[str, Any],
    center_rgb_override: np.ndarray | None = None,
    masked_target_exclusion: np.ndarray | None = None,
) -> dict[str, Any]:
    """Build strictly isolated C04M atlas using ONLY train_indices (filtered, never clamped).

    If `masked_target_exclusion` is provided, those pixels are strictly excluded from:
      - feature extraction (dilated by LK patch radius)
      - background support & material bank
      - seed/anchor regions for refine/extend
    allowing end-to-end zero-leakage testing where raw pixels inside the mask are corrupted.
    """
    raw_ix = c04m_raw_candidate_indices(
        split.center,
        step=int(params.get("candidate_offsets_step", 4)),
        max_off=int(params.get("candidate_offsets_max", 45)),
        min_abs=int(params.get("candidate_offsets_min_abs", 3)),
    )
    train_ix, dropped_ix = split.filter_train_candidates(raw_ix)
    split.assert_train_only([split.center] + train_ix, context=f"iso_c04m[{split.sample_id}]")

    # Hard input barrier: neutralize excluded/hidden target pixels BEFORE any pyramid, blur, or feature op
    # so hidden target ground-truth RGB can NEVER leak through multi-scale LK pyramids or spatial filters.
    excl = masked_target_exclusion.astype(bool) if masked_target_exclusion is not None else np.zeros(center_z.shape, dtype=bool)
    a = np.array(center_rgb_override if center_rgb_override is not None else seq_mmap[split.center], dtype=np.uint8)
    if np.any(excl):
        a = a.copy()
        a[excl] = 0
    seq_map = {int(j): np.array(seq_mmap[int(j)], dtype=np.uint8) for j in train_ix}
    frames_list = [seq_map[int(j)] for j in train_ix]

    modes, labels = compute_layers(center_z)
    tracks = _get_tracks(a, frames_list, params, feature_exclude_mask=excl)

    raw_results = []
    meta_records = []
    all_donor_frames: set[int] = set()

    for group, d in reversed(list(enumerate(modes[1:], 1))):
        layer = (labels == group) & (np.abs(center_z / d - 1.0) < 0.18)
        support = _erode(layer, 3) & ~_dil(excl, 3)
        fg = _components(center_z < d * 0.77, 300)
        if int(support.sum()) < 2000 or not fg.any():
            continue
        zone = _dil(fg, 8) & _dil(support, 64)
        zone[:12] = False
        zone[-12:] = False
        zone[:, :12] = False
        zone[:, -12:] = False
        y, x = np.where(zone)
        if len(x) < 50:
            continue

        sy, sx = np.where(support & _dil(zone, 24))
        if len(sy) == 0:
            continue

        def _vec(col: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
            lab = cv2.cvtColor(cv2.GaussianBlur(col, (3, 3), 0.9), cv2.COLOR_RGB2LAB)
            return np.column_stack([u / 50.0, v / 60.0, lab[u, v] / np.array([16.0, 7.0, 7.0])])

        material = cKDTree(_vec(a, sy, sx))
        candidates = []
        fit_logs = []
        for j, pair in zip(train_ix, tracks):
            ans = _fit(a, seq_map[int(j)], pair, support, params)
            if ans is None:
                continue
            col, near, stats = ans
            stats["frame"] = int(j)
            fit_logs.append(stats)
            all_donor_frames.add(int(j))
            err = np.abs(col.astype(np.int16) - a.astype(np.int16)).mean(axis=2)
            reachable, _ = _grow(col, near & _dil(layer, 68) & (col.max(axis=2) > 40), support & (err < 13))
            valid = reachable & ((err > 22) | ~fg)
            accepted = valid & zone & fg
            yy, xx = np.where(accepted)
            if len(yy) > 0:
                dist, _ = material.query(_vec(col, yy, xx), distance_upper_bound=1.1)
                valid[yy, xx] = np.isfinite(dist)
            vals = col[y, x].astype(np.int16)
            vals[~valid[y, x]] = -1000
            candidates.append(vals)

        if len(candidates) < 3:
            continue
        stack = np.stack(candidates)
        best = np.zeros(len(x), dtype=int)
        chosen = np.zeros((len(x), 3), dtype=np.float32)
        min_c = int(params.get("min_consensus_frames", 3))
        c_diff = int(params.get("consensus_diff_max", 16))
        for item in stack:
            diff = np.abs(stack - item).max(axis=2)
            yes = (diff < c_diff) & (item[None, :, 0] >= 0)
            count = yes.sum(axis=0)
            update = (count > best) & (count >= min_c)
            if update.any():
                chosen[update] = (stack[:, update] * yes[:, update, None]).sum(axis=0) / count[update, None]
                best[update] = count[update]
        c = a.copy()
        c[y, x] = chosen.clip(0, 255).astype(np.uint8)
        hit = np.zeros_like(zone, dtype=bool)
        hit[y, x] = best >= min_c
        agreed = hit & fg
        c[~agreed] = a[~agreed]
        bg = (layer & ~fg) & ~excl
        bridge = hit & ~fg & ~layer
        c[bridge] = chosen[bridge[y, x]].clip(0, 255).astype(np.uint8)
        _, edge = _grow(c, (bg | agreed | bridge) & zone, bg & _erode(layer, 1))
        consistent = _compatible(a, _erode(bg, 2) & _dil(zone, 20), c, agreed)
        diff = np.abs(c.astype(np.int16) - a.astype(np.int16)).mean(axis=2)
        distinct = cv2.blur(diff.astype(np.float32), (9, 9)) > 34
        real = _components(agreed & consistent & distinct, 48)
        _, comp = cv2.connectedComponents(real.astype(np.uint8))
        connected = np.bincount(comp[real & _dil(bg, 6)], minlength=comp.max() + 1)
        real &= connected[comp] >= 8
        real = _components(_dil(_erode(real, 2), 2) & real, 40)
        weight = cv2.GaussianBlur(real.astype(np.float32), (7, 7), 1.4) * real
        raw_results.append((float(d), c, weight, edge))
        meta_records.append({
            "depth": float(d),
            "layer": int(group),
            "fit_frames": [int(f["frame"]) for f in fit_logs],
            "fits": fit_logs,
            "accepted_auto_px": int(real.sum()),
        })

    if not raw_results:
        raw_results = [(float(modes[-1]), a.copy(), np.zeros_like(center_z, dtype=np.float32), np.zeros_like(center_z, dtype=bool))]
        meta_records = [{"depth": float(modes[-1]), "layer": len(modes) - 1, "fit_frames": [], "fits": [], "accepted_auto_px": 0}]

    # Refine stage (strict isolated port of C04M refine.py)
    colors = []
    weights = []
    types = []
    depths = []
    triplet_used_all: set[int] = set()

    for (d, b, w, _edge), mrec in zip(raw_results, meta_records):
        filled = b.copy()
        den = cv2.GaussianBlur((w > 0.35).astype(np.float32), (9, 9), 2)
        mu = cv2.GaussianBlur(b.astype(np.float32) * (w > 0.35)[:, :, None], (9, 9), 2) / np.maximum(den[:, :, None], 0.001)
        deviation = np.abs(b.astype(np.float32) - mu).max(axis=2)
        clean = (w > 0.4) & (deviation < 15) & (den > 0.58) & ~excl
        clean = cv2.morphologyEx(clean.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        _, cc, s, _ = cv2.connectedComponentsWithStats(clean)
        keep = (clean > 0) & (s[cc, 4] >= 70)
        smooth = cv2.GaussianBlur((keep & (deviation < 6)).astype(np.float32), (11, 11), 2)
        good = keep & (smooth > 0.55)
        _, cc, s, _ = cv2.connectedComponentsWithStats(good.astype(np.uint8))
        good &= s[cc, 4] > 75
        alpha = np.zeros_like(w, dtype=np.float32)
        status = np.zeros_like(w, dtype=np.uint8)
        if good.any():
            dist, ix = ndi.distance_transform_edt(~good, return_indices=True)
            size = s[cc[tuple(ix)], 4]
            cap = np.clip(np.sqrt(size) * 0.57, 4, 33)
            gap = np.clip(1.0 - dist / cap, 0.0, 1.0)
            strength = gap * gap * (3.0 - 2.0 * gap)
            alpha = (strength * (center_z < d * 0.81)).astype(np.float32)
            alpha = cv2.GaussianBlur(alpha, (7, 7), 1.3)
            filled = mu[tuple(ix)].clip(0, 255).astype(np.uint8)
            filled[good] = b[good]
            status[alpha > 0] = 2
            status[good] = 1

        dominant, trip_frames = _extend(seq_map, mrec["fits"], d, center_z, b, good, filled, alpha, status, excl_mask=excl)
        triplet_used_all.update(trip_frames)
        mrec["triplet_frames"] = trip_frames

        solid = (alpha > 0.75) & (filled.max(axis=2) > 55)
        _, bl, sz, _ = cv2.connectedComponentsWithStats(solid.astype(np.uint8))
        solid &= sz[bl, 4] > 900
        if solid.any():
            dist, nearest = ndi.distance_transform_edt(~solid, return_indices=True)
            conf = np.clip(1.0 - (dist - 13.0) / 30.0, 0.0, 1.0).astype(np.float32)
            conf *= cv2.GaussianBlur((center_z < d * 0.85).astype(np.float32), (21, 21), 4)
            replace = (conf > alpha) & (dist < 43.0)
            filled[replace] = filled[tuple(nearest)][replace]
            alpha[replace] = conf[replace]
            status[replace] = 2

        if dominant is not None:
            col, stable = dominant
            distance, _ = ndi.distance_transform_edt(~good, return_indices=True)
            uniform = cv2.blur(stable.astype(np.float32), (7, 7)) > 0.77
            same = np.abs(col - filled.astype(np.float32)).max(axis=2) < 25
            trusted = (stable & uniform) & (distance < 29) & (col.max(axis=2) > 62) & (alpha > 0.15)
            lock = trusted & same
            filled[lock] = col[lock].astype(np.uint8)
            status[lock] = 1
            alpha[lock] = np.maximum(alpha[lock], 0.94)

            mono = cv2.cvtColor(col.astype(np.uint8), cv2.COLOR_RGB2GRAY)
            lines = cv2.createLineSegmentDetector().detect(mono)[0]
            if lines is not None:
                Y, X = np.indices(alpha.shape)
                for x1, y1, x2, y2 in lines[:, 0]:
                    length = abs(y2 - y1)
                    if length < 54 or abs(x1 - x2) > 0.09 * length:
                        continue
                    delta = X - (x1 + (Y - y1) * (x2 - x1) / (y2 - y1))
                    band = (np.abs(delta) < 14) & (Y >= min(y1, y2) - 3) & (Y <= max(y1, y2) + 4)
                    if int((band & good).sum()) < 130 or float(np.mean(stable[band])) < 0.76:
                        continue
                    use = band & (alpha > 0.14) & stable & (col.max(axis=2) > 55) & same
                    filled[use] = col[use].astype(np.uint8)
                    status[use] = 1

        med = cv2.medianBlur(filled, 9)
        reject = (np.abs(filled.astype(np.int16) - med.astype(np.int16)).max(axis=2) > 27) & (alpha > 0.5)
        filled[reject] = med[reject]
        status[reject] = 2

        depths.append(d)
        colors.append(filled)
        weights.append(alpha)
        types.append(status)
        mrec["refined_wt_gt025_px"] = int((alpha > 0.25).sum())
        mrec["refined_real_type1_px"] = int(((alpha > 0.25) & (status == 1)).sum())
        mrec["refined_est_type2_px"] = int(((alpha > 0.25) & (status == 2)).sum())

    split.assert_train_only(sorted(all_donor_frames | triplet_used_all), context=f"donor_audit[{split.sample_id}]")
    return {
        "depth": np.array(depths, dtype=np.float64),
        "color": np.array(colors, dtype=np.uint8),
        "wt": np.array(weights, dtype=np.float32),
        "types": np.array(types, dtype=np.uint8),
        "meta": {
            "sample_id": split.sample_id,
            "center_frame": split.center,
            "raw_candidates_unclamped": raw_ix,
            "train_candidates_used": train_ix,
            "dropped_non_train_candidates": dropped_ix,
            "fit_donor_frames_used": sorted(all_donor_frames),
            "triplet_donor_frames_used": sorted(triplet_used_all),
            "modes": modes,
            "layers": meta_records,
        },
    }


def save_atlas_npz(path: Path, atlas: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path,
        depth=atlas["depth"],
        color=atlas["color"],
        wt=atlas["wt"],
        types=atlas["types"],
    )


def neighbor_same_layer_fill(
    center_rgb: np.ndarray,
    fill_mask: np.ndarray,
    visible_same_layer_bg: np.ndarray,
    radii: tuple[int, ...] = (15, 31, 51),
) -> np.ndarray:
    """Fair iterative expanding-radius Gaussian color diffusion baseline from visible same-layer BG ONLY."""
    out = center_rgb.copy()
    todo = fill_mask.astype(bool).copy()
    src_mask = visible_same_layer_bg.astype(bool) & ~fill_mask.astype(bool)
    if not np.any(todo) or not np.any(src_mask):
        return out
    base = center_rgb.astype(np.float32)
    valid = src_mask.astype(np.float32)
    filled = np.zeros_like(base)
    filled[src_mask] = base[src_mask]
    for r in radii:
        if not np.any(todo):
            break
        k = r if r % 2 == 1 else r + 1
        sigma = k / 3.0
        w_sum = cv2.GaussianBlur(valid, (k, k), sigma)
        c_sum = cv2.GaussianBlur(filled * valid[:, :, None], (k, k), sigma)
        can = todo & (w_sum > 1e-4)
        if np.any(can):
            est = np.clip(c_sum[can] / w_sum[can, None], 0, 255).astype(np.uint8)
            out[can] = est
            filled[can] = est.astype(np.float32)
            valid[can] = 1.0
            todo[can] = False
    if np.any(todo):
        med = np.median(center_rgb[src_mask], axis=0).astype(np.uint8)
        out[todo] = med
    return out


def solve_masked_known_bg_with_donors(
    center_rgb_masked: np.ndarray,
    seq_mmap: np.ndarray,
    center_z: np.ndarray,
    split: SampleSplit,
    masked_bg_mask: np.ndarray,
    layer_z_range: tuple[float, float],
    donor_frames: list[int],
    params: dict[str, Any],
) -> dict[str, Any]:
    """Predict a strictly HIDDEN known-background patch using ONLY:
      (a) neighbor_same_layer_fill (visible same-layer BG in center frame), and
      (b) train-only Live donor frames warped via BG-only alignment (STRICTLY excluding masked_bg_mask!).
    Zero pixels inside masked_bg_mask are read for features, alignment, color bias, or neighbor fill.
    """
    split.assert_train_only(donor_frames, context=f"masked_known_bg[{split.sample_id}]")
    H, W = center_z.shape
    # Hard input barrier: neutralize hidden patch BEFORE any pyramid/blur/feature/color op.
    c_safe = center_rgb_masked.copy()
    c_safe[masked_bg_mask] = 0
    z0, z1 = float(layer_z_range[0]), float(layer_z_range[1])
    same_layer_vis = (center_z >= z0) & (center_z <= z1) & ~masked_bg_mask
    # Eroded slightly away from foreground/depth edges for fair same-layer background
    nb_pred = neighbor_same_layer_fill(c_safe, masked_bg_mask, _erode(same_layer_vis, 1))

    # Build train-donor alignment strictly excluding masked_bg_mask (+ LK patch margin!)
    support = _erode(same_layer_vis, 2) & ~_dil(masked_bg_mask, 3)
    if len(donor_frames) == 0 or int(support.sum()) < 200:
        return {
            "neighbor_pred": nb_pred,
            "live_pred": c_safe.copy(),
            "live_valid": np.zeros((H, W), dtype=bool),
            "donor_frames_used": [],
            "donor_type": np.zeros((H, W), dtype=np.uint8),
            "n_candidates": 0,
            "reject_reason": "insufficient_support_or_donors",
        }

    frames_list = [np.array(seq_mmap[int(j)], dtype=np.uint8) for j in donor_frames]
    tracks = _get_tracks(c_safe, frames_list, params, feature_exclude_mask=masked_bg_mask)

    warped_stack = []
    valid_stack = []
    used_frames = []
    for j, b, pair in zip(donor_frames, frames_list, tracks):
        ans = _fit(c_safe, b, pair, support, params)
        if ans is None:
            continue
        col, near, _stats = ans
        ok = near & masked_bg_mask & (col.max(axis=2) > 12)
        if int(ok.sum()) == 0:
            continue
        warped_stack.append(col)
        valid_stack.append(ok)
        used_frames.append(int(j))

    if len(warped_stack) == 0:
        return {
            "neighbor_pred": nb_pred,
            "live_pred": center_rgb_masked.copy(),
            "live_valid": np.zeros((H, W), dtype=bool),
            "donor_frames_used": [],
            "donor_type": np.zeros((H, W), dtype=np.uint8),
            "n_candidates": 0,
            "reject_reason": "no_donor_aligned",
        }

    # Robust median fusion across aligned train donors (avoid All-NaN warning cleanly)
    ys, xs = np.where(masked_bg_mask)
    vals = np.full((len(warped_stack), len(ys), 3), np.nan, dtype=np.float32)
    for idx, (col, ok) in enumerate(zip(warped_stack, valid_stack)):
        m = ok[ys, xs]
        vals[idx, m] = col[ys[m], xs[m]].astype(np.float32)
    n_valid = np.sum(np.isfinite(vals[..., 0]), axis=0)
    min_req = 2 if len(warped_stack) >= 2 else 1
    live_ok_flat = n_valid >= min_req
    live_pred = center_rgb_masked.copy()
    live_valid = np.zeros((H, W), dtype=bool)
    donor_type = np.zeros((H, W), dtype=np.uint8)
    if np.any(live_ok_flat):
        med_ok = np.nanmedian(vals[:, live_ok_flat, :], axis=0)
        gy, gx = ys[live_ok_flat], xs[live_ok_flat]
        live_pred[gy, gx] = np.clip(med_ok, 0, 255).astype(np.uint8)
        live_valid[gy, gx] = True
        donor_type[gy, gx] = 1  # real donor observation

    return {
        "neighbor_pred": nb_pred,
        "live_pred": live_pred,
        "live_valid": live_valid,
        "donor_frames_used": used_frames,
        "donor_type": donor_type,
        "n_candidates": len(warped_stack),
        "reject_reason": None if np.any(live_valid) else "insufficient_donor_coverage",
    }
