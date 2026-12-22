import json
from pathlib import Path

D = Path(r"G:\NRK-Spatial\experiments\C04A\data")
samples = ["test_10_portrait", "test_02_macro", "06_architecture_blue_sky"]
ang = json.load(open(D / "C04A_angle_sweep_summary.json", encoding="utf-8"))
vis = json.load(open(D / "C04A_visual_metrics.json", encoding="utf-8"))
for s in samples:
    print("\n## ANGLE", s)
    print("dir | angle | transM | prodPar | robustPar | kept% | crop% | drift% | anchorIn | frameBlack% | lostBase% | changed% | hf")
    for r in ang[s]:
        d = r["direction"]
        if d == "base":
            continue
        ang_v = abs(r.get("amplitudeDeg", 0))
        if ang_v not in (1.0, 2.0, 3.0, 5.0, 8.0, 12.0):
            continue
        rb = r["robust"]
        print("%s | %.0f | %.4f | %.5f | %s | %.2f | %.3f | %.3f | %s | %.2f | %.2f | %.2f | %.2f" % (
            d, ang_v, r["translationFromBaseM"], r["productionParallax"],
            None if rb["robustParallax"] is None else round(rb["robustParallax"], 5),
            rb["robustKeptPct"], r["cropLossPct"], r["subjectDriftPctWidth"], r["anchorInFrame"],
            vis[s][r["name"]]["centralBlackPct"], vis[s][r["name"]]["centralLostBasePct"],
            vis[s][r["name"]]["centralChangedPct"], vis[s][r["name"]]["hfLapVarRatio"]))

print("\n=== VISUAL key rows")
keys = ["base", "grid_h_left_1pct", "grid_h_right_1pct", "grid_h_left_2pct", "grid_h_right_2pct",
        "grid_h_left_3pct", "grid_h_right_3pct", "grid_h_left_5pct", "grid_h_right_5pct",
        "grid_v_pitchpos_2pct", "grid_v_pitchpos_3pct", "grid_v_pitchpos_5pct",
        "grid_v_pitchneg_2pct", "grid_v_pitchneg_3pct", "grid_v_pitchneg_5pct",
        "sweep_h_left_2deg", "sweep_h_left_3deg", "sweep_h_left_5deg", "sweep_h_left_12deg",
        "sweep_h_right_2deg", "sweep_h_right_3deg", "sweep_h_right_5deg", "sweep_h_right_12deg",
        "sweep_v_pitchpos_2deg", "sweep_v_pitchpos_3deg", "sweep_v_pitchpos_5deg", "sweep_v_pitchpos_12deg",
        "sweep_v_pitchneg_2deg", "sweep_v_pitchneg_3deg", "sweep_v_pitchneg_5deg", "sweep_v_pitchneg_12deg"]
for s in samples:
    print("\n##", s)
    for k in keys:
        m = vis[s].get(k)
        if m:
            print("%-22s cb=%6.2f lost=%6.2f changed=%6.2f meanAbsDiff=%6.2f hf=%.2f" % (
                k, m["centralBlackPct"], m["centralLostBasePct"], m["centralChangedPct"], m["centralMeanAbsDiff"], m["hfLapVarRatio"]))
