"""Quick visual check of N vs R vs O on sample 4 (atlas + adaptive_16 + adaptive_48) and 14/17/10."""
from __future__ import annotations

import json
import cv2
import numpy as np
from PIL import Image

from isolation_o import C04J_DIR, C04N_DIR, C04O_DIR, IDS, SPLITS, IsolatedSequenceReader
from step1_diagnose_n import project_with_diagnostics, strip


def run():
    adaptive = json.loads((C04J_DIR / "data" / "adaptive.json").read_text(encoding="utf-8"))["captures"]
    seq = IsolatedSequenceReader("4")
    c4 = seq[SPLITS["4"]["center"]]

    n_np = np.load(C04N_DIR / "data" / "4_N.npz")
    r_np = np.load(C04O_DIR / "data" / "4_R.npz")
    o_np = np.load(C04O_DIR / "data" / "4_O.npz")

    crop = (slice(45, 395), slice(230, 560))

    def at_vis(np_d):
        im = c4.copy()
        for li in reversed(range(len(np_d["depth"]))):
            m = np_d["wt"][li] > 0.25
            im[m] = np_d["color"][li][m]
        return im[crop]

    def type_vis(np_d):
        im = (c4.astype(np.float32) * 0.35).astype(np.uint8)
        for li in reversed(range(len(np_d["depth"]))):
            t = np_d["types"][li]
            w = np_d["wt"][li]
            im[(t == 1) & (w > 0.25)] = (30, 225, 130)  # real
            im[(t == 2) & (w > 0.25)] = (245, 190, 40)  # infer
            im[t == 3] = (225, 65, 65)                  # refused
        return im[crop]

    row0 = strip(
        [c4[crop], at_vis(n_np), at_vis(r_np), at_vis(o_np), type_vis(o_np)],
        ["中心45", "N 图集", "R 仅增实拍", "O 实拍+延续", "O来源(绿实黄推红拒)"],
    )

    rows = [row0]
    for j in (16, 48):
        pn = project_with_diagnostics("4", C04N_DIR / "data" / "4_N.npz", adaptive[j])
        pr = project_with_diagnostics("4", C04O_DIR / "data" / "4_R.npz", adaptive[j])
        po = project_with_diagnostics("4", C04O_DIR / "data" / "4_O.npz", adaptive[j])
        diff = np.clip(np.abs(pn["b"].astype(np.int16) - po["b"].astype(np.int16)) * 3, 0, 255).astype(np.uint8)
        rows.append(
            strip(
                [pn["a"][crop], pn["b"][crop], pr["b"][crop], po["b"][crop], diff[crop]],
                [f"j={j} 基线", f"j={j} N", f"j={j} R(实拍+)", f"j={j} O(联合)", "3x|N-O|"],
            )
        )
    Image.fromarray(np.vstack(rows)).save(C04O_DIR / "figures" / "quick_nro_4.png")
    print("Saved quick_nro_4.png")


if __name__ == "__main__":
    run()
