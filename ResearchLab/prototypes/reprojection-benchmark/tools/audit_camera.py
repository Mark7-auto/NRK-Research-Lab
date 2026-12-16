"""Audit B-02 camera geometry and emit B025_CAMERA_PARAMETERS.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np

from b025.camera import (
    anchor_depth,
    depth_stats,
    make_geometry,
    motion_metrics,
    orbit_pose,
    parallax_baseline,
)
from b025.real_data import B02_PARAMS_PATH, load_b02_params, load_real_sample

REPO = Path(__file__).resolve().parents[3]
OUT_JSON = REPO / "research" / "spatial" / "freeze-motion" / "B025_CAMERA_PARAMETERS.json"
B02_STATS = REPO / "outputs" / "b02-depth-refinement" / "b02_reprojection_20261216" / "reprojection_stats.json"


def main():
    params = load_b02_params()
    b02_stats = json.loads(B02_STATS.read_text(encoding="utf-8")) if B02_STATS.exists() else {}
    out = {
        "task": "B-02.5 camera geometry audit",
        "created_local": "2026-12-16",
        "conventions": {
            "vertical_fov_deg": 50.0,
            "fov_definition": "fy = (H/2)/tan(vfov/2), fx = fy, cx=W/2, cy=H/2; pixel centres at (i+0.5,j+0.5)",
            "depth_mapping": "relative inverse depth p1..p99 linearly mapped to inverse depth 1/z_far..1/z_near; Z_near=1, Z_far=10 scene units (not metres); values clipped",
            "orbit_pose": "C=(R*sin(theta),0,R*(1-cos(theta))), R_c2w=[right,up,forward]; right=(cos,0,sin), up=(0,1,0), forward=(-sin,0,cos); R=anchor_depth",
            "anchor_depth": "median Z of central 30% x 30% crop of R0 at work resolution",
            "pixel_centres": "integer pixel index coordinates; continuous u=fx*X/Z+cx, source point centre=(i+0.5,j+0.5)",
            "z_buffer": "nearest-z point splatting; depth conflict tolerance 0.05*anchor",
            "hole_classes": "4-connected BFS from image border; interior components <=4 px = small, >4 px = large",
        },
        "b02_params": str(B02_PARAMS_PATH),
        "samples": {},
        "audit_06": {},
    }
    for key in ["10", "02", "06", "19", "20", "09"]:
        s = load_real_sample(key, work_height=720, depth_variant="R0", params=params)
        geom = s["geom"]
        z = s["z"]
        anchor = float(anchor_depth(z))
        entry = {
            "sample": s["sample_dir"],
            "input_width": s["orig_width"],
            "input_height": s["orig_height"],
            "work_width": s["work_width"],
            "work_height": s["work_height"],
            "geometry": {k: geom[k] for k in ("width", "height", "vfov_deg", "hfov_deg", "fx", "fy", "cx", "cy")},
            "depth_map": {"p1": s["depth_p1"], "p99": s["depth_p99"], "z_near": s["z_near"], "z_far": s["z_far"]},
            "anchor_depth": anchor,
            "depth_stats": depth_stats(z),
            "views": {},
        }
        for th in [0.0, 1.0, -1.0, 2.0, -2.0, 4.0, -4.0]:
            pose = orbit_pose(th, anchor)
            mm = motion_metrics(z, geom, pose, anchor)
            entry["views"][str(th)] = {
                "C": [float(x) for x in pose["C"]],
                "R_c2w": [[float(x) for x in row] for row in pose["R"]],
                **mm,
            }
        # B-02 comparison for the same sample at 720 if present
        dir_name = s["sample_dir"]
        if dir_name in b02_stats and "R0" in b02_stats[dir_name]:
            entry["b02_r0_stats"] = {
                k: {
                    "uncovered_fraction": v.get("uncovered_fraction"),
                    "hole_border_fraction_of_image": v.get("hole_border_fraction_of_image"),
                    "hole_small_fraction_of_image": v.get("hole_small_fraction_of_image"),
                    "hole_large_fraction_of_image": v.get("hole_large_fraction_of_image"),
                    "conflict_fraction_of_covered": v.get("conflict_fraction_of_covered"),
                }
                for k, v in b02_stats[dir_name]["R0"].items()
            }
        out["samples"][key] = entry
    # 06 geometric explanation + motion bands
    e06 = out["samples"]["06"]
    z06 = load_real_sample("06", work_height=720, depth_variant="R0", params=params)
    geom06 = z06["geom"]
    anchor06 = e06["anchor_depth"]
    bands = []
    for p in [0.005, 0.01, 0.02, 0.04, 0.06]:
        pb = parallax_baseline(z06["z"], geom06, p)
        if pb is None:
            continue
        bands.append({**pb, "theoretical_border_exposure_anchor_plane": motion_metrics(
            z06["z"], geom06, {"C": np.array([pb["baseline_x"], 0.0, 0.0]), "R": np.eye(3)}, anchor06
        )["theoretical_border_exposure_anchor_plane"]})
    out["audit_06"] = {
        "anchor_depth": anchor06,
        "anchor_center_crop_fraction_far_gt_9_99": float(
            np.mean(
                z06["z"][int(0.35 * 720) : int(0.65 * 720), int(0.35 * 540) : int(0.65 * 540)] > 9.99
            )
        ) if False else None,
        "motion_bands": bands,
        "notes": "Anchor falls in far layer (Z=10): orbit radius=10; 1 deg translates 0.1745 units, 4 deg 0.6976 units. Border exposure grows with translation; 06 uncovered is dominated by border exposure plus internal disocclusion near sky/building step.",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", OUT_JSON)
    # print concise audit table
    for key in ["10", "02", "06", "19", "20", "09"]:
        e = out["samples"][key]
        g = e["geometry"]
        print(f"{key} {e['sample']} {e['work_width']}x{e['work_height']} fx={g['fx']:.3f} hfov={g['hfov_deg']:.2f} anchor={e['anchor_depth']:.3f} z_p10={e['depth_stats']['z_p10']:.2f} z_p90={e['depth_stats']['z_p90']:.2f}")
        for th in ["1.0", "-1.0", "4.0", "-4.0"]:
            v = e["views"][th]
            print(f"   {th} deg: T={v['camera_translation_units']:.4f} du_med={v['parallax_px_median']:.1f} border_anchor={v['theoretical_border_exposure_anchor_plane']:.4f}")
    if out["audit_06"]["motion_bands"]:
        print("06 bands:")
        for b in out["audit_06"]["motion_bands"]:
            print(f"  p={b['p_fraction']:.3f} B={b['baseline_x']:.5f} zn={b['z_near_ref']:.3f} zf={b['z_far_ref']:.3f} target_disp={b['target_relative_displacement_px']:.1f}px border_anchor={b['theoretical_border_exposure_anchor_plane']:.4f}")


if __name__ == "__main__":
    main()
