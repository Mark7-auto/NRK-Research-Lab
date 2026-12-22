import csv
from pathlib import Path

D = Path(r"G:\NRK-Spatial\experiments\C04A\data")
rows = list(csv.DictReader(open(D / "C04A_CAMERA_COMPARISON_all.csv", encoding="utf-8-sig")))
for s in ["test_10_portrait", "test_02_macro", "06_architecture_blue_sky"]:
    print("\n##", s)
    for t in (1.0, 2.0, 3.0):
        for traj in ["P0", "P1", "P2", "P3", "P4"]:
            sel = []
            for r in rows:
                if r["record_type"] == "trajectory" and r["sample"] == s and r["trajectory"] == traj and abs(float(r["target_parallax"]) * 100 - t) < 1e-6:
                    sel.append(r)
            if not sel:
                continue
            drifts = [float(x["subject_drift_pct_width"]) for x in sel]
            drifts_px = [float(x["subject_drift_px"]) for x in sel]
            crops = [float(x["crop_loss_pct"]) for x in sel]
            trans = [float(x["translation_from_base_m"]) for x in sel]
            fovs = [float(x["fov_deg"]) for x in sel]
            print("%s %.0f%% drift_px %.1f..%.1f drift%% %.2f..%.2f crop%% %.2f..%.2f trans %.3f..%.3f fov %.3f..%.3f" % (
                traj, t, min(drifts_px), max(drifts_px), min(drifts), max(drifts), min(crops), max(crops),
                min(trans), max(trans), min(fovs), max(fovs)))
