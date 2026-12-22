"""C04B-03 & C04B-04 Trajectory & Motion Range Benchmark across all 5 PLYs.

Compares T0-T4 across:
- Targets: 0.5%, 1%, 2%, 3%, 4%, 5%, 6%, 8%
- Directions: horizontal (+1/-1), vertical (+1/-1), diagonal (+1,+1 / -1,-1)
- Regimes:
  1) prod_limited: T0 with current production limits (6 deg auto / 3 deg gyro, z=5)
  2) geo_unrestricted: T0-T4 monotonic continuous low-angle search up to geometric envelope
  3) adaptive_safe: T4 with automatic scene-risk classifier & per-photo adaptive limits
"""
from __future__ import annotations

import csv
import json
import math
import time
from typing import Dict, Any, List, Tuple

import numpy as np

from c04b_common import (
    DATA, LOGS, SAMPLES, DEG, AUTO_MAX_SWING_DEG, GYRO_CAMERA_LIMIT_DEG,
    ensure_dirs, base_pose, clone_pose, forward_vec, right_vec, up_vec,
    focus_point, orbit_pose_around_point, project_point, view_tans, camera_to_pixel, json_safe,
)
from step3_anchor_benchmark import estimate_anchors, A4_SUBJECT_ROIS

TARGETS = [0.005, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.08]
DIRECTIONS = [
    ("h_right", (1.0, 0.0), "horizontal"),
    ("h_left", (-1.0, 0.0), "horizontal"),
    ("v_up", (0.0, 1.0), "vertical"),
    ("v_down", (0.0, -1.0), "vertical"),
    ("diag_ur", (1.0 / math.sqrt(2.0), 1.0 / math.sqrt(2.0)), "diagonal"),
    ("diag_dl", (-1.0 / math.sqrt(2.0), -1.0 / math.sqrt(2.0)), "diagonal"),
]


def prepare_robust(base: Dict[str, Any], aspect: float, hf: bool, xyz: np.ndarray, alpha: np.ndarray):
    u, v, d = project_point(base, aspect, hf, xyz)
    vis = (
        np.isfinite(u) & np.isfinite(v) & np.isfinite(d)
        & (d > 1e-4) & (np.abs(u) <= 1.0) & (np.abs(v) <= 1.0)
        & (alpha >= 0.03)
    )
    idx = np.nonzero(vis)[0]
    order = idx[np.argsort(d[idx], kind="stable")]
    layer = max(1, len(order) // 4)
    return {
        "idx": order,
        "xyz": xyz[order],
        "alpha": alpha[order],
        "u": u[order],
        "v": v[order],
        "d": d[order],
        "layer": layer,
        "aspect": aspect,
        "hf": hf,
    }


def measure_robust(prep, pose, dir_vec: Tuple[float, float], axis_mode: str) -> Dict[str, Any]:
    u, v, d = project_point(pose, prep["aspect"], prep["hf"], prep["xyz"])
    in_frame = np.isfinite(u) & np.isfinite(v) & np.isfinite(d) & (d > 1e-4) & (np.abs(u) <= 1.0) & (np.abs(v) <= 1.0)
    n = len(prep["d"])
    layer = prep["layer"]
    idx = np.arange(n)
    near_mask = (idx < layer) & in_frame
    far_mask = (idx >= n - layer) & in_frame

    kept_pct = float(in_frame.mean() * 100.0) if n > 0 else 0.0
    crop_est_pct = 100.0 - kept_pct

    du = (u - prep["u"]) * 0.5
    dv = (v - prep["v"]) * 0.5
    if axis_mode == "horizontal":
        disp = du
    elif axis_mode == "vertical":
        disp = dv
    else:
        dx_d, dy_d = dir_vec
        disp = du * dx_d + dv * dy_d

    near_n = int(near_mask.sum())
    far_n = int(far_mask.sum())
    if near_n < 12 or far_n < 12:
        return {
            "valid": False,
            "parallax": 0.0,
            "kept_pct": kept_pct,
            "crop_est_pct": crop_est_pct,
            "near_count": near_n,
            "far_count": far_n,
        }
    near_med = float(np.median(disp[near_mask]))
    far_med = float(np.median(disp[far_mask]))
    return {
        "valid": True,
        "parallax": abs(far_med - near_med),
        "near_med": near_med,
        "far_med": far_med,
        "kept_pct": kept_pct,
        "crop_est_pct": crop_est_pct,
        "near_count": near_n,
        "far_count": far_n,
    }


def classify_scene_risk(base, aspect, hf, xyz, alpha, scales, a5_depth: float) -> Dict[str, Any]:
    """Automatic scene-risk classifier (no manual labels)."""
    u, v, d = project_point(base, aspect, hf, xyz)
    vis = np.isfinite(d) & (d > 1e-4) & (np.abs(u) <= 1.0) & (np.abs(v) <= 1.0) & (alpha >= 0.05)
    cen = vis & (np.abs(u) <= 0.65) & (v >= -0.9) & (v <= 0.65)
    dc = d[cen] if cen.sum() >= 30 else d[vis]
    q10, q20, q50, q90 = [float(x) for x in np.quantile(dc, [0.10, 0.20, 0.50, 0.90])]

    # Anisotropy & low-alpha risk
    sc_vis = scales[vis]
    a_vis = alpha[vis]
    ratio = sc_vis.max(axis=1) / np.maximum(sc_vis.min(axis=1), 1e-12)
    aniso_gt15_pct = float((ratio > 15.0).mean() * 100.0)
    low_alpha_pct = float((alpha[(d > 1e-4) & (np.abs(u) <= 1.0) & (np.abs(v) <= 1.0)] < 0.05).mean() * 100.0)

    # Discontinuity gap in nearest 20% or isolated foreground cluster
    fg_bg_ratio = q50 / max(a5_depth, 1e-4)
    q20_q10_jump = q20 / max(q10, 1e-4)
    fov_min = min(base["fov"], math.degrees(2.0 * math.atan(view_tans(aspect, base["fov"], hf)[1])))

    # Compute adaptive safety bounds
    is_macro_fragile = (q20_q10_jump > 1.8) or (aniso_gt15_pct > 0.55 and fov_min < 12.0) or (low_alpha_pct > 4.0 and a5_depth < 8.0)
    is_near_occlusion = (not is_macro_fragile) and (a5_depth < 8.0) and (q90 / max(a5_depth, 1e-4) > 2.5)
    if is_macro_fragile:
        risk_tier = "high_macro_fragile"
        max_angle_deg = 1.0
        max_crop_est_pct = 3.5
        min_kept_pct = 94.0
        max_parallax_cap = 0.03
        orbit_blend = 0.90  # mostly orbit around sharp foreground
    elif is_near_occlusion:
        risk_tier = "medium_near_occlusion"
        max_angle_deg = 2.5
        max_crop_est_pct = 4.5
        min_kept_pct = 92.0
        max_parallax_cap = 0.04
        orbit_blend = 0.85
    else:
        risk_tier = "low_mid_far_landscape"
        max_angle_deg = 5.5
        max_crop_est_pct = 6.0
        min_kept_pct = 90.0
        max_parallax_cap = 0.06
        # Blend translation & orbit based on depth: distant scenes use more translation + gentle inward yaw
        orbit_blend = 0.55 if a5_depth > 20.0 else 0.70

    return {
        "risk_tier": risk_tier,
        "a5_depth": a5_depth,
        "q10": q10,
        "q20": q20,
        "q50": q50,
        "q90": q90,
        "q20_q10_jump": q20_q10_jump,
        "fg_bg_ratio": fg_bg_ratio,
        "aniso_gt15_pct": aniso_gt15_pct,
        "low_alpha_pct": low_alpha_pct,
        "fov_min_deg": fov_min,
        "max_angle_deg": max_angle_deg,
        "max_crop_est_pct": max_crop_est_pct,
        "min_kept_pct": min_kept_pct,
        "max_parallax_cap": max_parallax_cap,
        "orbit_blend": orbit_blend,
    }


def build_pose(
    traj: str,
    s: float,
    base: Dict[str, Any],
    dir_vec: Tuple[float, float],
    a5_depth: float,
    orbit_blend: float = 0.65,
) -> Tuple[Dict[str, Any], float]:
    """Construct candidate pose at non-negative step parameter s (equivalent angle in deg).

    Using s in degrees of equivalent camera deflection makes all trajectories comparable:
    - T0: orbit around z=5 by (dx*s, dy*s) deg
    - T1: orbit around z=a5_depth by (dx*s, dy*s) deg
    - T2: pure translation at anchor depth a5_depth equivalent to tan(s)*a5_depth
    - T3: hybrid translation + orbit around z=a5_depth with fixed blend 0.55
    - T4: adaptive hybrid with scene-aware orbit_blend (translation-heavy for deep scenes, orbit-heavy for close)
    """
    dx_d, dy_d = dir_vec
    yaw_d = dx_d * s
    pitch_d = dy_d * s
    if traj == "T0":
        anchor = np.array([0.0, 0.0, 5.0], dtype=np.float64)
        return orbit_pose_around_point(base, anchor, yaw_d, pitch_d), s
    if traj == "T1":
        anchor = np.array([0.0, 0.0, a5_depth], dtype=np.float64)
        return orbit_pose_around_point(base, anchor, yaw_d, pitch_d), s
    if traj == "T2":
        f0 = forward_vec(base["angles"])
        r0 = right_vec(base["angles"])
        u0 = up_vec(f0, r0)
        p0 = np.array([base["position"]["x"], base["position"]["y"], base["position"]["z"]], dtype=np.float64)
        # Move camera opposite to viewing rotation: orbiting +yaw (right) shifts camera +right?
        # Check: in orbit_pose_around_point with yaw=+deg at yaw0=-180, f_new=[+sin(deg), 0, cos(deg)],
        # so p_new = anchor - f_new * z = [-z*sin(deg), 0, z*(1-cos(deg))]. Since right(yaw=-180)=[-1,0,0],
        # p_new moves along +right! And pitch=+deg -> f_new.y=+sin(deg) -> p_new.y=-z*sin(deg) -> along -up!
        trans_h = a5_depth * math.tan(yaw_d * DEG)
        trans_v = a5_depth * math.tan(pitch_d * DEG)
        p1 = p0 + r0 * trans_h - u0 * trans_v
        pose = clone_pose(base)
        pose["position"] = {"x": float(p1[0]), "y": float(p1[1]), "z": float(p1[2])}
        return pose, 0.0
    if traj in ("T3", "T4"):
        blend = 0.55 if traj == "T3" else orbit_blend
        # Full translation distance along (r0, -u0) for angle s, plus reduced inward rotation blend*s
        f0 = forward_vec(base["angles"])
        r0 = right_vec(base["angles"])
        u0 = up_vec(f0, r0)
        p0 = np.array([base["position"]["x"], base["position"]["y"], base["position"]["z"]], dtype=np.float64)
        trans_h = a5_depth * math.sin(yaw_d * DEG)
        trans_v = a5_depth * math.sin(pitch_d * DEG)
        p1 = p0 + r0 * trans_h - u0 * trans_v
        pose = clone_pose(base)
        pose["position"] = {"x": float(p1[0]), "y": float(p1[1]), "z": float(p1[2])}
        pose["angles"]["y"] = base["angles"]["y"] + blend * yaw_d
        pose["angles"]["x"] = max(-85.0, min(85.0, base["angles"]["x"] + blend * pitch_d))
        return pose, abs(blend * s)
    raise ValueError(traj)


def solve_monotonic(
    traj: str,
    target: float,
    base: Dict[str, Any],
    prep,
    dir_vec: Tuple[float, float],
    axis_mode: str,
    a5_depth: float,
    max_s: float = 12.0,
    min_kept_pct: float = 0.0,
    max_crop_pct: float = 100.0,
    orbit_blend: float = 0.65,
) -> Dict[str, Any]:
    """Continuous low-angle monotonic search from s=0 upward with safety & monotonicity guards."""
    # Coarse geometric grid from 0 up to max_s
    steps = [0.0]
    cur = 0.02
    while cur < max_s:
        steps.append(cur)
        cur *= 1.25
    steps.append(max_s)

    prev_s = 0.0
    prev_p = 0.0
    prev_m = measure_robust(prep, base, dir_vec, axis_mode)
    stop_reason = "max_s"
    bracket = None

    for s in steps[1:]:
        pose, ang_deg = build_pose(traj, s, base, dir_vec, a5_depth, orbit_blend)
        m = measure_robust(prep, pose, dir_vec, axis_mode)
        if not m["valid"] or m["kept_pct"] < min_kept_pct or m["crop_est_pct"] > max_crop_pct:
            stop_reason = "visibility_or_crop_guard"
            break
        if m["parallax"] + 1e-6 < prev_p:
            stop_reason = "non_monotonic_drop"
            break
        if m["parallax"] >= target:
            bracket = (prev_s, s)
            stop_reason = "target_reached"
            break
        prev_s = s
        prev_p = m["parallax"]
        prev_m = m

    if bracket is not None:
        lo, hi = bracket
        for _ in range(24):
            mid = 0.5 * (lo + hi)
            pose_m, _ = build_pose(traj, mid, base, dir_vec, a5_depth, orbit_blend)
            mm = measure_robust(prep, pose_m, dir_vec, axis_mode)
            if not mm["valid"] or mm["parallax"] < target:
                lo = mid
            else:
                hi = mid
        s_final = 0.5 * (lo + hi)
        pose_f, ang_f = build_pose(traj, s_final, base, dir_vec, a5_depth, orbit_blend)
        m_f = measure_robust(prep, pose_f, dir_vec, axis_mode)
        met = m_f["valid"] and abs(m_f["parallax"] - target) <= 0.05 * target
    else:
        s_final = prev_s
        pose_f, ang_f = build_pose(traj, s_final, base, dir_vec, a5_depth, orbit_blend)
        m_f = prev_m
        met = False

    return {
        "s_deg": s_final,
        "rot_deg": ang_f,
        "pose": pose_f,
        "measure": m_f,
        "target_met": met,
        "stop_reason": stop_reason,
    }


def main() -> None:
    ensure_dirs()
    audit = json.loads((DATA / "c04b_inputs_audit.json").read_text(encoding="utf-8"))
    anchor_bench = json.loads((DATA / "c04b02_anchor_benchmark.json").read_text(encoding="utf-8"))

    vp_w, vp_h = 1264, 805
    aspect = vp_w / vp_h
    hf = True

    csv_rows = []
    risk_profiles = {}
    summary = {}

    for key, rec in audit.items():
        npz = np.load(DATA / f"{key}_samples4096.npz")
        xyz, alpha, scales = npz["xyz"], npz["alpha"], npz["scales"]
        cam_meta = rec["camera"]
        fov_f0 = round(cam_meta["fov_y_deg"], 2)
        base = base_pose(fov_f0, distance=5.0)

        a5_depth = anchor_bench[key]["desktop_1264x805_F0"]["estimates"]["A5"]["depth"]
        a4_depth = anchor_bench[key]["desktop_1264x805_F0"]["estimates"]["A4"]["depth"]
        gt_3d = np.array(anchor_bench[key]["desktop_1264x805_F0"]["gt_subject_3d"], dtype=np.float64)
        a5_anchor = np.array([0.0, 0.0, a5_depth], dtype=np.float64)
        prep = prepare_robust(base, aspect, hf, xyz, alpha)
        risk = classify_scene_risk(base, aspect, hf, xyz, alpha, scales, a5_depth)
        risk_profiles[key] = risk

        p0_gt = camera_to_pixel(base, aspect, hf, gt_3d, (vp_w, vp_h))
        p0_anch = camera_to_pixel(base, aspect, hf, a5_anchor, (vp_w, vp_h))

        # Test regimes & trajectories
        configs = [
            ("prod_limited_auto", "T0", 6.0, 0.0, 100.0),
            ("prod_limited_gyro", "T0", 3.0, 0.0, 100.0),
            ("geo_unrestricted", "T0", 12.0, 50.0, 50.0),
            ("geo_unrestricted", "T1", 12.0, 50.0, 50.0),
            ("geo_unrestricted", "T2", 12.0, 50.0, 50.0),
            ("geo_unrestricted", "T3", 12.0, 50.0, 50.0),
            ("geo_unrestricted", "T4", 12.0, 50.0, 50.0),
            ("adaptive_safe", "T4", risk["max_angle_deg"], risk["min_kept_pct"], risk["max_crop_est_pct"]),
        ]

        sample_max_safe = {"prod_auto": 0.0, "adaptive_T4": 0.0}
        for regime, traj, max_s, min_kept, max_crop in configs:
            for dname, dvec, ax_mode in DIRECTIONS:
                for target in TARGETS:
                    if regime == "adaptive_safe" and target > risk["max_parallax_cap"] + 1e-9:
                        continue
                    sol = solve_monotonic(
                        traj, target, base, prep, dvec, ax_mode, a5_depth,
                        max_s=max_s, min_kept_pct=min_kept, max_crop_pct=max_crop,
                        orbit_blend=risk["orbit_blend"],
                    )
                    pose = sol["pose"]
                    m = sol["measure"]
                    trans_m = math.dist(
                        [base["position"]["x"], base["position"]["y"], base["position"]["z"]],
                        [pose["position"]["x"], pose["position"]["y"], pose["position"]["z"]],
                    )
                    pg = camera_to_pixel(pose, aspect, hf, gt_3d, (vp_w, vp_h))
                    pa = camera_to_pixel(pose, aspect, hf, a5_anchor, (vp_w, vp_h))
                    gt_drift_pct = math.hypot(pg["px"] - p0_gt["px"], pg["py"] - p0_gt["py"]) / vp_w * 100.0
                    anch_drift_pct = math.hypot(pa["px"] - p0_anch["px"], pa["py"] - p0_anch["py"]) / vp_w * 100.0

                    if regime == "prod_limited_auto" and dname in ("h_left", "h_right") and sol["target_met"]:
                        sample_max_safe["prod_auto"] = max(sample_max_safe["prod_auto"], target)
                    if regime == "adaptive_safe" and dname in ("h_left", "h_right") and sol["target_met"]:
                        sample_max_safe["adaptive_T4"] = max(sample_max_safe["adaptive_T4"], target)

                    csv_rows.append({
                        "sample": key,
                        "regime": regime,
                        "trajectory": traj,
                        "direction": dname,
                        "axis_mode": ax_mode,
                        "target_parallax": target,
                        "achieved_parallax": round(m["parallax"], 6),
                        "target_met": sol["target_met"],
                        "stop_reason": sol["stop_reason"],
                        "s_deg": round(sol["s_deg"], 4),
                        "rot_deg": round(sol["rot_deg"], 4),
                        "translation_m": round(trans_m, 5),
                        "kept_pct": round(m["kept_pct"], 2),
                        "crop_est_pct": round(m["crop_est_pct"], 2),
                        "near_count": m["near_count"],
                        "far_count": m["far_count"],
                        "anchor_drift_pct": round(anch_drift_pct, 3),
                        "roi_drift_pct": round(gt_drift_pct, 3),
                        "a5_depth": round(a5_depth, 3),
                        "risk_tier": risk["risk_tier"],
                    })
        summary[key] = {"risk": risk, "max_h_target_met": sample_max_safe}
        print(
            f"{key:24s} | tier={risk['risk_tier']:22s} | A5={a5_depth:5.2f} | "
            f"max_ang={risk['max_angle_deg']:3.1f}° | prod_max={sample_max_safe['prod_auto']*100:.1f}% | "
            f"T4_safe_max={sample_max_safe['adaptive_T4']*100:.1f}%"
        )

    csv_path = EXP_CSV = DATA / "C04B_TRAJECTORY_GRID.csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
        w.writeheader()
        w.writerows(csv_rows)
    (DATA / "c04b03_risk_and_range_summary.json").write_text(json.dumps(json_safe(summary), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(csv_rows)} rows to {csv_path}")


if __name__ == "__main__":
    main()
