import json, struct
from pathlib import Path
import numpy as np

ply_path = Path(r"G:\NRK-Spatial\ML-SHARP\outputs\dimensity\test_10_portrait.ply")
vd = json.loads(Path(r"G:\NRK-Spatial\experiments\C04A\data\test_10_portrait_viewer_data.json").read_text())
samples = np.asarray(vd["samples"], dtype=np.float32).reshape(-1, 3)
print("samples", samples.shape, "first", samples[:3], "range", samples.min(0), samples.max(0))

with open(ply_path, "rb") as f:
    header = b""
    while b"end_header" not in header:
        header += f.read(4096)
    text = header.split(b"end_header")[0].decode("ascii")
    data_start = header.index(b"end_header") + len(b"end_header")
    if header[data_start:data_start + 1] == b"\r":
        data_start += 1
    if header[data_start:data_start + 1] == b"\n":
        data_start += 1
    count = 1179648
    f.seek(data_start)
    raw = np.frombuffer(f.read(count * 14 * 4), dtype="<f4").reshape(count, 14)
print("ply first", raw[:3, :3], "range xyz", raw[:, :3].min(0), raw[:, :3].max(0))
for name, idx in [("floor((i+0.5)*N/M)", np.floor((np.arange(len(samples)) + 0.5) * count / len(samples)).astype(int)),
                  ("floor(i*N/M)", np.floor(np.arange(len(samples)) * count / len(samples)).astype(int)),
                  ("round(i*N/M)", np.round(np.arange(len(samples)) * count / len(samples)).astype(int))]:
    d = np.abs(raw[idx, :3] - samples).max()
    print(name, "maxdiff", d)
# nearest exact match for first samples
for i in range(3):
    hits = np.where((raw[:, 0] == samples[i, 0]) & (raw[:, 1] == samples[i, 1]) & (raw[:, 2] == samples[i, 2]))[0]
    print("exact hits sample", i, hits[:5], "count", len(hits))
print("viewer state keys", list(vd["controllerState"].keys()))
print("extrinsic-like info not in viewer_data; samples basePose", vd["basePose"])
