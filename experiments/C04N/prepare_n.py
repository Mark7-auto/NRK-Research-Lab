"""Prepare depth maps z{id}.npy strictly inside C04N/data/ from read-only C04I PLYs."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage as ndi, signal

from isolation import C04I_DIR, C04J_DIR, C04N_DIR, IDS, SPLITS

# Import baseline helpers read-only WITHOUT running any C04J script or changing cwd.
sys.path.insert(0, str(C04J_DIR))
import baseline as j_baseline  # noqa: E402

cv2.setNumThreads(4)
INFO = json.loads((C04I_DIR / "data" / "poses.json").read_text(encoding="utf-8"))["captures"]


def build_depth(k: str) -> np.ndarray:
    j_baseline.SAMPLES[k] = {"ply": C04I_DIR / "models" / f"I{k}.ply"}
    p = next(r["pose"] for r in INFO if r["group"] == k)
    z = j_baseline.PlyDepthAnisoProxy(k).render_maps(p, 576, 768, False)["z_near"].astype(np.float32)
    ok = (z > 0.05) & np.isfinite(z)
    idx = ndi.distance_transform_edt(~ok, return_distances=False, return_indices=True)
    z[~ok] = z[tuple(a[~ok] for a in idx)]
    z = cv2.medianBlur(z, 5)
    out_path = C04N_DIR / "data" / f"z{k}.npy"
    np.save(out_path, z)
    return z


def peaks(z: np.ndarray) -> np.ndarray:
    a = np.log(np.maximum(z, 1e-4))
    low, high = np.percentile(a, [0.2, 99.8])
    edges = np.arange(low - 0.2, high + 0.23, 0.03)
    hist = ndi.gaussian_filter1d(np.histogram(a, edges)[0].astype(float), 1.65)
    p = signal.find_peaks(hist, distance=6, prominence=hist.max() * 0.035)[0]
    return np.exp(edges[p] + 0.015)


if __name__ == "__main__":
    targets = sys.argv[1:] or IDS
    meta = {}
    for k in targets:
        z = build_depth(k)
        pk = peaks(z).tolist()
        pct = [float(x) for x in np.percentile(z, [5, 25, 50, 75, 95])]
        meta[k] = {"peaks": pk, "percentiles": pct, "center_frame": SPLITS[k]["center"]}
        print(f"depth[{k}]: peaks={[round(x, 3) for x in pk]} pct={[round(x, 2) for x in pct]}", flush=True)
    (C04N_DIR / "logs" / "depth_peaks.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
