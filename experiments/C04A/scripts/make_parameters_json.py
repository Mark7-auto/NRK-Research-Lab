"""Generate C04A_PARAMETERS.json from measured artifacts (read-only on inputs)."""
import csv
import json
from pathlib import Path

BASE = Path(r"G:\NRK-Spatial\experiments\C04A")
DATA = BASE / "data"

audit = json.loads((DATA / "ply_audit_summary.json").read_text(encoding="utf-8"))
perf = json.loads((DATA / "C04A_performance_summary.json").read_text(encoding="utf-8"))
sweep = json.loads((DATA / "C04A_angle_sweep_summary.json").read_text(encoding="utf-8"))

samples = {}
for name in ("test_10_portrait", "test_02_macro", "06_architecture_blue_sky"):
    a = audit[name]
    p = perf[name]
    samples[name] = {
        "path": a["path"],
        "sha256": a["sha256"],
        "file_size_bytes": a["file_size_bytes"],
        "vertex_count": a["vertex_count"],
        "data_offset_bytes": a["data_offset"],
        "vertex_dtype": "float32 x 14 properties (binary_little_endian)",
        "metadata": a["metadata"],
        "audit_stats": {
            k: v for k, v in a.items()
            if k not in ("sample", "path", "file_size_bytes", "sha256", "header_text", "header_elements", "metadata", "vertex_count", "vertex_dtype", "data_offset")
        },
        "performance": {
            "canvas": p["canvas"],
            "fov_deg": p["fov"],
            "aspect": p["aspect"],
            "gpu": p["gpu"],
            "benchmarks": p["benchmarks"],
            "sync_render_ms_p50": p["syncRenderMs_p50"],
            "sync_render_ms_p95": p["syncRenderMs_p95"],
            "sync_render_ms_min": p["syncRenderMs_min"],
            "sync_render_ms_max": p["syncRenderMs_max"],
            "sync_render_ms_mean": p["syncRenderMs_mean"],
            "cpu_issue_ms_p50": p["cpuIssueMs_p50"],
            "fps_equivalent_p50": p["fpsEquivalent_p50"],
            "js_heap_peak_bytes": p["jsHeapPeakBytes"],
            "vram_texture_bytes": p.get("vramTexBytes"),
            "process_memory_bytes": p.get("processMemory", {}).get("bytes"),
        },
        "angle_sweep_rows": sum(len(v) if isinstance(v, list) else 0 for v in sweep.get(name, {}).values()) if isinstance(sweep.get(name), dict) else None,
    }

rows = list(csv.DictReader((BASE / "C04A_CAMERA_COMPARISON.csv").open(encoding="utf-8-sig", newline="")))
theta0 = {}
for name in ("test_10_portrait", "test_02_macro", "06_architecture_blue_sky"):
    theta0[name] = {}
    for key, pct in (("1pct", "1pct"), ("2pct", "2pct"), ("3pct", "3pct")):
        row = next(r for r in rows if r["record_type"] == "grid" and r["sample"] == name and r["name"] == f"grid_h_right_{pct}")
        theta0[name][key] = float(row["amplitude_deg"])

out = {
    "experiment": "C-04A",
    "title": "空间模型有效运动范围与破损原因专项诊断",
    "date": "2026-12-18",
    "workspace": str(BASE),
    "data_boundary": {
        "only_output_dir": str(BASE),
        "original_ply_modified": False,
        "production_source_modified": False,
        "historical_results_modified": False,
        "model_rerun": False,
        "new_model_or_download": False,
        "apk_built_or_installed": False,
        "phone_operated": False,
        "git_commit_or_push": False,
        "output_budget_gib": 5,
        "measurement_platform": "Windows desktop Chrome via CDP; NOT Android real device",
    },
    "environment": {
        "browser": "Google Chrome (desktop, Ego Browser/CDP)",
        "viewport": {"width": 1264, "height": 805, "dpr": 1},
        "gpu": perf["test_10_portrait"]["gpu"],
        "viewer_asset_source": r"G:\NRK-Spatial\ML-SHARP\workspace\vendor\ML-Sharp-QNN\app\src\main\assets\viewer",
        "experiment_server": "scripts/experiment_server.mjs",
        "harness": "scripts/c04a_harness.js",
        "fov_rule": "production: fov_y = 2*atan(image_height / (2*fy)) from PLY intrinsic; C03.1 desktop_server fallback FOV50 is NOT used",
        "why_production_fov": "PlyPreviewServer.kt reads row-major intrinsic and uses fx/fy; the earlier C03/C03.1 desktop replica read fy at offset 4 and fell back to 50 degrees. C04A uses the production rule for all renders so visual range matches Android framing.",
    },
    "viewer_semantics": {
        "ply_to_viewer_transform": "(-x, -y, z) via 180 deg local rotation about Z",
        "opacity": "alpha = sigmoid(opacity_logit)",
        "scale": "linear scale = exp(scale_log)",
        "rotation": "unit quaternion (w,x,y,z); viewer calls quaternion.set(x,y,z,w)",
        "color_base": "rgb = 0.5 + 0.28209479177387814 * f_dc",
        "sample_points": 4096,
        "sample_index_rule": "floor((i + 0.5) * vertex_count / desired)",
        "base_pose": {
            "position": [0, 0, 0],
            "angles_deg": [0, -180, 0],
            "distance": 5,
            "anchor": [0, 0, 5],
        },
        "anchor_definition": "focusPoint(basePose) = base position + forward * distance; production default distance is 5 scene units for every sample",
        "clear_color_rgb": [10, 10, 15],
        "black_pixel_rule": "max(R,G,B) <= 18",
    },
    "targets": {
        "parallax_pct": [0, 0.5, 1, 1.5, 2, 3, 4, 5, 8],
        "grid_directions_deg": {
            "h_left": "negative yaw (camera orbits left around anchor)",
            "h_right": "positive yaw",
            "v_pitchpos": "positive pitch = 上仰 (up)",
            "v_pitchneg": "negative pitch = 下俯 (down)",
        },
        "angle_sweep_deg": [1, 2, 3, 5, 6, 8, 12],
        "angle_sweep_axes": ["h_left", "h_right", "v_pitchpos", "v_pitchneg"],
        "trajectory_targets_pct": [1, 2, 3],
        "trajectory_signs": ["sign1 (right)", "sign-1 (left)"],
    },
    "production_limits": {
        "auto_period_sec": 6,
        "auto_presets_target_parallax": {"light": 0.005, "natural": 0.01, "strong": 0.015},
        "auto_max_swing_deg": 6,
        "gyro_tilt_input_limit_deg": 15,
        "gyro_camera_limit_deg": 3,
        "gyro_deadzone_deg": 0.25,
        "gyro_target_parallax": {"horizontal": 0.01, "vertical": 0.006},
        "c04a_bypass": "Experiment harness writes raw camera poses; the production controller limits are evaluated as metadata only and were NOT changed.",
    },
    "trajectory_definitions": {
        "P0": "subject-anchor orbit: position = anchor - forward(yaw=theta0*s)*distance, look at anchor (yaw rotation only)",
        "P1": "pure horizontal translation: x = t1*s, yaw=0, look along -z; t1 = distance*tan(theta0)",
        "P2": "hybrid translation + P0 yaw: x = k*t1*s, yaw = k*theta0*s, with k solved by bisection to hit the target production parallax",
        "P3": "P1 plus forward push: z = +0.02*distance = +0.1 m",
        "P4": "P1 plus focal-length compensation: fov = 2*atan(tan(fov0/2)*distance/(distance+0.1))",
        "theta0_deg": theta0,
        "fairness_limitations": [
            "All trajectories target the same production parallax definition, but the production metric uses a fixed base-view visible set and is not monotonic once points leave the frame.",
            "P0's theta0 comes from the right-side grid; the left sign is solved by continuation from a small angle, so a high-angle solver branch can still be reached (arch 3% left).",
            "Anchor pixel drift is measured against the base-view anchor; P1/P3/P4 deliberately move the anchor.",
        ],
    },
    "metrics": {
        "production_parallax": "near/far quartile median of |ndc1-ndc0|, normalized by width for horizontal and by height for vertical, with z-buffer visibility at EACH pose over base-visible 4096 sample points",
        "robust_parallax": "same but only samples visible at BOTH poses and in the frame at both poses, with at least 10 near and 10 far samples; otherwise null",
        "production_layers": "near layer = 4096 base-visible points with smallest depth (quartile) vs far layer = largest depth (quartile); median of per-layer screen displacement",
        "subject_drift_px": "distance in pixels between the base anchor projection and the anchor projected with the current pose",
        "crop_loss_pct": "fraction of the base frame (1264x805) that maps outside the new pose's view frustum/screen bounds; geometric, independent of splat opacity",
        "visual_proxies": {
            "frameBlack": "pixels with max(R,G,B) <= 18 divided by frame pixels (%)",
            "lostBaseContent": "base non-black pixels that become black at this pose (%)",
            "changedPixels": "pixels whose color differs from base by threshold (%); threshold 8/255 per channel? see make_visual_evidence.py",
            "hf": "high-frequency ratio: Laplacian variance of pose crop / base crop (1.0 = same sharpness)",
            "limitation": "image proxies are direction/orientation sensitive and are NOT perceptual-quality ground truth; visual inspection remains primary.",
        },
    },
    "render_capture": {
        "ui_hidden": True,
        "pose_injection": "window.__c04aHarness.api.setPose(pose) then app.render(); gl.finish(); readPixels (synchronous benchmark)",
        "capture_mechanism": "canvas.toDataURL('image/png') uploaded to experiment server /c04a/save",
        "render_list": "43 poses per sample = 1 base + 34 grid (0.5-8 pct x 4 dirs) + 8 pitch-correction poses (v_pitchpos/v_pitchneg 0.5,1,1.5,2,3,4,5,8%) ; plus 28 sweep poses per sample",
    },
    "samples": samples,
    "artifacts": {
        "comparison_csv": "C04A_CAMERA_COMPARISON.csv",
        "comparison_rows": 192,
        "renders_png": 213,
        "crops_png": 257,
        "figures_png": 44,
        "videos_webm": 3,
        "logs": [
            "logs/report_numbers.txt",
            "logs/report_traj_both.txt",
            "logs/report_angle_visual.txt",
            "logs/report_audit.txt",
            "logs/report_traj.txt",
            "logs/analyze_results_rerun.log",
            "logs/visual_evidence_rerun.log",
        ],
        "legacy_script_note": "scripts/analyze_results.py is an old-schema prototype; a full rerun raises KeyError('pose_json'). recompute_image_metrics.py imports only image_metrics() and works. Do not run analyze_results.py as part of reproduction.",
    },
}

(BASE / "C04A_PARAMETERS.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print("wrote", BASE / "C04A_PARAMETERS.json")
