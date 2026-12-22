"""Independent disocclusion / newly-revealed static background verification."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F

from .geometry import apply_homography, ransac_homography
from .tracking import detect_grid_features, track_bidirectional


def warp_image_by_homography(
    src_rgb_u8: np.ndarray,
    H_dst_to_src: np.ndarray,
    dst_hw: tuple[int, int],
    device: torch.device | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Warp src_rgb_u8 into dst_hw using H_dst_to_src (maps dst pixel -> src pixel).

    Returns (warped_u8 (H,W,3), valid_mask (H,W) bool).
    """
    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    dh, dw = dst_hw
    sh, sw = src_rgb_u8.shape[:2]

    ys = torch.arange(dh, dtype=torch.float32, device=device)
    xs = torch.arange(dw, dtype=torch.float32, device=device)
    yy, xx = torch.meshgrid(ys, xs, indexing="ij")
    ones = torch.ones_like(xx)
    coords = torch.stack([xx, yy, ones], dim=-1)  # (dh, dw, 3)

    H_t = torch.from_numpy(H_dst_to_src.astype(np.float32)).to(device)
    proj = coords @ H_t.T
    denom = torch.where(proj[..., 2:3].abs() < 1e-8, torch.full_like(proj[..., 2:3], 1e-8), proj[..., 2:3])
    src_xy = proj[..., :2] / denom

    valid = (
        (src_xy[..., 0] >= 1.0)
        & (src_xy[..., 0] <= sw - 2.0)
        & (src_xy[..., 1] >= 1.0)
        & (src_xy[..., 1] <= sh - 2.0)
    )
    gx = 2.0 * src_xy[..., 0] / max(1.0, float(sw - 1)) - 1.0
    gy = 2.0 * src_xy[..., 1] / max(1.0, float(sh - 1)) - 1.0
    grid = torch.stack([gx, gy], dim=-1).unsqueeze(0)

    src_t = (
        torch.from_numpy(src_rgb_u8.astype(np.float32))
        .to(device)
        .permute(2, 0, 1)
        .unsqueeze(0)
    )
    warped = F.grid_sample(src_t, grid, mode="bilinear", padding_mode="zeros", align_corners=True)
    warped_np = np.clip(warped[0].permute(1, 2, 0).detach().cpu().numpy(), 0, 255).astype(np.uint8)
    return warped_np, valid.detach().cpu().numpy()


def _rgb_to_gray_f32(rgb: np.ndarray) -> np.ndarray:
    return (
        0.299 * rgb[..., 0].astype(np.float32)
        + 0.587 * rgb[..., 1].astype(np.float32)
        + 0.114 * rgb[..., 2].astype(np.float32)
    ) / 255.0


def _zncc_masked(a: np.ndarray, b: np.ndarray, mask: np.ndarray) -> float:
    if int(mask.sum()) < 25:
        return 0.0
    va = a[mask].astype(np.float64)
    vb = b[mask].astype(np.float64)
    va -= va.mean()
    vb -= vb.mean()
    den = float(np.sqrt(np.sum(va * va) * np.sum(vb * vb)))
    if den < 1e-10:
        return 0.0
    return float(np.sum(va * vb) / den)


def _fit_background_homography(
    ref_gray: np.ndarray,
    other_gray: np.ndarray,
    inv_depth_ref: np.ndarray,
    device: torch.device,
) -> tuple[np.ndarray | None, int, float]:
    """Fit H mapping ref -> other specifically on far-depth static background features."""
    h, w = ref_gray.shape
    pts0 = detect_grid_features(ref_gray, grid_rows=8, grid_cols=8, max_per_cell=12, min_response=1.0e-4, device=device)
    if len(pts0) < 20:
        return None, 0, float("inf")
    tr = track_bidirectional(ref_gray, other_gray, pts0, levels=5, win_radius=6, max_fb_err_px=0.6, min_zncc=0.78, device=device)
    p0, p1 = tr["pts0"], tr["pts1"]
    if len(p0) < 16:
        return None, len(p0), float("inf")

    ix = np.clip(np.round(p0[:, 0]).astype(int), 0, w - 1)
    iy = np.clip(np.round(p0[:, 1]).astype(int), 0, h - 1)
    deps = inv_depth_ref[iy, ix]

    # Use bottom 50% (farther half) as background candidates; fall back to all if sparse
    bg_cut = np.percentile(deps, 50.0)
    bg_mask = deps <= bg_cut
    if int(bg_mask.sum()) < 16:
        bg_mask = np.ones(len(p0), dtype=bool)

    H, inl, errs = ransac_homography(p0[bg_mask], p1[bg_mask], thresh_px=2.0, max_iters=600)
    if H is None or int(inl.sum()) < 10:
        return None, int(bg_mask.sum()), float("inf")
    return H, int(inl.sum()), float(np.median(errs[inl]))


def verify_disoccluded_background(
    ref_rgb: np.ndarray,
    best_rgb: np.ndarray,
    verify_rgb: np.ndarray | None,
    inv_depth_ref: np.ndarray,
    nf_vec_native_px: tuple[float, float],
    device: torch.device | None = None,
) -> dict[str, Any]:
    """Check near foreground depth edges for continuous, static newly-revealed background.

    Uses independent `verify_rgb` (NOT used in keyframe selection) to confirm texture consistency.
    Excludes outer 6% frame borders so frame-edge newly-entering regions are never counted.
    """
    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    h, w = ref_rgb.shape[:2]
    ref_gray = _rgb_to_gray_f32(ref_rgb)
    best_gray = _rgb_to_gray_f32(best_rgb)

    H_best, n_bg_best, err_bg_best = _fit_background_homography(ref_gray, best_gray, inv_depth_ref, device)
    if H_best is None:
        return {"verified": False, "status": "bg_align_failed", "reason": "H_bg_best_failed"}

    best_warp, best_valid = warp_image_by_homography(best_rgb, H_best, (h, w), device=device)
    best_warp_gray = _rgb_to_gray_f32(best_warp)

    verify_warp = None
    verify_valid = None
    verify_warp_gray = None
    n_bg_verify = 0
    err_bg_verify = float("nan")
    if verify_rgb is not None:
        ver_gray = _rgb_to_gray_f32(verify_rgb)
        H_ver, n_bg_verify, err_bg_verify = _fit_background_homography(ref_gray, ver_gray, inv_depth_ref, device)
        if H_ver is not None:
            verify_warp, verify_valid = warp_image_by_homography(verify_rgb, H_ver, (h, w), device=device)
            verify_warp_gray = _rgb_to_gray_f32(verify_warp)

    # Locate foreground-background depth discontinuity edges (excluding 6% frame border!)
    gy, gx = np.gradient(inv_depth_ref)
    grad_d = np.hypot(gx, gy)
    bx, by = int(0.06 * w), int(0.06 * h)
    interior = np.zeros((h, w), dtype=bool)
    interior[by : h - by, bx : w - bx] = True

    d_thresh = max(0.015, float(np.percentile(grad_d[interior], 95.0)))
    depth_edges = (grad_d >= d_thresh) & interior

    # Expected disocclusion strip width from parallax vector (clamped to sensible ROI search window)
    vx, vy = float(nf_vec_native_px[0]), float(nf_vec_native_px[1])
    v_mag = math.hypot(vx, vy)
    strip_w = int(np.clip(round(max(v_mag, 6.0)), 6, 48))

    # Photometric difference between ref and background-warped best
    diff_ref_best = np.mean(np.abs(best_rgb.astype(np.float32) * 0.0 + best_warp.astype(np.float32) - ref_rgb.astype(np.float32)), axis=2)

    # Texture gradient of warped best (so we only score real continuous texture, not flat blur)
    bgy, bgx = np.gradient(best_warp_gray)
    tex_grad_best = np.hypot(bgx, bgy)

    # Evaluate candidate local ROIs (patches around strongest depth edges)
    # Use a coarse grid of 64x64 (or scaled) blocks centered on depth edges
    roi_half = max(36, int(round(min(h, w) * 0.07)))
    step = max(24, roi_half)
    candidates: list[dict[str, Any]] = []

    for cy in range(by + roi_half, h - by - roi_half, step):
        for cx in range(bx + roi_half, w - bx - roi_half, step):
            y0, y1 = cy - roi_half, cy + roi_half
            x0, x1 = cx - roi_half, cx + roi_half
            ed_patch = depth_edges[y0:y1, x0:x1]
            if int(ed_patch.sum()) < 20:
                continue
            val_patch = best_valid[y0:y1, x0:x1]
            if float(val_patch.mean()) < 0.95:
                continue

            d_patch = inv_depth_ref[y0:y1, x0:x1]
            d_hi = float(np.percentile(d_patch, 80.0))
            d_lo = float(np.percentile(d_patch, 20.0))
            if d_hi - d_lo < 0.12:
                continue

            fg_mask = d_patch >= float(np.percentile(d_patch, 65.0))
            bg_mask = d_patch <= float(np.percentile(d_patch, 35.0))
            # Check that already-visible background aligns cleanly!
            bg_mad = float(np.mean(diff_ref_best[y0:y1, x0:x1][bg_mask]))
            if bg_mad > 16.0:
                continue

            # Inside FG near the depth edge, pixels where best_warp differs strongly from ref
            # (meaning FG moved away, exposing BG)
            # Build edge neighborhood by simple box dilation via slicing
            fg_diff = diff_ref_best[y0:y1, x0:x1]
            reveal_mask = fg_mask & (fg_diff > max(18.0, bg_mad * 2.0))
            reveal_px = int(reveal_mask.sum())
            if reveal_px < max(60, strip_w * 4):
                continue

            # Check texture strength in revealed strip
            tex_med = float(np.median(tex_grad_best[y0:y1, x0:x1][reveal_mask]))

            # Independent verify-frame agreement inside the revealed strip!
            zncc_ver = float("nan")
            mad_ver = float("nan")
            if verify_warp_gray is not None and verify_valid is not None:
                vv = verify_valid[y0:y1, x0:x1] & reveal_mask
                if int(vv.sum()) >= 40:
                    zncc_ver = _zncc_masked(best_warp_gray[y0:y1, x0:x1], verify_warp_gray[y0:y1, x0:x1], vv)
                    mad_ver = float(
                        np.mean(
                            np.abs(
                                best_warp[y0:y1, x0:x1][vv].astype(np.float32)
                                - verify_warp[y0:y1, x0:x1][vv].astype(np.float32)
                            )
                        )
                    )

            # Combined conservative score (only high when bg aligns cleanly, texture exists, and verify agrees!)
            ver_ok = (not math.isnan(zncc_ver)) and (zncc_ver >= 0.72) and (mad_ver <= 14.0)
            score = (1.0 if ver_ok else 0.0) * (zncc_ver if not math.isnan(zncc_ver) else 0.0) * min(1.0, tex_med / 0.025) / max(1.0, bg_mad / 6.0)
            candidates.append(
                {
                    "roi_xyxy": [int(x0), int(y0), int(x1), int(y1)],
                    "bg_align_mad": round(bg_mad, 2),
                    "fg_reveal_mad": round(float(np.mean(fg_diff[reveal_mask])), 2),
                    "reveal_px": reveal_px,
                    "texture_grad_med": round(tex_med, 4),
                    "verify_zncc": None if math.isnan(zncc_ver) else round(zncc_ver, 3),
                    "verify_mad": None if math.isnan(mad_ver) else round(mad_ver, 2),
                    "verify_passed": bool(ver_ok and tex_med >= 0.015),
                    "score": round(score, 4),
                }
            )

    candidates.sort(key=lambda c: (-int(c["verify_passed"]), -c["score"]))
    best_roi = candidates[0] if candidates else None
    n_verified = sum(1 for c in candidates if c["verify_passed"])

    if best_roi is not None and best_roi["verify_passed"]:
        status = "verified_new_bg"
    elif best_roi is not None:
        status = "unverified_or_weak"
    else:
        status = "none_found"

    return {
        "verified": status == "verified_new_bg",
        "status": status,
        "n_bg_inliers_best": n_bg_best,
        "bg_reproj_err_best_px": round(err_bg_best, 3),
        "n_bg_inliers_verify": n_bg_verify,
        "bg_reproj_err_verify_px": None if math.isnan(err_bg_verify) else round(err_bg_verify, 3),
        "n_verified_rois": n_verified,
        "top_rois": candidates[:3],
        "best_warp": best_warp,
        "verify_warp": verify_warp,
        "diff_ref_best": diff_ref_best,
    }
