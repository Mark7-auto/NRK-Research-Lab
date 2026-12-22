import json, sys, pathlib
sys.stdout.reconfigure(encoding="utf-8")
p = pathlib.Path(__file__).resolve().parent.parent / "data"
for f in ["ply_audit_summary.json", "test_10_portrait_ply_audit.json"]:
    d = json.loads((p / f).read_text(encoding="utf-8"))
    print("FILE", f, "KEYS", list(d))
    if "samples" in d:
        print(json.dumps(d, ensure_ascii=False, indent=1)[:6000])
    else:
        print(json.dumps(d, ensure_ascii=False, indent=1)[:6000])
    print("----")
