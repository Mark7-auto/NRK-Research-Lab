"""Export cached 4096-point PLY samples to JSON inside C04B_1/data/ so Node JS solver consumes exact identical points."""
from __future__ import annotations

import json
import numpy as np

from c04b1_common import DATA, SAMPLES, ensure_sample_caches, json_safe


def main() -> None:
    audit = ensure_sample_caches()
    out = {}
    for k, rec in audit.items():
        npz = np.load(DATA / f"{k}_samples4096.npz")
        xyz = npz["xyz"]
        alpha = npz["alpha"]
        scales = npz["scales"]
        ratio = scales.max(axis=1) / np.maximum(scales.min(axis=1), 1e-12)
        out[k] = {
            "label": rec["label"],
            "camera": rec["camera"],
            "sha256": rec["sha256"],
            "xyz_flat": np.round(xyz.reshape(-1), 6).tolist(),
            "alpha": np.round(alpha, 6).tolist(),
            "ratio": np.round(ratio, 4).tolist(),
        }
    out_path = DATA / "c04b1_samples_for_js.json"
    out_path.write_text(json.dumps(json_safe(out), ensure_ascii=False), encoding="utf-8")
    print(f"Exported JS sample payload: {out_path} ({out_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
