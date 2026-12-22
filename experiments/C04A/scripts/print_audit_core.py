import json
from pathlib import Path

D = Path(r"G:\NRK-Spatial\experiments\C04A\data")
s = json.load(open(D / "ply_audit_summary.json", encoding="utf-8"))
for k in s:
    print("\n==", k, "keys:", list(s[k].keys()))
    for kk, vv in s[k].items():
        if isinstance(vv, (str, int, float)) or vv is None:
            print(" ", kk, "=", vv)
        elif isinstance(vv, dict):
            print(" ", kk, ":", {a: (round(b, 6) if isinstance(b, float) else b) for a, b in vv.items() if isinstance(b, (int, float, str, bool)) or b is None} if len(vv) < 30 else list(vv.keys())[:20])
        else:
            print(" ", kk, "len", len(vv))
