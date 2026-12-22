"""Summarize C04B-03/04 trajectory CSV and build focused WebGL render plan."""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Dict, Any

import numpy as np

from c04b_common import DATA, LOGS, SAMPLES, ensure_dirs, base_pose, clone_pose, json_safe
from step4_trajectory_benchmark import (
    prepare_robust, solve_monotonic, classify_scene_risk,
)
from step3_anchor_benchmark import f1_exact_fov


def main() -> None:
    ensure_dirs()
    csv_path = DATA / "C04B_TRAJECTORY_GRID.csv"
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8-sig")))
    audit = json.loads((DATA / "c04b_inputs_audit.json").read_text(encoding="utf-8"))
    anchor_bench = json.loads((DATA / "c04b02_anchor_benchmark.json").read_text(encoding="utf-8"))

    lines = ["# C-04B-03/04 T0–T4 几何对比汇总 (1264×805 F0)", ""]
    for s in SAMPLES:
        lines.append(f"## {s}")
        for d in ("h_right", "h_left", "v_up", "v_down", "diag_ur"):
            for t in ("0.02", "0.03", "0.06"):
                sub = [r for r in rows if r["sample"] == s and r["direction"] == d and r["target_parallax"] == t and r["regime"] == "geo_unrestricted"]
                parts = []
                for r in sub:
                    parts.append(
                        f"{r['trajectory']}:{'✓' if r['target_met']=='True' else '✗'}({float(r['achieved_parallax'])*100:.2f}%) "
                        f"rot={float(r['rot_deg']):.2f}° tr={float(r['translation_m']):.2f}m "
                        f"crop={float(r['crop_est_pct']):.1f}% roiD={float(r['roi_drift_pct']):.1f}%"
                    )
                lines.append(f"- {d:7s} {float(t)*100:2.0f}%: " + " | ".join(parts))
        lines.append("")

    (LOGS / "c04b03_trajectory_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:45]))

    # Build WebGL render plan for all 5 samples (both 1264x805 and 360x792 OPPO)
    plan = {"desktop_1264x805": {}, "oppo_360x792": {}}
    vp_w, vp_h = 1264, 805
    aspect = vp_w / vp_h
    hf = True

    for key, rec in audit.items():
        npz = np.load(DATA / f"{key}_samples4096.npz")
        xyz, alpha, scales = npz["xyz"], npz["alpha"], npz["scales"]
        cam_meta = rec["camera"]
        fov_f0 = round(cam_meta["fov_y_deg"], 2)
        fov_f1 = round(f1_exact_fov(cam_meta, vp_w, vp_h), 4)
        base = base_pose(fov_f0, distance=5.0)
        a5_depth = anchor_bench[key]["desktop_1264x805_F0"]["estimates"]["A5"]["depth"]
        risk = classify_scene_risk(base, aspect, hf, xyz, alpha, scales, a5_depth)
        prep = prepare_robust(base, aspect, hf, xyz, alpha)

        items = [{"name": "base_F0", "pose": clone_pose(base), "traj": "base", "target": 0.0}]
        b_f1 = clone_pose(base)
        b_f1["fov"] = fov_f1
        items.append({"name": "base_F1exact", "pose": b_f1, "traj": "base_f1", "target": 0.0})

        # All 5 trajectories at 3% h_right for apples-to-apples comparison
        for traj in ("T0", "T1", "T2", "T3", "T4"):
            sol = solve_monotonic(
                traj, 0.03, base, prep, (1.0, 0.0), "horizontal", a5_depth,
                max_s=12.0, min_kept_pct=50.0, max_crop_pct=50.0, orbit_blend=risk["orbit_blend"],
            )
            items.append({
                "name": f"cmp3pct_{traj}_h_right",
                "pose": sol["pose"],
                "traj": traj,
                "target": 0.03,
                "achieved": sol["measure"]["parallax"],
                "rot_deg": sol["rot_deg"],
                "crop_est_pct": sol["measure"]["crop_est_pct"],
            })

        # Baseline (T0 prod_limited 6 deg) vs Adaptive T4 (adaptive_safe + 4/6% exploration)
        dir_specs = [
            ("h_right", (1.0, 0.0), "horizontal", [0.01, 0.02, 0.03, 0.04, 0.06]),
            ("h_left", (-1.0, 0.0), "horizontal", [0.01, 0.02, 0.03, 0.04, 0.06]),
            ("v_up", (0.0, 1.0), "vertical", [0.01, 0.02, 0.03]),
            ("v_down", (0.0, -1.0), "vertical", [0.01, 0.02, 0.03]),
            ("diag_ur", (1.0 / math.sqrt(2.0), 1.0 / math.sqrt(2.0)), "diagonal", [0.02, 0.03]),
        ]
        for dname, dvec, ax_mode, tlist in dir_specs:
            for t in tlist:
                tag = f"{int(round(t*100))}pct"
                sol_t0 = solve_monotonic("T0", t, base, prep, dvec, ax_mode, a5_depth, max_s=6.0, min_kept_pct=0.0, max_crop_pct=100.0)
                items.append({
                    "name": f"T0_{dname}_{tag}",
                    "pose": sol_t0["pose"],
                    "traj": "T0",
                    "direction": dname,
                    "target": t,
                    "achieved": sol_t0["measure"]["parallax"],
                    "rot_deg": sol_t0["rot_deg"],
                    "crop_est_pct": sol_t0["measure"]["crop_est_pct"],
                })
                sol_t4 = solve_monotonic(
                    "T4", t, base, prep, dvec, ax_mode, a5_depth,
                    max_s=risk["max_angle_deg"], min_kept_pct=risk["min_kept_pct"],
                    max_crop_pct=risk["max_crop_est_pct"], orbit_blend=risk["orbit_blend"],
                )
                items.append({
                    "name": f"T4safe_{dname}_{tag}",
                    "pose": sol_t4["pose"],
                    "traj": "T4safe",
                    "direction": dname,
                    "target": t,
                    "achieved": sol_t4["measure"]["parallax"],
                    "rot_deg": sol_t4["rot_deg"],
                    "crop_est_pct": sol_t4["measure"]["crop_est_pct"],
                    "stop_reason": sol_t4["stop_reason"],
                })

        plan["desktop_1264x805"][key] = items

        # OPPO 360x792 vertical viewport checks
        base_oppo = base_pose(fov_f0, distance=5.0)
        aspect_oppo = 360.0 / 792.0
        a5_oppo = anchor_bench[key]["oppo_360x792_F0"]["estimates"]["A5"]["depth"]
        risk_oppo = classify_scene_risk(base_oppo, aspect_oppo, False, xyz, alpha, scales, a5_oppo)
        prep_oppo = prepare_robust(base_oppo, aspect_oppo, False, xyz, alpha)
        oppo_items = [{"name": "oppo_base", "pose": clone_pose(base_oppo), "traj": "base", "target": 0.0}]
        for t in (0.02, 0.03):
            tag = f"{int(round(t*100))}pct"
            s0 = solve_monotonic("T0", t, base_oppo, prep_oppo, (1.0, 0.0), "horizontal", a5_oppo, max_s=6.0)
            s4 = solve_monotonic("T4", t, base_oppo, prep_oppo, (1.0, 0.0), "horizontal", a5_oppo,
                                 max_s=risk_oppo["max_angle_deg"], min_kept_pct=risk_oppo["min_kept_pct"],
                                 max_crop_pct=risk_oppo["max_crop_est_pct"], orbit_blend=risk_oppo["orbit_blend"])
            oppo_items.append({"name": f"oppo_T0_h_right_{tag}", "pose": s0["pose"], "traj": "T0", "target": t, "achieved": s0["measure"]["parallax"]})
            oppo_items.append({"name": f"oppo_T4safe_h_right_{tag}", "pose": s4["pose"], "traj": "T4safe", "target": t, "achieved": s4["measure"]["parallax"]})
        plan["oppo_360x792"][key] = oppo_items

    (DATA / "c04b_render_plan.json").write_text(json.dumps(json_safe(plan), ensure_ascii=False, indent=2), encoding="utf-8")
    total_renders = sum(len(v) for v in plan["desktop_1264x805"].values()) + sum(len(v) for v in plan["oppo_360x792"].values())
    print(f"Generated render plan with {total_renders} total poses across 5 samples")


if __name__ == "__main__":
    main()
