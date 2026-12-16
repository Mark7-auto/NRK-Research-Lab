"""Batch runner and per-sample B-01 experiment records."""
from __future__ import annotations

import csv
import datetime
import json
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch

from . import imaging
from .estimator import (
    DepthEstimator,
    DEFAULT_MODEL_DIR,
    process_memory_mb,
    read_model_manifest,
)

DEFAULT_LIBRARY_DIR = Path(r"G:\NRK-Spatial\ML-SHARP\test-library")
DEFAULT_OUTPUT_ROOT = Path(r"G:\NRK-Spatial\ResearchLab\outputs\b01-depth")
REQUIRED_SAMPLES = ["10", "02", "06", "19", "20", "09"]
REQUIRED_RUN_KEYS = [
    "sample_id", "input_sha256", "input_width", "input_height", "exif_orientation",
    "model_name", "model_revision", "model_sha256", "model_license",
    "inference_device", "gpu_name", "driver_version", "pytorch_version",
    "transformers_version", "cuda_runtime_version", "precision",
    "preprocess_config", "actual_model_input_shape", "raw_depth_shape",
    "aligned_depth_shape", "depth_dtype", "depth_min", "depth_max", "depth_mean",
    "depth_std", "depth_percentiles", "nan_count", "inf_count",
    "normalization_method", "depth_direction", "model_load_ms", "preprocess_ms",
    "inference_ms", "postprocess_ms", "export_ms", "total_ms", "peak_ram_mb",
    "peak_vram_allocated_mb", "peak_vram_reserved_mb", "output_file_sizes",
    "warnings", "status",
]


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _mb(value_bytes: int | float) -> float:
    return float(value_bytes) / (1024 * 1024)


def prepare_run_dir(root: Path, run_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", run_id) or run_id in (".", ".."):
        raise ValueError(f"invalid run_id: {run_id!r}")
    run_dir = Path(root) / run_id
    if run_dir.exists() and any(run_dir.iterdir()):
        raise FileExistsError(f"run directory already exists and is not empty: {run_dir}")
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def resolve_samples(library_dir: Path, ids: list[str]) -> list[dict]:
    manifest_path = Path(library_dir) / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = {str(e.get("id")): e for e in manifest.get("images", [])}
    resolved = []
    for sid in ids:
        sid = str(sid)
        if sid not in entries:
            raise KeyError(f"sample id {sid!r} not found in {manifest_path}")
        e = entries[sid]
        source = Path(library_dir) / e["file"]
        if not source.exists():
            raise FileNotFoundError(f"sample file missing: {source}")
        actual = imaging.sha256_file(source)
        if e.get("sha256") and actual.lower() != str(e["sha256"]).lower():
            raise RuntimeError(
                f"sample {sid} SHA mismatch against manifest: {actual} vs {e['sha256']}"
            )
        resolved.append({"id": sid, "entry": e, "path": source, "manifest": manifest_path})
    return resolved


def _worst(values):
    vals = [v for v in values if isinstance(v, (int, float))]
    return max(vals) if vals else None


def run_one(
    estimator: DepthEstimator,
    sample: dict,
    library_dir: Path,
    run_dir: Path,
    target_size: int | None,
    repeats: int,
):
    entry = sample["entry"]
    sid = sample["id"]
    sample_id = Path(entry["file"]).stem
    sample_dir = run_dir / sample_id
    if sample_dir.exists() and any(sample_dir.iterdir()):
        raise FileExistsError(f"sample directory already exists: {sample_dir}")
    sample_dir.mkdir(parents=True, exist_ok=True)
    src = sample["path"]
    started = utc_now()
    wall0 = time.perf_counter()

    sha_before = imaging.sha256_file(src)
    if entry.get("sha256") and sha_before.lower() != str(entry["sha256"]).lower():
        raise RuntimeError(f"input changed before run: {src}")
    img, raw_w, raw_h, orientation, width, height = imaging.load_rgb_with_exif(src)

    if estimator.device.type == "cuda":
        torch.cuda.reset_peak_memory_stats()
    pixel_values, preprocess_ms, h2d_ms, preprocess_cfg = estimator.preprocess(img, target_size)
    model_input_shape = list(pixel_values.shape)

    inference_runs = []
    raw_cpu_list = []
    first_raw_tensor = None
    for i in range(1 + max(0, int(repeats))):
        result = estimator.forward(pixel_values)
        inference_runs.append(float(result.ms))
        if i == 0:
            first_raw_tensor = result.raw_tensor
        arr = result.raw_tensor.detach().float().cpu().numpy()
        if arr.ndim == 3:
            arr = arr[0]
        raw_cpu_list.append(np.ascontiguousarray(arr, dtype=np.float32))
    repeat_diffs = [float(np.max(np.abs(a - raw_cpu_list[0]))) for a in raw_cpu_list[1:]]
    repeat_max_abs_diff = max(repeat_diffs) if repeat_diffs else 0.0

    if repeats > 0:
        warm = inference_runs[1:]
    else:
        warm = inference_runs
    inference_median = float(np.median(warm))
    inference_min = float(np.min(warm))
    inference_max = float(np.max(warm))

    if estimator.device.type == "cuda":
        peak_alloc = torch.cuda.max_memory_allocated() / (1024 * 1024)
        peak_reserved = torch.cuda.max_memory_reserved() / (1024 * 1024)
    else:
        peak_alloc = None
        peak_reserved = None

    raw, aligned, postprocess_ms = estimator.postprocess(first_raw_tensor, (height, width))
    if raw.shape != tuple(model_input_shape[2:]):
        raise RuntimeError(
            f"model output shape {raw.shape} does not match model input spatial shape {model_input_shape[2:]}"
        )
    raw = np.ascontiguousarray(raw, dtype=np.float32)
    aligned = np.ascontiguousarray(aligned, dtype=np.float32)

    raw_path = sample_dir / "depth_raw.npy"
    aligned_path = sample_dir / "depth_aligned.npy"
    t_export = time.perf_counter()
    np.save(raw_path, raw)
    np.save(aligned_path, aligned)
    norm, norm_meta = imaging.normalize_depth(raw)
    viz_files = imaging.save_visualizations(
        sample_dir,
        sample_id,
        img,
        aligned,
        norm_meta,
        extra_header=f"model input {model_input_shape[2]}x{model_input_shape[3]}",
    )
    export_ms = (time.perf_counter() - t_export) * 1000.0
    output_file_sizes = {
        "depth_raw.npy": raw_path.stat().st_size,
        "depth_aligned.npy": aligned_path.stat().st_size,
        **viz_files,
    }

    finite = raw[np.isfinite(raw)]
    if finite.size == 0:
        raise RuntimeError("raw depth contains no finite values")
    stats = {
        "depth_min": float(finite.min()),
        "depth_max": float(finite.max()),
        "depth_mean": float(finite.mean()),
        "depth_std": float(finite.std()),
        "depth_percentiles": {
            f"p{p}": float(np.percentile(finite, p)) for p in (1, 5, 25, 50, 75, 95, 99)
        },
        "nan_count": int(np.isnan(raw).sum()),
        "inf_count": int(np.isinf(raw).sum()),
    }
    aligned_finite = aligned[np.isfinite(aligned)]
    aligned_stats = {
        "aligned_depth_min": float(aligned_finite.min()),
        "aligned_depth_max": float(aligned_finite.max()),
        "aligned_depth_mean": float(aligned_finite.mean()),
        "aligned_depth_std": float(aligned_finite.std()),
    }

    sha_after = imaging.sha256_file(src)
    if sha_after != sha_before:
        raise RuntimeError(f"input changed during run: {src}")

    env = estimator.env
    mem = process_memory_mb()
    total_ms = preprocess_ms + h2d_ms + inference_median + postprocess_ms + export_ms
    warnings = [
        "Depth Anything V2 output is relative (inverse) depth, not metric distance.",
        "Visualization images clip to raw p1/p99 and map linearly; raw .npy is untouched model output.",
        "Peak VRAM is torch allocator peak (allocated/reserved), CUDA context overhead excluded.",
    ]
    if repeats > 0:
        warnings.append(
            f"Timed {len(warm)} warmed repeat(s) after one initial inference; max |repeat - first| = {repeat_max_abs_diff:.6g}."
        )
    if estimator.device.type == "cpu":
        warnings.append("CPU run: CUDA VRAM fields are null by design.")
    if norm_meta["fallback_minmax_used"]:
        warnings.append("Percentile bounds collapsed; fell back to raw min/max for visualization.")

    row = {
        "sample_id": sample_id,
        "manifest_id": sid,
        "sample_file": str(src),
        "input_sha256": sha_before,
        "input_width": int(width),
        "input_height": int(height),
        "exif_orientation": int(orientation),
        "raw_file_width": int(raw_w),
        "raw_file_height": int(raw_h),
        "input_bytes": int(src.stat().st_size),
        "model_name": estimator.model_meta["model_name"],
        "model_revision": estimator.model_meta["model_revision"],
        "model_sha256": estimator.model_meta["model_sha256"],
        "model_license": estimator.model_meta["model_license"],
        "inference_device": estimator.device.type,
        "device_string": str(estimator.device),
        "gpu_name": env.get("gpu_name"),
        "driver_version": env.get("driver_version"),
        "pytorch_version": env.get("pytorch_version"),
        "transformers_version": env.get("transformers_version"),
        "cuda_runtime_version": env.get("cuda_runtime_version"),
        "precision": "fp32",
        "preprocess_config": preprocess_cfg,
        "actual_model_input_shape": model_input_shape,
        "raw_depth_shape": list(raw.shape),
        "aligned_depth_shape": list(aligned.shape),
        "depth_dtype": str(raw.dtype),
        "depth_min": stats["depth_min"],
        "depth_max": stats["depth_max"],
        "depth_mean": stats["depth_mean"],
        "depth_std": stats["depth_std"],
        "depth_percentiles": stats["depth_percentiles"],
        "nan_count": stats["nan_count"],
        "inf_count": stats["inf_count"],
        "normalization_method": norm_meta["method"],
        "normalization_bounds": norm_meta,
        "depth_direction": imaging.DEPTH_DIRECTION,
        "resize_method": "bicubic, align_corners=False (processor.post_process_depth_estimation)",
        "model_load_ms": estimator.load_ms,
        "model_load_detail": estimator.load_detail,
        "preprocess_ms": preprocess_ms,
        "h2d_ms": h2d_ms,
        "inference_ms": inference_median,
        "inference_first_ms": inference_runs[0],
        "inference_repeat_ms": warm if repeats > 0 else [],
        "inference_repeat_count": max(0, int(repeats)),
        "inference_median_ms": inference_median,
        "inference_min_ms": inference_min,
        "inference_max_ms": inference_max,
        "repeat_max_abs_diff": repeat_max_abs_diff,
        "postprocess_ms": postprocess_ms,
        "export_ms": export_ms,
        "total_ms": total_ms,
        "total_including_load_ms": estimator.load_ms + total_ms,
        "peak_ram_mb": mem["peak_working_set_mb"],
        "working_set_mb": mem["working_set_mb"],
        "peak_vram_allocated_mb": peak_alloc,
        "peak_vram_reserved_mb": peak_reserved,
        "output_file_sizes": output_file_sizes,
        "warnings": warnings,
        "status": "ok",
        "started_at_utc": started,
        "finished_at_utc": utc_now(),
        "wall_ms": (time.perf_counter() - wall0) * 1000.0,
        **aligned_stats,
        "target_size_override": target_size,
    }
    missing = [k for k in REQUIRED_RUN_KEYS if k not in row]
    if missing:
        raise RuntimeError(f"run.json missing required keys: {missing}")
    (sample_dir / "run.json").write_text(
        json.dumps(row, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return row, pixel_values


def _csv_row(row: dict) -> dict:
    return {
        "sample_id": row["sample_id"],
        "status": row["status"],
        "inference_device": row["inference_device"],
        "input_width": row["input_width"],
        "input_height": row["input_height"],
        "exif_orientation": row["exif_orientation"],
        "target_size_override": row["target_size_override"],
        "actual_model_input_shape": "x".join(str(x) for x in row["actual_model_input_shape"]),
        "raw_depth_shape": "x".join(str(x) for x in row["raw_depth_shape"]),
        "model_load_ms": round(row["model_load_ms"], 3),
        "preprocess_ms": round(row["preprocess_ms"], 3),
        "h2d_ms": round(row["h2d_ms"], 3),
        "inference_first_ms": round(row["inference_first_ms"], 3),
        "inference_ms": round(row["inference_ms"], 3),
        "inference_min_ms": round(row["inference_min_ms"], 3),
        "inference_max_ms": round(row["inference_max_ms"], 3),
        "postprocess_ms": round(row["postprocess_ms"], 3),
        "export_ms": round(row["export_ms"], 3),
        "total_ms": round(row["total_ms"], 3),
        "total_including_load_ms": round(row["total_including_load_ms"], 3),
        "peak_ram_mb": None if row["peak_ram_mb"] is None else round(row["peak_ram_mb"], 1),
        "peak_vram_allocated_mb": None if row["peak_vram_allocated_mb"] is None else round(row["peak_vram_allocated_mb"], 1),
        "peak_vram_reserved_mb": None if row["peak_vram_reserved_mb"] is None else round(row["peak_vram_reserved_mb"], 1),
        "depth_min": row["depth_min"],
        "depth_max": row["depth_max"],
        "depth_mean": round(row["depth_mean"], 6),
        "depth_std": round(row["depth_std"], 6),
        "repeat_max_abs_diff": row["repeat_max_abs_diff"],
        "output_file_bytes_total": sum(row["output_file_sizes"].values()),
        "raw_depth_bytes": row["output_file_sizes"].get("depth_raw.npy"),
        "output_samples_dir": str(Path(row["sample_file"]).parent),
    }


def run_suite(
    samples: list[str],
    run_id: str,
    target_size: int | None = None,
    device: str = "auto",
    repeats: int = 3,
    model_dir: str | Path = DEFAULT_MODEL_DIR,
    library_dir: str | Path = DEFAULT_LIBRARY_DIR,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
) -> dict:
    output_root = Path(output_root)
    library_dir = Path(library_dir)
    run_dir = prepare_run_dir(output_root, run_id)
    started = utc_now()
    t_start = time.perf_counter()
    estimator = DepthEstimator(model_dir, device=device, verify=True)
    resolved = resolve_samples(library_dir, samples)
    rows: list[dict] = []
    pixel_cache: list[tuple[str, torch.Tensor]] = []
    failures: list[dict] = []
    for sample in resolved:
        try:
            row, pv = run_one(
                estimator, sample, library_dir, run_dir, target_size, repeats
            )
            rows.append(row)
            pixel_cache.append((row["sample_id"], pv))
        except Exception as exc:
            sid = Path(sample["entry"]["file"]).stem
            sdir = run_dir / sid
            sdir.mkdir(parents=True, exist_ok=True)
            failed = {
                "sample_id": sid,
                "manifest_id": sample["id"],
                "status": "failed",
                "error": f"{type(exc).__name__}: {exc}",
                "warnings": [],
                "started_at_utc": started,
                "finished_at_utc": utc_now(),
            }
            (sdir / "run.json").write_text(
                json.dumps(failed, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            failures.append(failed)

    batch = None
    if pixel_cache:
        batch = estimator.measure_sequence([pv for _, pv in pixel_cache])

    ended = utc_now()
    total_wall_ms = (time.perf_counter() - t_start) * 1000.0
    cold_first = rows[0]["inference_first_ms"] if rows else None
    summary = {
        "run_id": run_id,
        "run_dir": str(run_dir),
        "started_at_utc": started,
        "finished_at_utc": ended,
        "status": "ok" if not failures else "partial",
        "samples_requested": list(samples),
        "samples_ok": [r["sample_id"] for r in rows],
        "samples_failed": failures,
        "target_size_override": target_size,
        "repeats": repeats,
        "device_requested": device,
        "inference_device": estimator.device.type,
        "model": estimator.model_meta,
        "model_load_ms": estimator.load_ms,
        "model_load_detail": estimator.load_detail,
        "cold_first_inference_ms": cold_first,
        "continuous_batch": batch,
        "total_wall_ms": total_wall_ms,
        "environment": estimator.env,
        "peak_ram_mb": process_memory_mb()["peak_working_set_mb"],
        "peak_vram_allocated_mb": (
            torch.cuda.max_memory_allocated() / (1024 * 1024)
            if estimator.device.type == "cuda" else None
        ),
        "peak_vram_reserved_mb": (
            torch.cuda.max_memory_reserved() / (1024 * 1024)
            if estimator.device.type == "cuda" else None
        ),
        "per_sample": [
            {k: v for k, v in r.items() if k in (
                "sample_id", "input_width", "input_height", "actual_model_input_shape",
                "model_load_ms", "preprocess_ms", "h2d_ms", "inference_first_ms",
                "inference_ms", "inference_min_ms", "inference_max_ms", "postprocess_ms",
                "export_ms", "total_ms", "peak_ram_mb", "peak_vram_allocated_mb",
                "peak_vram_reserved_mb", "raw_depth_shape", "aligned_depth_shape",
                "depth_min", "depth_max", "depth_mean", "depth_std", "repeat_max_abs_diff",
            )}
            for r in rows
        ],
    }
    (run_dir / "run_meta.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    csv_path = run_dir / "performance_summary.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        if rows:
            writer = csv.DictWriter(f, fieldnames=list(_csv_row(rows[0]).keys()))
            writer.writeheader()
            for r in rows:
                writer.writerow(_csv_row(r))
    (run_dir / "benchmark_summary.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "model_load_ms": estimator.load_ms,
                "cold_first_inference_ms": cold_first,
                "continuous_batch": batch,
                "total_wall_ms": total_wall_ms,
                "device": estimator.device.type,
                "environment": estimator.env,
                "per_sample": summary["per_sample"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    if failures:
        raise RuntimeError(f"{len(failures)} sample(s) failed; see {run_dir}")
    return summary


def make_contact_sheet(run_dir: Path, out_path: Path) -> Path:
    """Stack comparison.png files of a run vertically with sample labels."""
    from PIL import Image, ImageDraw

    run_dir = Path(run_dir)
    sample_dirs = sorted(
        p for p in run_dir.iterdir()
        if p.is_dir() and (p / "comparison.png").exists()
    )
    if not sample_dirs:
        raise FileNotFoundError(f"no comparison.png under {run_dir}")
    target_w = 1500
    rows = []
    for sd in sample_dirs:
        im = Image.open(sd / "comparison.png").convert("RGB")
        h = max(1, int(round(im.height * target_w / im.width)))
        rows.append((sd.name, im.resize((target_w, h), Image.LANCZOS)))
    label_h = 28
    total_h = sum(im.height + label_h for _, im in rows)
    sheet = Image.new("RGB", (target_w, total_h), (20, 20, 22))
    draw = ImageDraw.Draw(sheet)
    y = 0
    for name, im in rows:
        draw.text((8, y + 4), name, fill=(240, 240, 240))
        y += label_h
        sheet.paste(im, (0, y))
        y += im.height
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return out_path
