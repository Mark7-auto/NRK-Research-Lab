"""Pure PIL/NumPy visual comparison figure generator for AG-02."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw


def _resize_to_height(rgb: np.ndarray, target_h: int) -> np.ndarray:
    h, w = rgb.shape[:2]
    new_w = max(1, int(round(w * target_h / float(h))))
    return np.asarray(Image.fromarray(rgb).resize((new_w, target_h), Image.Resampling.BICUBIC))


def _draw_tracks_overlay(
    rgb: np.ndarray,
    pts0: np.ndarray,
    res_vec: np.ndarray,
    static_mask: np.ndarray,
    scale_vec: float = 5.0,
) -> np.ndarray:
    im = Image.fromarray(rgb.copy())
    draw = ImageDraw.Draw(im)
    for i in range(len(pts0)):
        x0, y0 = float(pts0[i, 0]), float(pts0[i, 1])
        dx, dy = float(res_vec[i, 0]) * scale_vec, float(res_vec[i, 1]) * scale_vec
        is_st = bool(static_mask[i])
        color = (0, 230, 120) if is_st else (255, 60, 60)
        draw.line([(x0, y0), (x0 + dx, y0 + dy)], fill=color, width=2)
        draw.ellipse([x0 - 2, y0 - 2, x0 + 2, y0 + 2], fill=color)
    return np.asarray(im)


def _colorize_diff(diff: np.ndarray, vmax: float = 45.0) -> np.ndarray:
    norm = np.clip(diff / max(vmax, 1e-6), 0.0, 1.0)
    # Inferno-like simple ramp: dark purple -> orange -> yellow
    r = np.clip(norm * 2.2, 0.0, 1.0)
    g = np.clip((norm - 0.35) * 1.8, 0.0, 1.0)
    b = np.clip(0.35 - np.abs(norm - 0.25) * 1.4, 0.0, 1.0)
    out = np.stack([r, g, b], axis=-1)
    return (out * 255.0).astype(np.uint8)


def save_sample_comparison_figure(
    out_path: Path,
    sample_id: str,
    status: str,
    ref_rgb: np.ndarray,
    best_rgb: np.ndarray,
    verify_rgb: np.ndarray | None,
    best_warp: np.ndarray,
    verify_warp: np.ndarray | None,
    diff_ref_best: np.ndarray,
    pts0: np.ndarray,
    res_vec: np.ndarray,
    static_mask: np.ndarray,
    meta: dict[str, Any],
    roi_xyxy: list[int] | None = None,
) -> None:
    """Create a rich, annotated multi-panel comparison figure with zoomed local crops."""
    panel_h = 460
    h, w = ref_rgb.shape[:2]

    # Top row: [1] Ref + ROI box, [2] Best frame, [3] H-residual tracks (green=static, red=dynamic), [4] |Best_warp - Ref| heatmap
    ref_box = ref_rgb.copy()
    if roi_xyxy is not None:
        im_b = Image.fromarray(ref_box)
        dr = ImageDraw.Draw(im_b)
        x0, y0, x1, y1 = roi_xyxy
        for t in range(4):
            dr.rectangle([x0 - t, y0 - t, x1 + t, y1 + t], outline=(255, 220, 0))
        ref_box = np.asarray(im_b)

    tracks_img = _draw_tracks_overlay(ref_rgb, pts0, res_vec, static_mask, scale_vec=6.0)
    diff_img = _colorize_diff(diff_ref_best, vmax=45.0)
    if roi_xyxy is not None:
        im_d = Image.fromarray(diff_img)
        dr = ImageDraw.Draw(im_d)
        x0, y0, x1, y1 = roi_xyxy
        for t in range(3):
            dr.rectangle([x0 - t, y0 - t, x1 + t, y1 + t], outline=(0, 255, 255))
        diff_img = np.asarray(im_d)

    p1 = _resize_to_height(ref_box, panel_h)
    p2 = _resize_to_height(best_rgb, panel_h)
    p3 = _resize_to_height(tracks_img, panel_h)
    p4 = _resize_to_height(diff_img, panel_h)

    pw = p1.shape[1]
    pad = 12
    header_h = 72
    sub_h = 26

    # Bottom row: Zoomed ROI crops (Ref | Best_warp(BG-aligned) | Verify_warp(BG-aligned) | Diff crop)
    has_crop = roi_xyxy is not None
    crop_h = 280 if has_crop else 0
    total_w = 4 * pw + 5 * pad
    total_h = header_h + sub_h + panel_h + pad + (sub_h + crop_h + pad if has_crop else 0) + pad

    canvas = Image.new("RGB", (total_w, total_h), (20, 22, 26))
    draw = ImageDraw.Draw(canvas)

    # Header text
    nf_w = meta.get("best_nf_pct_w", 0.0)
    nf_h = meta.get("best_nf_pct_h", 0.0)
    nf_px = meta.get("best_nf_mag_px", 0.0)
    vx, vy = meta.get("best_nf_vec_px", [0.0, 0.0])
    ang = math.degrees(math.atan2(vy, vx)) if math.hypot(vx, vy) > 1e-6 else 0.0
    title = (
        f"{sample_id}  |  Status: {status.upper()}  |  t_ref={meta.get('ref_ts_s')}s -> t_best={meta.get('best_ts_s')}s "
        f"(dt={meta.get('best_dt_s')}s)  |  t_verify={meta.get('verify_ts_s')}s"
    )
    subtitle = (
        f"Parallax(near-far): {nf_px:.2f}px@640p (dX={nf_w:.2f}%W, dY={nf_h:.2f}%H, dir={ang:+.0f}deg)  |  "
        f"H_p90={meta.get('best_static_h_p90_px')}px  GRIC_diff={meta.get('best_gric_diff')}  "
        f"depth_rho={meta.get('best_depth_rho')}  dir_cons={meta.get('cross_frame_dir_consistency')}  "
        f"dyn_out={meta.get('best_dynamic_outlier_ratio', 0)*100:.1f}%"
    )
    draw.text((pad, 10), title, fill=(245, 245, 245))
    draw.text((pad, 36), subtitle, fill=(185, 210, 240))

    labels_top = [
        f"1. Ref (t={meta.get('ref_ts_s')}s) [Yellow=ROI]",
        f"2. Keyframe (t={meta.get('best_ts_s')}s)",
        "3. H-Residual Tracks (x6; Green=Static, Red=Dyn)",
        "4. |BG-Warped Best - Ref| (Cyan=ROI)",
    ]
    y_top = header_h
    for i, (arr, lab) in enumerate(zip([p1, p2, p3, p4], labels_top)):
        x = pad + i * (pw + pad)
        draw.text((x, y_top), lab, fill=(230, 230, 230))
        canvas.paste(Image.fromarray(arr), (x, y_top + sub_h))

    if has_crop and roi_xyxy is not None:
        x0, y0, x1, y1 = roi_xyxy
        c_ref = np.asarray(Image.fromarray(ref_rgb[y0:y1, x0:x1]).resize((pw, crop_h), Image.Resampling.NEAREST))
        c_best = np.asarray(Image.fromarray(best_warp[y0:y1, x0:x1]).resize((pw, crop_h), Image.Resampling.NEAREST))
        if verify_warp is not None:
            c_ver = np.asarray(Image.fromarray(verify_warp[y0:y1, x0:x1]).resize((pw, crop_h), Image.Resampling.NEAREST))
        else:
            c_ver = np.zeros((crop_h, pw, 3), dtype=np.uint8)
        c_dif = np.asarray(
            Image.fromarray(_colorize_diff(diff_ref_best[y0:y1, x0:x1], vmax=45.0)).resize((pw, crop_h), Image.Resampling.NEAREST)
        )

        dis_txt = meta.get("disocc_note", "")
        labels_bot = [
            f"5. ROI Zoom: Ref ({x0},{y0})-({x1},{y1})",
            "6. ROI Zoom: BG-Warped Best (disocc check)",
            f"7. ROI Zoom: BG-Warped Verify (t={meta.get('verify_ts_s')}s)",
            f"8. ROI Diff | {dis_txt}",
        ]
        y_bot = header_h + sub_h + panel_h + pad
        for i, (arr, lab) in enumerate(zip([c_ref, c_best, c_ver, c_dif], labels_bot)):
            x = pad + i * (pw + pad)
            draw.text((x, y_bot), lab, fill=(255, 225, 130))
            canvas.paste(Image.fromarray(arr), (x, y_bot + sub_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, optimize=True)
