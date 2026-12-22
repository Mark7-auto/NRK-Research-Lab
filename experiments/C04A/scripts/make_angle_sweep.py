"""Design an absolute-angle P0 orbit sweep to find the real acceptable motion envelope.

The 0-8% target grid maps to very small angles for portrait/macro, so this sweep adds
direct angle amplitudes 1..12 deg (and production caps 3/6 deg) for both axes/signs.
"""
from __future__ import annotations

import json
import math

import numpy as np

import c04a_common as c

ANGLES = [1.0, 2.0, 3.0, 5.0, 6.0, 8.0, 12.0]


def robust_measure(prep, pose, axis):
    f = c.forward_vec(pose["angles"])
    r = c.right_vec(pose["angles"])
    u = c.up_vec(f, r)
    tan_h, tan_v = c.view_tans(prep["aspect"], pose["fov"], prep["horizontalFov"])
    p = np.array([pose["position"]["x"], pose["position"]["y"], pose["position"]["z"]])
    d = prep["xyz"] - p
    depth = d @ f
    xc = d @ r
    yc = d @ u
    with np.errstate(divide="ignore", invalid="ignore"):
        uu = xc / (depth * tan_h)
        vv = yc / (depth * tan_v)
    in_frame = (depth > 1e-4) & (np.abs(uu) <= 1.0) & (np.abs(vv) <= 1.0)
    disp = ((vv - prep["v"]) if axis == "vertical" else (uu - prep["u"])) * 0.5
    n = len(prep["depth"])
    layer = prep["layerSize"]
    idx = np.arange(n)
    near = (idx < layer) & in_frame
    far = (idx >= n - layer) & in_frame
    out = {"robustKept": int(in_frame.sum()), "robustKeptPct": float(in_frame.sum() / n * 100),
           "robustNearCount": int(near.sum()), "robustFarCount": int(far.sum()),
           "robustValid": bool(near.sum() >= 10 and far.sum() >= 10), "robustParallax": None,
           "robustNearMedian": None, "robustFarMedian": None}
    if out["robustValid"]:
        out["robustNearMedian"] = float(np.median(disp[near]))
        out["robustFarMedian"] = float(np.median(disp[far]))
        out["robustParallax"] = abs(out["robustFarMedian"] - out["robustNearMedian"])
    return out


def main():
    all_rows = {}
    for sample in c.SAMPLES:
        vd = c.load_viewer_json(sample)
        view = {"aspect": vd["aspect"], "horizontalFov": vd["horizontalFov"]}
        base = vd["basePose"]
        samples = c.samples_array(vd)
        prep = c.prepare_visible(base, view, samples)
        vp = (vd["viewport"]["width"], vd["viewport"]["height"])
        items = []
        rows = []
        for axis, dirs in (("horizontal", [("h_left", -1), ("h_right", 1)]),
                           ("vertical", [("v_pitchpos", 1), ("v_pitchneg", -1)])):
            for dname, sign in dirs:
                for deg in ANGLES:
                    pose = c.orbit_pose_around_anchor(
                        base, sign * deg if axis == "horizontal" else 0.0,
                        sign * deg if axis == "vertical" else 0.0)
                    name = f"sweep_{dname}_{deg:g}deg"
                    m = c.measure_pose(base, view, prep, pose, axis)
                    rob = robust_measure(prep, pose, axis)
                    # anchor/base point pixel and crop from a synthetic summary
                    a = c.focus_point(base)
                    p0 = c.camera_to_pixel(pose, view["aspect"], view["horizontalFov"], a, vp)
                    base_pixel = c.camera_to_pixel(base, view["aspect"], view["horizontalFov"], a, vp)
                    drift = math.hypot(p0["px"] - base_pixel["px"], p0["py"] - base_pixel["py"])
                    xx, yy, _ = c.project_point(pose, view["aspect"], view["horizontalFov"], prep["xyz"])
                    inside = (np.abs(xx) <= 1) & (np.abs(yy) <= 1) & (m is not None)
                    crop = 0.0
                    if m:
                        # use base-visible sample retention as crop proxy
                        crop = (1.0 - float(np.mean(inside))) * 100.0
                    row = {
                        "sample": sample, "name": name, "direction": dname, "axis": axis,
                        "sign": sign, "amplitudeDeg": deg, "pose": pose, "fovDeg": pose["fov"],
                        "productionParallax": m["parallax"] if m else None,
                        "robust": rob,
                        "translationFromBaseM": math.dist([base["position"]["x"], base["position"]["y"], base["position"]["z"]],
                                                           [pose["position"]["x"], pose["position"]["y"], pose["position"]["z"]]),
                        "cameraToAnchorM": math.dist([pose["position"]["x"], pose["position"]["y"], pose["position"]["z"]],
                                                     [a["x"], a["y"], a["z"]]),
                        "anchorPixel": [p0["px"], p0["py"]], "anchorBasePixel": [base_pixel["px"], base_pixel["py"]],
                        "anchorInFrame": p0["in_frame"], "subjectDriftPx": drift,
                        "subjectDriftPctWidth": drift / vp[0] * 100.0,
                        "cropLossPct": crop,
                        "exceedsAuto6": deg > 6.0, "exceedsGyro3": deg > 3.0,
                    }
                    rows.append(row)
                    items.append({"name": name, "pose": pose, "dir": "renders"})
        plan = {"sample": sample, "angles": ANGLES, "items": items, "metrics": rows}
        (c.DATA / f"{sample}_angle_sweep_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        all_rows[sample] = rows
        print("\n==", sample, "items", len(items))
        for r in rows:
            rob = r["robust"]
            print(f"{r['name']:24s} amp={r['amplitudeDeg']:4.1f} prod={r['productionParallax']} rob={rob['robustParallax']} "
                  f"kept={rob['robustKeptPct']:.1f}% near/far={rob['robustNearCount']}/{rob['robustFarCount']} "
                  f"trans={r['translationFromBaseM']:.3f} drift={r['subjectDriftPctWidth']:.2f}% crop={r['cropLossPct']:.1f}%")
    (c.DATA / "C04A_angle_sweep_summary.json").write_text(json.dumps(all_rows, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
