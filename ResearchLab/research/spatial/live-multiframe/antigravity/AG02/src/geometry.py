"""Robust Homography vs Fundamental Matrix geometry & depth-stratified parallax diagnostics."""
from __future__ import annotations

import math
from typing import Any

import numpy as np


def _normalize_points(pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mean = pts.mean(axis=0)
    centered = pts - mean
    rms = float(np.sqrt(np.mean(np.sum(centered * centered, axis=1))))
    scale = math.sqrt(2.0) / max(rms, 1e-8)
    T = np.array(
        [[scale, 0.0, -scale * mean[0]], [0.0, scale, -scale * mean[1]], [0.0, 0.0, 1.0]],
        dtype=np.float64,
    )
    pts_h = np.concatenate([pts.astype(np.float64), np.ones((len(pts), 1), dtype=np.float64)], axis=1)
    norm_h = (T @ pts_h.T).T
    return norm_h[:, :2], T


def fit_homography_dlt(pts0: np.ndarray, pts1: np.ndarray) -> np.ndarray | None:
    if len(pts0) < 4:
        return None
    p0, T0 = _normalize_points(pts0)
    p1, T1 = _normalize_points(pts1)
    n = len(p0)
    A = np.zeros((2 * n, 9), dtype=np.float64)
    x0, y0 = p0[:, 0], p0[:, 1]
    x1, y1 = p1[:, 0], p1[:, 1]
    A[0::2, 0] = -x0
    A[0::2, 1] = -y0
    A[0::2, 2] = -1.0
    A[0::2, 6] = x1 * x0
    A[0::2, 7] = x1 * y0
    A[0::2, 8] = x1
    A[1::2, 3] = -x0
    A[1::2, 4] = -y0
    A[1::2, 5] = -1.0
    A[1::2, 6] = y1 * x0
    A[1::2, 7] = y1 * y0
    A[1::2, 8] = y1
    try:
        _, _, vt = np.linalg.svd(A)
    except np.linalg.LinAlgError:
        return None
    Hn = vt[-1].reshape(3, 3)
    try:
        H = np.linalg.inv(T1) @ Hn @ T0
    except np.linalg.LinAlgError:
        return None
    if abs(H[2, 2]) < 1e-12:
        return None
    return H / H[2, 2]


def apply_homography(H: np.ndarray, pts: np.ndarray) -> np.ndarray:
    pts_h = np.concatenate([pts.astype(np.float64), np.ones((len(pts), 1), dtype=np.float64)], axis=1)
    proj = (H @ pts_h.T).T
    denom = np.where(np.abs(proj[:, 2:3]) < 1e-12, 1e-12, proj[:, 2:3])
    return proj[:, :2] / denom


def homography_symmetric_error(H: np.ndarray, pts0: np.ndarray, pts1: np.ndarray) -> np.ndarray:
    p1_hat = apply_homography(H, pts0)
    e_fwd = np.linalg.norm(pts1 - p1_hat, axis=1)
    try:
        H_inv = np.linalg.inv(H)
        p0_hat = apply_homography(H_inv, pts1)
        e_bwd = np.linalg.norm(pts0 - p0_hat, axis=1)
        return 0.5 * (e_fwd + e_bwd)
    except np.linalg.LinAlgError:
        return e_fwd


def ransac_homography(
    pts0: np.ndarray,
    pts1: np.ndarray,
    thresh_px: float = 1.5,
    max_iters: int = 500,
    seed: int = 42,
) -> tuple[np.ndarray | None, np.ndarray, np.ndarray]:
    n = len(pts0)
    if n < 4:
        return None, np.zeros(n, dtype=bool), np.full(n, np.inf, dtype=np.float64)

    rng = np.random.default_rng(seed)
    best_inliers = np.zeros(n, dtype=bool)
    best_score = -1.0
    best_H = None

    for _ in range(max_iters):
        idx = rng.choice(n, size=4, replace=False)
        H = fit_homography_dlt(pts0[idx], pts1[idx])
        if H is None:
            continue
        errs = homography_symmetric_error(H, pts0, pts1)
        inliers = errs < thresh_px
        # MSAC score (robust to threshold boundary)
        score = float(np.sum(np.maximum(0.0, 1.0 - (errs / thresh_px) ** 2)))
        if score > best_score:
            best_score = score
            best_inliers = inliers
            best_H = H

    if best_H is None or int(best_inliers.sum()) < 4:
        return None, np.zeros(n, dtype=bool), np.full(n, np.inf, dtype=np.float64)

    # Refit on all inliers
    H_refit = fit_homography_dlt(pts0[best_inliers], pts1[best_inliers])
    if H_refit is not None:
        best_H = H_refit
    errs = homography_symmetric_error(best_H, pts0, pts1)
    best_inliers = errs < thresh_px
    return best_H, best_inliers, errs


def fit_fundamental_8pt(pts0: np.ndarray, pts1: np.ndarray) -> np.ndarray | None:
    if len(pts0) < 8:
        return None
    p0, T0 = _normalize_points(pts0)
    p1, T1 = _normalize_points(pts1)
    x0, y0 = p0[:, 0], p0[:, 1]
    x1, y1 = p1[:, 0], p1[:, 1]
    A = np.stack(
        [x1 * x0, x1 * y0, x1, y1 * x0, y1 * y0, y1, x0, y0, np.ones_like(x0)],
        axis=1,
    )
    try:
        _, _, vt = np.linalg.svd(A)
        F = vt[-1].reshape(3, 3)
        u, s, vt2 = np.linalg.svd(F)
        s[2] = 0.0
        F_rank2 = u @ np.diag(s) @ vt2
        F_denorm = T1.T @ F_rank2 @ T0
    except np.linalg.LinAlgError:
        return None
    norm = float(np.linalg.norm(F_denorm))
    if norm < 1e-12:
        return None
    return F_denorm / norm


def sampson_error(F: np.ndarray, pts0: np.ndarray, pts1: np.ndarray) -> np.ndarray:
    p0_h = np.concatenate([pts0.astype(np.float64), np.ones((len(pts0), 1))], axis=1)
    p1_h = np.concatenate([pts1.astype(np.float64), np.ones((len(pts1), 1))], axis=1)
    Fp0 = (F @ p0_h.T).T
    Ftp1 = (F.T @ p1_h.T).T
    num = np.sum(p1_h * Fp0, axis=1) ** 2
    den = Fp0[:, 0] ** 2 + Fp0[:, 1] ** 2 + Ftp1[:, 0] ** 2 + Ftp1[:, 1] ** 2
    den = np.where(den < 1e-12, 1e-12, den)
    return np.sqrt(num / den)


def ransac_fundamental(
    pts0: np.ndarray,
    pts1: np.ndarray,
    thresh_px: float = 1.0,
    max_iters: int = 700,
    seed: int = 123,
) -> tuple[np.ndarray | None, np.ndarray, np.ndarray]:
    n = len(pts0)
    if n < 8:
        return None, np.zeros(n, dtype=bool), np.full(n, np.inf, dtype=np.float64)

    rng = np.random.default_rng(seed)
    best_inliers = np.zeros(n, dtype=bool)
    best_score = -1.0
    best_F = None

    for _ in range(max_iters):
        idx = rng.choice(n, size=8, replace=False)
        F = fit_fundamental_8pt(pts0[idx], pts1[idx])
        if F is None:
            continue
        errs = sampson_error(F, pts0, pts1)
        score = float(np.sum(np.maximum(0.0, 1.0 - (errs / thresh_px) ** 2)))
        if score > best_score:
            best_score = score
            best_inliers = errs < thresh_px
            best_F = F

    if best_F is None or int(best_inliers.sum()) < 8:
        return None, np.zeros(n, dtype=bool), np.full(n, np.inf, dtype=np.float64)

    F_refit = fit_fundamental_8pt(pts0[best_inliers], pts1[best_inliers])
    if F_refit is not None:
        errs_refit = sampson_error(F_refit, pts0, pts1)
        score_refit = float(np.sum(np.maximum(0.0, 1.0 - (errs_refit / thresh_px) ** 2)))
        if score_refit >= best_score * 0.95:
            best_F = F_refit

    errs = sampson_error(best_F, pts0, pts1)
    best_inliers = errs < thresh_px
    return best_F, best_inliers, errs


def compute_gric(errors: np.ndarray, sigma: float, d: int, k: int, r: int = 4) -> float:
    """Torr's Geometric Robust Information Criterion (lower is better)."""
    n = len(errors)
    if n == 0:
        return float("inf")
    lam1 = math.log(float(r))
    lam2 = math.log(float(r * n))
    cap = 2.0 * (r - d)
    rho = np.minimum((errors * errors) / (sigma * sigma), cap)
    return float(np.sum(rho) + lam1 * d * n + lam2 * k)


def spearman_rank_corr(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) < 8:
        return 0.0
    ra = np.argsort(np.argsort(a)).astype(np.float64)
    rb = np.argsort(np.argsort(b)).astype(np.float64)
    ra -= ra.mean()
    rb -= rb.mean()
    den = float(np.sqrt(np.sum(ra * ra) * np.sum(rb * rb)))
    if den < 1e-12:
        return 0.0
    return float(np.sum(ra * rb) / den)


def analyze_frame_pair_geometry(
    pts0: np.ndarray,
    pts1: np.ndarray,
    width: int,
    height: int,
    inv_depth_at_pts0: np.ndarray | None = None,
    h_thresh_px: float = 1.5,
    f_thresh_px: float = 1.0,
    gric_sigma: float = 0.8,
) -> dict[str, Any]:
    """Compare global Homography vs Epipolar Fundamental model + depth-stratified parallax."""
    n = len(pts0)
    if n < 16:
        return {"valid": False, "reason": "too_few_tracks", "n_tracks": n}

    flow = pts1 - pts0
    flow_mag = np.linalg.norm(flow, axis=1)

    H, h_inl, h_err = ransac_homography(pts0, pts1, thresh_px=h_thresh_px)
    F, f_inl, f_err = ransac_fundamental(pts0, pts1, thresh_px=f_thresh_px)
    if H is None:
        return {"valid": False, "reason": "homography_failed", "n_tracks": n}

    res_vec = pts1 - apply_homography(H, pts0)
    res_mag = np.linalg.norm(res_vec, axis=1)

    # Estimate scale factor of H (zoom/EIS indicator)
    det_upper = float(H[0, 0] * H[1, 1] - H[0, 1] * H[1, 0])
    h_scale = math.sqrt(abs(det_upper)) if abs(det_upper) > 1e-9 else 1.0

    # Dynamic outliers: points that fail F (cannot be explained by rigid camera motion)
    if F is not None:
        gric_h = compute_gric(h_err, sigma=gric_sigma, d=2, k=8)
        gric_f = compute_gric(f_err, sigma=gric_sigma, d=3, k=7)
        gric_diff = gric_h - gric_f  # > 0 favors non-planar F over planar/rotational H
        f_inlier_ratio = float(f_inl.mean())
        dynamic_outlier_ratio = float(1.0 - f_inlier_ratio)
        static_mask = f_inl
    else:
        gric_h = compute_gric(h_err, sigma=gric_sigma, d=2, k=8)
        gric_f = float("inf")
        gric_diff = -1.0
        f_inlier_ratio = 0.0
        dynamic_outlier_ratio = 1.0
        static_mask = h_inl

    static_res_mag = res_mag[static_mask] if int(static_mask.sum()) >= 8 else res_mag
    static_h_err_med = float(np.median(static_res_mag))
    static_h_err_p90 = float(np.percentile(static_res_mag, 90))
    static_f_err_med = float(np.median(f_err[static_mask])) if F is not None and int(static_mask.sum()) >= 8 else float("nan")

    # Depth-stratified near-vs-far parallax on static (F-inlier) tracks
    nf_vec = np.array([0.0, 0.0], dtype=np.float64)
    nf_mag_px = 0.0
    nf_pct_w = 0.0
    nf_pct_h = 0.0
    depth_corr = 0.0
    loo_min_nf_px = 0.0
    non_radial_ratio = 0.0

    if inv_depth_at_pts0 is not None and int(static_mask.sum()) >= 24:
        s_pts = pts0[static_mask]
        s_res = res_vec[static_mask]
        s_dep = inv_depth_at_pts0[static_mask]

        q25, q75 = np.percentile(s_dep, [25, 75])
        near_m = s_dep >= q75
        far_m = s_dep <= q25
        if int(near_m.sum()) >= 6 and int(far_m.sum()) >= 6:
            near_med = np.median(s_res[near_m], axis=0)
            far_med = np.median(s_res[far_m], axis=0)
            nf_vec = near_med - far_med
            nf_mag_px = float(np.linalg.norm(nf_vec))
            nf_pct_w = 100.0 * abs(float(nf_vec[0])) / max(1.0, float(width))
            nf_pct_h = 100.0 * abs(float(nf_vec[1])) / max(1.0, float(height))

            if nf_mag_px > 1e-6:
                u_dir = nf_vec / nf_mag_px
                proj = s_res @ u_dir
                depth_corr = spearman_rank_corr(proj, s_dep)

                # Leave-one-quadrant-out stability check (guards against localized moving blob!)
                cx_mid, cy_mid = 0.5 * width, 0.5 * height
                quads = (s_pts[:, 0] >= cx_mid).astype(int) + 2 * (s_pts[:, 1] >= cy_mid).astype(int)
                loo_vals = []
                for q in range(4):
                    keep = quads != q
                    if int(keep.sum()) >= 16:
                        kd = s_dep[keep]
                        kr = s_res[keep]
                        kq25, kq75 = np.percentile(kd, [25, 75])
                        nm, fm = kd >= kq75, kd <= kq25
                        if int(nm.sum()) >= 4 and int(fm.sum()) >= 4:
                            v_loo = np.median(kr[nm], axis=0) - np.median(kr[fm], axis=0)
                            loo_vals.append(float(np.linalg.norm(v_loo)))
                loo_min_nf_px = float(min(loo_vals)) if loo_vals else 0.0

                # Check if residual is purely radial from image center (distortion/zoom confounder)
                center = np.array([0.5 * width, 0.5 * height], dtype=np.float64)
                rad = s_pts - center
                rad_norm = np.linalg.norm(rad, axis=1, keepdims=True)
                rad_u = rad / np.maximum(rad_norm, 1e-6)
                tang_u = np.stack([-rad_u[:, 1], rad_u[:, 0]], axis=1)
                rad_comp = float(np.median(np.abs(np.sum(s_res * rad_u, axis=1))))
                tan_comp = float(np.median(np.abs(np.sum(s_res * tang_u, axis=1))))
                non_radial_ratio = tan_comp / max(rad_comp + tan_comp, 1e-6)

    # Spatial spread of points with non-trivial H-residual (> 1.5 px) among static F-inliers
    par_pts = pts0[static_mask & (res_mag > h_thresh_px)]
    if len(par_pts) > 0:
        gx = np.clip((par_pts[:, 0] / max(1.0, float(width)) * 4).astype(int), 0, 3)
        gy = np.clip((par_pts[:, 1] / max(1.0, float(height)) * 4).astype(int), 0, 3)
        par_cells = len(set(zip(gx.tolist(), gy.tolist())))
    else:
        par_cells = 0

    return {
        "valid": True,
        "n_tracks": n,
        "flow_med_px": float(np.median(flow_mag)),
        "flow_p90_px": float(np.percentile(flow_mag, 90)),
        "h_inlier_ratio": float(h_inl.mean()),
        "f_inlier_ratio": f_inlier_ratio,
        "dynamic_outlier_ratio": dynamic_outlier_ratio,
        "static_h_err_med_px": static_h_err_med,
        "static_h_err_p90_px": static_h_err_p90,
        "static_h_err_p90_pct_diag": 100.0 * static_h_err_p90 / math.hypot(width, height),
        "static_f_err_med_px": static_f_err_med,
        "gric_diff": float(gric_diff),
        "h_scale_zoom": float(h_scale),
        "nf_vec_px": [float(nf_vec[0]), float(nf_vec[1])],
        "nf_mag_px": float(nf_mag_px),
        "nf_pct_w": float(nf_pct_w),
        "nf_pct_h": float(nf_pct_h),
        "nf_pct_diag": 100.0 * nf_mag_px / math.hypot(width, height),
        "depth_spearman_rho": float(depth_corr),
        "loo_min_nf_px": float(loo_min_nf_px),
        "parallax_cells_16": int(par_cells),
        "non_radial_ratio": float(non_radial_ratio),
        "H": H,
        "F": F,
        "static_mask": static_mask,
        "res_vec": res_vec,
        "res_mag": res_mag,
    }
