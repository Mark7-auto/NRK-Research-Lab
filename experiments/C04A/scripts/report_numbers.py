import csv, json
from pathlib import Path

D = Path(r"G:\NRK-Spatial\experiments\C04A\data")
EXP = D.parent

for p in [EXP / "C04A_CAMERA_COMPARISON.csv", D / "C04A_CAMERA_COMPARISON_all.csv"]:
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    print("\nCSV", p.name, "rows", len(rows))
    print("fields", list(rows[0].keys()))
    from collections import Counter
    print(Counter(r.get("record_type", "none") for r in rows))
    for r in rows[:2]:
        print({k: r[k] for k in list(r)[:12]})

perf = json.load(open(D / "C04A_performance_summary.json", encoding="utf-8"))
print("\nPERF")
for k, v in perf.items():
    pm = v.get("processMemory")
    print(k, {kk: v[kk] for kk in ["canvas", "fov", "browser", "benchmarks", "syncRenderMs_p50", "syncRenderMs_mean", "syncRenderMs_min", "syncRenderMs_max", "syncRenderMs_p95", "cpuIssueMs_p50", "fpsEquivalent_p50", "jsHeapPeakBytes", "vramTexBytes"]})
    print("  processMemory", pm)
    print("  gpu", (v.get("gpu") or {}).get("renderer"))

print("\nROBUST keys", json.load(open(D / "C04A_robust_summary.json", encoding="utf-8")).keys())
print("\nANGLE keys", json.load(open(D / "C04A_angle_sweep_summary.json", encoding="utf-8")).keys())
print("\nVISUAL keys", json.load(open(D / "C04A_visual_metrics.json", encoding="utf-8")).keys())
print("\nAUDIT keys", json.load(open(D / "ply_audit_summary.json", encoding="utf-8")).keys())
