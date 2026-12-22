"""End-to-end AG-02E runner (strictly isolated, zero historical exports, no bytecode)."""

from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

AG02E_ROOT = Path(__file__).resolve().parent.parent
if str(AG02E_ROOT) not in sys.path:
    sys.path.insert(0, str(AG02E_ROOT))

from src import C04I_DATA, C04M_DATA, C04N_DATA
from src.holdout_eval import _roi_box_mask, _union_roi_mask, align_holdout_bg_only, score_npz_atlas
from src.isolated_c04m import _erode, build_isolated_c04m_atlas, save_atlas_npz, solve_masked_known_bg_with_donors
from src.metrics import score_prediction_on_mask
from src.protocol import c04m_raw_candidate_indices, load_splits, save_json, sha256_file
from src.score_c04n import run_c04n_score
from src.visualize_e import save_frozen_rois_overview, save_masked_bg_zoom, save_natural_disocc_zoom


def run_all(config_path: Path, out_root: Path) -> None:
    t0 = time.perf_counter()
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    splits = load_splits(cfg)

    out_dir = out_root / "outputs"
    iso_dir = out_dir / "iso_c04m"
    fig_dir = out_root / "figures"
    out_dir.mkdir(parents=True, exist_ok=True)
    iso_dir.mkdir(parents=True, exist_ok=True)
    fig_dir.mkdir(parents=True, exist_ok=True)

    # Record frozen config & input hashes BEFORE any evaluation
    input_hashes = {}
    for sid in splits:
        input_hashes[f"C04I/{sid}.npy"] = sha256_file(C04I_DATA / f"{sid}.npy")
        input_hashes[f"C04M/z{sid}.npy"] = sha256_file(C04M_DATA / f"z{sid}.npy")
    frozen_manifest = {
        "config_path": str(config_path.relative_to(out_root)),
        "config_sha256": sha256_file(config_path),
        "input_hashes": input_hashes,
        "reisolated_note": "Historical C04M previously saw some frames; AG-02E is a re-isolated re-test, NOT a brand-new blind dataset.",
    }
    save_json(out_dir / "frozen_manifest.json", frozen_manifest)

    io_manifest: dict[str, Any] = {"samples": {}}
    donor_manifest: dict[str, Any] = {}
    natural_results: dict[str, Any] = {}
    masked_results: dict[str, Any] = {}
    csv_rows: list[dict[str, Any]] = []

    params = cfg["c04m_iso_params"]
    gate = cfg["holdout_align_gate"]
    rules = cfg["material_and_error_rules"]

    for sid, sp in splits.items():
        print(f"=== Sample {sid} ({sp.name_zh}, role={sp.role}) center={sp.center} train={sp.train_indices[0]}..{sp.train_indices[-1]} holdout={sp.holdout_indices} ===", flush=True)
        seq = np.load(C04I_DATA / f"{sid}.npy", mmap_mode="r")
        center_z = np.load(C04M_DATA / f"z{sid}.npy")
        center_rgb = np.array(seq[sp.center], dtype=np.uint8)
        roi_spec = cfg["rois"][sid]
        H, W = center_z.shape

        save_frozen_rois_overview(fig_dir / f"{sid}_frozen_rois.png", sid, center_rgb, roi_spec)

        # 1) Build strictly isolated C04M atlas using ONLY filtered train indices (NEVER clamped!)
        atlas = build_isolated_c04m_atlas(seq, center_z, sp, params)
        iso_npz_path = iso_dir / f"{sid}_M.npz"
        save_atlas_npz(iso_npz_path, atlas)
        donor_manifest[sid] = {
            **atlas["meta"],
            "npz_file": str(iso_npz_path.relative_to(out_root)),
            "npz_sha256": sha256_file(iso_npz_path),
        }
        print(
            f"  [iso_C04M] layers={len(atlas['depth'])} used_donors={atlas['meta']['fit_donor_frames_used']} "
            f"dropped_non_train={atlas['meta']['dropped_non_train_candidates']}",
            flush=True,
        )

        # 2) Natural disocclusion evaluation on ALL reserved holdout views (strictly BG-only alignment!)
        nat_sc = score_npz_atlas(
            sample_id=sid,
            atlas_npz=atlas,
            seq_mmap=seq,
            center_z=center_z,
            split=sp,
            roi_spec=roi_spec,
            gate=gate,
            rules=rules,
            atlas_label="iso_C04M",
        )
        vis_cache = nat_sc.pop("_vis", {})
        natural_results[sid] = nat_sc

        for rname, rdata in nat_sc["rois"].items():
            sm = rdata["summary_median"]
            print(
                f"  [NAT] {sid} {rname:22s}: sup={rdata['pred_support_total_px']:5d}px "
                f"(T1={rdata['pred_type1_real_px']},T2={rdata['pred_type2_est_px']}) | "
                f"eval={rdata['n_evaluable_align']}/{rdata['n_holdout_reserved']} scored={rdata['n_scored_sup20']} "
                f"rej={rdata['reject_rate_align_pct']}% | atlasMAE={sm['atlas_mae']} nbMAE={sm['neighbor_mae']} "
                f"bleed={sm['atlas_bleed_pct_med']}% inGapFG={sm['atlas_in_gap_fg_pct_med']}%",
                flush=True,
            )
            if rname in vis_cache:
                save_natural_disocc_zoom(fig_dir / f"{sid}_{rname}_natural_zoom.png", sid, rname, vis_cache[rname])
            csv_rows.append({
                "sample_id": sid,
                "name_zh": sp.name_zh,
                "eval_mode": "natural_disocclusion",
                "roi": rname,
                "model": "iso_C04M_vs_neighbor",
                "n_holdout_reserved": rdata["n_holdout_reserved"],
                "n_evaluable_align": rdata["n_evaluable_align"],
                "n_rejected_align": rdata["n_rejected_align"],
                "n_scored_frames": rdata["n_scored_sup20"],
                "reject_rate_pct": rdata["reject_rate_align_pct"],
                "coverage_pct": sm["coverage_pct"],
                "pred_type1_px": rdata["pred_type1_real_px"],
                "pred_type2_px": rdata["pred_type2_est_px"],
                "live_mae": sm["atlas_mae"],
                "neighbor_mae": sm["neighbor_mae"],
                "live_psnr_db": sm["atlas_psnr_db"],
                "neighbor_psnr_db": sm["neighbor_psnr_db"],
                "live_seam_2d": sm["atlas_seam_2d"],
                "neighbor_seam_2d": sm["neighbor_seam_2d"],
                "live_bleed_pct": sm["atlas_bleed_pct_med"],
                "neighbor_bleed_pct": sm["neighbor_bleed_pct_med"],
                "live_in_gap_fg_pct": sm["atlas_in_gap_fg_pct_med"],
                "fg_outside_changed_max": sm["atlas_fg_outside_changed_max"],
                "note": "re-isolated natural disocclusion behind center FG",
            })

        # 3) Masked known-background evaluation (strictly hides patch BEFORE neighbor & donor solve!)
        raw_ix = c04m_raw_candidate_indices(
            sp.center,
            step=int(params.get("candidate_offsets_step", 4)),
            max_off=int(params.get("candidate_offsets_max", 45)),
            min_abs=int(params.get("candidate_offsets_min_abs", 3)),
        )
        train_donors, _ = sp.filter_train_candidates(raw_ix)
        masked_excl = np.zeros((H, W), dtype=bool)
        for r in roi_spec.get("masked_known_bg_rois", {}).values():
            masked_excl |= _roi_box_mask((H, W), r["xyxy"])
        all_excl = masked_excl
        fg_prot_union = np.zeros((H, W), dtype=bool)
        for box in roi_spec.get("fg_protect_rois", {}).values():
            fg_prot_union |= _roi_box_mask((H, W), box)

        masked_results[sid] = {}
        for rname, rmeta in roi_spec.get("masked_known_bg_rois", {}).items():
            box_m = _roi_box_mask((H, W), rmeta["xyxy"])
            z0, z1 = float(rmeta["z_range"][0]), float(rmeta["z_range"][1])
            gap_m = box_m & (center_z >= z0) & (center_z <= z1)
            n_gap = int(gap_m.sum())
            if n_gap < 50:
                masked_results[sid][rname] = {"status": "too_small", "n_gap_px": n_gap}
                continue

            # Hard mask: overwrite masked target patch with 0 before ANY prediction!
            center_masked = center_rgb.copy()
            center_masked[gap_m] = 0

            sol = solve_masked_known_bg_with_donors(
                center_rgb_masked=center_masked,
                seq_mmap=seq,
                center_z=center_z,
                split=sp,
                masked_bg_mask=gap_m,
                layer_z_range=(z0, z1),
                donor_frames=train_donors,
                params=params,
            )
            nb_pred = sol["neighbor_pred"]
            lv_pred = sol["live_pred"]
            lv_valid = sol["live_valid"]
            common = gap_m & lv_valid
            cov_pct = round(100.0 * float(common.sum()) / max(1, n_gap), 2)
            rej_pct = round(100.0 - cov_pct, 2)

            # Score vs untouched center GT
            sc_c_nb_common = score_prediction_on_mask(nb_pred, center_rgb, common, rules, outside_fg_mask=fg_prot_union, orig_base_rgb=center_rgb)
            sc_c_lv_common = score_prediction_on_mask(lv_pred, center_rgb, common, rules, outside_fg_mask=fg_prot_union, orig_base_rgb=center_rgb)
            sc_c_nb_full = score_prediction_on_mask(nb_pred, center_rgb, gap_m, rules)

            # Independent holdout real-view verification of the same masked patch
            layer_bg = (center_z >= z0) & (center_z <= z1)
            static_bg_sup = _erode(layer_bg, 2)
            h_evals = []
            best_h_crop = None
            best_h_idx = None
            best_h_sup = -1
            n_h_eval = 0
            n_h_rej = 0
            h_rej_reasons: dict[str, int] = {}

            for hidx in sp.holdout_indices:
                h_rgb = np.array(seq[hidx], dtype=np.uint8)
                al = align_holdout_bg_only(center_rgb, h_rgb, static_bg_sup, all_excl, gap_m, gate)
                if not al["evaluable"]:
                    n_h_rej += 1
                    rr = al["reason"].split("(")[0]
                    h_rej_reasons[rr] = h_rej_reasons.get(rr, 0) + 1
                    h_evals.append({"frame_idx": int(hidx), "evaluable": False, "reason": al["reason"]})
                    continue
                h_cc = al["warped_holdout_cc"]
                sup_h = common & al["valid_holdout"]
                if int(sup_h.sum()) < 20:
                    n_h_rej += 1
                    h_rej_reasons["low_common_support"] = h_rej_reasons.get("low_common_support", 0) + 1
                    h_evals.append({"frame_idx": int(hidx), "evaluable": False, "reason": "low_common_support"})
                    continue
                n_h_eval += 1
                sc_h_nb = score_prediction_on_mask(nb_pred, h_cc, sup_h, rules)
                sc_h_lv = score_prediction_on_mask(lv_pred, h_cc, sup_h, rules)
                h_evals.append({
                    "frame_idx": int(hidx),
                    "evaluable": True,
                    "reproj_med_px": al["reproj_med_px"],
                    "fb_med_px": al["fb_med_px"],
                    "static_bg_mad_post": al["static_bg_mad_post"],
                    "common_px": int(sup_h.sum()),
                    "live": sc_h_lv,
                    "neighbor": sc_h_nb,
                })
                if int(sup_h.sum()) > best_h_sup:
                    best_h_sup = int(sup_h.sum())
                    best_h_crop = h_cc
                    best_h_idx = int(hidx)

            h_scored = [x for x in h_evals if x.get("evaluable")]
            save_masked_bg_zoom(
                fig_dir / f"{sid}_{rname}_masked_zoom.png",
                sid,
                rname,
                center_rgb,
                center_masked,
                nb_pred,
                lv_pred,
                lv_valid,
                gap_m,
                rmeta["xyxy"],
                holdout_gt_crop=best_h_crop,
                holdout_fidx=best_h_idx,
            )

            masked_results[sid][rname] = {
                "xyxy": rmeta["xyxy"],
                "z_range": [z0, z1],
                "n_gap_px": n_gap,
                "n_live_valid_px": int(common.sum()),
                "coverage_pct": cov_pct,
                "reject_pct": rej_pct,
                "donor_frames_used": sol["donor_frames_used"],
                "n_donors_aligned": sol["n_candidates"],
                "reject_reason": sol["reject_reason"],
                "vs_center_gt": {
                    "live_common": sc_c_lv_common,
                    "neighbor_common": sc_c_nb_common,
                    "neighbor_full": sc_c_nb_full,
                },
                "vs_holdout_gt": {
                    "n_holdout_reserved": len(sp.holdout_indices),
                    "n_evaluable": n_h_eval,
                    "n_rejected": n_h_rej,
                    "reject_reasons": h_rej_reasons,
                    "live_mae_med": round(float(np.median([x["live"]["mae"] for x in h_scored])), 2) if h_scored else None,
                    "neighbor_mae_med": round(float(np.median([x["neighbor"]["mae"] for x in h_scored])), 2) if h_scored else None,
                    "per_frame": h_evals,
                },
            }
            print(
                f"  [MSK] {sid} {rname:22s}: gap={n_gap:4d}px cov={cov_pct:5.1f}% donors={len(sol['donor_frames_used'])} | "
                f"vsCenter liveMAE={sc_c_lv_common['mae']} nbMAE={sc_c_nb_common['mae']} bleed={sc_c_lv_common['bleed']['bleed_pct']}% | "
                f"vsHoldout({n_h_eval}/{len(sp.holdout_indices)}) liveMAE={masked_results[sid][rname]['vs_holdout_gt']['live_mae_med']} "
                f"nbMAE={masked_results[sid][rname]['vs_holdout_gt']['neighbor_mae_med']}",
                flush=True,
            )
            csv_rows.append({
                "sample_id": sid,
                "name_zh": sp.name_zh,
                "eval_mode": "masked_known_bg",
                "roi": rname,
                "model": "train_live_donors_vs_neighbor",
                "n_holdout_reserved": len(sp.holdout_indices),
                "n_evaluable_align": n_h_eval,
                "n_rejected_align": n_h_rej,
                "n_scored_frames": n_h_eval,
                "reject_rate_pct": rej_pct,
                "coverage_pct": cov_pct,
                "pred_type1_px": int(common.sum()),
                "pred_type2_px": 0,
                "live_mae": sc_c_lv_common["mae"],
                "neighbor_mae": sc_c_nb_common["mae"],
                "live_psnr_db": sc_c_lv_common["psnr_db"],
                "neighbor_psnr_db": sc_c_nb_common["psnr_db"],
                "live_seam_2d": sc_c_lv_common["seam_grad_2d"],
                "neighbor_seam_2d": sc_c_nb_common["seam_grad_2d"],
                "live_bleed_pct": sc_c_lv_common["bleed"]["bleed_pct"],
                "neighbor_bleed_pct": sc_c_nb_common["bleed"]["bleed_pct"],
                "live_in_gap_fg_pct": sc_c_lv_common["in_gap_fg"]["in_gap_fg_pct"],
                "fg_outside_changed_max": sc_c_lv_common["fg_outside_changed_px"],
                "note": f"masked_patch_vs_center (vsHoldout live={masked_results[sid][rname]['vs_holdout_gt']['live_mae_med']}, nb={masked_results[sid][rname]['vs_holdout_gt']['neighbor_mae_med']})",
            })

        # IO manifest with hard disjointness assertion
        train_used = sorted(set([sp.center] + atlas["meta"]["train_candidates_used"]))
        holdout_used = sp.holdout_indices
        sp.assert_train_only(train_used, context=f"io_manifest_train[{sid}]")
        sp.assert_holdout_only(holdout_used, context=f"io_manifest_holdout[{sid}]")
        assert set(train_used).isdisjoint(set(holdout_used) | sp.buffer_set)
        io_manifest["samples"][sid] = {
            "total_frames": sp.total_frames,
            "center_frame": sp.center,
            "train_range_allowed": [sp.train_indices[0], sp.train_indices[-1]],
            "train_indices_read": train_used,
            "dropped_non_train_candidates": atlas["meta"]["dropped_non_train_candidates"],
            "holdout_indices_read_for_eval_only": holdout_used,
            "buffer_indices_untouched": sp.buffer_indices,
            "disjoint_verified": True,
        }

    # Save JSON outputs & CSV
    save_json(iso_dir / "donor_manifest.json", donor_manifest)
    save_json(out_dir / "io_manifest.json", io_manifest)
    save_json(out_dir / "natural_disocclusion_results.json", natural_results)
    save_json(out_dir / "masked_known_bg_results.json", masked_results)

    if csv_rows:
        fieldnames = list(csv_rows[0].keys())
        with (out_root / "AG02E_RESULTS.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(csv_rows)

    # Check C-04N delivery once (never poll!)
    run_c04n_score(C04N_DATA, config_path, out_dir / "c04n_blind_score.json")

    # Separate spatial-support sensitivity diagnostic for smooth-wall portrait sample 4 ONLY
    # (keeps ALL geometric/photometric gates frozen: inliers>=18, reproj<=1.8, fb<=1.0, bg_mad<=14.0)
    sens_gate = dict(gate, max_roi_nearest_inlier_px=260.0)
    seq4 = np.load(C04I_DATA / "4.npy", mmap_mode="r")
    z4 = np.load(C04M_DATA / "z4.npy")
    atlas4 = dict(np.load(iso_dir / "4_M.npz"))
    sens4 = score_npz_atlas(
        sample_id="4",
        atlas_npz=atlas4,
        seq_mmap=seq4,
        center_z=z4,
        split=splits["4"],
        roi_spec=cfg["rois"]["4"],
        gate=sens_gate,
        rules=rules,
        atlas_label="iso_C04M_sens_near260",
    )
    sens4_vis = sens4.pop("_vis", {})
    sens4["sensitivity_only_note"] = (
        "Strictly separate diagnostic from frozen primary gate (max_roi_nearest_inlier_px=120.0). "
        "Reason: smooth white wall behind portrait #4 lacks corners within 120px. "
        "ALL other gates (inliers>=18, reproj<=1.8px, fb<=1.0px, static_bg_mad<=14.0) remain strictly unchanged."
    )
    save_json(out_dir / "holdout_spatial_sensitivity_4.json", sens4)
    for rname, vdata in sens4_vis.items():
        save_natural_disocc_zoom(fig_dir / f"4_{rname}_sens260_natural_zoom.png", "4", rname, vdata)
    for rname, rdata in sens4["rois"].items():
        sm = rdata["summary_median"]
        print(
            f"  [SENS-near260] 4 {rname:22s}: eval={rdata['n_evaluable_align']}/14 scored={rdata['n_scored_sup20']} "
            f"cov={sm['coverage_pct']}% | atlasMAE={sm['atlas_mae']} nbMAE={sm['neighbor_mae']} "
            f"seam2D={sm['atlas_seam_2d']}/{sm['neighbor_seam_2d']} bleed={sm['atlas_bleed_pct_med']}% "
            f"inGapFG={sm['atlas_in_gap_fg_pct_med']}%",
            flush=True,
        )

    elapsed = time.perf_counter() - t0
    print(f"=== AG-02E finished in {elapsed:.2f}s ===", flush=True)


def main() -> None:
    run_all(AG02E_ROOT / "frozen_eval_config.json", AG02E_ROOT)


if __name__ == "__main__":
    main()
