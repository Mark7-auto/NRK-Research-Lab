"""Metrics and hole classification for B-02.5."""

from __future__ import annotations

from collections import deque
from typing import Dict

import numpy as np


def hole_analysis(mask: np.ndarray) -> Dict[str, float]:
    """4-connected hole classification compatible with B-02.

    border-connected uncovered pixels -> border; remaining interior components
    area <= 4 px -> small; >4 px -> large.
    Note: an interior hole connected to the border by a 1-px channel is counted
    as border-connected (documented limitation).
    """
    h, w = mask.shape
    uncovered = ~mask.astype(bool)
    total = uncovered.size
    if not total:
        return {
            "uncovered_px": 0,
            "uncovered_fraction": 0.0,
            "border_fraction": 0.0,
            "small_hole_fraction": 0.0,
            "large_hole_fraction": 0.0,
            "border_px": 0,
            "small_px": 0,
            "large_px": 0,
        }
    visited_border = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if uncovered[y, x] and not visited_border[y, x]:
                visited_border[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if uncovered[y, x] and not visited_border[y, x]:
                visited_border[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            yy, xx = y + dy, x + dx
            if 0 <= yy < h and 0 <= xx < w and uncovered[yy, xx] and not visited_border[yy, xx]:
                visited_border[yy, xx] = True
                q.append((yy, xx))
    border_px = int(visited_border.sum())
    rem = uncovered & (~visited_border)
    small_px = 0
    large_px = 0
    visited = np.zeros((h, w), dtype=bool)
    ys, xs = np.nonzero(rem)
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if visited[y0, x0]:
            continue
        comp = 0
        stack = [(y0, x0)]
        visited[y0, x0] = True
        while stack:
            y, x = stack.pop()
            comp += 1
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                yy, xx = y + dy, x + dx
                if 0 <= yy < h and 0 <= xx < w and rem[yy, xx] and not visited[yy, xx]:
                    visited[yy, xx] = True
                    stack.append((yy, xx))
        if comp <= 4:
            small_px += comp
        else:
            large_px += comp
    unc = int(uncovered.sum())
    return {
        "uncovered_px": unc,
        "uncovered_fraction": float(unc / total),
        "border_px": border_px,
        "small_px": int(small_px),
        "large_px": int(large_px),
        "border_fraction": float(border_px / total),
        "small_hole_fraction": float(small_px / total),
        "large_hole_fraction": float(large_px / total),
        "small_plus_large_fraction": float((small_px + large_px) / total),
    }


def _luma(rgb: np.ndarray) -> np.ndarray:
    return (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]).astype(np.float32)


def _grad_mag(gray: np.ndarray) -> np.ndarray:
    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, 1:-1] = (gray[:, 2:] - gray[:, :-2]) * 0.5
    gy[1:-1, :] = (gray[2:, :] - gray[:-2, :]) * 0.5
    return np.sqrt(gx * gx + gy * gy)


def _box_mean(x: np.ndarray, win: int) -> np.ndarray:
    import torch
    import torch.nn.functional as F

    t = torch.from_numpy(x.astype(np.float32))[None, None]
    p = win // 2
    return F.avg_pool2d(F.pad(t, (p, p, p, p), mode="replicate"), win, stride=1)[0, 0].numpy()


def ssim_simple(a: np.ndarray, b: np.ndarray, data_mask: np.ndarray, win: int = 7) -> float:
    """7x7 box-window SSIM estimator (not skimage/scipy)."""
    a = _luma(a).astype(np.float32)
    b = _luma(b).astype(np.float32)
    mu_a = _box_mean(a, win)
    mu_b = _box_mean(b, win)
    sigma_a = _box_mean(a * a, win) - mu_a * mu_a
    sigma_b = _box_mean(b * b, win) - mu_b * mu_b
    sigma_ab = _box_mean(a * b, win) - mu_a * mu_b
    c1 = 0.01**2
    c2 = 0.03**2
    ssim_map = ((2 * mu_a * mu_b + c1) * (2 * sigma_ab + c2)) / (
        (mu_a * mu_a + mu_b * mu_b + c1) * (sigma_a + sigma_b + c2) + 1e-12
    )
    m = data_mask.astype(bool)
    if not np.any(m):
        return 0.0
    return float(ssim_map[m].mean())


def synthetic_metrics(result: Dict[str, np.ndarray], gt: Dict[str, np.ndarray]) -> Dict[str, float]:
    """Metrics against synthetic ground truth (target rendering + class labels).

    gt["cls"]: 0 common visible, 1 newly exposed in target, 2 out of source view.
    """
    rgb_o = np.asarray(result["rgb"], dtype=np.float32)
    depth_o = np.asarray(result["depth"], dtype=np.float32)
    mask = np.asarray(result["mask"], dtype=bool)
    rgb_gt = np.asarray(gt["rgb"], dtype=np.float32)
    depth_gt = np.asarray(gt["depth"], dtype=np.float32)
    cls = np.asarray(gt["cls"], dtype=np.int8)
    valid = np.asarray(gt.get("valid", np.ones_like(mask)), dtype=bool)
    total = int(valid.sum())
    common = valid & (cls == 0)
    new = valid & (cls == 1)
    out_view = valid & (cls == 2)
    covered = mask & valid
    covered_total = int(covered.sum())
    common_total = int(common.sum())
    common_cov_px = int((mask & common).sum())
    out: Dict[str, float] = {}
    out["common_visible_fraction"] = float(common_total / max(total, 1))
    out["new_exposed_fraction"] = float(new.sum() / max(total, 1))
    out["out_of_source_fraction"] = float(out_view.sum() / max(total, 1))
    out["common_visible_miss_rate"] = float(1.0 - common_cov_px / max(common_total, 1))
    out["wrong_coverage_fraction"] = float((mask & (~common)).sum() / max(covered_total, 1))
    out["mask_iou_common"] = float(
        (mask & common).sum() / max((mask | common).sum(), 1)
    )
    out["mask_iou_valid"] = float((mask & valid).sum() / max((mask | valid).sum(), 1))
    # Color & depth errors on common visible & covered
    err = np.abs(rgb_o - rgb_gt).mean(axis=-1)
    mse = float(((rgb_o - rgb_gt) ** 2).mean(axis=-1)[common].mean()) if common_total else 0.0
    out["psnr_common"] = float(10.0 * np.log10(1.0 / max(mse, 1e-12)))
    mse_cov = float(((rgb_o - rgb_gt) ** 2).mean(axis=-1)[mask & common].mean()) if (mask & common).any() else 0.0
    out["psnr_common_covered"] = float(10.0 * np.log10(1.0 / max(mse_cov, 1e-12))) if (mask & common).any() else 0.0
    out["ssim_common"] = ssim_simple(rgb_o, rgb_gt, common)
    cm = mask & common
    if cm.any():
        zerr = np.abs(depth_o[cm] - depth_gt[cm])
        zrel = zerr / np.maximum(depth_gt[cm], 1e-6)
        out["depth_mae_common"] = float(zerr.mean())
        out["depth_median_err_common"] = float(np.median(zerr))
        out["depth_rel_mae_common"] = float(zrel.mean())
        out["depth_bad_10pct_fraction_common"] = float((zrel > 0.10).mean())
    else:
        out["depth_mae_common"] = 0.0
        out["depth_median_err_common"] = 0.0
        out["depth_rel_mae_common"] = 0.0
        out["depth_bad_10pct_fraction_common"] = 1.0
    out["color_mae_common_covered"] = float(err[cm].mean()) if cm.any() else 0.0
    # Edge contamination: RGB edge = top 10% luma gradient among common; depth edge = relative neighbor jump > 5%
    g_gt = _grad_mag(_luma(rgb_gt))
    if common_total:
        thr = float(np.percentile(g_gt[common], 90.0))
        rgb_edge = common & (g_gt >= thr)
    else:
        rgb_edge = np.zeros_like(common)
    dz = np.zeros_like(depth_gt)
    for axis in (0, 1):
        dz = np.maximum(dz, np.abs(np.roll(depth_gt, 1, axis=axis) - depth_gt) / np.maximum(depth_gt, 1e-6))
        dz = np.maximum(dz, np.abs(np.roll(depth_gt, -1, axis=axis) - depth_gt) / np.maximum(depth_gt, 1e-6))
    depth_edge = common & (dz > 0.05)
    for tag, emask in (("rgb_edge", rgb_edge), ("depth_edge", depth_edge)):
        mm = mask & emask
        out[f"{tag}_covered_fraction"] = float(mm.sum() / max(emask.sum(), 1))
        if mm.any():
            out[f"{tag}_color_mae"] = float(err[mm].mean())
            out[f"{tag}_bleed_fraction"] = float((err[mm] > 0.10).mean())
        else:
            out[f"{tag}_color_mae"] = 0.0
            out[f"{tag}_bleed_fraction"] = 0.0
    # Sharpness ratio on common & covered (luma gradient)
    g_o = _grad_mag(_luma(rgb_o))
    if cm.any():
        # restrict statistic to eroded core to avoid holes dominating
        out["sharpness_ratio"] = float(g_o[cm].mean() / max(g_gt[cm].mean(), 1e-8))
    else:
        out["sharpness_ratio"] = 0.0
    # Holes (using B-02 compatible classification on mask & valid)
    holes = hole_analysis(mask & valid)
    out.update(
        {
            "uncovered_fraction": holes["uncovered_fraction"],
            "border_fraction": holes["border_fraction"],
            "small_hole_fraction": holes["small_hole_fraction"],
            "large_hole_fraction": holes["large_hole_fraction"],
            "small_plus_large_fraction": holes["small_plus_large_fraction"],
        }
    )
    # confidence / conflict extras
    if "low_confidence" in result:
        lc = np.asarray(result["low_confidence"], dtype=bool)
        out["low_confidence_fraction"] = float((lc & mask).sum() / max(covered_total, 1))
        if "confidence" in result:
            conf = np.asarray(result["confidence"], dtype=np.float32)
            out["mean_coverage_confidence"] = float(conf[mask].mean()) if mask.any() else 0.0
    if "conflict" in result:
        conf = np.asarray(result["conflict"], dtype=bool)
        out["conflict_fraction"] = float((conf & mask).sum() / max(covered_total, 1))
    return out


def real_metrics(result: Dict[str, np.ndarray]) -> Dict[str, float]:
    """No-GT diagnostic metrics for a real photo reprojection."""
    mask = np.asarray(result["mask"], dtype=bool)
    rgb = np.asarray(result["rgb"], dtype=np.float32)
    holes = hole_analysis(mask)
    out: Dict[str, float] = dict(holes)
    gray = _luma(rgb)
    gm = _grad_mag(gray)
    out["sharpness_luma_grad_mean"] = float(gm[mask].mean()) if mask.any() else 0.0
    out["covered_fraction"] = float(mask.mean())
    if "conflict" in result:
        conf = np.asarray(result["conflict"], dtype=bool)
        out["conflict_fraction"] = float((conf & mask).sum() / max(mask.sum(), 1))
        out["conflict_pixels"] = int((conf & mask).sum())
    if "low_confidence" in result:
        lc = np.asarray(result["low_confidence"], dtype=bool)
        out["low_confidence_fraction"] = float((lc & mask).sum() / max(mask.sum(), 1))
        out["low_confidence_pixels"] = int((lc & mask).sum())
        if "confidence" in result:
            conf_m = np.asarray(result["confidence"], dtype=np.float32)
            out["mean_coverage_confidence"] = float(conf_m[mask].mean()) if mask.any() else 0.0
    return out
