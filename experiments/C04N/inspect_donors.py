"""Inspect real TRAIN-only donor warped frames and multi-frame line detections on sample 4."""
from __future__ import annotations

import json
import cv2
import numpy as np
from PIL import Image, ImageDraw

from isolation import C04N_DIR, SPLITS, IsolatedSequenceReader

meta = json.loads((C04N_DIR / "data" / "4_fits.json").read_text(encoding="utf-8"))
raw = np.load(C04N_DIR / "data" / "4_raw.npz")
m_np = np.load(C04N_DIR / "data" / "4_M.npz")
z = np.load(C04N_DIR / "data" / "z4.npy")
seq = IsolatedSequenceReader("4")
a = seq[SPLITS["4"]["center"]]

fits = meta["layers"][0]["fits"]  # deepest layer 5.746
print("Sample 4 layer 0 fits:", [(f["frame"], round(f["mae"], 2), f["inliers"]) for f in fits])

def warp(f):
    im = cv2.warpAffine(
        seq[int(f["frame"])],
        np.array(f["matrix"]),
        (576, 768),
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
    )
    return np.clip(im + f["bias"], 0, 255).astype(np.uint8)

# Inspect right-side triplet [72, 76, 80] and left-side triplet [12, 16, 20]
right_f = [f for f in fits if f["frame"] in (72, 76, 80)]
left_f = [f for f in fits if f["frame"] in (12, 16, 20)]
r_imgs = np.array([warp(f) for f in right_f], dtype=np.float32)
l_imgs = np.array([warp(f) for f in left_f], dtype=np.float32)
r_med = np.median(r_imgs, axis=0).astype(np.uint8)
l_med = np.median(l_imgs, axis=0).astype(np.uint8)
r_ptp = np.ptp(r_imgs, axis=0).max(2)
l_ptp = np.ptp(l_imgs, axis=0).max(2)

# Run LSD on r_med and l_med (and individual frames 72, 76, 80) to see straight lines in the door region!
lsd = cv2.createLineSegmentDetector()
def draw_lines(im, title):
    gray = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
    lines = lsd.detect(gray)[0]
    vis = im.copy()
    kept = []
    if lines is not None:
        for x1, y1, x2, y2 in lines[:, 0]:
            L = float(np.hypot(x2 - x1, y2 - y1))
            if L >= 35:
                ang = abs(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
                is_v = abs(ang - 90) < 12
                is_h = ang < 12 or ang > 168
                if is_v or is_h:
                    col = (0, 255, 160) if is_v else (255, 210, 0)
                    cv2.line(vis, (int(x1), int(y1)), (int(x2), int(y2)), col, 2)
                    kept.append((round(x1,1), round(y1,1), round(x2,1), round(y2,1), round(L,1), "V" if is_v else "H"))
    return vis, kept

rv, rk = draw_lines(r_med, "R med")
lv, lk = draw_lines(l_med, "L med")
print("Right median lines in x=340..500, y=60..360:")
for line in rk:
    if max(line[0], line[2]) >= 340 and min(line[0], line[2]) <= 500 and min(line[1], line[3]) <= 360 and max(line[1], line[3]) >= 60:
        print(" ", line)

crop = (slice(50, 380), slice(300, 500))
def tile(im, title):
    c = im[crop].copy()
    out = np.full((c.shape[0] + 28, c.shape[1], 3), 24, np.uint8)
    out[28:] = c
    p = Image.fromarray(out)
    ImageDraw.Draw(p).text((6, 7), title, fill=(240, 240, 240))
    return np.array(p)

m_vis = a.copy()
m_vis[m_np["wt"][0] > 0.25] = m_np["color"][0][m_np["wt"][0] > 0.25]
r_stab = np.repeat(((r_ptp < 22) * 255).astype(np.uint8)[:, :, None], 3, axis=2)

# Also inspect 14, 17, 10? Just 4 first since door frame is primary.
board = np.hstack([
    tile(a, "center 45"),
    tile(r_med, "R [72,76,80] med"),
    tile(rv, "R LSD (G=V Y=H)"),
    tile(r_stab, "R stable ptp<22"),
    tile(l_med, "L [12,16,20] med"),
    tile(m_vis, "isolated M L0"),
])
out_path = C04N_DIR / "figures" / "inspect_donors_4.png"
Image.fromarray(board).save(out_path)
print("Saved:", out_path)
