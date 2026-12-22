"""Visualization utilities for AG-02E zoomed real-vs-predicted comparisons and rejection cases."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np


def _draw_label(img: np.ndarray, text: str, bg: tuple[int, int, int] = (20, 20, 24)) -> np.ndarray:
    out = img.copy()
    cv2.rectangle(out, (0, 0), (out.shape[1], 24), bg, -1)
    cv2.putText(out, text, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (245, 245, 245), 1, cv2.LINE_AA)
    return out


def _upscale(crop: np.ndarray, scale: int = 3, max_w: int = 320) -> np.ndarray:
    H, W = crop.shape[:2]
    s = min(scale, max(1, int(max_w // max(1, W))))
    if s <= 1:
        return crop
    return cv2.resize(crop, (W * s, H * s), interpolation=cv2.INTER_NEAREST)


def save_frozen_rois_overview(
    path: Path,
    sample_id: str,
    center_rgb: np.ndarray,
    roi_spec: dict[str, Any],
) -> None:
    vis = center_rgb.copy()
    for name, r in roi_spec.get("natural_rois", {}).items():
        x0, y0, x1, y1 = r["xyxy"]
        cv2.rectangle(vis, (x0, y0), (x1, y1), (0, 235, 160), 2)
        cv2.putText(vis, name, (x0, max(12, y0 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 235, 160), 1)
    for name, r in roi_spec.get("masked_known_bg_rois", {}).items():
        x0, y0, x1, y1 = r["xyxy"]
        cv2.rectangle(vis, (x0, y0), (x1, y1), (255, 180, 0), 2)
        cv2.putText(vis, name, (x0, max(12, y0 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 180, 0), 1)
    for name, box in roi_spec.get("fg_protect_rois", {}).items():
        x0, y0, x1, y1 = box
        cv2.rectangle(vis, (x0, y0), (x1, y1), (255, 70, 90), 1)
        cv2.putText(vis, name, (x0, min(vis.shape[0] - 4, y1 + 11)), cv2.FONT_HERSHEY_SIMPLEX, 0.34, (255, 70, 90), 1)
    vis = _draw_label(vis, f"Sample {sample_id} frozen ROIs (green=nat, amber=masked_bg, red=fg_protect)")
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), cv2.cvtColor(vis, cv2.COLOR_RGB2BGR))


def save_natural_disocc_zoom(
    path: Path,
    sample_id: str,
    roi_name: str,
    vis_data: dict[str, Any],
) -> None:
    """5-panel zoom: center | holdout GT (aligned) | neighbor est | iso_M live comp | source/support map."""
    x0, y0, x1, y1 = vis_data["roi_xyxy"]
    H, W = vis_data["center_rgb"].shape[:2]
    px0, py0 = max(0, x0 - 16), max(0, y0 - 16)
    px1, py1 = min(W, x1 + 16), min(H, y1 + 16)

    c_crop = vis_data["center_rgb"][py0:py1, px0:px1]
    gt_crop = vis_data["gt_cc"][py0:py1, px0:px1]
    nb_crop = vis_data["pred_nb"][py0:py1, px0:px1]
    at_crop = vis_data["pred_atlas"][py0:py1, px0:px1]
    sup_crop = vis_data["common_sup"][py0:py1, px0:px1]
    typ_crop = vis_data["types_map"][py0:py1, px0:px1]

    # Source map overlay: blue=type1 real donor, amber=type2 inferred ext, grey=unscored
    src_vis = gt_crop.copy()
    src_vis = (src_vis.astype(np.float32) * 0.45).astype(np.uint8)
    src_vis[sup_crop & (typ_crop == 1)] = [40, 180, 255]
    src_vis[sup_crop & (typ_crop == 2)] = [255, 180, 40]
    src_vis[vis_data["nat_vis"][py0:py1, px0:px1] & ~sup_crop] = [190, 50, 70]

    # Draw subtle contour of common_sup on pred panels for exact alignment reference
    cnts, _ = cv2.findContours(sup_crop.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    nb_o, at_o = nb_crop.copy(), at_crop.copy()
    cv2.drawContours(nb_o, cnts, -1, (0, 255, 140), 1)
    cv2.drawContours(at_o, cnts, -1, (0, 255, 140), 1)

    fidx = vis_data["frame_idx"]
    panels = [
        _draw_label(_upscale(c_crop, 3, 280), f"{sample_id} {roi_name} center"),
        _draw_label(_upscale(gt_crop, 3, 280), f"Holdout #{fidx} GT (aligned)"),
        _draw_label(_upscale(nb_o, 3, 280), "Same-layer neighbor est"),
        _draw_label(_upscale(at_o, 3, 280), "Iso-C04M live comp"),
        _draw_label(_upscale(src_vis, 3, 280), "Src: cyan=T1, amb=T2, red=uncov"),
    ]
    # Ensure identical height across panels
    target_h = max(p.shape[0] for p in panels)
    norm = []
    for p in panels:
        if p.shape[0] != target_h:
            p = cv2.copyMakeBorder(p, 0, target_h - p.shape[0], 0, 0, cv2.BORDER_CONSTANT, value=(20, 20, 24))
        norm.append(p)
    grid = np.hstack(norm)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), cv2.cvtColor(grid, cv2.COLOR_RGB2BGR))


def save_masked_bg_zoom(
    path: Path,
    sample_id: str,
    roi_name: str,
    center_gt: np.ndarray,
    center_masked: np.ndarray,
    nb_pred: np.ndarray,
    live_pred: np.ndarray,
    live_valid: np.ndarray,
    gap_mask: np.ndarray,
    xyxy: list[int],
    holdout_gt_crop: np.ndarray | None = None,
    holdout_fidx: int | None = None,
) -> None:
    """Side-by-side zoom for masked known background evaluation."""
    x0, y0, x1, y1 = xyxy
    H, W = center_gt.shape[:2]
    px0, py0 = max(0, x0 - 18), max(0, y0 - 18)
    px1, py1 = min(W, x1 + 18), min(H, y1 + 18)

    gt_c = center_gt[py0:py1, px0:px1]
    mk_c = center_masked[py0:py1, px0:px1]
    nb_c = nb_pred[py0:py1, px0:px1]
    lv_c = live_pred[py0:py1, px0:px1]
    err_vis = np.abs(lv_c.astype(np.float32) - gt_c.astype(np.float32)).mean(axis=2)
    err_map = cv2.applyColorMap(np.clip(err_vis * 4.0, 0, 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
    err_map = cv2.cvtColor(err_map, cv2.COLOR_BGR2RGB)
    gm = gap_mask[py0:py1, px0:px1]
    lv_ok = live_valid[py0:py1, px0:px1]
    err_map[~gm] = (gt_c[~gm].astype(np.float32) * 0.4).astype(np.uint8)
    err_map[gm & ~lv_ok] = [0, 120, 255]  # rejected/unfilled marker

    panels = [
        _draw_label(_upscale(mk_c, 3, 260), f"{sample_id} {roi_name} masked"),
        _draw_label(_upscale(gt_c, 3, 260), "Center GT (hidden)"),
        _draw_label(_upscale(nb_c, 3, 260), "Same-layer neighbor est"),
        _draw_label(_upscale(lv_c, 3, 260), "Train Live donor median"),
        _draw_label(_upscale(err_map, 3, 260), "Live |err|x4 (blue=rej)"),
    ]
    if holdout_gt_crop is not None and holdout_fidx is not None:
        panels.insert(2, _draw_label(_upscale(holdout_gt_crop[py0:py1, px0:px1], 3, 260), f"Holdout #{holdout_fidx} GT"))

    target_h = max(p.shape[0] for p in panels)
    norm = [
        cv2.copyMakeBorder(p, 0, target_h - p.shape[0], 0, 0, cv2.BORDER_CONSTANT, value=(20, 20, 24)) if p.shape[0] != target_h else p
        for p in panels
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), cv2.cvtColor(np.hstack(norm), cv2.COLOR_RGB2BGR))
