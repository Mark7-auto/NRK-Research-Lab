"""B-02.6 experimental runner: adaptive camera, depth mapping, safe crop, sequences."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
from PIL import Image

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from b026 import core
else:
    from . import core

REPO_ROOT = core.REPO_ROOT
DEFAULT_RUN_ID = "b026_main_20261216"


def prepare_run_dir(root: Path, run_id: str, allow_existing: bool = True) -> Path:
    d = root / run_id
    if d.exists() and any(d.iterdir()) and not allow_existing:
        raise FileExistsError(f"run directory exists and is not empty: {d}")
    d.mkdir(parents=True, exist_ok=True)
    return d


def require_new_stage(out_dir: Path, filename: str, overwrite: bool) -> Path:
    p = out_dir / filename
    if p.exists() and not overwrite:
        raise FileExistsError(f"refusing to overwrite existing stage file: {p}")
    return p


def _mapping_fields(meta: dict) -> dict:
    return {
        "mapping_p_lo": meta.get("p_lo"),
        "mapping_p_hi": meta.get("p_hi"),
        "mapping_z_near": meta.get("z_near"),
        "mapping_z_far": meta.get("z_far"),
        "mapping_clip_low_fraction": meta.get("clip_low_fraction"),
        "mapping_clip_high_fraction": meta.get("clip_high_fraction"),
        "mapping_z_out_of_range_fraction": meta.get("z_out_of_range_fraction"),
        "mapping_d4_center_rel_median": meta.get("center_rel_median"),
        "mapping_anchor_target_z": meta.get("anchor_target_z"),
    }


def _anchor_fields(a: dict) -> dict:
    return {
        "anchor_strategy": a["strategy"],
        "anchor_depth": a["anchor_depth"],
        "anchor_px_x": a["anchor_pixel_x"],
        "anchor_px_y": a["anchor_pixel_y"],
        "anchor_far_saturated": a["anchor_far_saturated"],
        "anchor_near_saturated": a["anchor_near_saturated"],
        "anchor_region": a["anchor_region"],
        "anchor_valid_samples": a["anchor_valid_samples"],
        "raw_depth_median": a.get("raw_depth_median"),
    }


def evaluate_view(
    sample: dict,
    z: np.ndarray,
    mapping_id: str,
    mapping_meta: dict,
    anchor: dict,
    method: str,
    theta_deg: float,
    extra: dict,
    method_params: Optional[dict] = None,
) -> dict:
    geom = sample["geom"]
    pose = core.orbit_pose_about(np.asarray(anchor["anchor_world"], dtype=np.float64), theta_deg)
    t0 = time.perf_counter()
    res = core.render_method(method, sample["rgb"], z, geom, pose, method_params or core.DEFAULT_PARAMS)
    render_ms = (time.perf_counter() - t0) * 1000.0
    refs = core.reference_layers(z)
    motion = core.motion_stats(z, geom, pose, refs, anchor)
    metrics = core.metric_row(res)
    row = {
        "sample": sample["key"],
        "sample_dir": sample["sample_dir"],
        "method": method,
        "mapping_id": mapping_id,
        "work_w": sample["work_width"],
        "work_h": sample["work_height"],
        "b01_run_id": sample["b01_run_id"],
        "model_input_shape": json.dumps(sample["b01_run_json"].get("actual_model_input_shape", "")),
        "theta_used_deg": float(theta_deg),
        "ref_near": refs["z_near_ref"],
        "ref_far": refs["z_far_ref"],
        "ref_near_count": refs["near_count"],
        "ref_far_count": refs["far_count"],
        "render_ms": render_ms,
        "process_peak_working_set_mb": core.process_memory_peak_mb(),
        "wrong_coverage_fraction": "",
        "edge_tear": "QUALITATIVE_ONLY",
        "color_pollution": "NOT_QUANTIFIED_NO_GT",
    }
    row.update(_mapping_fields(mapping_meta))
    row.update(_anchor_fields(anchor))
    row.update(motion)
    row.update(metrics)
    row.update(extra)
    return row, res


def load_mapping_for(sample: dict, mapping_id: str):
    if mapping_id == "D0":
        z = sample["z0"]
        meta = {"mapping_id": "D0", "p_lo": sample["depth_map"]["p1"], "p_hi": sample["depth_map"]["p99"],
                "z_near": sample["depth_map"]["z_near"], "z_far": sample["depth_map"]["z_far"]}
        meta.update({
            "description": core.MAPPING_DESCRIPTIONS["D0"],
            "clip_low_fraction": float((sample["depth_work"] < meta["p_lo"]).mean()),
            "clip_high_fraction": float((sample["depth_work"] > meta["p_hi"]).mean()),
            "z_out_of_range_fraction": float(((z <= meta["z_near"] + 1e-6) | (z >= meta["z_far"] - 1e-6)).mean()),
            "finite": True,
        })
        return z, meta
    return core.apply_mapping(sample["depth_work"], mapping_id, sample["sample_params"])


def make_anchor(sample: dict, z: np.ndarray, strategy: str, mapping_meta: Optional[dict] = None) -> dict:
    zn = float(mapping_meta.get("z_near", 1.0)) if mapping_meta else 1.0
    zf = float(mapping_meta.get("z_far", 10.0)) if mapping_meta else 10.0
    a = core.compute_anchor(
        z,
        strategy,
        sample["key"],
        sample["geom"],
        sample["sample_params"],
        raw_depth=sample["depth_work"],
        roi_list=sample["roi_specs"],
        z_lo=zn,
        z_hi=zf,
    )
    return a


def fixed_views(angles: List[float]) -> List[dict]:
    return [{"view_label": f"fixed_{a:+.0f}deg", "motion_mode": "fixed_angle", "target_angle_deg": a} for a in angles]


def adaptive_views(targets: List[float]) -> List[dict]:
    out = []
    for t in targets:
        label = f"adaptive_{t*100:.2f}pct"
        out.append({"view_label": label, "motion_mode": "adaptive_parallax", "target_parallax_fraction": t, "sign": 1})
    for t in targets:
        label = f"adaptive_{t*100:.2f}pct"
        out.append({"view_label": label, "motion_mode": "adaptive_parallax", "target_parallax_fraction": t, "sign": -1})
    return out


def run_view(
    sample: dict,
    z: np.ndarray,
    mapping_id: str,
    mapping_meta: dict,
    anchor: dict,
    method: str,
    v: dict,
    experiment: str,
    stage: str,
) -> dict:
    extra = {
        "experiment": experiment,
        "stage": stage,
        "motion_mode": v["motion_mode"],
        "view_label": v["view_label"],
        "target_angle_deg": v.get("target_angle_deg", ""),
        "target_parallax_fraction": v.get("target_parallax_fraction", ""),
        "sign": v.get("sign", 1 if float(v.get("target_angle_deg", 1)) >= 0 else -1),
        "solver_reached": "",
        "solver_iters": "",
    }
    if v["motion_mode"] == "fixed_angle":
        theta = float(v["target_angle_deg"])
        extra["theta_solved_deg"] = ""
    else:
        refs = core.reference_layers(z)
        target = float(v["target_parallax_fraction"])
        sol = core.solve_theta_for_parallax(
            z, sample["geom"], np.asarray(anchor["anchor_world"], dtype=np.float64), target, refs
        )
        extra["theta_solved_deg"] = sol["theta_deg"]
        extra["solver_reached"] = sol["reached"]
        extra["solver_iters"] = sol["iters"]
        theta = float(sol["theta_deg"]) * (1 if v.get("sign", 1) > 0 else -1)
    row, _ = evaluate_view(sample, z, mapping_id, mapping_meta, anchor, method, theta, extra)
    return row


def stage_anchor(out_dir: Path, overwrite: bool, work_height: int, samples: List[str], mapping_id: str = "D0") -> Path:
    path = require_new_stage(out_dir, "stage1_anchor.csv", overwrite)
    rows = []
    for key in samples:
        sample = core.load_sample(key, work_height=work_height)
        z, mmeta = load_mapping_for(sample, mapping_id)
        views = fixed_views([-2.0, 2.0]) + adaptive_views([0.005, 0.01, 0.02])
        for strategy in core.ANCHOR_IDS:
            anchor = make_anchor(sample, z, strategy, mmeta)
            for v in views:
                row = run_view(sample, z, mapping_id, mmeta, anchor, "P1", v, "stage1_anchor", "1A")
                rows.append(row)
                print(f"[1A] {key} {strategy} {v['view_label']} sign={row['sign']} ok", flush=True)
    core.write_csv(path, rows)
    # anchor metadata table for the same 3 samples (one row per strategy)
    meta_rows = []
    for key in samples:
        sample = core.load_sample(key, work_height=work_height)
        z, mmeta = load_mapping_for(sample, mapping_id)
        for strategy in core.ANCHOR_IDS:
            a = make_anchor(sample, z, strategy, mmeta)
            r = {"sample": key, "sample_dir": sample["sample_dir"], "mapping_id": mapping_id}
            r.update(_anchor_fields(a))
            r.update(_mapping_fields(mmeta))
            meta_rows.append(r)
    core.write_csv(out_dir / "stage1_anchor_meta.csv", meta_rows)
    return path


def stage_mapping(out_dir: Path, overwrite: bool, work_height: int, samples: List[str], anchor_strategy: str = "A1") -> Path:
    path = require_new_stage(out_dir, "stage1_mapping.csv", overwrite)
    rows = []
    meta_rows = []
    for key in samples:
        sample = core.load_sample(key, work_height=work_height)
        for mapping_id in core.MAPPING_IDS:
            z, mmeta = load_mapping_for(sample, mapping_id)
            anchor = make_anchor(sample, z, anchor_strategy, mmeta)
            mr = {"sample": key, "sample_dir": sample["sample_dir"], "mapping_id": mapping_id, "anchor_strategy": anchor_strategy}
            mr.update(_mapping_fields(mmeta))
            mr.update(_anchor_fields(anchor))
            mr["z_min"] = float(z.min()); mr["z_max"] = float(z.max()); mr["z_mean"] = float(z.mean())
            meta_rows.append(mr)
            views = fixed_views([-2.0, 2.0]) + adaptive_views([0.005, 0.01, 0.02])
            for v in views:
                row = run_view(sample, z, mapping_id, mmeta, anchor, "P1", v, "stage1_mapping", "1B")
                rows.append(row)
                print(f"[1B] {key} {mapping_id} {v['view_label']} sign={row['sign']} ok", flush=True)
    core.write_csv(path, rows)
    core.write_csv(out_dir / "stage1_mapping_meta.csv", meta_rows)
    return path


def stage_general(out_dir: Path, overwrite: bool, work_height: int, samples: List[str], scheme_names: List[str]) -> Path:
    path = require_new_stage(out_dir, "stage2_general.csv", overwrite)
    rows = []
    for name in scheme_names:
        astrat, mid = core.SCHEME_DEFS[name]
        for key in samples:
            sample = core.load_sample(key, work_height=work_height)
            z, mmeta = load_mapping_for(sample, mid)
            anchor = make_anchor(sample, z, astrat, mmeta)
            views = fixed_views([-4.0, -2.0, -1.0, 1.0, 2.0, 4.0]) + adaptive_views([0.005, 0.01, 0.02])
            for v in views:
                row = run_view(sample, z, mid, mmeta, anchor, "P1", v, f"stage2_{name}", "2")
                row["scheme"] = name
                rows.append(row)
                print(f"[2] {name} {key} {v['view_label']} sign={row['sign']} ok", flush=True)
    core.write_csv(path, rows)
    return path


def stage_target_bands(out_dir: Path, overwrite: bool, work_height: int, samples: List[str], scheme: str) -> Path:
    path = require_new_stage(out_dir, "stage2_target_bands.csv", overwrite)
    astrat, mid = core.SCHEME_DEFS[scheme]
    rows = []
    for key in samples:
        sample = core.load_sample(key, work_height=work_height)
        z, mmeta = load_mapping_for(sample, mid)
        anchor = make_anchor(sample, z, astrat, mmeta)
        views = adaptive_views(core.TARGET_PARALLAX_BANDS)
        for v in views:
            row = run_view(sample, z, mid, mmeta, anchor, "P1", v, "stage2_target_bands", "2B")
            row["scheme"] = scheme
            rows.append(row)
            print(f"[2B] {scheme} {key} {v['view_label']} sign={row['sign']} ok", flush=True)
    core.write_csv(path, rows)
    return path


def stage_p3(out_dir: Path, overwrite: bool, work_height: int, samples: List[str], schemes: List[str]) -> Path:
    path = require_new_stage(out_dir, "stage3_p3.csv", overwrite)
    rows = []
    for name in schemes:
        astrat, mid = core.SCHEME_DEFS[name]
        for key in samples:
            sample = core.load_sample(key, work_height=work_height)
            z, mmeta = load_mapping_for(sample, mid)
            anchor = make_anchor(sample, z, astrat, mmeta)
            views = fixed_views([-2.0, 2.0]) + adaptive_views([0.01, 0.02])
            for v in views:
                row = run_view(sample, z, mid, mmeta, anchor, "P3", v, f"stage3_P3_{name}", "3")
                row["scheme"] = name
                rows.append(row)
                print(f"[3] {name} {key} {v['view_label']} sign={row['sign']} ok", flush=True)
    core.write_csv(path, rows)
    return path


def _crop_arrays(res: dict, factor: float):
    rgb = np.asarray(res["rgb"], dtype=np.float32)
    mask = np.asarray(res["mask"], dtype=bool)
    h, w = mask.shape
    cw = max(2, int(round(w / factor)))
    ch = max(2, int(round(h / factor)))
    x0 = (w - cw) // 2
    y0 = (h - ch) // 2
    return rgb[y0:y0 + ch, x0:x0 + cw], mask[y0:y0 + ch, x0:x0 + cw], (x0, y0, cw, ch)


def _roi_crop_visibility(sample: dict, crop_factor: float) -> dict:
    w, h = sample["work_width"], sample["work_height"]
    cw = max(2, int(round(w / crop_factor)))
    ch = max(2, int(round(h / crop_factor)))
    x0 = (w - cw) // 2
    y0 = (h - ch) // 2
    out = {}
    ow, oh = float(sample["orig_width"]), float(sample["orig_height"])
    for roi in sample["roi_specs"]:
        cx, cy = float(roi["center"][0]), float(roi["center"][1])
        sx = float(roi["size"]) / ow * w
        sy = float(roi["size"]) / oh * h
        rx0, rx1 = cx * w - sx / 2, cx * w + sx / 2
        ry0, ry1 = cy * h - sy / 2, cy * h + sy / 2
        ix0, ix1 = max(rx0, x0), min(rx1, x0 + cw)
        iy0, iy1 = max(ry0, y0), min(ry1, y0 + ch)
        inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
        area = max(1e-9, (rx1 - rx0) * (ry1 - ry0))
        out[roi["roi_id"]] = {"overlap_fraction": float(inter / area), "fully_inside": bool(inter / area >= 0.999)}
    return out


def stage_crop(out_dir: Path, overwrite: bool, work_height: int, samples: List[str], scheme: str) -> Path:
    path = require_new_stage(out_dir, "stage4_crop.csv", overwrite)
    astrat, mid = core.SCHEME_DEFS[scheme]
    rows = []
    for key in samples:
        sample = core.load_sample(key, work_height=work_height)
        z, mmeta = load_mapping_for(sample, mid)
        anchor = make_anchor(sample, z, astrat, mmeta)
        views = adaptive_views([0.005, 0.01, 0.02, 0.03])
        for v in views:
            base = {
                "experiment": "stage4_crop", "stage": "4", "scheme": scheme,
                "motion_mode": v["motion_mode"], "view_label": v["view_label"],
                "target_angle_deg": v.get("target_angle_deg", ""),
                "target_parallax_fraction": v.get("target_parallax_fraction", ""),
                "sign": v.get("sign", 1), "solver_reached": "", "solver_iters": "",
            }
            refs = core.reference_layers(z)
            sol = core.solve_theta_for_parallax(
                z, sample["geom"], np.asarray(anchor["anchor_world"], dtype=np.float64),
                float(v["target_parallax_fraction"]), refs,
            )
            base["theta_solved_deg"] = sol["theta_deg"]
            base["solver_reached"] = sol["reached"]
            base["solver_iters"] = sol["iters"]
            theta = float(sol["theta_deg"]) * (1 if v.get("sign", 1) > 0 else -1)
            base["theta_used_deg"] = theta
            pose = core.orbit_pose_about(np.asarray(anchor["anchor_world"], dtype=np.float64), theta)
            t0 = time.perf_counter()
            res = core.render_method("P1", sample["rgb"], z, sample["geom"], pose, core.DEFAULT_PARAMS)
            render_ms = (time.perf_counter() - t0) * 1000.0
            motion = core.motion_stats(z, sample["geom"], pose, refs, anchor)
            for factor in core.CROP_FACTORS:
                crgb, cmask, box = _crop_arrays(res, factor)
                m = core.real_metrics({"rgb": crgb, "mask": cmask})
                row = {
                    "sample": key, "sample_dir": sample["sample_dir"], "method": "P1",
                    "mapping_id": mid, "work_w": sample["work_width"], "work_h": sample["work_height"],
                    "crop_factor": factor,
                    "retained_linear_fraction": 1.0 / factor,
                    "retained_area_fraction": 1.0 / (factor * factor),
                    "pixel_loss_fraction": 1.0 - 1.0 / (factor * factor),
                    "cropped_width": int(box[2]), "cropped_height": int(box[3]),
                    "roi_visibility_json": json.dumps(_roi_crop_visibility(sample, factor)),
                }
                row.update(_mapping_fields(mmeta))
                row.update(_anchor_fields(anchor))
                row.update({k: motion[k] for k in motion})
                row.update({
                    "camera_translation_units": motion["camera_translation_units"],
                    "actual_relative_parallax": motion["actual_relative_parallax"],
                    "disp_p50": motion["disp_p50"], "disp_p90": motion["disp_p90"],
                    "disp_p95": motion["disp_p95"], "disp_p99": motion["disp_p99"],
                    "disp_max": motion["disp_max"], "disp_mean": motion["disp_mean"],
                    "anchor_drift_px": motion["anchor_drift_px"],
                    "anchor_drift_width_fraction": motion["anchor_drift_width_fraction"],
                    "anchor_in_frame": motion["anchor_in_frame"],
                    "theoretical_border_exposure_anchor_plane": motion["theoretical_border_exposure_anchor_plane"],
                    "uncovered_fraction": m["uncovered_fraction"], "border_fraction": m["border_fraction"],
                    "small_hole_fraction": m["small_hole_fraction"], "large_hole_fraction": m["large_hole_fraction"],
                    "internal_hole_fraction": m["small_plus_large_fraction"],
                    "covered_fraction": m["covered_fraction"],
                    "sharpness_luma_grad_mean": m["sharpness_luma_grad_mean"],
                    "render_ms": render_ms, "process_peak_working_set_mb": core.process_memory_peak_mb(),
                    "wrong_coverage_fraction": "", "edge_tear": "QUALITATIVE_ONLY", "color_pollution": "NOT_QUANTIFIED_NO_GT",
                })
                row.update(base)
                rows.append(row)
            print(f"[4] {key} {v['view_label']} sign={base['sign']} ok", flush=True)
    core.write_csv(path, rows)
    return path


def stage_resolution(out_dir: Path, overwrite: bool, work_height: int, samples: List[str], scheme: str) -> Path:
    path = require_new_stage(out_dir, "stage5_resolution.csv", overwrite)
    astrat, mid = core.SCHEME_DEFS[scheme]
    rows = []
    for key in samples:
        for res_name, run_id in core.B01_RES_RUNS.items():
            sample = core.load_sample(key, work_height=work_height, b01_run_id=run_id)
            z, mmeta = load_mapping_for(sample, mid)
            anchor = make_anchor(sample, z, astrat, mmeta)
            views = adaptive_views([0.01, 0.02])
            for v in views:
                row = run_view(sample, z, mid, mmeta, anchor, "P1", v, f"stage5_resolution_{res_name}", "5")
                row["scheme"] = scheme
                row["resolution_tag"] = res_name
                rows.append(row)
                print(f"[5] {key} {res_name} {v['view_label']} sign={row['sign']} ok", flush=True)
    core.write_csv(path, rows)
    return path


def stage_sequence(out_dir: Path, overwrite: bool, work_height: int, samples: List[str], scheme: str,
                  target_fraction: float = 0.015, n_frames: int = 13) -> Path:
    path = require_new_stage(out_dir, "stage6_sequence.csv", overwrite)
    seq_root = out_dir / "sequence"
    seq_root.mkdir(parents=True, exist_ok=True)
    astrat, mid = core.SCHEME_DEFS[scheme]
    rows = []
    html_data = {}
    for key in samples:
        sample = core.load_sample(key, work_height=work_height)
        z, mmeta = load_mapping_for(sample, mid)
        anchor = make_anchor(sample, z, astrat, mmeta)
        refs = core.reference_layers(z)
        sol = core.solve_theta_for_parallax(
            z, sample["geom"], np.asarray(anchor["anchor_world"], dtype=np.float64), target_fraction, refs
        )
        theta_max = float(sol["theta_deg"])
        ts = np.linspace(-1.0, 1.0, n_frames)
        frame_paths = []
        for i, t in enumerate(ts):
            theta = float(t) * theta_max
            pose = core.orbit_pose_about(np.asarray(anchor["anchor_world"], dtype=np.float64), theta)
            t0 = time.perf_counter()
            res = core.render_method("P1", sample["rgb"], z, sample["geom"], pose, core.DEFAULT_PARAMS)
            render_ms = (time.perf_counter() - t0) * 1000.0
            motion = core.motion_stats(z, sample["geom"], pose, refs, anchor)
            m = core.metric_row(res)
            rel = f"sequence/{key}/frame_{i:02d}.png"
            core.save_rgb_png(res["rgb"], out_dir / rel)
            frame_paths.append(rel)
            rows.append({
                "experiment": "stage6_sequence", "stage": "6", "scheme": scheme, "sample": key, "sample_dir": sample["sample_dir"],
                "method": "P1", "mapping_id": mid, "frame_index": i, "t": float(t), "theta_used_deg": theta,
                "theta_max_deg": theta_max, "target_parallax_fraction": target_fraction,
                "target_angle_deg": "", "ref_near": refs["z_near_ref"], "ref_far": refs["z_far_ref"],
                "motion_mode": "continuous_adaptive", "view_label": f"seq_{i:02d}", "sign": 1 if t >= 0 else -1,
                "solver_reached": sol["reached"], "solver_iters": sol["iters"], "theta_solved_deg": theta_max,
                "work_w": sample["work_width"], "work_h": sample["work_height"],
                "frame_path": rel, "render_ms": render_ms,
                "process_peak_working_set_mb": core.process_memory_peak_mb(),
                **motion, **m,
            })
            print(f"[6] {key} frame {i}/{n_frames-1} t={t:.2f} theta={theta:.3f} ok", flush=True)
        html_data[key] = [f"{key}/frame_{i:02d}.png" for i in range(n_frames)]
    core.write_csv(path, rows)
    html = _viewer_html(html_data, scheme, target_fraction, n_frames)
    (seq_root / "B026_SEQUENCE_VIEWER.html").write_text(html, encoding="utf-8")
    (out_dir / "sequence_meta.json").write_text(json.dumps({
        "scheme": scheme, "target_fraction": target_fraction, "n_frames": n_frames,
        "samples": samples, "frames": html_data,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _viewer_html(data: Dict[str, List[str]], scheme: str, target: float, n_frames: int) -> str:
    payload = json.dumps({"samples": data, "scheme": scheme, "target": target, "n": n_frames}, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>B-02.6 连续视角诊断序列（本地）</title>
<style>body{{margin:0;background:#12141a;color:#e8eaf0;font-family:system-ui,Segoe UI,sans-serif}}header{{padding:12px 16px;background:#1b1e27}}main{{max-width:1100px;margin:0 auto;padding:12px}}img{{width:100%;height:auto;display:block;border-radius:6px;background:#000}}button{{background:#30384a;color:#fff;border:0;border-radius:6px;padding:8px 14px;margin:6px 4px 6px 0;cursor:pointer}}select{{background:#30384a;color:#fff;border:0;border-radius:6px;padding:8px}}input[type=range]{{width:100%}}small{{color:#aab1c0}}.bar{{display:flex;flex-wrap:wrap;align-items:center;gap:8px}}</style></head>
<body><header><b>B-02.6 连续视角诊断序列</b> · scheme={scheme} · target_parallax={target*100:.2f}% · 本地离线查看器（仅本机私有素材）</header>
<main><div class="bar"><label>样本 <select id="sample"></select></label><button id="play">播放</button><button id="rev">反向</button><span id="label"></span></div>
<input id="slider" type="range" min="0" max="{n_frames-1}" value="0" step="1"><img id="shot" alt="frame"><small id="note"></small></main>
<script>
const DATA={payload}; const sel=document.getElementById('sample'); const slider=document.getElementById('slider'); const img=document.getElementById('shot'); const label=document.getElementById('label'); const note=document.getElementById('note');
const names=Object.keys(DATA.samples); names.forEach(k=>{{const o=document.createElement('option');o.value=k;o.textContent=k;sel.appendChild(o)}});
let idx=0, playing=false, dir=1, timer=null;
function show(){{const k=sel.value;const arr=DATA.samples[k];idx=Math.max(0,Math.min(arr.length-1,idx));slider.value=idx;img.src=arr[idx];label.textContent=`${{k}} · 帧 ${{idx+1}}/${{arr.length}}`;}}
sel.onchange=()=>{{idx=0;show();}}; slider.oninput=()=>{{idx=+slider.value;show();}};
function stop(){{playing=false;clearInterval(timer);timer=null;document.getElementById('play').textContent='播放';}}
function start(){{stop();playing=true;document.getElementById('play').textContent='暂停';timer=setInterval(()=>{{idx+=dir;if(idx>=DATA.n-1){{idx=DATA.n-1;dir=-1;}}if(idx<=0){{idx=0;dir=1;}}show();}},180);}}
document.getElementById('play').onclick=()=>{{if(playing)stop();else start();}}; document.getElementById('rev').onclick=()=>{{if(playing)stop();idx=0;show();}};
show(); note.textContent='仅为本地诊断：逐帧变化由相机参数连续驱动；不含外部网络资源。';
</script></body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser(description="B-02.6 adaptive camera & depth calibration runner")
    ap.add_argument("--stage", required=True, choices=[
        "stage1_anchor", "stage1_mapping", "stage2", "stage2b", "stage3", "stage4", "stage5", "sequence",
    ])
    ap.add_argument("--out-root", default=str(REPO_ROOT / "outputs" / "b026-adaptive-camera"))
    ap.add_argument("--run-id", default=DEFAULT_RUN_ID)
    ap.add_argument("--work-height", type=int, default=core.WORK_HEIGHT)
    ap.add_argument("--samples", default="06,10,09")
    ap.add_argument("--schemes", default="S1")
    ap.add_argument("--scheme", default="S1")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--target-parallax", type=float, default=0.015)
    ap.add_argument("--frames", type=int, default=13)
    args = ap.parse_args()
    out_root = Path(args.out_root)
    out_dir = prepare_run_dir(out_root, args.run_id, allow_existing=True)
    samples = [s.strip() for s in args.samples.split(",") if s.strip()]
    if args.stage == "stage1_anchor":
        p = stage_anchor(out_dir, args.overwrite, args.work_height, samples)
    elif args.stage == "stage1_mapping":
        p = stage_mapping(out_dir, args.overwrite, args.work_height, samples)
    elif args.stage == "stage2":
        p = stage_general(out_dir, args.overwrite, args.work_height, core.SAMPLE_ORDER, [s.strip() for s in args.schemes.split(",")])
    elif args.stage == "stage2b":
        p = stage_target_bands(out_dir, args.overwrite, args.work_height, core.SAMPLE_ORDER, args.scheme)
    elif args.stage == "stage3":
        p = stage_p3(out_dir, args.overwrite, args.work_height, core.SAMPLE_ORDER, [s.strip() for s in args.schemes.split(",")])
    elif args.stage == "stage4":
        p = stage_crop(out_dir, args.overwrite, args.work_height, samples, args.scheme)
    elif args.stage == "stage5":
        p = stage_resolution(out_dir, args.overwrite, args.work_height, samples, args.scheme)
    else:
        p = stage_sequence(out_dir, args.overwrite, args.work_height, samples, args.scheme, args.target_parallax, args.frames)
    print(f"DONE {args.stage} -> {p}")


if __name__ == "__main__":
    main()
