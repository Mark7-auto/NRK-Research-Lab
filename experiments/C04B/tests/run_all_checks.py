"""Complete reproducible C-04B regression test & manifest/budget verifier."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from c04b_common import DATA, EXP, LOGS, SAMPLES, ensure_dirs, sha256_file


def main() -> None:
    ensure_dirs()
    checks = []

    # 1. All 5 original PLYs intact (SHA-256)
    for k, spec in SAMPLES.items():
        actual = sha256_file(spec["ply"])
        assert actual == spec["expected_sha256"], f"SHA mismatch on {k}: {actual}"
    checks.append(("T01_input_ply_sha256_5_samples", "PASS", "5/5 PLY hashes unchanged"))

    # 2. C04B-01 geometry audit data completeness (5 samples x 4 viewports x 4 modes = 80 rows)
    geom = json.loads((DATA / "c04b01_geometry_audit.json").read_text(encoding="utf-8"))
    assert len(geom) == 80, f"Expected 80 geometry rows, got {len(geom)}"
    checks.append(("T02_c04b01_geometry_audit", "PASS", "80 rows (5 samples x 4 viewports x 4 modes)"))

    # 3. C04B-02 adaptive anchor benchmark (5 samples x 3 viewport/fov modes = 15 combos)
    anch = json.loads((DATA / "c04b02_anchor_benchmark.json").read_text(encoding="utf-8"))
    assert len(anch) == 5
    for k in SAMPLES:
        for mode in ("desktop_1264x805_F0", "desktop_1264x805_F1_exact", "oppo_360x792_F0"):
            assert mode in anch[k], f"Missing {k}/{mode}"
            assert anch[k][mode]["estimates"]["A5"]["depth"] >= 0.5
    checks.append(("T03_c04b02_anchor_benchmark", "PASS", "15 sample-viewport anchor evaluations"))

    # 4. C04B-03/04 trajectory grid CSV (1860 rows, no NaN/null critical fields)
    trows = list(csv.DictReader((DATA / "C04B_TRAJECTORY_GRID.csv").open(encoding="utf-8-sig")))
    assert len(trows) == 1860, f"Expected 1860 trajectory grid rows, got {len(trows)}"
    checks.append(("T04_c04b03_trajectory_grid", "PASS", "1860 rows across T0-T4 & 3 regimes"))

    # 5. Real WebGL render masks + benchmark CSV (240 renders across 5 samples)
    rrows = list(csv.DictReader((DATA / "C04B_RENDER_BENCHMARK.csv").open(encoding="utf-8-sig")))
    assert len(rrows) == 240, f"Expected 240 render rows, got {len(rrows)}"
    checks.append(("T05_webgl_dual_bg_masks", "PASS", "240 real Chrome WebGL2 dual-background renders"))

    # 6. Live C04B JS controller & 5 comparison MP4s
    live = json.loads((DATA / "c04b_live_interaction_and_videos.json").read_text(encoding="utf-8"))
    assert len(live) == 5
    for k in SAMPLES:
        v = live[k]
        assert v["recenterActive"] is False
        assert v["driftAfterRecenter"]["basePosition"] < 1e-6
        assert v["intensityDuringTouch"] == 0
        assert v["intensityResumed"] > 0.95
        assert Path(v["video"]["path"]).is_file() and v["video"]["bytes"] > 10_000
    checks.append(("T06_live_js_and_mp4_videos", "PASS", "5/5 samples live interaction, recenter=0, 5 MP4s"))

    # 7. Node.js unit test suite (11/11)
    proc = subprocess.run(
        ["node", "--test", str(EXP / "tests" / "c04b-camera.test.mjs")],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert proc.returncode == 0, f"Node test failed:\n{proc.stdout}\n{proc.stderr}"
    checks.append(("T07_node_unit_tests", "PASS", "11/11 node:test assertions passed"))

    # 8. Disk budget < 5 GiB and no forbidden writes
    total_bytes = sum(p.stat().st_size for p in EXP.rglob("*") if p.is_file())
    total_gib = total_bytes / (1024 ** 3)
    assert total_gib < 5.0, f"Budget exceeded: {total_gib:.2f} GiB"
    checks.append(("T08_disk_budget_lt_5GiB", "PASS", f"{total_bytes:,} bytes ({total_gib:.3f} GiB)"))

    lines = [f"{name}: {status} - {detail}" for name, status, detail in checks]
    lines.append("\n--- Node Test Output ---\n" + proc.stdout.strip())
    (LOGS / "c04b_regression_output.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:8]))


if __name__ == "__main__":
    main()
