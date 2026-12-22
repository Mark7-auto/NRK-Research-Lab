"""CLI entrypoint for AG-02B: strict 3-stage pipeline (Stage 0 -> Stage 1 -> Stage 2)."""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path
from typing import Any

import torch

from . import AG02B_ROOT
from src.depth_cue import LocalDepthCue

from .split_protocol import build_and_freeze_split_manifest, sha256_json_file
from .stage1_selection import run_stage1_for_sample
from .stage2_verify import run_stage2_for_sample
from .visualize import save_ag02b_evidence_figure


def run_all(manifest_path: Path, config_path: Path, out_root: Path) -> None:
    t_start = time.perf_counter()
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw_dir = manifest_path.parent
    tmp_dir = out_root / "_tmp"
    out_dir = out_root / "outputs"
    masks_dir = out_dir / "stage1_masks"
    fig_dir = out_root / "figures"

    # ---- STAGE 0: Timestamp-only split & freeze ----
    print("[Stage 0] Verifying 31 input hashes and freezing timestamp-based holdout splits...")
    split_path = out_dir / "frozen_split_manifest.json"
    frozen_splits = build_and_freeze_split_manifest(
        manifest_path=manifest_path,
        config_path=config_path,
        out_path=split_path,
        tmp_dir=tmp_dir,
    )
    cfg_hash = frozen_splits["config_sha256"]
    print(f"[Stage 0] Done. config_sha256={cfg_hash[:16]}... hashes_ok={frozen_splits['input_hashes_verified']}/31")

    # ---- STAGE 1: Pure selection-frame screening & strip freezing ----
    print("[Stage 1] Running selection-only screening and freezing normal disocclusion strips...")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    depth_cue = LocalDepthCue(device=device)

    stage1_results: dict[str, Any] = {}
    for rec in manifest["samples"]:
        sid = rec["id"]
        s1 = run_stage1_for_sample(
            sample_rec=rec,
            split_rec=frozen_splits["splits"][sid],
            raw_dir=raw_dir,
            tmp_dir=tmp_dir,
            cfg=cfg,
            depth_cue=depth_cue,
            device=device,
            masks_dir=masks_dir,
        )
        stage1_results[sid] = s1
        st = s1.get("status_v2_035")
        st25 = s1.get("status_dyn_025")
        nf = s1.get("best_nf_pct_axis", 0.0)
        dyn = round(100.0 * float(s1.get("best_dynamic_outlier_ratio", 0.0)), 1)
        s1_ok = s1.get("stage1_strip", {}).get("stage1_strip_ok", False)
        print(f"  [S1] {sid}: v2(0.35)={st:<12} dyn0.25={st25:<12} nf={nf:>5.2f}% dyn={dyn:>4.1f}% strip_frozen={s1_ok}")

    stage1_path = out_dir / "stage1_selection_frozen.json"
    stage1_payload = {
        "config_version": cfg["config_version"],
        "config_sha256": cfg_hash,
        "split_manifest_sha256": sha256_json_file(split_path),
        "samples": stage1_results,
    }
    stage1_path.write_text(json.dumps(stage1_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[Stage 1] Frozen to {stage1_path}")

    # ---- STAGE 2: Independent holdout verification (read ONLY frozen Stage 1 outputs) ----
    print("[Stage 2] Reloading frozen Stage 1 outputs and evaluating ALL holdout verify frames...")
    frozen_s1_disk = json.loads(stage1_path.read_text(encoding="utf-8"))["samples"]
    frozen_sp_disk = json.loads(split_path.read_text(encoding="utf-8"))["splits"]

    stage2_results: dict[str, Any] = {}
    for rec in manifest["samples"]:
        sid = rec["id"]
        s1 = frozen_s1_disk[sid]
        if not s1.get("needs_stage2_review", False):
            stage2_results[sid] = {"id": sid, "reviewed": False, "stage2_status": "not_reviewed"}
            continue

        s2, vis_payload = run_stage2_for_sample(
            sample_rec=rec,
            split_rec=frozen_sp_disk[sid],
            stage1_rec=s1,
            raw_dir=raw_dir,
            ag02b_root=out_root,
            tmp_dir=tmp_dir,
            cfg=cfg,
            device=device,
        )
        stage2_results[sid] = s2
        print(
            f"  [S2] {sid}: {s2['stage2_status']:<26} "
            f"all={s2['n_verify_pass_all']}/{s2['n_verify_total']} "
            f"same={s2['n_verify_pass_same_side']}/{s2['n_verify_same_side']} "
            f"med_zncc={s2.get('same_side_med_strip_zncc')}"
        )

        if vis_payload.get("ref_rgb") is not None:
            fig_path = fig_dir / f"{sid}_{s2['stage2_status']}.png"
            save_ag02b_evidence_figure(fig_path, s1, s2, vis_payload)

    stage2_path = out_dir / "stage2_holdout_results.json"
    stage2_path.write_text(
        json.dumps(
            {
                "config_sha256": cfg_hash,
                "stage1_sha256": sha256_json_file(stage1_path),
                "samples": stage2_results,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # ---- Write AG02B_RESULTS.csv (31 rows, no private paths or GPS) ----
    csv_path = out_root / "AG02B_RESULTS.csv"
    fields = [
        "id",
        "decoded_ok",
        "n_frames_total",
        "n_selection_frames",
        "n_verify_frames",
        "min_sel_ver_gap_s",
        "watermark_crop_frac",
        "ref_idx",
        "ref_ts_s",
        "best_idx",
        "best_ts_s",
        "best_dt_s",
        "best_n_tracks",
        "best_spatial_coverage_16",
        "best_flow_med_px",
        "best_static_h_p90_px",
        "best_gric_diff",
        "best_nf_mag_px",
        "best_nf_pct_axis",
        "best_depth_rho",
        "cross_frame_dir_consistency",
        "best_dynamic_outlier_ratio",
        "best_zoom_scale_dev",
        "status_v2_035",
        "status_dyn_025",
        "reviewed",
        "stage1_strip_ok",
        "strip_n_valid_normals",
        "strip_width_median_px",
        "strip_width_p25_px",
        "strip_width_p75_px",
        "strip_width_p90_px",
        "strip_width_err_est_px",
        "strip_unique_area_px",
        "strip_unique_area_pct",
        "stage2_status",
        "n_verify_total",
        "n_verify_same_side",
        "n_verify_align_ok",
        "n_verify_pass_all",
        "n_verify_fail_all",
        "n_verify_pass_same_side",
        "n_verify_fail_same_side",
        "same_side_med_bg_mad",
        "same_side_med_strip_zncc",
        "same_side_med_strip_mad",
        "stage2_reason",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for rec in manifest["samples"]:
            sid = rec["id"]
            sp = frozen_sp_disk[sid]
            s1 = frozen_s1_disk[sid]
            s2 = stage2_results[sid]
            st = s1.get("stage1_strip", {})
            writer.writerow({
                "id": sid,
                "decoded_ok": s1.get("decoded_ok"),
                "n_frames_total": s1.get("n_frames_total"),
                "n_selection_frames": s1.get("n_selection_frames"),
                "n_verify_frames": s1.get("n_verify_frames"),
                "min_sel_ver_gap_s": sp.get("min_sel_ver_gap_s"),
                "watermark_crop_frac": s1.get("watermark_crop_frac"),
                "ref_idx": s1.get("ref_idx"),
                "ref_ts_s": s1.get("ref_ts_s"),
                "best_idx": s1.get("best_idx"),
                "best_ts_s": s1.get("best_ts_s"),
                "best_dt_s": s1.get("best_dt_s"),
                "best_n_tracks": s1.get("best_n_tracks"),
                "best_spatial_coverage_16": s1.get("best_spatial_coverage_16"),
                "best_flow_med_px": s1.get("best_flow_med_px"),
                "best_static_h_p90_px": s1.get("best_static_h_p90_px"),
                "best_gric_diff": s1.get("best_gric_diff"),
                "best_nf_mag_px": s1.get("best_nf_mag_px"),
                "best_nf_pct_axis": s1.get("best_nf_pct_axis"),
                "best_depth_rho": s1.get("best_depth_rho"),
                "cross_frame_dir_consistency": s1.get("cross_frame_dir_consistency"),
                "best_dynamic_outlier_ratio": s1.get("best_dynamic_outlier_ratio"),
                "best_zoom_scale_dev": s1.get("best_zoom_scale_dev"),
                "status_v2_035": s1.get("status_v2_035"),
                "status_dyn_025": s1.get("status_dyn_025"),
                "reviewed": s2.get("reviewed", False),
                "stage1_strip_ok": st.get("stage1_strip_ok", ""),
                "strip_n_valid_normals": st.get("n_valid_normals", ""),
                "strip_width_median_px": st.get("width_median_px", ""),
                "strip_width_p25_px": st.get("width_p25_px", ""),
                "strip_width_p75_px": st.get("width_p75_px", ""),
                "strip_width_p90_px": st.get("width_p90_px", ""),
                "strip_width_err_est_px": st.get("width_err_est_px", ""),
                "strip_unique_area_px": st.get("unique_area_px", ""),
                "strip_unique_area_pct": st.get("unique_area_pct", ""),
                "stage2_status": s2.get("stage2_status", "not_reviewed"),
                "n_verify_total": s2.get("n_verify_total", ""),
                "n_verify_same_side": s2.get("n_verify_same_side", ""),
                "n_verify_align_ok": s2.get("n_verify_align_ok", ""),
                "n_verify_pass_all": s2.get("n_verify_pass_all", ""),
                "n_verify_fail_all": s2.get("n_verify_fail_all", ""),
                "n_verify_pass_same_side": s2.get("n_verify_pass_same_side", ""),
                "n_verify_fail_same_side": s2.get("n_verify_fail_same_side", ""),
                "same_side_med_bg_mad": s2.get("same_side_med_bg_mad", ""),
                "same_side_med_strip_zncc": s2.get("same_side_med_strip_zncc", ""),
                "same_side_med_strip_mad": s2.get("same_side_med_strip_mad", ""),
                "stage2_reason": s2.get("reason", ""),
            })

    # Clean up temporary mp4 scratch dir
    if tmp_dir.exists():
        for p in tmp_dir.glob("*"):
            try:
                p.unlink()
            except Exception:
                pass
        try:
            tmp_dir.rmdir()
        except Exception:
            pass

    elapsed = round(time.perf_counter() - t_start, 2)
    print(f"[AG-02B] Complete in {elapsed}s. CSV written to {csv_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="AG-02B Holdout Verification Pipeline")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=AG02B_ROOT / "config_ag02b_frozen.json")
    parser.add_argument("--out-root", type=Path, default=AG02B_ROOT)
    args = parser.parse_args()
    run_all(args.manifest, args.config, args.out_root)


if __name__ == "__main__":
    main()
