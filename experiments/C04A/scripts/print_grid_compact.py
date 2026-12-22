import csv
r = list(csv.DictReader(open(r"G:\NRK-Spatial\experiments\C04A\C04A_CAMERA_COMPARISON.csv", encoding="utf-8-sig")))
for s in ["test_10_portrait", "test_02_macro", "06_architecture_blue_sky"]:
    print("====", s)
    for d in ["h_left", "h_right", "v_pitchpos", "v_pitchneg"]:
        rows = [q for q in r if q["record_type"] == "grid" and q["sample"] == s and q["direction"] == d and float(q["target_parallax"]) > 0]
        rows.sort(key=lambda q: float(q["target_parallax"]))
        print(d)
        for q in rows:
            pct = float(q["target_parallax"]) * 100
            rob = q["robust_parallax"][:9]
            print("  %g%% amp=%.4f trans=%.4f crop=%.3f prod=%.5f rob=%s metP=%s metR=%s kept=%s auto=%s gyro=%s" % (
                pct, float(q["amplitude_deg"]), float(q["translation_from_base_m"]), float(q["crop_loss_pct"]),
                float(q["production_parallax"]), rob, q["target_met_prod"], q["target_met_robust"],
                q["robust_kept_pct"], q["exceeds_auto_6deg"], q["exceeds_gyro_3deg"]))
