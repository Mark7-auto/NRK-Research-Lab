"""Read-only stage-by-stage diagnosis of historical C04M defects on sample 4.

Distinguishes registration (auto_layer), atlas extension (refine), and projection occlusion (project)
for:
  1. wall color covering door frame (墙色盖住门框)
  2. shoulder white edge (肩侧白边)
  3. hair-adjacent color blocks (发丝旁色块)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from isolation import C04I_DIR, C04J_DIR, C04L_DIR, C04M_DIR, C04N_DIR, SPLITS


def run() -> None:
    raw = np.load(C04M_DIR / "data" / "4.npz")
    safe = np.load(C04M_DIR / "data" / "4_safe.npz")
    z = np.load(C04M_DIR / "data" / "z4.npy")
    seq = np.load(C04I_DIR / "data" / "4.npy", mmap_mode="r")
    a = seq[SPLITS["4"]["center"]].copy()  # only center frame (inside TRAIN)

    print("4.npz keys:", list(raw.keys()), "depths:", raw["depth"])
    print("4_safe.npz keys:", list(safe.keys()), "depths:", safe["depth"])
    for i, d in enumerate(raw["depth"]):
        print(
            f"  layer {i} depth={d:.3f}: raw_wt>0.25={(raw['wt'][i]>0.25).sum()}, "
            f"safe_wt>0.25={(safe['wt'][i]>0.25).sum()}, "
            f"type1={(safe['types'][i]==1).sum()}, type2={(safe['types'][i]==2).sum()}"
        )

    # Check the doorway region around the person's right head/shoulder (x=320..470, y=60..360)
    # In the original center frame a, find where the brown door frame edge is vs white wall.
    crop_box = (slice(60, 360), slice(310, 490))  # y=60..360, x=310..490
    raw_c = raw["color"][0]  # deepest layer (5.746)
    raw_w = raw["wt"][0]
    safe_c = safe["color"][0]
    safe_w = safe["wt"][0]
    safe_t = safe["types"][0]

    # Classify wall (bright neutral) vs wood (warm brown: R-B > 30, R > G > B)
    def is_white_wall(im):
        lum = im.mean(2)
        sat = im.max(2) - im.min(2)
        return (lum > 155) & (sat < 35)

    def is_wood(im):
        r, g, b = im[..., 0].astype(np.int16), im[..., 1].astype(np.int16), im[..., 2].astype(np.int16)
        return (r - b > 35) & (r > g) & (g >= b - 5) & (r > 70)

    # Where C04L manual reference exists on adaptive_16 (x=310..490, y=60..360)
    # Note: compare atlas-space for raw vs safe, and render-space for C04L vs C04M.
    ref16 = np.load(C04L_DIR / "data" / "adaptive_16.npz")["new"]
    ref_crop = ref16[crop_box]
    ref_wall = is_white_wall(ref_crop)
    ref_wood = is_wood(ref_crop)

    # In raw_c vs safe_c (center-frame coords), check vertical profile across the door frame
    # Find the vertical door frame column in unoccluded rows y=110..180 of original frame a
    row_slice = a[100:220, 390:470]
    wood_a = is_wood(row_slice)
    col_counts = wood_a.sum(0)
    door_left_x = 390 + int(np.argmax(col_counts > 20)) if (col_counts > 20).any() else -1
    print(f"Original frame unoccluded wood left edge (approx x in 390..470): x={door_left_x}")
    # Also find wood left edge in horizontal rows below shoulder or upper lintel
    wood_full = is_wood(a)
    print("Wood px in center frame x=380..440, y=80..120:", int(wood_full[80:120, 380:440].sum()))
    print("Wood px in center frame x=380..440, y=120..220:", int(wood_full[120:220, 380:440].sum()))
    print("Wood px in center frame x=380..440, y=220..340:", int(wood_full[220:340, 380:440].sum()))

    # Measure atlas pixel stats across ALL layers in door region (y=80..340, x=350..460)
    stats = {"layers": []}
    for i, d in enumerate(raw["depth"]):
        rc, rw = raw["color"][i], raw["wt"][i]
        sc, sw, st = safe["color"][i], safe["wt"][i], safe["types"][i]
        rbox_w = rw[80:340, 350:460] > 0.25
        sbox_w = sw[80:340, 350:460] > 0.25
        r_wall = int((is_white_wall(rc[80:340, 350:460]) & rbox_w).sum())
        r_wood = int((is_wood(rc[80:340, 350:460]) & rbox_w).sum())
        s_wall = int((is_white_wall(sc[80:340, 350:460]) & sbox_w).sum())
        s_wood = int((is_wood(sc[80:340, 350:460]) & sbox_w).sum())
        s_t2_wall = int((is_white_wall(sc[80:340, 350:460]) & (st[80:340, 350:460] == 2) & sbox_w).sum())
        s_t2_wood = int((is_wood(sc[80:340, 350:460]) & (st[80:340, 350:460] == 2) & sbox_w).sum())
        rec = {
            "layer": i,
            "depth": float(d),
            "raw_px": int(rbox_w.sum()),
            "raw_wall": r_wall,
            "raw_wood": r_wood,
            "safe_px": int(sbox_w.sum()),
            "safe_wall": s_wall,
            "safe_wood": s_wood,
            "safe_extrap_type2_wall": s_t2_wall,
            "safe_extrap_type2_wood": s_t2_wood,
        }
        stats["layers"].append(rec)
        print("  door-zone:", rec)

    # Specifically inspect the horizontal strip y=90..115 (top door lintel) in layer 0
    # and y=115..330, x=395..430 (where vertical door frame runs in atlas)
    for label, ys, xs in [
        ("top_lintel_corner", slice(95, 130), slice(390, 445)),
        ("vert_jamb_upper", slice(130, 220), slice(395, 430)),
        ("shoulder_door_side", slice(220, 320), slice(385, 430)),
        ("hair_right_speck", slice(80, 145), slice(360, 405)),
    ]:
        rc, rw = raw["color"][0][ys, xs], raw["wt"][0][ys, xs] > 0.25
        sc, sw, st = safe["color"][0][ys, xs], safe["wt"][0][ys, xs] > 0.25, safe["types"][0][ys, xs]
        ac = a[ys, xs]
        d_rc = {
            "region": label,
            "orig_wall": int(is_white_wall(ac).sum()),
            "orig_wood": int(is_wood(ac).sum()),
            "raw_wt": int(rw.sum()),
            "raw_wall": int((is_white_wall(rc) & rw).sum()),
            "raw_wood": int((is_wood(rc) & rw).sum()),
            "safe_wt": int(sw.sum()),
            "safe_wall": int((is_white_wall(sc) & sw).sum()),
            "safe_wood": int((is_wood(sc) & sw).sum()),
            "safe_t1": int(((st == 1) & sw).sum()),
            "safe_t2": int(((st == 2) & sw).sum()),
            "safe_t2_wall": int((is_white_wall(sc) & (st == 2) & sw).sum()),
            "safe_t2_wood": int((is_wood(sc) & (st == 2) & sw).sum()),
        }
        stats[label] = d_rc
        print("  ROI:", d_rc)

    # Check depth values at shoulder_door_side & top_lintel_corner & hair_right_speck
    for label, ys, xs in [
        ("hair_right_speck", slice(80, 145), slice(360, 405)),
        ("shoulder_edge", slice(190, 300), slice(360, 415)),
        ("door_jamb_visible", slice(115, 220), slice(420, 455)),
    ]:
        zz = z[ys, xs]
        print(f"  depth {label}: p10={np.percentile(zz,10):.2f} p50={np.percentile(zz,50):.2f} p90={np.percentile(zz,90):.2f}")

    # Build visual diagnostic board: orig | raw_layer0 (auto_layer) | safe_layer0 (refine) | safe_types (t1=green,t2=red)
    def panel(im, title):
        c = im[crop_box].copy()
        c = cv2.resize(c, (0, 0), fx=2, fy=2, interpolation=cv2.INTER_NEAREST)
        out = np.zeros((c.shape[0] + 28, c.shape[1], 3), np.uint8)
        out[:] = (20, 24, 28)
        out[28:] = c
        pil = Image.fromarray(out)
        ImageDraw.Draw(pil).text((6, 7), title, fill=(240, 240, 240))
        return np.array(pil)

    raw_vis = a.copy()
    m_raw = raw["wt"][0] > 0.25
    raw_vis[m_raw] = raw["color"][0][m_raw]
    safe_vis = a.copy()
    m_safe = safe["wt"][0] > 0.25
    safe_vis[m_safe] = safe["color"][0][m_safe]
    type_vis = np.zeros_like(a)
    type_vis[safe["types"][0] == 1] = (40, 220, 130)  # measured/donor
    type_vis[safe["types"][0] == 2] = (235, 80, 60)   # extrapolated/filled
    # Overlay original frame contour edges for orientation
    gray = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(gray, 50, 140)
    for vis in (raw_vis, safe_vis, type_vis):
        vis[edges > 0] = (vis[edges > 0] * 0.4 + np.array([255, 255, 0]) * 0.6).astype(np.uint8)

    # Mark measured door-frame vertical reference line in cyan on panel 0 only if detected
    orig_vis = a.copy()
    board = np.hstack([
        panel(orig_vis, "0 orig center"),
        panel(raw_vis, "1 auto_layer (raw)"),
        panel(safe_vis, "2 refine (C04M safe)"),
        panel(type_vis, "3 types (G=t1, R=t2)"),
    ])
    out_img = C04N_DIR / "figures" / "diag_c04m_stages_4.png"
    Image.fromarray(board).save(out_img)

    # Also save layer-by-layer raw vs safe for layer 0,1,2
    row_imgs = []
    for i in range(len(raw["depth"])):
        rv = np.full_like(a, 35)
        rv[raw["wt"][i] > 0.25] = raw["color"][i][raw["wt"][i] > 0.25]
        sv = np.full_like(a, 35)
        sv[safe["wt"][i] > 0.25] = safe["color"][i][safe["wt"][i] > 0.25]
        tv = np.full_like(a, 35)
        tv[safe["types"][i] == 1] = (40, 220, 130)
        tv[safe["types"][i] == 2] = (235, 80, 60)
        row_imgs.append(np.hstack([
            panel(rv, f"L{i} d={raw['depth'][i]:.2f} raw"),
            panel(sv, f"L{i} safe"),
            panel(tv, f"L{i} types G=t1 R=t2"),
        ]))
    Image.fromarray(np.vstack(row_imgs)).save(C04N_DIR / "figures" / "diag_c04m_all_layers_4.png")

    (C04N_DIR / "logs" / "diag_c04m_stages_4.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Saved:", out_img)


if __name__ == "__main__":
    run()
