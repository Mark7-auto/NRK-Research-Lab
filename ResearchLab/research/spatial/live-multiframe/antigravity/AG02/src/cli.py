"""CLI entrypoint for AG-02 Live Photo Parallax & Disocclusion Analyzer."""
from __future__ import annotations

import argparse
import copy
import csv
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch

from .analyzer import DEFAULT_CONFIG, analyze_single_sample, classify_sample
from .container import FFMPEG_DEFAULT, decode_selected_native_frames, sha256_file
from .depth_cue import DEFAULT_CACHE_DIR, LocalDepthCue
from .disocclusion import verify_disoccluded_background
from .geometry import analyze_frame_pair_geometry
from .tracking import detect_grid_features, track_bidirectional
from .visualize import save_sample_comparison_figure

AG02_ROOT = Path(r"G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02")
RAW_DIR = Path(r"G:\NRK-Spatial\ML-SHARP\test-library\live-raw")
MANIFEST_PATH = RAW_DIR / "live_manifest.json"
DEBUG6_IDS = ["LP-25", "LP-26", "LP-27", "LP-29", "LP-30", "LP-31"]


CSV_COLUMNS = [
    "id",
    "split",
    "decoded_ok",
    "status",
    "disocc_status",
    "native_w",
    "native_h",
    "watermark_crop_frac",
    "rotation_deg",
    "duration_s",
    "n_frames_total",
    "ref_idx",
    "ref_ts_s",
    "best_idx",
    "best_ts_s",
    "best_dt_s",
    "verify_idx",
    "verify_ts_s",
    "n_detected_ref",
    "best_n_tracks",
    "best_spatial_coverage_16",
    "best_flow_med_px",
    "best_static_h_med_px",
    "best_static_h_p90_px",
    "best_static_f_med_px",
    "best_gric_diff",
    "best_nf_mag_px",
    "best_nf_pct_w",
    "best_nf_pct_h",
    "best_nf_pct_axis",
    "best_depth_rho",
    "best_loo_ratio",
    "cross_frame_dir_consistency",
    "best_dynamic_outlier_ratio",
    "best_parallax_cells_16",
    "best_zoom_scale_dev",
    "disocc_verified_rois",
    "disocc_bg_mad",
    "disocc_verify_zncc",
    "disocc_verify_mad",
    "elapsed_s",
    "reasons",
]


def load_manifest(path: Path = MANIFEST_PATH) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data["samples"])


def load_config(cfg_path: Path | None) -> dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if cfg_path is not None and cfg_path.is_file():
        cfg.update(json.loads(cfg_path.read_text(encoding="utf-8")))
    return cfg


def write_results_csv(rows: list[dict[str, Any]], out_csv: Path) -> None:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        for r in rows:
            row = {k: r.get(k, "") for k in CSV_COLUMNS}
            if isinstance(row.get("reasons"), list):
                row["reasons"] = "; ".join(str(x) for x in row["reasons"])
            w.writerow(row)


def run_batch(
    mode: str,
    cfg: dict[str, Any],
    out_root: Path,
    run_disocc_for: str = "candidates_and_top_uncertain",
) -> list[dict[str, Any]]:
    samples = load_manifest()
    if mode == "debug6":
        samples = [s for s in samples if s["id"] in DEBUG6_IDS]

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[AG02] mode={mode}, n_samples={len(samples)}, device={device}")
    depth_cue = LocalDepthCue(DEFAULT_CACHE_DIR, device=device)

    tmp_dir = out_root / "_tmp"
    per_frame_dir = out_root / "outputs" / "per_frame"
    per_frame_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    for s in samples:
        res = analyze_single_sample(
            s, raw_dir=RAW_DIR, tmp_dir=tmp_dir, cfg=cfg, depth_cue=depth_cue, device=device
        )
        res["split"] = "debug6" if s["id"] in DEBUG6_IDS else "holdout25"
        res["disocc_status"] = "not_run"
        res["disocc_verified_rois"] = 0
        res["disocc_bg_mad"] = ""
        res["disocc_verify_zncc"] = ""
        res["disocc_verify_mad"] = ""

        # Save per-frame metrics
        pf_path = per_frame_dir / f"{s['id']}_per_frame.json"
        pf_path.write_text(json.dumps(res["per_frame"], indent=2, ensure_ascii=False), encoding="utf-8")

        results.append(res)
        print(
            f"  {res['id']} [{res['split']:9s}] status={res['status']:13s} "
            f"nf={res.get('best_nf_pct_axis',0):5.2f}% ({res.get('best_nf_mag_px',0):4.1f}px) "
            f"h_p90={res.get('best_static_h_p90_px',0):4.1f}px gric={res.get('best_gric_diff',0):7.1f} "
            f"rho={res.get('best_depth_rho',0):+.2f} loo={res.get('best_loo_ratio',0):.2f} "
            f"dir={res.get('cross_frame_dir_consistency',0):.2f} dyn={res.get('best_dynamic_outlier_ratio',0)*100:4.1f}% "
            f"({res.get('elapsed_s',0):.1f}s)"
        )

    # Disocclusion verification on promising candidates (+ top uncertain for counterexamples)
    if mode == "full31" and run_disocc_for != "none":
        sample_map = {s["id"]: s for s in samples}
        to_check = [r for r in results if r["status"] == "candidate"]
        uncertain_top = sorted(
            [r for r in results if r["status"] == "uncertain"],
            key=lambda r: -float(r.get("best_nf_pct_axis", 0.0)),
        )[:4]
        not_suit_counter = sorted(
            [r for r in results if r["status"] == "not_suitable" and r["decoded_ok"]],
            key=lambda r: -float(r.get("best_flow_med_px", 0.0)),
        )[:2]

        check_ids = []
        for r in to_check + uncertain_top + not_suit_counter:
            if r["id"] not in check_ids and r.get("best_idx") is not None:
                check_ids.append(r["id"])

        print(f"\n[AG02] Running native-res disocclusion verification on {len(check_ids)} samples: {check_ids}")
        disocc_details: dict[str, Any] = {}
        fig_dir = out_root / "figures"

        for sid in check_ids:
            r = next(x for x in results if x["id"] == sid)
            s = sample_map[sid]
            idxs = [r["ref_idx"], r["best_idx"]]
            if r["verify_idx"] is not None:
                idxs.append(r["verify_idx"])

            nat = decode_selected_native_frames(RAW_DIR / s["file"], idxs, tmp_dir=tmp_dir)
            if r["ref_idx"] not in nat or r["best_idx"] not in nat:
                r["disocc_status"] = "native_decode_failed"
                continue

            ref_rgb = nat[r["ref_idx"]]
            best_rgb = nat[r["best_idx"]]
            ver_rgb = nat.get(r["verify_idx"]) if r["verify_idx"] is not None else None

            wm_frac = float(r.get("watermark_crop_frac", 0.0))
            if wm_frac > 0.0:
                cut_h = int(round(ref_rgb.shape[0] * (1.0 - wm_frac)))
                ref_rgb = ref_rgb[:cut_h, :, :].copy()
                best_rgb = best_rgb[:cut_h, :, :].copy()
                if ver_rgb is not None:
                    ver_rgb = ver_rgb[:cut_h, :, :].copy()

            inv_d_nat = depth_cue.predict_inv_depth(ref_rgb)
            scale_x = ref_rgb.shape[1] / max(1.0, float(r["dec_w"]))
            scale_y = ref_rgb.shape[0] / max(1.0, float(r["dec_h"]))
            nf_nat = (r["best_nf_vec_px"][0] * scale_x, r["best_nf_vec_px"][1] * scale_y)

            dv = verify_disoccluded_background(
                ref_rgb, best_rgb, ver_rgb, inv_d_nat, nf_nat, device=device
            )
            r["disocc_status"] = dv["status"]
            r["disocc_verified_rois"] = dv.get("n_verified_rois", 0)
            top_roi = dv["top_rois"][0] if dv.get("top_rois") else None
            if top_roi is not None:
                r["disocc_bg_mad"] = top_roi["bg_align_mad"]
                r["disocc_verify_zncc"] = top_roi["verify_zncc"] if top_roi["verify_zncc"] is not None else ""
                r["disocc_verify_mad"] = top_roi["verify_mad"] if top_roi["verify_mad"] is not None else ""

            disocc_details[sid] = {
                k: v for k, v in dv.items() if k not in ("best_warp", "verify_warp", "diff_ref_best")
            }
            print(
                f"  [Disocc] {sid} ({r['status']}): {dv['status']} | verified_rois={r['disocc_verified_rois']} "
                f"| bg_mad={r['disocc_bg_mad']} | ver_zncc={r['disocc_verify_zncc']} | ver_mad={r['disocc_verify_mad']}"
            )

            # Generate comparison figure for this sample
            if "best_warp" in dv:
                # Recompute tracks at native res (downscaled 0.5x for clean arrows)
                ref_g = (0.299 * ref_rgb[..., 0] + 0.587 * ref_rgb[..., 1] + 0.114 * ref_rgb[..., 2]).astype(np.float32) / 255.0
                best_g = (0.299 * best_rgb[..., 0] + 0.587 * best_rgb[..., 1] + 0.114 * best_rgb[..., 2]).astype(np.float32) / 255.0
                p0_nat = detect_grid_features(ref_g, grid_rows=6, grid_cols=6, max_per_cell=8, device=device)
                tr_nat = track_bidirectional(ref_g, best_g, p0_nat, levels=5, win_radius=6, max_fb_err_px=0.8, min_zncc=0.78, device=device)
                geo_nat = analyze_frame_pair_geometry(tr_nat["pts0"], tr_nat["pts1"], ref_rgb.shape[1], ref_rgb.shape[0])
                roi_box = top_roi["roi_xyxy"] if top_roi is not None else None
                meta_fig = dict(r)
                if top_roi is not None:
                    meta_fig["disocc_note"] = f"bgMAD={top_roi['bg_align_mad']} verZNCC={top_roi['verify_zncc']} ({dv['status']})"
                else:
                    meta_fig["disocc_note"] = dv["status"]

                save_sample_comparison_figure(
                    fig_dir / f"{sid}_{r['status']}_{dv['status']}.png",
                    sample_id=sid,
                    status=r["status"],
                    ref_rgb=ref_rgb,
                    best_rgb=best_rgb,
                    verify_rgb=ver_rgb,
                    best_warp=dv["best_warp"],
                    verify_warp=dv.get("verify_warp"),
                    diff_ref_best=dv["diff_ref_best"],
                    pts0=tr_nat["pts0"] if geo_nat.get("valid") else np.zeros((0, 2)),
                    res_vec=geo_nat["res_vec"] if geo_nat.get("valid") else np.zeros((0, 2)),
                    static_mask=geo_nat["static_mask"] if geo_nat.get("valid") else np.zeros((0,), dtype=bool),
                    meta=meta_fig,
                    roi_xyxy=roi_box,
                )

        (out_root / "outputs" / "full31" / "disocclusion_details.json").parent.mkdir(parents=True, exist_ok=True)
        (out_root / "outputs" / "full31" / "disocclusion_details.json").write_text(
            json.dumps(disocc_details, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    # Save JSON + CSV
    sub = "debug6" if mode == "debug6" else "full31"
    out_dir = out_root / "outputs" / sub
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_clean = [{k: v for k, v in r.items() if k != "per_frame"} for r in results]
    (out_dir / f"AG02_{sub}_summary.json").write_text(
        json.dumps(summary_clean, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    write_results_csv(summary_clean, out_dir / f"AG02_{sub}_results.csv")
    if mode == "full31":
        write_results_csv(summary_clean, out_root / "AG02_RESULTS.csv")

    return summary_clean


def run_sensitivity(summary_json: Path, cfg: dict[str, Any], out_dir: Path) -> None:
    rows = json.loads(summary_json.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    variants = [
        ("baseline_frozen", {}),
        ("nf_pct_minus25", {"candidate_min_nf_pct_axis": cfg["candidate_min_nf_pct_axis"] * 0.75}),
        ("nf_pct_plus25", {"candidate_min_nf_pct_axis": cfg["candidate_min_nf_pct_axis"] * 1.25}),
        ("h_p90_minus25", {"candidate_min_h_p90_px": cfg["candidate_min_h_p90_px"] * 0.75}),
        ("h_p90_plus25", {"candidate_min_h_p90_px": cfg["candidate_min_h_p90_px"] * 1.25}),
        ("depth_rho_0.20", {"candidate_min_depth_rho": 0.20}),
        ("depth_rho_0.40", {"candidate_min_depth_rho": 0.40}),
        ("dir_cons_0.60", {"candidate_min_dir_consistency": 0.60}),
        ("dir_cons_0.80", {"candidate_min_dir_consistency": 0.80}),
        ("dyn_max_0.45", {"candidate_max_dynamic_ratio": 0.45}),
        ("dyn_max_0.25", {"candidate_max_dynamic_ratio": 0.25}),
    ]
    base_map = {}
    report = []
    for name, overrides in variants:
        c2 = copy.deepcopy(cfg)
        c2.update(overrides)
        counts = {"candidate": 0, "uncertain": 0, "not_suitable": 0, "decode_failed": 0}
        cur_map = {}
        for r in rows:
            st, _ = classify_sample(r, c2)
            counts[st] += 1
            cur_map[r["id"]] = st
        if name == "baseline_frozen":
            base_map = cur_map
        changed = [sid for sid in cur_map if cur_map[sid] != base_map[sid]]
        report.append({"variant": name, "overrides": overrides, "counts": counts, "changed_ids": changed})
        print(f"  [Sens] {name:18s} -> {counts} | changed({len(changed)}): {changed}")

    (out_dir / "sensitivity_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="AG-02 Live Photo Parallax & Disocclusion Analyzer")
    parser.add_argument("--mode", choices=["debug6", "full31", "sensitivity"], required=True)
    parser.add_argument("--config", type=Path, default=AG02_ROOT / "config_v1_frozen.json")
    parser.add_argument("--out-root", type=Path, default=AG02_ROOT)
    args = parser.parse_args()

    cfg = load_config(args.config if args.config.is_file() else None)
    if args.mode in ("debug6", "full31"):
        run_batch(args.mode, cfg, args.out_root)
    elif args.mode == "sensitivity":
        run_sensitivity(
            args.out_root / "outputs" / "full31" / "AG02_full31_summary.json",
            cfg,
            args.out_root / "outputs" / "sensitivity",
        )


if __name__ == "__main__":
    main()
