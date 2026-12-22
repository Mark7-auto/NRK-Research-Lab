import json, sys, pathlib
sys.stdout.reconfigure(encoding="utf-8")
p = pathlib.Path(__file__).resolve().parent.parent / "data"
d = json.loads((p / "ply_audit_summary.json").read_text(encoding="utf-8"))
for k, v in d.items():
    print("=" * 20, k)
    for kk in v:
        if kk in ("header_text", "header_elements", "metadata"):
            continue
        text = json.dumps(v[kk], ensure_ascii=False)
        print(kk, ":", text[:2500])
