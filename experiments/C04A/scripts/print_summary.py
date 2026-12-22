import json
from pathlib import Path

D = Path(r"G:\NRK-Spatial\experiments\C04A\data")
s = json.load(open(D / "C04A_robust_summary.json", encoding="utf-8"))
for sample, rows in s["gridRaw"].items():
    print("\n==", sample)
    for r in rows:
        if r["direction"] == "base":
            continue
        rob = r["robust"]
        prod = r["productionParallax"]
        print(
            f"{r['poseName']:28s} amp={r['safety']['rotationAmplitudeDeg']:7.3f} deg "
            f"prod={prod} rob={rob['robustParallax']} kept={rob['robustKept']}({rob['robustKeptPct']:.1f}%) "
            f"near/far={rob['robustNearCount']}/{rob['robustFarCount']} trans={r['translationFromBaseM']:.3f} "
            f"drift={r['subjectDriftPctWidth']:.2f}% crop={r['cropLossPct']:.2f}% anchor={r['anchorInFrame']}"
        )
print("\nIMG metrics key")
im = json.load(open(D / "C04A_image_metrics.json", encoding="utf-8"))
for sample, d in im.items():
    print("\n", sample, "images", len(d))
    for k in ["base", "grid_h_left_1pct", "grid_h_right_1pct", "grid_h_left_2pct", "grid_h_right_2pct",
              "grid_h_left_3pct", "grid_h_right_3pct", "grid_h_left_5pct", "grid_v_pitchpos_2pct",
              "grid_v_pitchpos_3pct", "grid_v_pitchneg_2pct"]:
        if k in d:
            m = d[k]
            print(
                f"{k:26s} content={m['contentPct']:.2f}% black={m['frameBlackPct']:.2f}% "
                f"lost={m['lostBaseContentPct']:.2f}% interiorBlack={m['baseInteriorToBlackPct']:.2f}% "
                f"changed={m['changedPixelsPct']:.2f}% lum={m['meanLum']:.1f}"
            )
