"""AG-02C end-to-end controlled experiment runner comparing Methods A, B, and C.

Strict isolation guarantees:
  - Reuses frozen split from live-20261219-1234/check/outputs/frozen_split_manifest.json.
  - Stage 1 reads ONLY selection_indices (zero bridging across verify/guard gaps!).
  - All candidate selections, H_bg matrices, strip masks, and ROIs are saved to disk
    and frozen BEFORE Stage 2 opens ANY verify frame.
  - Stage 2 evaluates ALL verify_indices independently (no cherry-picking).
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import torch
import torch.nn.functional as F

from . import AG02_ROOT, AG02B_ROOT, AG02C_ROOT  # noqa: F401
from src.analyzer import classify_sample, compute_cross_frame_direction_consistency
from src.container import (
    compute_sharpness_laplacian,
    decode_live_video,
    decode_selected_native_frames,
    select_reference_frame,
    sha256_file,
)
from src.depth_cue import LocalDepthCue
from src.disocclusion import _fit_background_homography
from src.geometry import analyze_frame_pair_geometry, ransac_homography
from src.tracking import compute_spatial_coverage, detect_grid_features, track_bidirectional

from .disocclusion_c import eval_holdout_with_H, measure_strip_with_H
from .tracking_chain import (
    align_pair_native_coarse_to_fine,
    build_adjacent_chain_in_block,
    decompose_homography_and_far_similarity,
    find_contiguous_selection_block,
)
from .visualize_abc import save_ab_side_by_side_figure, save_method_comparison_figure


def _gray(rgb: np.ndarray) -> np.ndarray:
    return (
        0.299 * rgb[..., 0].astype(np.float32)
        + 0.587 * rgb[..., 1].astype(np.float32)
        + 0.114 * rgb[..., 2].astype(np.float32)
    ) / 255.0


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _summarize_geometry_row(
    orig_idx: int,
    ts_s: float,
    dt_s: float,
    sharp_ratio: float,
    p0: np.ndarray,
    p1: np.ndarray,
    w_dec: int,
    h_dec: int,
    inv_depth_dec: np.ndarray,
    cfg: dict[str, Any],
    extra: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], np.ndarray | None]:
    cov_16, cells_16 = compute_spatial_coverage(p0, w_dec, h_dec)
    if len(p0) < 16:
        rec = {
            "frame_idx": int(orig_idx),
            "ts_s": round(float(ts_s), 4),
            "dt_s": round(float(dt_s), 4),
            "sharpness_ratio": round(float(sharp_ratio), 3),
            "n_tracks": int(len(p0)),
            "spatial_coverage_16": round(cov_16, 3),
            "active_cells_16": int(cells_16),
            "valid": False,
            "skip_reason": "too_few_valid_tracks",
        }
        if extra:
            rec.update(extra)
        return rec, None

    ix = np.clip(np.round(p0[:, 0]).astype(int), 0, w_dec - 1)
    iy = np.clip(np.round(p0[:, 1]).astype(int), 0, h_dec - 1)
    dep_pts = inv_depth_dec[iy, ix]

    geo = analyze_frame_pair_geometry(
        p0,
        p1,
        width=w_dec,
        height=h_dec,
        inv_depth_at_pts0=dep_pts,
        h_thresh_px=float(cfg["h_ransac_thresh_px"]),
        f_thresh_px=float(cfg["f_ransac_thresh_px"]),
        gric_sigma=float(cfg["gric_sigma_px"]),
    )
    rec: dict[str, Any] = {
        "frame_idx": int(orig_idx),
        "ts_s": round(float(ts_s), 4),
        "dt_s": round(float(dt_s), 4),
        "sharpness_ratio": round(float(sharp_ratio), 3),
        "n_tracks": int(len(p0)),
        "spatial_coverage_16": round(cov_16, 3),
        "active_cells_16": int(cells_16),
        "valid": bool(geo.get("valid", False)),
    }
    if extra:
        rec.update(extra)
    H_out = None
    if geo.get("valid"):
        nf_pct_axis = max(geo["nf_pct_w"], geo["nf_pct_h"])
        loo_ratio = geo["loo_min_nf_px"] / max(geo["nf_mag_px"], 1e-6)
        H_out = geo["H"]
        rec.update({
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
            "H_decomp": decompose_homography_and_far_similarity(geo["H"]),
        })
    return rec, H_out


def _build_bg_H_640_from_tracks(
    p0: np.ndarray,
    p1: np.ndarray,
    w: int,
    h: int,
    inv_depth: np.ndarray,
    bg_q: float = 0.50,
    use_layered: bool = True,
) -> np.ndarray | None:
    if len(p0) < 12:
        return None
    if use_layered:
        ix = np.clip(np.round(p0[:, 0]).astype(int), 0, w - 1)
        iy = np.clip(np.round(p0[:, 1]).astype(int), 0, h - 1)
        deps = inv_depth[iy, ix]
        m = deps <= np.percentile(deps, 100.0 * bg_q)
        if int(m.sum()) < 10:
            m = np.ones(len(p0), dtype=bool)
    else:
        m = np.ones(len(p0), dtype=bool)
    H, inl, _ = ransac_homography(p0[m], p1[m], thresh_px=2.0, max_iters=600)
    if H is None or int(inl.sum()) < 8:
        return None
    return H


def _bin_baselines(per_frame_valid: list[dict[str, Any]]) -> dict[str, Any]:
    """Bin valid frames into short / medium / long relative parallax (NOT raw flow!)."""
    if not per_frame_valid:
        return {}
    srt = sorted(per_frame_valid, key=lambda r: float(r["nf_pct_axis"]))
    n = len(srt)
    def _pick(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "frame_idx": row["frame_idx"],
            "dt_s": row["dt_s"],
            "nf_pct_axis": row["nf_pct_axis"],
            "flow_med_px": row["flow_med_px"],
            "n_tracks": row["n_tracks"],
            "gric_diff": row["gric_diff"],
            "depth_rho": row["depth_spearman_rho"],
            "dyn_outlier": row["dynamic_outlier_ratio"],
            "zoom_dev": row["zoom_scale_dev"],
            "chain_drift_med_px": row.get("chain_drift_med_px"),
        }
    return {
        "short_p25": _pick(srt[min(n - 1, n // 4)]),
        "medium_p50": _pick(srt[min(n - 1, n // 2)]),
        "long_max": _pick(srt[-1]),
    }


def _evaluate_method_variant_stage1(
    sid: str,
    variant_name: str,
    use_layered: bool,
    ref_idx: int,
    best_idx: int,
    ref_ts: float,
    best_row: dict[str, Any],
    dir_cons: float,
    n_valid_geometry_frames: int,
    ref_nat: np.ndarray,
    best_nat: np.ndarray,
    inv_depth_nat: np.ndarray,
    dec_wh: tuple[int, int],
    init_H_640: np.ndarray | None,
    cfg: dict[str, Any],
    device: torch.device,
    masks_dir: Path,
    legacy_direct_native: bool = False,
) -> dict[str, Any]:
    """Run Stage 1 native alignment + normal strip freezing for ONE (sample, variant) pair."""
    hn, wn = ref_nat.shape[:2]
    ref_gray_nat = _gray(ref_nat)
    best_gray_nat = _gray(best_nat)
    scale_x = wn / float(dec_wh[0])
    scale_y = hn / float(dec_wh[1])

    if legacy_direct_native:
        H_bg, n_inl, reproj_err = _fit_background_homography(
            ref_gray_nat, best_gray_nat, inv_depth_nat, device=device
        )
        align_meta = {
            "ok": H_bg is not None,
            "reason": "aligned" if H_bg is not None else "H_bg_best_failed",
            "init_source": "legacy_direct_native_klt",
            "n_detected_nat": None,
            "n_tracked_nat": None,
            "n_bg_candidates": int(n_inl) if H_bg is None else None,
            "n_bg_inliers": int(n_inl) if H_bg is not None else 0,
            "bg_cov16": None,
            "bg_cells16": None,
            "bg_reproj_err_med_px": None if (H_bg is None or not math.isfinite(reproj_err)) else round(float(reproj_err), 3),
            "H_bg": H_bg,
            "H_bg_decomp": decompose_homography_and_far_similarity(H_bg) if H_bg is not None else None,
            "fg_res_vec_nat_px": None,
            "fg_res_mag_nat_px": None,
        }
    else:
        align_meta = align_pair_native_coarse_to_fine(
            ref_gray_nat=ref_gray_nat,
            other_gray_nat=best_gray_nat,
            inv_depth_ref_nat=inv_depth_nat,
            cfg=cfg,
            device=device,
            init_H_640=init_H_640,
            dec_wh=dec_wh,
            use_layered_bg=use_layered,
        )

    H_bg_best = align_meta["H_bg"]
    nf_vec = best_row.get("nf_vec_px", [0.0, 0.0])
    nf_nat = (float(nf_vec[0]) * scale_x, float(nf_vec[1]) * scale_y)

    strip_res = measure_strip_with_H(
        ref_rgb=ref_nat,
        best_rgb=best_nat,
        inv_depth_ref=inv_depth_nat,
        H_bg_best=H_bg_best,
        nf_vec_native_px=nf_nat,
        cfg=cfg,
        device=device,
    )

    # Static geometry qualification (using exact original AG-02/AG-02B frozen thresholds)
    geom_summary = {
        "decoded_ok": True,
        "n_valid_geometry_frames": int(n_valid_geometry_frames),
        "best_n_tracks": best_row.get("n_tracks", 0),
        "best_spatial_coverage_16": best_row.get("spatial_coverage_16", 0.0),
        "best_static_h_p90_px": best_row.get("static_h_err_p90_px", 0.0),
        "best_gric_diff": best_row.get("gric_diff", -999.0),
        "best_nf_pct_axis": best_row.get("nf_pct_axis", 0.0),
        "best_depth_rho": best_row.get("depth_spearman_rho", 0.0),
        "best_loo_ratio": best_row.get("loo_ratio", 0.0),
        "cross_frame_dir_consistency": float(dir_cons),
        "best_dynamic_outlier_ratio": best_row.get("dynamic_outlier_ratio", 1.0),
        "best_parallax_cells_16": best_row.get("parallax_cells_16", 0),
        "best_zoom_scale_dev": best_row.get("zoom_scale_dev", 0.0),
    }
    static_status, static_reasons = classify_sample(geom_summary, cfg)

    reproj_val = align_meta.get("bg_reproj_err_med_px")
    width_err = round(float(math.hypot(float(reproj_val if reproj_val is not None else 9.9), 1.0)), 3) if H_bg_best is not None else None

    masks_dir.mkdir(parents=True, exist_ok=True)
    mask_path = masks_dir / f"{sid}_{variant_name}_frozen.npz"
    np.savez_compressed(
        mask_path,
        ref_rgb=ref_nat,
        warped_best_rgb=strip_res["warped_best_rgb"] if strip_res["warped_best_rgb"] is not None else np.zeros_like(ref_nat),
        inv_depth_ref=inv_depth_nat.astype(np.float32),
        frozen_strip_mask=strip_res["frozen_strip_mask"],
        frozen_bg_ref_mask=strip_res["frozen_bg_ref_mask"],
        boundary_vis_pts=strip_res["boundary_vis_pts"],
    )

    return {
        "id": sid,
        "variant": variant_name,
        "ref_idx": int(ref_idx),
        "ref_ts_s": round(float(ref_ts), 4),
        "best_idx": int(best_idx),
        "best_ts_s": float(best_row.get("ts_s", 0.0)),
        "best_dt_s": float(best_row.get("dt_s", 0.0)),
        "n_tracks_640": int(best_row.get("n_tracks", 0)),
        "cov16_640": float(best_row.get("spatial_coverage_16", 0.0)),
        "flow_med_640": float(best_row.get("flow_med_px", 0.0)),
        "h_p90_640": float(best_row.get("static_h_err_p90_px", 0.0)),
        "gric_diff": float(best_row.get("gric_diff", -999.0)),
        "nf_mag_640_px": float(best_row.get("nf_mag_px", 0.0)),
        "nf_pct_axis": float(best_row.get("nf_pct_axis", 0.0)),
        "depth_rho": float(best_row.get("depth_spearman_rho", 0.0)),
        "dir_cons": round(float(dir_cons), 4),
        "dyn_outlier": float(best_row.get("dynamic_outlier_ratio", 1.0)),
        "zoom_scale_dev": float(best_row.get("zoom_scale_dev", 0.0)),
        "chain_drift_med_px": best_row.get("chain_drift_med_px"),
        "static_geom_status": static_status,
        "static_geom_reasons": static_reasons,
        "bg_align_ok": bool(align_meta["ok"]),
        "bg_align_reason": align_meta["reason"],
        "bg_align_init_source": align_meta["init_source"],
        "bg_inliers": int(align_meta["n_bg_inliers"]),
        "bg_cov16": align_meta["bg_cov16"],
        "bg_reproj_err_med_px": reproj_val,
        "H_bg_decomp": align_meta["H_bg_decomp"],
        "fg_res_mag_nat_px": align_meta["fg_res_mag_nat_px"],
        "stage1_strip_ok": bool(strip_res["stage1_strip_ok"]),
        "stage1_strip_reason": strip_res["stage1_reason"],
        "strip_n_valid_normals": int(strip_res["n_valid_normals"]),
        "strip_width_median_px": float(strip_res["width_median_px"]),
        "strip_width_p25_px": float(strip_res["width_p25_px"]),
        "strip_width_p75_px": float(strip_res["width_p75_px"]),
        "strip_width_p90_px": float(strip_res["width_p90_px"]),
        "strip_width_err_est_px": width_err,
        "strip_local_bg_mad_med": float(strip_res["local_bg_mad_med"]),
        "strip_unique_area_px": int(strip_res["unique_area_px"]),
        "strip_unique_area_pct": float(strip_res["unique_area_pct"]),
        "frozen_roi_xyxy": strip_res["frozen_roi_xyxy"],
        "drop_breakdown": strip_res["drop_breakdown"],
        "frozen_mask_file": f"outputs/stage1_masks/{sid}_{variant_name}_frozen.npz",
        "H_bg_best_list": H_bg_best.tolist() if H_bg_best is not None else None,
        "nf_nat_px": [round(nf_nat[0], 2), round(nf_nat[1], 2)],
    }


def run_stage1_all(
    data_dir: Path,
    split_path: Path,
    base_s1_path: Path,
    cfg: dict[str, Any],
    out_root: Path,
    device: torch.device,
    depth_cue: LocalDepthCue,
    target_ids: list[str] | None = None,
    perturb_verify_callback: Callable[[np.ndarray, list[int]], np.ndarray] | None = None,
    save_artifacts: bool = True,
) -> dict[str, Any]:
    """Run Stage 1 across target samples strictly using selection_indices."""
    manifest = {r["id"]: r for r in json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))["samples"]}
    splits_full = json.loads(split_path.read_text(encoding="utf-8"))["splits"]
    base_s1 = json.loads(base_s1_path.read_text(encoding="utf-8"))["samples"]

    ids = target_ids if target_ids is not None else list(cfg["target_ids"])
    tmp_dir = out_root / "_tmp"
    masks_dir = out_root / "outputs" / "stage1_masks"
    pf_dir = out_root / "outputs" / "per_frame"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    if save_artifacts:
        pf_dir.mkdir(parents=True, exist_ok=True)

    results: dict[str, Any] = {}

    for sid in ids:
        t0 = time.perf_counter()
        rec = manifest[sid]
        sp = splits_full[sid]
        base = base_s1[sid]
        img_path = data_dir / rec["file"]

        # Verify SHA-256 against manifest
        actual_hash = sha256_file(img_path)
        assert actual_hash == rec["sha256"], f"SHA-256 mismatch for {sid}"

        sel_indices = [int(i) for i in sp["selection_indices"]]
        ver_indices = [int(i) for i in sp["verify_indices"]]
        grd_indices = [int(i) for i in sp["guard_indices"]]
        assert len(set(sel_indices) & set(ver_indices)) == 0, f"{sid}: selection & verify overlap!"
        assert len(set(sel_indices) & set(grd_indices)) == 0, f"{sid}: selection & guard overlap!"

        decoded, err = decode_live_video(img_path, tmp_dir=tmp_dir, max_long_edge=int(cfg["decode_max_long_edge"]))
        assert decoded is not None, f"Decode failed for {sid}: {err}"

        frames_full = decoded.frames_rgb
        ts_full = decoded.timestamps_s
        if perturb_verify_callback is not None:
            frames_full = perturb_verify_callback(frames_full.copy(), ver_indices)

        # HARD ISOLATION: slice ONLY selection_indices and drop all verify/guard pixels immediately
        ts_map = {i: float(ts_full[i]) for i in sel_indices}
        gray_map = {i: _gray(frames_full[i]) for i in sel_indices}
        rgb_map = {i: frames_full[i] for i in sel_indices}
        del frames_full

        ref_idx = int(base["ref_idx"])
        base_best_idx = int(base["best_idx"])
        assert ref_idx in sel_indices and base_best_idx in sel_indices
        assert ref_idx not in ver_indices and base_best_idx not in ver_indices

        ref_rgb_640 = rgb_map[ref_idx]
        ref_gray_640 = gray_map[ref_idx]
        ref_ts = ts_map[ref_idx]
        h640, w640 = ref_gray_640.shape
        ref_sharp = compute_sharpness_laplacian(ref_gray_640)
        inv_depth_640 = depth_cue.predict_inv_depth(ref_rgb_640)

        pts_ref_640 = detect_grid_features(
            ref_gray_640,
            grid_rows=int(cfg["grid_rows"]),
            grid_cols=int(cfg["grid_cols"]),
            max_per_cell=int(cfg["max_pts_per_cell"]),
            min_response=float(cfg["min_corner_response"]),
            device=device,
        )

        # Find contiguous selection block containing ref_idx (strictly NO bridging across holdout/guard!)
        block, end_breaks = find_contiguous_selection_block(
            sel_indices, ts_map, ref_idx, max_step_dt_s=float(cfg["chain_max_step_dt_s"])
        )

        # ---- Method A: Direct 640p tracking across sampled selection frames (legacy baseline) ----
        cand_sel = [i for i in sel_indices if i != ref_idx]
        if len(cand_sel) > int(cfg["sample_target_frames"]):
            pos = np.linspace(0, len(cand_sel) - 1, int(cfg["sample_target_frames"]))
            eval_a = sorted({cand_sel[int(round(p))] for p in pos})
        else:
            eval_a = cand_sel
        if base_best_idx not in eval_a:
            eval_a = sorted(set(eval_a) | {base_best_idx})

        pf_a: list[dict[str, Any]] = []
        tr_a_map: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        for k in eval_a:
            dt_s = ts_map[k] - ref_ts
            if abs(dt_s) < float(cfg["min_frame_gap_s"]) and k != base_best_idx:
                continue
            sr = compute_sharpness_laplacian(gray_map[k]) / max(ref_sharp, 1e-6)
            if sr < float(cfg["min_sharpness_ratio_vs_ref"]) and k != base_best_idx:
                pf_a.append({"frame_idx": k, "ts_s": round(ts_map[k], 4), "dt_s": round(dt_s, 4), "sharpness_ratio": round(sr, 3), "valid": False, "skip_reason": "blur"})
                continue
            tr = track_bidirectional(
                ref_gray_640, gray_map[k], pts_ref_640,
                levels=int(cfg["klt_levels"]), win_radius=int(cfg["klt_win_radius"]),
                iters_per_level=int(cfg["klt_iters"]), max_fb_err_px=float(cfg["max_fb_err_px"]),
                min_zncc=float(cfg["min_zncc"]), device=device,
            )
            tr_a_map[k] = (tr["pts0"], tr["pts1"])
            row, _ = _summarize_geometry_row(k, ts_map[k], dt_s, sr, tr["pts0"], tr["pts1"], w640, h640, inv_depth_640, cfg)
            pf_a.append(row)

        valid_a = [r for r in pf_a if r.get("valid") and r.get("n_tracks", 0) >= int(cfg["min_valid_tracks"])]
        dir_cons_a, _ = compute_cross_frame_direction_consistency(valid_a, min_nf_px=1.0)
        row_a_same = next((r for r in pf_a if r["frame_idx"] == base_best_idx), {"frame_idx": base_best_idx, "ts_s": round(ts_map[base_best_idx], 4), "dt_s": round(ts_map[base_best_idx] - ref_ts, 4)})

        # ---- Method B: Adjacent-frame bidir chaining + keyframe refinement within contiguous block ----
        chain_res = build_adjacent_chain_in_block(
            gray_map=gray_map, ts_map=ts_map, ref_idx=ref_idx,
            block_indices=block, pts_ref=pts_ref_640, cfg=cfg, device=device,
        )
        t_by_idx = chain_res["tracks_by_idx"]
        all_breaks = end_breaks + chain_res["chain_breaks"]

        pf_b: list[dict[str, Any]] = []
        H_b_640_map: dict[int, np.ndarray | None] = {}
        H_c_640_map: dict[int, np.ndarray | None] = {}
        for k in sorted(t_by_idx.keys()):
            dt_s = ts_map[k] - ref_ts
            sr = compute_sharpness_laplacian(gray_map[k]) / max(ref_sharp, 1e-6)
            ck = t_by_idx[k]
            extra = {
                "chain_ok": ck["chain_ok"],
                "chain_mode": ck.get("mode", "failed"),
                "n_alive_chain": ck["n_alive_chain"],
                "n_lost_step": ck["n_lost_step"],
                "n_refined": ck["n_refined"],
                "chain_drift_med_px": ck["chain_drift_med_px"],
            }
            if not ck["chain_ok"]:
                pf_b.append({"frame_idx": k, "ts_s": round(ts_map[k], 4), "dt_s": round(dt_s, 4), "sharpness_ratio": round(sr, 3), "valid": False, **extra})
                continue
            row_b, _ = _summarize_geometry_row(k, ts_map[k], dt_s, sr, ck["pts0"], ck["pts1"], w640, h640, inv_depth_640, cfg, extra=extra)
            pf_b.append(row_b)
            H_b_640_map[k] = _build_bg_H_640_from_tracks(ck["pts0"], ck["pts1"], w640, h640, inv_depth_640, use_layered=False)
            H_c_640_map[k] = _build_bg_H_640_from_tracks(ck["pts0"], ck["pts1"], w640, h640, inv_depth_640, bg_q=float(cfg["layered_bg_depth_quantile"]), use_layered=True)

        valid_b = [
            r for r in pf_b
            if r.get("valid") and abs(r["dt_s"]) >= float(cfg["min_frame_gap_s"]) and r.get("n_tracks", 0) >= int(cfg["min_valid_tracks"])
        ]
        dir_cons_b, _ = compute_cross_frame_direction_consistency(valid_b, min_nf_px=1.0)

        # Auto-select best frame inside contiguous block for Method B/C (sharpness >= 0.55 & depth-corr parallax score)
        sharp_valid_b = [r for r in valid_b if r.get("sharpness_ratio", 0.0) >= float(cfg["min_sharpness_ratio_vs_ref"])]
        pool_bc = sharp_valid_b if sharp_valid_b else valid_b
        auto_best_row = max(
            pool_bc,
            key=lambda r: (
                max(0.0, r["depth_spearman_rho"]) * r["nf_pct_axis"] * r["loo_ratio"] * (1.0 - r["dynamic_outlier_ratio"]),
                r["nf_pct_axis"],
            ),
        ) if pool_bc else None
        auto_best_idx = int(auto_best_row["frame_idx"]) if auto_best_row is not None else None

        # Decode ONLY required native frames (strictly inside selection_indices!)
        nat_needed = sorted({ref_idx, base_best_idx} | ({auto_best_idx} if auto_best_idx is not None else set()))
        assert all(i in sel_indices and i not in ver_indices for i in nat_needed)
        nat_map = decode_selected_native_frames(img_path, nat_needed, tmp_dir=tmp_dir)
        ref_nat = nat_map[ref_idx]
        hn, wn = ref_nat.shape[:2]
        inv_depth_nat = F.interpolate(
            torch.from_numpy(inv_depth_640).unsqueeze(0).unsqueeze(0),
            size=(hn, wn), mode="bilinear", align_corners=False,
        ).squeeze().numpy()

        variants: dict[str, Any] = {}

        # 1) A_same: Legacy direct baseline on exact baseline pair (ref, base_best_idx)
        variants["A_same"] = _evaluate_method_variant_stage1(
            sid, "A_same", False, ref_idx, base_best_idx, ref_ts, row_a_same, dir_cons_a, len(valid_a),
            ref_nat, nat_map[base_best_idx], inv_depth_nat, (w640, h640), None, cfg, device, masks_dir,
            legacy_direct_native=True,
        )

        # 2) B_same & C_same: ONLY if base_best_idx is inside ref's contiguous block (NO bridging!)
        base_in_block = base_best_idx in t_by_idx and t_by_idx[base_best_idx].get("chain_ok", False)
        if base_in_block:
            row_b_same = next(r for r in pf_b if r["frame_idx"] == base_best_idx)
            variants["B_same"] = _evaluate_method_variant_stage1(
                sid, "B_same", False, ref_idx, base_best_idx, ref_ts, row_b_same, dir_cons_b, len(valid_b),
                ref_nat, nat_map[base_best_idx], inv_depth_nat, (w640, h640), H_b_640_map.get(base_best_idx),
                cfg, device, masks_dir, legacy_direct_native=False,
            )
            variants["C_same"] = _evaluate_method_variant_stage1(
                sid, "C_same", True, ref_idx, base_best_idx, ref_ts, row_b_same, dir_cons_b, len(valid_b),
                ref_nat, nat_map[base_best_idx], inv_depth_nat, (w640, h640), H_c_640_map.get(base_best_idx),
                cfg, device, masks_dir, legacy_direct_native=False,
            )
        else:
            break_msg = "chain_broken_by_holdout_gap" if base_best_idx not in block else "chain_track_collapsed"
            for vname in ("B_same", "C_same"):
                variants[vname] = {
                    "id": sid, "variant": vname, "ref_idx": ref_idx, "ref_ts_s": round(ref_ts, 4),
                    "best_idx": base_best_idx, "best_ts_s": round(ts_map[base_best_idx], 4),
                    "best_dt_s": round(ts_map[base_best_idx] - ref_ts, 4),
                    "static_geom_status": "chain_broken", "static_geom_reasons": [break_msg],
                    "bg_align_ok": False, "bg_align_reason": break_msg, "bg_inliers": 0,
                    "stage1_strip_ok": False, "stage1_strip_reason": break_msg,
                    "strip_n_valid_normals": 0, "strip_width_median_px": 0.0,
                    "strip_unique_area_px": 0, "strip_unique_area_pct": 0.0,
                    "frozen_mask_file": "",
                }

        # 3) C_auto: Method C on best auto-selected frame strictly inside contiguous block
        if auto_best_idx is not None and auto_best_row is not None:
            variants["C_auto"] = _evaluate_method_variant_stage1(
                sid, "C_auto", True, ref_idx, auto_best_idx, ref_ts, auto_best_row, dir_cons_b, len(valid_b),
                ref_nat, nat_map[auto_best_idx], inv_depth_nat, (w640, h640), H_c_640_map.get(auto_best_idx),
                cfg, device, masks_dir, legacy_direct_native=False,
            )
        else:
            variants["C_auto"] = {
                "id": sid, "variant": "C_auto", "ref_idx": ref_idx, "ref_ts_s": round(ref_ts, 4),
                "best_idx": None, "static_geom_status": "not_suitable",
                "bg_align_ok": False, "bg_align_reason": "no_valid_chained_frame", "bg_inliers": 0,
                "stage1_strip_ok": False, "stage1_strip_reason": "no_valid_chained_frame",
                "strip_n_valid_normals": 0, "strip_width_median_px": 0.0,
                "strip_unique_area_px": 0, "strip_unique_area_pct": 0.0,
                "frozen_mask_file": "",
            }

        if save_artifacts:
            (pf_dir / f"{sid}_per_frame.json").write_text(
                json.dumps({
                    "id": sid,
                    "ref_idx": ref_idx,
                    "base_best_idx": base_best_idx,
                    "auto_best_idx": auto_best_idx,
                    "contiguous_ref_block": [block[0], block[-1]] if block else [],
                    "chain_breaks": all_breaks,
                    "baseline_bins_method_b": _bin_baselines(valid_b),
                    "method_a_direct": pf_a,
                    "method_b_chained": pf_b,
                }, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

        results[sid] = {
            "id": sid,
            "ref_idx": ref_idx,
            "base_best_idx": base_best_idx,
            "auto_best_idx": auto_best_idx,
            "contiguous_ref_block": [block[0], block[-1], len(block)] if block else [],
            "chain_breaks": all_breaks,
            "n_valid_a": len(valid_a),
            "n_valid_b": len(valid_b),
            "dir_cons_a": round(float(dir_cons_a), 4),
            "dir_cons_b": round(float(dir_cons_b), 4),
            "baseline_bins_b": _bin_baselines(valid_b),
            "variants": variants,
            "elapsed_s": round(time.perf_counter() - t0, 2),
        }
        print(
            f"  [S1] {sid}: block={block[0]}..{block[-1]} valid(A/B)={len(valid_a)}/{len(valid_b)} | "
            f"A_same(inl={variants['A_same']['bg_inliers']},norm={variants['A_same']['strip_n_valid_normals']}) | "
            f"B_same(inl={variants['B_same']['bg_inliers']},norm={variants['B_same']['strip_n_valid_normals']}) | "
            f"C_same(inl={variants['C_same']['bg_inliers']},norm={variants['C_same']['strip_n_valid_normals']}) | "
            f"C_auto(best={auto_best_idx},inl={variants['C_auto']['bg_inliers']},norm={variants['C_auto']['strip_n_valid_normals']})"
        )

    # Clean temp scratch files
    for p in tmp_dir.glob("*"):
        try:
            p.unlink()
        except Exception:
            pass
    try:
        tmp_dir.rmdir()
    except Exception:
        pass
    return results


def run_stage2_all(
    data_dir: Path,
    split_path: Path,
    stage1_path: Path,
    cfg: dict[str, Any],
    out_root: Path,
    device: torch.device,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Stage 2: reload frozen Stage 1 outputs and evaluate ALL verify_indices for every variant."""
    manifest = {r["id"]: r for r in json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))["samples"]}
    splits_full = json.loads(split_path.read_text(encoding="utf-8"))["splits"]
    s1_all = json.loads(stage1_path.read_text(encoding="utf-8"))["samples"]

    tmp_dir = out_root / "_tmp_s2"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = out_root / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    stage2_out: dict[str, Any] = {}
    csv_rows: list[dict[str, Any]] = []
    sens_rows: list[dict[str, Any]] = []

    for sid, s1_rec in s1_all.items():
        rec = manifest[sid]
        sp = splits_full[sid]
        img_path = data_dir / rec["file"]
        verify_indices = [int(i) for i in sp["verify_indices"]]
        verify_ts = [float(t) for t in sp["verify_timestamps_s"]]
        sel_set = set(int(i) for i in sp["selection_indices"])
        assert len(set(verify_indices) & sel_set) == 0

        ver_nat_map = decode_selected_native_frames(img_path, verify_indices, tmp_dir=tmp_dir)
        stage2_out[sid] = {}

        # Cache loaded A_same and C_same masks for side-by-side figure
        side_cache: dict[str, Any] = {}

        for vname, v1 in s1_rec["variants"].items():
            mask_rel = v1.get("frozen_mask_file", "")
            mask_path = out_root / mask_rel if mask_rel else None

            if not mask_path or not mask_path.exists():
                s2_res = {
                    "id": sid, "variant": vname,
                    "bg_texture_repro_status": "insufficient_evidence",
                    "fusion_eligible": False,
                    "fusion_reject_reason": v1.get("bg_align_reason", "no_frozen_mask"),
                    "n_verify_total": len(verify_indices),
                    "n_verify_same_side": 0, "n_verify_align_ok": 0,
                    "n_verify_pass_all": 0, "n_verify_fail_all": len(verify_indices),
                    "n_verify_pass_same_side": 0, "n_verify_fail_same_side": 0,
                    "same_side_med_bg_mad": None, "same_side_med_strip_zncc": None, "same_side_med_strip_mad": None,
                    "per_verify_frame": [],
                }
                stage2_out[sid][vname] = s2_res
                csv_rows.append(_merge_csv_row(sid, vname, v1, s2_res))
                continue

            npz = np.load(mask_path)
            ref_rgb = npz["ref_rgb"]
            warped_best = npz["warped_best_rgb"] if v1.get("bg_align_ok") else None
            inv_depth_ref = npz["inv_depth_ref"].astype(np.float32)
            strip_mask = npz["frozen_strip_mask"].astype(bool)
            bg_ref_mask = npz["frozen_bg_ref_mask"].astype(bool)
            b_vis = npz["boundary_vis_pts"]

            if vname in ("A_same", "C_same"):
                side_cache[vname] = (ref_rgb, warped_best, strip_mask, v1)

            ref_ts = float(v1["ref_ts_s"])
            best_dt = float(v1.get("best_dt_s", 0.0))
            side_sign = 1 if best_dt >= 0 else -1
            is_legacy_a = vname == "A_same"
            use_layered = vname in ("C_same", "C_auto")

            per_v: list[dict[str, Any]] = []
            rep_ver_rgb = None
            rep_ver_info = None
            rep_pri = (-1, -1e9)

            ref_gray = _gray(ref_rgb)
            for vp, vi in enumerate(verify_indices):
                vt = verify_ts[vp] if vp < len(verify_ts) else 0.0
                vdt = round(vt - ref_ts, 4)
                vside = "same_side" if (vdt * side_sign > 0) else "opp_side"
                if vi not in ver_nat_map:
                    per_v.append({"frame_idx": vi, "ts_s": round(vt, 4), "dt_s": vdt, "side": vside, "align_ok": False, "frame_pass": False, "fail_reason": "native_decode_failed"})
                    continue
                if not v1.get("stage1_strip_ok", False) or warped_best is None:
                    per_v.append({"frame_idx": vi, "ts_s": round(vt, 4), "dt_s": vdt, "side": vside, "align_ok": False, "frame_pass": False, "fail_reason": f"stage1_rejected:{v1.get('stage1_strip_reason')}"})
                    continue

                ver_rgb = ver_nat_map[vi]
                ver_gray = _gray(ver_rgb)
                if is_legacy_a:
                    Hv, n_iv, err_v = _fit_background_homography(ref_gray, ver_gray, inv_depth_ref, device=device)
                    re_v = None if (Hv is None or not math.isfinite(err_v)) else float(err_v)
                    al_src = "legacy_direct_native"
                else:
                    al_v = align_pair_native_coarse_to_fine(
                        ref_gray_nat=ref_gray, other_gray_nat=ver_gray, inv_depth_ref_nat=inv_depth_ref,
                        cfg=cfg, device=device, init_H_640=None, dec_wh=None, use_layered_bg=use_layered,
                    )
                    Hv = al_v["H_bg"]
                    n_iv = int(al_v["n_bg_inliers"])
                    re_v = al_v["bg_reproj_err_med_px"]
                    al_src = al_v["init_source"]

                rv, wv = eval_holdout_with_H(
                    ref_rgb=ref_rgb, warped_best_rgb=warped_best, verify_rgb=ver_rgb,
                    H_bg_v=Hv, reproj_err_v=re_v, n_inliers_v=n_iv,
                    frozen_strip_mask=strip_mask, frozen_bg_ref_mask=bg_ref_mask,
                    cfg=cfg, device=device,
                )
                row_v = {"frame_idx": vi, "ts_s": round(vt, 4), "dt_s": vdt, "side": vside, "align_source": al_src, **rv}
                per_v.append(row_v)

                pri = (1 if vside == "same_side" else 0, -abs(vdt - best_dt))
                if wv is not None and pri > rep_pri:
                    rep_pri = pri
                    rep_ver_rgb = wv
                    rep_ver_info = row_v

            same_list = [r for r in per_v if r["side"] == "same_side"]
            n_tot = len(per_v)
            n_same = len(same_list)
            n_al_ok = sum(1 for r in per_v if r.get("align_ok"))
            n_same_al_ok = sum(1 for r in same_list if r.get("align_ok"))
            n_p_all = sum(1 for r in per_v if r.get("frame_pass"))
            n_p_same = sum(1 for r in same_list if r.get("frame_pass"))

            zn_s = [r["strip_zncc"] for r in same_list if r.get("strip_zncc") is not None]
            md_s = [r["strip_mad"] for r in same_list if r.get("strip_mad") is not None]
            bg_s = [r["bg_ref_mad"] for r in same_list if r.get("bg_ref_mad") is not None]
            med_zn = round(float(np.median(zn_s)), 3) if zn_s else None
            med_md = round(float(np.median(md_s)), 2) if md_s else None
            med_bg = round(float(np.median(bg_s)), 2) if bg_s else None

            w_med = float(v1.get("strip_width_median_px", 0.0))
            w_err = float(v1.get("strip_width_err_est_px") or 99.0)
            min_pr = float(cfg.get("strip_verify_min_pass_rate", 0.50))

            if not v1.get("stage1_strip_ok", False):
                repro_status = "rejected_stage1_strip"
            elif n_same == 0 or n_same_al_ok == 0:
                repro_status = "insufficient_evidence"
            elif (n_p_same / float(n_same)) >= min_pr and n_p_same >= 1:
                repro_status = "reproduced_above_error" if w_med > w_err else "reproduced_sub_error"
            else:
                repro_status = "rejected_holdout_failed"

            # Explicit orthogonal fusion eligibility check (Codex AG-02B review requirement!)
            reasons_no: list[str] = []
            if v1.get("static_geom_status") != "candidate":
                reasons_no.append(f"static_geom={v1.get('static_geom_status')}")
            if not v1.get("stage1_strip_ok"):
                reasons_no.append(f"stage1_strip={v1.get('stage1_strip_reason')}")
            if repro_status != "reproduced_above_error":
                reasons_no.append(f"bg_repro={repro_status}")
            fusion_ok = len(reasons_no) == 0

            s2_res = {
                "id": sid,
                "variant": vname,
                "bg_texture_repro_status": repro_status,
                "fusion_eligible": bool(fusion_ok),
                "fusion_reject_reason": "" if fusion_ok else "; ".join(reasons_no),
                "n_verify_total": n_tot,
                "n_verify_same_side": n_same,
                "n_verify_align_ok": n_al_ok,
                "n_verify_pass_all": n_p_all,
                "n_verify_fail_all": n_tot - n_p_all,
                "n_verify_pass_same_side": n_p_same,
                "n_verify_fail_same_side": n_same - n_p_same,
                "same_side_med_bg_mad": med_bg,
                "same_side_med_strip_zncc": med_zn,
                "same_side_med_strip_mad": med_md,
                "per_verify_frame": per_v,
            }
            stage2_out[sid][vname] = s2_res
            csv_rows.append(_merge_csv_row(sid, vname, v1, s2_res))
            print(
                f"  [S2] {sid} {vname:<6}: repro={repro_status:<22} "
                f"all={n_p_all}/{n_tot} same={n_p_same}/{n_same} "
                f"med_zncc={med_zn} fusion={fusion_ok}"
            )

            # Save representative evidence figures for A_same, C_same, C_auto
            if vname in ("A_same", "C_same", "C_auto"):
                merged = {**v1, **s2_res}
                save_method_comparison_figure(
                    fig_dir / f"{sid}_{vname}_{repro_status}.png",
                    sid, vname, ref_rgb, warped_best, strip_mask, b_vis,
                    rep_ver_rgb, rep_ver_info, merged,
                )

            # Separate sensitivity analysis ONLY on C_auto (Stage 1 normal count sensitivity, primary unchanged!)
            if vname == "C_auto" and v1.get("H_bg_best_list") is not None and v1.get("best_idx") is not None:
                best_nat_sens = decode_selected_native_frames(img_path, [int(v1["best_idx"])], tmp_dir=tmp_dir).get(int(v1["best_idx"]))
                if best_nat_sens is not None:
                    H_bg_arr = np.array(v1["H_bg_best_list"], dtype=np.float64)
                    nf_nat_t = (float(v1["nf_nat_px"][0]), float(v1["nf_nat_px"][1]))
                    for mad_th in cfg["sensitivity_local_bg_mad_values"]:
                        for rev_th in cfg["sensitivity_reveal_diff_values"]:
                            sr_s = measure_strip_with_H(
                                ref_rgb=ref_rgb, best_rgb=best_nat_sens, inv_depth_ref=inv_depth_ref,
                                H_bg_best=H_bg_arr, nf_vec_native_px=nf_nat_t, cfg=cfg, device=device,
                                override_local_bg_mad=float(mad_th), override_reveal_diff=float(rev_th),
                                override_min_normals=25,
                            )
                            sens_rows.append({
                                "id": sid,
                                "variant": "C_auto",
                                "local_bg_mad_max": float(mad_th),
                                "reveal_diff_min": float(rev_th),
                                "n_valid_normals": int(sr_s["n_valid_normals"]),
                                "width_median_px": float(sr_s["width_median_px"]),
                                "unique_area_px": int(sr_s["unique_area_px"]),
                                "passes_25_normals": int(sr_s["n_valid_normals"]) >= 25,
                            })

        if "A_same" in side_cache and "C_same" in side_cache:
            r_a, wb_a, sm_a, i_a = side_cache["A_same"]
            _, wb_c, sm_c, i_c = side_cache["C_same"]
            save_ab_side_by_side_figure(
                fig_dir / f"{sid}_compare_A_vs_C_same_pair.png",
                sid, r_a, wb_a, wb_c, sm_a, sm_c, i_a, i_c,
            )

    for p in tmp_dir.glob("*"):
        try:
            p.unlink()
        except Exception:
            pass
    try:
        tmp_dir.rmdir()
    except Exception:
        pass
    return stage2_out, csv_rows, sens_rows


def _merge_csv_row(sid: str, vname: str, v1: dict[str, Any], s2: dict[str, Any]) -> dict[str, Any]:
    dec = v1.get("H_bg_decomp") or {}
    return {
        "id": sid,
        "variant": vname,
        "ref_idx": v1.get("ref_idx"),
        "ref_ts_s": v1.get("ref_ts_s"),
        "best_idx": v1.get("best_idx"),
        "best_ts_s": v1.get("best_ts_s"),
        "best_dt_s": v1.get("best_dt_s"),
        "n_tracks_640": v1.get("n_tracks_640", ""),
        "cov16_640": v1.get("cov16_640", ""),
        "flow_med_640": v1.get("flow_med_640", ""),
        "h_p90_640": v1.get("h_p90_640", ""),
        "gric_diff": v1.get("gric_diff", ""),
        "nf_pct_axis": v1.get("nf_pct_axis", ""),
        "depth_rho": v1.get("depth_rho", ""),
        "dir_cons": v1.get("dir_cons", ""),
        "dyn_outlier": v1.get("dyn_outlier", ""),
        "zoom_scale_dev": v1.get("zoom_scale_dev", ""),
        "chain_drift_med_px": v1.get("chain_drift_med_px", ""),
        "static_geom_status": v1.get("static_geom_status", ""),
        "bg_align_ok": v1.get("bg_align_ok", False),
        "bg_inliers": v1.get("bg_inliers", 0),
        "bg_cov16": v1.get("bg_cov16", ""),
        "bg_reproj_err_med_px": v1.get("bg_reproj_err_med_px", ""),
        "bg_rot_deg": dec.get("rot_deg", ""),
        "bg_scale_iso": dec.get("scale_iso", ""),
        "far_sim_err_med_px": dec.get("far_sim_err_med_px", ""),
        "fg_res_mag_nat_px": v1.get("fg_res_mag_nat_px", ""),
        "stage1_strip_ok": v1.get("stage1_strip_ok", False),
        "strip_n_valid_normals": v1.get("strip_n_valid_normals", 0),
        "strip_width_median_px": v1.get("strip_width_median_px", 0.0),
        "strip_width_p25_px": v1.get("strip_width_p25_px", ""),
        "strip_width_p75_px": v1.get("strip_width_p75_px", ""),
        "strip_width_p90_px": v1.get("strip_width_p90_px", ""),
        "strip_width_err_est_px": v1.get("strip_width_err_est_px", ""),
        "strip_unique_area_px": v1.get("strip_unique_area_px", 0),
        "strip_unique_area_pct": v1.get("strip_unique_area_pct", 0.0),
        "bg_texture_repro_status": s2.get("bg_texture_repro_status", ""),
        "fusion_eligible": s2.get("fusion_eligible", False),
        "fusion_reject_reason": s2.get("fusion_reject_reason", ""),
        "n_verify_total": s2.get("n_verify_total", 0),
        "n_verify_same_side": s2.get("n_verify_same_side", 0),
        "n_verify_align_ok": s2.get("n_verify_align_ok", 0),
        "n_verify_pass_all": s2.get("n_verify_pass_all", 0),
        "n_verify_fail_all": s2.get("n_verify_fail_all", 0),
        "n_verify_pass_same_side": s2.get("n_verify_pass_same_side", 0),
        "n_verify_fail_same_side": s2.get("n_verify_fail_same_side", 0),
        "same_side_med_bg_mad": s2.get("same_side_med_bg_mad", ""),
        "same_side_med_strip_zncc": s2.get("same_side_med_strip_zncc", ""),
        "same_side_med_strip_mad": s2.get("same_side_med_strip_mad", ""),
    }


def run_all(data_dir: Path, config_path: Path, out_root: Path) -> None:
    t_start = time.perf_counter()
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    split_src = data_dir / "check" / "outputs" / "frozen_split_manifest.json"
    base_s1_src = data_dir / "check" / "outputs" / "stage1_selection_frozen.json"

    out_dir = out_root / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Copy subset of frozen split (only the 5 target samples) to AG02C/outputs/frozen_split_5.json
    full_sp = json.loads(split_src.read_text(encoding="utf-8"))
    sp5 = {
        "source_split_rel": "ML-SHARP/test-library/live-20261219-1234/check/outputs/frozen_split_manifest.json",
        "source_split_sha256": _sha256_file(split_src),
        "config_sha256": _sha256_file(config_path),
        "known_sample_recheck_note": "Known-sample re-check: baseline outputs in check/ were previously inspected before AG-02C. Frame-level holdout isolation is strictly enforced (zero bridging across verify/guard frames).",
        "splits": {sid: full_sp["splits"][sid] for sid in cfg["target_ids"]},
    }
    split5_path = out_dir / "frozen_split_5.json"
    split5_path.write_text(json.dumps(sp5, indent=2, ensure_ascii=False), encoding="utf-8")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    depth_cue = LocalDepthCue(device=device)

    print("[AG-02C Stage 1] Running strict selection-only A/B/C comparison (zero bridging)...")
    s1_res = run_stage1_all(
        data_dir=data_dir, split_path=split5_path, base_s1_path=base_s1_src,
        cfg=cfg, out_root=out_root, device=device, depth_cue=depth_cue,
    )
    s1_path = out_dir / "stage1_abc_frozen.json"
    s1_path.write_text(
        json.dumps({
            "config_version": cfg["config_version"],
            "config_sha256": _sha256_file(config_path),
            "split5_sha256": _sha256_file(split5_path),
            "samples": s1_res,
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"[AG-02C Stage 1] Frozen to {s1_path}")

    print("[AG-02C Stage 2] Evaluating ALL holdout verify frames on frozen Stage 1 masks...")
    s2_res, csv_rows, sens_rows = run_stage2_all(
        data_dir=data_dir, split_path=split5_path, stage1_path=s1_path,
        cfg=cfg, out_root=out_root, device=device,
    )
    s2_path = out_dir / "stage2_abc_results.json"
    s2_path.write_text(
        json.dumps({
            "config_sha256": _sha256_file(config_path),
            "stage1_sha256": _sha256_file(s1_path),
            "samples": s2_res,
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_dir / "sensitivity_c_auto.json").write_text(json.dumps(sens_rows, indent=2, ensure_ascii=False), encoding="utf-8")

    csv_path = out_root / "AG02C_RESULTS.csv"
    if csv_rows:
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
            writer.writeheader()
            writer.writerows(csv_rows)

    elapsed = round(time.perf_counter() - t_start, 2)
    print(f"[AG-02C] Complete in {elapsed}s. CSV written to {csv_path}")
