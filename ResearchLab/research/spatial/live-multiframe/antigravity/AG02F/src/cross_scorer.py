"""AG-02F cross-atlas scorer:
- Evaluates BOTH AG-02E baseline (`ag02e_global`) and AG-02F method (`local_planar_fgexcl`) under the
  EXACT SAME frozen primary gate (`max_roi_nearest_inlier_px=120.0`, `inliers>=18`, `reproj<=1.8`,
  `fb<=1.0`, `static_bg_mad<=14.0`).
- Tracks per-frame accounting distinguishing geometric alignment failure, true moving-FG occlusion,
  zero atlas support, insufficient local overlap (<20px), and formally scorable frames.
- Separates `common_supported`, `only_A`, `only_B`, `neither`, AND full `final_rendered_with_fallback`.
- Evaluates masked known background with zero-leakage input barrier & neighbor baseline.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from .local_align import (
    _components,
    _dilate,
    _erode,
    align_holdout_ag02e_global,
    align_holdout_local_planar_clahe,
    build_moving_fg_exclusion_mask,
)
from .metrics import door_frame_line_metrics, score_prediction_on_mask
from .protocol import SampleSplit, c04m_raw_candidate_indices


def roi_box_mask(shape: tuple[int, int], xyxy: list[int]) -> np.ndarray:
    H, W = shape
    x0, y0, x1, y1 = [int(v) for v in xyxy]
    m = np.zeros((H, W), dtype=bool)
    m[max(0, y0) : min(H, y1), max(0, x0) : min(W, x1)] = True
    return m


def _select_layer_for_roi(depths: np.ndarray, target_min_z: float) -> int:
    idx = np.where(depths >= target_min_z)[0]
    if len(idx) == 0:
        return int(np.argmax(depths))
    return int(idx[np.argmin(depths[idx])])


def neighbor_same_layer_fill(
    center_rgb: np.ndarray,
    fill_mask: np.ndarray,
    visible_same_layer_bg: np.ndarray,
    radii: tuple[int, ...] = (15, 31, 51),
) -> np.ndarray:
    out = center_rgb.copy()
    todo = fill_mask.astype(bool).copy()
    src_mask = visible_same_layer_bg.astype(bool) & ~fill_mask.astype(bool)
    if not np.any(todo) or not np.any(src_mask):
        return out
    base = center_rgb.astype(np.float32)
    valid = src_mask.astype(np.float32)
    filled = np.zeros_like(base)
    filled[src_mask] = base[src_mask]
    for r in radii:
        if not np.any(todo):
            break
        k = r if r % 2 == 1 else r + 1
        sigma = k / 3.0
        w_sum = cv2.GaussianBlur(valid, (k, k), sigma)
        c_sum = cv2.GaussianBlur(filled * valid[:, :, None], (k, k), sigma)
        can = todo & (w_sum > 1e-4)
        if np.any(can):
            est = np.clip(c_sum[can] / w_sum[can, None], 0, 255).astype(np.uint8)
            out[can] = est
            filled[can] = est.astype(np.float32)
            valid[can] = 1.0
            todo[can] = False
    if np.any(todo):
        med = np.median(center_rgb[src_mask], axis=0).astype(np.uint8)
        out[todo] = med
    return out


def _median_or_na(vals: list[float | str]) -> float | str:
    nums = [float(v) for v in vals if isinstance(v, (int, float)) and np.isfinite(v)]
    if not nums:
        return "NA"
    return round(float(np.median(nums)), 2)


def _mean_or_na_3(vals: list[float | str]) -> float | str:
    nums = [float(v) for v in vals if isinstance(v, (int, float)) and np.isfinite(v)]
    if not nums:
        return "NA"
    return round(float(np.median(nums)), 3)


def evaluate_pair_natural_disocclusion(
    sample_id: str,
    atlas_a: dict[str, np.ndarray],
    atlas_b: dict[str, np.ndarray],
    label_a: str,
    label_b: str,
    seq_mmap: np.ndarray,
    center_z: np.ndarray,
    split: SampleSplit,
    cfg: dict[str, Any],
    method_mode: str = "ag02f_local_fgexcl",
) -> dict[str, Any]:
    """Compare two atlases (e.g. M vs N or N vs O) on natural disocclusion across ALL holdout frames.

    method_mode:
      - "ag02e_global": preserves original AG-02E global alignment + raw diff disocclusion (no moving-FG excl).
      - "ag02f_local_fgexcl": AG-02F local CLAHE+SIFT alignment + strict moving-FG/reflection exclusion.
    """
    H, W = center_z.shape
    center_rgb = np.array(seq_mmap[split.center], dtype=np.uint8)
    roi_spec = cfg["rois"][sample_id]
    gate = cfg["holdout_align_gate"]
    loc_params = cfg["ag02f_local_align_params"]
    fg_params = cfg["moving_fg_exclusion_params"]
    rules = cfg["material_and_error_rules"]

    wt_thr = float(rules.get("eval_wt_threshold", 0.25))
    min_scorable = int(loc_params.get("min_scorable_common_px", 20))
    min_true_bg = int(loc_params.get("min_true_bg_px", 20))
    holdout_idxs = split.holdout_indices
    split.assert_holdout_only(holdout_idxs, context=f"natural_pair[{sample_id}:{method_mode}]")

    depths_a, col_a, wt_a, typ_a = atlas_a["depth"], atlas_a["color"], atlas_a["wt"], atlas_a["types"]
    depths_b, col_b, wt_b, typ_b = atlas_b["depth"], atlas_b["color"], atlas_b["wt"], atlas_b["types"]

    rois_out: dict[str, Any] = {}
    vis_cache: dict[str, Any] = {}

    for rname, rmeta in roi_spec.get("natural_rois", {}).items():
        rmask = roi_box_mask((H, W), rmeta["xyxy"])
        min_z = float(rmeta["target_layer_min_z"])
        lia = _select_layer_for_roi(depths_a, min_z)
        lib = _select_layer_for_roi(depths_b, min_z)
        d = float(depths_a[lia])

        layer_bg = (center_z >= d * 0.85) & (center_z <= d * 1.25)
        fg_center = _components(center_z < d * 0.77, 300)
        static_bg_sup = _erode(layer_bg & ~fg_center, 3)

        # Strict isolation: exclude active evaluation ROI only (plus margin inside alignment fn)
        sup_a = rmask & fg_center & (wt_a[lia] > wt_thr)
        sup_b = rmask & fg_center & (wt_b[lib] > wt_thr)
        both_m = sup_a & sup_b
        only_a_m = sup_a & ~sup_b
        only_b_m = sup_b & ~sup_a
        neither_m = (rmask & fg_center) & ~sup_a & ~sup_b

        # Rendered composites (baseline fallback = center frame pixel, plus same-layer neighbor baseline)
        nb_full = neighbor_same_layer_fill(center_rgb, fg_center, _erode(layer_bg & ~fg_center, 1))
        comp_a = center_rgb.copy()
        comp_a[sup_a] = col_a[lia][sup_a]
        comp_b = center_rgb.copy()
        comp_b[sup_b] = col_b[lib][sup_b]
        comp_nb = center_rgb.copy()
        comp_nb[rmask & fg_center] = nb_full[rmask & fg_center]

        per_frame = []
        status_counts: dict[str, int] = {}
        best_score = -1

        for hidx in holdout_idxs:
            h_rgb = np.array(seq_mmap[hidx], dtype=np.uint8)
            if method_mode == "ag02e_global":
                al = align_holdout_ag02e_global(center_rgb, h_rgb, static_bg_sup, rmask, rmask, gate)
            else:
                al = align_holdout_local_planar_clahe(
                    center_rgb, h_rgb, static_bg_sup, rmask, rmeta["xyxy"], gate, loc_params
                )

            if not al["evaluable"]:
                st = f"align_failed_{al['reason'].split('(')[0]}"
                status_counts[st] = status_counts.get(st, 0) + 1
                per_frame.append({
                    "frame_idx": int(hidx),
                    "status": st,
                    "evaluable_align": False,
                    "reason": al["reason"],
                    "n_inliers": al.get("n_inliers", 0),
                    "roi_nearest_inlier_px": al.get("roi_nearest_inlier_px", "NA"),
                    "true_bg_px": 0,
                    "sup_a_px": int(sup_a.sum()),
                    "sup_b_px": int(sup_b.sum()),
                    "common_px": 0,
                    "only_a_px": 0,
                    "only_b_px": 0,
                })
                continue

            h_cc = al["warped_holdout_cc"]
            valid_h = al["valid_holdout"]

            if method_mode == "ag02e_global":
                diff_vs_c = np.abs(h_cc.astype(np.float32) - center_rgb.astype(np.float32)).mean(axis=2)
                true_bg_vis = (
                    rmask
                    & fg_center
                    & valid_h
                    & (diff_vs_c >= float(rules.get("nat_disocc_bg_vs_center_diff_min", 18.0)))
                    & (h_cc.max(axis=2) > float(rules.get("nat_disocc_max_dark_pixel_rgb", 45.0)))
                )
                fg_excl_info = {"union_fg_excl": np.zeros((H, W), dtype=bool), "fg_inliers": 0, "fg_shift_xy": (0.0, 0.0)}
            else:
                fg_excl_info = build_moving_fg_exclusion_mask(center_rgb, center_z, d, h_cc, valid_h, fg_params)
                true_bg_vis = rmask & fg_center & valid_h & ~fg_excl_info["union_fg_excl"]

            n_true_bg = int(true_bg_vis.sum())
            c_both = true_bg_vis & both_m
            c_only_a = true_bg_vis & only_a_m
            c_only_b = true_bg_vis & only_b_m
            c_neither = true_bg_vis & neither_m
            c_any_a = true_bg_vis & sup_a
            c_any_b = true_bg_vis & sup_b

            # Classify frame status cleanly WITHOUT using prediction error!
            if n_true_bg < min_true_bg:
                st = "truly_occluded_by_moving_fg"
            elif int(sup_a.sum()) == 0 and int(sup_b.sum()) == 0:
                st = "no_atlas_prediction"
            elif int(c_any_a.sum()) < min_scorable and int(c_any_b.sum()) < min_scorable:
                st = "insufficient_common_pixels"
            else:
                st = "scorable_pass"
            status_counts[st] = status_counts.get(st, 0) + 1

            frec: dict[str, Any] = {
                "frame_idx": int(hidx),
                "status": st,
                "evaluable_align": True,
                "reason": "ok",
                "n_inliers": al["n_inliers"],
                "reproj_med_px": al["reproj_med_px"],
                "fb_med_px": al["fb_med_px"],
                "static_bg_mad_post": al["static_bg_mad_post"],
                "roi_nearest_inlier_px": al["roi_nearest_inlier_px"],
                "fg_excluded_px_in_roi": int((rmask & fg_center & fg_excl_info["union_fg_excl"]).sum()),
                "fg_shift_xy": fg_excl_info["fg_shift_xy"],
                "true_bg_px": n_true_bg,
                "common_both_px": int(c_both.sum()),
                "only_a_px": int(c_only_a.sum()),
                "only_b_px": int(c_only_b.sum()),
                "neither_px": int(c_neither.sum()),
                "sup_a_vis_px": int(c_any_a.sum()),
                "sup_b_vis_px": int(c_any_b.sum()),
            }

            if n_true_bg >= min_true_bg:
                # Partitioned scoring (NA when a partition has 0 pixels)
                frec["partitions"] = {
                    "common_both": {
                        label_a: score_prediction_on_mask(comp_a, h_cc, c_both, rules),
                        label_b: score_prediction_on_mask(comp_b, h_cc, c_both, rules),
                    },
                    f"only_{label_a}": {
                        label_a: score_prediction_on_mask(comp_a, h_cc, c_only_a, rules),
                        f"{label_b}_fallback": score_prediction_on_mask(comp_b, h_cc, c_only_a, rules),
                    },
                    f"only_{label_b}": {
                        f"{label_a}_fallback": score_prediction_on_mask(comp_a, h_cc, c_only_b, rules),
                        label_b: score_prediction_on_mask(comp_b, h_cc, c_only_b, rules),
                    },
                    "final_rendered_with_fallback": {
                        label_a: score_prediction_on_mask(comp_a, h_cc, true_bg_vis, rules),
                        label_b: score_prediction_on_mask(comp_b, h_cc, true_bg_vis, rules),
                        "neighbor_est": score_prediction_on_mask(comp_nb, h_cc, true_bg_vis, rules),
                    },
                    f"{label_a}_real_type1": score_prediction_on_mask(comp_a, h_cc, c_any_a & (typ_a[lia] == 1), rules),
                    f"{label_a}_est_type2": score_prediction_on_mask(comp_a, h_cc, c_any_a & (typ_a[lia] == 2), rules),
                    f"{label_b}_real_type1": score_prediction_on_mask(comp_b, h_cc, c_any_b & (typ_b[lib] == 1), rules),
                    f"{label_b}_est_type2": score_prediction_on_mask(comp_b, h_cc, c_any_b & (typ_b[lib] == 2), rules),
                }
                if sample_id == "4" and "door_seam_ref_band" in roi_spec and rname in ("wood_frame", "door_panel"):
                    sb = roi_spec["door_seam_ref_band"]
                    frec["door_seam"] = {
                        label_a: door_frame_line_metrics(comp_a, h_cc, true_bg_vis, tuple(sb["x_range"]), tuple(sb["y_range"]), rules),
                        label_b: door_frame_line_metrics(comp_b, h_cc, true_bg_vis, tuple(sb["x_range"]), tuple(sb["y_range"]), rules),
                    }
            # Always keep best-aligned visual overlay even if occluded by moving FG (`truly_occluded_by_moving_fg`)
            vis_rank = int(c_any_a.sum() + c_any_b.sum()) * 1000 + int(al["n_inliers"])
            if vis_rank >= best_score:
                best_score = vis_rank
                vis_cache[rname] = {
                    "frame_idx": int(hidx),
                    "roi_xyxy": rmeta["xyxy"],
                    "center_rgb": center_rgb,
                    "holdout_cc": h_cc,
                    "true_bg_vis": true_bg_vis,
                    "fg_excl_info": fg_excl_info,
                    "comp_a": comp_a,
                    "comp_b": comp_b,
                    "comp_nb": comp_nb,
                    "sup_a": sup_a,
                    "sup_b": sup_b,
                    "inlier_xy_c": al.get("inlier_xy_c"),
                    "al_stats": {k: al[k] for k in ("n_inliers", "reproj_med_px", "fb_med_px", "roi_nearest_inlier_px", "static_bg_mad_post")},
                }
            per_frame.append(frec)

        scorable_frames = [f for f in per_frame if f["status"] == "scorable_pass"]
        true_vis_frames = [f for f in per_frame if "partitions" in f]
        rois_out[rname] = {
            "method_mode": method_mode,
            "layer_index_a": int(lia),
            "layer_index_b": int(lib),
            "layer_depth": round(d, 3),
            "roi_fg_total_px": int((rmask & fg_center).sum()),
            "pred_sup_a_px": int(sup_a.sum()),
            "pred_sup_b_px": int(sup_b.sum()),
            "pred_both_px": int(both_m.sum()),
            "pred_only_a_px": int(only_a_m.sum()),
            "pred_only_b_px": int(only_b_m.sum()),
            "n_holdout_reserved": len(holdout_idxs),
            "status_counts": status_counts,
            "n_evaluable_align": sum(1 for f in per_frame if f["evaluable_align"]),
            "n_scorable": len(scorable_frames),
            "summary": {
                "a_mae_common_med": _median_or_na([f["partitions"]["common_both"][label_a]["mae"] for f in scorable_frames]),
                "b_mae_common_med": _median_or_na([f["partitions"]["common_both"][label_b]["mae"] for f in scorable_frames]),
                "a_mae_final_med": _median_or_na([f["partitions"]["final_rendered_with_fallback"][label_a]["mae"] for f in true_vis_frames]),
                "b_mae_final_med": _median_or_na([f["partitions"]["final_rendered_with_fallback"][label_b]["mae"] for f in true_vis_frames]),
                "nb_mae_final_med": _median_or_na([f["partitions"]["final_rendered_with_fallback"]["neighbor_est"]["mae"] for f in true_vis_frames]),
                "a_bleed_final_med": _median_or_na([f["partitions"]["final_rendered_with_fallback"][label_a]["bleed"]["bleed_pct"] for f in true_vis_frames]),
                "b_bleed_final_med": _median_or_na([f["partitions"]["final_rendered_with_fallback"][label_b]["bleed"]["bleed_pct"] for f in true_vis_frames]),
                "a_seam2d_final_med": _mean_or_na_3([f["partitions"]["final_rendered_with_fallback"][label_a]["seam_grad_2d"] for f in true_vis_frames]),
                "b_seam2d_final_med": _mean_or_na_3([f["partitions"]["final_rendered_with_fallback"][label_b]["seam_grad_2d"] for f in true_vis_frames]),
            },
            "per_frame": per_frame,
        }

    return {"sample_id": sample_id, "method_mode": method_mode, "label_a": label_a, "label_b": label_b, "rois": rois_out, "_vis": vis_cache}


def evaluate_masked_known_bg_with_ag02f(
    sample_id: str,
    seq_mmap: np.ndarray,
    center_z: np.ndarray,
    split: SampleSplit,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """Masked known-background benchmark with hard entry barrier & local CLAHE+SIFT holdout check."""
    from .protocol import c04m_raw_candidate_indices

    H, W = center_z.shape
    center_rgb = np.array(seq_mmap[split.center], dtype=np.uint8)
    roi_spec = cfg["rois"][sample_id]
    gate = cfg["holdout_align_gate"]
    loc_params = cfg["ag02f_local_align_params"]
    fg_params = cfg["moving_fg_exclusion_params"]
    rules = cfg["material_and_error_rules"]
    d_params = cfg["masked_donor_params"]

    raw_ix = c04m_raw_candidate_indices(
        split.center,
        step=int(d_params.get("candidate_offsets_step", 4)),
        max_off=int(d_params.get("candidate_offsets_max", 45)),
        min_abs=int(d_params.get("candidate_offsets_min_abs", 3)),
    )
    train_donors, _ = split.filter_train_candidates(raw_ix)
    split.assert_train_only(train_donors, context=f"masked_bg[{sample_id}]")

    out: dict[str, Any] = {}
    vis_cache: dict[str, Any] = {}

    for rname, rmeta in roi_spec.get("masked_known_bg_rois", {}).items():
        box_m = roi_box_mask((H, W), rmeta["xyxy"])
        z0, z1 = float(rmeta["z_range"][0]), float(rmeta["z_range"][1])
        gap_m = box_m & (center_z >= z0) & (center_z <= z1)
        n_gap = int(gap_m.sum())
        if n_gap < 50:
            out[rname] = {"status": "too_small", "n_gap_px": n_gap}
            continue

        # Hard zeroing of hidden pixels BEFORE any pyramid/blur/feature op
        c_safe = center_rgb.copy()
        c_safe[gap_m] = 0
        same_layer_vis = (center_z >= z0) & (center_z <= z1) & ~gap_m
        nb_pred = neighbor_same_layer_fill(c_safe, gap_m, _erode(same_layer_vis, 1))

        # Donor fusion strictly from train_donors, background support excluding gap_m
        support = _erode(same_layer_vis, 2) & ~_dilate(gap_m, 3)
        live_pred, live_valid, donors_used = _solve_masked_patch_train_donors(
            c_safe, seq_mmap, gap_m, support, train_donors, d_params
        )
        common = gap_m & live_valid
        cov_pct = round(100.0 * float(common.sum()) / max(1, n_gap), 2)

        sc_c_nb = score_prediction_on_mask(nb_pred, center_rgb, common, rules)
        sc_c_lv = score_prediction_on_mask(live_pred, center_rgb, common, rules)

        # Holdout real-view check with AG-02F local align + moving-FG exclusion (also checks FG false positive rate on visible real BG!)
        static_bg_sup = _erode(same_layer_vis, 2)
        h_evals = []
        fg_fp_rates = []
        best_h_vis = None
        best_h_px = -1
        for hidx in split.holdout_indices:
            h_rgb = np.array(seq_mmap[hidx], dtype=np.uint8)
            al = align_holdout_local_planar_clahe(
                center_rgb, h_rgb, static_bg_sup, gap_m, rmeta["xyxy"], gate, loc_params
            )
            if not al["evaluable"]:
                h_evals.append({"frame_idx": int(hidx), "evaluable": False, "reason": al["reason"]})
                continue
            h_cc = al["warped_holdout_cc"]
            vh = al["valid_holdout"]
            fg_info = build_moving_fg_exclusion_mask(center_rgb, center_z, float(np.median(center_z[gap_m])), h_cc, vh, fg_params)
            # Notice on `h`, moving FG might cover gap_m (e.g. chin in #1); exclude fg_excl so we don't score moving chin as background!
            sup_h = common & vh & ~fg_info["union_fg_excl"]
            # Check false positive rate of moving_fg_excl on visible real patch when NOT covered by moved FG (diagnostic)
            fg_excl_in_patch_pct = round(100.0 * float((gap_m & fg_info["union_fg_excl"]).sum()) / max(1, n_gap), 2)
            fg_fp_rates.append(fg_excl_in_patch_pct)
            if int(sup_h.sum()) < 20:
                h_evals.append({"frame_idx": int(hidx), "evaluable": True, "status": "occluded_in_holdout", "fg_excl_in_patch_pct": fg_excl_in_patch_pct})
                continue
            sc_h_nb = score_prediction_on_mask(nb_pred, h_cc, sup_h, rules)
            sc_h_lv = score_prediction_on_mask(live_pred, h_cc, sup_h, rules)
            h_evals.append({
                "frame_idx": int(hidx),
                "evaluable": True,
                "status": "scored",
                "reproj_med_px": al["reproj_med_px"],
                "fb_med_px": al["fb_med_px"],
                "roi_nearest_inlier_px": al["roi_nearest_inlier_px"],
                "static_bg_mad_post": al["static_bg_mad_post"],
                "common_px": int(sup_h.sum()),
                "fg_excl_in_patch_pct": fg_excl_in_patch_pct,
                "live": sc_h_lv,
                "neighbor": sc_h_nb,
            })
            if int(sup_h.sum()) > best_h_px:
                best_h_px = int(sup_h.sum())
                best_h_vis = {"hidx": int(hidx), "h_cc": h_cc, "sup_h": sup_h}

        h_scored = [x for x in h_evals if x.get("status") == "scored"]
        out[rname] = {
            "xyxy": rmeta["xyxy"],
            "n_gap_px": n_gap,
            "n_live_valid_px": int(common.sum()),
            "coverage_pct": cov_pct,
            "reject_pct": round(100.0 - cov_pct, 2),
            "donor_frames_used": donors_used,
            "vs_center_gt": {"live_common": sc_c_lv, "neighbor_common": sc_c_nb},
            "vs_holdout_gt": {
                "n_holdout_reserved": len(split.holdout_indices),
                "n_evaluable_align": sum(1 for x in h_evals if x.get("evaluable")),
                "n_scored": len(h_scored),
                "live_mae_med": _median_or_na([x["live"]["mae"] for x in h_scored]),
                "neighbor_mae_med": _median_or_na([x["neighbor"]["mae"] for x in h_scored]),
                "per_frame": h_evals,
            },
        }
        vis_cache[rname] = {
            "xyxy": rmeta["xyxy"],
            "center_gt": center_rgb,
            "center_masked": c_safe,
            "nb_pred": nb_pred,
            "live_pred": live_pred,
            "live_valid": live_valid,
            "gap_mask": gap_m,
            "holdout_vis": best_h_vis,
        }

    return {"sample_id": sample_id, "rois": out, "_vis": vis_cache}


def _solve_masked_patch_train_donors(
    c_safe: np.ndarray,
    seq_mmap: np.ndarray,
    gap_m: np.ndarray,
    support: np.ndarray,
    donor_frames: list[int],
    params: dict[str, Any],
) -> tuple[np.ndarray, np.ndarray, list[int]]:
    H, W = gap_m.shape
    g_a = cv2.cvtColor(c_safe, cv2.COLOR_RGB2GRAY)
    feat_mask = (~_dilate(gap_m, int(params.get("lk_win_size", 21)) // 2 + 2)).astype(np.uint8) * 255
    pts = cv2.goodFeaturesToTrack(g_a, 3000, 0.002, 5, mask=feat_mask, blockSize=5)
    if pts is None or len(pts) < 12 or int(support.sum()) < 200:
        return c_safe.copy(), np.zeros((H, W), dtype=bool), []

    ws = int(params.get("lk_win_size", 21))
    opt = dict(winSize=(ws, ws), maxLevel=int(params.get("lk_max_level", 4)))
    fb_thr = float(params.get("lk_fb_thresh_px", 1.25))
    err_thr = float(params.get("lk_err_thresh", 22.0))
    p0 = pts[:, 0]

    warped_stack = []
    valid_stack = []
    used = []
    for j in donor_frames:
        b = np.array(seq_mmap[int(j)], dtype=np.uint8)
        g_b = cv2.cvtColor(b, cv2.COLOR_RGB2GRAY)
        f, ok, err = cv2.calcOpticalFlowPyrLK(g_a, g_b, pts, None, **opt)
        r, back, _ = cv2.calcOpticalFlowPyrLK(g_b, g_a, f, None, **opt)
        good = (ok * back)[:, 0].astype(bool) & (err[:, 0] < err_thr) & (np.linalg.norm(r[:, 0] - p0, axis=1) < fb_thr)
        pg, qg = p0[good], f[good, 0]
        if len(pg) < 12:
            continue
        xi, yi = pg.round().astype(int).T
        in_b = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
        pg, qg, xi, yi = pg[in_b], qg[in_b], xi[in_b], yi[in_b]
        keep = support[yi, xi]
        if int(keep.sum()) < 12:
            continue
        mat, inl = cv2.estimateAffinePartial2D(
            pg[keep], qg[keep], method=cv2.RANSAC, ransacReprojThreshold=float(params.get("ransac_thresh_px", 3.0)), maxIters=2000
        )
        if mat is None or inl is None or int(inl.sum()) < int(params.get("min_inliers", 10)):
            continue
        if float(inl.mean()) < float(params.get("min_inlier_ratio", 0.25)):
            continue
        pin = pg[keep][inl[:, 0] > 0]
        if float(np.ptp(pin, axis=0).min()) < float(params.get("min_spread_px", 42.0)):
            continue
        warped = cv2.warpAffine(b, mat, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        good_px = support & (warped.max(axis=2) > 12)
        if int(good_px.sum()) < 40:
            continue
        bclip = float(params.get("max_bias_clip", 15.0))
        bias = np.clip(np.median((c_safe.astype(np.int16) - warped.astype(np.int16))[good_px], axis=0), -bclip, bclip)
        warped = (warped.astype(np.float32) + bias).clip(0, 255).astype(np.uint8)
        mae = float(np.median(np.abs(warped.astype(np.int16) - c_safe.astype(np.int16)).mean(axis=2)[good_px]))
        if mae > float(params.get("max_align_med_err", 15.0)):
            continue

        anchors = np.zeros_like(support, dtype=np.uint8)
        ax, ay = np.clip(pin[:, 0].round().astype(int), 0, W - 1), np.clip(pin[:, 1].round().astype(int), 0, H - 1)
        anchors[ay, ax] = 1
        near = cv2.distanceTransform(1 - anchors, cv2.DIST_L2, 5) < 130.0
        ok_m = near & gap_m & (warped.max(axis=2) > 12)
        if np.any(ok_m):
            warped_stack.append(warped)
            valid_stack.append(ok_m)
            used.append(int(j))

    if not warped_stack:
        return c_safe.copy(), np.zeros((H, W), dtype=bool), []

    ys, xs = np.where(gap_m)
    vals = np.full((len(warped_stack), len(ys), 3), np.nan, dtype=np.float32)
    for idx, (col, ok) in enumerate(zip(warped_stack, valid_stack)):
        m = ok[ys, xs]
        vals[idx, m] = col[ys[m], xs[m]].astype(np.float32)
    n_valid = np.sum(np.isfinite(vals[..., 0]), axis=0)
    min_req = 2 if len(warped_stack) >= 2 else 1
    ok_flat = n_valid >= min_req
    live_pred = c_safe.copy()
    live_valid = np.zeros((H, W), dtype=bool)
    if np.any(ok_flat):
        med_ok = np.nanmedian(vals[:, ok_flat, :], axis=0)
        gy, gx = ys[ok_flat], xs[ok_flat]
        live_pred[gy, gx] = np.clip(med_ok, 0, 255).astype(np.uint8)
        live_valid[gy, gx] = True
    return live_pred, live_valid, used
