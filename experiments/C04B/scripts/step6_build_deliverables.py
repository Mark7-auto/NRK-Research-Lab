"""Assemble root C04B_CAMERA_BENCHMARK.csv, C04B_PARAMETERS.json, and C04B_FILE_MANIFEST.txt."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from c04b_common import DATA, EXP, SAMPLES, VIEWPORTS, sha256_file, json_safe


def main() -> None:
    audit = json.loads((DATA / "c04b_inputs_audit.json").read_text(encoding="utf-8"))
    anchor = json.loads((DATA / "c04b02_anchor_benchmark.json").read_text(encoding="utf-8"))
    risk_range = json.loads((DATA / "c04b03_risk_and_range_summary.json").read_text(encoding="utf-8"))
    live = json.loads((DATA / "c04b_live_interaction_and_videos.json").read_text(encoding="utf-8"))
    render_rows = {
        (r["viewport"], r["sample"], r["name"]): r
        for r in csv.DictReader((DATA / "C04B_RENDER_BENCHMARK.csv").open(encoding="utf-8-sig"))
    }
    grid_rows = list(csv.DictReader((DATA / "C04B_TRAJECTORY_GRID.csv").open(encoding="utf-8-sig")))

    # Merge render mask stats into C04B_CAMERA_BENCHMARK.csv alongside geometry grid rows
    merged = []
    for r in grid_rows:
        s = r["sample"]
        reg = r["regime"]
        traj = r["trajectory"]
        d = r["direction"]
        t_pct = int(round(float(r["target_parallax"]) * 100)) if float(r["target_parallax"]) in (0.01, 0.02, 0.03, 0.04, 0.06) else None
        rname = None
        if t_pct is not None:
            if reg == "prod_limited_auto" and traj == "T0":
                rname = f"T0_{d}_{t_pct}pct"
            elif reg == "adaptive_safe" and traj == "T4":
                rname = f"T4safe_{d}_{t_pct}pct"
            elif reg == "geo_unrestricted" and d == "h_right" and t_pct == 3:
                rname = f"cmp3pct_{traj}_h_right"
        rm = render_rows.get(("desktop_1264x805", s, rname)) if rname else None
        merged.append({
            **r,
            "render_file": rm["name"] if rm else "",
            "webgl_uncovered05_pct": rm["uncovered05Pct"] if rm else "",
            "webgl_boundary_exposed_pct": rm["boundaryExposedPct"] if rm else "",
            "webgl_internal_hole_pct": rm["internalHolePct"] if rm else "",
            "webgl_semi_transparent_pct": rm["semiTransparentPct"] if rm else "",
            "webgl_hf_ratio": rm["hfLapVarRatio"] if rm else "",
            "webgl_changed_pct": rm["changedPct"] if rm else "",
        })

    out_csv = EXP / "C04B_CAMERA_BENCHMARK.csv"
    with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(merged[0].keys()))
        w.writeheader()
        w.writerows(merged)

    params = {
        "experiment": "C-04B",
        "title": "自适应空间摄影机与有效运动范围提升",
        "date": "2026-12-18",
        "workspace": str(EXP),
        "samples": {
            k: {
                "path": str(SAMPLES[k]["ply"]),
                "sha256": audit[k]["sha256"],
                "file_size_bytes": audit[k]["file_size_bytes"],
                "vertex_count": audit[k]["vertex_count"],
                "backend": audit[k]["backend"],
                "camera": audit[k]["camera"],
                "anchors_desktop_F0": {ak: av["depth"] for ak, av in anchor[k]["desktop_1264x805_F0"]["estimates"].items()},
                "risk_profile": risk_range[k]["risk"],
                "live_js_metrics": {
                    "calibrationMs": live[k]["calibrationMs"],
                    "updateP50Ms": live[k]["updateP50Ms"],
                    "gpuSyncP50Ms": live[k]["gpuSyncP50Ms"],
                    "gpuSyncP95Ms": live[k]["gpuSyncP95Ms"],
                    "anchorDepth": live[k]["anchorDepth"],
                    "calibration": live[k]["calibration"],
                    "temporal": live[k]["temporal"],
                },
            }
            for k in SAMPLES
        },
        "viewports": VIEWPORTS,
        "recommended_algorithm": {
            "anchor": "A5 (Foreground-cluster with horizon-aware lower-center prior & valley segmentation)",
            "trajectory": "T4 (Adaptive translation + orbit hybrid with scene-risk bounds)",
            "solver": "Monotonic low-angle search + bidirectional robust parallax + visibility/crop guards",
            "fov_policy": "F2 (preserve F0 framing, fix panByPixels tanV) for backward compatibility; F1_cover_exact optional for zero initial border on aspect mismatch",
        },
    }
    (EXP / "C04B_PARAMETERS.json").write_text(json.dumps(json_safe(params), ensure_ascii=False, indent=2), encoding="utf-8")
    print("Wrote C04B_CAMERA_BENCHMARK.csv and C04B_PARAMETERS.json")


def build_manifest() -> None:
    entries = []
    for p in sorted(EXP.rglob("*")):
        if not p.is_file() or p.name == "C04B_FILE_MANIFEST.txt":
            continue
        rel = p.relative_to(EXP).as_posix()
        entries.append(f"{rel}\t{p.stat().st_size}\t{sha256_file(p)}")
    header = "# C-04B file manifest generated 2026-12-18; columns: relative_path<TAB>bytes<TAB>sha256; manifest itself excluded\n"
    (EXP / "C04B_FILE_MANIFEST.txt").write_text(header + "\n".join(entries) + "\n", encoding="utf-8")
    print(f"Wrote C04B_FILE_MANIFEST.txt ({len(entries)} files)")


if __name__ == "__main__":
    main()
    build_manifest()
