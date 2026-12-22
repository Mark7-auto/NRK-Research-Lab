"""AG-02F visualizations: alignment overlays, moving-FG occlusion breakdown overlays,
and side-by-side zoomed comparisons (center, aligned holdout GT, M, N/O, neighbor).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np


def _draw_label(img: np.ndarray, text: str, bg: tuple[int, int, int] = (20, 20, 24)) -> np.ndarray:
    out = img.copy()
    cv2.rectangle(out, (0, 0), (out.shape[1], 24), bg, -1)
    cv2.putText(out, text, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (245, 245, 245), 1, cv2.LINE_AA)
    return out


def _upscale(crop: np.ndarray, scale: int = 3, max_w: int = 280) -> np.ndarray:
    H, W = crop.shape[:2]
    s = min(scale, max(1, int(max_w // max(1, W))))
    if s <= 1:
        return crop
    return cv2.resize(crop, (W * s, H * s), interpolation=cv2.INTER_NEAREST)


def _pad_match(panels: list[np.ndarray]) -> np.ndarray:
    th = max(p.shape[0] for p in panels)
    norm = [
        cv2.copyMakeBorder(p, 0, th - p.shape[0], 0, 0, cv2.BORDER_CONSTANT, value=(20, 20, 24)) if p.shape[0] != th else p
        for p in panels
    ]
    return np.hstack(norm)


def save_alignment_and_fg_overlays(
    fig_dir: Path,
    prefix: str,
    vis: dict[str, Any],
) -> None:
    """Save full-scene alignment overlay + moving-FG exclusion breakdown + zoomed ROI M-vs-N/O comparison."""
    fidx = vis["frame_idx"]
    center_rgb = vis["center_rgb"]
    h_cc = vis["holdout_cc"]
    roi_xyxy = vis["roi_xyxy"]
    x0, y0, x1, y1 = [int(v) for v in roi_xyxy]
    H, W = center_rgb.shape[:2]

    # 1) Alignment overlay: center | aligned holdout | 50/50 blend + green static BG inliers + cyan ROI box
    blend = cv2.addWeighted(center_rgb, 0.5, h_cc, 0.5, 0)
    if vis.get("inlier_xy_c") is not None:
        for px, py in vis["inlier_xy_c"]:
            cv2.circle(blend, (int(round(px)), int(round(py))), 2, (0, 255, 110), -1)
    for im in (center_rgb, h_cc, blend):
        pass
    c_box = center_rgb.copy()
    h_box = h_cc.copy()
    cv2.rectangle(c_box, (x0, y0), (x1, y1), (0, 230, 255), 2)
    cv2.rectangle(h_box, (x0, y0), (x1, y1), (0, 230, 255), 2)
    cv2.rectangle(blend, (x0, y0), (x1, y1), (0, 230, 255), 2)
    al_st = vis["al_stats"]
    align_strip = np.hstack([
        _draw_label(c_box, "Center (ref)"),
        _draw_label(h_box, f"Holdout #{fidx} warped+exp"),
        _draw_label(blend, f"Blend+inliers({al_st['n_inliers']}) rep={al_st['reproj_med_px']} near={al_st['roi_nearest_inlier_px']}px"),
    ])
    fig_dir.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(fig_dir / f"{prefix}_align_overlay.png"), cv2.cvtColor(align_strip, cv2.COLOR_RGB2BGR))

    # 2) Moving-FG occlusion mask breakdown overlay
    fg_info = vis["fg_excl_info"]
    excl_vis = h_cc.copy()
    excl_vis = (excl_vis.astype(np.float32) * 0.6).astype(np.uint8)
    for key, col in (
        ("warped_fg_sil", (235, 65, 75)),
        ("dark_garment", (165, 65, 225)),
        ("skin_cheek", (255, 155, 45)),
        ("collar_bridge", (55, 215, 245)),
        ("dynamic_spec", (250, 240, 60)),
    ):
        if key in fg_info:
            m = fg_info[key]
            excl_vis[m] = (excl_vis[m].astype(np.float32) * 0.35 + np.array(col, np.float32) * 0.65).astype(np.uint8)
    # Green outline = true_bg_vis pixels actually eligible for background scoring
    cnts, _ = cv2.findContours(vis["true_bg_vis"].astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(excl_vis, cnts, -1, (0, 255, 120), 2)
    cv2.rectangle(excl_vis, (x0, y0), (x1, y1), (255, 255, 255), 1)
    px0, py0 = max(0, x0 - 40), max(0, y0 - 40)
    px1, py1 = min(W, x1 + 40), min(H, y1 + 40)
    fg_zoom = _upscale(excl_vis[py0:py1, px0:px1], 3, 420)
    fg_full = _draw_label(excl_vis, f"#{fidx} Moving-FG excl (red=sil,org=skin,cyn=collar,yel=spec) + green=trueBG")
    if fg_zoom.shape[0] != fg_full.shape[0]:
        fg_zoom = cv2.copyMakeBorder(fg_zoom, 0, max(0, fg_full.shape[0] - fg_zoom.shape[0]), 0, 0, cv2.BORDER_CONSTANT, value=(20, 20, 24))
        fg_full = cv2.copyMakeBorder(fg_full, 0, max(0, fg_zoom.shape[0] - fg_full.shape[0]), 0, 0, cv2.BORDER_CONSTANT, value=(20, 20, 24))
    cv2.imwrite(str(fig_dir / f"{prefix}_fg_excl_overlay.png"), cv2.cvtColor(np.hstack([fg_full, _draw_label(fg_zoom, "ROI zoom (green=trueBG)")]), cv2.COLOR_RGB2BGR))

    # 3) Side-by-side zoomed prediction comparison: center | holdout GT | trueBG mask | comp_a | comp_b | neighbor
    zx0, zy0 = max(0, x0 - 16), max(0, y0 - 16)
    zx1, zy1 = min(W, x1 + 16), min(H, y1 + 16)
    tbg = vis["true_bg_vis"][zy0:zy1, zx0:zx1]
    cnt_t, _ = cv2.findContours(tbg.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    ca = vis["comp_a"][zy0:zy1, zx0:zx1].copy()
    cb = vis["comp_b"][zy0:zy1, zx0:zx1].copy()
    cnb = vis["comp_nb"][zy0:zy1, zx0:zx1].copy()
    gt_z = h_cc[zy0:zy1, zx0:zx1].copy()
    for im in (ca, cb, cnb, gt_z):
        cv2.drawContours(im, cnt_t, -1, (0, 255, 130), 1)
    lbl_a, lbl_b = vis.get("label_a", "M"), vis.get("label_b", "N")
    panels = [
        _draw_label(_upscale(center_rgb[zy0:zy1, zx0:zx1], 3, 250), "Center"),
        _draw_label(_upscale(gt_z, 3, 250), f"Holdout #{fidx} GT"),
        _draw_label(_upscale(cnb, 3, 250), "Same-layer nb"),
        _draw_label(_upscale(ca, 3, 250), f"{lbl_a} (with fallback)"),
        _draw_label(_upscale(cb, 3, 250), f"{lbl_b} (with fallback)"),
    ]
    cv2.imwrite(str(fig_dir / f"{prefix}_mn_zoom.png"), cv2.cvtColor(_pad_match(panels), cv2.COLOR_RGB2BGR))


def save_masked_bg_zoom_f(path: Path, sample_id: str, rname: str, vis: dict[str, Any]) -> None:
    x0, y0, x1, y1 = [int(v) for v in vis["xyxy"]]
    H, W = vis["center_gt"].shape[:2]
    px0, py0 = max(0, x0 - 18), max(0, y0 - 18)
    px1, py1 = min(W, x1 + 18), min(H, y1 + 18)
    gt_c = vis["center_gt"][py0:py1, px0:px1]
    mk_c = vis["center_masked"][py0:py1, px0:px1]
    nb_c = vis["nb_pred"][py0:py1, px0:px1]
    lv_c = vis["live_pred"][py0:py1, px0:px1]
    panels = [
        _draw_label(_upscale(mk_c, 3, 240), f"{sample_id} {rname} masked"),
        _draw_label(_upscale(gt_c, 3, 240), "Center GT (hidden)"),
        _draw_label(_upscale(nb_c, 3, 240), "Same-layer nb"),
        _draw_label(_upscale(lv_c, 3, 240), "Train Live median"),
    ]
    if vis.get("holdout_vis") is not None:
        hv = vis["holdout_vis"]
        hc = hv["h_cc"][py0:py1, px0:px1].copy()
        sup = hv["sup_h"][py0:py1, px0:px1]
        cnts, _ = cv2.findContours(sup.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(hc, cnts, -1, (0, 255, 130), 1)
        panels.insert(2, _draw_label(_upscale(hc, 3, 240), f"Holdout #{hv['hidx']} trueBG"))
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), cv2.cvtColor(_pad_match(panels), cv2.COLOR_RGB2BGR))
