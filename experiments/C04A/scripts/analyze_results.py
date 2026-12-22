"""Aggregate C-04A browser measurements, robust in-frame parallax, image damage metrics."""
from __future__ import annotations

import csv
import glob
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

import c04a_common as c

SAMPLE_NAMES = list(c.SAMPLES.keys())
OUT = {}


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
    if axis == "vertical":
        disp = (vv - prep["v"]) * 0.5
    else:
        disp = (uu - prep["u"]) * 0.5
    n = len(prep["depth"])
    layer = prep["layerSize"]
    idx = np.arange(n)
    near_mask = (idx < layer) & in_frame
    far_mask = (idx >= n - layer) & in_frame
    out = {
        "robustKept": int(in_frame.sum()),
        "robustKeptPct": float(in_frame.sum() / max(1, n) * 100.0),
        "robustNearCount": int(near_mask.sum()),
        "robustFarCount": int(far_mask.sum()),
        "robustValid": bool(near_mask.sum() >= 10 and far_mask.sum() >= 10),
    }
    if out["robustValid"]:
        near_med = float(np.median(disp[near_mask]))
        far_med = float(np.median(disp[far_mask]))
        out.update({
            "robustParallax": abs(far_med - near_med),
            "robustNearMedian": near_med,
            "robustFarMedian": far_med,
            "robustSign": 1 if (far_med - near_med) >= 0 else -1,
            "robustMedianAbs": float(np.median(np.abs(disp[in_frame]))),
            "robustP95Abs": float(np.percentile(np.abs(disp[in_frame]), 95)),
        })
    else:
        out.update({"robustParallax": None, "robustNearMedian": None, "robustFarMedian": None,
                    "robustSign": None, "robustMedianAbs": None, "robustP95Abs": None})
    return out


def image_metrics(sample):
    base_path = c.RENDERS / f"{sample}__base.png"
    base = np.asarray(Image.open(base_path).convert("RGB"), dtype=np.int16)
    base_mask = base.max(axis=2) > 18
    base_n = int(base_mask.sum())
    out = {}
    for p in sorted(c.RENDERS.glob(f"{sample}__*.png")):
        arr = np.asarray(Image.open(p).convert("RGB"), dtype=np.int16)
        black = arr.max(axis=2) <= 18  # viewer clear color is (10,10,15)
        content = ~black
        n = arr.shape[0] * arr.shape[1]
        lost = int((base_mask & black).sum())
        # pixels interior to the base subject that turn black after the move
        eroded = base_mask.copy()
        eroded[:3, :] = eroded[-3:, :] = False
        eroded[:, :3] = eroded[:, -3:] = False
        eroded &= np.roll(base_mask, 3, 0) & np.roll(base_mask, -3, 0) & np.roll(base_mask, 3, 1) & np.roll(base_mask, -3, 1)
        interior_black = int((eroded & black).sum())
        diff = np.abs(arr - base).max(axis=2)
        out[p.stem.replace(f"{sample}__", "")] = {
            "file": str(p),
            "contentPct": float(content.sum() / n * 100.0),
            "frameBlackPct": float(black.sum() / n * 100.0),
            "lostBaseContentPct": float(lost / max(1, base_n) * 100.0),
            "lostBaseContentPx": lost,
            "baseInteriorToBlackPct": float(interior_black / max(1, base_n) * 100.0),
            "baseInteriorToBlackPx": interior_black,
            "changedPixelsPct": float((diff > 16).sum() / n * 100.0),
            "meanLum": float(arr.mean()),
        }
    return out


def load_benchmarks(sample):
    if sample == "test_10_portrait":
        d = json.load(open(c.DATA / f"{sample}_browser_results.json", encoding="utf-8"))
        return d["benchmarks"], d
    items = []
    for p in sorted(c.DATA.glob(f"{sample}_browser_benchmarks_*.json")):
        d = json.load(open(p, encoding="utf-8"))
        items.extend(d["items"])
    items.sort(key=lambda b: b.get("index", 0))
    return items, None


def flat_bench(b):
    sync = b.get("directRenderSyncMs") or {}
    cpu = b.get("directRenderCpuMs") or {}
    vram = b.get("vramStats") or {}
    return {
        "name": b.get("name"),
        "targetPct": b.get("targetPct"),
        "framesSeen": b.get("framesSeen"),
        "fpsRaf": b.get("fpsMeanFromRaf"),
        "rafP50": (b.get("rafIntervalMs") or {}).get("p50"),
        "syncP50": sync.get("p50"), "syncMean": sync.get("mean"), "syncP95": sync.get("p95"),
        "syncMax": sync.get("max"), "syncMin": sync.get("min"),
        "cpuP50": cpu.get("p50"), "cpuMean": cpu.get("mean"),
        "jsHeapPeak": b.get("jsHeapPeak"),
        "vramTex": vram.get("tex") if isinstance(vram, dict) else None,
    }


def main():
    perf = {}
    grid_summary = {}
    image_all = {}
    csv_rows = []
    for sample in SAMPLE_NAMES:
        vd = c.load_viewer_json(sample)
        view = {"aspect": vd["aspect"], "horizontalFov": vd["horizontalFov"]}
        base = vd["basePose"]
        samples = c.samples_array(vd)
        prep = c.prepare_visible(base, view, samples)
        plan = json.load(open(c.DATA / f"{sample}_experiment_plan.json", encoding="utf-8"))
        vp = (vd["viewport"]["width"], vd["viewport"]["height"])

        # grid
        grid_rows = []
        for r in plan["grid"]:
            m = c.measure_pose(base, view, prep, r["pose"], r["axis"])
            rob = robust_measure(prep, r["pose"], r["axis"])
            row = dict(r)
            row["robust"] = rob
            row["productionParallax"] = m["parallax"] if m else None
            row["metricGap"] = (rob["robustParallax"] - m["parallax"]) if (m and rob["robustParallax"] is not None) else None
            grid_rows.append(row)
            csv_rows.append({
                "record_type": "grid", "sample": sample, "name": r["poseName"], "trajectory": "",
                "direction": r["direction"], "axis": r["axis"], "target_parallax": r["targetParallax"],
                "amplitude_deg": r["safety"]["rotationAmplitudeDeg"],
                "position_x": r["pose"]["position"]["x"], "position_y": r["pose"]["position"]["y"], "position_z": r["pose"]["position"]["z"],
                "angles_x": r["pose"]["angles"]["x"], "angles_y": r["pose"]["angles"]["y"],
                "fov_deg": r["fovDeg"], "camera_to_anchor_m": r["cameraToAnchorM"],
                "translation_from_base_m": r["translationFromBaseM"],
                "production_parallax": m["parallax"] if m else None,
                "robust_parallax": rob["robustParallax"],
                "robust_valid": rob["robustValid"], "robust_kept": rob["robustKept"],
                "robust_kept_pct": rob["robustKeptPct"],
                "robust_near_count": rob["robustNearCount"], "robust_far_count": rob["robustFarCount"],
                "anchor_px_x": r["anchorPixel"][0], "anchor_px_y": r["anchorPixel"][1],
                "anchor_base_px_x": r["anchorBasePixel"][0], "anchor_base_px_y": r["anchorBasePixel"][1],
                "anchor_in_frame": r["anchorInFrame"],
                "subject_drift_px": math.hypot(r["subjectDriftPx"][0], r["subjectDriftPx"][1]),
                "subject_drift_dx": r["subjectDriftPx"][0], "subject_drift_dy": r["subjectDriftPx"][1],
                "subject_drift_pct_width": r["subjectDriftPctWidth"],
                "crop_loss_pct": r["cropLossPct"],
                "exceeds_auto_6deg": r["safety"]["exceedsAutoLimit"],
                "exceeds_gyro_3deg": r["safety"]["exceedsGyroLimit"],
                "target_met_prod": (m["parallax"] >= r["targetParallax"] - 1e-6) if (m and r["targetParallax"] > 0) else True,
                "target_met_robust": (rob["robustParallax"] >= r["targetParallax"] - 1e-5) if (rob["robustParallax"] is not None and r["targetParallax"] > 0) else (True if r["targetParallax"] == 0 else False),
            })
        grid_summary[sample] = grid_rows

        # trajectories
        traj_files = list(c.DATA.glob("C04A_CAMERA_COMPARISON_all.csv"))
        with open(traj_files[0], encoding="utf-8-sig", newline="") as f:
            all_traj = list(csv.DictReader(f))
        traj_rows = []
        for r in all_traj:
            if r["sample"] != sample:
                continue
            pose = json.loads(r["pose_json"])
            axis = r["axis"]
            rob = robust_measure(prep, pose, axis)
            m = c.measure_pose(base, view, prep, pose, axis)
            rec = {
                "record_type": "trajectory", "sample": sample, "name": f"traj_{r['trajectory']}_{float(r['target_parallax'])*100:g}pct_s{int(r['sign'])}",
                "trajectory": r["trajectory"], "direction": f"sign{int(r['sign'])}", "axis": axis,
                "target_parallax": float(r["target_parallax"]), "amplitude_deg": "",
                "position_x": pose["position"]["x"], "position_y": pose["position"]["y"], "position_z": pose["position"]["z"],
                "angles_x": pose["angles"]["x"], "angles_y": pose["angles"]["y"],
                "fov_deg": float(r["fovDeg"]), "camera_to_anchor_m": float(r["cameraToAnchorM"]),
                "translation_from_base_m": float(r["translationFromBaseM"]),
                "production_parallax": float(r["achievedParallax"]),
                "robust_parallax": rob["robustParallax"], "robust_valid": rob["robustValid"],
                "robust_kept": rob["robustKept"], "robust_kept_pct": rob["robustKeptPct"],
                "robust_near_count": rob["robustNearCount"], "robust_far_count": rob["robustFarCount"],
                "anchor_px_x": r["anchorPixel"].strip("[]").split(",")[0].strip(" []"),
                "anchor_px_y": r["anchorPixel"].strip("[]").split(",")[1].strip(" []"),
                "anchor_base_px_x": r["anchorBasePixel"].strip("[]").split(",")[0].strip(" []"),
                "anchor_base_px_y": r["anchorBasePixel"].strip("[]").split(",")[1].strip(" []"),
                "anchor_in_frame": r["anchorInFrame"],
                "subject_drift_px": float(r["subjectDriftPctWidth"]) / 100.0 * vp[0],
                "subject_drift_dx": None, "subject_drift_dy": None,
                "subject_drift_pct_width": float(r["subjectDriftPctWidth"]),
                "crop_loss_pct": float(r["cropLossPct"]),
                "exceeds_auto_6deg": None, "exceeds_gyro_3deg": None,
                "target_met_prod": float(r["achievedParallax"]) >= float(r["target_parallax"]) - 1e-6,
                "target_met_robust": (rob["robustParallax"] >= float(r["target_parallax"]) - 1e-5) if rob["robustParallax"] is not None else False,
            }
            traj_rows.append(rec)
            csv_rows.append(rec)
        OUT[sample] = {"trajectoryRows": traj_rows}

        # browser benchmarks / performance
        benches, full = load_benchmarks(sample)
        fb = [flat_bench(b) for b in benches]
        syncs = [x["syncP50"] for x in fb if x["syncP50"] is not None]
        cpus = [x["cpuP50"] for x in fb if x["cpuP50"] is not None]
        heaps = [x["jsHeapPeak"] for x in fb if x["jsHeapPeak"] is not None]
        vram = [x["vramTex"] for x in fb if x["vramTex"]]
        memfile = c.DATA / f"{sample}_process_memory.json"
        proc_mem = None
        if memfile.exists():
            proc_mem = json.load(open(memfile, encoding="utf-8"))
        elif full and full.get("processMemory"):
            proc_mem = full["processMemory"]
        info = vd.get("info", {})
        perf[sample] = {
            "canvas": vd["viewport"], "fov": vd["fov"], "aspect": vd["aspect"],
            "gpu": info.get("device"),
            "browser": info.get("url"),
            "benchmarks": len(fb),
            "syncRenderMs_p50": float(np.median(syncs)) if syncs else None,
            "syncRenderMs_mean": float(np.mean(syncs)) if syncs else None,
            "syncRenderMs_min": float(min(syncs)) if syncs else None,
            "syncRenderMs_max": float(max(syncs)) if syncs else None,
            "syncRenderMs_p95": float(np.percentile(syncs, 95)) if syncs else None,
            "cpuIssueMs_p50": float(np.median(cpus)) if cpus else None,
            "fpsEquivalent_p50": (1000.0 / float(np.median(syncs))) if syncs else None,
            "jsHeapPeakBytes": max(heaps) if heaps else None,
            "vramTexBytes": max(vram) if vram else None,
            "processMemory": proc_mem,
            "perPose": fb,
        }

        # image metrics
        image_all[sample] = image_metrics(sample)

    with open(c.DATA / "C04A_robust_summary.json", "w", encoding="utf-8") as f:
        json.dump({"grid": OUT, "gridRaw": grid_summary}, f, ensure_ascii=False, indent=2)
    with open(c.DATA / "C04A_performance_summary.json", "w", encoding="utf-8") as f:
        json.dump(perf, f, ensure_ascii=False, indent=2)
    with open(c.DATA / "C04A_image_metrics.json", "w", encoding="utf-8") as f:
        json.dump(image_all, f, ensure_ascii=False, indent=2)
    fields = [
        "record_type", "sample", "name", "trajectory", "direction", "axis", "target_parallax", "amplitude_deg",
        "position_x", "position_y", "position_z", "angles_x", "angles_y", "fov_deg", "camera_to_anchor_m",
        "translation_from_base_m", "production_parallax", "robust_parallax", "robust_valid", "robust_kept",
        "robust_kept_pct", "robust_near_count", "robust_far_count", "anchor_px_x", "anchor_px_y",
        "anchor_base_px_x", "anchor_base_px_y", "anchor_in_frame", "subject_drift_px", "subject_drift_dx",
        "subject_drift_dy", "subject_drift_pct_width", "crop_loss_pct", "exceeds_auto_6deg", "exceeds_gyro_3deg",
        "target_met_prod", "target_met_robust",
    ]
    with open(c.DATA / "C04A_CAMERA_COMPARISON_all.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in csv_rows:
            w.writerow({k: row.get(k) for k in fields})
    # root-level deliverable copy (required deliverable name)
    with open(c.EXP / "C04A_CAMERA_COMPARISON.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in csv_rows:
            w.writerow({k: row.get(k) for k in fields})

    # console summary
    for sample, s in perf.items():
        print(sample, "benches", s["benchmarks"], "sync p50", round(s["syncRenderMs_p50"], 3),
              "range", round(s["syncRenderMs_min"], 3), round(s["syncRenderMs_max"], 3),
              "heap", s["jsHeapPeakBytes"], "proc", (s["processMemory"] or {}).get("bytes"),
              "gpu", (s["gpu"] or {}).get("renderer"))
    for sample in SAMPLE_NAMES:
        rows = OUT[sample]["trajectoryRows"]
        print("\nTRAJ", sample)
        for r in rows:
            print(r["trajectory"], f"t{int(round(r['target_parallax']*100))}%", "prod %.4f" % r["production_parallax"],
                  "rob", (None if r["robust_parallax"] is None else round(r["robust_parallax"], 4)),
                  "kept", r["robust_kept"], "drift", round(r["subject_drift_px"], 1),
                  "crop", round(r["crop_loss_pct"], 2), "trans", round(r["translation_from_base_m"], 4))


if __name__ == "__main__":
    main()
