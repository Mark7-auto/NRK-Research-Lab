"""Strictly isolated simulated-gap disocclusion inpainting benchmark for AG-02D.

HARD ISOLATION GUARANTEE:
  - Target gap pixels inside `gap_mask` are immediately hidden/zeroed (or overwritten
    by `perturb_gap_callback` in unit tests) BEFORE alignment, color transfer, donor
    scoring, confidence gating, or filling.
  - Original ground-truth pixels inside `gap_mask` are opened ONLY after all 4 method
    outputs and source/confidence maps are finalized.
  - Separates metrics on `common_supported_area` (pixels filled by real donor) AND
    `full_gap_mask` (entire gap including rejected pixels).
"""

from __future__ import annotations

import math
from typing import Any, Callable

import numpy as np
import torch
import torch.nn.functional as F

from . import AG02_ROOT  # noqa: F401
from src.disocclusion import warp_image_by_homography
from src.geometry import apply_homography

from .local_align import (
    apply_color_transfer,
    estimate_color_transfer_covisible,
    extract_native_correspondences,
    fit_alignment_models_for_region,
)


def _dilate_bool(mask: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0:
        return mask.copy()
    t = torch.from_numpy(mask.astype(np.float32))[None, None]
    k = 2 * radius + 1
    out = F.max_pool2d(t, kernel_size=k, stride=1, padding=radius)[0, 0].numpy() > 0.5
    return out


def _neighbor_bg_idw_fill(
    img_rgb: np.ndarray,
    fill_mask: np.ndarray,
    valid_bg_source_mask: np.ndarray,
    radius: int = 14,
) -> np.ndarray:
    """Iterative local normalized-Gaussian background color estimation from valid visible BG pixels.

    Starts at `radius` and expands smoothly if any deep interior gap pixel has zero support,
    guaranteeing no unfair unfilled black pixels in the neighbor-estimation baseline.
    """
    out = img_rgb.astype(np.float32).copy()
    remaining = fill_mask.copy()
    if not np.any(remaining):
        return img_rgb.copy()

    cur_valid = valid_bg_source_mask.copy()
    for cur_r in (radius, max(radius * 2, 28), max(radius * 3, 44)):
        if not np.any(remaining):
            break
        t_img = torch.from_numpy(out).permute(2, 0, 1).unsqueeze(0)  # (1,3,H,W)
        t_w = torch.from_numpy(cur_valid.astype(np.float32))[None, None]
        k = 2 * cur_r + 1
        coords = torch.arange(-cur_r, cur_r + 1, dtype=torch.float32)
        sigma = max(2.0, cur_r * 0.45)
        g1 = torch.exp(-(coords * coords) / (2.0 * sigma * sigma))
        g1 = g1 / g1.sum()
        gx = g1.view(1, 1, 1, k)
        gy = g1.view(1, 1, k, 1)

        num = F.conv2d(F.conv2d(t_img * t_w, gx.repeat(3, 1, 1, 1), padding=(0, cur_r), groups=3), gy.repeat(3, 1, 1, 1), padding=(cur_r, 0), groups=3)
        den = F.conv2d(F.conv2d(t_w, gx, padding=(0, cur_r)), gy, padding=(cur_r, 0))
        est = (num / den.clamp_min(1e-6))[0].permute(1, 2, 0).numpy()
        has_sup = (den[0, 0].numpy() > 1e-4) & remaining
        out[has_sup] = est[has_sup]
        cur_valid |= has_sup
        remaining &= ~has_sup

    # Final safety fallback if an entire region was surrounded by foreground mask
    if np.any(remaining):
        any_vis = ~fill_mask
        if np.any(any_vis):
            out[remaining] = np.median(img_rgb[any_vis].astype(np.float32), axis=0)
    return np.clip(out, 0.0, 255.0).astype(np.uint8)


def _compute_metrics(
    pred_rgb: np.ndarray,
    gt_rgb: np.ndarray,
    eval_mask: np.ndarray,
    full_gap_mask: np.ndarray,
    fg_protect_mask: np.ndarray,
    seam_ring_mask: np.ndarray,
) -> dict[str, Any]:
    cnt = int(eval_mask.sum())
    if cnt == 0:
        return {
            "n_pixels": 0,
            "mae": None,
            "rmse": None,
            "psnr_db": None,
            "seam_grad_err": None,
            "fg_contamination_px": int((pred_rgb != gt_rgb).any(axis=2)[fg_protect_mask].sum()) if np.any(fg_protect_mask) else 0,
        }
    p = pred_rgb[eval_mask].astype(np.float32)
    g = gt_rgb[eval_mask].astype(np.float32)
    diff = p - g
    mae = float(np.mean(np.abs(diff)))
    mse = float(np.mean(diff * diff))
    rmse = float(math.sqrt(mse))
    psnr = float(20.0 * math.log10(255.0 / max(rmse, 1e-4)))

    # Seam gradient error along the 2-px boundary ring around the gap
    pg = pred_rgb.astype(np.float32)
    gg = gt_rgb.astype(np.float32)
    gx_p = np.abs(pg[:, 1:, :] - pg[:, :-1, :]).mean(axis=2)
    gx_g = np.abs(gg[:, 1:, :] - gg[:, :-1, :]).mean(axis=2)
    rm = seam_ring_mask[:, 1:] | seam_ring_mask[:, :-1]
    seam_err = float(np.mean(np.abs(gx_p[rm] - gx_g[rm]))) if np.any(rm) else 0.0

    # Foreground contamination: pixels changed outside full_gap_mask inside fg_protect_mask
    fg_cont = int(((pred_rgb != gt_rgb).any(axis=2) & fg_protect_mask & ~full_gap_mask).sum())
    return {
        "n_pixels": cnt,
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "psnr_db": round(psnr, 2),
        "seam_grad_err": round(seam_err, 2),
        "fg_contamination_px": fg_cont,
    }


def run_simulated_gap_benchmark(
    target_rgb_orig: np.ndarray,
    donor_rgb: np.ndarray,
    inv_depth_target_approx: np.ndarray,
    gap_mask: np.ndarray,
    fg_protect_mask: np.ndarray,
    bg_region_xyxy: list[int],
    cfg: dict[str, Any],
    device: torch.device,
    donor_frame_idx: int,
    target_frame_idx: int,
    perturb_gap_callback: Callable[[np.ndarray, np.ndarray], np.ndarray] | None = None,
) -> dict[str, Any]:
    """Run strictly isolated 4-method gap inpainting benchmark on a single (target, donor) pair.

    Returns metrics on BOTH `common_supported_area` and `full_gap_mask`, plus output arrays
    for visualization (source_map, confidence_map, 4 filled crops, donor_corr_xy).
    """
    H, W = target_rgb_orig.shape[:2]
    assert gap_mask.shape == (H, W)
    fg_safe = _dilate_bool(fg_protect_mask, int(cfg.get("fill_fg_protect_dilate_px", 2))) & ~gap_mask

    # HARD ISOLATION: hide target gap pixels BEFORE any processing!
    target_masked = target_rgb_orig.copy()
    if perturb_gap_callback is not None:
        target_masked = perturb_gap_callback(target_masked, gap_mask)
    else:
        target_masked[gap_mask] = 0

    # Dilate exclude mask by 4 px during corner/KLT extraction so gap border cannot leak in
    excl_target = _dilate_bool(gap_mask, 4)

    # 1. Extract correspondences target(masked) -> donor (zero target-gap leakage!)
    corr = extract_native_correspondences(
        src_rgb=target_masked,
        dst_rgb=donor_rgb,
        inv_depth_src=inv_depth_target_approx,
        cfg=cfg,
        device=device,
        exclude_mask_src=excl_target,
    )
    models = fit_alignment_models_for_region(corr, inv_depth_target_approx, bg_region_xyxy, cfg)

    # Pick best local static background model strictly by inlier support & reprojection error
    chosen_name = "none"
    chosen_model = {"ok": False, "H": None}
    for cand_name in ("local_h", "local_affine", "layered_h", "global_h"):
        m = models[cand_name]
        if m.get("ok") and m.get("H") is not None:
            chosen_name = cand_name
            chosen_model = m
            break

    n_gap_total = int(gap_mask.sum())
    seam_ring = _dilate_bool(gap_mask, 2) & ~gap_mask
    bg_source_visible = ~gap_mask & ~fg_safe

    # Source map codes: 0=rejected/unfilled, 1=real_donor, 2=neighbor_est, 3=protected_fg
    source_map = np.zeros((H, W), dtype=np.uint8)
    source_map[fg_safe] = 3
    conf_map = np.zeros((H, W), dtype=np.float32)

    # Method 1: raw_missing (hole stays 0)
    img_raw = target_masked.copy()
    img_raw[gap_mask] = 0

    # Method 2: neighbor_bg_est (pure local visible background estimation)
    nb_rad = int(cfg.get("fill_neighbor_radius_px", 14))
    img_nb = _neighbor_bg_idw_fill(target_masked, gap_mask, bg_source_visible, radius=nb_rad)

    # Method 3: real_frame_reproj (real donor pixels only where confident & static BG)
    img_real = img_raw.copy()
    donor_corr_xy = np.full((H, W, 2), -1.0, dtype=np.float32)
    color_info: dict[str, Any] = {"ok": False, "n_pixels": 0}
    accept_real_mask = np.zeros((H, W), dtype=bool)
    reject_mask = gap_mask.copy()

    if chosen_model.get("ok") and chosen_model.get("H") is not None:
        H_t2d = chosen_model["H"]
        warped_donor, valid_d = warp_image_by_homography(donor_rgb, H_t2d, (H, W), device=device)

        # Compute pixel correspondence map for pixels inside gap_mask
        ys, xs = np.where(gap_mask)
        if len(xs) > 0:
            pts_gap = np.stack([xs, ys], axis=1).astype(np.float64)
            mapped = apply_homography(H_t2d, pts_gap)
            donor_corr_xy[ys, xs] = mapped.astype(np.float32)

        # Co-visible static background mask around the ROI (STRICTLY excluding gap_mask & fg_safe!)
        rx0, ry0, rx1, ry1 = [int(v) for v in bg_region_xyxy]
        reg_m = np.zeros((H, W), dtype=bool)
        reg_m[max(0, ry0) : min(H, ry1), max(0, rx0) : min(W, rx1)] = True
        covis_bg = reg_m & valid_d & ~excl_target & ~fg_safe

        color_info = estimate_color_transfer_covisible(
            donor_warped_rgb=warped_donor,
            target_rgb=target_masked,
            covisible_static_mask=covis_bg,
            min_pixels=int(cfg.get("fill_color_min_pixels", 40)),
        )
        warped_donor_cc = apply_color_transfer(warped_donor, color_info)

        # Build local alignment residual confidence strictly from co-visible static BG
        reproj_med = float(chosen_model.get("reproj_err_med_px", 9.9))
        local_bg_mad = float(color_info["post_mad"]) if color_info.get("ok") and color_info.get("post_mad") is not None else 99.0
        max_reproj = float(cfg.get("fill_conf_max_reproj_px", 2.5))
        max_bg_mad = float(cfg.get("fill_conf_max_bg_mad", 18.0))

        # Global-per-patch confidence score in [0, 1]
        c_reproj = float(np.clip(1.0 - reproj_med / (max_reproj * 1.5), 0.0, 1.0))
        c_bg = float(np.clip(1.0 - local_bg_mad / (max_bg_mad * 1.5), 0.0, 1.0))
        patch_conf = c_reproj * c_bg

        if (reproj_med <= max_reproj) and (local_bg_mad <= max_bg_mad) and color_info.get("ok", False):
            accept_real_mask = gap_mask & valid_d & ~fg_safe
            conf_map[accept_real_mask] = patch_conf
            img_real[accept_real_mask] = warped_donor_cc[accept_real_mask]
            source_map[accept_real_mask] = 1
            reject_mask = gap_mask & ~accept_real_mask

    # Method 4: real_plus_seam_est (accepted real donor + narrow rejected seam filled by neighbor est)
    img_hybrid = img_real.copy()
    seam_w = int(cfg.get("fill_narrow_seam_px", 4))
    narrow_seam_fill = reject_mask & _dilate_bool(accept_real_mask, seam_w)
    if np.any(narrow_seam_fill):
        src_for_seam = bg_source_visible | accept_real_mask
        img_seam_est = _neighbor_bg_idw_fill(img_real, narrow_seam_fill, src_for_seam, radius=max(6, nb_rad // 2))
        img_hybrid[narrow_seam_fill] = img_seam_est[narrow_seam_fill]
        source_map[narrow_seam_fill] = 2

    # Score strictly against untouched target_rgb_orig (first and ONLY time ground-truth gap pixels are read!)
    cov_real_pct = round(100.0 * float(accept_real_mask.sum()) / max(1, n_gap_total), 2)
    cov_hyb_pct = round(100.0 * float((accept_real_mask | narrow_seam_fill).sum()) / max(1, n_gap_total), 2)
    rej_pct = round(100.0 * float((gap_mask & ~(accept_real_mask | narrow_seam_fill)).sum()) / max(1, n_gap_total), 2)

    methods_metrics = {
        "raw_missing": {
            "full_gap": _compute_metrics(img_raw, target_rgb_orig, gap_mask, gap_mask, fg_safe, seam_ring),
            "common_supported": _compute_metrics(img_raw, target_rgb_orig, accept_real_mask, gap_mask, fg_safe, seam_ring),
        },
        "neighbor_bg_est": {
            "full_gap": _compute_metrics(img_nb, target_rgb_orig, gap_mask, gap_mask, fg_safe, seam_ring),
            "common_supported": _compute_metrics(img_nb, target_rgb_orig, accept_real_mask, gap_mask, fg_safe, seam_ring),
        },
        "real_frame_reproj": {
            "full_gap": _compute_metrics(img_real, target_rgb_orig, gap_mask, gap_mask, fg_safe, seam_ring),
            "common_supported": _compute_metrics(img_real, target_rgb_orig, accept_real_mask, gap_mask, fg_safe, seam_ring),
        },
        "real_plus_seam_est": {
            "full_gap": _compute_metrics(img_hybrid, target_rgb_orig, gap_mask, gap_mask, fg_safe, seam_ring),
            "common_supported": _compute_metrics(img_hybrid, target_rgb_orig, accept_real_mask, gap_mask, fg_safe, seam_ring),
        },
    }

    return {
        "target_frame_idx": int(target_frame_idx),
        "donor_frame_idx": int(donor_frame_idx),
        "chosen_model": chosen_name,
        "chosen_model_ok": bool(chosen_model.get("ok", False)),
        "chosen_bg_inliers": int(chosen_model.get("n_inliers", 0)),
        "chosen_reproj_med_px": chosen_model.get("reproj_err_med_px"),
        "chosen_roundtrip_fb_px": chosen_model.get("roundtrip_fb_med_px"),
        "sharp_ratio_donor_vs_target": corr["sharp_ratio_dst_vs_src"],
        "color_transfer": color_info,
        "n_gap_pixels": n_gap_total,
        "n_real_filled_pixels": int(accept_real_mask.sum()),
        "n_seam_est_pixels": int(narrow_seam_fill.sum()),
        "n_rejected_pixels": int((gap_mask & ~(accept_real_mask | narrow_seam_fill)).sum()),
        "coverage_real_pct": cov_real_pct,
        "coverage_hybrid_pct": cov_hyb_pct,
        "reject_pct": rej_pct,
        "metrics": methods_metrics,
        # Arrays for visualization & perturbation testing
        "artifacts": {
            "img_raw": img_raw,
            "img_nb": img_nb,
            "img_real": img_real,
            "img_hybrid": img_hybrid,
            "source_map": source_map,
            "conf_map": conf_map,
            "donor_corr_xy": donor_corr_xy,
            "accept_real_mask": accept_real_mask,
            "reject_mask": reject_mask,
            "fg_safe": fg_safe,
            "gap_mask": gap_mask,
        },
    }


def measure_short_sequence_flicker(
    target_masked_rgb: np.ndarray,
    donor_frames_map: dict[int, np.ndarray],
    inv_depth_target_approx: np.ndarray,
    gap_mask: np.ndarray,
    fg_protect_mask: np.ndarray,
    bg_region_xyxy: list[int],
    cfg: dict[str, Any],
    device: torch.device,
) -> dict[str, Any]:
    """Warp consecutive selection donor frames onto the same target gap and measure temporal MAD."""
    idxs = sorted(donor_frames_map.keys())
    warped_list: list[np.ndarray] = []
    valid_list: list[np.ndarray] = []
    used_idxs: list[int] = []
    excl = _dilate_bool(gap_mask, 4)
    fg_safe = _dilate_bool(fg_protect_mask, int(cfg.get("fill_fg_protect_dilate_px", 2))) & ~gap_mask
    rx0, ry0, rx1, ry1 = [int(v) for v in bg_region_xyxy]
    reg_m = np.zeros(gap_mask.shape, dtype=bool)
    reg_m[max(0, ry0) : min(gap_mask.shape[0], ry1), max(0, rx0) : min(gap_mask.shape[1], rx1)] = True

    for fi in idxs:
        d_rgb = donor_frames_map[fi]
        corr = extract_native_correspondences(target_masked_rgb, d_rgb, inv_depth_target_approx, cfg, device, exclude_mask_src=excl)
        models = fit_alignment_models_for_region(corr, inv_depth_target_approx, bg_region_xyxy, cfg)
        chosen = next((models[k] for k in ("local_h", "local_affine", "layered_h", "global_h") if models[k].get("ok")), None)
        if chosen is None:
            continue
        wd, vd = warp_image_by_homography(d_rgb, chosen["H"], gap_mask.shape, device=device)
        cc = estimate_color_transfer_covisible(wd, target_masked_rgb, reg_m & vd & ~excl & ~fg_safe, int(cfg.get("fill_color_min_pixels", 40)))
        wd_cc = apply_color_transfer(wd, cc)
        warped_list.append(wd_cc)
        valid_list.append(vd & gap_mask)
        used_idxs.append(fi)

    pair_mads: list[dict[str, Any]] = []
    for a, b in zip(range(len(used_idxs) - 1), range(1, len(used_idxs))):
        cm = valid_list[a] & valid_list[b]
        if int(cm.sum()) >= 20:
            mad = float(np.mean(np.abs(warped_list[a][cm].astype(np.float32) - warped_list[b][cm].astype(np.float32))))
            pair_mads.append({"pair": f"{used_idxs[a]}->{used_idxs[b]}", "common_px": int(cm.sum()), "temporal_mad": round(mad, 2)})

    return {
        "donor_frames_used": used_idxs,
        "pair_temporal_mads": pair_mads,
        "median_temporal_mad": round(float(np.median([x["temporal_mad"] for x in pair_mads])), 2) if pair_mads else None,
    }
