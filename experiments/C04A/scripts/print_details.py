import csv, json
from pathlib import Path

D = Path(r"G:\NRK-Spatial\experiments\C04A\data")
samples = ["test_10_portrait", "test_02_macro", "06_architecture_blue_sky"]

rob = json.load(open(D / "C04A_robust_summary.json", encoding="utf-8"))
print("=== GRID (production vs robust)")
for s in samples:
    print("\n##", s)
    print("name | dir | axis | target% | ampDeg | transM | prod | robust | kept% | near/far | crop% | drift% | anchorIn | exceedAuto/Gyro | targetProd/Robust")
    for r in rob["gridRaw"][s]:
        if r["direction"] == "base":
            continue
        rb = r["robust"]
        print("%s | %s | %s | %.1f | %.4f | %.4f | %s | %s | %.2f | %s/%s | %.3f | %.3f | %s | %s/%s | %s/%s" % (
            r["poseName"], r["direction"], r["axis"], r["targetParallax"]*100,
            r["safety"]["rotationAmplitudeDeg"], r["translationFromBaseM"],
            None if r["productionParallax"] is None else round(r["productionParallax"], 6),
            None if rb["robustParallax"] is None else round(rb["robustParallax"], 6),
            rb["robustKeptPct"], rb["robustNearCount"], rb["robustFarCount"],
            r["cropLossPct"], r["subjectDriftPctWidth"], r["anchorInFrame"],
            r["safety"]["exceedsAutoLimit"], r["safety"]["exceedsGyroLimit"],
            None if r["productionParallax"] is None else r["productionParallax"] >= r["targetParallax"] - 1e-6,
            rb["robustParallax"] is not None and rb["robustParallax"] >= r["targetParallax"] - 1e-5,
        ))

print("\n=== ANGLE SWEEP summary structure")
ang = json.load(open(D / "C04A_angle_sweep_summary.json", encoding="utf-8"))
for s in samples:
    print("\n##", s, "keys", list(ang[s].keys()) if isinstance(ang[s], dict) else type(ang[s]))
    items = ang[s].get("items", ang[s]) if isinstance(ang[s], dict) else ang[s]
    if isinstance(items, dict):
        print(" subkeys", list(items.keys())[:10]); continue
    for it in items:
        if isinstance(it, dict):
            keys = list(it.keys())
            if "direction" in it and it.get("direction") == "base":
                continue
            pose = it.get("pose", {})
            print({k: it.get(k) for k in ["name", "direction", "axis", "angleDeg", "angle", "cropLossPct", "translationFromBaseM", "anchorInFrame", "robustParallax"]}, "img", {k: it.get("image", {}).get(k) if isinstance(it.get("image"), dict) else None for k in ["frameBlackPct","lostBaseContentPct","changedPixelsPct","lapVarRatio"]})
            break
    print(" count", len(items))

print("\n=== TRAJ rows 1-3% (horizontal h_left only if exists)")
with open(D / "C04A_CAMERA_COMPARISON_all.csv", encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))
for s in samples:
    print("\n##", s)
    for r in rows:
        if r["record_type"] != "trajectory" or r["sample"] != s:
            continue
        tp = float(r["target_parallax"])
        if tp not in (0.01, 0.02, 0.03) or r["direction"] != "h_left":
            continue
        print(r["trajectory"], "t%.0f%%" % (tp*100), "sign", r["direction"], "amp", round(float(r["amplitude_deg"] or 0), 3) if r["amplitude_deg"] else "n/a",
              "trans", round(float(r["translation_from_base_m"]), 4), "fov", r["fov_deg"],
              "drift_px", round(float(r["subject_drift_px"]), 2), "drift%", round(float(r["subject_drift_pct_width"]), 2),
              "crop%", round(float(r["crop_loss_pct"]), 2), "anchorIn", r["anchor_in_frame"],
              "prod", round(float(r["production_parallax"] or 0), 5), "robust", r["robust_parallax"])

print("\n=== performance per sample")
for s, p in json.load(open(D / "C04A_performance_summary.json", encoding="utf-8")).items():
    print(s, "sync p50/p95/max", round(p["syncRenderMs_p50"],2), round(p["syncRenderMs_p95"],2), round(p["syncRenderMs_max"],2),
          "fpsEq", round(p["fpsEquivalent_p50"],1), "heapMB", round(p["jsHeapPeakBytes"]/1048576,1),
          "procMB", round((p["processMemory"] or {}).get("bytes",0)/1048576,1), "vramMB", None if not p["vramTexBytes"] else round(p["vramTexBytes"]/1048576,1))
