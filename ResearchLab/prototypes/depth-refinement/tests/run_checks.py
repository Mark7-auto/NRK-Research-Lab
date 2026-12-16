import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from b02_refine import algorithms, config, io_utils, reprojection  # noqa: E402

RESULTS = []


def record(name, ok, detail):
    RESULTS.append({"name": name, "status": "PASS" if ok else "FAIL", "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)


def check(name, fn):
    try:
        detail = fn()
        record(name, True, detail)
    except Exception as e:
        record(name, False, f"{type(e).__name__}: {e}")


def _params(aligned):
    return {"filter_lo": float(aligned.min()), "filter_hi": float(aligned.max())}


def _step_case(h=96, w=128):
    raw = np.zeros((h // 2, w // 2), dtype=np.float32)
    raw[:, : w // 4] = 0.3
    raw[:, w // 4:] = 1.8
    aligned = algorithms.bicubic(raw, h, w)
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    rgb[:, :, :] = 35
    rgb[:, w // 2:, :] = 225
    return raw, aligned, rgb


def t_inputs_unchanged():
    import hashlib
    b01 = config.B01_RUN_DEFAULT
    # actual input image hashes vs B-01 manifest
    checked = []
    for sid in config.SAMPLE_IDS:
        run = io_utils.load_json(b01 / config.SAMPLE_DIRS[sid] / "run.json")
        img = config.LIBRARY_DIR / run["sample_file"]
        if not img.exists():
            raise FileNotFoundError(img)
        h = hashlib.sha256()
        with open(img, "rb") as f:
            while True:
                b = f.read(8 * 1024 * 1024)
                if not b:
                    break
                h.update(b)
        if h.hexdigest() != run["input_sha256"]:
            raise AssertionError(f"{run['sample_file']} hash differs from B-01 manifest")
        checked.append(sid)
    # before/after records from latest refinement run
    before_files = sorted(config.B02_OUTPUT_ROOT.glob("b02_refine_*/input_hashes_before.json"), key=lambda p: p.stat().st_mtime)
    if not before_files:
        raise AssertionError("no input_hashes_before.json found; run refinement first")
    latest = before_files[-1].parent
    before = io_utils.load_json(latest / "input_hashes_before.json")
    after = io_utils.load_json(latest / "input_hashes_after.json")
    if before != after:
        raise AssertionError("B-01 input hashes changed during refinement run")
    return f"{len(checked)} input images match B-01 manifest; {len(before)} B-01 hashes identical before/after ({latest.name})"


def t_output_dimensions():
    raw, aligned, rgb = _step_case()
    sp = _params(aligned)
    details = []
    for aid in config.ALGORITHM_IDS:
        out = algorithms.apply_algorithm(aid, aligned, raw, rgb, sp)
        assert out.shape == aligned.shape, (aid, out.shape)
        assert out.dtype == np.float32, (aid, out.dtype)
        details.append(aid)
    return "all R0-R5 shape (96,128) float32"


def t_no_nan_inf():
    raw, aligned, rgb = _step_case()
    sp = _params(aligned)
    for aid in config.ALGORITHM_IDS:
        out = algorithms.apply_algorithm(aid, aligned, raw, rgb, sp)
        assert np.isfinite(out).all(), f"{aid} non-finite"
    return "all R0-R5 finite on synthetic step"


def t_depth_direction():
    raw, aligned, rgb = _step_case()
    sp = _params(aligned)
    for aid in config.ALGORITHM_IDS:
        out = algorithms.apply_algorithm(aid, aligned, raw, rgb, sp)
        a = aligned[::4, ::4].reshape(-1)
        b = out[::4, ::4].reshape(-1)
        corr = float(np.corrcoef(a, b)[0, 1])
        assert corr > 0.95, f"{aid} corr={corr}"
        assert float(out[:, out.shape[1] // 2:].mean()) > float(out[:, : out.shape[1] // 2].mean()), f"{aid} direction flipped"
    return "all R0-R5 corr>0.95 and right side (nearer 1.8) > left side (0.3)"


def t_constant_depth():
    h, w = 64, 80
    raw = np.full((h // 2, w // 2), 1.5, dtype=np.float32)
    aligned = np.full((h, w), 1.5, dtype=np.float32)
    rgb = np.random.default_rng(1).integers(0, 256, size=(h, w, 3), dtype=np.uint8)
    sp = _params(aligned)
    for aid in config.ALGORITHM_IDS:
        out = algorithms.apply_algorithm(aid, aligned, raw, rgb, sp)
        assert np.isfinite(out).all(), aid
        assert np.allclose(out, 1.5, atol=1e-3), f"{aid} min={out.min()} max={out.max()}"
    return "all R0-R5 preserve constant 1.5 within 1e-3"


def t_planar_step():
    h, w = 96, 128
    # planar ramp
    raw_lin = np.zeros((h // 2, w // 2), dtype=np.float32)
    raw_lin[:] = 0.2 + 1.5 * np.linspace(0, 1, w // 2, dtype=np.float32)[None, :]
    aligned_lin = algorithms.bicubic(raw_lin, h, w)
    rgb_lin = np.tile(np.linspace(30, 220, w, dtype=np.uint8)[None, :, None], (h, 1, 3))
    sp_lin = _params(aligned_lin)
    for aid in config.ALGORITHM_IDS:
        out = algorithms.apply_algorithm(aid, aligned_lin, raw_lin, rgb_lin, sp_lin)
        d = np.abs(out - aligned_lin) / max(sp_lin["filter_hi"] - sp_lin["filter_lo"], 1e-6)
        assert float(d.mean()) < 0.015, f"planar {aid} mean={d.mean():.4f}"
    # step contrast preservation
    raw, aligned, rgb = _step_case(h, w)
    sp = _params(aligned)
    ref_contrast = float(aligned[:, w // 2:].mean() - aligned[:, : w // 2].mean())
    for aid in config.ALGORITHM_IDS:
        out = algorithms.apply_algorithm(aid, aligned, raw, rgb, sp)
        contrast = float(out[:, w // 2:].mean() - out[:, : w // 2].mean())
        assert contrast > 0.8 * ref_contrast, f"step {aid} contrast {contrast:.3f} vs ref {ref_contrast:.3f}"
    return f"planar mean|delta|<0.015; step contrast >0.8*ref ({ref_contrast:.2f}) for all"


def t_no_overflow():
    h, w = 64, 80
    rng = np.random.default_rng(2)
    aligned = rng.normal(1.0, 0.3, size=(h, w)).astype(np.float32)
    aligned[0, 0] = 1000.0
    raw = aligned[::2, ::2].copy()
    rgb = rng.integers(0, 256, size=(h, w, 3), dtype=np.uint8)
    sp = _params(aligned)
    for aid in config.ALGORITHM_IDS:
        out = algorithms.apply_algorithm(aid, aligned, raw, rgb, sp)
        assert np.isfinite(out).all(), f"{aid} non-finite"
        assert float(np.abs(out).max()) < 1e4, f"{aid} severe overflow max={np.abs(out).max()}"
        if aid in ("R3", "R4", "R5"):
            tol = 0.05 * (sp["filter_hi"] - sp["filter_lo"])
            assert float(out.min()) >= sp["filter_lo"] - tol and float(out.max()) <= sp["filter_hi"] + tol, f"{aid} out of range"
    return "large outlier stays finite, no severe overflow, R3-R5 within input range tolerance"


def _geom(w=64, h=48, anchor=5.0):
    g = reprojection.geometry_for(w, h, 50.0, anchor)
    g["conflict_rel_anchor"] = 0.05
    return g


def t_center_view():
    w, h = 64, 48
    g = _geom(w, h, 5.0)
    z = np.full((h, w), 5.0, dtype=np.float32)
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    rgb[..., 0] = np.arange(w, dtype=np.uint8)[None, :] * 3
    rgb[..., 1] = np.arange(h, dtype=np.uint8)[:, None] * 4
    rgb[..., 2] = 100
    pts = reprojection.build_points(z, g)
    out = reprojection.render_view(pts, rgb.reshape(-1, 3), 0.0, g, 1.0, 10.0)
    assert out["stats"]["uncovered_fraction"] == 0.0, out["stats"]["uncovered_fraction"]
    assert out["stats"]["center_psnr_db_valid"] > 40.0, out["stats"]["center_psnr_db_valid"]
    assert np.array_equal(out["rgb"], rgb), f"max diff {np.abs(out['rgb'].astype(int)-rgb.astype(int)).max()}"
    return f"center PSNR={out['stats']['center_psnr_db_valid']:.1f} dB, uncovered=0, max pixel diff=0"


def t_parallax():
    g = _geom(64, 48, 5.0)
    th = math.radians(2.0)
    t, c, r = reprojection.pose_for(2.0, 5.0)
    us = []
    for zval in (2.5, 8.0):
        p = np.array([0.0, 0.0, zval], dtype=np.float32)
        pc = (p - c.astype(np.float32)) @ r.astype(np.float32)
        u = g["fx"] * float(pc[0]) / float(pc[2]) + g["cx"]
        us.append(abs(u - g["cx"]))
    assert us[0] > us[1] * 1.5, us
    return f"2deg shift near={us[0]:.3f}px > far={us[1]:.3f}px"


def t_occlusion():
    g = _geom(64, 48, 5.0)
    pts = np.array([[0.0, 0.0, 4.0], [0.0, 0.0, 8.0]], dtype=np.float32)
    cols = np.array([[255, 0, 0], [0, 0, 255]], dtype=np.uint8)
    out = reprojection.render_view(pts, cols, 0.0, g, 1.0, 10.0)
    px, py = 32, 24
    assert int(out["stats"]["multi_cover_pixels"]) == 1, out["stats"]
    assert tuple(out["rgb"][py, px].tolist()) == (255, 0, 0), out["rgb"][py, px]
    assert out["stats"]["occluded_point_fraction"] > 0.49, out["stats"]
    return "z-buffer picks near red point at overlapping pixel; occluded fraction=0.5"


def t_hole_mask():
    w, h = 64, 48
    g = _geom(w, h, 5.0)
    z = np.full((h, w), 5.0, dtype=np.float32)
    rgb = np.full((h, w, 3), 120, dtype=np.uint8)
    pts = reprojection.build_points(z, g)
    out = reprojection.render_view(pts, rgb.reshape(-1, 3), 4.0, g, 1.0, 10.0)
    st = out["stats"]
    total = w * h
    covered = st["covered_pixels"]
    assert covered == int((out["mask"] > 0).sum()), (covered, int((out["mask"] > 0).sum()))
    holes = total - covered
    cats = st["hole_border_pixels"] + st["hole_small_pixels"] + st["hole_large_pixels"]
    assert cats == holes, (cats, holes)
    assert abs(st["uncovered_fraction"] - holes / total) < 1e-9
    assert st["hole_border_pixels"] > 0, "expected border holes at +4deg"
    return f"mask consistent; holes={holes} = border({st['hole_border_pixels']})+small({st['hole_small_pixels']})+large({st['hole_large_pixels']})"


def t_reproducibility():
    raw, aligned, rgb = _step_case(64, 96)
    sp = _params(aligned)
    for aid in ("R3", "R4", "R5"):
        a = algorithms.apply_algorithm(aid, aligned, raw, rgb, sp)
        b = algorithms.apply_algorithm(aid, aligned, raw, rgb, sp)
        assert np.array_equal(a, b), f"{aid} nondeterministic"
    return "R3/R4/R5 bitwise identical across two runs"


def t_no_overwrite():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        rd = io_utils.prepare_run_dir(root, "hist")
        (rd / "x.txt").write_text("keep", encoding="utf-8")
        try:
            io_utils.prepare_run_dir(root, "hist")
            raise AssertionError("non-empty run dir was overwritten/reused")
        except FileExistsError:
            pass
        assert (rd / "x.txt").read_text(encoding="utf-8") == "keep"
    return "prepare_run_dir refuses existing non-empty directory and preserves content"


def t_roi_boxes():
    b01 = config.B01_RUN_DEFAULT
    for sid in config.SAMPLE_IDS:
        run = io_utils.load_json(b01 / config.SAMPLE_DIRS[sid] / "run.json")
        rois = io_utils.roi_boxes(sid, int(run["input_height"]), int(run["input_width"]))
        assert len(rois) >= 2
        for r in rois:
            x0, y0, x1, y1 = r["box_xyxy"]
            assert 0 <= x0 < x1 <= run["input_width"] and 0 <= y0 < y1 <= run["input_height"], (sid, r)
    return "all 12 ROI boxes valid and inside bounds"


TESTS = [
    ("inputs_unchanged", t_inputs_unchanged),
    ("output_depth_dimensions", t_output_dimensions),
    ("no_nan_or_inf", t_no_nan_inf),
    ("depth_direction_preserved", t_depth_direction),
    ("constant_depth_handling", t_constant_depth),
    ("planar_and_step_synthetic", t_planar_step),
    ("no_severe_overflow", t_no_overflow),
    ("center_view_reprojection_consistent", t_center_view),
    ("near_parallax_gt_far", t_parallax),
    ("occlusion_relationship_correct", t_occlusion),
    ("hole_mask_correct", t_hole_mask),
    ("reproducible_results", t_reproducibility),
    ("no_overwrite_existing_runs", t_no_overwrite),
    ("roi_boxes_valid", t_roi_boxes),
]


def main():
    for name, fn in TESTS:
        check(name, fn)
    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    failed = len(RESULTS) - passed
    config.B02_OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    out = {"tests": RESULTS, "passed": passed, "failed": failed, "total": len(RESULTS)}
    io_utils.save_json(config.B02_OUTPUT_ROOT / "test_results.json", out)
    lines = [f"[{r['status']}] {r['name']}: {r['detail']}" for r in RESULTS]
    lines.append(f"\n{passed}/{len(RESULTS)} passed; failed={failed}\n")
    text = "\n".join(lines)
    (config.B02_OUTPUT_ROOT / "test_results.txt").write_text(text, encoding="utf-8")
    print("\n" + text)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
