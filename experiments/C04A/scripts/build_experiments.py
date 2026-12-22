"""Design C-04A pose grids, trajectory comparison and browser capture plans."""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

from c04a_common import (
    DATA, SAMPLES, AUTO_MAX_SWING_DEG, GYRO_CAMERA_LIMIT_DEG, clone_pose, focus_point,
    forward_vec, right_vec, orbit_pose_around_anchor, prepare_visible, measure_pose,
    view_tans, camera_to_pixel, base_pose, solve_signed, viewer_xyz, load_ply,
)

TARGETS = [0.0, 0.005, 0.01, 0.015, 0.02, 0.03, 0.04, 0.05, 0.08]
DIRECTIONS = [("h_left", "horizontal", -1), ("h_right", "horizontal", 1),
              ("v_pitchpos", "vertical", 1), ("v_pitchneg", "vertical", -1)]
TRAJ_LEVELS = [0.01, 0.02, 0.03]
RENDER_VIEWPORT = (1264, 805)


def tag_target(t):
    if t == 0:
        return "0"
    s = f"{t*100:.1f}".rstrip("0").rstrip(".")
    return s.replace(".", "p") + "pct"


def pose_parallax(base, view, prepared, pose, axis):
    return measure_pose(base, view, prepared, pose, axis)


def solve_rotation_signed(base, view, prepared, target, axis, sign, max_deg=85.0):
    if target <= 0:
        return {"amplitudeDeg": 0.0, "pose": clone_pose(base), "measure": pose_parallax(base, view, prepared, base, axis)}
    def at(deg):
        pose = orbit_pose_around_anchor(base, sign * deg if axis == "horizontal" else 0.0,
                                        sign * deg if axis == "vertical" else 0.0)
        return pose_parallax(base, view, prepared, pose, axis), pose
    m, pose = at(max_deg)
    if m is None or m["parallax"] <= target:
        return {"amplitudeDeg": max_deg, "pose": pose, "measure": m, "unreachable": True}
    lo, hi = 0.0, max_deg
    for _ in range(45):
        mid = (lo + hi) * 0.5
        m2, _ = at(mid)
        if m2 is None:
            hi = mid
        elif m2["parallax"] < target:
            lo = mid
        else:
            hi = mid
    amp = (lo + hi) * 0.5
    m, pose = at(amp)
    return {"amplitudeDeg": float(amp), "pose": pose, "measure": m}


def solve_scalar(fn, target, lo=0.0, hi=0.01, max_hi=1000.0, iterations=50):
    """Bisection for a non-negative scalar parameter with monotone parallax."""
    m0 = fn(0.0)
    if m0 is None:
        return None
    if target <= 0 or m0["parallax"] >= target:
        return 0.0, 0.0
    mhi = fn(hi)
    while (mhi is None or mhi["parallax"] < target) and hi < max_hi:
        hi *= 2.0
        if hi > max_hi:
            hi = max_hi
        mhi = fn(hi)
        if hi >= max_hi and (mhi is None or mhi["parallax"] < target):
            return None
    if mhi is None or mhi["parallax"] < target:
        return None
    lo_b = 0.0
    hi_b = hi
    for _ in range(iterations):
        mid = (lo_b + hi_b) * 0.5
        m = fn(mid)
        if m is None:
            hi_b = mid
        elif m["parallax"] < target:
            lo_b = mid
        else:
            hi_b = mid
    return (lo_b + hi_b) * 0.5, mhi["parallax"]


def trajectory_pose(traj, s, base, view, prepared, anchor, theta0, t1, sign=1.0):
    """Return pose for trajectory parameter s; sign +1 = camera moves right."""
    f = forward_vec(base["angles"])
    r = right_vec(base["angles"])
    pos0 = np.array([base["position"]["x"], base["position"]["y"], base["position"]["z"]])
    pose = clone_pose(base)
    extra = {}
    if traj == "P0":
        amp = theta0 * sign * s
        pose = orbit_pose_around_anchor(base, amp, 0.0)
        extra["yaw_deg"] = float(amp)
    elif traj == "P1":
        pos = pos0 + r * (sign * t1 * s)
        pose["position"] = {"x": float(pos[0]), "y": float(pos[1]), "z": float(pos[2])}
        extra["translation_m"] = float(t1 * s)
    elif traj == "P2":
        # Equal share: k*s of pure translation amplitude + k*s of pure orbit yaw,
        # coupled by one scalar s solved to hit the target parallax.
        pos = pos0 + r * (sign * t1 * s)
        pose["position"] = {"x": float(pos[0]), "y": float(pos[1]), "z": float(pos[2])}
        pose["angles"] = dict(base["angles"])
        pose["angles"]["y"] = base["angles"]["y"] + sign * theta0 * s
        extra["translation_m"] = float(t1 * s)
        extra["yaw_deg"] = float(sign * theta0 * s)
    elif traj == "P3":
        push = 0.02 * base["distance"]
        pos = pos0 + r * (sign * t1 * s) + f * push
        pose["position"] = {"x": float(pos[0]), "y": float(pos[1]), "z": float(pos[2])}
        extra["translation_m"] = float(t1 * s)
        extra["forward_push_m"] = float(push)
    elif traj == "P4":
        t = t1 * s
        pos = pos0 + r * (sign * t)
        pose["position"] = {"x": float(pos[0]), "y": float(pos[1]), "z": float(pos[2])}
        d_new = float(np.linalg.norm(np.array([anchor["x"], anchor["y"], anchor["z"]]) - pos))
        tan_half = math.tan(base["fov"] * math.pi / 360.0)
        fov_new = math.degrees(2.0 * math.atan(tan_half * base["distance"] / d_new))
        pose["fov"] = fov_new
        extra["translation_m"] = float(t)
        extra["fov_deg"] = fov_new
    return pose, extra


def summarize_pose(base, view, prepared, pose, axis, target, amp_deg, extra_meta=None):
    m = pose_parallax(base, view, prepared, pose, axis)
    anchor = focus_point(base)
    base_anchor_proj = camera_to_pixel(base, view["aspect"], view["horizontalFov"], anchor, RENDER_VIEWPORT)
    a_proj = camera_to_pixel(pose, view["aspect"], view["horizontalFov"], anchor, RENDER_VIEWPORT)
    base_pos = np.array([base["position"]["x"], base["position"]["y"], base["position"]["z"]])
    new_pos = np.array([pose["position"]["x"], pose["position"]["y"], pose["position"]["z"]])
    anchor_arr = np.array([anchor["x"], anchor["y"], anchor["z"]])
    d_base = float(np.linalg.norm(anchor_arr - base_pos))
    d_new = float(np.linalg.norm(anchor_arr - new_pos))
    # Base-visible sample crop loss.
    prep = prepared
    tan_h, tan_v = view_tans(view["aspect"], pose["fov"], view["horizontalFov"])
    f = forward_vec(pose["angles"])
    r = right_vec(pose["angles"])
    u = np.cross(r, f)
    p = new_pos
    d = prep["xyz"] - p
    dep = d @ f
    vis_new = (dep > 1e-4)
    with np.errstate(divide="ignore", invalid="ignore"):
        uu = (d @ r) / (dep * tan_h)
        vv = (d @ u) / (dep * tan_v)
    vis_new &= (uu >= -1) & (uu <= 1) & (vv >= -1) & (vv <= 1)
    visible_base = len(prep["xyz"])
    crop_loss_pct = 100.0 * (1.0 - float(vis_new.sum()) / visible_base) if visible_base else None
    return {
        "pose": pose,
        "axis": axis,
        "targetParallax": target,
        "achievedParallax": None if m is None else m["parallax"],
        "measured": m,
        "anchor": anchor,
        "anchorBasePixel": [base_anchor_proj["px"], base_anchor_proj["py"]],
        "anchorPixel": [a_proj["px"], a_proj["py"]],
        "anchorInFrame": a_proj["in_frame"],
        "subjectDriftPx": [a_proj["px"] - base_anchor_proj["px"], a_proj["py"] - base_anchor_proj["py"]],
        "subjectDriftPctWidth": 100.0 * (a_proj["u"] - base_anchor_proj["u"]) / 2.0,
        "subjectDriftPctHeight": 100.0 * (a_proj["v"] - base_anchor_proj["v"]) / 2.0,
        "translationFromBaseM": float(np.linalg.norm(new_pos - base_pos)),
        "cameraToAnchorM": d_new,
        "baseCameraToAnchorM": d_base,
        "fovDeg": pose["fov"],
        "visibleBaseSamplesNew": int(vis_new.sum()),
        "visibleBaseSamplesBase": int(visible_base),
        "cropLossPct": crop_loss_pct,
        "safety": {
            "AUTO_MAX_SWING_DEG": AUTO_MAX_SWING_DEG,
            "GYRO_CAMERA_LIMIT_DEG": GYRO_CAMERA_LIMIT_DEG,
            "rotationAmplitudeDeg": abs(amp_deg),
            "exceedsAutoLimit": bool(abs(amp_deg) > AUTO_MAX_SWING_DEG + 1e-9),
            "exceedsGyroLimit": bool(abs(amp_deg) > GYRO_CAMERA_LIMIT_DEG + 1e-9),
        },
        "extra": extra_meta or {},
    }


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    summary = {}
    csv_rows = []
    for sample, sdef in SAMPLES.items():
        vd = json.loads((DATA / f"{sample}_viewer_data.json").read_text(encoding="utf-8"))
        base = vd["basePose"]
        view = {"aspect": vd["aspect"], "horizontalFov": vd["horizontalFov"]}
        samples = np.asarray(vd["samples"], dtype=np.float64).reshape(-1, 3)
        prepared = prepare_visible(base, view, samples)
        anchor = focus_point(base)

        renders = []
        benchmarks = []
        grid_rows = []
        # base render
        base_sum = summarize_pose(base, view, prepared, base, "horizontal", 0.0, 0.0)
        renders.append({"name": "base", "pose": clone_pose(base), "dir": "renders"})
        benchmarks.append({"name": "base", "pose": clone_pose(base), "frames": 12, "syncFrames": 10, "targetPct": 0})
        grid_rows.append({"poseName": "base", "direction": "base", **base_sum})

        for dname, axis, sign in DIRECTIONS:
            for target in TARGETS:
                if target == 0 and dname != "h_right":
                    continue
                if target == 0:
                    sol = {"amplitudeDeg": 0.0, "pose": clone_pose(base), "measure": measure_pose(base, view, prepared, base, axis)}
                else:
                    sol = solve_rotation_signed(base, view, prepared, target, axis, sign, 85.0)
                pose = sol["pose"]
                name = "base" if target == 0 else f"grid_{dname}_{tag_target(target)}"
                amp = sol["amplitudeDeg"]
                summ = summarize_pose(base, view, prepared, pose, axis, target, amp, {
                    "gridDirection": dname, "sign": sign,
                    "unreachableAt85": bool(sol.get("unreachable", False)),
                })
                # Production safety-limit comparison: achieved parallax at the production limit.
                if target > 0 and abs(amp) > AUTO_MAX_SWING_DEG:
                    lim_pose = orbit_pose_around_anchor(base, sign * AUTO_MAX_SWING_DEG if axis == "horizontal" else 0.0,
                                                        sign * AUTO_MAX_SWING_DEG if axis == "vertical" else 0.0)
                    lim_m = pose_parallax(base, view, prepared, lim_pose, axis)
                    summ["safety"]["autoAtLimitParallax"] = None if lim_m is None else lim_m["parallax"]
                    summ["safety"]["autoClampsTarget"] = bool(lim_m is not None and lim_m["parallax"] < target)
                elif target > 0:
                    summ["safety"]["autoAtLimitParallax"] = None
                    summ["safety"]["autoClampsTarget"] = False
                # Gyro limit comparison (3 deg).
                if target > 0 and abs(amp) > GYRO_CAMERA_LIMIT_DEG:
                    gl_pose = orbit_pose_around_anchor(base, sign * GYRO_CAMERA_LIMIT_DEG if axis == "horizontal" else 0.0,
                                                       sign * GYRO_CAMERA_LIMIT_DEG if axis == "vertical" else 0.0)
                    gl_m = pose_parallax(base, view, prepared, gl_pose, axis)
                    summ["safety"]["gyroAtLimitParallax"] = None if gl_m is None else gl_m["parallax"]
                    summ["safety"]["gyroClampsTarget"] = bool(gl_m is not None and gl_m["parallax"] < target)
                elif target > 0:
                    summ["safety"]["gyroAtLimitParallax"] = None
                    summ["safety"]["gyroClampsTarget"] = False
                summ["poseName"] = name
                grid_rows.append({"poseName": name, "direction": dname, **summ})
                if target > 0:
                    renders.append({"name": name + ".png" if not name.endswith(".png") else name, "pose": clone_pose(pose), "dir": "renders"})
                    benchmarks.append({"name": name, "pose": clone_pose(pose), "frames": 12, "syncFrames": 10, "targetPct": target * 100})

        # Trajectory comparison (P0-P4) at 1,2,3% for both signs; render + direction at 2,3%.
        for target in TRAJ_LEVELS:
            # amax for signing
            p0_sol = solve_rotation_signed(base, view, prepared, target, "horizontal", 1, 85.0)
            theta0 = p0_sol["amplitudeDeg"]
            v0 = p0_sol["pose"]
            # pure translation amplitude t1
            def p1_measure(t):
                pos = base["position"]
                r = right_vec(base["angles"])
                pose = clone_pose(base)
                pose["position"] = {"x": base["position"]["x"] + r[0] * t, "y": base["position"]["y"] + r[1] * t,
                                    "z": base["position"]["z"] + r[2] * t}
                return pose_parallax(base, view, prepared, pose, "horizontal")
            t_res = solve_scalar(p1_measure, target)
            if t_res is None:
                print("WARN: no translation solution", sample, target)
                t1 = 0.1
            else:
                t1 = t_res[0]
            for traj in ["P0", "P1", "P2", "P3", "P4"]:
                for sign in [1, -1]:
                    def tr_measure(sv):
                        pose, _ = trajectory_pose(traj, sv, base, view, prepared, anchor, theta0, t1, sign)
                        return pose_parallax(base, view, prepared, pose, "horizontal")
                    s_res = solve_scalar(tr_measure, target, hi=0.01)
                    s = s_res[0] if s_res else 0.0
                    pose, extra = trajectory_pose(traj, s, base, view, prepared, anchor, theta0, t1, sign)
                    amp = abs(extra.get("yaw_deg", 0.0))
                    summ = summarize_pose(base, view, prepared, pose, "horizontal", target, amp, {"trajectory": traj, **extra})
                    summ["poseName"] = f"traj_{traj}_{'pos' if sign > 0 else 'neg'}_{tag_target(target)}"
                    row = {"sample": sample, "trajectory": traj, "target_parallax": target,
                           "sign": sign, **{k: v for k, v in summ.items() if k not in ("pose", "measured", "anchor", "extra")}}
                    row["pose_json"] = json.dumps(pose)
                    row["extra"] = json.dumps(extra, ensure_ascii=False)
                    csv_rows.append(row)
                    if sign > 0 and target in (0.02, 0.03):
                        renders.append({"name": f"traj_{traj}_{tag_target(target)}", "pose": clone_pose(pose), "dir": "renders"})
                        benchmarks.append({"name": f"traj_{traj}_{tag_target(target)}", "pose": clone_pose(pose), "frames": 8, "syncFrames": 8, "targetPct": target * 100})

        summary[sample] = {
            "viewer_data_file": f"{sample}_viewer_data.json",
            "fov": base["fov"],
            "aspect": view["aspect"],
            "grid": grid_rows,
            "renders": renders,
            "benchmarks": benchmarks,
            "base_visible_count": int(len(prepared["visible_idx"])),
        }
        plan = {"sample": sample, "renders": renders, "benchmarks": benchmarks}
        (DATA / f"{sample}_browser_plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        (DATA / f"{sample}_experiment_plan.json").write_text(json.dumps(summary[sample], ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{sample}: renders={len(renders)} benchmarks={len(benchmarks)} grid rows={len(grid_rows)}")
        for r in grid_rows:
            if r.get("direction") == "base":
                continue
            s = r["safety"]
            print(f"  {r['poseName']:28s} amp={s['rotationAmplitudeDeg']:8.3f} achieved={r['achievedParallax']*100 if r['achievedParallax'] is not None else -1:7.3f}% "
                  f"crop={r['cropLossPct']:6.2f}% clampAuto={s.get('autoClampsTarget')} clampGyro={s.get('gyroClampsTarget')}")
    with open(DATA / "C04A_CAMERA_COMPARISON_all.csv", "w", newline="", encoding="utf-8-sig") as f:
        if csv_rows:
            keys = list(csv_rows[0].keys())
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(csv_rows)
    print("CSV rows", len(csv_rows))


if __name__ == "__main__":
    main()
