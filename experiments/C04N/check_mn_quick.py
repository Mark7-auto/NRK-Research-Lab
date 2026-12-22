"""Quick visual sanity check of isolated M vs N on sample 4 (atlas + adaptive_16 + adaptive_48)."""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image, ImageDraw

from isolation import C04N_DIR, SPLITS, IsolatedSequenceReader
from project_n import IsolatedProjector, get_groups

seq = IsolatedSequenceReader("4")
center = seq[SPLITS["4"]["center"]]
m_np = np.load(C04N_DIR / "data" / "4_M.npz")
n_np = np.load(C04N_DIR / "data" / "4_N.npz")

crop = (slice(45, 395), slice(270, 570))

def tile(im, title, box=crop):
    c = im[box].copy()
    out = np.full((c.shape[0] + 28, c.shape[1], 3), 22, np.uint8)
    out[28:] = c
    p = Image.fromarray(out)
    ImageDraw.Draw(p).text((6, 7), title, fill=(242, 244, 246))
    return np.array(p)

# Atlas view (layer 0, d=5.75)
m_at = center.copy()
m_at[m_np["wt"][0] > 0.25] = m_np["color"][0][m_np["wt"][0] > 0.25]
n_at = center.copy()
n_at[n_np["wt"][0] > 0.25] = n_np["color"][0][n_np["wt"][0] > 0.25]
n_types = np.zeros_like(center)
n_types[n_np["types"][0] == 1] = (35, 220, 130)  # real donor
n_types[n_np["types"][0] == 2] = (245, 190, 40)  # barrier-safe gap
n_types[n_np["refused_mask"][0]] = (225, 65, 65) # refused
n_lines = n_at.copy()
n_lines[n_np["struct_lines_mask"][0]] = (0, 230, 255)

row0 = np.hstack([
    tile(center, "0 center 45"),
    tile(m_at, "1 M L0 atlas"),
    tile(n_at, "2 N L0 atlas"),
    tile(n_types, "3 G=t1 Y=t2 R=refused"),
    tile(n_lines, "4 N + struct lines"),
])

# Render adaptive_16 (+6 deg) and adaptive_48 (-4 deg)
proj = IsolatedProjector("4")
am = proj.load_atlas(C04N_DIR / "data" / "4_M.npz")
an = proj.load_atlas(C04N_DIR / "data" / "4_N.npz")
adaptive = get_groups("4")[0][1]

rows_vis = [row0]
for j in (16, 48):
    r = adaptive[j]
    a, bm, wm, _ = proj.render(r, am)
    _, bn, wn, tn = proj.render(r, an)
    ov_m = bm.copy(); ov_m[wm > 0.25] = (20, 229, 140)
    ov_n = bn.copy(); ov_n[wn > 0.25] = (20, 229, 140)
    # Show where M changed >3 and N refused (diff heatmap)
    ref_vis = bn.copy()
    ref_m = (wm > 0.25) & (wn < 0.10)
    ref_vis[ref_m] = (230, 70, 70)
    rows_vis.append(np.hstack([
        tile(a, f"j={j} base"),
        tile(bm, f"j={j} M render"),
        tile(bn, f"j={j} N render"),
        tile(ov_n, f"j={j} N fill mask"),
        tile(ref_vis, f"j={j} red=refused"),
    ]))

out = C04N_DIR / "figures" / "quick_mn_4.png"
Image.fromarray(np.vstack(rows_vis)).save(out)
print("Saved:", out)
