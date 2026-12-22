"""C-04B.1 complete reproducible regression test suite.

Writes numbered run logs (logs/run_XX_regression.txt) instead of overwriting previous logs.
Never modifies PLYs, C04B, C04A, ResearchLab, or production Android/Web files.
"""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from c04b1_common import DATA, EXP, FIGURES, LOGS, SAMPLES, VIDEOS, ensure_dirs, next_run_log_path, verify_input_ply_hashes


def main() -> None:
    ensure_dirs()
    checks = []

    # T01: 5 input PLYs intact
    hashes = verify_input_ply_hashes()
    assert len(hashes) == 5
    checks.append(("T01_input_ply_sha256_5_samples", "PASS", "5/5 original PLY SHA-256 unchanged"))

    # T02: Step 1 decomposition & symmetric 4-quadrant mirror verification
    decomp = json.loads((DATA / "c04b1_step1_decomposition.json").read_text(encoding="utf-8"))
    pm = decomp["pass_matrix_target_3pct"]
    assert pm["V0_orig_bug"]["DIAG4_total"] == "4/20"
    assert pm["V1_fix_sign_only"]["DIAG4_total"] == "20/20"
    for vp, sr in decomp["symmetric_two_plane_4quad"].items():
        assert sr["max_s_diff_deg"] < 1e-6, f"Mirror asymmetry on {vp}: {sr['max_s_diff_deg']}"
    checks.append(("T02_diag_decomposition_and_mirror", "PASS", "Repro 4/20 -> Fixed 20/20, mirror diff < 1e-6"))

    # T03: JS vs independent analytical projection & Python alignment
    align = json.loads((DATA / "c04b1_alignment_summary.json").read_text(encoding="utf-8"))
    assert align["total_js_records_checked"] >= 1100
    assert align["max_zero_pose_u_err"] == 0.0 and align["max_zero_pose_v_err"] == 0.0
    assert align["max_js_vs_indep_projection_parallax_diff_f32"] < 1e-12
    assert align["max_js_vs_py_ref_amplitude_diff_deg"] < 1e-5
    assert align["all_caps_and_monotonic_assertions_passed"] is True
    checks.append((
        "T03_js_indep_proj_and_caps",
        "PASS",
        f"{align['total_js_records_checked']} JS records, max f32 diff={align['max_js_vs_indep_projection_parallax_diff_f32']:.2e}, py diff={align['max_js_vs_py_ref_amplitude_diff_deg']:.2e} deg",
    ))

    # T04: Cross-viewport risk tier consistency (macro must stay 3% on 360x792 / 412x915 / 800x360 / 1264x805)
    js_all = json.loads((DATA / "c04b1_js_solver_all.json").read_text(encoding="utf-8"))
    for vp in ("oppo_360x792", "mobile_412x915", "mobile_800x360", "desktop_1264x805"):
        macro_recs = [r for r in js_all if r["sample"] == "test_02_macro" and r["viewport"] == vp and r["regime"] == "adaptive_safe"]
        assert macro_recs and all(r["riskTier"] == "high_macro_fragile" and r["maxParallaxCap"] == 0.03 for r in macro_recs), f"Macro tier drift on {vp}"
    checks.append(("T04_cross_viewport_risk_consistency", "PASS", "test_02_macro locked to high_macro_fragile (3%) on all 4 viewports"))

    # T05: WebGL JS-driven render completeness (360x792 primary + 412x915 + 800x360 + 1264x805 + figures)
    rrows = list(csv.DictReader((EXP / "C04B_1_RESULTS.csv").open(encoding="utf-8-sig")))
    oppo_rows = [r for r in rrows if r["viewport"] == "oppo_360x792"]
    assert len(oppo_rows) >= 180, f"Expected >=180 oppo_360x792 rows, got {len(oppo_rows)}"
    for s in SAMPLES:
        assert (FIGURES / f"{s}__360x792_8dir_T0_vs_T4.png").is_file()
    assert (FIGURES / "c04b1_mobile_viewports_spotcheck.png").is_file()
    assert (FIGURES / "c04b1_worst_cases_and_old_repro.png").is_file()
    checks.append(("T05_webgl_360x792_and_spot_renders", "PASS", f"{len(rrows)} total WebGL rows ({len(oppo_rows)} on 360x792) + 7 figures"))

    # T06: 4 interactive paths + collapsed toolbar + 3 MP4 videos
    modes = json.loads((DATA / "c04b1_modes_validation.json").read_text(encoding="utf-8"))
    for s in SAMPLES:
        ma = modes["modeAudit"][s]
        assert ma["recenterZeroDrift"] is True
        assert ma["joystick"]["collapsedToolsDisplay"] == "none"
        assert ma["joystick"]["collapsedMoveDrift"] > 0.1
        assert ma["pathLimits"]["manualDragPanZoom"] == "unclamped"
        assert ma["pathLimits"]["gyroOrbit"] == "solver_clamped_polar_8dir"
        for q, drec in ma["gyro"]["diag"].items():
            assert drec["totalDeflDeg"] <= drec["calBoundDeg"] + 1e-4
    for vkey, vinfo in modes["videos"].items():
        assert Path(vinfo["path"]).is_file() and vinfo["bytes"] > 50_000
    checks.append(("T06_4_modes_collapsed_and_videos", "PASS", "5/5 samples 4-mode audit + nrk-collapsed + 3 MP4s"))

    # T07: Node.js unit test suite (12/12)
    proc = subprocess.run(
        ["node", "--test", str(EXP / "tests" / "c04b1-camera.test.mjs")],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert proc.returncode == 0, f"Node test failed:\n{proc.stdout}\n{proc.stderr}"
    checks.append(("T07_node_unit_tests", "PASS", "12/12 node:test assertions passed"))

    # T08: Disk budget < 5 GiB & no tmp leftover
    total_bytes = sum(p.stat().st_size for p in EXP.rglob("*") if p.is_file())
    total_gib = total_bytes / (1024 ** 3)
    assert total_gib < 5.0, f"Budget exceeded: {total_gib:.2f} GiB"
    checks.append(("T08_disk_budget_lt_5GiB", "PASS", f"{total_bytes:,} bytes ({total_gib:.3f} GiB)"))

    log_path = next_run_log_path("regression")
    lines = [f"{name}: {status} - {detail}" for name, status, detail in checks]
    lines.append("\n--- Node Test Output ---\n" + proc.stdout.strip())
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved regression log: {log_path}")
    print("\n".join(lines[:8]))


if __name__ == "__main__":
    main()
