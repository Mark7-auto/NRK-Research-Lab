"""Evaluation metric helpers for C-04O matching AG02E/frozen_eval_config.json formulas exactly.

Evaluation-only module; zero outputs leak into atlas construction.
Uses 'NA' for empty pixel sets rather than misleading zero errors.
"""
from __future__ import annotations

from typing import Any
import cv2
import numpy as np


def _dilate(mask: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return mask.astype(bool)
    return cv2.dilate(mask.astype(np.uint8), np.ones((2 * r + 1, 2 * r + 1), dtype=np.uint8)) > 0


def psnr_from_rmse(rmse: float) -> float | str:
    if not np.isfinite(rmse):
        return "NA"
    if rmse < 1e-6:
        return 99.0
    return float(round(20.0 * np.log10(255.0 / rmse), 2))


def sharpness_metrics(img_rgb: np.ndarray, mask: np.ndarray) -> dict[str, float | str]:
    """Compute local sharpness (Laplacian variance & Tenengrad gradient energy) on `mask`."""
    m = mask.astype(bool)
    if int(m.sum()) < 4:
        return {"lap_var": "NA", "tenengrad": "NA"}
    gray = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    lap = cv2.Laplacian(gray, cv2.CV_32F, ksize=3)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad_e = np.sqrt(gx * gx + gy * gy)
    return {
        "lap_var": round(float(np.var(lap[m])), 2),
        "tenengrad": round(float(np.mean(grad_e[m])), 2),
    }


def seam_gradient_errors(pred_rgb: np.ndarray, gt_rgb: np.ndarray, mask: np.ndarray, ring_px: int = 2) -> dict[str, float | str]:
    m = mask.astype(bool)
    if not np.any(m):
        return {"seam_grad_h": "NA", "seam_grad_v": "NA", "seam_grad_2d": "NA"}
    pf = pred_rgb.astype(np.float32)
    gf = gt_rgb.astype(np.float32)
    hx = m[:, 1:] != m[:, :-1]
    if ring_px > 1:
        d = _dilate(m, ring_px - 1)
        hx |= (d[:, 1:] & ~d[:, :-1]) | (~d[:, 1:] & d[:, :-1])
    vy = m[1:, :] != m[:-1, :]
    if ring_px > 1:
        d = _dilate(m, ring_px - 1)
        vy |= (d[1:, :] & ~d[:-1, :]) | (~d[1:, :] & d[:-1, :])
    err_h = float(np.abs((pf[:, 1:] - pf[:, :-1]) - (gf[:, 1:] - gf[:, :-1])).mean(axis=2)[hx].mean()) if np.any(hx) else None
    err_v = float(np.abs((pf[1:, :] - pf[:-1, :]) - (gf[1:, :] - gf[:-1, :])).mean(axis=2)[vy].mean()) if np.any(vy) else None
    vals = [v for v in (err_h, err_v) if v is not None]
    err_2d = float(np.mean(vals)) if vals else None
    return {
        "seam_grad_h": "NA" if err_h is None else round(err_h, 3),
        "seam_grad_v": "NA" if err_v is None else round(err_v, 3),
        "seam_grad_2d": "NA" if err_2d is None else round(err_2d, 3),
    }


def wall_wood_bleeding(pred_rgb: np.ndarray, gt_rgb: np.ndarray, mask: np.ndarray, rules: dict[str, Any]) -> dict[str, Any]:
    m = mask.astype(bool)
    if not np.any(m):
        return {"wall_to_wood_px": 0, "wood_to_wall_px": 0, "total_bleed_px": 0, "bleed_pct": "NA"}
    wall_max = float(rules.get("wall_chroma_rb_max", 20.0))
    wood_min = float(rules.get("wood_chroma_rb_min", 38.0))
    pf = pred_rgb.astype(np.float32)
    gf = gt_rgb.astype(np.float32)
    rb_gt = gf[..., 0] - gf[..., 2]
    rb_pr = pf[..., 0] - pf[..., 2]
    gt_is_wood = m & (rb_gt >= wood_min) & (gf.max(axis=2) > 65.0)
    gt_is_wall = m & (np.abs(rb_gt) <= wall_max) & (gf.mean(axis=2) > 130.0)
    w2wood = int((gt_is_wood & (rb_pr <= wall_max) & (pf.mean(axis=2) > 110.0)).sum())
    wood2w = int((gt_is_wall & (rb_pr >= wood_min)).sum())
    tot = w2wood + wood2w
    return {
        "wall_to_wood_px": w2wood,
        "wood_to_wall_px": wood2w,
        "total_bleed_px": tot,
        "bleed_pct": round(100.0 * tot / int(m.sum()), 2),
    }


def in_gap_fg_wrong_fill(pred_rgb: np.ndarray, gt_rgb: np.ndarray, mask: np.ndarray, rules: dict[str, Any]) -> dict[str, Any]:
    m = mask.astype(bool)
    if not np.any(m):
        return {"in_gap_dark_fg_px": 0, "in_gap_gross_err_px": 0, "in_gap_fg_pct": "NA"}
    pf = pred_rgb.astype(np.float32)
    gf = gt_rgb.astype(np.float32)
    dark_thr = float(rules.get("dark_fg_max_rgb", 52.0))
    dark_bleed = m & (gf.mean(axis=2) > 95.0) & (pf.max(axis=2) < dark_thr)
    gross_err = m & (np.abs(pf - gf).mean(axis=2) > 40.0)
    n_union = int((dark_bleed | gross_err).sum())
    return {
        "in_gap_dark_fg_px": int(dark_bleed.sum()),
        "in_gap_gross_err_px": int(gross_err.sum()),
        "in_gap_fg_pct": round(100.0 * n_union / int(m.sum()), 2),
    }


def door_frame_line_metrics(
    pred_rgb: np.ndarray,
    gt_rgb: np.ndarray,
    support_mask: np.ndarray,
    x_range: tuple[int, int],
    y_range: tuple[int, int],
    rules: dict[str, Any],
) -> dict[str, Any]:
    x0, x1 = int(x_range[0]), int(x_range[1])
    y0, y1 = int(y_range[0]), int(y_range[1])
    wood_min = float(rules.get("wood_chroma_rb_min", 38.0))
    wall_max = float(rules.get("wall_chroma_rb_max", 20.0))

    offsets: list[float] = []
    breaks = 0
    cur_break = 0
    max_break = 0
    rows_gt = 0
    rows_pr = 0
    for y in range(y0, y1):
        rb_gt = gt_rgb[y, x0:x1, 0].astype(np.float32) - gt_rgb[y, x0:x1, 2].astype(np.float32)
        rb_pr = pred_rgb[y, x0:x1, 0].astype(np.float32) - pred_rgb[y, x0:x1, 2].astype(np.float32)
        sup_row = support_mask[y, x0:x1]
        if not np.any(sup_row):
            continue
        gt_wood = np.where(rb_gt >= wood_min)[0]
        gt_wall = np.where(np.abs(rb_gt) <= wall_max)[0]
        if len(gt_wood) == 0 or len(gt_wall) == 0:
            continue
        gt_x = int(gt_wood[0])
        if gt_x <= 0 or not sup_row[max(0, gt_x - 2) : min(x1 - x0, gt_x + 3)].any():
            continue
        rows_gt += 1
        pr_wood = np.where((rb_pr >= wood_min) & (pred_rgb[y, x0:x1].max(axis=1) > 65))[0]
        pr_wall = np.where((np.abs(rb_pr) <= wall_max) & (pred_rgb[y, x0:x1].mean(axis=1) > 100))[0]
        if len(pr_wood) == 0 or len(pr_wall) == 0:
            breaks += 1
            cur_break += 1
            max_break = max(max_break, cur_break)
            continue
        off = abs(int(pr_wood[0]) - gt_x)
        offsets.append(float(off))
        rows_pr += 1
        if off > 6:
            breaks += 1
            cur_break += 1
            max_break = max(max_break, cur_break)
        else:
            cur_break = 0
    return {
        "rows_with_gt_seam": rows_gt,
        "rows_with_pred_seam": rows_pr,
        "line_break_total_px": breaks if rows_gt > 0 else "NA",
        "line_break_max_px": max_break if rows_gt > 0 else "NA",
        "line_offset_med_px": "NA" if not offsets else round(float(np.median(offsets)), 2),
        "line_offset_p90_px": "NA" if not offsets else round(float(np.percentile(offsets, 90)), 2),
    }


def score_mask_bundle(
    pred_rgb: np.ndarray,
    gt_rgb: np.ndarray,
    eval_mask: np.ndarray,
    rules: dict[str, Any],
) -> dict[str, Any]:
    m = eval_mask.astype(bool)
    n = int(m.sum())
    if n == 0:
        return {
            "n_pixels": 0,
            "mae": "NA",
            "rmse": "NA",
            "psnr_db": "NA",
            "seam_grad_2d": "NA",
            "bleed_pct": "NA",
            "wall_to_wood_px": 0,
            "wood_to_wall_px": 0,
            "in_gap_fg_pct": "NA",
            "lap_var": "NA",
            "tenengrad": "NA",
        }
    diff = pred_rgb[m].astype(np.float32) - gt_rgb[m].astype(np.float32)
    mae = float(np.abs(diff).mean())
    rmse = float(np.sqrt(np.mean(diff * diff)))
    seams = seam_gradient_errors(pred_rgb, gt_rgb, m, ring_px=int(rules.get("seam_ring_px", 2)))
    bleed = wall_wood_bleeding(pred_rgb, gt_rgb, m, rules)
    in_fg = in_gap_fg_wrong_fill(pred_rgb, gt_rgb, m, rules)
    sharp = sharpness_metrics(pred_rgb, m)
    return {
        "n_pixels": n,
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "psnr_db": psnr_from_rmse(rmse),
        "seam_grad_2d": seams["seam_grad_2d"],
        "bleed_pct": bleed["bleed_pct"],
        "wall_to_wood_px": bleed["wall_to_wood_px"],
        "wood_to_wall_px": bleed["wood_to_wall_px"],
        "in_gap_fg_pct": in_fg["in_gap_fg_pct"],
        **sharp,
    }
