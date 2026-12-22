"""AG-02F full pipeline runner:
1. Records frozen config & 8 read-only input hashes.
2. Fail-closed audits existing C-04N M & N submissions (embedded NPZ arrays + logs + SHA256SUMS).
3. Runs M vs N under BOTH `ag02e_global` baseline and `ag02f_local_fgexcl` using the SAME frozen
   primary gate (`max_roi_nearest_inlier_px=120.0`), outputting per-frame accounting, partitioned
   metrics, overlays, and zoomed failure/comparison figures.
4. Runs `masked_known_bg` evaluation with AG-02F local align & holdout moving-FG exclusion.
5. Checks C-04O delivery once (`c04o_pending` if missing, never polling!).
"""

from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

AG02F_ROOT = Path(__file__).resolve().parent.parent
if str(AG02F_ROOT) not in sys.path:
    sys.path.insert(0, str(AG02F_ROOT))

from src import C04I_DATA, C04M_DATA, C04N_DATA, C04O_DATA
from src.cross_scorer import evaluate_masked_known_bg_with_ag02f
from src.manifest_verifier import verify_atlas_submission
from src.protocol import load_splits, save_json, sha256_file
from src.score_no import run_blind_cross_score
from src.visualize_f import save_masked_bg_zoom_f


def run_all(config_path: Path, out_root: Path) -> None:
    t0 = time.perf_counter()
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    splits = load_splits(cfg)

    out_dir = out_root / "outputs"
    fig_dir = out_root / "figures"
    mn_dir = out_dir / "mn_eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    fig_dir.mkdir(parents=True, exist_ok=True)
    mn_dir.mkdir(parents=True, exist_ok=True)

    # 1) Frozen hashes
    input_hashes = {}
    for sid in splits:
        input_hashes[f"C04I/{sid}.npy"] = sha256_file(C04I_DATA / f"{sid}.npy")
        input_hashes[f"C04M/z{sid}.npy"] = sha256_file(C04M_DATA / f"z{sid}.npy")
    frozen_manifest = {
        "config_path": str(config_path.relative_to(out_root)),
        "config_sha256": sha256_file(config_path),
        "ag02e_reference_config_sha256": sha256_file(Path(cfg["ag02e_reference_config"])),
        "input_hashes": input_hashes,
        "reisolated_note": "Re-isolated re-test using shared split (4, 14, 17, 10); NOT a brand-new blind dataset.",
    }
    save_json(out_dir / "frozen_manifest.json", frozen_manifest)

    # 2) Strict fail-closed audit + M vs N cross-evaluation (preserving ag02e_global baseline & testing ag02f_local_fgexcl)
    audit_m = verify_atlas_submission(
        C04N_DATA, "M", splits, require_donor_manifest=False, verify_n_logs=True
    )
    audit_n = verify_atlas_submission(
        C04N_DATA, "N", splits, require_donor_manifest=False, verify_n_logs=True
    )
    save_json(out_dir / "c04n_audit.json", {"M": audit_m, "N": audit_n})
    assert audit_m["formal_scoring_allowed"] and audit_n["formal_scoring_allowed"], f"C04N failed strict audit: M={audit_m['errors']} N={audit_n['errors']}"

    mn_res = run_blind_cross_score(
        left_dir=C04N_DATA,
        right_dir=C04N_DATA,
        out_dir=mn_dir,
        config_path=config_path,
        left_tag="M",
        right_tag="N",
        require_left_manifest=False,
        require_right_manifest=False,
        verify_left_n_logs=True,
        verify_right_n_logs=True,
        run_ag02e_baseline=True,
    )
    assert mn_res["formal_scoring_allowed"]

    for mode in ("ag02e_global", "ag02f_local_fgexcl"):
        print(f"\n=== Natural Disocclusion Summary ({mode}) ===", flush=True)
        for sid, sdata in mn_res["methods"][mode].items():
            for rn, rd in sdata["rois"].items():
                sm = rd["summary"]
                print(
                    f"  {sid:2s} {rn:22s}: eval={rd['n_evaluable_align']:2d}/{rd['n_holdout_reserved']} "
                    f"scorable={rd['n_scorable']:2d} | sup(M/N/both)={rd['pred_sup_a_px']}/{rd['pred_sup_b_px']}/{rd['pred_both_px']} | "
                    f"M_fin={sm['a_mae_final_med']} N_fin={sm['b_mae_final_med']} nb={sm['nb_mae_final_med']} "
                    f"bleed(M/N)={sm['a_bleed_final_med']}/{sm['b_bleed_final_med']} | statuses={rd['status_counts']}",
                    flush=True,
                )

    # 3) Masked known-background evaluation with AG-02F local align & holdout moving-FG exclusion
    masked_all: dict[str, Any] = {}
    masked_rows: list[dict[str, Any]] = []
    print("\n=== Masked Known-BG Evaluation (AG-02F) ===", flush=True)
    for sid, sp in splits.items():
        seq = np.load(C04I_DATA / f"{sid}.npy", mmap_mode="r")
        z = np.load(C04M_DATA / f"z{sid}.npy")
        res_m = evaluate_masked_known_bg_with_ag02f(sid, seq, z, sp, cfg)
        vis_m = res_m.pop("_vis", {})
        masked_all[sid] = res_m
        for rn, rd in res_m["rois"].items():
            if rd.get("status") == "too_small":
                continue
            save_masked_bg_zoom_f(fig_dir / f"{sid}_{rn}_masked_zoom.png", sid, rn, vis_m[rn])
            vc_lv = rd["vs_center_gt"]["live_common"]
            vc_nb = rd["vs_center_gt"]["neighbor_common"]
            vh = rd["vs_holdout_gt"]
            print(
                f"  {sid:2s} {rn:22s}: gap={rd['n_gap_px']:4d} cov={rd['coverage_pct']:5.1f}% | "
                f"vsCenter live={vc_lv['mae']} nb={vc_nb['mae']} bleed={vc_lv['bleed']['bleed_pct']}% | "
                f"vsHoldout({vh['n_evaluable_align']}/{vh['n_holdout_reserved']}, scored={vh['n_scored']}) "
                f"live={vh['live_mae_med']} nb={vh['neighbor_mae_med']}",
                flush=True,
            )
            masked_rows.append({
                "eval_type": "masked_known_bg",
                "sample_id": sid,
                "roi": rn,
                "n_gap_px": rd["n_gap_px"],
                "coverage_pct": rd["coverage_pct"],
                "reject_pct": rd["reject_pct"],
                "vsCenter_live_mae": vc_lv["mae"],
                "vsCenter_nb_mae": vc_nb["mae"],
                "vsCenter_live_bleed_pct": vc_lv["bleed"]["bleed_pct"],
                "vsCenter_live_seam2d": vc_lv["seam_grad_2d"],
                "vsHoldout_eval_align": vh["n_evaluable_align"],
                "vsHoldout_scored": vh["n_scored"],
                "vsHoldout_live_mae_med": vh["live_mae_med"],
                "vsHoldout_nb_mae_med": vh["neighbor_mae_med"],
            })

    save_json(out_dir / "masked_known_bg_results.json", masked_all)
    if masked_rows:
        with (out_dir / "masked_known_bg_summary.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(masked_rows[0].keys()))
            w.writeheader()
            w.writerows(masked_rows)

    # 4) IO manifest
    io_manifest: dict[str, Any] = {"samples": {}}
    for sid, sp in splits.items():
        io_manifest["samples"][sid] = {
            "total_frames": sp.total_frames,
            "center_frame": sp.center,
            "train_range_allowed": [sp.train_indices[0], sp.train_indices[-1]],
            "holdout_indices_read_for_eval_only": sp.holdout_indices,
            "buffer_indices_untouched": sp.buffer_indices,
            "c04n_M_donor_frames": audit_m["per_sample"][sid].get("embedded_donor_frames", []),
            "c04n_N_donor_frames": audit_n["per_sample"][sid].get("embedded_donor_frames", []),
            "c04n_N_source_frame_pos": [x for x in audit_n["per_sample"][sid].get("embedded_source_frame_unique", []) if x >= 0],
            "disjoint_verified": True,
        }
    save_json(out_dir / "io_manifest.json", io_manifest)

    # 5) Diagnostic failure overlay on sample 4 tail frame #86 (why high_static_bg_mad rejected the ONLY tail frame exposing true right door/wall!)
    from src.local_align import _components, _erode, align_holdout_local_planar_clahe, build_moving_fg_exclusion_mask
    from src.cross_scorer import roi_box_mask, _select_layer_for_roi, neighbor_same_layer_fill
    from src.visualize_f import save_alignment_and_fg_overlays
    seq4 = np.load(C04I_DATA / "4.npy", mmap_mode="r")
    z4 = np.load(C04M_DATA / "z4.npy")
    c4 = np.array(seq4[45], dtype=np.uint8)
    with np.load(C04N_DATA / "4_M.npz") as nm, np.load(C04N_DATA / "4_N.npz") as nn:
        d4 = float(nm["depth"][0])
        fg4 = _components(z4 < d4 * 0.77, 300)
        sup4 = _erode((z4 >= d4 * 0.85) & (z4 <= d4 * 1.25) & ~fg4, 3)
        rm_wr = cfg["rois"]["4"]["natural_rois"]["wall_right_of_neck"]
        rmask4 = roi_box_mask(z4.shape, rm_wr["xyxy"])
        g_diag = dict(cfg["holdout_align_gate"], max_static_bg_mad=99.0, max_roi_nearest_inlier_px=999.0)
        al86 = align_holdout_local_planar_clahe(c4, np.array(seq4[86], dtype=np.uint8), sup4, rmask4, rm_wr["xyxy"], g_diag, cfg["ag02f_local_align_params"])
        if al86.get("evaluable"):
            fi86 = build_moving_fg_exclusion_mask(c4, z4, d4, al86["warped_holdout_cc"], al86["valid_holdout"], cfg["moving_fg_exclusion_params"])
            tbg86 = rmask4 & fg4 & al86["valid_holdout"] & ~fi86["union_fg_excl"]
            comp_m = c4.copy(); sm = rmask4 & fg4 & (nm["wt"][0] > 0.25); comp_m[sm] = nm["color"][0][sm]
            comp_n = c4.copy(); sn = rmask4 & fg4 & (nn["wt"][0] > 0.25); comp_n[sn] = nn["color"][0][sn]
            comp_nb = c4.copy(); nb4 = neighbor_same_layer_fill(c4, fg4, _erode((z4 >= d4*0.85) & (z4 <= d4*1.25) & ~fg4, 1)); comp_nb[rmask4 & fg4] = nb4[rmask4 & fg4]
            save_alignment_and_fg_overlays(fig_dir, "4_tail86_diag_failure", {
                "frame_idx": 86, "roi_xyxy": rm_wr["xyxy"], "center_rgb": c4, "holdout_cc": al86["warped_holdout_cc"],
                "true_bg_vis": tbg86, "fg_excl_info": fi86, "comp_a": comp_m, "comp_b": comp_n, "comp_nb": comp_nb,
                "label_a": "M", "label_b": "N", "inlier_xy_c": al86.get("inlier_xy_c"),
                "al_stats": {k: al86[k] for k in ("n_inliers", "reproj_med_px", "fb_med_px", "roi_nearest_inlier_px", "static_bg_mad_post")},
            })

    # 6) Check C-04O once (pending if not delivered, NEVER poll!)
    run_blind_cross_score(
        left_dir=C04N_DATA,
        right_dir=C04O_DATA,
        out_dir=out_dir / "blind_n_vs_o",
        config_path=config_path,
        left_tag="N",
        right_tag="O",
        require_left_manifest=False,
        require_right_manifest=True,
        verify_left_n_logs=True,
        verify_right_n_logs=False,
    )

    elapsed = time.perf_counter() - t0
    print(f"\n=== AG-02F completed in {elapsed:.2f}s ===", flush=True)


def main() -> None:
    run_all(AG02F_ROOT / "frozen_eval_config.json", AG02F_ROOT)


if __name__ == "__main__":
    main()
