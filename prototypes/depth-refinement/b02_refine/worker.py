import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

from . import algorithms, config, io_utils, metrics, visualize


def run_one(args):
    run_dir = Path(args.run_dir)
    params = io_utils.load_json(run_dir / "params.json")
    sample_id = args.sample_id
    algo_id = args.algo
    sp = params["samples"][sample_id]
    t_start = time.perf_counter()
    sample = io_utils.load_sample(sample_id, args.b01_run_dir)
    rgb = io_utils.load_rgb(sample["input_path"], sp["input_width"], sp["input_height"])
    load_ms = (time.perf_counter() - t_start) * 1000.0
    ws_after_load, _peak_load = io_utils.memory_mb()
    t0 = time.perf_counter()
    out = algorithms.apply_algorithm(algo_id, sample["aligned"], sample["raw"], rgb, sp)
    algo_ms = (time.perf_counter() - t0) * 1000.0
    ws_after_algo, peak_after_algo = io_utils.memory_mb()
    t1 = time.perf_counter()
    m = metrics.compute_metrics(sample["aligned"], out, rgb, sp["filter_lo"], sp["filter_hi"], sp["rois"])
    metrics_ms = (time.perf_counter() - t1) * 1000.0
    roi_png_ms = 0.0
    if args.save_roi:
        t2 = time.perf_counter()
        visualize.save_roi_crops(run_dir, sample_id, rgb, out, sp["rois"], sp["viz_lo"], sp["viz_hi"], algo_id)
        roi_png_ms = (time.perf_counter() - t2) * 1000.0
    float_ckpt = None
    if args.save_float:
        ckpt_dir = run_dir / "refined"
        ckpt_dir.mkdir(parents=True, exist_ok=True)
        float_ckpt = ckpt_dir / f"{config.SAMPLE_DIRS[sample_id]}__{algo_id}.npy"
        np.save(float_ckpt, out.astype(np.float32, copy=False))
    ws_final, peak_final = io_utils.memory_mb()
    result = {
        "sample_id": sample_id,
        "sample_dir": config.SAMPLE_DIRS[sample_id],
        "input_file": sample["run"]["sample_file"],
        "input_width": sp["input_width"],
        "input_height": sp["input_height"],
        "algo_id": algo_id,
        "algo_name": config.ALGORITHM_NAMES[algo_id],
        "load_ms": load_ms,
        "algo_ms": algo_ms,
        "metrics_ms": metrics_ms,
        "roi_png_ms": roi_png_ms,
        "total_worker_ms": (time.perf_counter() - t_start) * 1000.0,
        "working_set_after_load_mb": ws_after_load,
        "working_set_after_algo_mb": ws_after_algo,
        "peak_ws_after_load_mb": _peak_load,
        "peak_ws_after_algo_mb": peak_after_algo,
        "working_set_final_mb": ws_final,
        "peak_ws_final_mb": peak_final,
        "float_checkpoint": str(float_ckpt) if float_ckpt else None,
        "metrics": m,
        "metrics_scope": "full aligned resolution; local variance uses 7x7 box; edge overlap uses top-5% gradient magnitudes; not an accuracy ground truth",
    }
    print("@@RESULT@@" + json.dumps(result, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample-id", required=True, choices=config.SAMPLE_IDS)
    parser.add_argument("--algo", required=True, choices=config.ALGORITHM_IDS)
    parser.add_argument("--b01-run-dir", required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--save-roi", action="store_true")
    parser.add_argument("--save-float", action="store_true")
    args = parser.parse_args()
    run_one(args)


if __name__ == "__main__":
    main()
