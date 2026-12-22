"""Local planar/material background alignment & moving-foreground exclusion for AG-02F.

Preserves AG-02E's global sparse alignment (`align_holdout_ag02e_global`) for strict side-by-side
baseline comparison under identical frozen primary thresholds (`max_roi_nearest_inlier_px=120.0`,
`inliers>=18`, `reproj<=1.8px`, `fb<=1.0px`, `bg_mad<=14.0`).

Adds AG-02F's `align_holdout_local_planar_clahe` (SIFT coarse pre-alignment + local padded ROI
CLAHE static-background corners + FB-LK refinement + local co-visible exposure compensation) and
`build_moving_fg_exclusion_mask` (strictly excluding moving cheek, hair, collar, shoulders, garment,
and dynamic reflections in target frames without touching prediction errors).
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


def _dilate(m: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return m.astype(bool)
    return cv2.dilate(m.astype(np.uint8), np.ones((2 * r + 1, 2 * r + 1), np.uint8)) > 0


def _erode(m: np.ndarray, r: int) -> np.ndarray:
    return ~_dilate(~m.astype(bool), r)


def _components(m: np.ndarray, min_area: int) -> np.ndarray:
    n, lab, s, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    if n <= 1:
        return np.zeros_like(m, dtype=bool)
    return m & (s[:, 4][lab] >= min_area)


def _largest_component(m: np.ndarray) -> np.ndarray:
    n, lab, s, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    if n <= 1:
        return np.zeros_like(m, dtype=bool)
    areas = s[1:, 4]
    best = int(np.argmax(areas)) + 1
    return lab == best


def _fit_exposure_covisible(
    center_rgb: np.ndarray,
    warped_h: np.ndarray,
    covis_bg: np.ndarray,
) -> tuple[np.ndarray, float, float, list[float], list[float]]:
    c_px = center_rgb[covis_bg].astype(np.float32)
    h_px = warped_h[covis_bg].astype(np.float32)
    pre_mad = float(np.abs(c_px - h_px).mean())
    gains = np.ones(3, dtype=np.float32)
    biases = np.zeros(3, dtype=np.float32)
    for ch in range(3):
        hc, cc = h_px[:, ch], c_px[:, ch]
        std_h = float(np.std(hc))
        if std_h > 4.0:
            g = float(np.clip(np.cov(hc, cc)[0, 1] / (std_h * std_h + 1e-6), 0.75, 1.35))
            b = float(np.clip(np.median(cc - g * hc), -35.0, 35.0))
        else:
            g = 1.0
            b = float(np.clip(np.median(cc - hc), -35.0, 35.0))
        gains[ch], biases[ch] = g, b
    h_cc = np.clip(warped_h.astype(np.float32) * gains + biases, 0, 255).astype(np.uint8)
    post_mad = float(np.abs(c_px - h_cc[covis_bg].astype(np.float32)).mean())
    return (
        h_cc,
        pre_mad,
        post_mad,
        [round(float(x), 4) for x in gains],
        [round(float(x), 2) for x in biases],
    )


def _evaluate_ransac_and_warp(
    center_rgb: np.ndarray,
    holdout_rgb: np.ndarray,
    p_cand: np.ndarray,
    q_cand: np.ndarray,
    fb_cand: np.ndarray,
    roi_mask: np.ndarray,
    exposure_bg_mask: np.ndarray,
    gate: dict[str, Any],
) -> dict[str, Any]:
    H, W = center_rgb.shape[:2]
    if len(p_cand) < int(gate.get("min_inliers", 18)):
        return {"evaluable": False, "reason": f"too_few_fb_tracks({len(p_cand)})", "n_inliers": 0}

    mat, inl = cv2.estimateAffinePartial2D(
        p_cand,
        q_cand,
        method=cv2.RANSAC,
        ransacReprojThreshold=float(gate.get("ransac_reproj_thresh_px", 2.5)),
        maxIters=2500,
    )
    if mat is None or inl is None:
        return {"evaluable": False, "reason": "ransac_failed", "n_inliers": 0}
    inm = inl[:, 0] > 0
    n_inl = int(inm.sum())
    inl_ratio = float(inm.mean())
    p_in, q_in, fb_in = p_cand[inm], q_cand[inm], fb_cand[inm]

    if n_inl < int(gate.get("min_inliers", 18)):
        return {"evaluable": False, "reason": f"low_inliers({n_inl})", "n_inliers": n_inl}
    if inl_ratio < float(gate.get("min_inlier_ratio", 0.30)):
        return {"evaluable": False, "reason": f"low_inlier_ratio({inl_ratio:.2f})", "n_inliers": n_inl}
    spread = float(np.ptp(p_in, axis=0).min())
    if spread < float(gate.get("min_spread_px", 48.0)):
        return {"evaluable": False, "reason": f"narrow_spread({spread:.1f}px)", "n_inliers": n_inl}

    p_pred = (mat[:, :2] @ p_in.T).T + mat[:, 2]
    reproj = np.linalg.norm(p_pred - q_in, axis=1)
    reproj_med = float(np.median(reproj))
    reproj_p90 = float(np.percentile(reproj, 90))
    fb_med = float(np.median(fb_in))
    if reproj_med > float(gate.get("max_reproj_med_px", 1.8)):
        return {
            "evaluable": False,
            "reason": f"high_reproj_err({reproj_med:.2f}px)",
            "n_inliers": n_inl,
            "reproj_med_px": round(reproj_med, 3),
        }
    if fb_med > float(gate.get("max_fb_med_px", 1.0)):
        return {
            "evaluable": False,
            "reason": f"high_fb_err({fb_med:.2f}px)",
            "n_inliers": n_inl,
            "fb_med_px": round(fb_med, 3),
        }

    inlier_canvas = np.zeros((H, W), dtype=np.uint8)
    ix = np.clip(p_in[:, 0].round().astype(int), 0, W - 1)
    iy = np.clip(p_in[:, 1].round().astype(int), 0, H - 1)
    inlier_canvas[iy, ix] = 1
    dt = cv2.distanceTransform(1 - inlier_canvas, cv2.DIST_L2, 5)
    roi_nearest_med = float(np.median(dt[roi_mask])) if np.any(roi_mask) else 999.0
    if roi_nearest_med > float(gate.get("max_roi_nearest_inlier_px", 120.0)):
        return {
            "evaluable": False,
            "reason": f"weak_spatial_support({roi_nearest_med:.1f}px)",
            "n_inliers": n_inl,
            "reproj_med_px": round(reproj_med, 3),
            "fb_med_px": round(fb_med, 3),
            "roi_nearest_inlier_px": round(roi_nearest_med, 1),
        }

    warped_h = cv2.warpAffine(holdout_rgb, mat, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    valid_h = cv2.warpAffine(np.ones((H, W), dtype=np.uint8) * 255, mat, (W, H), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP) > 127

    covis_bg = exposure_bg_mask & valid_h & (warped_h.max(axis=2) > 10)
    if int(covis_bg.sum()) < int(gate.get("min_covisible_color_px", 200)):
        return {"evaluable": False, "reason": "insufficient_covisible_bg_for_exposure", "n_inliers": n_inl}

    h_cc, pre_mad, post_mad, gains, biases = _fit_exposure_covisible(center_rgb, warped_h, covis_bg)
    if post_mad > float(gate.get("max_static_bg_mad", 14.0)):
        return {
            "evaluable": False,
            "reason": f"high_static_bg_mad({post_mad:.2f})",
            "n_inliers": n_inl,
            "reproj_med_px": round(reproj_med, 3),
            "fb_med_px": round(fb_med, 3),
            "roi_nearest_inlier_px": round(roi_nearest_med, 1),
            "static_bg_mad_post": round(post_mad, 2),
        }

    return {
        "evaluable": True,
        "reason": "ok",
        "matrix_c2h": mat,
        "inlier_xy_c": p_in,
        "n_inliers": n_inl,
        "inlier_ratio": round(inl_ratio, 3),
        "spread_px": round(spread, 1),
        "reproj_med_px": round(reproj_med, 3),
        "reproj_p90_px": round(reproj_p90, 3),
        "fb_med_px": round(fb_med, 3),
        "roi_nearest_inlier_px": round(roi_nearest_med, 1),
        "covisible_bg_px": int(covis_bg.sum()),
        "exposure_gains": gains,
        "exposure_biases": biases,
        "static_bg_mad_pre": round(pre_mad, 2),
        "static_bg_mad_post": round(post_mad, 2),
        "warped_holdout_cc": h_cc,
        "valid_holdout": valid_h,
    }


def align_holdout_ag02e_global(
    center_rgb: np.ndarray,
    holdout_rgb: np.ndarray,
    static_bg_support: np.ndarray,
    target_exclude_mask: np.ndarray,
    roi_mask: np.ndarray,
    gate: dict[str, Any],
) -> dict[str, Any]:
    """Exact AG-02E global sparse Shi-Tomasi + direct FB-LK baseline."""
    r_dil = int(gate.get("excl_dilate_px", 6))
    lk_ws = int(gate.get("lk_win_size", 21))
    feat_excl = _dilate(target_exclude_mask, max(r_dil, lk_ws // 2 + 2))
    allowed = static_bg_support & ~feat_excl
    if int(allowed.sum()) < int(gate.get("min_features_outside_roi", 120)):
        return {"evaluable": False, "reason": "insufficient_bg_support_pixels", "n_inliers": 0}

    # Hard input barrier: neutralize excluded target ROI pixels on center BEFORE LK pyramid
    c_safe = center_rgb.copy()
    c_safe[target_exclude_mask.astype(bool)] = int(np.median(center_rgb[allowed])) if np.any(allowed) else 0
    g_c = cv2.cvtColor(c_safe, cv2.COLOR_RGB2GRAY)
    g_h = cv2.cvtColor(holdout_rgb, cv2.COLOR_RGB2GRAY)
    pts_c = cv2.goodFeaturesToTrack(g_c, 2500, 0.002, 5, mask=allowed.astype(np.uint8) * 255, blockSize=5)
    if pts_c is None or len(pts_c) < int(gate.get("min_inliers", 18)):
        return {"evaluable": False, "reason": "too_few_features_outside_roi", "n_inliers": 0}

    opt = dict(winSize=(lk_ws, lk_ws), maxLevel=int(gate.get("lk_max_level", 4)))
    pts_h, ok_f, _ = cv2.calcOpticalFlowPyrLK(g_c, g_h, pts_c, None, **opt)
    pts_b, ok_b, _ = cv2.calcOpticalFlowPyrLK(g_h, g_c, pts_h, None, **opt)
    fb_err = np.linalg.norm(pts_b[:, 0] - pts_c[:, 0], axis=1)
    good = (ok_f * ok_b)[:, 0].astype(bool) & (fb_err < float(gate.get("lk_fb_max_px", 1.25)))
    return _evaluate_ransac_and_warp(
        center_rgb, holdout_rgb, pts_c[good, 0], pts_h[good, 0], fb_err[good], roi_mask, allowed, gate
    )


def align_holdout_local_planar_clahe(
    center_rgb: np.ndarray,
    holdout_rgb: np.ndarray,
    static_bg_support: np.ndarray,
    target_exclude_mask: np.ndarray,
    roi_xyxy: list[int],
    gate: dict[str, Any],
    loc_params: dict[str, Any],
) -> dict[str, Any]:
    """AG-02F SIFT coarse + local padded CLAHE static-background corners + FB-LK refinement."""
    H, W = center_rgb.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in roi_xyxy]
    roi_mask = np.zeros((H, W), dtype=bool)
    roi_mask[max(0, y0) : min(H, y1), max(0, x0) : min(W, x1)] = True

    sift_excl = _dilate(target_exclude_mask, int(loc_params.get("sift_excl_dilate_px", 12)))
    allowed_glob = static_bg_support & ~sift_excl
    if int(allowed_glob.sum()) < int(gate.get("min_features_outside_roi", 120)):
        return {"evaluable": False, "reason": "insufficient_bg_support_pixels", "n_inliers": 0}

    pad = int(loc_params.get("local_pad_px", 160))
    loc_win = np.zeros((H, W), dtype=bool)
    loc_win[max(0, y0 - pad) : min(H, y1 + pad), max(0, x0 - pad) : min(W, x1 + pad)] = True
    loc_excl = _dilate(target_exclude_mask, int(loc_params.get("excl_dilate_px", 8)))
    allowed_loc = static_bg_support & ~loc_excl & loc_win
    if int(allowed_loc.sum()) < 200:
        # Fall back to broader allowed region (still strictly outside ROI!)
        allowed_loc = allowed_glob

    # Hard input barrier: neutralize excluded target ROI pixels on center BEFORE CLAHE/SIFT/LK pyramids
    c_safe = center_rgb.copy()
    c_safe[target_exclude_mask.astype(bool)] = int(np.median(center_rgb[allowed_loc])) if np.any(allowed_loc) else 0
    g_c = cv2.cvtColor(c_safe, cv2.COLOR_RGB2GRAY)
    g_h = cv2.cvtColor(holdout_rgb, cv2.COLOR_RGB2GRAY)

    # Stage 1: coarse SIFT pre-alignment on global static background OUTSIDE target ROI
    cla_c0 = cv2.createCLAHE(clipLimit=float(loc_params.get("clahe_coarse_clip", 3.0)), tileGridSize=(8, 8)).apply(g_c)
    cla_h0 = cv2.createCLAHE(clipLimit=float(loc_params.get("clahe_coarse_clip", 3.0)), tileGridSize=(8, 8)).apply(g_h)
    sift = cv2.SIFT_create(
        nfeatures=int(loc_params.get("sift_nfeatures", 2200)),
        contrastThreshold=float(loc_params.get("sift_contrast_threshold", 0.02)),
    )
    kp1, des1 = sift.detectAndCompute(cla_c0, allowed_glob.astype(np.uint8) * 255)
    kp2, des2 = sift.detectAndCompute(cla_h0, None)
    if des1 is None or des2 is None or len(kp1) < 10 or len(kp2) < 10:
        return {"evaluable": False, "reason": "sift_too_few_keypoints", "n_inliers": 0}
    matches = cv2.BFMatcher(cv2.NORM_L2).knnMatch(des1, des2, k=2)
    ratio = float(loc_params.get("sift_ratio", 0.78))
    good_s = [m for m, n in matches if m.distance < ratio * n.distance]
    if len(good_s) < int(loc_params.get("sift_min_good", 10)):
        return {"evaluable": False, "reason": f"sift_too_few_matches({len(good_s)})", "n_inliers": 0}
    ps = np.float32([kp1[m.queryIdx].pt for m in good_s])
    qs = np.float32([kp2[m.trainIdx].pt for m in good_s])
    mat0, inl0 = cv2.estimateAffinePartial2D(
        ps, qs, method=cv2.RANSAC, ransacReprojThreshold=float(loc_params.get("sift_ransac_thresh_px", 4.0)), maxIters=2500
    )
    if mat0 is None or inl0 is None or int(inl0.sum()) < 8:
        return {"evaluable": False, "reason": "sift_ransac_failed", "n_inliers": 0}

    # Stage 2: warp holdout frame coarsely into center coords, then refine with local CLAHE corners + FB-LK
    h_pre = cv2.warpAffine(g_h, mat0, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    tile = int(loc_params.get("clahe_local_tile", 12))
    cla_loc = cv2.createCLAHE(clipLimit=float(loc_params.get("clahe_local_clip", 4.0)), tileGridSize=(tile, tile)).apply(g_c)
    pts_loc = cv2.goodFeaturesToTrack(
        cla_loc,
        int(loc_params.get("corner_max", 700)),
        float(loc_params.get("corner_quality", 0.0004)),
        float(loc_params.get("corner_min_dist", 4)),
        mask=allowed_loc.astype(np.uint8) * 255,
        blockSize=5,
    )
    if pts_loc is None or len(pts_loc) < int(gate.get("min_inliers", 18)):
        return {"evaluable": False, "reason": "too_few_local_clahe_corners", "n_inliers": 0}

    ws = int(loc_params.get("lk_win_size", 17))
    opt = dict(winSize=(ws, ws), maxLevel=int(loc_params.get("lk_max_level", 3)))
    p_f, ok_f, _ = cv2.calcOpticalFlowPyrLK(g_c, h_pre, pts_loc, None, **opt)
    p_b, ok_b, _ = cv2.calcOpticalFlowPyrLK(h_pre, g_c, p_f, None, **opt)
    fb_err = np.linalg.norm(p_b[:, 0] - pts_loc[:, 0], axis=1)

    M3 = np.vstack([mat0, [0.0, 0.0, 1.0]])
    q_orig = (M3[:2, :2] @ p_f[:, 0].T).T + M3[:2, 2]
    ok_m = (
        (ok_f * ok_b)[:, 0].astype(bool)
        & (fb_err < float(loc_params.get("lk_fb_max_px", 1.0)))
        & (q_orig[:, 0] >= 0)
        & (q_orig[:, 0] < W)
        & (q_orig[:, 1] >= 0)
        & (q_orig[:, 1] < H)
    )
    return _evaluate_ransac_and_warp(
        center_rgb, holdout_rgb, pts_loc[ok_m, 0], q_orig[ok_m], fb_err[ok_m], roi_mask, allowed_loc, gate
    )


def build_moving_fg_exclusion_mask(
    center_rgb: np.ndarray,
    center_z: np.ndarray,
    d_layer: float,
    h_cc: np.ndarray,
    valid_h: np.ndarray,
    fg_params: dict[str, Any],
) -> dict[str, np.ndarray]:
    """Identify moving foreground (cheek, hair, collar, shoulders, garment) + dynamic reflections
    in aligned target frame `h_cc`, strictly WITHOUT touching prediction outputs or errors.
    """
    H, W = center_z.shape
    min_comp = int(fg_params.get("min_fg_component_px", 300))
    fg_all_center = _components(center_z < d_layer * 0.77, min_comp)
    primary_z = center_z < d_layer * float(fg_params.get("primary_fg_z_ratio", 0.55))
    primary_fg = _largest_component(_components(primary_z, min_comp))
    if not np.any(primary_fg):
        primary_fg = _largest_component(fg_all_center)

    # Track moving primary subject rigidly via SIFT inside primary_fg
    g_c = cv2.cvtColor(center_rgb, cv2.COLOR_RGB2GRAY)
    g_h = cv2.cvtColor(h_cc, cv2.COLOR_RGB2GRAY)
    warped_fg_sil = np.zeros((H, W), dtype=bool)
    fg_shift_xy = (0.0, 0.0)
    fg_inl_cnt = 0

    if int(primary_fg.sum()) >= 200:
        sift = cv2.SIFT_create(
            nfeatures=int(fg_params.get("sift_nfeatures", 1800)),
            contrastThreshold=float(fg_params.get("sift_contrast", 0.015)),
        )
        kp1, d1 = sift.detectAndCompute(g_c, primary_fg.astype(np.uint8) * 255)
        kp2, d2 = sift.detectAndCompute(g_h, valid_h.astype(np.uint8) * 255)
        if d1 is not None and d2 is not None and len(kp1) >= 8 and len(kp2) >= 8:
            matches = cv2.BFMatcher(cv2.NORM_L2).knnMatch(d1, d2, k=2)
            ratio = float(fg_params.get("sift_ratio", 0.80))
            good = [m for m, n in matches if m.distance < ratio * n.distance]
            if len(good) >= int(fg_params.get("fg_min_inliers", 10)):
                p = np.float32([kp1[m.queryIdx].pt for m in good])
                q = np.float32([kp2[m.trainIdx].pt for m in good])
                mf, inl = cv2.estimateAffinePartial2D(
                    p,
                    q,
                    method=cv2.RANSAC,
                    ransacReprojThreshold=float(fg_params.get("fg_ransac_thresh_px", 4.5)),
                    maxIters=2000,
                )
                if mf is not None and inl is not None and int(inl.sum()) >= int(fg_params.get("fg_min_inliers", 10)):
                    fg_inl_cnt = int(inl.sum())
                    fg_shift_xy = (round(float(mf[0, 2]), 2), round(float(mf[1, 2]), 2))
                    warped_fg_sil = cv2.warpAffine(primary_fg.astype(np.uint8) * 255, mf, (W, H), flags=cv2.INTER_NEAREST) > 127

    if not np.any(warped_fg_sil):
        warped_fg_sil = primary_fg.copy()

    sil_dil = _dilate(warped_fg_sil, int(fg_params.get("fg_sil_dilate_px", 3)))
    env = _dilate(warped_fg_sil, int(fg_params.get("fg_envelope_pad_px", 12)))
    other_fg = _dilate(fg_all_center & ~primary_fg, 6)

    # Dark garment / hair / hanging coat pixels inside foreground motion envelopes
    dark_thr = float(fg_params.get("dark_fg_max_rgb", 52.0))
    dark_h = h_cc.max(axis=2) < dark_thr
    dark_garment = (env | other_fg) & dark_h & valid_h

    # Human cheek / jaw / ear skin pixels inside head motion envelope (chrominance keeps wood door safe!)
    yc = cv2.cvtColor(h_cc, cv2.COLOR_RGB2YCrCb)
    rb = h_cc[:, :, 0].astype(np.int16) - h_cc[:, :, 2].astype(np.int16)
    skin_cand = (
        (yc[:, :, 1] >= int(fg_params.get("skin_cr_min", 130)))
        & (yc[:, :, 1] <= int(fg_params.get("skin_cr_max", 153)))
        & (yc[:, :, 2] >= int(fg_params.get("skin_cb_min", 105)))
        & (yc[:, :, 2] <= int(fg_params.get("skin_cb_max", 135)))
        & (rb >= int(fg_params.get("skin_rb_min", 12)))
        & (rb <= int(fg_params.get("skin_rb_max", 65)))
        & (h_cc[:, :, 2] >= int(fg_params.get("skin_b_min", 55)))
    )
    skin_cheek = env & skin_cand & valid_h

    # White shirt collar bridge ONLY in narrow neck band bridging skin_cheek & dark_garment
    col_bright = h_cc.mean(axis=2) >= float(fg_params.get("collar_bright_min", 150.0))
    col_neutral = np.abs(rb) <= int(fg_params.get("collar_rb_max", 18))
    br = int(fg_params.get("collar_bridge_px", 10))
    collar_bridge = env & col_bright & col_neutral & _dilate(skin_cheek, br) & _dilate(dark_garment, br) & valid_h

    # Dynamic specular highlights / reflections along moving boundaries
    diff_h = np.abs(h_cc.astype(np.float32) - center_rgb.astype(np.float32)).mean(axis=2)
    spec_diff = float(fg_params.get("dynamic_spec_diff_min", 42.0))
    spec_br = float(fg_params.get("dynamic_spec_bright_min", 195.0))
    dynamic_spec = (env | other_fg) & (h_cc.max(axis=2) >= spec_br) & (diff_h >= spec_diff) & valid_h

    halo_r = int(fg_params.get("fg_edge_halo_px", 2))
    union_raw = sil_dil | dark_garment | skin_cheek | collar_bridge | dynamic_spec
    union_fg_excl = _dilate(union_raw, halo_r) & valid_h

    return {
        "warped_fg_sil": sil_dil,
        "dark_garment": dark_garment,
        "skin_cheek": skin_cheek,
        "collar_bridge": collar_bridge,
        "dynamic_spec": dynamic_spec,
        "union_fg_excl": union_fg_excl,
        "fg_inliers": fg_inl_cnt,
        "fg_shift_xy": fg_shift_xy,
    }
