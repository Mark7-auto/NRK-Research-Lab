import json
import numpy as np
from c04a_common import *

vd = load_viewer_json("test_10_portrait")
samples = samples_array(vd)
view = {"aspect": vd["aspect"], "horizontalFov": vd["horizontalFov"]}
base = vd["basePose"]
cal = vd["controllerState"]["auto"]["calibration"]
prep = prepare_visible(base, view, samples)
print("visible", len(prep["visible_idx"]), "expected", cal["visibleCount"], "layer", prep["layerSize"])
res = measure_parallax(base, view, samples, cal["amplitudeDeg"], 0, "horizontal")
print("horizontal measured", res["parallax"], "expected", cal["achievedParallax"], "near", res["nearMedian"], cal["peakMeasure"]["nearMedian"], "far", res["farMedian"], cal["peakMeasure"]["farMedian"])
print("details", {k: res[k] for k in ["medianAbs", "p95Abs", "rmsAbs", "nearDepthMedian", "farDepthMedian"]})
gcal = vd["controllerState"]["gyro"]["calibration"]
resv = measure_parallax(base, view, samples, 0, gcal["vertical"]["amplitudeDeg"], "vertical")
print("vertical measured", resv["parallax"], "expected", gcal["vertical"]["achievedParallax"], "near", resv["nearMedian"], "far", resv["farMedian"])

verts, meta = load_ply(SAMPLES["test_10_portrait"]["ply"])
vcount = len(verts)
idx = np.floor((np.arange(len(samples)) + 0.5) * vcount / len(samples)).astype(np.int64)
raw = np.column_stack([verts["x"][idx], verts["y"][idx], verts["z"][idx]]).astype(np.float64)
mapped = raw * np.array([-1.0, -1.0, 1.0])
diff = np.abs(mapped - samples)
print("mapping max abs diff", float(diff.max()), "mean", float(diff.mean()), "exact<1e-6", int((diff < 1e-6).all(axis=1).sum()), "of", len(samples))
print("header", meta["header"]["text"])
