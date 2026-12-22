"""AG-02C disocclusion strip measurement & holdout evaluation reusing AG-02B's exact criteria.

Separates:
  1. bg_texture_repro_status: did holdout frames reproduce the revealed background strip?
  2. static_geom_status: did the pair pass static scene parallax & low dynamic outlier checks?
  3. fusion_eligible: True ONLY when static_geom_status == candidate AND Stage 1 normal strip
     passes frozen thresholds AND Stage 2 same-side holdout verification passes AND width > err.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import torch

from . import AG02B_ROOT  # noqa: F401 - mounts AG02B/src & AG02/src read-only
from src.disocclusion import _rgb_to_gray_f32, _zncc_masked, warp_image_by_homography
from src.normal_strip import _compute_depth_boundaries_and_normals, _local_texture_non_repetitive


def measure_strip_with_H(
    ref_rgb: np.ndarray,
    best_rgb: np.ndarray,
    inv_depth_ref: np.ndarray,
    H_bg_best: np.ndarray | None,
    nf_vec_native_px: tuple[float, float],
    cfg: dict[str, Any],
    device: torch.device,
    override_local_bg_mad: float | None = None,
    override_reveal_diff: float | None = None,
    override_min_normals: int | None = None,
) -> dict[str, Any]:
    """Measure directional continuous normal strip using a pre-computed `H_bg_best`."""
    H, W = ref_rgb.shape[:2]
    if H_bg_best is None:
        return {
            "stage1_strip_ok": False,
            "stage1_reason": "H_bg_best_failed",
            "n_boundary_pts": 0,
            "n_directional_pts": 0,
            "n_valid_normals": 0,
            "width_median_px": 0.0,
            "width_p25_px": 0.0,
            "width_p75_px": 0.0,
            "width_p90_px": 0.0,
            "local_bg_mad_med": 0.0,
            "unique_area_px": 0,
            "unique_area_pct": 0.0,
            "frozen_roi_xyxy": None,
            "frozen_roi_strip_px": 0,
            "frozen_strip_mask": np.zeros((H, W), dtype=bool),
            "frozen_bg_ref_mask": np.zeros((H, W), dtype=bool),
            "warped_best_rgb": None,
            "boundary_vis_pts": np.zeros((0, 5), dtype=np.float32),
            "drop_breakdown": {},
        }

    ref_gray = _rgb_to_gray_f32(ref_rgb)
    ref_f = ref_rgb.astype(np.float32)
    warped_best, valid_best = warp_image_by_homography(best_rgb, H_bg_best, (H, W), device=device)
    warped_best_f = warped_best.astype(np.float32)
    diff_best = np.mean(np.abs(warped_best_f - ref_f), axis=2)

    pts, normals, _, valid_inner = _compute_depth_boundaries_and_normals(
        inv_depth_ref,
        margin_frac=float(cfg.get("strip_border_margin_frac", 0.06)),
        grad_percentile=float(cfg.get("strip_depth_grad_percentile", 93.0)),
        min_depth_jump=float(cfg.get("strip_min_depth_jump", 0.10)),
    )

    vx, vy = float(nf_vec_native_px[0]), float(nf_vec_native_px[1])
    vmag = math.hypot(vx, vy)
    use_dir_gate = vmag >= 1.5
    ux, uy = (vx / vmag, vy / vmag) if use_dir_gate else (0.0, 0.0)

    bg_min = int(cfg.get("strip_bg_ref_min_px", 4))
    bg_max = int(cfg.get("strip_bg_ref_max_px", 18))
    max_scan = int(cfg.get("strip_max_scan_px", 60))
    min_w = int(cfg.get("strip_min_width_px", 2))
    max_bg_mad = float(override_local_bg_mad if override_local_bg_mad is not None else cfg.get("strip_max_local_bg_mad", 12.0))
    min_rev_diff = float(override_reveal_diff if override_reveal_diff is not None else cfg.get("strip_min_reveal_diff", 12.0))
    min_normals = int(override_min_normals if override_min_normals is not None else cfg.get("strip_min_valid_normals", 25))
    min_area = int(cfg.get("strip_min_unique_area_px", 150))

    strip_mask = np.zeros((H, W), dtype=bool)
    bg_ref_mask = np.zeros((H, W), dtype=bool)
    widths: list[float] = []
    valid_bg_mads: list[float] = []
    vis_records: list[list[float]] = []

    c_dir = c_oob = c_bgmad = c_flat = c_width = 0

    for i in range(len(pts)):
        x0, y0 = float(pts[i, 0]), float(pts[i, 1])
        nx, ny = float(normals[i, 0]), float(normals[i, 1])
        if use_dir_gate and (ux * (-nx) + uy * (-ny) < 0.25):
            continue
        c_dir += 1

        bg_steps = np.arange(bg_min, bg_max + 1, dtype=np.float32)
        bx = np.round(x0 + bg_steps * nx).astype(np.int32)
        by = np.round(y0 + bg_steps * ny).astype(np.int32)
        inb = (bx >= 0) & (bx < W) & (by >= 0) & (by < H)
        bx, by = bx[inb], by[inb]
        if len(bx) < 6 or not np.all(valid_best[by, bx]):
            c_oob += 1
            continue

        local_bg_mad = float(np.mean(diff_best[by, bx]))
        if local_bg_mad > max_bg_mad:
            c_bgmad += 1
            continue

        if not _local_texture_non_repetitive(ref_gray[by, bx]):
            c_flat += 1
            continue

        bg_color_mean = np.mean(ref_f[by, bx], axis=0)
        bg_color_std = np.std(ref_f[by, bx], axis=0) + 12.0

        fg_steps = np.arange(14, 28, dtype=np.float32)
        fx = np.clip(np.round(x0 - fg_steps * nx).astype(np.int32), 0, W - 1)
        fy = np.clip(np.round(y0 - fg_steps * ny).astype(np.int32), 0, H - 1)
        fg_color_mean = np.mean(ref_f[fy, fx], axis=0)

        run_pts: list[tuple[int, int]] = []
        miss_streak = 0
        for s in range(1, max_scan + 1):
            px = int(round(x0 - s * nx))
            py = int(round(y0 - s * ny))
            if px < 0 or px >= W or py < 0 or py >= H or not valid_best[py, px] or not valid_inner[py, px]:
                break
            d_val = float(diff_best[py, px])
            pix_best = warped_best_f[py, px]
            dist_to_bg = float(np.mean(np.abs(pix_best - bg_color_mean)))
            dist_to_fg = float(np.mean(np.abs(pix_best - fg_color_mean)))
            within_bg_band = float(np.mean(np.abs(pix_best - bg_color_mean) / bg_color_std)) <= 2.8

            if (d_val >= min_rev_diff) and ((dist_to_bg < dist_to_fg * 1.15) or within_bg_band):
                run_pts.append((px, py))
                miss_streak = 0
            else:
                miss_streak += 1
                if miss_streak >= 2:
                    break

        if len(run_pts) >= min_w:
            widths.append(float(len(run_pts)))
            valid_bg_mads.append(local_bg_mad)
            vis_records.append([x0, y0, nx, ny, float(len(run_pts))])
            for px, py in run_pts:
                strip_mask[py, px] = True
            for px, py in zip(bx, by):
                bg_ref_mask[int(py), int(px)] = True
        else:
            c_width += 1

    unique_area_px = int(strip_mask.sum())
    valid_inner_area = max(1, int(valid_inner.sum()))
    unique_area_pct = round(100.0 * unique_area_px / valid_inner_area, 4)

    if widths:
        w_arr = np.array(widths, dtype=np.float32)
        w_med = round(float(np.median(w_arr)), 2)
        w_p25 = round(float(np.percentile(w_arr, 25.0)), 2)
        w_p75 = round(float(np.percentile(w_arr, 75.0)), 2)
        w_p90 = round(float(np.percentile(w_arr, 90.0)), 2)
        bg_mad_med = round(float(np.median(valid_bg_mads)), 2)
    else:
        w_med = w_p25 = w_p75 = w_p90 = 0.0
        bg_mad_med = 0.0

    roi_size = max(160, int(round(min(H, W) * 0.14)))
    roi_step = max(32, roi_size // 2)
    best_roi = None
    best_roi_count = 0
    if unique_area_px > 0:
        for ry in range(0, max(1, H - roi_size + 1), roi_step):
            for rx in range(0, max(1, W - roi_size + 1), roi_step):
                cnt = int(strip_mask[ry : ry + roi_size, rx : rx + roi_size].sum())
                if cnt > best_roi_count:
                    best_roi_count = cnt
                    best_roi = [int(rx), int(ry), int(rx + roi_size), int(ry + roi_size)]
    if best_roi is None:
        cx, cy = W // 2, H // 2
        half = roi_size // 2
        best_roi = [max(0, cx - half), max(0, cy - half), min(W, cx + half), min(H, cy + half)]

    stage1_ok = (len(widths) >= min_normals) and (unique_area_px >= min_area) and (w_med >= float(min_w))
    reason = "stage1_strip_frozen" if stage1_ok else f"insufficient_strip(normals={len(widths)},area={unique_area_px},w_med={w_med})"

    return {
        "stage1_strip_ok": bool(stage1_ok),
        "stage1_reason": reason,
        "n_boundary_pts": int(len(pts)),
        "n_directional_pts": int(c_dir),
        "n_valid_normals": int(len(widths)),
        "width_median_px": w_med,
        "width_p25_px": w_p25,
        "width_p75_px": w_p75,
        "width_p90_px": w_p90,
        "local_bg_mad_med": bg_mad_med,
        "unique_area_px": unique_area_px,
        "unique_area_pct": unique_area_pct,
        "frozen_roi_xyxy": best_roi,
        "frozen_roi_strip_px": int(best_roi_count),
        "frozen_strip_mask": strip_mask,
        "frozen_bg_ref_mask": bg_ref_mask,
        "warped_best_rgb": warped_best,
        "boundary_vis_pts": np.array(vis_records, dtype=np.float32) if vis_records else np.zeros((0, 5), dtype=np.float32),
        "drop_breakdown": {
            "total": int(len(pts)),
            "after_dir_gate": int(c_dir),
            "drop_oob": int(c_oob),
            "drop_bg_mad": int(c_bgmad),
            "drop_flat": int(c_flat),
            "drop_width_lt_2": int(c_width),
            "valid": int(len(widths)),
        },
    }


def eval_holdout_with_H(
    ref_rgb: np.ndarray,
    warped_best_rgb: np.ndarray,
    verify_rgb: np.ndarray,
    H_bg_v: np.ndarray | None,
    reproj_err_v: float | None,
    n_inliers_v: int,
    frozen_strip_mask: np.ndarray,
    frozen_bg_ref_mask: np.ndarray,
    cfg: dict[str, Any],
    device: torch.device,
) -> tuple[dict[str, Any], np.ndarray | None]:
    """Evaluate ONE frozen holdout frame on frozen strip mask using pre-computed `H_bg_v`."""
    H, W = ref_rgb.shape[:2]
    if H_bg_v is None:
        return {
            "align_ok": False,
            "n_bg_inliers": int(n_inliers_v),
            "bg_reproj_err_px": None,
            "bg_ref_mad": None,
            "strip_zncc": None,
            "strip_mad": None,
            "strip_vs_ref_mad": None,
            "frame_pass": False,
            "fail_reason": "H_bg_verify_failed",
        }, None

    warped_v, valid_v = warp_image_by_homography(verify_rgb, H_bg_v, (H, W), device=device)
    bg_mask_eff = frozen_bg_ref_mask & valid_v
    strip_mask_eff = frozen_strip_mask & valid_v
    if int(bg_mask_eff.sum()) < 30 or int(strip_mask_eff.sum()) < 30:
        return {
            "align_ok": False,
            "n_bg_inliers": int(n_inliers_v),
            "bg_reproj_err_px": None if reproj_err_v is None else round(float(reproj_err_v), 3),
            "bg_ref_mad": None,
            "strip_zncc": None,
            "strip_mad": None,
            "strip_vs_ref_mad": None,
            "frame_pass": False,
            "fail_reason": "frozen_mask_out_of_view",
        }, warped_v

    ref_f = ref_rgb.astype(np.float32)
    best_f = warped_best_rgb.astype(np.float32)
    ver_f = warped_v.astype(np.float32)

    bg_ref_mad = float(np.mean(np.abs(ver_f[bg_mask_eff] - ref_f[bg_mask_eff])))
    strip_mad = float(np.mean(np.abs(ver_f[strip_mask_eff] - best_f[strip_mask_eff])))
    strip_vs_ref_mad = float(np.mean(np.abs(ver_f[strip_mask_eff] - ref_f[strip_mask_eff])))

    best_gray = _rgb_to_gray_f32(warped_best_rgb)
    ver_w_gray = _rgb_to_gray_f32(warped_v)
    strip_zncc = float(_zncc_masked(best_gray, ver_w_gray, strip_mask_eff))

    max_bg = float(cfg.get("strip_verify_max_bg_mad", 15.0))
    min_zncc = float(cfg.get("strip_verify_min_zncc", 0.70))
    max_mad = float(cfg.get("strip_verify_max_mad", 15.0))
    min_vs_ref = float(cfg.get("strip_verify_min_vs_ref_mad", 10.0))

    reasons: list[str] = []
    if bg_ref_mad > max_bg:
        reasons.append(f"bg_mad={bg_ref_mad:.1f}>{max_bg}")
    if strip_zncc < min_zncc:
        reasons.append(f"zncc={strip_zncc:.3f}<{min_zncc}")
    if strip_mad > max_mad:
        reasons.append(f"strip_mad={strip_mad:.1f}>{max_mad}")
    if strip_vs_ref_mad < min_vs_ref:
        reasons.append(f"vs_ref={strip_vs_ref_mad:.1f}<{min_vs_ref}")

    passed = len(reasons) == 0
    return {
        "align_ok": True,
        "n_bg_inliers": int(n_inliers_v),
        "bg_reproj_err_px": None if reproj_err_v is None else round(float(reproj_err_v), 3),
        "bg_ref_mad": round(bg_ref_mad, 2),
        "strip_zncc": round(strip_zncc, 3),
        "strip_mad": round(strip_mad, 2),
        "strip_vs_ref_mad": round(strip_vs_ref_mad, 2),
        "frame_pass": bool(passed),
        "fail_reason": "" if passed else "; ".join(reasons),
    }, warped_v
