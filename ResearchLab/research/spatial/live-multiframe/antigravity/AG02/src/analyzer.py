"""End-to-end AG-02 Live Photo parallax & disocclusion analyzer."""
from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch

from .container import (
    FFMPEG_DEFAULT,
    decode_live_video,
    decode_selected_native_frames,
    detect_static_bottom_watermark_rows,
    select_reference_frame,
    sha256_file,
)
from .depth_cue import DEFAULT_CACHE_DIR, LocalDepthCue
from .geometry import analyze_frame_pair_geometry
from .tracking import compute_spatial_coverage, detect_grid_features, track_bidirectional


DEFAULT_CONFIG: dict[str, Any] = {
    "config_version": "v1_frozen",
    "decode_max_long_edge": 640,
    "ref_window_half_s": 0.25,
    "sample_target_frames": 20,
    "min_frame_gap_s": 0.08,
    "min_sharpness_ratio_vs_ref": 0.55,
    "grid_rows": 6,
    "grid_cols": 6,
    "max_pts_per_cell": 12,
    "min_corner_response": 1.5e-4,
    "klt_levels": 5,
    "klt_win_radius": 5,
    "klt_iters": 8,
    "max_fb_err_px": 0.5,
    "min_zncc": 0.80,
    "h_ransac_thresh_px": 1.5,
    "f_ransac_thresh_px": 1.0,
    "gric_sigma_px": 0.8,
    # Classification thresholds (frozen on debug6, sensitivity-tested on full31)
    "min_valid_tracks": 60,
    "min_spatial_coverage_16": 0.50,
    "candidate_min_nf_pct_axis": 0.60,       # >= 0.60% of frame width/height (~3.8 px on 640p, ~11.6 px on 1944p)
    "candidate_min_h_p90_px": 2.2,           # static F-inlier H residual P90 >= 2.2 px (at 640p)
    "candidate_min_gric_diff": 20.0,         # F strongly preferred over H
    "candidate_min_depth_rho": 0.30,         # positive monotonic correlation with monocular inv-depth
    "candidate_min_loo_ratio": 0.45,         # leave-one-quadrant-out retains >= 45% of near-far parallax
    "candidate_min_dir_consistency": 0.72,   # cross-frame parallax axis coherence
    "candidate_max_dynamic_ratio": 0.35,     # <= 35% F-outliers (moving subjects)
    "candidate_min_parallax_cells": 4,       # parallax spread across >= 4 of 16 cells
    "uncertain_min_h_p90_px": 1.6,           # residual exists, but fails strict static parallax proof
    "max_zoom_scale_dev": 0.04,              # |H_scale - 1| > 4% flags zoom/EIS crop confounder
    "mask_static_watermark": False,
}


def compute_cross_frame_direction_consistency(
    per_frame: list[dict[str, Any]],
    min_nf_px: float = 1.0,
) -> tuple[float, list[float]]:
    """Compute axial coherence of near-far parallax vectors across candidate frames.

    Because frames before and after t_ref can move in opposite signs along the same
    camera translation axis, we measure alignment with the dominant principal axis (SVD).
    Returns (mean_abs_cos, principal_axis_unit_vec).
    """
    vecs = []
    for r in per_frame:
        if r.get("valid") and r.get("nf_mag_px", 0.0) >= min_nf_px:
            v = np.asarray(r["nf_vec_px"], dtype=np.float64)
            n = float(np.linalg.norm(v))
            if n > 1e-6:
                vecs.append(v / n)
    if len(vecs) < 2:
        return 0.0, [0.0, 0.0]
    M = np.stack(vecs, axis=0)  # (K, 2)
    _, _, vt = np.linalg.svd(M, full_matrices=False)
    axis = vt[0]
    cos_vals = np.abs(M @ axis)
    return float(np.mean(cos_vals)), [float(axis[0]), float(axis[1])]


def classify_sample(
    summary_metrics: dict[str, Any],
    cfg: dict[str, Any],
) -> tuple[str, list[str]]:
    """Deterministic 4-class rule: candidate | not_suitable | uncertain | decode_failed."""
    if not summary_metrics.get("decoded_ok", False):
        return "decode_failed", [str(summary_metrics.get("decode_error", "unknown"))]

    reasons: list[str] = []
    warnings: list[str] = []

    n_valid_frames = int(summary_metrics.get("n_valid_geometry_frames", 0))
    if n_valid_frames < 2:
        return "not_suitable", ["insufficient_valid_tracked_frames"]

    best_nf_pct = float(summary_metrics.get("best_nf_pct_axis", 0.0))
    best_h_p90 = float(summary_metrics.get("best_static_h_p90_px", 0.0))
    best_gric = float(summary_metrics.get("best_gric_diff", -999.0))
    best_rho = float(summary_metrics.get("best_depth_rho", 0.0))
    best_loo_ratio = float(summary_metrics.get("best_loo_ratio", 0.0))
    dir_cons = float(summary_metrics.get("cross_frame_dir_consistency", 0.0))
    best_dyn = float(summary_metrics.get("best_dynamic_outlier_ratio", 1.0))
    best_cov = float(summary_metrics.get("best_spatial_coverage_16", 0.0))
    best_tracks = int(summary_metrics.get("best_n_tracks", 0))
    best_par_cells = int(summary_metrics.get("best_parallax_cells_16", 0))
    zoom_dev = float(summary_metrics.get("best_zoom_scale_dev", 0.0))

    if best_tracks < cfg["min_valid_tracks"] or best_cov < cfg["min_spatial_coverage_16"]:
        return "not_suitable", [f"low_texture_or_coverage(tracks={best_tracks},cov={best_cov:.2f})"]

    if zoom_dev > cfg["max_zoom_scale_dev"]:
        warnings.append(f"zoom_or_eis_scale_change({zoom_dev*100:.1f}%)")

    # Strict candidate criteria: MUST pass ALL geometric + depth + spatial + coherence checks
    checks = {
        "nf_pct": best_nf_pct >= cfg["candidate_min_nf_pct_axis"],
        "h_p90": best_h_p90 >= cfg["candidate_min_h_p90_px"],
        "gric": best_gric >= cfg["candidate_min_gric_diff"],
        "depth_rho": best_rho >= cfg["candidate_min_depth_rho"],
        "loo": best_loo_ratio >= cfg["candidate_min_loo_ratio"],
        "dir_cons": dir_cons >= cfg["candidate_min_dir_consistency"],
        "dyn_ok": best_dyn <= cfg["candidate_max_dynamic_ratio"],
        "par_cells": best_par_cells >= cfg["candidate_min_parallax_cells"],
    }

    if all(checks.values()):
        reasons.append("passed_all_static_parallax_checks")
        reasons.extend(warnings)
        return "candidate", reasons

    # Pure rotation / near-planar / zero-baseline rejection
    if best_h_p90 < cfg["uncertain_min_h_p90_px"] and best_nf_pct < cfg["candidate_min_nf_pct_axis"] * 0.6:
        reasons.append(f"pure_rotation_or_planar_or_micro_baseline(h_p90={best_h_p90:.2f}px,nf={best_nf_pct:.2f}%)")
        return "not_suitable", reasons

    # Strong dynamic motion dominating scene
    if best_dyn > cfg["candidate_max_dynamic_ratio"]:
        reasons.append(f"dynamic_motion_dominated(dyn_outlier={best_dyn*100:.1f}%)")
        return "uncertain" if best_nf_pct >= cfg["candidate_min_nf_pct_axis"] else "not_suitable", reasons

    # Residual exists above noise floor, but failed one or more strict parallax proofs
    failed = [k for k, v in checks.items() if not v]
    reasons.append("ambiguous_residual_failed:" + ",".join(failed))
    reasons.extend(warnings)
    return "uncertain", reasons


def analyze_single_sample(
    sample_rec: dict[str, Any],
    raw_dir: Path,
    tmp_dir: Path,
    cfg: dict[str, Any],
    depth_cue: LocalDepthCue | None = None,
    device: torch.device | None = None,
    ffmpeg_path: Path = FFMPEG_DEFAULT,
) -> dict[str, Any]:
    """Run full video decoding, tracking, geometry analysis, and classification on one LP sample."""
    t0 = time.perf_counter()
    sid = sample_rec["id"]
    img_path = raw_dir / sample_rec["file"]

    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    vid, err = decode_live_video(
        img_path,
        tmp_dir=tmp_dir,
        max_long_edge=int(cfg["decode_max_long_edge"]),
        ffmpeg_path=ffmpeg_path,
    )
    if vid is None:
        return {
            "id": sid,
            "decoded_ok": False,
            "decode_error": err or "unknown_decode_error",
            "status": "decode_failed",
            "reasons": [err or "unknown_decode_error"],
            "elapsed_s": round(time.perf_counter() - t0, 3),
            "per_frame": [],
        }

    wm_crop_px = 0
    wm_crop_frac = 0.0
    if cfg.get("mask_static_watermark", False):
        wm_crop_px = detect_static_bottom_watermark_rows(vid.frames_rgb)
        if wm_crop_px > 0:
            wm_crop_frac = wm_crop_px / float(vid.frames_rgb.shape[1])
            vid.frames_rgb = vid.frames_rgb[:, : vid.frames_rgb.shape[1] - wm_crop_px, :, :].copy()
            vid.decoded_size = (vid.frames_rgb.shape[2], vid.frames_rgb.shape[1])
            vid.watermark_crop_px = wm_crop_px
            vid.watermark_crop_frac = wm_crop_frac

    ref_info = select_reference_frame(
        vid.frames_rgb,
        vid.timestamps_s,
        vid.presentation_ts_s,
        window_half_s=float(cfg["ref_window_half_s"]),
    )
    ref_idx = ref_info["ref_idx"]
    ref_ts = ref_info["ref_ts_s"]
    grays = ref_info["grays"]
    all_sharp = ref_info["all_sharpness"]
    ref_sharp = ref_info["ref_sharpness"]
    h, w = grays[ref_idx].shape

    # Detect grid-stratified features on reference frame
    pts0 = detect_grid_features(
        grays[ref_idx],
        grid_rows=int(cfg["grid_rows"]),
        grid_cols=int(cfg["grid_cols"]),
        max_per_cell=int(cfg["max_pts_per_cell"]),
        min_response=float(cfg["min_corner_response"]),
        device=device,
    )
    det_cov, det_cells = compute_spatial_coverage(pts0, w, h)

    # Monocular depth cue on t_ref (local Apache-2.0 Depth Anything V2 Small)
    inv_depth_ref = None
    if depth_cue is not None:
        inv_depth_ref = depth_cue.predict_inv_depth(vid.frames_rgb[ref_idx])

    # Choose ~sample_target_frames evenly across clip (excluding too close to ref_idx)
    n_total = len(grays)
    step = max(1, int(round(n_total / float(cfg["sample_target_frames"]))))
    cand_indices = sorted(
        set(
            i
            for i in range(0, n_total, step)
            if i != ref_idx and abs(float(vid.timestamps_s[i]) - ref_ts) >= float(cfg["min_frame_gap_s"])
        )
    )
    # Also ensure earliest and latest frames are included
    for edge_i in (0, n_total - 1):
        if edge_i != ref_idx and abs(float(vid.timestamps_s[edge_i]) - ref_ts) >= float(cfg["min_frame_gap_s"]):
            if edge_i not in cand_indices:
                cand_indices.append(edge_i)
    cand_indices.sort()

    per_frame: list[dict[str, Any]] = []
    for k in cand_indices:
        sharp_k = float(all_sharp[k])
        sharp_ratio = sharp_k / max(ref_sharp, 1e-6)
        if sharp_ratio < float(cfg["min_sharpness_ratio_vs_ref"]):
            per_frame.append(
                {
                    "frame_idx": int(k),
                    "ts_s": round(float(vid.timestamps_s[k]), 4),
                    "dt_s": round(float(vid.timestamps_s[k] - ref_ts), 4),
                    "sharpness_ratio": round(sharp_ratio, 3),
                    "valid": False,
                    "reason": "motion_blur_rejected",
                }
            )
            continue

        tr = track_bidirectional(
            grays[ref_idx],
            grays[k],
            pts0,
            levels=int(cfg["klt_levels"]),
            win_radius=int(cfg["klt_win_radius"]),
            iters_per_level=int(cfg["klt_iters"]),
            max_fb_err_px=float(cfg["max_fb_err_px"]),
            min_zncc=float(cfg["min_zncc"]),
            device=device,
        )
        p0, p1 = tr["pts0"], tr["pts1"]
        cov16, cells16 = compute_spatial_coverage(p0, w, h)

        dep_pts = None
        if inv_depth_ref is not None and len(p0) > 0:
            ix = np.clip(np.round(p0[:, 0]).astype(int), 0, w - 1)
            iy = np.clip(np.round(p0[:, 1]).astype(int), 0, h - 1)
            dep_pts = inv_depth_ref[iy, ix]

        geo = analyze_frame_pair_geometry(
            p0,
            p1,
            width=w,
            height=h,
            inv_depth_at_pts0=dep_pts,
            h_thresh_px=float(cfg["h_ransac_thresh_px"]),
            f_thresh_px=float(cfg["f_ransac_thresh_px"]),
            gric_sigma=float(cfg["gric_sigma_px"]),
        )
        rec_f: dict[str, Any] = {
            "frame_idx": int(k),
            "ts_s": round(float(vid.timestamps_s[k]), 4),
            "dt_s": round(float(vid.timestamps_s[k] - ref_ts), 4),
            "sharpness_ratio": round(sharp_ratio, 3),
            "n_detected": int(len(pts0)),
            "n_tracks": int(len(p0)),
            "track_ratio": round(len(p0) / max(1, len(pts0)), 3),
            "spatial_coverage_16": round(cov16, 3),
            "active_cells_16": int(cells16),
            "valid": bool(geo.get("valid", False)),
        }
        if geo.get("valid"):
            nf_pct_axis = max(geo["nf_pct_w"], geo["nf_pct_h"])
            loo_ratio = geo["loo_min_nf_px"] / max(geo["nf_mag_px"], 1e-6)
            rec_f.update(
                {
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
                }
            )
        else:
            rec_f["reason"] = str(geo.get("reason", "geometry_failed"))
        per_frame.append(rec_f)

    valid_frames = [
        r for r in per_frame
        if r.get("valid") and r.get("n_tracks", 0) >= int(cfg["min_valid_tracks"])
    ]
    dir_cons, principal_axis = compute_cross_frame_direction_consistency(valid_frames, min_nf_px=1.0)

    # Pick best keyframe by static depth-correlated parallax quality (not raw flow!)
    best_f = None
    if valid_frames:
        best_f = max(
            valid_frames,
            key=lambda r: (
                max(0.0, r["depth_spearman_rho"]) * r["nf_pct_axis"] * r["loo_ratio"] * (1.0 - r["dynamic_outlier_ratio"]),
                r["nf_pct_axis"],
            ),
        )
    elif [r for r in per_frame if r.get("valid")]:
        best_f = max([r for r in per_frame if r.get("valid")], key=lambda r: r.get("nf_pct_axis", 0.0))

    # Pick an independent verification frame t_verify (same side of t_ref as best_f, >= 0.09s away, NOT best_f)
    verify_f = None
    if best_f is not None:
        side = 1 if best_f["dt_s"] >= 0 else -1
        same_side = [
            r for r in valid_frames
            if r["frame_idx"] != best_f["frame_idx"]
            and (1 if r["dt_s"] >= 0 else -1) == side
            and abs(r["ts_s"] - best_f["ts_s"]) >= 0.09
            and abs(r["dt_s"]) >= 0.35 * abs(best_f["dt_s"])
        ]
        if same_side:
            verify_f = max(same_side, key=lambda r: r["nf_pct_axis"])
        else:
            # Fallback to another valid frame on opposite side if same side has none
            other = [
                r for r in valid_frames
                if r["frame_idx"] != best_f["frame_idx"]
                and abs(r["ts_s"] - best_f["ts_s"]) >= 0.09
            ]
            if other:
                verify_f = max(other, key=lambda r: r["nf_pct_axis"])

    summary: dict[str, Any] = {
        "id": sid,
        "decoded_ok": True,
        "decode_error": "",
        "native_w": vid.native_size[0],
        "native_h": vid.native_size[1],
        "dec_w": vid.decoded_size[0],
        "dec_h": vid.decoded_size[1],
        "watermark_crop_frac": round(wm_crop_frac, 4),
        "rotation_deg": vid.rotation_deg,
        "duration_s": round(vid.duration_s, 3),
        "n_frames_total": n_total,
        "fps_reported": round(vid.fps_reported, 2),
        "presentation_ts_s": None if vid.presentation_ts_s is None else round(vid.presentation_ts_s, 4),
        "ref_idx": ref_idx,
        "ref_ts_s": round(ref_ts, 4),
        "ref_target_source": ref_info["target_source"],
        "ref_sharpness": round(ref_sharp, 2),
        "n_detected_ref": int(len(pts0)),
        "ref_det_coverage_16": round(det_cov, 3),
        "n_evaluated_frames": len(per_frame),
        "n_valid_geometry_frames": len(valid_frames),
        "cross_frame_dir_consistency": round(dir_cons, 3),
        "principal_axis": [round(principal_axis[0], 3), round(principal_axis[1], 3)],
        "best_idx": None if best_f is None else best_f["frame_idx"],
        "best_ts_s": None if best_f is None else best_f["ts_s"],
        "best_dt_s": None if best_f is None else best_f["dt_s"],
        "verify_idx": None if verify_f is None else verify_f["frame_idx"],
        "verify_ts_s": None if verify_f is None else verify_f["ts_s"],
        "best_n_tracks": 0 if best_f is None else best_f["n_tracks"],
        "best_spatial_coverage_16": 0.0 if best_f is None else best_f["spatial_coverage_16"],
        "best_flow_med_px": 0.0 if best_f is None else best_f["flow_med_px"],
        "best_static_h_med_px": 0.0 if best_f is None else best_f["static_h_err_med_px"],
        "best_static_h_p90_px": 0.0 if best_f is None else best_f["static_h_err_p90_px"],
        "best_static_f_med_px": None if best_f is None else best_f["static_f_err_med_px"],
        "best_gric_diff": -999.0 if best_f is None else best_f["gric_diff"],
        "best_nf_vec_px": [0.0, 0.0] if best_f is None else best_f["nf_vec_px"],
        "best_nf_mag_px": 0.0 if best_f is None else best_f["nf_mag_px"],
        "best_nf_pct_w": 0.0 if best_f is None else best_f["nf_pct_w"],
        "best_nf_pct_h": 0.0 if best_f is None else best_f["nf_pct_h"],
        "best_nf_pct_axis": 0.0 if best_f is None else best_f["nf_pct_axis"],
        "best_depth_rho": 0.0 if best_f is None else best_f["depth_spearman_rho"],
        "best_loo_ratio": 0.0 if best_f is None else best_f["loo_ratio"],
        "best_dynamic_outlier_ratio": 1.0 if best_f is None else best_f["dynamic_outlier_ratio"],
        "best_parallax_cells_16": 0 if best_f is None else best_f["parallax_cells_16"],
        "best_zoom_scale_dev": 0.0 if best_f is None else best_f["zoom_scale_dev"],
        "best_non_radial_ratio": 0.0 if best_f is None else best_f["non_radial_ratio"],
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "per_frame": per_frame,
    }
    status, reasons = classify_sample(summary, cfg)
    summary["status"] = status
    summary["reasons"] = reasons
    return summary
