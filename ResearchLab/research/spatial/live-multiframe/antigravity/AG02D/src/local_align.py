"""Local background patch alignment & radiometric/blur diagnostics for AG-02D.

Compares 4 models on the exact same tracked native correspondences:
  - global_h: unlayered global homography
  - layered_h: depth-layered far background homography
  - local_affine: affine transform fitted strictly on static background features in a target bg region
  - local_h: homography fitted strictly on static background features in a target bg region

Strictly respects an optional `exclude_mask` (e.g., hidden target gap pixels in simulated-gap
benchmark) so excluded pixels NEVER participate in detection, tracking, fitting, or color stats.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F

from . import AG02_ROOT, AG02B_ROOT, AG02C_ROOT  # noqa: F401
from src.container import compute_sharpness_laplacian
from src.geometry import apply_homography, ransac_homography
from src.tracking import compute_spatial_coverage, detect_grid_features
from src.tracking_chain import (
    decompose_homography_and_far_similarity,
    estimate_coarse_shift_fft,
    track_seeded_klt,
)


def _gray(rgb: np.ndarray) -> np.ndarray:
    return (
        0.299 * rgb[..., 0].astype(np.float32)
        + 0.587 * rgb[..., 1].astype(np.float32)
        + 0.114 * rgb[..., 2].astype(np.float32)
    ) / 255.0


def _fit_affine_lstsq(p0: np.ndarray, p1: np.ndarray) -> np.ndarray | None:
    """Fit 3x3 homogeneous affine matrix mapping p0 -> p1 via least squares."""
    if len(p0) < 3:
        return None
    n = len(p0)
    A = np.zeros((2 * n, 6), dtype=np.float64)
    b = np.zeros((2 * n,), dtype=np.float64)
    A[0::2, 0] = p0[:, 0]
    A[0::2, 1] = p0[:, 1]
    A[0::2, 2] = 1.0
    A[1::2, 3] = p0[:, 0]
    A[1::2, 4] = p0[:, 1]
    A[1::2, 5] = 1.0
    b[0::2] = p1[:, 0]
    b[1::2] = p1[:, 1]
    try:
        sol, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
    except np.linalg.LinAlgError:
        return None
    H = np.array([[sol[0], sol[1], sol[2]], [sol[3], sol[4], sol[5]], [0.0, 0.0, 1.0]], dtype=np.float64)
    det = float(H[0, 0] * H[1, 1] - H[0, 1] * H[1, 0])
    if not np.all(np.isfinite(H)) or abs(det) < 1e-4 or abs(det) > 100.0:
        return None
    return H


def ransac_affine(
    pts0: np.ndarray,
    pts1: np.ndarray,
    thresh_px: float = 2.2,
    max_iters: int = 500,
    seed: int = 17,
) -> tuple[np.ndarray | None, np.ndarray, np.ndarray]:
    n = len(pts0)
    if n < 6:
        return None, np.zeros((n,), dtype=bool), np.full((n,), np.inf)
    rng = np.random.default_rng(seed)
    p0 = pts0.astype(np.float64)
    p1 = pts1.astype(np.float64)

    best_H = None
    best_inl = np.zeros((n,), dtype=bool)
    best_count = 0
    best_err_sum = float("inf")

    for _ in range(max_iters):
        idx = rng.choice(n, size=3, replace=False)
        H = _fit_affine_lstsq(p0[idx], p1[idx])
        if H is None:
            continue
        proj = apply_homography(H, p0)
        errs = np.linalg.norm(proj - p1, axis=1)
        inl = errs <= thresh_px
        cnt = int(inl.sum())
        es = float(errs[inl].sum()) if cnt > 0 else float("inf")
        if cnt > best_count or (cnt == best_count and es < best_err_sum):
            best_count = cnt
            best_inl = inl
            best_H = H
            best_err_sum = es

    if best_H is None or best_count < 6:
        return None, np.zeros((n,), dtype=bool), np.full((n,), np.inf)

    refit = _fit_affine_lstsq(p0[best_inl], p1[best_inl])
    if refit is not None:
        best_H = refit
    proj = apply_homography(best_H, p0)
    errs = np.linalg.norm(proj - p1, axis=1)
    inl = errs <= thresh_px
    return best_H, inl, errs


def extract_native_correspondences(
    src_rgb: np.ndarray,
    dst_rgb: np.ndarray,
    inv_depth_src: np.ndarray,
    cfg: dict[str, Any],
    device: torch.device,
    init_H_640: np.ndarray | None = None,
    dec_wh: tuple[int, int] | None = None,
    exclude_mask_src: np.ndarray | None = None,
    exclude_mask_dst: np.ndarray | None = None,
) -> dict[str, Any]:
    """Extract dense bidirectional native correspondences src -> dst with optional exclusion masks.

    Any point landing inside `exclude_mask_src` (in src) or `exclude_mask_dst` (in dst) is
    immediately dropped so hidden/missing target-gap pixels NEVER influence alignment.
    """
    hn, wn = src_rgb.shape[:2]
    src_gray = _gray(src_rgb)
    dst_gray = _gray(dst_rgb)

    if exclude_mask_dst is not None:
        # Guarantee zero leakage even into FFT or pyramid pooling
        dst_gray = dst_gray.copy()
        fill_v = float(np.median(dst_gray[~exclude_mask_dst])) if np.any(~exclude_mask_dst) else 0.0
        dst_gray[exclude_mask_dst] = fill_v
    if exclude_mask_src is not None:
        src_gray = src_gray.copy()
        fill_v = float(np.median(src_gray[~exclude_mask_src])) if np.any(~exclude_mask_src) else 0.0
        src_gray[exclude_mask_src] = fill_v

    H_init_nat: np.ndarray | None = None
    init_src = "none"
    bg_q = float(cfg.get("layered_bg_depth_quantile", 0.50))

    if init_H_640 is not None and dec_wh is not None:
        sx = wn / float(dec_wh[0])
        sy = hn / float(dec_wh[1])
        H_init_nat = np.diag([sx, sy, 1.0]) @ init_H_640 @ np.diag([1.0 / sx, 1.0 / sy, 1.0])
        init_src = "chain_H640"
    else:
        sc = min(1.0, 640.0 / max(wn, hn))
        w6, h6 = max(64, int(round(wn * sc))), max(64, int(round(hn * sc)))
        r6 = F.interpolate(torch.from_numpy(src_gray).to(device)[None, None], (h6, w6), mode="bilinear", align_corners=False)[0, 0].cpu().numpy()
        o6 = F.interpolate(torch.from_numpy(dst_gray).to(device)[None, None], (h6, w6), mode="bilinear", align_corners=False)[0, 0].cpu().numpy()
        d6 = F.interpolate(torch.from_numpy(inv_depth_src).to(device)[None, None], (h6, w6), mode="bilinear", align_corners=False)[0, 0].cpu().numpy()
        bg_m6 = d6 <= np.percentile(d6, 100.0 * bg_q)

        pts6 = detect_grid_features(r6, grid_rows=8, grid_cols=8, max_per_cell=12, min_response=1.0e-4, device=device)
        dxb, dyb, pkb = estimate_coarse_shift_fft(r6, o6, max_size=256, device=device, bg_mask0=bg_m6)
        dx0, dy0, pk0 = estimate_coarse_shift_fft(r6, o6, max_size=256, device=device, bg_mask0=None)

        best_sc = -1
        best_H6 = None
        for lbl, ip in (
            ("zero_640", pts6.copy()),
            (f"fft_bg({pkb:.1f})", pts6 + np.array([[dxb, dyb]], dtype=np.float32)),
            (f"fft_all({pk0:.1f})", pts6 + np.array([[dx0, dy0]], dtype=np.float32)),
        ):
            lv = 5 if lbl == "zero_640" else 3
            tr6 = track_seeded_klt(r6, o6, pts6, init_pts1_np=ip, levels=lv, win_radius=6, max_fb_err_px=0.9, min_zncc=0.70, device=device)
            p0_6, p1_6 = tr6["pts0"], tr6["pts1"]
            if len(p0_6) < 12:
                continue
            H6, inl6, _ = ransac_homography(p0_6, p1_6, thresh_px=2.2, max_iters=500)
            sc_v = int(inl6.sum()) if H6 is not None else 0
            if sc_v > best_sc:
                best_sc = sc_v
                best_H6 = H6
                init_src = lbl
        if best_H6 is not None and best_sc >= 8:
            sx = wn / float(w6)
            sy = hn / float(h6)
            H_init_nat = np.diag([sx, sy, 1.0]) @ best_H6 @ np.diag([1.0 / sx, 1.0 / sy, 1.0])
        else:
            dxf, dyf, _ = estimate_coarse_shift_fft(src_gray, dst_gray, max_size=256, device=device, bg_mask0=(inv_depth_src <= np.percentile(inv_depth_src, 100.0 * bg_q)))
            H_init_nat = np.array([[1.0, 0.0, dxf], [0.0, 1.0, dyf], [0.0, 0.0, 1.0]], dtype=np.float64)
            init_src = "fft_nat_fallback"

    pts_nat = detect_grid_features(src_gray, grid_rows=10, grid_cols=10, max_per_cell=12, min_response=8.0e-5, device=device)
    init_p1 = apply_homography(H_init_nat, pts_nat).astype(np.float32) if len(pts_nat) > 0 else pts_nat.copy()
    tr_n = track_seeded_klt(
        src_gray, dst_gray, pts_nat, init_pts1_np=init_p1,
        levels=3, win_radius=6, iters_per_level=8, max_fb_err_px=0.8, min_zncc=0.72, device=device,
    )
    p0, p1, fb, zn = tr_n["pts0"], tr_n["pts1"], tr_n["fb_err"], tr_n["zncc"]

    # Hard mask exclusion after tracking as well (including 8px safety buffer around gap mask)
    if len(p0) > 0 and (exclude_mask_src is not None or exclude_mask_dst is not None):
        keep = np.ones(len(p0), dtype=bool)
        if exclude_mask_src is not None:
            ix0 = np.clip(np.round(p0[:, 0]).astype(int), 0, wn - 1)
            iy0 = np.clip(np.round(p0[:, 1]).astype(int), 0, hn - 1)
            keep &= ~exclude_mask_src[iy0, ix0]
        if exclude_mask_dst is not None:
            ix1 = np.clip(np.round(p1[:, 0]).astype(int), 0, wn - 1)
            iy1 = np.clip(np.round(p1[:, 1]).astype(int), 0, hn - 1)
            keep &= ~exclude_mask_dst[iy1, ix1]
        p0, p1, fb, zn = p0[keep], p1[keep], fb[keep], zn[keep]

    ix = np.clip(np.round(p0[:, 0]).astype(int), 0, wn - 1) if len(p0) > 0 else np.zeros((0,), dtype=int)
    iy = np.clip(np.round(p0[:, 1]).astype(int), 0, hn - 1) if len(p0) > 0 else np.zeros((0,), dtype=int)
    deps = inv_depth_src[iy, ix] if len(p0) > 0 else np.zeros((0,), dtype=np.float32)

    src_sharp = compute_sharpness_laplacian(src_gray)
    dst_sharp = compute_sharpness_laplacian(dst_gray)
    return {
        "pts0": p0,
        "pts1": p1,
        "fb_err": fb,
        "zncc": zn,
        "inv_depth0": deps,
        "n_detected": int(len(pts_nat)),
        "n_tracked": int(len(p0)),
        "init_source": init_src,
        "src_sharp": round(float(src_sharp), 3),
        "dst_sharp": round(float(dst_sharp), 3),
        "sharp_ratio_dst_vs_src": round(float(dst_sharp / max(src_sharp, 1e-6)), 3),
        "wh": (wn, hn),
    }


def fit_alignment_models_for_region(
    corr: dict[str, Any],
    inv_depth_src: np.ndarray,
    bg_region_xyxy: list[int] | None,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """Fit global_h, layered_h, local_affine, and local_h on a single correspondence set."""
    p0, p1, fb, deps = corr["pts0"], corr["pts1"], corr["fb_err"], corr["inv_depth0"]
    wn, hn = corr["wh"]
    min_inl = int(cfg.get("local_min_inliers", 8))
    th_nat = float(cfg.get("layered_native_bg_ransac_thresh_px", 2.5))
    th_loc = float(cfg.get("local_ransac_thresh_px", 2.2))
    bg_q = float(cfg.get("layered_bg_depth_quantile", 0.50))

    def _pack(H: np.ndarray | None, pts_in0: np.ndarray, pts_in1: np.ndarray, fb_in: np.ndarray, errs: np.ndarray, n_cand: int) -> dict[str, Any]:
        if H is None or len(pts_in0) < min_inl:
            return {"ok": False, "n_candidates": n_cand, "n_inliers": int(len(pts_in0)), "H": None}
        cov16, cells16 = compute_spatial_coverage(pts_in0, wn, hn)
        dec = decompose_homography_and_far_similarity(H, pts_in0, pts_in1)
        return {
            "ok": True,
            "n_candidates": int(n_cand),
            "n_inliers": int(len(pts_in0)),
            "cov16": round(cov16, 3),
            "cells16": int(cells16),
            "reproj_err_med_px": round(float(np.median(errs)), 3),
            "reproj_err_p90_px": round(float(np.percentile(errs, 90)), 3),
            "roundtrip_fb_med_px": round(float(np.median(fb_in)), 4),
            "roundtrip_fb_p90_px": round(float(np.percentile(fb_in, 90)), 4),
            "decomp": dec,
            "H": H,
        }

    # 1. Global unlayered homography
    Hg, ig, eg = ransac_homography(p0, p1, thresh_px=th_nat, max_iters=600)
    res_g = _pack(Hg, p0[ig], p1[ig], fb[ig], eg[ig], len(p0)) if Hg is not None else {"ok": False, "n_candidates": len(p0), "n_inliers": 0, "H": None}

    # 2. Depth-layered global background homography
    bg_cut = np.percentile(inv_depth_src, 100.0 * bg_q)
    ml = deps <= bg_cut
    if int(ml.sum()) < int(cfg.get("layered_bg_min_pts", 16)):
        ml = deps <= np.percentile(inv_depth_src, 65.0)
    if int(ml.sum()) >= min_inl:
        Hl, il, el = ransac_homography(p0[ml], p1[ml], thresh_px=th_nat, max_iters=700)
        res_l = _pack(Hl, p0[ml][il], p1[ml][il], fb[ml][il], el[il], int(ml.sum())) if Hl is not None else {"ok": False, "n_candidates": int(ml.sum()), "n_inliers": 0, "H": None}
    else:
        res_l = {"ok": False, "n_candidates": int(ml.sum()), "n_inliers": 0, "H": None}

    # 3 & 4. Local background patch affine & homography
    if bg_region_xyxy is not None and len(p0) > 0:
        x0, y0, x1, y1 = [float(v) for v in bg_region_xyxy]
        in_reg = (p0[:, 0] >= x0) & (p0[:, 0] <= x1) & (p0[:, 1] >= y0) & (p0[:, 1] <= y1)
        # Prefer points in region that are NOT in the very nearest foreground (<= 70% depth quantile of region)
        if int(in_reg.sum()) >= int(cfg.get("local_min_bg_pts", 10)):
            d_reg_cut = np.percentile(deps[in_reg], 65.0)
            in_reg_bg = in_reg & (deps <= d_reg_cut)
            use_m = in_reg_bg if int(in_reg_bg.sum()) >= int(cfg.get("local_min_bg_pts", 10)) else in_reg
        else:
            use_m = in_reg
    else:
        use_m = np.zeros((len(p0),), dtype=bool)

    n_loc = int(use_m.sum())
    if n_loc >= min_inl:
        Ha, ia, ea = ransac_affine(p0[use_m], p1[use_m], thresh_px=th_loc, max_iters=600)
        res_la = _pack(Ha, p0[use_m][ia], p1[use_m][ia], fb[use_m][ia], ea[ia], n_loc) if Ha is not None else {"ok": False, "n_candidates": n_loc, "n_inliers": 0, "H": None}
        Hh, ih, eh = ransac_homography(p0[use_m], p1[use_m], thresh_px=th_loc, max_iters=600)
        res_lh = _pack(Hh, p0[use_m][ih], p1[use_m][ih], fb[use_m][ih], eh[ih], n_loc) if Hh is not None else {"ok": False, "n_candidates": n_loc, "n_inliers": 0, "H": None}
    else:
        res_la = {"ok": False, "n_candidates": n_loc, "n_inliers": 0, "H": None}
        res_lh = {"ok": False, "n_candidates": n_loc, "n_inliers": 0, "H": None}

    return {
        "global_h": res_g,
        "layered_h": res_l,
        "local_affine": res_la,
        "local_h": res_lh,
    }


def estimate_color_transfer_covisible(
    donor_warped_rgb: np.ndarray,
    target_rgb: np.ndarray,
    covisible_static_mask: np.ndarray,
    min_pixels: int = 40,
) -> dict[str, Any]:
    """Fit per-channel linear exposure/WB correction (gain, bias) strictly on co-visible static BG."""
    cnt = int(covisible_static_mask.sum())
    if cnt < min_pixels:
        return {
            "ok": False,
            "n_pixels": cnt,
            "gains": [1.0, 1.0, 1.0],
            "biases": [0.0, 0.0, 0.0],
            "pre_mad": None,
            "post_mad": None,
            "wb_ratio_rg": 1.0,
            "wb_ratio_bg": 1.0,
        }

    src = donor_warped_rgb[covisible_static_mask].astype(np.float32)
    dst = target_rgb[covisible_static_mask].astype(np.float32)
    pre_mad = float(np.mean(np.abs(src - dst)))

    gains: list[float] = []
    biases: list[float] = []
    corr_src = src.copy()
    for c in range(3):
        s_m, d_m = float(np.mean(src[:, c])), float(np.mean(dst[:, c]))
        s_std, d_std = float(np.std(src[:, c])), float(np.std(dst[:, c]))
        if s_std > 2.0:
            g = float(np.clip(d_std / s_std, 0.75, 1.35))
        else:
            g = float(np.clip(d_m / max(s_m, 1.0), 0.75, 1.35))
        b = float(np.clip(d_m - g * s_m, -35.0, 35.0))
        gains.append(round(g, 4))
        biases.append(round(b, 2))
        corr_src[:, c] = np.clip(g * src[:, c] + b, 0.0, 255.0)

    post_mad = float(np.mean(np.abs(corr_src - dst)))
    return {
        "ok": True,
        "n_pixels": cnt,
        "gains": gains,
        "biases": biases,
        "pre_mad": round(pre_mad, 2),
        "post_mad": round(post_mad, 2),
        "wb_ratio_rg": round(gains[0] / max(gains[1], 1e-6), 4),
        "wb_ratio_bg": round(gains[2] / max(gains[1], 1e-6), 4),
    }


def apply_color_transfer(rgb_u8: np.ndarray, transfer: dict[str, Any]) -> np.ndarray:
    if not transfer.get("ok", False):
        return rgb_u8.copy()
    g = np.array(transfer["gains"], dtype=np.float32).reshape(1, 1, 3)
    b = np.array(transfer["biases"], dtype=np.float32).reshape(1, 1, 3)
    return np.clip(rgb_u8.astype(np.float32) * g + b, 0.0, 255.0).astype(np.uint8)
