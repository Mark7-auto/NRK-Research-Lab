import csv, json
from pathlib import Path

D = Path(r"G:\NRK-Spatial\experiments\C04A\data")
rows = list(csv.DictReader(open(D / "C04A_CAMERA_COMPARISON_all.csv", encoding="utf-8-sig")))
for r in rows:
    if r["record_type"] == "trajectory":
        print({k: r[k] for k in ["sample", "trajectory", "direction", "axis", "target_parallax", "amplitude_deg", "translation_from_base_m", "fov_deg", "subject_drift_px", "crop_loss_pct", "anchor_in_frame", "production_parallax", "robust_parallax", "robust_kept_pct", "robust_near_count", "robust_far_count"]})
        break
ang = json.load(open(D / "C04A_angle_sweep_summary.json", encoding="utf-8"))
print(json.dumps(ang["test_10_portrait"][0], ensure_ascii=False)[:1400])

print("\nTRAJ horizontal sign1 rows (1/2/3%)")
for r in rows:
    if r["record_type"] == "trajectory" and r["axis"] == "horizontal" and r["direction"] == "sign1":
        tp = round(float(r["target_parallax"]) * 100, 1)
        if tp not in (1.0, 2.0, 3.0):
            continue
        print("%s %s t%.0f%% trans=%.3f fov=%s drift_px=%.2f drift%%=%.2f crop=%.2f anchor=%s prod=%.5f robust=%s kept=%s" % (
            r["sample"], r["trajectory"], tp, float(r["translation_from_base_m"]), r["fov_deg"],
            float(r["subject_drift_px"]), float(r["subject_drift_pct_width"]), float(r["crop_loss_pct"]),
            r["anchor_in_frame"], float(r["production_parallax"] or 0), r["robust_parallax"], r["robust_kept_pct"]))

print("\nVISUAL one row")
vis = json.load(open(D / "C04A_visual_metrics.json", encoding="utf-8"))
print(type(vis["test_10_portrait"]), list(vis["test_10_portrait"])[:3] if isinstance(vis["test_10_portrait"], dict) else len(vis["test_10_portrait"]))
first = next(iter(vis["test_10_portrait"].items())) if isinstance(vis["test_10_portrait"], dict) else vis["test_10_portrait"][0]
print(json.dumps(first, ensure_ascii=False)[:1500])
