"""Strict holdout real-view alignment, exposure compensation, and reusable NPZ scorer.

Key guarantees:
- Holdout view transform is fit STRICTLY on static background pixels OUTSIDE all target evaluation ROIs.
- Reports forward-backward roundtrip error, RANSAC reprojection error, inlier count/ratio, spread,
  static BG MAD (pre/post exposure compensation), and spatial support distance to the target ROI.
- Unreliable matches are marked `evaluable=False` with explicit rejection reasons.
- Separates `natural_disocclusion` (behind center FG) from `masked_known_bg` (hidden known BG patch).
- Exports reusable `score_npz_atlas()` so C-04N `{id}_M.npz` / `{id}_N.npz` can be blind-scored identically.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .isolated_c04m import _components, _dil, _erode, neighbor_same_layer_fill
from .metrics import door_frame_line_metrics, score_prediction_on_mask
from .protocol import SampleSplit


def _roi_box_mask(shape: tuple[int, int], xyxy: list[int]) -> np.ndarray:
    H, W = shape
    x0, y0, x1, y1 = [int(v) for v in xyxy]
    m = np.zeros((H, W), dtype=bool)
    m[max(0, y0) : min(H, y1), max(0, x0) : min(W, x1)] = True
    return m


def _union_roi_mask(shape: tuple[int, int], roi_spec: dict[str, Any]) -> np.ndarray:
    m = np.zeros(shape, dtype=bool)
    for r in roi_spec.get("natural_rois", {}).values():
        m |= _roi_box_mask(shape, r["xyxy"])
    for r in roi_spec.get("masked_known_bg_rois", {}).values():
        m |= _roi_box_mask(shape, r["xyxy"])
    return m


def align_holdout_bg_only(
    center_rgb: np.ndarray,
    holdout_rgb: np.ndarray,
    static_bg_support: np.ndarray,
    target_exclude_mask: np.ndarray,
    roi_mask: np.ndarray,
    gate: dict[str, Any],
) -> dict[str, Any]:
    """Fit center->holdout similarity transform strictly on static background OUTSIDE target_exclude_mask."""
    H, W = center_rgb.shape[:2]
    r_dil = int(gate.get("excl_dilate_px", 6))
    lk_ws = int(gate.get("lk_win_size", 21))
    # Feature extraction excludes target ROI + LK half-window margin
    feat_excl = _dil(target_exclude_mask, max(r_dil, lk_ws // 2 + 2))
    allowed = static_bg_support & ~feat_excl
    if int(allowed.sum()) < int(gate.get("min_features_outside_roi", 120)):
        return {"evaluable": False, "reason": "insufficient_bg_support_pixels", "n_inliers": 0}

    g_c = cv2.cvtColor(center_rgb, cv2.COLOR_RGB2GRAY)
    g_h = cv2.cvtColor(holdout_rgb, cv2.COLOR_RGB2GRAY)
    pts_c = cv2.goodFeaturesToTrack(g_c, 2500, 0.002, 5, mask=allowed.astype(np.uint8) * 255, blockSize=5)
    if pts_c is None or len(pts_c) < int(gate.get("min_inliers", 18)):
        return {"evaluable": False, "reason": "too_few_features_outside_roi", "n_inliers": 0}

    opt = dict(winSize=(lk_ws, lk_ws), maxLevel=int(gate.get("lk_max_level", 4)))
    pts_h, ok_f, _ = cv2.calcOpticalFlowPyrLK(g_c, g_h, pts_c, None, **opt)
    pts_b, ok_b, _ = cv2.calcOpticalFlowPyrLK(g_h, g_c, pts_h, None, **opt)
    fb_err = np.linalg.norm(pts_b[:, 0] - pts_c[:, 0], axis=1)
    good = (ok_f * ok_b)[:, 0].astype(bool) & (fb_err < float(gate.get("lk_fb_max_px", 1.25)))
    p = pts_c[good, 0]
    q = pts_h[good, 0]
    fb_good = fb_err[good]
    if len(p) < int(gate.get("min_inliers", 18)):
        return {"evaluable": False, "reason": f"too_few_fb_tracks({len(p)})", "n_inliers": 0}

    mat, inl = cv2.estimateAffinePartial2D(
        p,
        q,
        method=cv2.RANSAC,
        ransacReprojThreshold=float(gate.get("ransac_reproj_thresh_px", 2.5)),
        maxIters=2500,
    )
    if mat is None or inl is None:
        return {"evaluable": False, "reason": "ransac_failed", "n_inliers": 0}
    inm = inl[:, 0] > 0
    n_inl = int(inm.sum())
    inl_ratio = float(inm.mean())
    p_in, q_in, fb_in = p[inm], q[inm], fb_good[inm]

    if n_inl < int(gate.get("min_inliers", 18)):
        return {"evaluable": False, "reason": f"low_inliers({n_inl})", "n_inliers": n_inl}
    if inl_ratio < float(gate.get("min_inlier_ratio", 0.30)):
        return {"evaluable": False, "reason": f"low_inlier_ratio({inl_ratio:.2f})", "n_inliers": n_inl}
    spread = float(np.ptp(p_in, axis=0).min())
    if spread < float(gate.get("min_spread_px", 48.0)):
        return {"evaluable": False, "reason": f"narrow_spread({spread:.1f}px)", "n_inliers": n_inl}

    # Reprojection error on inliers (center -> holdout)
    p_pred = (mat[:, :2] @ p_in.T).T + mat[:, 2]
    reproj = np.linalg.norm(p_pred - q_in, axis=1)
    reproj_med = float(np.median(reproj))
    reproj_p90 = float(np.percentile(reproj, 90))
    fb_med = float(np.median(fb_in))
    if reproj_med > float(gate.get("max_reproj_med_px", 1.8)):
        return {"evaluable": False, "reason": f"high_reproj_err({reproj_med:.2f}px)", "n_inliers": n_inl, "reproj_med_px": round(reproj_med, 3)}
    if fb_med > float(gate.get("max_fb_med_px", 1.0)):
        return {"evaluable": False, "reason": f"high_fb_err({fb_med:.2f}px)", "n_inliers": n_inl, "fb_med_px": round(fb_med, 3)}

    # Spatial support distance from ROI to nearest inlier
    inlier_canvas = np.zeros((H, W), dtype=np.uint8)
    ix = np.clip(p_in[:, 0].round().astype(int), 0, W - 1)
    iy = np.clip(p_in[:, 1].round().astype(int), 0, H - 1)
    inlier_canvas[iy, ix] = 1
    dt = cv2.distanceTransform(1 - inlier_canvas, cv2.DIST_L2, 5)
    roi_nearest_med = float(np.median(dt[roi_mask])) if np.any(roi_mask) else 999.0
    if roi_nearest_med > float(gate.get("max_roi_nearest_inlier_px", 120.0)):
        return {
            "evaluable": False,
            "reason": f"weak_spatial_support({roi_nearest_med:.1f}px)",
            "n_inliers": n_inl,
            "roi_nearest_inlier_px": round(roi_nearest_med, 1),
        }

    # Warp holdout frame INTO center-frame coordinates strictly for evaluation
    warped_h = cv2.warpAffine(holdout_rgb, mat, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    valid_h = cv2.warpAffine(np.ones((H, W), dtype=np.uint8) * 255, mat, (W, H), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP) > 127

    # Co-visible static background exposure/bias compensation (STRICTLY outside target_exclude_mask!)
    covis_bg = allowed & valid_h & (warped_h.max(axis=2) > 10)
    if int(covis_bg.sum()) < int(gate.get("min_covisible_color_px", 200)):
        return {"evaluable": False, "reason": "insufficient_covisible_bg_for_exposure", "n_inliers": n_inl}

    c_px = center_rgb[covis_bg].astype(np.float32)
    h_px = warped_h[covis_bg].astype(np.float32)
    pre_mad = float(np.abs(c_px - h_px).mean())
    gains = np.ones(3, dtype=np.float32)
    biases = np.zeros(3, dtype=np.float32)
    for ch in range(3):
        hc, cc = h_px[:, ch], c_px[:, ch]
        std_h = float(np.std(hc))
        if std_h > 4.0:
            g = float(np.clip(np.cov(hc, cc)[0, 1] / (std_h * std_h + 1e-6), 0.75, 1.35))
            b = float(np.clip(np.median(cc - g * hc), -35.0, 35.0))
        else:
            g = 1.0
            b = float(np.clip(np.median(cc - hc), -35.0, 35.0))
        gains[ch], biases[ch] = g, b
    h_cc = np.clip(warped_h.astype(np.float32) * gains + biases, 0, 255).astype(np.uint8)
    post_mad = float(np.abs(c_px - h_cc[covis_bg].astype(np.float32)).mean())
    if post_mad > float(gate.get("max_static_bg_mad", 14.0)):
        return {
            "evaluable": False,
            "reason": f"high_static_bg_mad({post_mad:.2f})",
            "n_inliers": n_inl,
            "reproj_med_px": round(reproj_med, 3),
            "fb_med_px": round(fb_med, 3),
            "static_bg_mad_post": round(post_mad, 2),
        }

    return {
        "evaluable": True,
        "reason": "ok",
        "matrix_c2h": mat,
        "n_inliers": n_inl,
        "inlier_ratio": round(inl_ratio, 3),
        "spread_px": round(spread, 1),
        "reproj_med_px": round(reproj_med, 3),
        "reproj_p90_px": round(reproj_p90, 3),
        "fb_med_px": round(fb_med, 3),
        "roi_nearest_inlier_px": round(roi_nearest_med, 1),
        "covisible_bg_px": int(covis_bg.sum()),
        "exposure_gains": [round(float(x), 4) for x in gains],
        "exposure_biases": [round(float(x), 2) for x in biases],
        "static_bg_mad_pre": round(pre_mad, 2),
        "static_bg_mad_post": round(post_mad, 2),
        "warped_holdout_cc": h_cc,
        "valid_holdout": valid_h,
    }


def _select_best_layer(depths: np.ndarray, target_min_z: float) -> int:
    # Choose the background layer whose depth is >= target_min_z (closest match above threshold)
    idx = np.where(depths >= target_min_z)[0]
    if len(idx) == 0:
        return int(np.argmax(depths))
    return int(idx[np.argmin(depths[idx])])


def score_npz_atlas(
    sample_id: str,
    atlas_npz: dict[str, np.ndarray],
    seq_mmap: np.ndarray,
    center_z: np.ndarray,
    split: SampleSplit,
    roi_spec: dict[str, Any],
    gate: dict[str, Any],
    rules: dict[str, Any],
    atlas_label: str = "iso_M",
) -> dict[str, Any]:
    """Reusable blind scorer for any C04M/C04N-schema NPZ (`depth`, `color`, `wt`, `types`).

    Evaluates natural disocclusion behind center foreground on ALL reserved holdout views
    (`split.holdout_indices`), strictly aligning via static BG OUTSIDE target ROIs.
    """
    H, W = center_z.shape
    center_rgb = np.array(seq_mmap[split.center], dtype=np.uint8)
    depths = np.asarray(atlas_npz["depth"], dtype=np.float64)
    colors = np.asarray(atlas_npz["color"], dtype=np.uint8)
    wts = np.asarray(atlas_npz["wt"], dtype=np.float32)
    types = np.asarray(atlas_npz["types"], dtype=np.uint8)
    assert len(depths) == len(colors) == len(wts) == len(types), "Atlas array length mismatch!"

    wt_thr = float(rules.get("eval_wt_threshold", 0.25))
    # Exclude ONLY active natural evaluation ROIs during natural disocclusion holdout alignment
    # (never read target evaluation pixels, while retaining unrelated visible static BG patches).
    nat_excl = np.zeros((H, W), dtype=bool)
    for r in roi_spec.get("natural_rois", {}).values():
        nat_excl |= _roi_box_mask((H, W), r["xyxy"])
    all_excl = nat_excl
    fg_prot_union = np.zeros((H, W), dtype=bool)
    for box in roi_spec.get("fg_protect_rois", {}).values():
        fg_prot_union |= _roi_box_mask((H, W), box)

    holdout_idxs = split.holdout_indices
    split.assert_holdout_only(holdout_idxs, context=f"score_npz_atlas[{sample_id}]")

    roi_results: dict[str, Any] = {}
    best_vis_cache: dict[str, Any] = {}

    for rname, rmeta in roi_spec.get("natural_rois", {}).items():
        rmask = _roi_box_mask((H, W), rmeta["xyxy"])
        min_z = float(rmeta["target_layer_min_z"])
        li = _select_best_layer(depths, min_z)
        d = float(depths[li])
        atlas_col = colors[li]
        atlas_wt = wts[li]
        atlas_typ = types[li]

        # Static background support OUTSIDE all evaluation ROIs
        layer_bg = (center_z >= d * 0.85) & (center_z <= d * 1.25)
        fg_center = _components(center_z < d * 0.77, 300)
        static_bg_support = _erode(layer_bg & ~fg_center, 3)

        # Pure same-layer neighbor estimation baseline inside fg_center (never reads fg_center!)
        nb_full = neighbor_same_layer_fill(center_rgb, fg_center, _erode(layer_bg & ~fg_center, 1))

        # Pixels inside ROI where the atlas actually predicts compensation (>wt_thr) behind center FG
        pred_support = rmask & fg_center & (atlas_wt > wt_thr)
        pred_type1 = pred_support & (atlas_typ == 1)
        pred_type2 = pred_support & (atlas_typ == 2)

        per_frame = []
        reject_reasons: dict[str, int] = {}
        n_eval = 0
        n_rej = 0
        best_frame_score = -1

        for hidx in holdout_idxs:
            h_rgb = np.array(seq_mmap[hidx], dtype=np.uint8)
            al = align_holdout_bg_only(center_rgb, h_rgb, static_bg_support, all_excl, rmask, gate)
            if not al["evaluable"]:
                n_rej += 1
                rr = al["reason"].split("(")[0]
                reject_reasons[rr] = reject_reasons.get(rr, 0) + 1
                per_frame.append({"frame_idx": int(hidx), "evaluable": False, "reason": al["reason"], "n_inliers": al.get("n_inliers", 0)})
                continue

            h_cc = al["warped_holdout_cc"]
            valid_h = al["valid_holdout"]
            # Natural disocclusion mask: behind center FG, inside valid holdout view, genuinely changed from center FG
            # (prevents scoring pixels still covered by the moving black garment in frame h!)
            diff_vs_center = np.abs(h_cc.astype(np.float32) - center_rgb.astype(np.float32)).mean(axis=2)
            diff_thr = float(rules.get("nat_disocc_bg_vs_center_diff_min", 18.0))
            dark_max = float(rules.get("nat_disocc_max_dark_pixel_rgb", 45.0))
            nat_vis = rmask & fg_center & valid_h & (diff_vs_center >= diff_thr) & (h_cc.max(axis=2) > dark_max)
            common_sup = nat_vis & pred_support
            n_nat = int(nat_vis.sum())
            n_sup = int(common_sup.sum())

            n_eval += 1
            entry: dict[str, Any] = {
                "frame_idx": int(hidx),
                "evaluable": True,
                "reason": "ok",
                "n_inliers": al["n_inliers"],
                "reproj_med_px": al["reproj_med_px"],
                "fb_med_px": al["fb_med_px"],
                "static_bg_mad_post": al["static_bg_mad_post"],
                "nat_disocc_px": n_nat,
                "common_supported_px": n_sup,
                "coverage_pct": round(100.0 * n_sup / max(1, n_nat), 2) if n_nat > 0 else 0.0,
                "type1_px_in_sup": int((common_sup & pred_type1).sum()),
                "type2_px_in_sup": int((common_sup & pred_type2).sum()),
            }

            if n_sup >= 20:
                # Composite predicted image: replace only atlas_wt > wt_thr inside fg_center
                comp_atlas = center_rgb.copy()
                use_a = rmask & fg_center & (atlas_wt > wt_thr)
                comp_atlas[use_a] = atlas_col[use_a]
                comp_nb = center_rgb.copy()
                comp_nb[use_a] = nb_full[use_a]

                entry["atlas_common"] = score_prediction_on_mask(
                    comp_atlas, h_cc, common_sup, rules, outside_fg_mask=fg_prot_union, orig_base_rgb=center_rgb
                )
                entry["neighbor_common"] = score_prediction_on_mask(
                    comp_nb, h_cc, common_sup, rules, outside_fg_mask=fg_prot_union, orig_base_rgb=center_rgb
                )
                # Separate type=1 (real donor) vs type=2 (inferred/extended)
                if int((common_sup & pred_type1).sum()) >= 10:
                    entry["atlas_type1"] = score_prediction_on_mask(comp_atlas, h_cc, common_sup & pred_type1, rules)
                if int((common_sup & pred_type2).sum()) >= 10:
                    entry["atlas_type2"] = score_prediction_on_mask(comp_atlas, h_cc, common_sup & pred_type2, rules)

                # Door-frame vertical seam continuity (only for portrait sample 4)
                if sample_id == "4" and "door_seam_ref_band" in roi_spec and rname in ("wood_frame", "door_panel"):
                    sb = roi_spec["door_seam_ref_band"]
                    entry["door_seam_atlas"] = door_frame_line_metrics(
                        comp_atlas, h_cc, common_sup, tuple(sb["x_range"]), tuple(sb["y_range"]), rules
                    )
                    entry["door_seam_neighbor"] = door_frame_line_metrics(
                        comp_nb, h_cc, common_sup, tuple(sb["x_range"]), tuple(sb["y_range"]), rules
                    )

                if n_sup > best_frame_score:
                    best_frame_score = n_sup
                    best_vis_cache[rname] = {
                        "frame_idx": int(hidx),
                        "gt_cc": h_cc,
                        "center_rgb": center_rgb,
                        "pred_atlas": comp_atlas,
                        "pred_nb": comp_nb,
                        "nat_vis": nat_vis,
                        "common_sup": common_sup,
                        "types_map": atlas_typ,
                        "wt_map": atlas_wt,
                        "roi_xyxy": rmeta["xyxy"],
                    }

            per_frame.append(entry)

        # Aggregate across frames with n_sup >= 20
        scored = [f for f in per_frame if f.get("evaluable") and "atlas_common" in f]
        roi_results[rname] = {
            "atlas_label": atlas_label,
            "layer_index": int(li),
            "layer_depth": round(d, 3),
            "pred_support_total_px": int(pred_support.sum()),
            "pred_type1_real_px": int(pred_type1.sum()),
            "pred_type2_est_px": int(pred_type2.sum()),
            "n_holdout_reserved": len(holdout_idxs),
            "n_evaluable_align": n_eval,
            "n_rejected_align": n_rej,
            "n_scored_sup20": len(scored),
            "reject_rate_align_pct": round(100.0 * n_rej / max(1, len(holdout_idxs)), 1),
            "reject_reasons": reject_reasons,
            "summary_median": {
                "coverage_pct": round(float(np.median([f["coverage_pct"] for f in scored])), 2) if scored else None,
                "atlas_mae": round(float(np.median([f["atlas_common"]["mae"] for f in scored])), 2) if scored else None,
                "neighbor_mae": round(float(np.median([f["neighbor_common"]["mae"] for f in scored])), 2) if scored else None,
                "atlas_psnr_db": round(float(np.median([f["atlas_common"]["psnr_db"] for f in scored if f["atlas_common"]["psnr_db"] is not None])), 2) if scored else None,
                "neighbor_psnr_db": round(float(np.median([f["neighbor_common"]["psnr_db"] for f in scored if f["neighbor_common"]["psnr_db"] is not None])), 2) if scored else None,
                "atlas_seam_2d": round(float(np.median([f["atlas_common"]["seam_grad_2d"] for f in scored if f["atlas_common"]["seam_grad_2d"] is not None])), 3) if scored else None,
                "neighbor_seam_2d": round(float(np.median([f["neighbor_common"]["seam_grad_2d"] for f in scored if f["neighbor_common"]["seam_grad_2d"] is not None])), 3) if scored else None,
                "atlas_bleed_pct_med": round(float(np.median([f["atlas_common"]["bleed"]["bleed_pct"] for f in scored])), 2) if scored else None,
                "neighbor_bleed_pct_med": round(float(np.median([f["neighbor_common"]["bleed"]["bleed_pct"] for f in scored])), 2) if scored else None,
                "atlas_in_gap_fg_pct_med": round(float(np.median([f["atlas_common"]["in_gap_fg"]["in_gap_fg_pct"] for f in scored])), 2) if scored else None,
                "atlas_fg_outside_changed_max": int(max([f["atlas_common"]["fg_outside_changed_px"] for f in scored])) if scored else 0,
            },
            "per_frame": per_frame,
        }

    return {"sample_id": sample_id, "atlas_label": atlas_label, "rois": roi_results, "_vis": best_vis_cache}
