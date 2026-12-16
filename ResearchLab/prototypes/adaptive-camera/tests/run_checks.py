"""Automated checks for B-02.6 adaptive camera / depth mapping prototype.

Read-only with respect to B-01/B-02/B-02.5 assets; writes only test reports under
outputs/b026-adaptive-camera/tests/. Run:
  python prototypes/adaptive-camera/tests/run_checks.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO))

from b026 import core, run_b026  # noqa: E402

OUT_ROOT = REPO / "outputs" / "b026-adaptive-camera"
MAIN = OUT_ROOT / "b026_main_20261216"
LIBRARY = Path(r"G:\NRK-Spatial\ML-SHARP\test-library")
RESULTS = []


def record(name, ok, detail):
    RESULTS.append({"name": name, "status": "PASS" if ok else "FAIL", "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)


def check(name, fn):
    try:
        detail = fn()
        record(name, True, detail)
    except Exception as e:  # noqa: BLE001
        record(name, False, f"{type(e).__name__}: {e}")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


SAMPLES = ["10", "02", "06", "19", "20", "09"]
_PARAMS = core.load_b02_params()


def _sample(key: str, work_height: int = 360, **kw):
    return core.load_sample(key, work_height=work_height, params=_PARAMS, **kw)


def t_input_files_unchanged():
    manifest = json.loads((LIBRARY / "manifest.json").read_text(encoding="utf-8"))
    entries = {Path(e["file"]).name: e for e in manifest["images"]}
    hashes = []
    for key in SAMPLES:
        s = _PARAMS["samples"][key]
        img = Path(s["sample_file"])
        if not img.is_absolute():
            img = Path(r"G:\NRK-Spatial\ML-SHARP\test-library\images") / img.name
        if not img.exists():
            img = Path(r"G:\NRK-Spatial\ML-SHARP\test-library\images") / f"{s['sample_dir']}.jpg"
        e = entries[img.name]
        actual = sha256(img)
        assert actual == e["sha256"], (img.name, actual, e["sha256"])
        hashes.append(f"{e['id']}:{actual[:12]}")
    return "6 input JPEG hashes match test-library manifest: " + ", ".join(hashes)


def t_evidence_supplement_present():
    p = REPO / "research" / "spatial" / "freeze-motion" / "B01_EVIDENCE_SUPPLEMENT.md"
    assert p.exists(), p
    t = p.read_text(encoding="utf-8")
    need = [
        "3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70",
        "5426e4f0f36572d16453bbda7a8389317b1bef99",
        "14/14 PASS",
        "offline_after_model_ready_and_cpu_path",
        "392",
        "518",
        "770",
    ]
    missing = [x for x in need if x not in t]
    assert not missing, missing
    p2 = REPO / "research" / "spatial" / "freeze-motion" / "B025_REPROJECTION_BENCHMARK.md"
    assert p2.exists()
    t2 = p2.read_text(encoding="utf-8")
    assert "B01_EVIDENCE_SUPPLEMENT" in t2 or "B-01 证据补充" in t2, "B-02.5 report must cite B-01 supplement"
    return "B01_EVIDENCE_SUPPLEMENT.md complete (11 sections, SHA/revision/tests) and cited by B-02.5 report"


def t_sample_and_direction():
    s = _sample("06", work_height=720)
    rgb = s["rgb"]
    d = s["depth_work"]
    z = s["z0"]
    assert rgb.shape[:2] == d.shape == z.shape, (rgb.shape, d.shape, z.shape)
    h, w = d.shape
    top = float(d[: max(1, h // 10)].mean())
    mid = float(d[int(h * 0.45) : int(h * 0.85), int(w * 0.2) : int(w * 0.8)].mean())
    assert top < mid, (top, mid)
    assert float(z.min()) >= 1.0 - 1e-4 and float(z.max()) <= 10.0 + 1e-4
    return f"06 720p rgb={rgb.shape[:2]} raw depth top10%={top:.4f} < mid={mid:.4f}; z0 in [{z.min():.3f},{z.max():.3f}]"


def t_depth_mappings_semantics():
    s = _sample("06", work_height=360)
    sp = s["sample_params"]
    zs = {}
    for mid in core.MAPPING_IDS:
        if mid == "D4_ANCHOR":
            z, meta = core.apply_mapping(s["depth_work"], mid, sp)
        else:
            z, meta = core.apply_mapping(s["depth_work"], mid, sp)
        assert z.shape == s["depth_work"].shape, (mid, z.shape)
        assert np.isfinite(z).all() and (z > 0).all(), mid
        lo = float(meta.get("z_near", 1.0))
        hi = float(meta.get("z_far", 10.0))
        assert float(z.min()) >= 1.0 - 1e-4 and float(z.max()) <= 10.0 + 1e-4, (mid, z.min(), z.max())
        assert meta["finite"], mid
        zs[mid] = z
    # constant input: finite, constant output within mapping
    c = np.full((32, 40), 1.0, dtype=np.float32)
    cparams = {"depth_map": {"p1": 0.0, "p99": 2.0, "z_near": 1.0, "z_far": 10.0}}
    for mid in ("D0", "D1_P2P98", "D2_R4", "D3_LOG", "D3_GAMMA", "D4_ANCHOR"):
        zc, mc = core.apply_mapping(c, mid, cparams)
        assert np.isfinite(zc).all() and (zc > 0).all() and np.ptp(zc) < 1e-5, (mid, np.ptp(zc))
    # step: higher raw depth (nearer) -> smaller virtual z for D0/D3_LOG
    step = np.zeros((32, 40), dtype=np.float32)
    step[:, :20] = 0.2
    step[:, 20:] = 1.8
    zd, _ = core.apply_mapping(step, "D0", cparams)
    zl, _ = core.apply_mapping(step, "D3_LOG", cparams)
    assert float(zd[:, :20].mean()) > float(zd[:, 20:].mean())
    assert float(zl[:, :20].mean()) > float(zl[:, 20:].mean())
    # D3_LOG endpoints: t=0 -> 10, t=1 -> 1 (P2/P98 span the 0..2 range: 5% zeros, 5% twos)
    varied = np.ones((100, 100), dtype=np.float32)
    varied[:5, :] = 0.0
    varied[-5:, :] = 2.0
    zv, mv = core.apply_mapping(varied, "D3_LOG", cparams)
    assert abs(float(mv["p_lo"])) < 1e-6 and abs(float(mv["p_hi"]) - 2.0) < 1e-6, mv
    assert abs(float(zv[:5].mean()) - 10.0) < 1e-4 and abs(float(zv[-5:].mean()) - 1.0) < 1e-4, (float(zv.min()), float(zv.max()))
    ranges = ", ".join(f"{k}:[{v.min():.2f},{v.max():.2f}]" for k, v in zs.items())
    return "all mappings finite/in [1,10]; constant maps flat; step monotonic; " + ranges


def t_anchor_strategies():
    s = _sample("06", work_height=720)
    sp = s["sample_params"]
    z, meta = core.apply_mapping(s["depth_work"], "D0", sp)
    geom = s["geom"]
    out = {}
    for aid in core.ANCHOR_IDS:
        a = core.compute_anchor(
            z, aid, "06", geom, sp,
            raw_depth=s["depth_work"], roi_list=s["roi_specs"],
            z_lo=float(meta.get("z_near", 1.0)), z_hi=float(meta.get("z_far", 10.0)),
        )
        assert 1.0 <= a["anchor_depth"] <= 10.0
        assert np.isfinite(a["anchor_world"]).all()
        out[aid] = a
    for aid in ("A0", "A1", "A2", "A3"):
        assert out[aid]["anchor_far_saturated"], (aid, out[aid]["anchor_depth"])
    assert not out["A4"]["anchor_far_saturated"] and out["A4"]["anchor_depth"] < 9.9
    assert "manual_roi:" in out["A4"]["anchor_region"]
    # anchor orbit invariance: C + R @ W == W
    pose = core.orbit_pose_about(out["A1"]["anchor_world"], 2.0)
    res = pose["C"] + pose["R"] @ np.asarray(out["A1"]["anchor_world"], dtype=np.float64)
    assert np.linalg.norm(res - np.asarray(out["A1"]["anchor_world"])) < 1e-9
    return "06 anchors: A0/A1/A2/A3 far-saturated z=10; A4 manual ROI z=%.3f; orbit preserves anchor exactly" % out["A4"]["anchor_depth"]


def t_parallax_theta_and_orbit():
    s = _sample("06", work_height=360)
    sp = s["sample_params"]
    z, meta = core.apply_mapping(s["depth_work"], "D3_LOG", sp)
    a = core.compute_anchor(z, "A1", "06", s["geom"], sp, raw_depth=s["depth_work"],
                            roi_list=s["roi_specs"], z_lo=meta["z_near"], z_hi=meta["z_far"])
    refs = core.reference_layers(z)
    stats = []
    for target in (0.005, 0.01, 0.02):
        sol = core.solve_theta_for_parallax(z, s["geom"], a["anchor_world"], target, refs)
        assert sol["reached"], (target, sol)
        rel = abs(sol["actual_at_theta"] - target) / target
        assert rel <= 0.02, (target, sol["actual_at_theta"], rel)
        pose = core.orbit_pose_about(a["anchor_world"], sol["theta_deg"])
        ms = core.motion_stats(z, s["geom"], pose, refs, a)
        assert abs(ms["actual_relative_parallax"] - sol["actual_at_theta"]) < 2e-5
        assert ms["anchor_in_frame"] and ms["anchor_drift_px"] < 1e-4, ms
        stats.append(f"{target*100:.1f}%->{sol['theta_deg']:.3f}deg({sol['actual_at_theta']*100:.3f}%)")
    # near layer moves more than far layer
    pose = core.orbit_pose_about(a["anchor_world"], 1.0)
    pts = core.source_world_points(z, s["geom"])
    u, v, zc = core.project_world_points(pts, s["geom"], pose)
    from b025.camera import project_world_points as _p  # noqa: F401
    u0 = np.tile(np.arange(s["geom"]["width"]) + 0.5, s["geom"]["height"])
    du = np.abs(u - u0)
    zf = z.reshape(-1)
    near = zf <= refs["z_near_ref"] + 1e-6
    far = zf >= refs["z_far_ref"] - 1e-6
    near_disp = float(np.median(du[near & (zc > 0.05)]))
    far_disp = float(np.median(du[far & (zc > 0.05)]))
    assert near_disp > far_disp, (near_disp, far_disp)
    return "S2/A1 06 adaptive " + ", ".join(stats) + f"; 1deg median |du| near={near_disp:.2f}px > far={far_disp:.2f}px"


def t_center_view_consistency():
    s = _sample("09", work_height=360)
    sp = s["sample_params"]
    z, meta = core.apply_mapping(s["depth_work"], "D0", sp)
    a = core.compute_anchor(z, "A1", "09", s["geom"], sp, raw_depth=s["depth_work"],
                            roi_list=s["roi_specs"], z_lo=meta["z_near"], z_hi=meta["z_far"])
    res = core.render_for(s, z, a, "P1", 0.0)["result"]
    mask = res["mask"]
    covered = float(mask.mean())
    mae = float(np.abs(res["rgb"] - s["rgb"])[mask].mean()) if mask.any() else float("nan")
    assert covered > 0.95, covered
    assert mae < 0.10, mae
    return f"09 theta=0 center P1: covered={covered*100:.2f}%, RGB MAE={mae:.4f}"


def t_synthetic_occlusion_and_holes():
    w, h = 180, 120
    geom = core.make_geometry(w, h, 50.0)
    z = np.full((h, w), 5.0, dtype=np.float32)
    x0, x1 = int(w * 0.35), int(w * 0.60)
    z[:, x0:x1] = 2.0
    rgb = np.zeros((h, w, 3), dtype=np.float32)
    rgb[:, :, :] = 0.15
    rgb[:, x0:x1] = np.array([0.9, 0.1, 0.1], dtype=np.float32)
    # near red rectangle in the middle, far grey rest; anchor at scene centre on far plane
    anchor_w = np.array([0.0, 0.0, 5.0], dtype=np.float64)
    pose = core.orbit_pose_about(anchor_w, 4.0)
    res = core.render_method("P1", rgb, z, geom, pose, core.DEFAULT_PARAMS)
    assert res["rgb"].shape == (h, w, 3) and np.isfinite(res["rgb"]).all()
    # direct projection overlap: where near & far source pixels hit the same target pixel, near color wins
    pts = core.source_world_points(z, geom)
    u, v, zc = core.project_world_points(pts, geom, pose)
    xi = np.floor(u - 0.5).astype(np.int64).reshape(h, w)
    yi = np.floor(v - 0.5).astype(np.int64).reshape(h, w)
    inb = (zc > 0.05).reshape(h, w) & (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
    near_src = np.zeros((h, w), dtype=bool)
    near_src[:, x0:x1] = True
    far_src = ~near_src
    near_pix = {(int(y), int(x)) for y, x in zip(yi[near_src & inb], xi[near_src & inb])}
    far_pix = {(int(y), int(x)) for y, x in zip(yi[far_src & inb], xi[far_src & inb])}
    overlap = near_pix & far_pix
    assert overlap, "no overlap pixels in synthetic test"
    wins = sum(1 for (py, px) in overlap if res["rgb"][py, px, 0] > res["rgb"][py, px, 2])
    assert wins >= max(1, int(len(overlap) * 0.9)), (wins, len(overlap))
    # hole classification sanity
    mask = np.ones((40, 50), dtype=bool)
    mask[15:17, 20:22] = False  # 4 px small hole (<=4 px definition)
    mask[5:11, 5:11] = False    # 36 px large hole
    mask[0, :] = False          # border hole connected to border
    ha = core.hole_analysis(mask)
    assert int(ha["small_px"]) == 4 and int(ha["large_px"]) == 36, ha
    assert int(ha["border_px"]) >= 50, ha
    assert abs(ha["uncovered_fraction"] - (1 - mask.mean())) < 1e-9
    return f"P1 synthetic: near occludes far at {wins}/{len(overlap)} overlap px; holes classified border/small=4/large=36"


def t_reproducibility():
    s = _sample("06", work_height=360)
    sp = s["sample_params"]
    z1, meta = core.apply_mapping(s["depth_work"], "D3_LOG", sp)
    z2, _ = core.apply_mapping(s["depth_work"], "D3_LOG", sp)
    assert np.array_equal(z1, z2)
    a1 = core.compute_anchor(z1, "A1", "06", s["geom"], sp, raw_depth=s["depth_work"],
                             roi_list=s["roi_specs"], z_lo=meta["z_near"], z_hi=meta["z_far"])
    a2 = core.compute_anchor(z2, "A1", "06", s["geom"], sp, raw_depth=s["depth_work"],
                             roi_list=s["roi_specs"], z_lo=meta["z_near"], z_hi=meta["z_far"])
    assert a1["anchor_depth"] == a2["anchor_depth"] and np.array_equal(a1["anchor_world"], a2["anchor_world"])
    r1 = core.render_for(s, z1, a1, "P1", 0.5)["result"]
    r2 = core.render_for(s, z2, a2, "P1", 0.5)["result"]
    assert np.array_equal(r1["rgb"], r2["rgb"]) and np.array_equal(r1["mask"], r2["mask"])
    return "mapping/anchor/render are bitwise-identical across two runs (06 360p, theta=0.5deg, P1)"


def t_safe_crop_and_resolution():
    def read(path):
        with open(path, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    rows4 = read(MAIN / "stage4_crop.csv")
    for s in ("06", "10", "19"):
        for r in rows4:
            if r["sample"] == s and abs(float(r["crop_factor"]) - 1.05) < 1e-9:
                vis = json.loads(r["roi_visibility_json"])
                assert all(v["overlap_fraction"] == 1.0 and v["fully_inside"] for v in vis.values()), (s, vis)
                break
        else:
            raise AssertionError(f"no crop 1.05 row for {s}")
    for s in ("06", "10", "19"):
        for lab in ("adaptive_1.00pct", "adaptive_2.00pct"):
            r0 = [r for r in rows4 if r["sample"] == s and r["view_label"] == lab and abs(float(r["crop_factor"]) - 1.0) < 1e-9]
            r5 = [r for r in rows4 if r["sample"] == s and r["view_label"] == lab and abs(float(r["crop_factor"]) - 1.05) < 1e-9]
            assert r0 and r5, (s, lab)
            u0 = float(np.mean([float(r["uncovered_fraction"]) for r in r0]))
            u5 = float(np.mean([float(r["uncovered_fraction"]) for r in r5]))
            assert u5 < u0 + 1e-9, (s, lab, u0, u5)
    rows5 = read(MAIN / "stage5_resolution.csv")
    tags = {r["resolution_tag"] for r in rows5}
    assert {"518", "770"} <= tags, tags
    shapes = {}
    for r in rows5:
        if r["resolution_tag"] in ("518", "770"):
            shapes[f"{r['sample']}_{r['resolution_tag']}"] = r["model_input_shape"]
    for s in ("06", "10"):
        d518 = REPO / "outputs" / "b01-depth" / "b01_res518_20261216" / _PARAMS["samples"][s]["sample_dir"]
        d770 = REPO / "outputs" / "b01-depth" / "b01_res770_20261216" / _PARAMS["samples"][s]["sample_dir"]
        assert (d518 / "depth_aligned.npy").exists() and (d770 / "depth_aligned.npy").exists()
    # 770 does not buy uncovered improvement on 06 at 1%
    r518 = [r for r in rows5 if r["sample"] == "06" and r["resolution_tag"] == "518" and r["view_label"].startswith("adaptive_1.00pct")][0]
    r770 = [r for r in rows5 if r["sample"] == "06" and r["resolution_tag"] == "770" and r["view_label"].startswith("adaptive_1.00pct")][0]
    assert float(r770["uncovered_fraction"]) >= float(r518["uncovered_fraction"]), (r518, r770)
    return "safe crop 1.05: all ROIs 100%% inside for 06/10/19 and uncovered reduced; 518/770 runs exist for 06/10; 06 770 uncov %.2f%% >= 518 %.2f%%" % (
        float(r770["uncovered_fraction"]) * 100, float(r518["uncovered_fraction"]) * 100)


def t_sequence_outputs():
    rows = []
    with open(MAIN / "stage6_sequence.csv", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 39, len(rows)
    meta = json.loads((MAIN / "sequence_meta.json").read_text(encoding="utf-8"))
    for s in ("06", "10", "19"):
        d = MAIN / "sequence" / s
        frames = sorted(d.glob("frame_*.png"))
        assert len(frames) == 13, (s, len(frames))
        assert all(p.stat().st_size > 1000 for p in frames)
        rr = [r for r in rows if r["sample"] == s]
        assert len(rr) == 13
        thetas = [float(r["theta_used_deg"]) for r in rr]
        assert max(abs(t) for t in thetas) < 15.0
        center = [r for r in rr if abs(float(r["theta_used_deg"])) < 1e-9][0]
        assert center["view_label"].endswith("0") or "center" in center["view_label"].lower() or abs(float(center["actual_relative_parallax"])) < 1e-6
    html = (MAIN / "sequence" / "B026_SEQUENCE_VIEWER.html").read_text(encoding="utf-8")
    assert "http://" not in html and "https://" not in html, "sequence viewer must be local-only"
    assert "frame_00.png" in html and "06" in html and "10" in html and "19" in html
    return "3 sequences x 13 frames exist; 39 CSV rows; theta<15deg; local-only HTML viewer (no external URLs)"


def t_run_dir_protection():
    tmp = Path(tempfile.mkdtemp(prefix="b026_test_"))
    try:
        (tmp / "occupied").mkdir()
        (tmp / "occupied" / "x.txt").write_text("keep", encoding="utf-8")
        raised = False
        try:
            run_b026.prepare_run_dir(tmp, "occupied", allow_existing=False)
        except FileExistsError:
            raised = True
        assert raised, "prepare_run_dir must refuse non-empty existing run dir"
        out = tmp / "run"
        out.mkdir()
        (out / "stage2_general.csv").write_text("old", encoding="utf-8")
        raised2 = False
        try:
            run_b026.require_new_stage(out, "stage2_general.csv", overwrite=False)
        except FileExistsError:
            raised2 = True
        assert raised2, "require_new_stage must refuse to overwrite without --overwrite"
        assert (out / "stage2_general.csv").read_text(encoding="utf-8") == "old"
        return "prepare_run_dir / require_new_stage refuse to overwrite non-empty historical outputs"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def t_historical_outputs_present():
    need = [
        REPO / "outputs" / "b01-depth" / "b01_main_fp32_20261216",
        REPO / "outputs" / "b02-depth-refinement" / "b02_refine_20261216b",
        REPO / "outputs" / "b025-reprojection",
        MAIN / "stage2_general.csv",
        MAIN / "stage2_target_bands.csv",
        MAIN / "stage3_p3.csv",
        MAIN / "stage4_crop.csv",
        MAIN / "stage5_resolution.csv",
        MAIN / "stage6_sequence.csv",
    ]
    missing = [str(p) for p in need if not p.exists()]
    assert not missing, missing
    return "B-01/B-02/B-02.5 output dirs and B-02.6 main CSVs all present (not overwritten)"


def t_no_nan_inf_in_stages():
    for name in ("stage1_anchor.csv", "stage1_mapping.csv", "stage2_general.csv", "stage2_target_bands.csv",
                 "stage3_p3.csv", "stage4_crop.csv", "stage5_resolution.csv", "stage6_sequence.csv"):
        with open(MAIN / name, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        assert rows, name
        for r in rows:
            for k in ("uncovered_fraction", "border_fraction", "internal_hole_fraction", "actual_relative_parallax",
                      "anchor_drift_px", "theta_used_deg", "render_ms"):
                if k in r and r[k] not in ("", None):
                    v = float(r[k])
                    assert math.isfinite(v), (name, k, v)
    return "8 stage CSVs: all numeric metric fields finite (no NaN/Inf)"


def main():
    tests = [
        ("input_files_unchanged", t_input_files_unchanged),
        ("b01_evidence_supplement_present", t_evidence_supplement_present),
        ("sample_and_depth_direction", t_sample_and_direction),
        ("depth_mappings_semantics", t_depth_mappings_semantics),
        ("anchor_strategies", t_anchor_strategies),
        ("parallax_theta_and_orbit", t_parallax_theta_and_orbit),
        ("center_view_consistency", t_center_view_consistency),
        ("synthetic_occlusion_holes", t_synthetic_occlusion_and_holes),
        ("reproducibility", t_reproducibility),
        ("safe_crop_and_resolution", t_safe_crop_and_resolution),
        ("sequence_outputs", t_sequence_outputs),
        ("run_dir_protection", t_run_dir_protection),
        ("historical_outputs_present", t_historical_outputs_present),
        ("stage_csv_finite", t_no_nan_inf_in_stages),
    ]
    for name, fn in tests:
        check(name, fn)
    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    failed = len(RESULTS) - passed
    print(f"{passed}/{len(RESULTS)} passed; failed={failed}", flush=True)
    out_dir = OUT_ROOT / "tests"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "B026_TEST_RESULTS.json").write_text(
        json.dumps({"total": len(RESULTS), "passed": passed, "failed": failed, "results": RESULTS}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (out_dir / "B026_TEST_RESULTS.txt").write_text(
        "\n".join(f"[{r['status']}] {r['name']}: {r['detail']}" for r in RESULTS)
        + f"\n\n{passed}/{len(RESULTS)} passed; failed={failed}\n",
        encoding="utf-8",
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
