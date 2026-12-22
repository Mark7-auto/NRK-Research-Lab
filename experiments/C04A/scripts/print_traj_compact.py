import csv
rows = [r for r in csv.DictReader(open(r"G:\NRK-Spatial\experiments\C04A\C04A_CAMERA_COMPARISON.csv", encoding="utf-8-sig")) if r["record_type"] == "trajectory"]
for s in ["test_10_portrait", "test_02_macro", "06_architecture_blue_sky"]:
    print("====", s)
    for tr in ["P0", "P1", "P2", "3", "P3", "P4"]:
        for pct in ["1", "2", "3"]:
            rs = [r for r in rows if r["sample"] == s and r["trajectory"] == tr and abs(float(r["target_parallax"]) - int(pct) / 100) < 1e-9]
            if not rs:
                continue
            dr = [float(r["subject_drift_pct_width"]) for r in rs]
            crop = [float(r["crop_loss_pct"]) for r in rs]
            trn = [float(r["translation_from_base_m"]) for r in rs]
            yaw = [abs(float(r["angles_y"]) + 180) for r in rs]
            fov = [float(r["fov_deg"]) for r in rs]
            rob = [r["robust_parallax"][:8] if r["robust_parallax"] else "None" for r in rs]
            # avoid duplicate P2 print
            if tr == "3":
                continue
            print(f"{tr} {pct}% drift[{min(dr):.3f},{max(dr):.3f}] crop[{min(crop):.3f},{max(crop):.3f}] trans[{min(trn):.4f},{max(trn):.4f}] yaw[{min(yaw):.3f},{max(yaw):.3f}] fov[{min(fov):.3f},{max(fov):.3f}] rob{rob}")
