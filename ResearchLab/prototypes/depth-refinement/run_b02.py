import argparse
import csv
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from b02_refine import config, io_utils, reprojection, visualize  # noqa: E402


def _now_id(prefix):
    return datetime.now().strftime(f"{prefix}_%Y%m%d_%H%M%S")


def build_params(b01_run_dir):
    b01_run_dir = Path(b01_run_dir)
    b01_meta = io_utils.load_json(b01_run_dir / "run_meta.json")
    params = {
        "task": "B-02 Depth Refinement & Reprojection Validation",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "b01_run_dir": str(b01_run_dir),
        "b01_run_id": b01_run_dir.name,
        "library_dir": str(config.LIBRARY_DIR),
        "budget_gib": config.BUDGET_GIB,
        "algorithms": {
            aid: {"name": config.ALGORITHM_NAMES[aid], "params": config.ALGORITHM_PARAMS[aid], "notes": config.ALGORITHM_PARAM_NOTES.get(aid, "")}
            for aid in config.ALGORITHM_IDS
        },
        "algorithm_design": {
            "normalization_for_R3_R4_R5": "Per-sample linear normalization of aligned depth using exact aligned min/max (filter_lo/filter_hi); exact inverse mapping; same per sample across R3/R4/R5.",
            "R1_R2": "Interpolate B-01 depth_raw to aligned shape with torch F.interpolate bilinear/bicubic align_corners=False (R2 should reproduce B-01 aligned up to float differences).",
            "R0": "Copy of B-01 depth_aligned.npy; no modification.",
            "common_defaults_policy": "No per-ROI or per-algorithm parameter tuning; one fixed parameter set per algorithm across all six samples.",
        },
        "metrics_definitions": {
            "mean_abs_delta_norm": "mean(|out-ref|)/ (filter_hi-filter_lo), full aligned resolution.",
            "p99_abs_delta_norm": "99th percentile of |out-ref|/(hi-lo), kthvalue.",
            "out_grad_mean": "mean gradient magnitude of normalized out depth on interior grid ((H-1)x(W-1)), central differences of forward differences; normalized depth units per pixel.",
            "local_var_out_mean": "mean 7x7 box local variance of normalized out depth (not a texture-noise-specific measure).",
            "smooth_local_depth_std_out": "mean sqrt(local variance) of out depth over pixels where RGB luma 7x7 local variance < 0.02^2 (smooth RGB regions); RGB luma in [0,1].",
            "edge_overlap_jaccard": "Jaccard overlap between top-5% depth-gradient pixels and top-5% RGB-luma-gradient pixels (thresholds kthvalue at 95%). Agreement only; NOT proof of depth correctness.",
            "edge_rgb_support": "fraction of top-5% RGB-edge pixels also in top-5% depth-edge pixels.",
            "edge_depth_support": "fraction of top-5% depth-edge pixels also in top-5% RGB-edge pixels.",
            "roi": "same metrics restricted to fixed ROI boxes in aligned pixel coordinates; same boxes for all algorithms.",
            "timing_scope": "worker algo_ms = algorithm call only; load_ms = data load; peak_ws_after_algo_mb = Windows process peak working set after algorithm before metric/PNG/save allocations; includes Python/torch/input baseline, comparable within same sample.",
        },
        "samples": {},
    }
    for sid in config.SAMPLE_IDS:
        sd = b01_run_dir / config.SAMPLE_DIRS[sid]
        run = io_utils.load_json(sd / "run.json")
        aligned = np.load(sd / "depth_aligned.npy").astype(np.float32)
        p1, p99 = np.percentile(aligned, [1, 99])
        rois = io_utils.roi_boxes(sid, int(run["input_height"]), int(run["input_width"]))
        params["samples"][sid] = {
            "sample_dir": config.SAMPLE_DIRS[sid],
            "sample_file": run["sample_file"],
            "input_width": int(run["input_width"]),
            "input_height": int(run["input_height"]),
            "raw_shape": list(run["raw_depth_shape"]),
            "aligned_shape": list(run["aligned_depth_shape"]),
            "model_revision": run.get("model_revision"),
            "input_sha256": run.get("input_sha256"),
            "filter_lo": float(aligned.min()),
            "filter_hi": float(aligned.max()),
            "viz_lo": float(p1),
            "viz_hi": float(p99),
            "depth_map": {"p1": float(p1), "p99": float(p99), "z_near": config.REPROJECTION_PARAMS["z_near"], "z_far": config.REPROJECTION_PARAMS["z_far"]},
            "rois": rois,
            "b01_run": run,
        }
    params["algorithm_params"] = config.ALGORITHM_PARAMS
    params["roi_specs"] = config.ROI_SPECS
    params["reproject"] = config.REPROJECTION_PARAMS
    params["b01_meta"] = b01_meta
    return params


def _input_hashes(sample_ids, b01_run_dir):
    out = {}
    b01_run_dir = Path(b01_run_dir)
    for sid in sample_ids:
        sd = b01_run_dir / config.SAMPLE_DIRS[sid]
        run = io_utils.load_json(sd / "run.json")
        for name, path in [
            ("input_image", config.LIBRARY_DIR / run["sample_file"]),
            ("depth_raw.npy", sd / "depth_raw.npy"),
            ("depth_aligned.npy", sd / "depth_aligned.npy"),
            ("run.json", sd / "run.json"),
        ]:
            out[f"{config.SAMPLE_DIRS[sid]}::{name}"] = io_utils.sha256_file(path)
    return out


def _csv_rows(results):
    cols = [
        "sample_id", "sample_file", "input_width", "input_height", "algo_id", "algo_name",
        "load_ms", "algo_ms", "metrics_ms", "peak_ws_after_load_mb", "peak_ws_after_algo_mb",
        "working_set_after_algo_mb", "nan_count", "inf_count", "out_min", "out_max", "out_mean", "out_std",
        "mean_abs_delta_raw", "max_abs_delta_raw", "mean_abs_delta_norm", "max_abs_delta_norm",
        "p99_abs_delta_norm", "mean_signed_delta_norm", "frac_abs_delta_norm_gt_0.001", "frac_abs_delta_norm_gt_0.01",
        "ref_grad_mean", "out_grad_mean", "out_grad_p99", "local_var_ref_mean", "local_var_out_mean",
        "smooth_region_fraction", "smooth_local_depth_std_ref", "smooth_local_depth_std_out",
        "edge_overlap_jaccard", "edge_rgb_support", "edge_depth_support",
    ]
    rows = []
    for r in results:
        m = r["metrics"]
        row = {
            "sample_id": r["sample_id"], "sample_file": r["input_file"], "input_width": r["input_width"],
            "input_height": r["input_height"], "algo_id": r["algo_id"], "algo_name": r["algo_name"],
            "load_ms": r["load_ms"], "algo_ms": r["algo_ms"], "metrics_ms": r["metrics_ms"],
            "peak_ws_after_load_mb": r["peak_ws_after_load_mb"], "peak_ws_after_algo_mb": r["peak_ws_after_algo_mb"],
            "working_set_after_algo_mb": r["working_set_after_algo_mb"],
        }
        for c in cols:
            if c in row:
                continue
            row[c] = m.get(c)
        rows.append(row)
    return cols, rows


def cmd_run(args):
    b01 = Path(args.b01_run_dir)
    methods = args.methods or config.ALGORITHM_IDS
    samples = args.samples or config.SAMPLE_IDS
    save_float = set(args.save_float or [])
    run_id = args.run_id or _now_id("b02_refine")
    for aid in methods:
        if aid not in config.ALGORITHM_IDS:
            raise ValueError(f"unknown algorithm {aid}")
    for sid in samples:
        if sid not in config.SAMPLE_IDS:
            raise ValueError(f"unknown sample {sid}")
    if not b01.exists():
        raise FileNotFoundError(f"B-01 run dir not found: {b01}")
    free_before = io_utils.disk_free_gb(b01.anchor if b01.is_absolute() else config.REPO_ROOT)
    out_root = config.B02_OUTPUT_ROOT
    run_dir = io_utils.prepare_run_dir(out_root, run_id)
    print(f"B-02 run id: {run_id}; output: {run_dir}", flush=True)
    params = build_params(b01)
    io_utils.save_json(run_dir / "params.json", params)
    hashes_before = _input_hashes(samples, b01)
    io_utils.save_json(run_dir / "input_hashes_before.json", hashes_before)
    results = []
    t_all = time.perf_counter()
    (run_dir / "results").mkdir(exist_ok=True)
    for sid in samples:
        for aid in methods:
            cmd = [
                sys.executable, "-m", "b02_refine.worker", "--sample-id", sid, "--algo", aid,
                "--b01-run-dir", str(b01), "--run-dir", str(run_dir), "--save-roi",
            ]
            if aid in save_float:
                cmd.append("--save-float")
            print(f"RUN worker {sid} {aid} ...", flush=True)
            p = subprocess.run(cmd, cwd=str(config.PROTOTYPE_ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
            if p.returncode != 0:
                print(p.stdout[-2000:], file=sys.stderr)
                print(p.stderr[-4000:], file=sys.stderr)
                raise RuntimeError(f"worker failed for {sid} {aid}: rc={p.returncode}")
            line = None
            for ln in p.stdout.splitlines():
                if ln.startswith("@@RESULT@@"):
                    line = ln[len("@@RESULT@@"):]
            if line is None:
                raise RuntimeError(f"no @@RESULT@@ for {sid} {aid}: {p.stdout[-1000:]} {p.stderr[-1000:]}")
            res = json.loads(line)
            io_utils.save_json(run_dir / "results" / f"{config.SAMPLE_DIRS[sid]}__{aid}.json", res)
            results.append(res)
            print(f"  done {sid} {aid}: algo={res['algo_ms']:.0f} ms peak={res['peak_ws_after_algo_mb']:.0f} MB", flush=True)
    hashes_after = _input_hashes(samples, b01)
    io_utils.save_json(run_dir / "input_hashes_after.json", hashes_after)
    unchanged = hashes_before == hashes_after
    io_utils.save_json(run_dir / "results.json", results)
    cols, rows = _csv_rows(results)
    with open(run_dir / "B02_ALGORITHM_COMPARISON.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for row in rows:
            w.writerow(row)
    # ROI metrics CSV (additional)
    roi_rows = []
    for r in results:
        for roi_id, rm in r["metrics"].get("roi_metrics", {}).items():
            roi_rows.append({
                "sample_id": r["sample_id"], "algo_id": r["algo_id"], "roi_id": roi_id,
                "box_xyxy": json.dumps(rm.get("box_xyxy")),
                **{k: v for k, v in rm.items() if k != "box_xyxy"},
            })
    if roi_rows:
        with open(run_dir / "B02_ROI_METRICS.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(roi_rows[0].keys()))
            w.writeheader()
            w.writerows(roi_rows)
    visualize.compose_edge_comparison(run_dir, params, config.RESEARCH_DIR / "B02_EDGE_COMPARISON.png")
    # copy params/CSV to research deliverable folder
    import shutil
    config.RESEARCH_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(run_dir / "params.json", config.RESEARCH_DIR / "B02_PARAMETERS.json")
    shutil.copy2(run_dir / "B02_ALGORITHM_COMPARISON.csv", config.RESEARCH_DIR / "B02_ALGORITHM_COMPARISON.csv")
    free_after = io_utils.disk_free_gb(b01.anchor if b01.is_absolute() else config.REPO_ROOT)
    meta = {
        "run_id": run_id, "run_dir": str(run_dir), "methods": methods, "samples": samples,
        "save_float_methods": sorted(save_float), "elapsed_ms": (time.perf_counter() - t_all) * 1000.0,
        "input_unchanged": unchanged, "disk_free_gb_before": free_before, "disk_free_gb_after": free_after,
        "budget_gib": config.BUDGET_GIB,
    }
    io_utils.save_json(run_dir / "run_meta.json", meta)
    print(f"DONE {run_id}: results={len(results)} input_unchanged={unchanged} elapsed={(time.perf_counter()-t_all):.1f}s free_before={free_before:.2f}GB free_after={free_after:.2f}GB", flush=True)


def cmd_reproject(args):
    refine_run = Path(args.refine_run)
    if not refine_run.is_absolute():
        refine_run = config.B02_OUTPUT_ROOT / refine_run
    if not refine_run.exists():
        raise FileNotFoundError(f"refine run not found: {refine_run}")
    repro_id = args.repro_id or _now_id("b02_reprojection")
    methods = args.methods or ["R0", "R3", "R4"]
    repro_dir = io_utils.prepare_run_dir(config.B02_OUTPUT_ROOT, repro_id)
    print(f"REPRO run id: {repro_id}; methods={methods}; out={repro_dir}", flush=True)
    t0 = time.perf_counter()
    reprojection.run_reprojection(refine_run, repro_dir, methods)
    print(f"REPRO done in {(time.perf_counter()-t0):.1f}s: {repro_dir}", flush=True)


def cmd_params(args):
    b01 = Path(args.b01_run_dir)
    params = build_params(b01)
    io_utils.save_json(args.out, params)
    print(f"wrote {args.out}")


def main():
    p = argparse.ArgumentParser(description="B-02 depth refinement & reprojection validation")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--b01-run-dir", default=str(config.B01_RUN_DEFAULT))
    r.add_argument("--run-id", default=None)
    r.add_argument("--methods", nargs="+", default=None)
    r.add_argument("--samples", nargs="+", default=None)
    r.add_argument("--save-float", nargs="*", default=["R3", "R4"])
    r.set_defaults(func=cmd_run)
    q = sub.add_parser("reproject")
    q.add_argument("--refine-run", required=True)
    q.add_argument("--repro-id", default=None)
    q.add_argument("--methods", nargs="+", default=["R0", "R3", "R4"])
    q.set_defaults(func=cmd_reproject)
    s = sub.add_parser("params")
    s.add_argument("--b01-run-dir", default=str(config.B01_RUN_DEFAULT))
    s.add_argument("--out", required=True)
    s.set_defaults(func=cmd_params)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
