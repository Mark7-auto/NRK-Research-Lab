import json
import analyze_results as a
import c04a_common as c

all_metrics = {s: a.image_metrics(s) for s in c.SAMPLES}
with open(c.DATA / "C04A_image_metrics.json", "w", encoding="utf-8") as f:
    json.dump(all_metrics, f, ensure_ascii=False, indent=2)
for s, m in all_metrics.items():
    print(s, len(m))
