"""Visualization helpers for AG-02C: Method A vs C comparison + holdout ROI evidence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw


def _heat_rgb(diff_gray: np.ndarray, vmax: float = 45.0) -> np.ndarray:
    t = np.clip(diff_gray / max(vmax, 1e-6), 0.0, 1.0)
    r = np.clip(255.0 * np.minimum(1.0, t * 2.2), 0, 255)
    g = np.clip(255.0 * np.maximum(0.0, (t - 0.35) * 1.8), 0, 255)
    b = np.clip(255.0 * np.sin(t * np.pi) * 0.55, 0, 255)
    return np.stack([r, g, b], axis=-1).astype(np.uint8)


def _resize_fit(rgb: np.ndarray, tw: int, th: int) -> Image.Image:
    return Image.fromarray(rgb).resize((tw, th), Image.Resampling.BILINEAR)


def _overlay_mask(rgb: np.ndarray, mask: np.ndarray, color=(255, 35, 210), alpha: float = 0.6) -> np.ndarray:
    out = rgb.astype(np.float32).copy()
    c = np.array(color, dtype=np.float32)
    out[mask] = (1.0 - alpha) * out[mask] + alpha * c
    return np.clip(out, 0, 255).astype(np.uint8)


def save_method_comparison_figure(
    out_path: Path,
    sid: str,
    method_label: str,
    ref_rgb: np.ndarray,
    warped_best: np.ndarray | None,
    strip_mask: np.ndarray,
    boundary_vis_pts: np.ndarray,
    rep_verify_rgb: np.ndarray | None,
    rep_verify_info: dict[str, Any] | None,
    rec_summary: dict[str, Any],
) -> None:
    """Save 6-panel evidence figure for a specific (sample, method) run."""
    H, W = ref_rgb.shape[:2]
    roi = rec_summary.get("frozen_roi_xyxy") or [W // 4, H // 4, 3 * W // 4, 3 * H // 4]
    rx0, ry0, rx1, ry1 = [int(v) for v in roi]
    rx0, ry0 = max(0, rx0), max(0, ry0)
    rx1, ry1 = min(W, max(rx0 + 24, rx1)), min(H, max(ry0 + 24, ry1))

    pw, ph = 360, min(460, max(280, int(round(360 * H / max(W, 1)))))
    pad, header_h, label_h = 12, 78, 20
    canvas = Image.new("RGB", (pad * 4 + pw * 3, header_h + (ph + label_h + pad) * 2 + pad), (16, 18, 24))
    draw = ImageDraw.Draw(canvas)

    l1 = (
        f"{sid} [{method_label}] | ref={rec_summary.get('ref_idx')}({rec_summary.get('ref_ts_s')}s) -> "
        f"best={rec_summary.get('best_idx')}({rec_summary.get('best_ts_s')}s, dt={rec_summary.get('best_dt_s')}s) | "
        f"static_geom={rec_summary.get('static_geom_status')} | fusion_eligible={rec_summary.get('fusion_eligible')}"
    )
    l2 = (
        f"BG align: inl={rec_summary.get('bg_inliers')} cov={rec_summary.get('bg_cov16')} err={rec_summary.get('bg_reproj_err_med_px')}px | "
        f"Strip: norm={rec_summary.get('strip_n_valid_normals')} med={rec_summary.get('strip_width_median_px')}px "
        f"[P25-75:{rec_summary.get('strip_width_p25_px')}-{rec_summary.get('strip_width_p75_px')}, +/-{rec_summary.get('strip_width_err_est_px')}px] "
        f"area={rec_summary.get('strip_unique_area_px')}px({rec_summary.get('strip_unique_area_pct')}%)"
    )
    l3 = (
        f"Holdout(ALL/SAME): pass={rec_summary.get('n_verify_pass_all')}/{rec_summary.get('n_verify_total')} | "
        f"same={rec_summary.get('n_verify_pass_same_side')}/{rec_summary.get('n_verify_same_side')} | "
        f"repro={rec_summary.get('bg_texture_repro_status')} | "
        f"med_bgMAD={rec_summary.get('same_side_med_bg_mad')} med_ZNCC={rec_summary.get('same_side_med_strip_zncc')} med_MAD={rec_summary.get('same_side_med_strip_mad')}"
    )
    draw.text((pad, 8), l1, fill=(238, 242, 250))
    draw.text((pad, 28), l2, fill=(175, 220, 255))
    draw.text((pad, 48), l3, fill=(255, 220, 130))

    sx, sy = pw / float(W), ph / float(H)
    p1 = _resize_fit(ref_rgb, pw, ph)
    d1 = ImageDraw.Draw(p1)
    if len(boundary_vis_pts) > 0:
        step = max(1, len(boundary_vis_pts) // 260)
        for row in boundary_vis_pts[::step]:
            x0, y0, nx, ny = float(row[0]) * sx, float(row[1]) * sy, float(row[2]), float(row[3])
            d1.ellipse((x0 - 1, y0 - 1, x0 + 1, y0 + 1), fill=(50, 255, 100))
            d1.line((x0, y0, x0 + nx * 9.0, y0 + ny * 9.0), fill=(0, 230, 255), width=1)
    d1.rectangle((rx0 * sx, ry0 * sy, rx1 * sx, ry1 * sy), outline=(255, 230, 0), width=2)

    if warped_best is not None:
        p2 = _resize_fit(_overlay_mask(warped_best, strip_mask, alpha=0.65), pw, ph)
        diff_full = np.mean(np.abs(warped_best.astype(np.float32) - ref_rgb.astype(np.float32)), axis=2)
        p3 = _resize_fit(_heat_rgb(diff_full, vmax=45.0), pw, ph)
        p5 = _resize_fit(_overlay_mask(warped_best[ry0:ry1, rx0:rx1], strip_mask[ry0:ry1, rx0:rx1], alpha=0.5), pw, ph)
    else:
        black = np.zeros_like(ref_rgb)
        p2 = _resize_fit(black, pw, ph)
        p3 = _resize_fit(black, pw, ph)
        p5 = _resize_fit(black[ry0:ry1, rx0:rx1], pw, ph)

    ImageDraw.Draw(p2).rectangle((rx0 * sx, ry0 * sy, rx1 * sx, ry1 * sy), outline=(0, 255, 255), width=2)
    ImageDraw.Draw(p3).rectangle((rx0 * sx, ry0 * sy, rx1 * sx, ry1 * sy), outline=(0, 255, 255), width=2)
    p4 = _resize_fit(ref_rgb[ry0:ry1, rx0:rx1], pw, ph)

    if rep_verify_rgb is not None and rep_verify_info is not None:
        p6 = _resize_fit(rep_verify_rgb[ry0:ry1, rx0:rx1], pw, ph)
        v_lbl = (
            f"6. Verify f#{rep_verify_info['frame_idx']} ({rep_verify_info['side']}, dt={rep_verify_info['dt_s']}s) "
            f"ZNCC={rep_verify_info.get('strip_zncc')} MAD={rep_verify_info.get('strip_mad')} {'PASS' if rep_verify_info.get('frame_pass') else 'FAIL'}"
        )
    elif warped_best is not None:
        diff_roi = np.mean(np.abs(warped_best[ry0:ry1, rx0:rx1].astype(np.float32) - ref_rgb[ry0:ry1, rx0:rx1].astype(np.float32)), axis=2)
        p6 = _resize_fit(_heat_rgb(diff_roi, vmax=45.0), pw, ph)
        v_lbl = "6. Holdout Verify: ALIGN_FAILED / UNAVAILABLE (Best-Ref diff)"
    else:
        p6 = _resize_fit(np.zeros((ry1 - ry0, rx1 - rx0, 3), dtype=np.uint8), pw, ph)
        v_lbl = "6. Holdout Verify: NOT AVAILABLE (Stage1 align failed)"

    panels = [
        (p1, "1. Ref + Depth Boundary(Green) & Normal(Cyan) + ROI"),
        (p2, "2. BG-Warped Best + Frozen Strip Mask (Magenta)"),
        (p3, "3. |BG-Warped Best - Ref| Full Residual Heatmap"),
        (p4, f"4. ROI Zoom: Ref ({rx0},{ry0})-({rx1},{ry1})"),
        (p5, "5. ROI Zoom: BG-Warped Best + Frozen Strip"),
        (p6, v_lbl),
    ]
    for i, (im, lbl) in enumerate(panels):
        r, c = i // 3, i % 3
        x = pad + c * (pw + pad)
        y = header_h + r * (ph + label_h + pad)
        draw.text((x, y), lbl[:62], fill=(212, 218, 228))
        canvas.paste(im, (x, y + label_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def save_ab_side_by_side_figure(
    out_path: Path,
    sid: str,
    ref_rgb: np.ndarray,
    warped_a: np.ndarray | None,
    warped_c: np.ndarray | None,
    strip_mask_a: np.ndarray,
    strip_mask_c: np.ndarray,
    info_a: dict[str, Any],
    info_c: dict[str, Any],
) -> None:
    """Save direct side-by-side comparison of Method A (legacy direct) vs Method C (chained+layered)
    on the EXACT same (ref, best) frame pair.
    """
    H, W = ref_rgb.shape[:2]
    pw, ph = 380, min(500, max(300, int(round(380 * H / max(W, 1)))))
    pad, header_h, label_h = 12, 62, 22
    canvas = Image.new("RGB", (pad * 4 + pw * 3, header_h + ph + label_h + pad), (16, 18, 24))
    draw = ImageDraw.Draw(canvas)

    draw.text(
        (pad, 10),
        f"{sid} SAME-PAIR A vs C | ref={info_c.get('ref_idx')} -> best={info_c.get('best_idx')} (dt={info_c.get('best_dt_s')}s)",
        fill=(240, 244, 252),
    )
    draw.text(
        (pad, 32),
        f"A: inl={info_a.get('bg_inliers')} cov={info_a.get('bg_cov16')} norm={info_a.get('strip_n_valid_normals')} "
        f"  |   C: inl={info_c.get('bg_inliers')} cov={info_c.get('bg_cov16')} norm={info_c.get('strip_n_valid_normals')} "
        f"w_med={info_c.get('strip_width_median_px')}px area={info_c.get('strip_unique_area_px')}px",
        fill=(180, 225, 255),
    )

    p1 = _resize_fit(ref_rgb, pw, ph)
    p2 = _resize_fit(_overlay_mask(warped_a, strip_mask_a, alpha=0.65) if warped_a is not None else np.zeros_like(ref_rgb), pw, ph)
    p3 = _resize_fit(_overlay_mask(warped_c, strip_mask_c, alpha=0.65) if warped_c is not None else np.zeros_like(ref_rgb), pw, ph)

    items = [
        (p1, f"1. Reference Frame #{info_c.get('ref_idx')}"),
        (p2, f"2. Method A (Direct) — inl={info_a.get('bg_inliers')}, norm={info_a.get('strip_n_valid_normals')}"),
        (p3, f"3. Method C (Chained+Layered) — inl={info_c.get('bg_inliers')}, norm={info_c.get('strip_n_valid_normals')}"),
    ]
    for i, (im, lbl) in enumerate(items):
        x = pad + i * (pw + pad)
        y = header_h
        draw.text((x, y), lbl[:62], fill=(220, 225, 232))
        canvas.paste(im, (x, y + label_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
