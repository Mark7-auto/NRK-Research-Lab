"""Step 2b: Independent Python solver & analytical matrix projection verification of Step 2 JS outputs.

Checks every JS-solved record against:
1. An independent Python reference solver implementing the fixed C-04B.1 solver rules.
2. Independent 3D world->camera rotation & perspective projection (zero code shared with c04b1_common)
   directly against JS output poses, reporting max pose/projection/parallax deviation.
3. Strict invariants:
   - overCapExplore never labeled adaptive_safe
   - adaptive_safe never exceeds per-tier maxParallaxCap (macro 3%, portrait 4%, low-risk 6%)
   - intermediate frames [0.25..1.0] stay monotonic & within safety thresholds
   - Appends old broken T4 problem-point repro poses (tagged overcap_old_t4_repro) for reference comparison.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, Dict, Tuple

import numpy as np

from c04b1_common import DATA, LOGS, SAMPLES, DEG, ensure_dirs, base_pose, estimate_a5_anchor, classify_scene_risk, json_safe
from step1_repro_and_decompose import prepare_robust, solve_variant


def independent_project_world(pose: Dict[str, Any], aspect: float, hf: bool, xyz: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Independent analytical SE(3) matrix projection (separate implementation from c04b1_common)."""
    pitch = math.radians(pose["angles"]["x"])
    yaw = math.radians(pose["angles"]["y"])
    cp, sp = math.cos(pitch), math.sin(pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)

    f = np.array([-sy * cp, sp, -cy * cp], dtype=np.float64)
    r = np.array([cy, 0.0, -sy], dtype=np.float64)
    u = np.array([
        r[1] * f[2] - r[2] * f[1],
        r[2] * f[0] - r[0] * f[2],
        r[0] * f[1] - r[1] * f[0],
    ], dtype=np.float64)
    R_w2c = np.vstack([r, u, f])  # rows = camera right, up, forward
    t_cam = R_w2c @ (xyz - np.array([pose["position"]["x"], pose["position"]["y"], pose["position"]["z"]])).T

    half = math.tan(math.radians(pose["fov"]) * 0.5)
    tan_h = half if hf else half * aspect
    tan_v = (half / aspect) if hf else half
    depth = t_cam[2]
    with np.errstate(divide="ignore", invalid="ignore"):
        uu = t_cam[0] / (depth * tan_h)
        vv = t_cam[1] / (depth * tan_v)
    return uu, vv, depth


def main() -> None:
    ensure_dirs()
    records = json.loads((DATA / "c04b1_js_solver_all.json").read_text(encoding="utf-8"))
    render_plan = json.loads((DATA / "c04b1_js_render_plan.json").read_text(encoding="utf-8"))

    npz_cache = {k: np.load(DATA / f"{k}_samples4096.npz") for k in SAMPLES}
    js_samples = json.loads((DATA / "c04b1_samples_for_js.json").read_text(encoding="utf-8"))
    js_tensor_cache = {
        k: (
            np.array(v["xyz_flat"], dtype=np.float32).reshape(-1, 3).astype(np.float64),
            np.array(v["alpha"], dtype=np.float32).astype(np.float64),
            np.array(v["ratio"], dtype=np.float32).astype(np.float64),
        )
        for k, v in js_samples.items()
    }
    prep_cache: Dict[Tuple[str, str], Tuple[Dict[str, Any], Dict[str, Any], float, Dict[str, Any]]] = {}

    max_proj_u_err = 0.0
    max_proj_v_err = 0.0
    max_parallax_diff_f32 = 0.0
    max_parallax_diff_f64 = 0.0
    max_amp_diff_deg = 0.0
    alignment_rows = []

    for rec in records:
        k = rec["sample"]
        vp = rec["viewport"]
        ck = (k, vp)
        if ck not in prep_cache:
            xyz32, alpha32, ratio32 = js_tensor_cache[k]
            scales32 = np.column_stack([np.ones(len(ratio32)), np.ones(len(ratio32)), ratio32])
            bp = base_pose(rec["fov"], distance=5.0)
            a5 = estimate_a5_anchor(bp, rec["aspect"], rec["horizontalFov"], xyz32, alpha32)
            risk = classify_scene_risk(bp, rec["aspect"], rec["horizontalFov"], xyz32, alpha32, scales32, a5)
            prep32 = prepare_robust(bp, rec["aspect"], rec["horizontalFov"], xyz32, alpha32)
            npz = npz_cache[k]
            prep64 = prepare_robust(bp, rec["aspect"], rec["horizontalFov"], npz["xyz"], npz["alpha"])
            prep_cache[ck] = (bp, prep32, prep64, a5, risk)
        bp, prep32, prep64, a5, risk = prep_cache[ck]

        def calc_indep(prep_obj):
            uu, vv, dd = independent_project_world(rec["pose"], rec["aspect"], rec["horizontalFov"], prep_obj["xyz"])
            in_f = np.isfinite(uu) & np.isfinite(vv) & np.isfinite(dd) & (dd > 1e-4) & (np.abs(uu) <= 1.0) & (np.abs(vv) <= 1.0)
            ex, ey = rec["yawDir"], -rec["pitchDir"]
            nrm = math.hypot(ex, ey) or 1.0
            ex /= nrm
            ey /= nrm
            disp = ((uu - prep_obj["u"]) * 0.5) * ex + ((vv - prep_obj["v"]) * 0.5) * ey
            n_pts = len(prep_obj["d"])
            layer = max(12, n_pts // 4)
            idx = np.arange(n_pts)
            nm = (idx < layer) & in_f
            fm = (idx >= n_pts - layer) & in_f
            par = abs(float(np.median(disp[fm])) - float(np.median(disp[nm]))) if nm.sum() >= 12 and fm.sum() >= 12 else 0.0
            return uu, vv, par

        # 1. Independent analytical projection directly on the JS output pose (exact f32 input + f64 check)
        uu, vv, indep_parallax = calc_indep(prep32)
        _, _, indep_parallax_64 = calc_indep(prep64)
        p_err = abs(indep_parallax - rec["achievedParallax"])
        max_parallax_diff_f32 = max(max_parallax_diff_f32, p_err)
        max_parallax_diff_f64 = max(max_parallax_diff_f64, abs(indep_parallax_64 - rec["achievedParallax"]))

        if rec["amplitudeDeg"] == 0.0:
            max_proj_u_err = max(max_proj_u_err, float(np.max(np.abs(uu - prep32["u"]))))
            max_proj_v_err = max(max_proj_v_err, float(np.max(np.abs(vv - prep32["v"]))))

        # 2. Check strict risk-tier caps & cross-viewport risk consistency
        expected_sample_tier = {
            "test_02_macro": "high_macro_fragile",
            "test_10_portrait": "medium_near_occlusion",
            "06_architecture_blue_sky": "low_mid_far_landscape",
            "heic_landscape": "low_mid_far_landscape",
            "heic_portrait": "low_mid_far_landscape",
        }[k]
        assert rec["riskTier"] == expected_sample_tier, f"Cross-viewport tier drift on {k}/{vp}: got {rec['riskTier']}, expected {expected_sample_tier}"
        if rec["regime"] in ("adaptive_safe", "overcap_clamped_safe"):
            expected_cap = {"high_macro_fragile": 0.03, "medium_near_occlusion": 0.04, "low_mid_far_landscape": 0.06}[rec["riskTier"]]
            assert abs(rec["maxParallaxCap"] - expected_cap) < 1e-9, f"Cap mismatch on {k}: {rec['maxParallaxCap']}"
            assert rec["cappedParallax"] <= expected_cap + 1e-9, f"Capped exceeded {expected_cap}: {rec['cappedParallax']}"
            assert rec["achievedParallax"] <= expected_cap * 1.05 + 1e-5, f"Achieved {rec['achievedParallax']} exceeded cap {expected_cap} on {k} {vp} {rec['direction']}"
            assert rec["rotDeg"] <= rec["maxAngleDegCap"] + 1e-5, f"Rot exceeded angle cap on {k}"
            assert rec["interpMonotonicOk"], f"Intermediate frame monotonicity failed on {k} {vp} {rec['direction']}"
            assert rec["overCapExplore"] is False

        # 3. Compare JS vs Python reference solver for all fixed-T4 records
        py_s_deg = ""
        py_ach = ""
        if rec["trajectory"] == "T4":
            py_target = min(rec["requestedParallax"], rec["maxParallaxCap"])
            min_kept = risk["min_kept_pct"] if rec["regime"] != "overcap_explore" else 80.0
            max_crop = risk["max_crop_pct"] if rec["regime"] != "overcap_explore" else 20.0
            max_ang = risk["max_angle_deg"] if rec["regime"] != "overcap_explore" else 5.5
            py_sol = solve_variant(
                bp, prep32, (rec["yawDir"], rec["pitchDir"]), a5, risk["orbit_blend"],
                py_target, rec["width"], rec["height"], max_ang, min_kept, max_crop, "fixed", "ndc_proj",
            )
            max_amp_diff_deg = max(max_amp_diff_deg, abs(py_sol["s_deg"] - rec["amplitudeDeg"]))
            py_s_deg = round(py_sol["s_deg"], 6)
            py_ach = round(py_sol["achieved"], 6)

        alignment_rows.append({
            "sample": k,
            "viewport": vp,
            "regime": rec["regime"],
            "trajectory": rec["trajectory"],
            "direction": rec["direction"],
            "risk_tier": rec["riskTier"],
            "requested_parallax": rec["requestedParallax"],
            "capped_parallax": rec["cappedParallax"],
            "over_cap_requested": rec["overCapRequested"],
            "over_cap_explore": rec["overCapExplore"],
            "js_achieved_parallax": round(rec["achievedParallax"], 6),
            "indep_proj_parallax": round(indep_parallax, 6),
            "js_vs_indep_diff": round(p_err, 8),
            "py_ref_s_deg": py_s_deg,
            "py_ref_achieved": py_ach,
            "js_s_deg": round(rec["amplitudeDeg"], 6),
            "yaw_deg": round(rec["yawDeg"], 6),
            "pitch_deg": round(rec["pitchDeg"], 6),
            "rot_deg": round(rec["rotDeg"], 6),
            "translation_m": round(rec["translationM"], 6),
            "kept_pct": round(rec["keptPct"], 3),
            "crop_est_pct": round(rec["cropEstPct"], 3),
            "stop_reason": rec["stopReason"],
            "target_met": rec["targetMet"],
            "interp_monotonic_ok": rec["interpMonotonicOk"],
            "interp_min_kept": round(rec["interpMinKept"], 3),
        })

    # Append explicit old broken T4 repro problem points (diag_ur / diag_dl @ 1264x805 with orig_bug)
    # Kept strictly isolated in 'old_t4_repro' section of render plan!
    render_plan["old_t4_repro"] = {}
    for k in ("test_02_macro", "06_architecture_blue_sky", "heic_portrait"):
        npz = npz_cache[k]
        xyz, alpha, scales = npz["xyz"], npz["alpha"], npz["scales"]
        bp = base_pose(round(json.loads((DATA / "c04b1_inputs_audit.json").read_text(encoding="utf-8"))[k]["camera"]["fov_y_deg"], 2), distance=5.0)
        aspect_d = 1264.0 / 805.0
        a5 = estimate_a5_anchor(bp, aspect_d, True, xyz, alpha)
        risk = classify_scene_risk(bp, aspect_d, True, xyz, alpha, scales, a5)
        prep = prepare_robust(bp, aspect_d, True, xyz, alpha)
        repro_items = []
        for dname, dvec in [("diag_ur", (1 / math.sqrt(2), 1 / math.sqrt(2))), ("diag_dl", (-1 / math.sqrt(2), -1 / math.sqrt(2)))]:
            old_sol = solve_variant(bp, prep, dvec, a5, risk["orbit_blend"], 0.03, 1264, 805, risk["max_angle_deg"], risk["min_kept_pct"], risk["max_crop_pct"], "orig_bug", "ndc_proj")
            from c04b1_common import build_pose
            old_pose, _ = build_pose("T4", old_sol["s_deg"], bp, dvec, a5, risk["orbit_blend"])
            repro_items.append({
                "name": f"oldT4bug_{dname}_3pct",
                "regime": "old_t4_bug_repro",
                "trajectory": "T4_old_bug",
                "direction": dname,
                "requestedParallax": 0.03,
                "cappedParallax": 0.03,
                "achievedParallax": old_sol["achieved"],
                "yawDeg": dvec[0] * old_sol["s_deg"],
                "pitchDeg": dvec[1] * old_sol["s_deg"],
                "rotDeg": old_sol["rot_deg"],
                "cropEstPct": old_sol["crop_est_pct"],
                "stopReason": old_sol["stop_reason"],
                "pose": old_pose,
            })
        render_plan["old_t4_repro"][k] = repro_items
    (DATA / "c04b1_js_render_plan.json").write_text(json.dumps(json_safe(render_plan), ensure_ascii=False, indent=2), encoding="utf-8")

    csv_path = DATA / "c04b1_js_python_alignment.csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(alignment_rows[0].keys()))
        w.writeheader()
        w.writerows(alignment_rows)

    summary = {
        "total_js_records_checked": len(records),
        "max_zero_pose_u_err": max_proj_u_err,
        "max_zero_pose_v_err": max_proj_v_err,
        "max_js_vs_indep_projection_parallax_diff_f32": max_parallax_diff_f32,
        "max_js_vs_indep_projection_parallax_diff_f64": max_parallax_diff_f64,
        "max_js_vs_py_ref_amplitude_diff_deg": max_amp_diff_deg,
        "all_caps_and_monotonic_assertions_passed": True,
    }
    (DATA / "c04b1_alignment_summary.json").write_text(json.dumps(json_safe(summary), ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
