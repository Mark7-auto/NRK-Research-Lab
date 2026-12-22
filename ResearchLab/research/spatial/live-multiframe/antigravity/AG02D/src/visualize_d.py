"""Visualization helpers for AG-02D: frozen ROIs, alignment model zooms, gap benchmark, natural verify."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw


def _resize(rgb: np.ndarray, tw: int, th: int) -> Image.Image:
    return Image.fromarray(rgb).resize((tw, th), Image.Resampling.BILINEAR)


def _heat(diff: np.ndarray, vmax: float = 40.0) -> np.ndarray:
    t = np.clip(diff / max(vmax, 1e-6), 0.0, 1.0)
    r = np.clip(255.0 * np.minimum(1.0, t * 2.2), 0, 255)
    g = np.clip(255.0 * np.maximum(0.0, (t - 0.35) * 1.8), 0, 255)
    b = np.clip(255.0 * np.sin(t * np.pi) * 0.55, 0, 255)
    return np.stack([r, g, b], axis=-1).astype(np.uint8)


def _overlay_source_map(base_rgb: np.ndarray, source_map: np.ndarray, gap_mask: np.ndarray) -> np.ndarray:
    """Color code source_map strictly inside gap & protected FG border:
      Green=(30,220,90): real_donor (code 1)
      Yellow=(255,215,0): neighbor seam est (code 2)
      Red=(235,55,55): rejected/unfilled inside gap (code 0 & gap_mask)
      Blue=(60,145,255): protected FG border (code 3)
    """
    out = base_rgb.astype(np.float32).copy()
    alpha = 0.65
    m_real = source_map == 1
    m_est = source_map == 2
    m_rej = (source_map == 0) & gap_mask
    m_fg = source_map == 3
    for m, col in (
        (m_real, (30, 220, 90)),
        (m_est, (255, 215, 0)),
        (m_rej, (235, 55, 55)),
        (m_fg, (60, 145, 255)),
    ):
        if np.any(m):
            c = np.array(col, dtype=np.float32)
            out[m] = (1.0 - alpha) * out[m] + alpha * c
    return np.clip(out, 0, 255).astype(np.uint8)


def save_frozen_roi_overview(
    out_path: Path,
    sid: str,
    ref_idx: int,
    ref_rgb: np.ndarray,
    roi_spec: dict[str, Any],
) -> None:
    H, W = ref_rgb.shape[:2]
    im = Image.fromarray(ref_rgb)
    d = ImageDraw.Draw(im)
    # Draw background depth regions dashed-like thin cyan/purple
    for name, box in roi_spec["bg_regions"].items():
        x0, y0, x1, y1 = box
        col = (140, 220, 255) if "wood" in name else ((200, 160, 255) if "wall" in name else (160, 255, 200))
        d.rectangle((x0, y0, x1, y1), outline=col, width=4)
        d.text((x0 + 10, y0 + 10), f"BG:{name}", fill=col)
    # Headset ROIs in bright yellow/green/orange
    h_cols = {"headband": (255, 220, 0), "earcup": (60, 255, 100), "cable": (255, 130, 40)}
    for name, box in roi_spec["headset_rois"].items():
        x0, y0, x1, y1 = box
        col = h_cols.get(name, (255, 255, 0))
        d.rectangle((x0, y0, x1, y1), outline=col, width=6)
        d.text((x0 + 10, y0 + 30), f"ROI:{name} {box}", fill=col)
    # Control ROI in magenta
    for name, box in roi_spec["control_rois"].items():
        x0, y0, x1, y1 = box
        d.rectangle((x0, y0, x1, y1), outline=(255, 60, 220), width=6)
        d.text((x0 + 10, y0 + 10), f"CTRL:{name} {box}", fill=(255, 60, 220))
    im.resize((720, int(round(720 * H / W))), Image.Resampling.BILINEAR).save(out_path)


def save_gap_benchmark_figure(
    out_path: Path,
    sid: str,
    roi_name: str,
    gt_rgb: np.ndarray,
    bench_res: dict[str, Any],
    crop_xyxy: list[int],
) -> None:
    H, W = gt_rgb.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in crop_xyxy]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, max(x0 + 64, x1)), min(H, max(y0 + 64, y1))

    art = bench_res["artifacts"]
    pw, ph = 340, min(380, max(240, int(round(340 * (y1 - y0) / max(1, x1 - x0)))))
    pad, header_h, lbl_h = 12, 74, 20
    canvas = Image.new("RGB", (pad * 4 + pw * 3, header_h + (ph + lbl_h + pad) * 2 + pad), (16, 18, 24))
    draw = ImageDraw.Draw(canvas)

    m_nb = bench_res["metrics"]["neighbor_bg_est"]["common_supported"]
    m_re = bench_res["metrics"]["real_frame_reproj"]["common_supported"]
    m_hy = bench_res["metrics"]["real_plus_seam_est"]["full_gap"]
    m_nb_f = bench_res["metrics"]["neighbor_bg_est"]["full_gap"]

    l1 = (
        f"{sid} [{roi_name}] SIMULATED-GAP BENCHMARK (NOT natural fusion) | "
        f"target=f#{bench_res['target_frame_idx']} donor=f#{bench_res['donor_frame_idx']} model={bench_res['chosen_model']} "
        f"inl={bench_res['chosen_bg_inliers']} reproj={bench_res['chosen_reproj_med_px']}px"
    )
    l2 = (
        f"Common-Supported({m_re['n_pixels']}px): Real MAE={m_re['mae']} PSNR={m_re['psnr_db']}dB vs "
        f"Neighbor MAE={m_nb['mae']} PSNR={m_nb['psnr_db']}dB | "
        f"Full-Gap({bench_res['n_gap_pixels']}px): Hybrid MAE={m_hy['mae']} PSNR={m_hy['psnr_db']}dB vs Neighbor MAE={m_nb_f['mae']}"
    )
    l3 = (
        f"Coverage: Real={bench_res['coverage_real_pct']}% SeamEst={round(bench_res['coverage_hybrid_pct']-bench_res['coverage_real_pct'],1)}% "
        f"Reject={bench_res['reject_pct']}% | FG_contam={m_re['fg_contamination_px']}px | "
        f"ColorCC pre={bench_res['color_transfer'].get('pre_mad')} -> post={bench_res['color_transfer'].get('post_mad')}"
    )
    draw.text((pad, 8), l1, fill=(238, 242, 250))
    draw.text((pad, 28), l2, fill=(175, 225, 255))
    draw.text((pad, 48), l3, fill=(255, 220, 130))

    src_vis = _overlay_source_map(art["img_hybrid"], art["source_map"], art["gap_mask"])
    panels = [
        (_resize(gt_rgb[y0:y1, x0:x1], pw, ph), f"1. Ground Truth Target f#{bench_res['target_frame_idx']}"),
        (_resize(art["img_raw"][y0:y1, x0:x1], pw, ph), "2. Raw Missing Gap (hidden before solve)"),
        (_resize(art["img_nb"][y0:y1, x0:x1], pw, ph), f"3. Neighbor BG Est (full MAE={m_nb_f['mae']})"),
        (_resize(art["img_real"][y0:y1, x0:x1], pw, ph), f"4. Real Donor f#{bench_res['donor_frame_idx']} (cov={bench_res['coverage_real_pct']}%)"),
        (_resize(art["img_hybrid"][y0:y1, x0:x1], pw, ph), f"5. Real + Narrow Seam Est (full MAE={m_hy['mae']})"),
        (_resize(src_vis[y0:y1, x0:x1], pw, ph), "6. Source: Grn=Real Yel=Est Red=Rej Blu=FG"),
    ]
    for i, (im, lbl) in enumerate(panels):
        r, c = i // 3, i % 3
        x = pad + c * (pw + pad)
        y = header_h + r * (ph + lbl_h + pad)
        draw.text((x, y), lbl[:58], fill=(215, 220, 230))
        canvas.paste(im, (x, y + lbl_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def save_alignment_models_zoom(
    out_path: Path,
    sid: str,
    pair_label: str,
    ref_rgb: np.ndarray,
    warped_by_model: dict[str, np.ndarray | None],
    model_stats: dict[str, Any],
    crop_xyxy: list[int],
) -> None:
    """Compare global_h, layered_h, local_affine, local_h residual heatmaps zoomed on headset/wood_board."""
    H, W = ref_rgb.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in crop_xyxy]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, max(x0 + 64, x1)), min(H, max(y0 + 64, y1))

    pw, ph = 290, min(360, max(220, int(round(290 * (y1 - y0) / max(1, x1 - x0)))))
    pad, header_h, lbl_h = 10, 56, 20
    canvas = Image.new("RGB", (pad * 5 + pw * 4, header_h + ph + lbl_h + pad), (16, 18, 24))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 10), f"{sid} {pair_label} | Local BG Alignment Residual Heatmaps (Earcup+WoodBoard ROI)", fill=(240, 244, 252))
    draw.text((pad, 32), "Darker = better background alignment on wood board / wall; bright yellow = foreground parallax or misregistration.", fill=(180, 215, 255))

    ref_crop = ref_rgb[y0:y1, x0:x1].astype(np.float32)
    for i, mname in enumerate(("global_h", "layered_h", "local_affine", "local_h")):
        wb = warped_by_model.get(mname)
        st = model_stats.get(mname, {})
        if wb is not None and st.get("ok"):
            diff = np.mean(np.abs(wb[y0:y1, x0:x1].astype(np.float32) - ref_crop), axis=2)
            im = _resize(_heat(diff, vmax=40.0), pw, ph)
            lbl = f"{mname}: inl={st.get('n_inliers')} err={st.get('reproj_err_med_px')} fb={st.get('roundtrip_fb_med_px')}"
        else:
            im = _resize(np.zeros((y1 - y0, x1 - x0, 3), dtype=np.uint8), pw, ph)
            lbl = f"{mname}: ALIGN_FAILED (inl={st.get('n_inliers',0)})"
        x = pad + i * (pw + pad)
        draw.text((x, header_h), lbl[:48], fill=(220, 225, 232))
        canvas.paste(im, (x, header_h + lbl_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
