"""Fail-closed N vs O (and M vs N) blind scorer CLI accepting independent paths & output dir."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

AG02F_ROOT = Path(__file__).resolve().parent.parent
if str(AG02F_ROOT) not in sys.path:
    sys.path.insert(0, str(AG02F_ROOT))

from src import C04I_DATA, C04M_DATA, C04N_DATA, C04O_DATA
from src.cross_scorer import evaluate_pair_natural_disocclusion
from src.manifest_verifier import verify_atlas_submission
from src.protocol import load_splits, save_json, sha256_file
from src.visualize_f import save_alignment_and_fg_overlays


def run_blind_cross_score(
    left_dir: Path,
    right_dir: Path,
    out_dir: Path,
    config_path: Path,
    left_tag: str = "N",
    right_tag: str = "O",
    require_left_manifest: bool = False,
    require_right_manifest: bool = True,
    verify_left_n_logs: bool = True,
    verify_right_n_logs: bool = False,
    run_ag02e_baseline: bool = True,
) -> dict[str, Any]:
    """Fail-closed cross scorer for N vs O (or M vs N) into an independent `out_dir`."""
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    splits = load_splits(cfg)
    out_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = out_dir / "figures"

    # Check if right_dir exists yet (e.g. C04O pending -> do NOT poll!)
    if not right_dir.exists():
        left_audit = verify_atlas_submission(
            left_dir,
            left_tag,
            splits,
            require_donor_manifest=require_left_manifest,
            verify_n_logs=verify_left_n_logs,
        )
        pending_res = {
            "status": f"pending_{right_tag}_not_delivered",
            "formal_scoring_allowed": False,
            "left_tag": left_tag,
            "right_tag": right_tag,
            "left_dir": str(left_dir),
            "right_dir": str(right_dir),
            "config_sha256": sha256_file(config_path),
            "left_audit": left_audit,
            "note": f"{right_dir} does not exist yet. Stopping cleanly without polling; rerun once {right_tag} is delivered.",
        }
        save_json(out_dir / f"score_{left_tag.lower()}_{right_tag.lower()}_status.json", pending_res)
        print(f"[score_no] {right_tag} pending ({right_dir} not found); left audit={left_audit['status']}.")
        return pending_res

    left_audit = verify_atlas_submission(
        left_dir, left_tag, splits, require_donor_manifest=require_left_manifest, verify_n_logs=verify_left_n_logs
    )
    right_audit = verify_atlas_submission(
        right_dir, right_tag, splits, require_donor_manifest=require_right_manifest, verify_n_logs=verify_right_n_logs
    )
    audit_report = {"left": left_audit, "right": right_audit}
    save_json(out_dir / f"audit_{left_tag}_{right_tag}.json", audit_report)

    if not left_audit["formal_scoring_allowed"] or not right_audit["formal_scoring_allowed"]:
        rej = {
            "status": "rejected_isolation_or_manifest_failed",
            "formal_scoring_allowed": False,
            "left_errors": left_audit["errors"],
            "right_errors": right_audit["errors"],
        }
        save_json(out_dir / f"score_{left_tag.lower()}_{right_tag.lower()}_rejected.json", rej)
        print(f"[score_no] REJECTED formal scoring: left_errs={left_audit['errors']} right_errs={right_audit['errors']}")
        return rej

    results: dict[str, Any] = {
        "status": "formal_scored_ok",
        "formal_scoring_allowed": True,
        "config_sha256": sha256_file(config_path),
        "left_tag": left_tag,
        "right_tag": right_tag,
        "methods": {},
    }
    modes = ["ag02f_local_fgexcl", "ag02e_global"] if run_ag02e_baseline else ["ag02f_local_fgexcl"]
    acct_rows: list[dict[str, Any]] = []
    part_rows: list[dict[str, Any]] = []

    for mode in modes:
        mode_res: dict[str, Any] = {}
        for sid, sp in splits.items():
            seq = np.load(C04I_DATA / f"{sid}.npy", mmap_mode="r")
            z = np.load(C04M_DATA / f"z{sid}.npy")
            with np.load(left_dir / f"{sid}_{left_tag}.npz") as n_a:
                atlas_a = {k: np.asarray(n_a[k]) for k in ("depth", "color", "wt", "types")}
            with np.load(right_dir / f"{sid}_{right_tag}.npz") as n_b:
                atlas_b = {k: np.asarray(n_b[k]) for k in ("depth", "color", "wt", "types")}

            ev = evaluate_pair_natural_disocclusion(
                sid, atlas_a, atlas_b, left_tag, right_tag, seq, z, sp, cfg, method_mode=mode
            )
            vis_cache = ev.pop("_vis", {})
            mode_res[sid] = ev
            if mode == "ag02f_local_fgexcl":
                for rn, vd in vis_cache.items():
                    vd["label_a"] = left_tag
                    vd["label_b"] = right_tag
                    save_alignment_and_fg_overlays(fig_dir, f"{sid}_{rn}_{left_tag}vs{right_tag}", vd)

            for rn, rd in ev["rois"].items():
                sm = rd["summary"]
                part_rows.append({
                    "method_mode": mode,
                    "sample_id": sid,
                    "roi": rn,
                    "layer_depth": rd["layer_depth"],
                    "roi_fg_total_px": rd["roi_fg_total_px"],
                    f"pred_{left_tag}_px": rd["pred_sup_a_px"],
                    f"pred_{right_tag}_px": rd["pred_sup_b_px"],
                    "pred_both_px": rd["pred_both_px"],
                    f"pred_only_{left_tag}_px": rd["pred_only_a_px"],
                    f"pred_only_{right_tag}_px": rd["pred_only_b_px"],
                    "n_holdout": rd["n_holdout_reserved"],
                    "n_evaluable_align": rd["n_evaluable_align"],
                    "n_scorable": rd["n_scorable"],
                    f"{left_tag}_mae_common_med": sm["a_mae_common_med"],
                    f"{right_tag}_mae_common_med": sm["b_mae_common_med"],
                    f"{left_tag}_mae_final_med": sm["a_mae_final_med"],
                    f"{right_tag}_mae_final_med": sm["b_mae_final_med"],
                    "nb_mae_final_med": sm["nb_mae_final_med"],
                    f"{left_tag}_bleed_final_med": sm["a_bleed_final_med"],
                    f"{right_tag}_bleed_final_med": sm["b_bleed_final_med"],
                    f"{left_tag}_seam2d_final_med": sm["a_seam2d_final_med"],
                    f"{right_tag}_seam2d_final_med": sm["b_seam2d_final_med"],
                })
                for pf in rd["per_frame"]:
                    acct_rows.append({
                        "method_mode": mode,
                        "sample_id": sid,
                        "roi": rn,
                        "frame_idx": pf["frame_idx"],
                        "status": pf["status"],
                        "evaluable_align": pf["evaluable_align"],
                        "n_inliers": pf["n_inliers"],
                        "roi_nearest_inlier_px": pf.get("roi_nearest_inlier_px", "NA"),
                        "reproj_med_px": pf.get("reproj_med_px", "NA"),
                        "fb_med_px": pf.get("fb_med_px", "NA"),
                        "static_bg_mad_post": pf.get("static_bg_mad_post", "NA"),
                        "fg_excluded_px_in_roi": pf.get("fg_excluded_px_in_roi", "NA"),
                        "true_bg_px": pf["true_bg_px"],
                        "common_both_px": pf.get("common_both_px", 0),
                        "only_a_px": pf.get("only_a_px", 0),
                        "only_b_px": pf.get("only_b_px", 0),
                        "neither_px": pf.get("neither_px", 0),
                        f"{left_tag}_common_mae": pf["partitions"]["common_both"][left_tag]["mae"] if "partitions" in pf else "NA",
                        f"{right_tag}_common_mae": pf["partitions"]["common_both"][right_tag]["mae"] if "partitions" in pf else "NA",
                        f"{left_tag}_final_mae": pf["partitions"]["final_rendered_with_fallback"][left_tag]["mae"] if "partitions" in pf else "NA",
                        f"{right_tag}_final_mae": pf["partitions"]["final_rendered_with_fallback"][right_tag]["mae"] if "partitions" in pf else "NA",
                        f"{left_tag}_bleed_pct": pf["partitions"]["final_rendered_with_fallback"][left_tag]["bleed"]["bleed_pct"] if "partitions" in pf else "NA",
                        f"{right_tag}_bleed_pct": pf["partitions"]["final_rendered_with_fallback"][right_tag]["bleed"]["bleed_pct"] if "partitions" in pf else "NA",
                    })
        results["methods"][mode] = mode_res

    save_json(out_dir / f"cross_eval_{left_tag}_vs_{right_tag}.json", results)
    for fname, rows in ((f"per_frame_accounting_{left_tag}vs{right_tag}.csv", acct_rows), (f"partition_summary_{left_tag}vs{right_tag}.csv", part_rows)):
        if rows:
            with (out_dir / fname).open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Fail-closed AG-02F blind cross scorer for C-04N vs C-04O (or custom dirs)")
    parser.add_argument("--n-dir", type=Path, default=C04N_DATA)
    parser.add_argument("--o-dir", type=Path, default=C04O_DATA)
    parser.add_argument("--out-dir", type=Path, default=AG02F_ROOT / "outputs" / "blind_n_vs_o")
    parser.add_argument("--config", type=Path, default=AG02F_ROOT / "frozen_eval_config.json")
    parser.add_argument("--left-tag", type=str, default="N")
    parser.add_argument("--right-tag", type=str, default="O")
    parser.add_argument("--require-left-manifest", action="store_true", default=False)
    parser.add_argument("--no-verify-left-n-logs", action="store_true", default=False)
    args = parser.parse_args()

    res = run_blind_cross_score(
        left_dir=args.n_dir,
        right_dir=args.o_dir,
        out_dir=args.out_dir,
        config_path=args.config,
        left_tag=args.left_tag,
        right_tag=args.right_tag,
        require_left_manifest=args.require_left_manifest,
        require_right_manifest=True,
        verify_left_n_logs=(not args.no_verify_left_n_logs) and args.left_tag == "N",
        verify_right_n_logs=False,
    )
    if res.get("status") == "rejected_isolation_or_manifest_failed":
        sys.exit(2)


if __name__ == "__main__":
    main()
