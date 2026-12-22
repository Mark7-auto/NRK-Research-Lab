"""Evidence visualization for AG-02B directional normal strip & independent holdout review."""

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
    im = Image.fromarray(rgb)
    return im.resize((tw, th), Image.Resampling.BILINEAR)


def _overlay_mask(rgb: np.ndarray, mask: np.ndarray, color=(255, 40, 210), alpha: float = 0.55) -> np.ndarray:
    out = rgb.astype(np.float32).copy()
    c = np.array(color, dtype=np.float32)
    out[mask] = (1.0 - alpha) * out[mask] + alpha * c
    return np.clip(out, 0, 255).astype(np.uint8)


def save_ag02b_evidence_figure(
    out_path: Path,
    stage1_rec: dict[str, Any],
    stage2_rec: dict[str, Any],
    vis_payload: dict[str, Any],
) -> None:
    """Save 6-panel evidence figure with boundary normals, strip overlay, ROI zoom, and holdout verify."""
    ref_rgb = vis_payload.get("ref_rgb")
    if ref_rgb is None:
        return
    warped_best = vis_payload["warped_best_rgb"]
    strip_mask = vis_payload["frozen_strip_mask"]
    b_pts = vis_payload.get("boundary_vis_pts", np.zeros((0, 5)))
    rep_ver = vis_payload.get("rep_verify_rgb")
    rep_info = vis_payload.get("rep_verify_info")

    H, W = ref_rgb.shape[:2]
    s1_strip = stage1_rec.get("stage1_strip", {})
    roi = s1_strip.get("frozen_roi_xyxy") or [W // 4, H // 4, 3 * W // 4, 3 * H // 4]
    rx0, ry0, rx1, ry1 = [int(v) for v in roi]
    rx0, ry0 = max(0, rx0), max(0, ry0)
    rx1, ry1 = min(W, max(rx0 + 16, rx1)), min(H, max(ry0 + 16, ry1))

    # Panel dimensions
    pw, ph = 360, int(round(360 * H / max(W, 1)))
    ph = min(460, max(280, ph))
    pad = 12
    header_h = 74
    label_h = 20

    canvas_w = pad * 4 + pw * 3
    canvas_h = header_h + (ph + label_h + pad) * 2 + pad
    canvas = Image.new("RGB", (canvas_w, canvas_h), (18, 20, 26))
    draw = ImageDraw.Draw(canvas)

    sid = stage1_rec["id"]
    st_v2 = stage1_rec.get("status_v2_035", "?")
    st_25 = stage1_rec.get("status_dyn_025", "?")
    st_s2 = stage2_rec.get("stage2_status", "?")
    w_med = s1_strip.get("width_median_px", 0.0)
    w_p25 = s1_strip.get("width_p25_px", 0.0)
    w_p75 = s1_strip.get("width_p75_px", 0.0)
    w_p90 = s1_strip.get("width_p90_px", 0.0)
    w_err = s1_strip.get("width_err_est_px")
    area_px = s1_strip.get("unique_area_px", 0)
    area_pct = s1_strip.get("unique_area_pct", 0.0)

    line1 = (
        f"{sid} | Stage1(v2 0.35/0.25): {st_v2}/{st_25} | Stage2 Holdout: {st_s2} | "
        f"t_ref={stage1_rec.get('ref_ts_s')}s -> t_best={stage1_rec.get('best_ts_s')}s (dt={stage1_rec.get('best_dt_s')}s)"
    )
    line2 = (
        f"Parallax(640p): nf={stage1_rec.get('best_nf_pct_axis')}% dyn={round(100*stage1_rec.get('best_dynamic_outlier_ratio',0),1)}% | "
        f"NormalStrip(native {W}x{H}): med={w_med}px [P25-75:{w_p25}-{w_p75}, P90:{w_p90}, +/-{w_err}px] area={area_px}px({area_pct}%)"
    )
    line3 = (
        f"ALL Holdout Verify Frames: pass={stage2_rec.get('n_verify_pass_all')}/{stage2_rec.get('n_verify_total')} "
        f"(same_side pass={stage2_rec.get('n_verify_pass_same_side')}/{stage2_rec.get('n_verify_same_side')}, "
        f"med_bgMAD={stage2_rec.get('same_side_med_bg_mad')}, med_ZNCC={stage2_rec.get('same_side_med_strip_zncc')}, med_MAD={stage2_rec.get('same_side_med_strip_mad')})"
    )
    draw.text((pad, 8), line1, fill=(235, 240, 250))
    draw.text((pad, 28), line2, fill=(180, 215, 255))
    draw.text((pad, 48), line3, fill=(255, 220, 140))

    # Panel 1: Ref full + boundary normals + ROI box
    p1 = _resize_fit(ref_rgb, pw, ph)
    d1 = ImageDraw.Draw(p1)
    sx, sy = pw / float(W), ph / float(H)
    if len(b_pts) > 0:
        step = max(1, len(b_pts) // 250)
        for row in b_pts[::step]:
            x0, y0, nx, ny = float(row[0]) * sx, float(row[1]) * sy, float(row[2]), float(row[3])
            d1.ellipse((x0 - 1, y0 - 1, x0 + 1, y0 + 1), fill=(40, 255, 100))
            d1.line((x0, y0, x0 + nx * 8.0, y0 + ny * 8.0), fill=(0, 230, 255), width=1)
    d1.rectangle((rx0 * sx, ry0 * sy, rx1 * sx, ry1 * sy), outline=(255, 230, 0), width=2)

    # Panel 2: BG-Warped Best + frozen strip overlay
    p2_rgb = _overlay_mask(warped_best, strip_mask, color=(255, 30, 200), alpha=0.65)
    p2 = _resize_fit(p2_rgb, pw, ph)
    d2 = ImageDraw.Draw(p2)
    d2.rectangle((rx0 * sx, ry0 * sy, rx1 * sx, ry1 * sy), outline=(0, 255, 255), width=2)

    # Panel 3: |BG-Warped Best - Ref| full heatmap
    diff_full = np.mean(np.abs(warped_best.astype(np.float32) - ref_rgb.astype(np.float32)), axis=2)
    p3 = _resize_fit(_heat_rgb(diff_full, vmax=45.0), pw, ph)
    d3 = ImageDraw.Draw(p3)
    d3.rectangle((rx0 * sx, ry0 * sy, rx1 * sx, ry1 * sy), outline=(0, 255, 255), width=2)

    # Bottom row: zoomed ROI panels (nearest/bilinear clean zoom)
    roi_ref = ref_rgb[ry0:ry1, rx0:rx1]
    roi_best = warped_best[ry0:ry1, rx0:rx1]
    roi_mask = strip_mask[ry0:ry1, rx0:rx1]

    p4 = _resize_fit(roi_ref, pw, ph)
    p5 = _resize_fit(_overlay_mask(roi_best, roi_mask, color=(255, 30, 200), alpha=0.45), pw, ph)

    if rep_ver is not None and rep_info is not None:
        roi_ver = rep_ver[ry0:ry1, rx0:rx1]
        p6 = _resize_fit(roi_ver, pw, ph)
        v_lbl = (
            f"6. Holdout Verify f#{rep_info['frame_idx']} ({rep_info['side']}, dt={rep_info['dt_s']}s) "
            f"ZNCC={rep_info.get('strip_zncc')} MAD={rep_info.get('strip_mad')} {'PASS' if rep_info.get('frame_pass') else 'FAIL'}"
        )
    else:
        diff_roi = np.mean(np.abs(roi_best.astype(np.float32) - roi_ref.astype(np.float32)), axis=2)
        p6 = _resize_fit(_heat_rgb(diff_roi, vmax=45.0), pw, ph)
        v_lbl = "6. Holdout Verify: ALIGN_FAILED / UNAVAILABLE (showing Best-Ref diff)"

    panels = [
        (p1, "1. Ref + Depth Boundary (Green) & BG-Normal (Cyan) + ROI"),
        (p2, "2. BG-Warped Best + Frozen Strip Mask (Magenta)"),
        (p3, "3. |BG-Warped Best - Ref| Full Residual Heatmap"),
        (p4, f"4. ROI Zoom: Ref ({rx0},{ry0})-({rx1},{ry1})"),
        (p5, "5. ROI Zoom: BG-Warped Best + Frozen Strip"),
        (p6, v_lbl),
    ]

    for idx, (im, lbl) in enumerate(panels):
        row_i = idx // 3
        col_i = idx % 3
        x = pad + col_i * (pw + pad)
        y = header_h + row_i * (ph + label_h + pad)
        draw.text((x, y), lbl[:62], fill=(210, 215, 225))
        canvas.paste(im, (x, y + label_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
