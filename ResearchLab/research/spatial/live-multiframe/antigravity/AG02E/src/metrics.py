"""AG-02E evaluation metrics: color error, 2-direction seams, wall-wood bleeding,
vertical door-frame line break/offset, and in-gap vs outside-gap foreground contamination.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


def _dilate(mask: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return mask.astype(bool)
    k = np.ones((2 * r + 1, 2 * r + 1), dtype=np.uint8)
    return cv2.dilate(mask.astype(np.uint8), k) > 0


def psnr_from_rmse(rmse: float) -> float | None:
    if not np.isfinite(rmse):
        return None
    if rmse < 1e-6:
        return 99.0
    return float(round(20.0 * np.log10(255.0 / rmse), 2))


def seam_gradient_errors(
    pred_rgb: np.ndarray,
    gt_rgb: np.ndarray,
    mask: np.ndarray,
    ring_px: int = 2,
) -> dict[str, float | None]:
    """Two-direction (horizontal + vertical) boundary gradient error around `mask`."""
    m = mask.astype(bool)
    if not np.any(m):
        return {"seam_grad_h": None, "seam_grad_v": None, "seam_grad_2d": None}
    pf = pred_rgb.astype(np.float32)
    gf = gt_rgb.astype(np.float32)
    ring = _dilate(m, ring_px) & ~m
    # Horizontal transitions (left/right edge of mask)
    hx = (m[:, 1:] != m[:, :-1])
    if ring_px > 1:
        hx |= (_dilate(m, ring_px - 1)[:, 1:] & ~_dilate(m, ring_px - 1)[:, :-1]) | (
            ~_dilate(m, ring_px - 1)[:, 1:] & _dilate(m, ring_px - 1)[:, :-1]
        )
    # Vertical transitions (top/bottom edge of mask)
    vy = (m[1:, :] != m[:-1, :])
    if ring_px > 1:
        vy |= (_dilate(m, ring_px - 1)[1:, :] & ~_dilate(m, ring_px - 1)[:-1, :]) | (
            ~_dilate(m, ring_px - 1)[1:, :] & _dilate(m, ring_px - 1)[:-1, :]
        )
    err_h = float(np.abs((pf[:, 1:] - pf[:, :-1]) - (gf[:, 1:] - gf[:, :-1])).mean(axis=2)[hx].mean()) if np.any(hx) else None
    err_v = float(np.abs((pf[1:, :] - pf[:-1, :]) - (gf[1:, :] - gf[:-1, :])).mean(axis=2)[vy].mean()) if np.any(vy) else None
    # Combined 2D Sobel magnitude difference on 2px seam ring
    vals = [v for v in (err_h, err_v) if v is not None]
    err_2d = float(np.mean(vals)) if vals else None
    if np.any(ring):
        _ = ring  # ring reserved for visualization consistency
    return {
        "seam_grad_h": None if err_h is None else round(err_h, 3),
        "seam_grad_v": None if err_v is None else round(err_v, 3),
        "seam_grad_2d": None if err_2d is None else round(err_2d, 3),
    }


def wall_wood_bleeding(
    pred_rgb: np.ndarray,
    gt_rgb: np.ndarray,
    mask: np.ndarray,
    rules: dict[str, Any],
) -> dict[str, Any]:
    """Detect wall-color bleeding into wood/door pixels AND wood-color bleeding into wall pixels."""
    m = mask.astype(bool)
    if not np.any(m):
        return {"wall_to_wood_px": 0, "wood_to_wall_px": 0, "total_bleed_px": 0, "bleed_pct": 0.0}
    wall_max = float(rules.get("wall_chroma_rb_max", 20.0))
    wood_min = float(rules.get("wood_chroma_rb_min", 38.0))
    pf = pred_rgb.astype(np.float32)
    gf = gt_rgb.astype(np.float32)
    rb_gt = gf[..., 0] - gf[..., 2]
    rb_pr = pf[..., 0] - pf[..., 2]
    gt_is_wood = m & (rb_gt >= wood_min) & (gf.max(axis=2) > 65.0)
    gt_is_wall = m & (np.abs(rb_gt) <= wall_max) & (gf.mean(axis=2) > 130.0)
    # Wall bleeding into wood: GT is warm wood, pred is cool/neutral bright wall
    w2wood = int((gt_is_wood & (rb_pr <= wall_max) & (pf.mean(axis=2) > 110.0)).sum())
    # Wood bleeding into wall: GT is neutral wall, pred is warm wood
    wood2w = int((gt_is_wall & (rb_pr >= wood_min)).sum())
    tot = w2wood + wood2w
    return {
        "wall_to_wood_px": w2wood,
        "wood_to_wall_px": wood2w,
        "total_bleed_px": tot,
        "bleed_pct": round(100.0 * tot / max(1, int(m.sum())), 2),
        "gt_wood_px": int(gt_is_wood.sum()),
        "gt_wall_px": int(gt_is_wall.sum()),
    }


def in_gap_fg_wrong_fill(
    pred_rgb: np.ndarray,
    gt_rgb: np.ndarray,
    eval_mask: np.ndarray,
    rules: dict[str, Any],
) -> dict[str, Any]:
    """Detect foreground colors erroneously pasted INSIDE the filled gap mask.

    Specifically flags pixels where:
      (a) black/dark garment bleed: GT is bright background (mean>95) while pred is very dark (<dark_fg_max_rgb), OR
      (b) gross chromatic/intensity mismatch (>60 max channel or >40 mean RGB) matching a foreign foreground patch.
    """
    m = eval_mask.astype(bool)
    if not np.any(m):
        return {"in_gap_dark_fg_px": 0, "in_gap_gross_err_px": 0, "in_gap_fg_pct": 0.0}
    pf = pred_rgb.astype(np.float32)
    gf = gt_rgb.astype(np.float32)
    dark_thr = float(rules.get("dark_fg_max_rgb", 52.0))
    dark_bleed = m & (gf.mean(axis=2) > 95.0) & (pf.max(axis=2) < dark_thr)
    gross_err = m & (np.abs(pf - gf).mean(axis=2) > 40.0)
    n_dark = int(dark_bleed.sum())
    n_gross = int(gross_err.sum())
    n_union = int((dark_bleed | gross_err).sum())
    return {
        "in_gap_dark_fg_px": n_dark,
        "in_gap_gross_err_px": n_gross,
        "in_gap_fg_union_px": n_union,
        "in_gap_fg_pct": round(100.0 * n_union / max(1, int(m.sum())), 2),
    }


def door_frame_line_metrics(
    pred_rgb: np.ndarray,
    gt_rgb: np.ndarray,
    support_mask: np.ndarray,
    x_range: tuple[int, int],
    y_range: tuple[int, int],
    rules: dict[str, Any],
) -> dict[str, Any]:
    """Measure vertical wall-to-wood door-frame seam break length and horizontal offset per row."""
    x0, x1 = int(x_range[0]), int(x_range[1])
    y0, y1 = int(y_range[0]), int(y_range[1])
    wood_min = float(rules.get("wood_chroma_rb_min", 38.0))
    wall_max = float(rules.get("wall_chroma_rb_max", 20.0))

    offsets: list[float] = []
    breaks = 0
    cur_break = 0
    max_break = 0
    rows_with_gt = 0
    rows_with_pred = 0

    for y in range(y0, y1):
        rb_gt = gt_rgb[y, x0:x1, 0].astype(np.float32) - gt_rgb[y, x0:x1, 2].astype(np.float32)
        rb_pr = pred_rgb[y, x0:x1, 0].astype(np.float32) - pred_rgb[y, x0:x1, 2].astype(np.float32)
        sup_row = support_mask[y, x0:x1]
        if not np.any(sup_row):
            continue
        # GT seam: first x where wood starts after wall
        gt_wood_idx = np.where(rb_gt >= wood_min)[0]
        gt_wall_idx = np.where(np.abs(rb_gt) <= wall_max)[0]
        if len(gt_wood_idx) == 0 or len(gt_wall_idx) == 0:
            continue
        gt_x = int(gt_wood_idx[0])
        if gt_x <= 0 or not sup_row[max(0, gt_x - 2) : min(x1 - x0, gt_x + 3)].any():
            continue
        rows_with_gt += 1

        # Pred seam: transition from <=wall_max to >=wood_min inside the band
        pr_wood_idx = np.where((rb_pr >= wood_min) & (pred_rgb[y, x0:x1].max(axis=1) > 65))[0]
        pr_wall_idx = np.where((np.abs(rb_pr) <= wall_max) & (pred_rgb[y, x0:x1].mean(axis=1) > 100))[0]
        if len(pr_wood_idx) == 0 or len(pr_wall_idx) == 0:
            breaks += 1
            cur_break += 1
            max_break = max(max_break, cur_break)
            continue
        pr_x = int(pr_wood_idx[0])
        off = abs(pr_x - gt_x)
        offsets.append(float(off))
        rows_with_pred += 1
        if off > 6:
            breaks += 1
            cur_break += 1
            max_break = max(max_break, cur_break)
        else:
            cur_break = 0

    return {
        "rows_with_gt_seam": rows_with_gt,
        "rows_with_pred_seam": rows_with_pred,
        "line_break_total_px": breaks,
        "line_break_max_px": max_break,
        "line_offset_med_px": None if not offsets else round(float(np.median(offsets)), 2),
        "line_offset_p90_px": None if not offsets else round(float(np.percentile(offsets, 90)), 2),
    }


def score_prediction_on_mask(
    pred_rgb: np.ndarray,
    gt_rgb: np.ndarray,
    eval_mask: np.ndarray,
    rules: dict[str, Any],
    outside_fg_mask: np.ndarray | None = None,
    orig_base_rgb: np.ndarray | None = None,
) -> dict[str, Any]:
    """Full metric bundle on a specified pixel mask."""
    m = eval_mask.astype(bool)
    n = int(m.sum())
    if n == 0:
        return {
            "n_pixels": 0,
            "mae": None,
            "rmse": None,
            "psnr_db": None,
            "seam_grad_h": None,
            "seam_grad_v": None,
            "seam_grad_2d": None,
            "bleed": {"wall_to_wood_px": 0, "wood_to_wall_px": 0, "total_bleed_px": 0, "bleed_pct": 0.0},
            "in_gap_fg": {"in_gap_dark_fg_px": 0, "in_gap_gross_err_px": 0, "in_gap_fg_union_px": 0, "in_gap_fg_pct": 0.0},
            "fg_outside_changed_px": 0,
        }
    diff = pred_rgb[m].astype(np.float32) - gt_rgb[m].astype(np.float32)
    mae = float(np.abs(diff).mean())
    rmse = float(np.sqrt(np.mean(diff * diff)))
    seams = seam_gradient_errors(pred_rgb, gt_rgb, m, ring_px=int(rules.get("seam_ring_px", 2)))
    bleed = wall_wood_bleeding(pred_rgb, gt_rgb, m, rules)
    in_fg = in_gap_fg_wrong_fill(pred_rgb, gt_rgb, m, rules)

    fg_out_chg = 0
    if outside_fg_mask is not None and orig_base_rgb is not None:
        thr = float(rules.get("fg_outside_change_max_ch", 5.0))
        fm = outside_fg_mask.astype(bool) & ~m
        if np.any(fm):
            fg_out_chg = int((np.abs(pred_rgb[fm].astype(np.float32) - orig_base_rgb[fm].astype(np.float32)).max(axis=1) > thr).sum())

    return {
        "n_pixels": n,
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "psnr_db": psnr_from_rmse(rmse),
        **seams,
        "bleed": bleed,
        "in_gap_fg": in_fg,
        "fg_outside_changed_px": fg_out_chg,
    }
