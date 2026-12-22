"""Stage 1: Selection-only screening and occlusion-strip freezing.

HARD ISOLATION GUARANTEE:
  - Stage 1 receives ONLY `selection_indices` from the frozen split manifest.
  - Non-selection frames (verify_indices and guard_indices) are NEVER accessed by
    watermark detection, reference frame selection, KLT tracking, H/F RANSAC,
    direction consistency, best-frame selection, classification, or normal strip freezing.
  - After Stage 1 finishes, all decisions, ROI boxes, and binary strip masks are written
    to disk and frozen BEFORE Stage 2 reads any verify frame.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import torch

from . import AG02_ROOT  # ensures AG02 is on sys.path
from src.analyzer import classify_sample, compute_cross_frame_direction_consistency
from src.container import (
    compute_sharpness_laplacian,
    decode_live_video,
    decode_selected_native_frames,
    detect_static_bottom_watermark_rows,
    select_reference_frame,
)
from src.depth_cue import LocalDepthCue
from src.geometry import analyze_frame_pair_geometry
from src.tracking import compute_spatial_coverage, detect_grid_features, track_bidirectional

from .normal_strip import freeze_normal_disocclusion_strip


def _rgb_to_gray(rgb: np.ndarray) -> np.ndarray:
    return (
        0.299 * rgb[..., 0].astype(np.float32)
        + 0.587 * rgb[..., 1].astype(np.float32)
        + 0.114 * rgb[..., 2].astype(np.float32)
    ) / 255.0


def run_stage1_for_sample(
    sample_rec: dict[str, Any],
    split_rec: dict[str, Any],
    raw_dir: Path,
    tmp_dir: Path,
    cfg: dict[str, Any],
    depth_cue: LocalDepthCue,
    device: torch.device,
    masks_dir: Path | None = None,
    perturb_verify_callback: Callable[[np.ndarray, list[int]], np.ndarray] | None = None,
) -> dict[str, Any]:
    """Run Stage 1 strictly on selection_indices.

    `perturb_verify_callback` is ONLY used by unit tests to inject noise/zeros into
    verify_indices immediately after decode, proving Stage 1 output is 100% invariant
    to verify frame contents.
    """
    t0 = time.perf_counter()
    sid = sample_rec["id"]
    img_path = raw_dir / sample_rec["file"]

    sel_indices = [int(i) for i in split_rec.get("selection_indices", [])]
    ver_indices = [int(i) for i in split_rec.get("verify_indices", [])]
    grd_indices = [int(i) for i in split_rec.get("guard_indices", [])]
    assert len(set(sel_indices) & set(ver_indices)) == 0, f"{sid}: selection & verify overlap!"
    assert len(set(sel_indices) & set(grd_indices)) == 0, f"{sid}: selection & guard overlap!"

    decoded, err = decode_live_video(
        img_path,
        tmp_dir=tmp_dir,
        max_long_edge=int(cfg["decode_max_long_edge"]),
    )
    if err is not None or decoded is None:
        return {
            "id": sid,
            "decoded_ok": False,
            "decode_error": err or "unknown_decode_error",
            "status_v2_035": "decode_failed",
            "status_dyn_025": "decode_failed",
            "reasons_v2_035": [f"decode_failed:{err}"],
            "elapsed_s": round(time.perf_counter() - t0, 3),
        }

    frames_full = decoded.frames_rgb
    ts_full = decoded.timestamps_s

    # Optional test hook: perturb verify frames BEFORE slicing to prove zero leakage
    if perturb_verify_callback is not None:
        frames_full = perturb_verify_callback(frames_full.copy(), ver_indices)

    # HARD ISOLATION: Slice ONLY selection_indices; drop all verify & guard frames immediately
    valid_sel = [i for i in sel_indices if 0 <= i < len(frames_full)]
    if len(valid_sel) < 3:
        return {
            "id": sid,
            "decoded_ok": True,
            "decode_error": "",
            "status_v2_035": "not_suitable",
            "status_dyn_025": "not_suitable",
            "reasons_v2_035": ["too_few_selection_frames"],
            "elapsed_s": round(time.perf_counter() - t0, 3),
        }

    sel_frames = frames_full[valid_sel]
    sel_ts = ts_full[valid_sel]
    del frames_full  # verify & guard pixel data no longer referenced in Stage 1

    # Static OEM bottom watermark detection STRICTLY on selection_frames only
    wm_crop_rows = 0
    wm_crop_frac = 0.0
    if bool(cfg.get("mask_static_watermark", True)):
        wm_crop_rows = detect_static_bottom_watermark_rows(sel_frames)
        if wm_crop_rows > 0:
            wm_crop_frac = wm_crop_rows / float(sel_frames.shape[1])
            sel_frames = sel_frames[:, :-wm_crop_rows, :, :]

    H_dec, W_dec = sel_frames.shape[1], sel_frames.shape[2]

    # Reference frame selection STRICTLY within selection_frames
    ref_info = select_reference_frame(
        sel_frames,
        sel_ts,
        decoded.presentation_ts_s,
        window_half_s=float(cfg["ref_window_half_s"]),
    )
    ref_local = int(ref_info["ref_idx"])
    ref_orig_idx = int(valid_sel[ref_local])
    ref_ts = float(sel_ts[ref_local])
    ref_sharp = float(ref_info["ref_sharpness"])
    ref_rgb = sel_frames[ref_local]
    ref_gray = _rgb_to_gray(ref_rgb)

    # Monocular relative inverse depth on ref frame ONLY
    inv_depth_ref_dec = depth_cue.predict_inv_depth(ref_rgb)

    # Stratified grid corner detection on ref frame
    pts_ref = detect_grid_features(
        ref_gray,
        grid_rows=int(cfg["grid_rows"]),
        grid_cols=int(cfg["grid_cols"]),
        max_per_cell=int(cfg["max_pts_per_cell"]),
        min_response=float(cfg["min_corner_response"]),
        device=device,
    )
    n_det = int(len(pts_ref))
    det_cov, _ = compute_spatial_coverage(pts_ref, W_dec, H_dec)

    # Sample up to sample_target_frames from selection_frames (excluding ref_local)
    n_sel = len(valid_sel)
    target_k = int(cfg["sample_target_frames"])
    cand_locals = [i for i in range(n_sel) if i != ref_local]
    if len(cand_locals) > target_k:
        pick_pos = np.linspace(0, len(cand_locals) - 1, target_k)
        eval_locals = sorted({cand_locals[int(round(p))] for p in pick_pos})
    else:
        eval_locals = cand_locals

    min_gap_s = float(cfg["min_frame_gap_s"])
    min_sharp_ratio = float(cfg["min_sharpness_ratio_vs_ref"])

    per_frame: list[dict[str, Any]] = []
    for loc_idx in eval_locals:
        orig_idx = int(valid_sel[loc_idx])
        dt_s = float(sel_ts[loc_idx] - ref_ts)
        if abs(dt_s) < min_gap_s:
            continue
        other_gray = _rgb_to_gray(sel_frames[loc_idx])
        sharp = compute_sharpness_laplacian(other_gray)
        sharp_ratio = sharp / max(ref_sharp, 1e-6)
        if sharp_ratio < min_sharp_ratio:
            per_frame.append({
                "frame_idx": orig_idx,
                "ts_s": round(float(sel_ts[loc_idx]), 4),
                "dt_s": round(dt_s, 4),
                "sharpness_ratio": round(sharp_ratio, 3),
                "valid_geometry": False,
                "skip_reason": "motion_blur_sharpness_drop",
            })
            continue

        if n_det < 12:
            per_frame.append({
                "frame_idx": orig_idx,
                "ts_s": round(float(sel_ts[loc_idx]), 4),
                "dt_s": round(dt_s, 4),
                "sharpness_ratio": round(sharp_ratio, 3),
                "valid_geometry": False,
                "skip_reason": "too_few_ref_corners",
            })
            continue

        trk = track_bidirectional(
            ref_gray,
            other_gray,
            pts_ref,
            levels=int(cfg["klt_levels"]),
            win_radius=int(cfg["klt_win_radius"]),
            iters_per_level=int(cfg["klt_iters"]),
            max_fb_err_px=float(cfg["max_fb_err_px"]),
            min_zncc=float(cfg["min_zncc"]),
            device=device,
        )
        p0_v = trk["pts0"]
        p1_v = trk["pts1"]
        fb_err = trk["fb_err"]
        zncc = trk["zncc"]
        n_tracks = int(len(p0_v))
        cov_16, cells_16 = compute_spatial_coverage(p0_v, W_dec, H_dec)

        if n_tracks < 12:
            per_frame.append({
                "frame_idx": orig_idx,
                "ts_s": round(float(sel_ts[loc_idx]), 4),
                "dt_s": round(dt_s, 4),
                "sharpness_ratio": round(sharp_ratio, 3),
                "n_tracks": n_tracks,
                "spatial_coverage_16": round(cov_16, 3),
                "active_cells_16": int(cells_16),
                "valid": False,
                "skip_reason": "too_few_valid_tracks",
            })
            continue

        ix = np.clip(np.round(p0_v[:, 0]).astype(np.int32), 0, W_dec - 1)
        iy = np.clip(np.round(p0_v[:, 1]).astype(np.int32), 0, H_dec - 1)
        d_at_p0 = inv_depth_ref_dec[iy, ix]

        geo = analyze_frame_pair_geometry(
            p0_v,
            p1_v,
            width=W_dec,
            height=H_dec,
            inv_depth_at_pts0=d_at_p0,
            h_thresh_px=float(cfg["h_ransac_thresh_px"]),
            f_thresh_px=float(cfg["f_ransac_thresh_px"]),
            gric_sigma=float(cfg["gric_sigma_px"]),
        )
        rec_f: dict[str, Any] = {
            "frame_idx": orig_idx,
            "ts_s": round(float(sel_ts[loc_idx]), 4),
            "dt_s": round(dt_s, 4),
            "sharpness_ratio": round(sharp_ratio, 3),
            "n_tracks": n_tracks,
            "spatial_coverage_16": round(cov_16, 3),
            "active_cells_16": int(cells_16),
            "fb_err_med_px": round(float(np.median(fb_err)), 4),
            "zncc_med": round(float(np.median(zncc)), 4),
            "valid": bool(geo.get("valid", False)),
        }
        if geo.get("valid"):
            nf_pct_axis = max(geo["nf_pct_w"], geo["nf_pct_h"])
            loo_ratio = geo["loo_min_nf_px"] / max(geo["nf_mag_px"], 1e-6)
            rec_f.update({
                "flow_med_px": round(geo["flow_med_px"], 3),
                "flow_p90_px": round(geo["flow_p90_px"], 3),
                "h_inlier_ratio": round(geo["h_inlier_ratio"], 3),
                "f_inlier_ratio": round(geo["f_inlier_ratio"], 3),
                "dynamic_outlier_ratio": round(geo["dynamic_outlier_ratio"], 3),
                "static_h_err_med_px": round(geo["static_h_err_med_px"], 3),
                "static_h_err_p90_px": round(geo["static_h_err_p90_px"], 3),
                "static_f_err_med_px": None if math.isnan(geo["static_f_err_med_px"]) else round(geo["static_f_err_med_px"], 3),
                "gric_diff": round(geo["gric_diff"], 2),
                "h_scale_zoom": round(geo["h_scale_zoom"], 4),
                "zoom_scale_dev": round(abs(geo["h_scale_zoom"] - 1.0), 4),
                "nf_vec_px": [round(geo["nf_vec_px"][0], 3), round(geo["nf_vec_px"][1], 3)],
                "nf_mag_px": round(geo["nf_mag_px"], 3),
                "nf_pct_w": round(geo["nf_pct_w"], 3),
                "nf_pct_h": round(geo["nf_pct_h"], 3),
                "nf_pct_axis": round(nf_pct_axis, 3),
                "depth_spearman_rho": round(geo["depth_spearman_rho"], 3),
                "loo_min_nf_px": round(geo["loo_min_nf_px"], 3),
                "loo_ratio": round(loo_ratio, 3),
                "parallax_cells_16": int(geo["parallax_cells_16"]),
                "non_radial_ratio": round(geo["non_radial_ratio"], 3),
            })
        per_frame.append(rec_f)

    valid_frames = [
        f for f in per_frame
        if f.get("valid", False) and f.get("n_tracks", 0) >= int(cfg["min_valid_tracks"])
    ]
    dir_cons, principal_axis = compute_cross_frame_direction_consistency(valid_frames, min_nf_px=1.0)

    best_f = None
    if valid_frames:
        best_f = max(
            valid_frames,
            key=lambda r: (
                max(0.0, r["depth_spearman_rho"]) * r["nf_pct_axis"] * r["loo_ratio"] * (1.0 - r["dynamic_outlier_ratio"]),
                r["nf_pct_axis"],
            ),
        )
    elif [r for r in per_frame if r.get("valid", False)]:
        best_f = max([r for r in per_frame if r.get("valid", False)], key=lambda r: r.get("nf_pct_axis", 0.0))

    if best_f is None:
        summary: dict[str, Any] = {
            "id": sid,
            "decoded_ok": True,
            "decode_error": "",
            "native_w": int(decoded.native_size[0]),
            "native_h": int(decoded.native_size[1]),
            "dec_w": int(W_dec),
            "dec_h": int(H_dec),
            "watermark_crop_frac": round(wm_crop_frac, 4),
            "rotation_deg": float(decoded.rotation_deg),
            "duration_s": round(float(decoded.duration_s), 2),
            "n_frames_total": int(len(ts_full)),
            "n_selection_frames": int(len(valid_sel)),
            "n_verify_frames": int(len(ver_indices)),
            "ref_idx": ref_orig_idx,
            "ref_ts_s": round(ref_ts, 4),
            "best_idx": None,
            "best_ts_s": None,
            "best_dt_s": None,
            "n_detected_ref": n_det,
            "n_valid_geometry_frames": 0,
            "best_n_tracks": 0,
            "best_spatial_coverage_16": 0.0,
            "best_flow_med_px": 0.0,
            "best_static_h_med_px": 0.0,
            "best_static_h_p90_px": 0.0,
            "best_static_f_med_px": None,
            "best_gric_diff": -999.0,
            "best_nf_vec_px": [0.0, 0.0],
            "best_nf_mag_px": 0.0,
            "best_nf_pct_axis": 0.0,
            "best_depth_rho": 0.0,
            "best_loo_ratio": 0.0,
            "cross_frame_dir_consistency": 0.0,
            "best_dynamic_outlier_ratio": 1.0,
            "best_parallax_cells_16": 0,
            "best_zoom_scale_dev": 0.0,
        }
    else:
        assert best_f["frame_idx"] in valid_sel, "LEAKAGE: best_idx not in selection_indices!"
        assert best_f["frame_idx"] not in ver_indices, "LEAKAGE: best_idx in verify_indices!"

        summary = {
            "id": sid,
            "decoded_ok": True,
            "decode_error": "",
            "native_w": int(decoded.native_size[0]),
            "native_h": int(decoded.native_size[1]),
            "dec_w": int(W_dec),
            "dec_h": int(H_dec),
            "watermark_crop_frac": round(wm_crop_frac, 4),
            "rotation_deg": float(decoded.rotation_deg),
            "duration_s": round(float(decoded.duration_s), 2),
            "n_frames_total": int(len(ts_full)),
            "n_selection_frames": int(len(valid_sel)),
            "n_verify_frames": int(len(ver_indices)),
            "ref_idx": ref_orig_idx,
            "ref_ts_s": round(ref_ts, 4),
            "best_idx": int(best_f["frame_idx"]),
            "best_ts_s": float(best_f["ts_s"]),
            "best_dt_s": float(best_f["dt_s"]),
            "n_detected_ref": n_det,
            "n_valid_geometry_frames": len(valid_frames),
            "best_n_tracks": int(best_f["n_tracks"]),
            "best_spatial_coverage_16": float(best_f["spatial_coverage_16"]),
            "best_flow_med_px": float(best_f["flow_med_px"]),
            "best_static_h_med_px": float(best_f["static_h_err_med_px"]),
            "best_static_h_p90_px": float(best_f["static_h_err_p90_px"]),
            "best_static_f_med_px": best_f["static_f_err_med_px"],
            "best_gric_diff": float(best_f["gric_diff"]),
            "best_nf_vec_px": best_f["nf_vec_px"],
            "best_nf_mag_px": float(best_f["nf_mag_px"]),
            "best_nf_pct_axis": float(best_f["nf_pct_axis"]),
            "best_depth_rho": float(best_f["depth_spearman_rho"]),
            "best_loo_ratio": float(best_f["loo_ratio"]),
            "cross_frame_dir_consistency": float(dir_cons),
            "best_dynamic_outlier_ratio": float(best_f["dynamic_outlier_ratio"]),
            "best_parallax_cells_16": int(best_f["parallax_cells_16"]),
            "best_zoom_scale_dev": float(best_f["zoom_scale_dev"]),
        }

    # Baseline v2 classification (dyn_max = 0.35) and sensitivity check (dyn_max = 0.25)
    status_035, reasons_035 = classify_sample(summary, cfg)
    cfg_025 = dict(cfg)
    cfg_025["candidate_max_dynamic_ratio"] = 0.25
    status_025, reasons_025 = classify_sample(summary, cfg_025)

    summary["status_v2_035"] = status_035
    summary["reasons_v2_035"] = reasons_035
    summary["status_dyn_025"] = status_025
    summary["reasons_dyn_025"] = reasons_025

    # Decide if this sample enters Stage 2 holdout review (fixed 8 + any new candidate)
    fixed_ids = set(cfg.get("review_fixed_ids", []))
    needs_review = (sid in fixed_ids) or (status_035 == "candidate")
    summary["needs_stage2_review"] = bool(needs_review)

    # If entering Stage 2 review, freeze native-resolution directional normal strip NOW using ONLY ref & best
    strip_meta: dict[str, Any] = {"stage1_strip_run": False}
    if needs_review and summary.get("best_idx") is not None:
        best_orig_idx = int(summary["best_idx"])
        assert ref_orig_idx not in ver_indices and best_orig_idx not in ver_indices
        nat_frames = decode_selected_native_frames(
            img_path, [ref_orig_idx, best_orig_idx], tmp_dir=tmp_dir
        )
        if ref_orig_idx in nat_frames and best_orig_idx in nat_frames:
            ref_nat = nat_frames[ref_orig_idx]
            best_nat = nat_frames[best_orig_idx]
            if wm_crop_frac > 0.0:
                crop_nat = int(round(ref_nat.shape[0] * wm_crop_frac))
                if 0 < crop_nat < ref_nat.shape[0] - 64:
                    ref_nat = ref_nat[:-crop_nat, :, :]
                    best_nat = best_nat[:-crop_nat, :, :]

            Hn, Wn = ref_nat.shape[:2]
            # Upsample ref depth cue to native cropped resolution
            inv_d_t = torch.from_numpy(inv_depth_ref_dec).unsqueeze(0).unsqueeze(0)
            inv_d_nat = (
                torch.nn.functional.interpolate(
                    inv_d_t, size=(Hn, Wn), mode="bilinear", align_corners=False
                )
                .squeeze()
                .numpy()
            )
            scale_x = Wn / float(W_dec)
            scale_y = Hn / float(H_dec)
            nf_nat = (
                float(summary["best_nf_vec_px"][0]) * scale_x,
                float(summary["best_nf_vec_px"][1]) * scale_y,
            )

            strip_res = freeze_normal_disocclusion_strip(
                ref_rgb=ref_nat,
                best_rgb=best_nat,
                inv_depth_ref=inv_d_nat,
                nf_vec_native_px=nf_nat,
                cfg=cfg,
                device=device,
            )

            # Save frozen masks & warped_best to disk so Stage 2 reads ONLY frozen artifacts
            mask_rel = ""
            if masks_dir is not None:
                masks_dir.mkdir(parents=True, exist_ok=True)
                mask_path = masks_dir / f"{sid}_frozen.npz"
                np.savez_compressed(
                    mask_path,
                    ref_rgb=ref_nat,
                    warped_best_rgb=(
                        strip_res["warped_best_rgb"]
                        if strip_res["warped_best_rgb"] is not None
                        else np.zeros_like(ref_nat)
                    ),
                    inv_depth_ref=inv_d_nat.astype(np.float16),
                    frozen_strip_mask=strip_res["frozen_strip_mask"],
                    frozen_bg_ref_mask=strip_res["frozen_bg_ref_mask"],
                    boundary_vis_pts=strip_res["boundary_vis_pts"],
                )
                mask_rel = f"outputs/stage1_masks/{sid}_frozen.npz"

            strip_meta = {
                "stage1_strip_run": True,
                "native_eff_w": int(Wn),
                "native_eff_h": int(Hn),
                "stage1_strip_ok": bool(strip_res["stage1_strip_ok"]),
                "stage1_reason": strip_res["stage1_reason"],
                "n_bg_inliers_best": strip_res["n_bg_inliers_best"],
                "bg_reproj_err_best_px": strip_res["bg_reproj_err_best_px"],
                "n_boundary_pts": strip_res["n_boundary_pts"],
                "n_directional_pts": strip_res["n_directional_pts"],
                "n_valid_normals": strip_res["n_valid_normals"],
                "width_median_px": strip_res["width_median_px"],
                "width_p25_px": strip_res["width_p25_px"],
                "width_p75_px": strip_res["width_p75_px"],
                "width_p90_px": strip_res["width_p90_px"],
                "width_err_est_px": strip_res["width_err_est_px"],
                "local_bg_mad_med": strip_res.get("local_bg_mad_med", 0.0),
                "unique_area_px": strip_res["unique_area_px"],
                "unique_area_pct": strip_res["unique_area_pct"],
                "frozen_roi_xyxy": strip_res["frozen_roi_xyxy"],
                "frozen_roi_strip_px": strip_res.get("frozen_roi_strip_px", 0),
                "frozen_mask_file": mask_rel,
            }
        else:
            strip_meta = {
                "stage1_strip_run": True,
                "stage1_strip_ok": False,
                "stage1_reason": "native_decode_failed",
            }

    summary["stage1_strip"] = strip_meta
    summary["elapsed_s"] = round(time.perf_counter() - t0, 3)
    return summary
