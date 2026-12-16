"""Build B-02.6 summary CSVs and B026_PARAMETERS.json from stage outputs."""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
from b026 import core  # noqa: E402

MAIN = REPO / "outputs" / "b026-adaptive-camera" / "b026_main_20261216"
RESEARCH = REPO / "research" / "spatial" / "freeze-motion"


def read(name):
    with open(MAIN / name, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def fnum(r, k):
    v = r.get(k, "")
    if v is None or v == "":
        return None
    try:
        return float(v)
    except ValueError:
        return None


def mean(vals):
    vals = [v for v in vals if v is not None and math.isfinite(v)]
    return statistics.mean(vals) if vals else None


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in fields})


METRIC_FIELDS = ["uncovered_fraction", "border_fraction", "small_hole_fraction", "large_hole_fraction",
                 "internal_hole_fraction", "covered_fraction", "sharpness_luma_grad_mean", "render_ms",
                 "actual_relative_parallax", "theta_used_deg", "anchor_drift_px"]


def agg(rows):
    out = {"n": len(rows)}
    for k in METRIC_FIELDS:
        vals = [fnum(r, k) for r in rows]
        if k == "actual_relative_parallax":
            out[k] = mean(vals)
        elif k == "theta_used_deg":
            out[k] = mean([abs(v) for v in vals if v is not None])
        elif k == "anchor_drift_px":
            out[k] = max([v for v in vals if v is not None], default=None)
        else:
            out[k] = mean(vals)
    out["solver_reached_frac"] = mean([1.0 if str(r.get("solver_reached", "")).lower() in ("true", "1") else 0.0 for r in rows])
    return out


def build_camera_benchmark():
    out = []

    def add(rows, benchmark, extra):
        groups = defaultdict(list)
        keys = extra["group_by"]
        for r in rows:
            g = tuple(r.get(k, "") for k in keys)
            groups[g].append(r)
        for g, rr in groups.items():
            row = {"benchmark": benchmark}
            for k, v in zip(keys, g):
                row[k] = v
            first = rr[0]
            for k in ("sample", "scheme", "method", "mapping_id", "anchor_strategy", "crop_factor",
                      "resolution_tag", "view_label", "motion_mode", "target_parallax_fraction", "sign"):
                if k not in row and k in first and k not in keys:
                    row[k] = first.get(k, "")
            row.update(agg(rr))
            out.append(row)

    s2 = read("stage2_general.csv")
    add(s2, "stage2_schemes_all6", {"group_by": ["scheme", "method", "mapping_id", "anchor_strategy", "view_label"]})
    s2b = read("stage2_target_bands.csv")
    add(s2b, "stage2b_target_bands_S2", {"group_by": ["scheme", "method", "mapping_id", "anchor_strategy", "view_label"]})
    s2b_s = read("stage2_target_bands.csv")
    add(s2b_s, "stage2b_target_bands_S2_by_sample", {"group_by": ["sample", "scheme", "view_label"]})
    s3 = read("stage3_p3.csv")
    add(s3, "stage3_p3", {"group_by": ["scheme", "method", "mapping_id", "anchor_strategy", "view_label"]})
    # P1 counterparts for same schemes/views for quick comparison
    p1 = [r for r in s2 if r["method"] == "P1" and (r["view_label"] in {x["view_label"] for x in s3})]
    add(p1, "stage3_p1_counterpart", {"group_by": ["scheme", "method", "mapping_id", "anchor_strategy", "view_label"]})
    s4 = read("stage4_crop.csv")
    add(s4, "stage4_crop", {"group_by": ["crop_factor", "scheme", "method", "mapping_id", "anchor_strategy", "view_label"]})
    add(s4, "stage4_crop_by_sample", {"group_by": ["sample", "crop_factor", "view_label"]})
    s5 = read("stage5_resolution.csv")
    add(s5, "stage5_resolution", {"group_by": ["sample", "resolution_tag", "scheme", "view_label"]})
    s6 = read("stage6_sequence.csv")
    add(s6, "stage6_sequence", {"group_by": ["sample", "scheme", "mapping_id", "method"]})
    fields = ["benchmark", "sample", "scheme", "method", "mapping_id", "anchor_strategy", "crop_factor",
              "resolution_tag", "motion_mode", "view_label", "sign", "n"] + METRIC_FIELDS + ["solver_reached_frac"]
    write_csv(RESEARCH / "B026_CAMERA_BENCHMARK.csv", out, fields)
    return out


def build_anchor_comparison():
    meta = read("stage1_anchor_meta.csv")
    rows = read("stage1_anchor.csv")
    out = []
    for m in meta:
        key = (m["sample"], m["anchor_strategy"])
        rr = [r for r in rows if (r["sample"], r["anchor_strategy"]) == key and r["view_label"].startswith("adaptive_")]
        by_view = defaultdict(list)
        for r in rr:
            by_view[r["view_label"]].append(r)
        row = dict(m)
        for lab, rlist in by_view.items():
            a = agg(rlist)
            suffix = lab.replace("adaptive_", "").replace("%", "pct").replace(".", "_")
            row[f"uncov_{suffix}"] = a["uncovered_fraction"]
            row[f"internal_{suffix}"] = a["internal_hole_fraction"]
            row[f"theta_deg_{suffix}"] = a["theta_used_deg"]
            row[f"n_{suffix}"] = a["n"]
        row["adaptive_view_labels"] = ";".join(sorted(by_view))
        out.append(row)
    fields = ["sample", "anchor_strategy", "anchor_depth", "anchor_px_x", "anchor_px_y", "anchor_far_saturated",
              "anchor_near_saturated", "anchor_region", "raw_depth_median", "mapping_p_lo", "mapping_p_hi",
              "mapping_z_near", "mapping_z_far", "mapping_z_out_of_range_fraction", "adaptive_view_labels"] + sorted(
        {k for r in out for k in r if k.startswith(("uncov_", "internal_", "theta_deg_", "n_"))})
    write_csv(RESEARCH / "B026_ANCHOR_COMPARISON.csv", out, fields)
    return out


def build_mapping_comparison():
    meta = read("stage1_mapping_meta.csv")
    rows = read("stage1_mapping.csv")
    out = []
    for m in meta:
        key = (m["sample"], m["mapping_id"])
        rr = [r for r in rows if (r["sample"], r["mapping_id"]) == key and r["view_label"].startswith("adaptive_")]
        by_view = defaultdict(list)
        for r in rr:
            by_view[r["view_label"]].append(r)
        row = dict(m)
        for lab, rlist in by_view.items():
            a = agg(rlist)
            suffix = lab.replace("adaptive_", "").replace("%", "pct").replace(".", "_")
            row[f"uncov_{suffix}"] = a["uncovered_fraction"]
            row[f"internal_{suffix}"] = a["internal_hole_fraction"]
            row[f"theta_deg_{suffix}"] = a["theta_used_deg"]
        out.append(row)
    fields = ["sample", "mapping_id", "anchor_strategy", "mapping_p_lo", "mapping_p_hi", "mapping_z_near",
              "mapping_z_far", "mapping_clip_low_fraction", "mapping_clip_high_fraction",
              "mapping_z_out_of_range_fraction", "mapping_anchor_target_z", "anchor_depth",
              "anchor_far_saturated", "anchor_near_saturated", "z_min", "z_max", "z_mean"] + sorted(
        {k for r in out for k in r if k.startswith(("uncov_", "internal_", "theta_deg_"))})
    write_csv(RESEARCH / "B026_MAPPING_COMPARISON.csv", out, fields)
    return out


def build_parameters():
    params = {
        "task": "B-02.6 Adaptive Camera & Depth Calibration",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "repo": str(REPO),
        "baseline": "NRK Research Lab 执行基线 V1.1; Git base commit f28b2a8a8d3d4cd7b7c4ddca603e72fdd3b53018 (no commits added)",
        "inputs": {
            "b01_run_id": core.B01_RUN_ID,
            "b01_res_runs": core.B01_RES_RUNS,
            "b02_params": str(core.B02_PARAMS_PATH),
            "library_dir": str(core.LIBRARY_DIR),
            "samples": core.SAMPLE_ORDER,
            "roi_source": "B-02 PARAMS roi_specs (2 ROIs per sample, size=640 original px)",
            "working_resolution": {"height": core.WORK_HEIGHT, "width": "aspect-preserving, even width", "vfov_deg": core.VFOV_DEG},
        },
        "virtual_depth": {
            "definition": "z is a synthetic relative depth in fixed [1,10] virtual units; NOT metric depth",
            "reference_layers": "P10 and P90 of valid positive z; near <= P10; far >= P90",
            "parallax_definition": "p_frac = |median(du_far) - median(du_near)| / W ; du = u - u0 ; W = working width",
        },
        "mappings": {mid: core.MAPPING_DESCRIPTIONS[mid] for mid in core.MAPPING_IDS},
        "anchor_strategies": {
            "A0": "median of central 30% box of virtual z",
            "A1": "median of central 50% box of virtual z",
            "A2": "Gaussian-weighted median (sigma = 0.25W x 0.25H) of virtual z",
            "A3": "128-bin histogram dominant layer median (range [1,10])",
            "A4": "manual ROI median (ROI choice per sample: roi index A4_ROI_CHOICE; size from B-02 ROI spec)",
        },
        "schemes": {k: {"anchor": v[0], "mapping": v[1]} for k, v in core.SCHEME_DEFS.items()},
        "camera": {
            "fixed_angles_deg": core.FIXED_ANGLES_DEG,
            "parallax_target_bands": core.TARGET_PARALLAX_BANDS,
            "crop_factors": core.CROP_FACTORS,
            "theta_max_deg": core.THETA_MAX_DEG,
            "solver": "bisection on theta in [0, theta_max], 30 iterations, subsample stride=2, target tolerance max(1e-7, target*2e-4)",
            "orbit_pose": "R_y(theta), C = W_anchor - R @ W_anchor; anchor projected position invariant by construction",
        },
        "renderers": {
            "primary": "P1 B-02.5 alpha splatting",
            "comparison": "P3 B-02.5 backmapping + 3x3 depth culling",
            "not_used_here": "P0 nearest/no-splat fill, P2 Voronoi, P4 soft fill",
        },
        "metrics": {
            "uncovered_fraction": "(H*W - covered)/(H*W) on output grid",
            "border_fraction": "uncovered 4-connected to image border / total pixels",
            "small_hole_fraction": "internal connected components area <= 4 px / total pixels (sampling hole proxy)",
            "large_hole_fraction": "internal connected components area > 4 px / total pixels (occlusion/hole proxy)",
            "internal_hole_fraction": "small + large",
            "sharpness_luma_grad_mean": "mean absolute luminance gradient on covered pixels (arbitrary units; not a quality score)",
            "wrong_coverage_fraction": "requires ground-truth target; blank in real samples",
            "qualitative_only": ["edge tearing", "color pollution / texture copy from RGB guide"],
        },
        "stage_outputs": {
            "root": str(MAIN),
            "stage1_anchor": "stage1_anchor.csv, stage1_anchor_meta.csv",
            "stage1_mapping": "stage1_mapping.csv, stage1_mapping_meta.csv",
            "stage2": "stage2_general.csv",
            "stage2b": "stage2_target_bands.csv",
            "stage3": "stage3_p3.csv",
            "stage4": "stage4_crop.csv",
            "stage5": "stage5_resolution.csv",
            "stage6": "stage6_sequence.csv, sequence_meta.json, sequence/{06,10,19}/frame_00..12.png, sequence/B026_SEQUENCE_VIEWER.html",
        },
        "privacy_and_scope": {
            "private_assets": "B-01/B-02/B-02.5 raw assets and rendered frames stay local under outputs/; no GitHub upload; no git commit/push",
            "unmodified": ["NRK Android", "NRK Web", "FilmStage", "ML-SHARP", "SHARP/QNN models", "B-01/B-02/B-02.5 outputs", "git history"],
            "notes": "No new dependencies/models installed; reused E:\\NRK-Research-Lab\\.venv\\b01-depth.",
        },
    }
    (RESEARCH / "B026_PARAMETERS.json").write_text(json.dumps(params, ensure_ascii=False, indent=2), encoding="utf-8")
    return params


def main():
    rows = build_camera_benchmark()
    anchors = build_anchor_comparison()
    maps = build_mapping_comparison()
    params = build_parameters()
    print("B026_CAMERA_BENCHMARK.csv rows:", len(rows))
    print("B026_ANCHOR_COMPARISON.csv rows:", len(anchors))
    print("B026_MAPPING_COMPARISON.csv rows:", len(maps))
    print("B026_PARAMETERS.json written")


if __name__ == "__main__":
    main()
