"""Directional occlusion-boundary normal strip measurement & independent holdout verification.

Stage 1 (freeze_normal_disocclusion_strip):
  Uses ONLY t_ref and t_best (native resolution) to:
  1. Fit background homography H_bg(best -> ref) using background depth layer.
  2. Extract foreground-background depth discontinuity boundaries (excluding outer border & watermark).
  3. Compute unit boundary normals n_{fg->bg} pointing from foreground to background.
  4. Verify directional disocclusion consistency (foreground shifts away from background side).
  5. Scan along -n (into the occluded foreground side of t_ref) for continuous revealed background
     strips that:
       - have stable local background alignment (+n side local_bg_mad <= max_local_bg_mad),
       - exhibit genuine content change (|warped_best - ref| >= min_reveal_diff),
       - are chromatically/tonally continuous with the adjacent already-seen background (+n side)
         rather than matching the foreground interior (excludes foreground texture self-shift),
       - exclude flat/repetitive low-texture regions.
  6. Compute width distribution (median, p25, p75, p90), deduplicated union area (px & %),
     and uncertainty estimate (+/- err_px) combining H_bg reprojection error + localization half-width.
  7. Freeze the binary strip mask, background reference mask, boundary normals, and focus ROI.

Stage 2 (evaluate_holdout_frame_on_frozen_strip):
  Evaluates a single independent holdout frame t_v on the FROZEN strip mask without altering
  any boundary, mask, or ROI. Verifies whether the new texture moves rigidly with the static
  background (high ZNCC and low MAD between warped_best and warped_v on frozen_strip_mask,
  while differing from t_ref).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import torch

from . import AG02_ROOT  # ensures AG02 is on sys.path
from src.disocclusion import _fit_background_homography, _rgb_to_gray_f32, _zncc_masked, warp_image_by_homography


def _compute_depth_boundaries_and_normals(
    inv_depth_ref: np.ndarray,
    margin_frac: float = 0.06,
    grad_percentile: float = 93.0,
    min_depth_jump: float = 0.10,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return boundary points (N, 2) [x, y], unit normals (N, 2) [nx, ny] pointing FG -> BG,
    depth_jump (N,), and valid_interior_mask (H, W).
    """
    H, W = inv_depth_ref.shape
    d = inv_depth_ref.astype(np.float32)
    # Normalize depth to [0, 1] using robust 2..98 percentiles
    lo, hi = float(np.percentile(d, 2.0)), float(np.percentile(d, 98.0))
    d_norm = np.clip((d - lo) / max(hi - lo, 1e-6), 0.0, 1.0)

    # Smooth slightly with 3x3 box to suppress pixel staircase noise
    pad = np.pad(d_norm, 1, mode="edge")
    d_sm = (
        pad[0:H, 0:W] + pad[0:H, 1 : W + 1] + pad[0:H, 2 : W + 2]
        + pad[1 : H + 1, 0:W] + pad[1 : H + 1, 1 : W + 1] + pad[1 : H + 1, 2 : W + 2]
        + pad[2 : H + 2, 0:W] + pad[2 : H + 2, 1 : W + 1] + pad[2 : H + 2, 2 : W + 2]
    ) / 9.0

    # Central differences
    gx = np.zeros_like(d_sm)
    gy = np.zeros_like(d_sm)
    gx[:, 1:-1] = 0.5 * (d_sm[:, 2:] - d_sm[:, :-2])
    gy[1:-1, :] = 0.5 * (d_sm[2:, :] - d_sm[:-2, :])
    gmag = np.sqrt(gx * gx + gy * gy)

    # Exclude outer frame border (margin_frac)
    mx = max(24, int(round(W * margin_frac)))
    my = max(24, int(round(H * margin_frac)))
    valid_inner = np.zeros((H, W), dtype=bool)
    valid_inner[my : H - my, mx : W - mx] = True

    inner_g = gmag[valid_inner]
    if inner_g.size == 0:
        return np.zeros((0, 2)), np.zeros((0, 2)), np.zeros((0,)), valid_inner
    g_thresh = max(0.008, float(np.percentile(inner_g, grad_percentile)))

    # Non-maximum suppression along 3x3 neighborhood to thin boundary to ~1-2 px ridge
    cand = valid_inner & (gmag >= g_thresh)
    ys, xs = np.where(cand)
    if len(xs) == 0:
        return np.zeros((0, 2)), np.zeros((0, 2)), np.zeros((0,)), valid_inner

    # Subsample deterministically to at most ~2500 boundary points evenly spaced
    if len(xs) > 2500:
        step = max(1, len(xs) // 2500)
        xs = xs[::step]
        ys = ys[::step]

    # Unit normal pointing from FG (high inv_depth) -> BG (low inv_depth) is -grad(d) / |grad(d)|
    nx = -gx[ys, xs] / np.maximum(gmag[ys, xs], 1e-6)
    ny = -gy[ys, xs] / np.maximum(gmag[ys, xs], 1e-6)

    # Verify genuine depth jump between +6px (BG side) and -6px (FG side)
    bg_x = np.clip(np.round(xs + 6.0 * nx).astype(np.int32), 0, W - 1)
    bg_y = np.clip(np.round(ys + 6.0 * ny).astype(np.int32), 0, H - 1)
    fg_x = np.clip(np.round(xs - 6.0 * nx).astype(np.int32), 0, W - 1)
    fg_y = np.clip(np.round(ys - 6.0 * ny).astype(np.int32), 0, H - 1)

    depth_jump = d_sm[fg_y, fg_x] - d_sm[bg_y, bg_x]
    keep = depth_jump >= min_depth_jump

    pts = np.stack([xs[keep], ys[keep]], axis=1).astype(np.float32)
    normals = np.stack([nx[keep], ny[keep]], axis=1).astype(np.float32)
    jumps = depth_jump[keep].astype(np.float32)
    return pts, normals, jumps, valid_inner


def _local_texture_non_repetitive(bg_patch_gray: np.ndarray) -> bool:
    """Reject completely flat or strictly periodic/repetitive background patches."""
    if bg_patch_gray.size < 9:
        return False
    std = float(np.std(bg_patch_gray))
    if std < (4.0 / 255.0):
        return False
    # Check 1D autocorrelation along the sampled line: purely periodic/flat lines stay > 0.96 at lag 3
    if len(bg_patch_gray) >= 10:
        centered = bg_patch_gray - float(np.mean(bg_patch_gray))
        denom = float(np.dot(centered, centered)) + 1e-8
        ac3 = float(np.dot(centered[:-3], centered[3:])) / denom
        if ac3 > 0.96 and std < (10.0 / 255.0):
            return False
    return True


def freeze_normal_disocclusion_strip(
    ref_rgb: np.ndarray,
    best_rgb: np.ndarray,
    inv_depth_ref: np.ndarray,
    nf_vec_native_px: tuple[float, float],
    cfg: dict[str, Any],
    device: torch.device | None = None,
) -> dict[str, Any]:
    """Stage 1 ONLY: measure directional continuous disocclusion strip along depth boundary normals
    using ONLY t_ref and t_best, and freeze the resulting strip mask and ROI.
    """
    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    H, W = ref_rgb.shape[:2]
    ref_gray = _rgb_to_gray_f32(ref_rgb)
    best_gray = _rgb_to_gray_f32(best_rgb)
    ref_f = ref_rgb.astype(np.float32)

    H_bg_best, n_inliers_best, reproj_err_best = _fit_background_homography(
        ref_gray, best_gray, inv_depth_ref, device=device
    )
    if H_bg_best is None:
        return {
            "stage1_strip_ok": False,
            "stage1_reason": "H_bg_best_failed",
            "n_bg_inliers_best": int(n_inliers_best),
            "bg_reproj_err_best_px": None,
            "n_boundary_pts": 0,
            "n_directional_pts": 0,
            "n_valid_normals": 0,
            "width_median_px": 0.0,
            "width_p25_px": 0.0,
            "width_p75_px": 0.0,
            "width_p90_px": 0.0,
            "width_err_est_px": None,
            "unique_area_px": 0,
            "unique_area_pct": 0.0,
            "frozen_roi_xyxy": None,
            "frozen_strip_mask": np.zeros((H, W), dtype=bool),
            "frozen_bg_ref_mask": np.zeros((H, W), dtype=bool),
            "warped_best_rgb": None,
            "boundary_vis_pts": np.zeros((0, 4), dtype=np.float32),
        }

    warped_best, valid_best = warp_image_by_homography(best_rgb, H_bg_best, (H, W), device=device)
    warped_best_f = warped_best.astype(np.float32)
    warped_best_gray = _rgb_to_gray_f32(warped_best)
    diff_best = np.mean(np.abs(warped_best_f - ref_f), axis=2)

    pts, normals, jumps, valid_inner = _compute_depth_boundaries_and_normals(
        inv_depth_ref,
        margin_frac=float(cfg.get("strip_border_margin_frac", 0.06)),
        grad_percentile=float(cfg.get("strip_depth_grad_percentile", 93.0)),
        min_depth_jump=float(cfg.get("strip_min_depth_jump", 0.10)),
    )

    # Expected FG relative displacement direction in ref frame: nf_vec = (dx, dy) of FG relative to BG
    vx, vy = float(nf_vec_native_px[0]), float(nf_vec_native_px[1])
    vmag = math.hypot(vx, vy)
    use_dir_gate = vmag >= 1.5
    ux, uy = (vx / vmag, vy / vmag) if use_dir_gate else (0.0, 0.0)

    bg_min = int(cfg.get("strip_bg_ref_min_px", 4))
    bg_max = int(cfg.get("strip_bg_ref_max_px", 18))
    max_scan = int(cfg.get("strip_max_scan_px", 60))
    min_w = int(cfg.get("strip_min_width_px", 2))
    max_bg_mad = float(cfg.get("strip_max_local_bg_mad", 12.0))
    min_rev_diff = float(cfg.get("strip_min_reveal_diff", 12.0))

    strip_mask = np.zeros((H, W), dtype=bool)
    bg_ref_mask = np.zeros((H, W), dtype=bool)
    widths: list[float] = []
    valid_bg_mads: list[float] = []
    vis_records: list[list[float]] = []  # [x, y, nx, ny, width]
    n_dir_pts = 0

    for i in range(len(pts)):
        x0, y0 = float(pts[i, 0]), float(pts[i, 1])
        nx, ny = float(normals[i, 0]), float(normals[i, 1])

        # Directional disocclusion gate:
        # Foreground moves by (vx, vy) in best frame relative to background.
        # Disocclusion occurs on the trailing edge of the foreground where FG moves AWAY from BG,
        # i.e. dot(u, -n) > 0.25 (or dot(u, n) < -0.25).
        if use_dir_gate:
            proj = ux * (-nx) + uy * (-ny)
            if proj < 0.25:
                continue
        n_dir_pts += 1

        # Sample already-seen background reference segment along +n (bg_min .. bg_max px)
        bg_steps = np.arange(bg_min, bg_max + 1, dtype=np.float32)
        bx = np.round(x0 + bg_steps * nx).astype(np.int32)
        by = np.round(y0 + bg_steps * ny).astype(np.int32)
        inb = (bx >= 0) & (bx < W) & (by >= 0) & (by < H)
        bx, by = bx[inb], by[inb]
        if len(bx) < 6 or not np.all(valid_best[by, bx]):
            continue

        local_bg_mad = float(np.mean(diff_best[by, bx]))
        if local_bg_mad > max_bg_mad:
            continue

        bg_gray_line = ref_gray[by, bx]
        if not _local_texture_non_repetitive(bg_gray_line):
            continue

        bg_color_mean = np.mean(ref_f[by, bx], axis=0)
        bg_color_std = np.std(ref_f[by, bx], axis=0) + 12.0

        # Sample foreground interior color reference deeper inside FG (-max_scan..-max_scan+10 or -15..-28)
        fg_steps = np.arange(14, 28, dtype=np.float32)
        fx = np.clip(np.round(x0 - fg_steps * nx).astype(np.int32), 0, W - 1)
        fy = np.clip(np.round(y0 - fg_steps * ny).astype(np.int32), 0, H - 1)
        fg_color_mean = np.mean(ref_f[fy, fx], axis=0)

        # Scan into FG side (-n direction, 1..max_scan px) for continuous newly revealed background
        run_pts: list[tuple[int, int]] = []
        miss_streak = 0
        for s in range(1, max_scan + 1):
            px = int(round(x0 - s * nx))
            py = int(round(y0 - s * ny))
            if px < 0 or px >= W or py < 0 or py >= H:
                break
            if not valid_best[py, px] or not valid_inner[py, px]:
                break

            d_val = float(diff_best[py, px])
            pix_best = warped_best_f[py, px]
            # Continuity with adjacent seen background vs foreground interior
            dist_to_bg = float(np.mean(np.abs(pix_best - bg_color_mean)))
            dist_to_fg = float(np.mean(np.abs(pix_best - fg_color_mean)))
            within_bg_band = float(np.mean(np.abs(pix_best - bg_color_mean) / bg_color_std)) <= 2.8

            is_revealed_bg = (d_val >= min_rev_diff) and (
                (dist_to_bg < dist_to_fg * 1.15) or within_bg_band
            )
            if is_revealed_bg:
                run_pts.append((px, py))
                miss_streak = 0
            else:
                miss_streak += 1
                if miss_streak >= 2:
                    break

        w_measured = len(run_pts)
        if w_measured >= min_w:
            widths.append(float(w_measured))
            valid_bg_mads.append(local_bg_mad)
            vis_records.append([x0, y0, nx, ny, float(w_measured)])
            for px, py in run_pts:
                strip_mask[py, px] = True
                # 1-px tangential dilation only along perpendicular? No: keep exact scanned pixels to avoid inflating width!
            for px, py in zip(bx, by):
                bg_ref_mask[int(py), int(px)] = True

    unique_area_px = int(strip_mask.sum())
    valid_inner_area = max(1, int(valid_inner.sum()))
    unique_area_pct = round(100.0 * unique_area_px / valid_inner_area, 4)

    # Error estimate: quadrature sum of H_bg reprojection error + 1.0 px discrete normal localization half-width
    width_err_est = round(float(math.hypot(reproj_err_best, 1.0)), 3)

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

    # Pick frozen focus ROI (182x182 native window) maximizing unique strip pixels (deterministic, Stage 1 only)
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
        # Fallback center ROI for failure visualization
        cx, cy = W // 2, H // 2
        half = roi_size // 2
        best_roi = [max(0, cx - half), max(0, cy - half), min(W, cx + half), min(H, cy + half)]

    min_normals = int(cfg.get("strip_min_valid_normals", 25))
    min_area = int(cfg.get("strip_min_unique_area_px", 150))
    stage1_ok = (len(widths) >= min_normals) and (unique_area_px >= min_area) and (w_med >= float(min_w))
    reason = "stage1_strip_frozen" if stage1_ok else f"insufficient_strip(normals={len(widths)},area={unique_area_px},w_med={w_med})"

    return {
        "stage1_strip_ok": bool(stage1_ok),
        "stage1_reason": reason,
        "H_bg_best": H_bg_best.tolist(),
        "n_bg_inliers_best": int(n_inliers_best),
        "bg_reproj_err_best_px": round(float(reproj_err_best), 3),
        "n_boundary_pts": int(len(pts)),
        "n_directional_pts": int(n_dir_pts),
        "n_valid_normals": int(len(widths)),
        "width_median_px": w_med,
        "width_p25_px": w_p25,
        "width_p75_px": w_p75,
        "width_p90_px": w_p90,
        "width_err_est_px": width_err_est,
        "local_bg_mad_med": bg_mad_med,
        "unique_area_px": unique_area_px,
        "unique_area_pct": unique_area_pct,
        "frozen_roi_xyxy": best_roi,
        "frozen_roi_strip_px": int(best_roi_count),
        "frozen_strip_mask": strip_mask,
        "frozen_bg_ref_mask": bg_ref_mask,
        "warped_best_rgb": warped_best,
        "boundary_vis_pts": np.array(vis_records, dtype=np.float32) if vis_records else np.zeros((0, 5), dtype=np.float32),
    }


def evaluate_holdout_frame_on_frozen_strip(
    ref_rgb: np.ndarray,
    warped_best_rgb: np.ndarray,
    verify_rgb: np.ndarray,
    inv_depth_ref: np.ndarray,
    frozen_strip_mask: np.ndarray,
    frozen_bg_ref_mask: np.ndarray,
    cfg: dict[str, Any],
    device: torch.device | None = None,
) -> tuple[dict[str, Any], np.ndarray | None]:
    """Stage 2 ONLY: evaluate ONE independent holdout frame against the frozen strip mask."""
    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    H, W = ref_rgb.shape[:2]
    ref_gray = _rgb_to_gray_f32(ref_rgb)
    ver_gray = _rgb_to_gray_f32(verify_rgb)

    H_bg_v, n_inliers_v, reproj_err_v = _fit_background_homography(
        ref_gray, ver_gray, inv_depth_ref, device=device
    )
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
            "bg_reproj_err_px": round(float(reproj_err_v), 3),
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
        "bg_reproj_err_px": round(float(reproj_err_v), 3),
        "bg_ref_mad": round(bg_ref_mad, 2),
        "strip_zncc": round(strip_zncc, 3),
        "strip_mad": round(strip_mad, 2),
        "strip_vs_ref_mad": round(strip_vs_ref_mad, 2),
        "frame_pass": bool(passed),
        "fail_reason": "" if passed else "; ".join(reasons),
    }, warped_v
