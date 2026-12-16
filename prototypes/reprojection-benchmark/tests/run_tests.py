"""Automated tests for B-02.5 reproducibility / geometry / masks."""

from __future__ import annotations

import hashlib
import json
import sys
import time
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from b025.algorithms import DEFAULT_PARAMS, render_method
from b025.camera import (
    anchor_depth,
    lateral_pose,
    make_geometry,
    map_depth_to_z,
    project_world_points,
    source_world_points,
)
from b025.metrics import hole_analysis, synthetic_metrics
from b025.real_data import SAMPLE_ORDER, load_b02_params, load_real_sample
from b025.synthetic import SCENES, render_scene, target_gt

REPO = Path(__file__).resolve().parents[3]
LIB = Path(r"F:\ML-SHARP\test-library\images")
OUT = REPO / "outputs" / "b025-reprojection"
RESEARCH = REPO / "research" / "spatial" / "freeze-motion"
RESULTS = []


def record(name, fn):
    t0 = time.perf_counter()
    try:
        detail = fn()
        ok = True
    except Exception as e:  # noqa: BLE001
        detail = f"{type(e).__name__}: {e}"
        ok = False
    RESULTS.append({"test": name, "passed": ok, "detail": str(detail), "seconds": round(time.perf_counter() - t0, 3)})
    print(("PASS" if ok else "FAIL"), name, "::", detail)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(8 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def t1_inputs_unchanged():
    params = load_b02_params()
    bad = []
    for key in SAMPLE_ORDER:
        sp = params["samples"][key]
        p = LIB / sp["sample_file"]
        if not p.exists():
            bad.append(f"{key}:missing")
            continue
        got = sha256(p)
        if got != sp["input_sha256"]:
            bad.append(f"{key}:sha_mismatch")
    if bad:
        raise AssertionError(str(bad))
    return "6 input SHA-256 equal B-02 params"


def t2_depth_dimensions():
    s = load_real_sample("06", work_height=360, depth_variant="R0")
    assert s["z"].shape == s["rgb"].shape[:2] == (s["work_height"], s["work_width"])
    assert s["work_height"] == 360 and s["work_width"] > 0
    return f"06 work {s['work_height']}x{s['work_width']} z/rgb shapes match"


def t3_no_nan_inf():
    for name in ("S3", "S4", "S6"):
        src = render_scene(name, 384, 288, None, 45.0)
        pose = lateral_pose(0.05)
        for method in ["P0", "P1", "P2", "P3", "P4"]:
            r = render_method(method, src["rgb"], src["depth"], src["geom"], pose, DEFAULT_PARAMS)
            assert np.isfinite(r["rgb"]).all(), f"{name} {method} rgb nonfinite"
            assert np.isfinite(r["depth"]).all(), f"{name} {method} depth nonfinite"
            assert r["rgb"].min() >= 0 and r["rgb"].max() <= 1.0, f"{name} {method} rgb range"
            if r["mask"].any():
                assert (r["depth"][r["mask"]] > 0).all(), f"{name} {method} non-positive depth"
    return "3 synthetic scenes x 5 methods finite"


def t4_direction_preserved():
    z, rel, inv = map_depth_to_z(np.array([0.1, 0.5, 1.0], dtype=np.float32), 0.1, 1.0, 1.0, 10.0)
    assert z[0] > z[1] > z[2], "larger relative depth must map to smaller distance"
    assert abs(float(z[0]) - 10.0) < 1e-4 and abs(float(z[2]) - 1.0) < 1e-4
    params = load_b02_params()
    s = params["samples"]["06"]
    run_dir = REPO / "outputs" / "b01-depth" / "b01_main_fp32_20261216" / s["sample_dir"]
    with open(run_dir / "depth_aligned.npy", "rb") as f:
        arr = np.load(f)
    h = arr.shape[0]
    top = float(np.mean(arr[: h // 10]))
    mid = float(np.mean(arr[int(h * 0.55) : int(h * 0.8)]))
    assert top < mid, f"06 sky should be farther: top={top} mid={mid}"
    return f"map monotone; 06 sky mean {top:.4f} < lower-mid {mid:.4f}"


def t5_constant_depth_works():
    z, rel, inv = map_depth_to_z(np.full((32, 32), 0.5, dtype=np.float32), 0.5, 0.5, 1.0, 10.0)
    assert np.isfinite(z).all() and np.allclose(z, 10.0), f"constant map -> {z.min()}/{z.max()}"
    src = render_scene("S0", 192, 144, None, 45.0)
    pose = lateral_pose(0.02)
    for m in ("P0", "P1", "P2", "P3", "P4"):
        r = render_method(m, src["rgb"], src["depth"], src["geom"], pose, DEFAULT_PARAMS)
        assert np.isfinite(r["rgb"]).all() and r["mask"].any(), m
    return "constant depth -> finite constant Z; S0 all methods OK"


def synth_pose(scene, pose_name):
    src = render_scene(scene, 384, 288, None, 45.0)
    if pose_name == "lat":  # +2% target displacement for non-constant depth; fallback anchor
        from b025.camera import parallax_baseline
        pb = parallax_baseline(src["depth"], src["geom"], 0.02, 10, 90)
        bx = pb["baseline_x"] if pb else 0.02 * 384 * anchor_depth(src["depth"]) / src["geom"]["fx"]
        pose = lateral_pose(bx)
    else:
        from b025.camera import orbit_pose
        pose = orbit_pose(2.0, anchor_depth(src["depth"]))
    return src, pose, target_gt(scene, 384, 288, pose, 45.0)


def t6_synthetic_plane_and_step():
    details = []
    for scene in ("S0", "S1", "S2"):
        src, pose, gt = synth_pose(scene, "lat")
        r1 = render_method("P1", src["rgb"], src["depth"], src["geom"], pose, DEFAULT_PARAMS)
        m1 = synthetic_metrics(r1, gt)
        r3 = render_method("P3", src["rgb"], src["depth"], src["geom"], pose, DEFAULT_PARAMS)
        m3 = synthetic_metrics(r3, gt)
        details.append(f"{scene}:P1miss={m1['common_visible_miss_rate']:.4f},P3miss={m3['common_visible_miss_rate']:.4f}")
        assert m1["common_visible_miss_rate"] < 0.005, f"{scene} P1 miss"
        assert m3["common_visible_miss_rate"] < 0.01, f"{scene} P3 miss"
        assert m3["wrong_coverage_fraction"] < 0.02, f"{scene} P3 wrong {m3['wrong_coverage_fraction']}"
    return "; ".join(details)


def t7_no_overflow():
    src = render_scene("S6", 384, 288, None, 45.0)
    pose = lateral_pose(0.10)
    for m in ("P0", "P1", "P2", "P3", "P4"):
        r = render_method(m, src["rgb"], src["depth"], src["geom"], pose, DEFAULT_PARAMS)
        assert np.isfinite(r["rgb"]).all() and np.isfinite(r["depth"]).all()
        assert r["rgb"].max() <= 1.0 + 1e-6 and r["rgb"].min() >= -1e-6
        assert np.isfinite(r["depth"]).all() and (r["depth"] >= 0).all()
    return "S6 lateral 0.10 all finite and bounded"


def t8_center_reprojection():
    bad = []
    for scene, w, h, *_ in SCENES:
        src = render_scene(scene, w, h, None, 45.0)
        pose = {"C": np.zeros(3), "R": np.eye(3)}
        gt = target_gt(scene, w, h, pose, 45.0)
        for m in ("P1", "P3"):
            r = render_method(m, src["rgb"], src["depth"], src["geom"], pose, DEFAULT_PARAMS)
            mt = synthetic_metrics(r, gt)
            min_psnr = 30.0 if m == "P1" else 25.0
            ok = mt["psnr_common"] > min_psnr and mt["common_visible_miss_rate"] < 0.01 and mt["wrong_coverage_fraction"] < 0.01
            if not ok:
                bad.append(f"{scene}:{m}:psnr={mt['psnr_common']:.1f},miss={mt['common_visible_miss_rate']:.3f},wrong={mt['wrong_coverage_fraction']:.3f}")
    assert not bad, str(bad)
    return "8 scenes center view: P1 psnr>30, P3 psnr>25, miss<1%, wrong<1%"


def t9_near_parallax_gt_far():
    src = render_scene("S2", 384, 288, None, 45.0)
    z = src["depth"]
    geom = src["geom"]
    pts = source_world_points(z, geom)
    B = 0.05
    u, v, zc = project_world_points(pts, geom, lateral_pose(B))
    xs = np.tile(np.arange(geom["width"], dtype=np.float64) + 0.5, geom["height"])
    du = np.abs(u - xs).reshape(z.shape)
    near = du[z < 2.5]
    far = du[z > 3.5]
    assert near.size and far.size
    med_near, med_far = float(np.median(near)), float(np.median(far))
    assert med_near > med_far * 1.5, f"near={med_near} far={med_far}"
    return f"median lateral displacement near={med_near:.2f}px > far={med_far:.2f}px"


def t10_occlusion_relation():
    src, pose, gt = synth_pose("S3", "lat")
    details = []
    for m in ("P1", "P3"):
        r = render_method(m, src["rgb"], src["depth"], src["geom"], pose, DEFAULT_PARAMS)
        mt = synthetic_metrics(r, gt)
        details.append(f"{m}:wrong={mt['wrong_coverage_fraction']:.4f},iou={mt['mask_iou_common']:.3f}")
        assert mt["wrong_coverage_fraction"] < 0.03, f"{m} wrong"
        assert mt["mask_iou_common"] > 0.9, f"{m} iou"
    return "; ".join(details)


def t11_hole_mask_correct():
    mask = np.ones((20, 20), dtype=bool)
    mask[:5, 0] = False  # 5 border-connected uncovered pixels
    mask[8:10, 8:10] = False  # 4 px small interior hole
    mask[13:18, 12:17] = False  # 25 px large interior hole
    h = hole_analysis(mask)
    assert int(round(h["uncovered_px"])) == 34, h
    assert int(round(h["border_px"])) == 5, h
    assert int(round(h["small_px"])) == 4, h
    assert int(round(h["large_px"])) == 25, h
    return f"uncovered=34 border=5 small=4 large=25 ({h})"


def t12_reproducible():
    src = render_scene("S4", 384, 288, None, 45.0)
    pose = lateral_pose(0.05)
    a = render_method("P3", src["rgb"], src["depth"], src["geom"], pose, DEFAULT_PARAMS)
    b = render_method("P3", src["rgb"], src["depth"], src["geom"], pose, DEFAULT_PARAMS)
    assert np.array_equal(a["rgb"], b["rgb"]) and np.array_equal(a["mask"], b["mask"]) and np.array_equal(a["depth"], b["depth"])
    return "P3 repeated render bit-identical"


def t13_no_overwrite_history():
    import run_b025
    with tempfile.TemporaryDirectory() as td:
        d = Path(td) / "existing"
        run_b025.ensure_dir(d)
        (d / "x.txt").write_text("keep", encoding="utf-8")
        try:
            run_b025.ensure_dir(d)
        except FileExistsError:
            pass
        else:
            raise AssertionError("ensure_dir allowed overwriting non-empty dir")
        assert (d / "x.txt").read_text(encoding="utf-8") == "keep"
    return "non-empty run dir refused; history preserved"


def main():
    tests = [
        ("inputs_unchanged", t1_inputs_unchanged),
        ("depth_dimensions", t2_depth_dimensions),
        ("no_nan_inf", t3_no_nan_inf),
        ("direction_preserved", t4_direction_preserved),
        ("constant_depth_works", t5_constant_depth_works),
        ("synthetic_plane_and_step", t6_synthetic_plane_and_step),
        ("no_overflow", t7_no_overflow),
        ("center_reprojection", t8_center_reprojection),
        ("near_parallax_gt_far", t9_near_parallax_gt_far),
        ("occlusion_relation", t10_occlusion_relation),
        ("hole_mask_correct", t11_hole_mask_correct),
        ("reproducible", t12_reproducible),
        ("no_overwrite_history", t13_no_overwrite_history),
    ]
    for n, f in tests:
        record(n, f)
    passed = sum(1 for r in RESULTS if r["passed"])
    out = {"passed": passed, "failed": len(RESULTS) - passed, "total": len(RESULTS), "tests": RESULTS}
    (OUT / "tests").mkdir(parents=True, exist_ok=True)
    for p in (OUT / "tests" / "B025_TEST_RESULTS.json", RESEARCH / "B025_TEST_RESULTS.json"):
        p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{passed}/{len(RESULTS)} passed")
    if passed != len(RESULTS):
        sys.exit(1)


if __name__ == "__main__":
    main()
