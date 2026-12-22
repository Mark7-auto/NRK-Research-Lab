"""Read-only 3DGS PLY structural audit for C-04A (no files modified)."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

from c04a_common import (
    DATA, SAMPLES, DEG, EXP, load_ply, parse_header, sha256_file, viewer_xyz,
    forward_vec, right_vec, up_vec, view_tans, base_pose,
)

Q = [0.0, 0.001, 0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99, 0.999, 1.0]
SH_C0 = 0.28209479177387814


def qstats(a, qs=Q):
    a = np.asarray(a, dtype=np.float64)
    a = a[np.isfinite(a)]
    if a.size == 0:
        return None
    return {f"q{p:g}": float(np.quantile(a, p)) for p in qs}


def sigmoid_stable(x):
    x = np.asarray(x, dtype=np.float64)
    out = np.empty_like(x)
    pos = x >= 0
    out[pos] = 1.0 / (1.0 + np.exp(-x[pos]))
    ex = np.exp(x[~pos])
    out[~pos] = ex / (1.0 + ex)
    return out


def audit(sample, sample_def, viewer_data):
    ply = sample_def["ply"]
    v, meta = load_ply(ply)
    n = len(v)
    header = parse_header(ply)
    viewer = viewer_xyz(v)
    raw_cols = {f: v[f].astype(np.float64) for f in v.dtype.names}
    xyz_min = viewer.min(axis=0)
    xyz_max = viewer.max(axis=0)
    diag = float(np.linalg.norm(xyz_max - xyz_min))

    log_scale = np.column_stack([raw_cols["scale_0"], raw_cols["scale_1"], raw_cols["scale_2"]])
    lin = np.exp(np.clip(log_scale, -30, 30))
    s_min = lin.min(axis=1)
    s_max = lin.max(axis=1)
    ratio = s_max / np.maximum(s_min, 1e-30)

    op_raw = raw_cols["opacity"]
    finite_op = np.isfinite(op_raw)
    op = sigmoid_stable(np.clip(np.where(finite_op, op_raw, 0.0), -100, 100))
    op = np.where(finite_op, op, np.nan)

    rot = np.column_stack([raw_cols["rot_0"], raw_cols["rot_1"], raw_cols["rot_2"], raw_cols["rot_3"]])
    rot_norm = np.linalg.norm(rot, axis=1)
    rgb = 0.5 + SH_C0 * np.column_stack([raw_cols["f_dc_0"], raw_cols["f_dc_1"], raw_cols["f_dc_2"]])

    # Base-camera visibility over the full vertex set with production camera equations.
    base = viewer_data["basePose"]
    if isinstance(base, dict) and "position" in base:
        pose = base
    else:
        pose = base_pose(sample_def["fov_expected"])
    aspect = float(viewer_data["aspect"])
    hfov = bool(viewer_data["horizontalFov"])
    tan_h, tan_v = view_tans(aspect, pose["fov"], hfov)
    f = forward_vec(pose["angles"])
    r = right_vec(pose["angles"])
    u = up_vec(f, r)
    p = np.array([pose["position"]["x"], pose["position"]["y"], pose["position"]["z"]])
    d = viewer - p
    depth = d @ f
    with np.errstate(divide="ignore", invalid="ignore"):
        uu = (d @ r) / (depth * tan_h)
        vv = (d @ u) / (depth * tan_v)
    in_front = depth > 1e-4
    visible = in_front & (uu >= -1) & (uu <= 1) & (vv >= -1) & (vv <= 1)

    big = {
        "max_axis_gt_0.005D": int((s_max > 0.005 * diag).sum()),
        "max_axis_gt_0.01D": int((s_max > 0.01 * diag).sum()),
        "max_axis_gt_0.02D": int((s_max > 0.02 * diag).sum()),
        "ratio_gt_10": int((ratio > 10).sum()),
        "ratio_gt_20": int((ratio > 20).sum()),
        "ratio_gt_50": int((ratio > 50).sum()),
        "ratio_gt_100": int((ratio > 100).sum()),
        "min_axis_lt_1e-4": int((s_min < 1e-4).sum()),
        "min_axis_lt_1e-5": int((s_min < 1e-5).sum()),
    }
    big_pct = {k + "_pct": 100.0 * val / n for k, val in big.items()}

    # Conservative projected-size bound for a gaussian: largest linear axis at its depth.
    with np.errstate(divide="ignore", invalid="ignore"):
        proj_radius = s_max / (depth * tan_h)
    pr_front = proj_radius[in_front]
    proj = {
        "definition": "max_linear_axis / (depth * tanH) in NDC half-width; conservative sphere bound, ignores quaternion orientation",
        "in_front_count": int(in_front.sum()),
        "radius_gt_0.02_ndc_pct_width": int((pr_front > 0.02).sum()),
        "radius_gt_0.05_ndc_pct_width": int((pr_front > 0.05).sum()),
        "radius_gt_0.10_ndc_pct_width": int((pr_front > 0.10).sum()),
        "radius_gt_0.25_ndc_pct_width": int((pr_front > 0.25).sum()),
        "radius_gt_0.50_ndc_pct_width": int((pr_front > 0.50).sum()),
        "radius_visible_gt_0.02": int((proj_radius[visible] > 0.02).sum()) if visible.any() else 0,
        "visible_count": int(visible.sum()),
    }

    out = {
        "sample": sample,
        "path": str(ply),
        "file_size_bytes": ply.stat().st_size,
        "sha256": sha256_file(ply),
        "header_text": header["text"],
        "header_elements": header["elements"],
        "metadata": {k: meta[k] for k in ("extrinsic", "intrinsic", "image_size", "frame", "disparity", "color_space", "version") if k in meta},
        "vertex_count": n,
        "vertex_dtype": meta["vertex_dtype"],
        "data_offset": meta["data_offset"],
        "vertex_fields": list(v.dtype.names),
        "field_semantics": {
            "xyz": "PLY x,y,z; viewer applies entity local rotation 180deg about Z => (-x,-y,z)",
            "f_dc": "SH degree-0 color coefficients; base RGB = 0.5 + SH_C0*f_dc (SH_C0=0.28209479177387814)",
            "opacity": "logit space; alpha = sigmoid(opacity). No explicit sigmoid stored in PLY.",
            "scale": "log space; linear per-axis scale = exp(scale_i). Position is not scale-normalized.",
            "rot": "unit quaternion in order (rot_0=w, rot_1=x, rot_2=y, rot_3=z); interpreted by viewer as set(x,y,z,w)",
        },
        "coordinate_quantiles_viewer": {
            axis: qstats(viewer[:, i], Q) for i, axis in enumerate("xyz")
        },
        "coordinate_quantiles_ply_raw": {
            axis: qstats(np.column_stack([raw_cols["x"], raw_cols["y"], raw_cols["z"]])[:, i], Q) for i, axis in enumerate("xyz")
        },
        "bbox_viewer": {"min": xyz_min.tolist(), "max": xyz_max.tolist(), "diagonal": diag,
                        "extent": (xyz_max - xyz_min).tolist()},
        "scale_log": {f"axis{i}": qstats(log_scale[:, i]) for i in range(3)},
        "scale_linear": {
            f"axis{i}": qstats(lin[:, i]) for i in range(3)
        },
        "scale_max_axis_linear": qstats(s_max),
        "scale_ratio_max_over_min": qstats(ratio),
        "scale_fraction_counts": big,
        "scale_fraction_percent": big_pct,
        "scale_fraction_definitions": {
            "large": "max linear axis > 0.01 * scene bbox diagonal",
            "anisotropic": "max linear axis / min linear axis > 20",
            "tiny_axis": "min linear axis < 1e-4 (viewer world units)",
        },
        "opacity": {
            "logit_quantiles": qstats(op_raw),
            "finite_count": int(finite_op.sum()),
            "pos_inf_count": int(np.isposinf(op_raw).sum()),
            "neg_inf_count": int(np.isneginf(op_raw).sum()),
            "nan_count": int(np.isnan(op_raw).sum()),
            "alpha_quantiles": qstats(op),
            "alpha_lt_0.01": int(np.nansum(op < 0.01)),
            "alpha_lt_0.05": int(np.nansum(op < 0.05)),
            "alpha_lt_0.10": int(np.nansum(op < 0.10)),
            "alpha_gt_0.99": int(np.nansum(op > 0.99)),
            "alpha_mean_finite": float(np.nanmean(op)),
        },
        "rotation": {
            "component_quantiles": {c: qstats(rot[:, i]) for i, c in enumerate(["w", "x", "y", "z"])},
            "norm_quantiles": qstats(rot_norm),
            "norm_min": float(rot_norm.min()),
            "norm_max": float(rot_norm.max()),
            "norm_deviation_gt_1pct": int((np.abs(rot_norm - 1.0) > 0.01).sum()),
            "component_order_assumed": ["w", "x", "y", "z"],
        },
        "color_base_rgb": {
            "quantiles_all": qstats(rgb.reshape(-1)),
            "channel_means": [float(rgb[:, i].mean()) for i in range(3)],
        },
        "base_view": {
            "pose": pose,
            "aspect": aspect,
            "horizontalFov": hfov,
            "tanH": tan_h,
            "tanV": tan_v,
            "in_front_count": int(in_front.sum()),
            "visible_count": int(visible.sum()),
            "visible_fraction_of_vertices": float(visible.mean()),
            "depth_quantiles_all": qstats(depth[in_front]),
            "depth_quantiles_visible": qstats(depth[visible]),
            "near_visible_gt_60": int((depth[visible] > 60).sum()) if visible.any() else 0,
            "sample_viewer_xyz_range": None,
            "projected_radius": proj,
            "extreme_in_visible": {
                "ratio_gt_20_visible": int((ratio[visible] > 20).sum()) if visible.any() else 0,
                "ratio_gt_20_visible_pct_of_visible": float((ratio[visible] > 20).mean() * 100) if visible.any() else 0,
                "alpha_lt_0.05_visible": int((op[visible] < 0.05).sum()) if visible.any() else 0,
            },
        },
        "disparity_meta": meta.get("disparity"),
    }
    return out


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    results = {}
    for sample, sdef in SAMPLES.items():
        vd_path = DATA / f"{sample}_viewer_data.json"
        if not vd_path.exists():
            print("MISSING viewer data:", vd_path, file=sys.stderr)
            continue
        viewer_data = json.loads(vd_path.read_text(encoding="utf-8"))
        viewer_arr = np.asarray(viewer_data["samples"], dtype=np.float64).reshape(-1, 3)
        res = audit(sample, sdef, viewer_data)
        res["base_view"]["sample_viewer_xyz_range"] = {
            "min": viewer_arr.min(axis=0).tolist(),
            "max": viewer_arr.max(axis=0).tolist(),
        }
        results[sample] = res
        out = DATA / f"{sample}_ply_audit.json"
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"== {sample} n={res['vertex_count']} D={res['bbox_viewer']['diagonal']:.3f} "
              f"visible={res['base_view']['visible_count']} ({res['base_view']['visible_fraction_of_vertices']*100:.1f}%) "
              f"ratio>20={res['scale_fraction_counts']['ratio_gt_20']} "
              f"alpha<0.05={res['opacity']['alpha_lt_0.05']} "
              f"+inf={res['opacity']['pos_inf_count']} "
              f"depthVis[q05,q50,q95]={res['base_view']['depth_quantiles_visible']['q0.05']:.2f},"
              f"{res['base_view']['depth_quantiles_visible']['q0.5']:.2f},"
              f"{res['base_view']['depth_quantiles_visible']['q0.95']:.2f}")
    (DATA / "ply_audit_summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
