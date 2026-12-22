"""Stage 2: Independent holdout frame evaluation on FROZEN Stage 1 outputs.

Rules enforced:
  - Reads ONLY the frozen split manifest, frozen Stage 1 JSON, and frozen Stage 1 .npz masks.
  - Evaluates ALL pre-defined verify_indices for each reviewed sample (NO cherry-picking).
  - Separately reports same-side vs opposite-side verify frames AND overall pass/fail counts.
  - Never modifies Stage 1 decisions, masks, or ROIs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import torch

from . import AG02_ROOT  # ensures AG02 is on sys.path
from src.container import decode_selected_native_frames

from .normal_strip import evaluate_holdout_frame_on_frozen_strip


def run_stage2_for_sample(
    sample_rec: dict[str, Any],
    split_rec: dict[str, Any],
    stage1_rec: dict[str, Any],
    raw_dir: Path,
    ag02b_root: Path,
    tmp_dir: Path,
    cfg: dict[str, Any],
    device: torch.device,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run Stage 2 on ALL verify_indices for a single reviewed sample.

    Returns (stage2_summary_dict, vis_payload_dict).
    """
    sid = sample_rec["id"]
    img_path = raw_dir / sample_rec["file"]
    verify_indices = [int(i) for i in split_rec.get("verify_indices", [])]
    verify_ts_list = [float(t) for t in split_rec.get("verify_timestamps_s", [])]
    sel_indices = set(int(i) for i in split_rec.get("selection_indices", []))
    assert len(set(verify_indices) & sel_indices) == 0, f"{sid}: verify/selection overlap in Stage 2!"

    s1_strip = stage1_rec.get("stage1_strip", {})
    if not s1_strip.get("stage1_strip_run", False):
        return {
            "id": sid,
            "reviewed": True,
            "stage2_status": "rejected_no_stage1_strip",
            "n_verify_total": len(verify_indices),
            "n_verify_same_side": 0,
            "n_verify_align_ok": 0,
            "n_verify_pass_all": 0,
            "n_verify_fail_all": len(verify_indices),
            "n_verify_pass_same_side": 0,
            "n_verify_fail_same_side": 0,
            "per_verify_frame": [],
            "reason": "stage1_strip_not_available",
        }, {}

    mask_rel = s1_strip.get("frozen_mask_file", "")
    mask_path = ag02b_root / mask_rel if mask_rel else None
    if not mask_path or not mask_path.exists():
        return {
            "id": sid,
            "reviewed": True,
            "stage2_status": "rejected_no_frozen_mask",
            "n_verify_total": len(verify_indices),
            "n_verify_same_side": 0,
            "n_verify_align_ok": 0,
            "n_verify_pass_all": 0,
            "n_verify_fail_all": len(verify_indices),
            "n_verify_pass_same_side": 0,
            "n_verify_fail_same_side": 0,
            "per_verify_frame": [],
            "reason": s1_strip.get("stage1_reason", "missing_frozen_mask"),
        }, {}

    npz = np.load(mask_path)
    ref_rgb = npz["ref_rgb"]
    warped_best_rgb = npz["warped_best_rgb"]
    inv_depth_ref = npz["inv_depth_ref"].astype(np.float32)
    frozen_strip_mask = npz["frozen_strip_mask"].astype(bool)
    frozen_bg_ref_mask = npz["frozen_bg_ref_mask"].astype(bool)
    boundary_vis_pts = npz["boundary_vis_pts"]

    if not verify_indices:
        return {
            "id": sid,
            "reviewed": True,
            "stage2_status": "insufficient_evidence",
            "n_verify_total": 0,
            "n_verify_same_side": 0,
            "n_verify_align_ok": 0,
            "n_verify_pass_all": 0,
            "n_verify_fail_all": 0,
            "n_verify_pass_same_side": 0,
            "n_verify_fail_same_side": 0,
            "per_verify_frame": [],
            "reason": "no_verify_frames_allocated",
        }, {
            "ref_rgb": ref_rgb,
            "warped_best_rgb": warped_best_rgb,
            "frozen_strip_mask": frozen_strip_mask,
            "boundary_vis_pts": boundary_vis_pts,
            "rep_verify_rgb": None,
            "rep_verify_info": None,
        }

    # Decode ALL verify frames at native resolution (NO cherry-picking!)
    ver_nat_map = decode_selected_native_frames(img_path, verify_indices, tmp_dir=tmp_dir)
    wm_crop_frac = float(stage1_rec.get("watermark_crop_frac", 0.0))
    ref_ts = float(stage1_rec["ref_ts_s"])
    best_dt = float(stage1_rec["best_dt_s"])
    best_side_sign = 1 if best_dt >= 0 else -1

    per_ver_results: list[dict[str, Any]] = []
    rep_verify_rgb: np.ndarray | None = None
    rep_verify_info: dict[str, Any] | None = None
    best_rep_priority = (-1, -1e9)  # deterministic representative frame ONLY for visualization display (nearest same-side)

    for v_pos, v_idx in enumerate(verify_indices):
        v_ts = verify_ts_list[v_pos] if v_pos < len(verify_ts_list) else 0.0
        v_dt = round(v_ts - ref_ts, 4)
        v_side = "same_side" if (v_dt * best_side_sign > 0) else "opp_side"

        if v_idx not in ver_nat_map:
            per_ver_results.append({
                "frame_idx": v_idx,
                "ts_s": round(v_ts, 4),
                "dt_s": v_dt,
                "side": v_side,
                "align_ok": False,
                "frame_pass": False,
                "fail_reason": "native_decode_failed",
            })
            continue

        ver_rgb = ver_nat_map[v_idx]
        if wm_crop_frac > 0.0:
            crop_nat = int(round(ver_rgb.shape[0] * wm_crop_frac))
            if 0 < crop_nat < ver_rgb.shape[0] - 64:
                ver_rgb = ver_rgb[:-crop_nat, :, :]

        # Ensure exact shape match with ref_rgb
        if ver_rgb.shape[:2] != ref_rgb.shape[:2]:
            ver_rgb = ver_rgb[: ref_rgb.shape[0], : ref_rgb.shape[1], :]

        if not s1_strip.get("stage1_strip_ok", False):
            res_v = {
                "align_ok": False,
                "n_bg_inliers": 0,
                "bg_reproj_err_px": None,
                "bg_ref_mad": None,
                "strip_zncc": None,
                "strip_mad": None,
                "strip_vs_ref_mad": None,
                "frame_pass": False,
                "fail_reason": f"stage1_strip_rejected:{s1_strip.get('stage1_reason', '')}",
            }
            warped_v = None
        else:
            res_v, warped_v = evaluate_holdout_frame_on_frozen_strip(
                ref_rgb=ref_rgb,
                warped_best_rgb=warped_best_rgb,
                verify_rgb=ver_rgb,
                inv_depth_ref=inv_depth_ref,
                frozen_strip_mask=frozen_strip_mask,
                frozen_bg_ref_mask=frozen_bg_ref_mask,
                cfg=cfg,
                device=device,
            )

        rec_v = {
            "frame_idx": v_idx,
            "ts_s": round(v_ts, 4),
            "dt_s": v_dt,
            "side": v_side,
            **res_v,
        }
        per_ver_results.append(rec_v)

        # Pick deterministic representative frame for figure display: closest in time to t_best on same_side
        pri = (1 if v_side == "same_side" else 0, -abs(v_dt - best_dt))
        if warped_v is not None and pri > best_rep_priority:
            best_rep_priority = pri
            rep_verify_rgb = warped_v
            rep_verify_info = rec_v

    # Aggregate ALL verify frames (no cherry-picking!)
    n_total = len(per_ver_results)
    same_side_list = [r for r in per_ver_results if r["side"] == "same_side"]
    n_same = len(same_side_list)
    n_align_ok = sum(1 for r in per_ver_results if r.get("align_ok", False))
    n_same_align_ok = sum(1 for r in same_side_list if r.get("align_ok", False))
    n_pass_all = sum(1 for r in per_ver_results if r.get("frame_pass", False))
    n_fail_all = n_total - n_pass_all
    n_pass_same = sum(1 for r in same_side_list if r.get("frame_pass", False))
    n_fail_same = n_same - n_pass_same

    zncc_same = [r["strip_zncc"] for r in same_side_list if r.get("strip_zncc") is not None]
    mad_same = [r["strip_mad"] for r in same_side_list if r.get("strip_mad") is not None]
    bg_same = [r["bg_ref_mad"] for r in same_side_list if r.get("bg_ref_mad") is not None]

    med_zncc_same = round(float(np.median(zncc_same)), 3) if zncc_same else None
    med_mad_same = round(float(np.median(mad_same)), 2) if mad_same else None
    med_bg_same = round(float(np.median(bg_same)), 2) if bg_same else None

    min_pass_rate = float(cfg.get("strip_verify_min_pass_rate", 0.50))
    w_med = float(s1_strip.get("width_median_px", 0.0))
    w_err = float(s1_strip.get("width_err_est_px") or 99.0)

    if not s1_strip.get("stage1_strip_ok", False):
        status = "rejected_stage1_strip"
        reason = s1_strip.get("stage1_reason", "stage1_strip_failed")
    elif n_same == 0 or n_same_align_ok == 0:
        status = "insufficient_evidence"
        reason = f"no_aligned_same_side_verify_frame(n_same={n_same},align_ok={n_same_align_ok})"
    elif (n_pass_same / float(n_same)) >= min_pass_rate and n_pass_same >= 1:
        if w_med <= w_err:
            status = "uncertain_sub_error_width"
            reason = f"verified_texture_but_width_within_error(w_med={w_med}px<=err={w_err}px)"
        else:
            status = "verified_new_bg"
            reason = f"same_side_pass={n_pass_same}/{n_same},med_zncc={med_zncc_same},w_med={w_med}+/-{w_err}px"
    else:
        status = "rejected_holdout_failed"
        reason = f"same_side_pass={n_pass_same}/{n_same},med_zncc={med_zncc_same},med_mad={med_mad_same}"

    return {
        "id": sid,
        "reviewed": True,
        "stage2_status": status,
        "reason": reason,
        "n_verify_total": n_total,
        "n_verify_same_side": n_same,
        "n_verify_align_ok": n_align_ok,
        "n_verify_same_align_ok": n_same_align_ok,
        "n_verify_pass_all": n_pass_all,
        "n_verify_fail_all": n_fail_all,
        "n_verify_pass_same_side": n_pass_same,
        "n_verify_fail_same_side": n_fail_same,
        "same_side_med_bg_mad": med_bg_same,
        "same_side_med_strip_zncc": med_zncc_same,
        "same_side_med_strip_mad": med_mad_same,
        "per_verify_frame": per_ver_results,
    }, {
        "ref_rgb": ref_rgb,
        "warped_best_rgb": warped_best_rgb,
        "frozen_strip_mask": frozen_strip_mask,
        "boundary_vis_pts": boundary_vis_pts,
        "rep_verify_rgb": rep_verify_rgb,
        "rep_verify_info": rep_verify_info,
    }
