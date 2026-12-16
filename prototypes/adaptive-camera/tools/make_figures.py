"""Generate B-02.6 figures into outputs/b026-adaptive-camera/figures.

All renders reuse B-01 depth (read-only), B-02.6 core helpers and B-02.5 renderer.
Run with PYTHONPATH=prototypes/adaptive-camera. Private source photos and rendered
frames stay local; files are not committed or uploaded. Figures containing private
photos must stay under outputs/ (research documents only reference their paths).
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
from b026 import core, run_b026  # noqa: E402

RESEARCH = REPO / "research" / "spatial" / "freeze-motion"
MAIN = REPO / "outputs" / "b026-adaptive-camera" / "b026_main_20261216"
OUT = REPO / "outputs" / "b026-adaptive-camera" / "figures"
OUT.mkdir(parents=True, exist_ok=True)

FONT_PATH = r"C:\Windows\Fonts\arial.ttf"
try:
    FONT = ImageFont.truetype(FONT_PATH, 15)
    FONT_SMALL = ImageFont.truetype(FONT_PATH, 12)
    FONT_TITLE = ImageFont.truetype(FONT_PATH, 22)
except Exception:
    FONT = FONT_SMALL = FONT_TITLE = ImageFont.load_default()

_cache = {}


def get_sample(key: str, run_id: str | None = None):
    ck = (key, run_id)
    if ck not in _cache:
        s = core.load_sample(key, work_height=720, b01_run_id=run_id or core.B01_RUN_ID)
        _cache[ck] = s
    return _cache[ck]


def get_state(key: str, scheme: str, run_id: str | None = None, method: str = "P1"):
    ck = (key, scheme, run_id, method)
    if ck in _cache:
        return _cache[ck]
    sample = get_sample(key, run_id)
    astrat, mid = core.SCHEME_DEFS[scheme]
    z, mmeta = core.load_and_map(sample, mid) if hasattr(core, "load_and_map") else _map(sample, mid)
    anchor = core.compute_anchor(
        z, astrat, key, sample["geom"], sample["sample_params"],
        raw_depth=sample["depth_work"], roi_list=sample["roi_specs"],
        z_lo=float(mmeta.get("z_near", 1.0)), z_hi=float(mmeta.get("z_far", 10.0)),
    )
    refs = core.reference_layers(z)
    _cache[ck] = (sample, z, mmeta, anchor, refs)
    return _cache[ck]


def _map(sample, mid):
    return core.apply_mapping(sample["depth_work"], mid, sample["sample_params"])


def render(key: str, scheme: str, method: str, view: dict, run_id: str | None = None):
    sample, z, mmeta, anchor, refs = get_state(key, scheme, run_id, method)
    if view["mode"] == "fixed":
        theta = float(view["angle"])
        p_actual = None
    elif view["mode"] == "adaptive":
        sol = core.solve_theta_for_parallax(
            z, sample["geom"], np.asarray(anchor["anchor_world"], dtype=np.float64),
            float(view["target"]), refs,
        )
        theta = float(sol["theta_deg"]) * (1 if view.get("sign", 1) > 0 else -1)
    elif view["mode"] == "center":
        theta = 0.0
    else:
        raise ValueError(view)
    pose = core.orbit_pose_about(np.asarray(anchor["anchor_world"], dtype=np.float64), theta)
    t0 = __import__("time").perf_counter()
    res = core.render_method(method, sample["rgb"], z, sample["geom"], pose, core.DEFAULT_PARAMS)
    ms = (__import__("time").perf_counter() - t0) * 1000.0
    m = core.metric_row(res)
    motion = core.motion_stats(z, sample["geom"], pose, refs, anchor)
    return {
        "key": key, "scheme": scheme, "method": method, "sample": sample, "z": z,
        "anchor": anchor, "mapping": mmeta, "view": view, "theta": theta, "res": res,
        "metrics": m, "motion": motion, "render_ms": ms,
    }


def _to_img(rgb: np.ndarray, width: int) -> Image.Image:
    arr = np.clip(np.asarray(rgb, np.float32) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr, mode="RGB")
    h = max(1, int(round(width * im.height / im.width)))
    return im.resize((width, h), Image.Resampling.LANCZOS)


def _label_for(r: dict, tag: str) -> str:
    m = r["metrics"]
    motion = r["motion"]
    return f"{tag} | uncov {m['uncovered_fraction']*100:.2f}% int {m['internal_hole_fraction']*100:.2f}% " \
           f"th {r['theta']:.2f}deg p {motion['actual_relative_parallax']*100:.2f}%"


def make_grid(rows: list[list[tuple[str, Image.Image]]], path: Path, title: str, panel_w: int = 300, pad: int = 12,
              label_h: int = 46):
    """rows: list of rows; each cell = (label, PIL image). Image height derived from first image per row."""
    if not rows:
        return
    ncols = max(len(r) for r in rows)
    col_h = []
    for row in rows:
        col_h.append(max(im.height for _, im in row) if row else 1)
    total_w = ncols * panel_w + (ncols + 1) * pad
    total_h = 70
    for row, rh in zip(rows, col_h):
        total_h += rh + label_h + pad
    canvas = Image.new("RGB", (total_w, total_h), (18, 20, 26))
    d = ImageDraw.Draw(canvas)
    d.text((pad, 18), title, fill=(240, 240, 240), font=FONT_TITLE)
    y = 70
    for row, rh in zip(rows, col_h):
        for j, (label, im) in enumerate(row):
            x = pad + j * (panel_w + pad)
            d.text((x, y), label, fill=(225, 225, 225), font=FONT_SMALL)
            canvas.paste(im, (x, y + label_h))
        y += rh + label_h + pad
    canvas.save(path)
    print("saved", path, canvas.size, flush=True)


def anchor_figure():
    rows = []
    for key in ("06", "10", "09"):
        s = get_sample(key)
        d = s["depth_work"]
        dn = (d - d.min()) / max(1e-6, float(d.max() - d.min()))
        depth_im = Image.fromarray((np.clip(dn, 0, 1) * 255).astype(np.uint8), mode="L").convert("RGB")
        depth_im = depth_im.resize((300, int(round(300 * d.shape[0] / d.shape[1]))), Image.Resampling.LANCZOS)
        rgb_im = _to_img(s["rgb"], 300)
        z, meta = _map(s, "D0")
        lines = [f"sample {key}  work {s['work_width']}x{s['work_height']}  D0 z=[1,10]"]
        for aid in core.ANCHOR_IDS:
            a = core.compute_anchor(z, aid, key, s["geom"], s["sample_params"], raw_depth=s["depth_work"],
                                    roi_list=s["roi_specs"], z_lo=meta["z_near"], z_hi=meta["z_far"])
            flag = "SAT" if a["anchor_far_saturated"] else ("NEAR" if a["anchor_near_saturated"] else "ok")
            lines.append(f"{aid}: z={a['anchor_depth']:.3f} {flag}  px=({a['anchor_pixel_x']:.0f},{a['anchor_pixel_y']:.0f})")
            if aid == "A4":
                lines.append("    " + a["anchor_region"][:60])
        text_im = Image.new("RGB", (620, rgb_im.height + 100), (26, 29, 36))
        td = ImageDraw.Draw(text_im)
        for i, line in enumerate(lines):
            td.text((10, 8 + i * 22), line, fill=(230, 230, 230), font=FONT_SMALL)
        rows.append([(f"{key} RGB", rgb_im), ("raw B-01 depth (bright=larger raw depth)", depth_im), ("anchors (D0 virtual z)", text_im)])
    make_grid(rows, OUT / "B026_ANCHOR_COMPARISON.png", "B-02.6 Anchor strategies (720p, D0 virtual depth; 06/10/09)")


def architecture_figure():
    rows = []
    for row_spec in [
        ("S2/P1", "P1", [("center", {"mode": "center"}), ("fixed -2deg", {"mode": "fixed", "angle": -2.0}),
                           ("fixed +2deg", {"mode": "fixed", "angle": 2.0}),
                           ("adaptive 1% left", {"mode": "adaptive", "target": 0.01, "sign": -1}),
                           ("adaptive 1% right", {"mode": "adaptive", "target": 0.01, "sign": 1})]),
        ("S2/P1", "P1", [("center", {"mode": "center"}), ("fixed -4deg", {"mode": "fixed", "angle": -4.0}),
                           ("fixed +4deg", {"mode": "fixed", "angle": 4.0}),
                           ("adaptive 2% left", {"mode": "adaptive", "target": 0.02, "sign": -1}),
                           ("adaptive 2% right", {"mode": "adaptive", "target": 0.02, "sign": 1})]),
        ("S2/P3", "P3", [("center", {"mode": "center"}),
                           ("adaptive 0.5% left", {"mode": "adaptive", "target": 0.005, "sign": -1}),
                           ("adaptive 0.5% right", {"mode": "adaptive", "target": 0.005, "sign": 1}),
                           ("adaptive 1% left", {"mode": "adaptive", "target": 0.01, "sign": -1}),
                           ("adaptive 1% right", {"mode": "adaptive", "target": 0.01, "sign": 1})]),
    ]:
        tag, method, views = row_spec
        cells = []
        for vlabel, v in views:
            r = render("06", "S2", method, v)
            cells.append((_label_for(r, f"06 {tag} {vlabel}"), _to_img(r["res"]["rgb"], 300)))
        rows.append(cells)
    make_grid(rows, OUT / "B026_06_ARCHITECTURE_COMPARISON.png",
              "B-02.6 06 architecture: fixed +/-4deg vs adaptive small parallax (S2: A1 + D3_LOG; P1 and P3 comparison)")


def portrait_figure():
    rows = []
    for method in ("P1", "P3"):
        cells = []
        for vlabel, v in [
            ("center", {"mode": "center"}),
            ("adaptive 1% left", {"mode": "adaptive", "target": 0.01, "sign": -1}),
            ("adaptive 1% right", {"mode": "adaptive", "target": 0.01, "sign": 1}),
            ("adaptive 2% left", {"mode": "adaptive", "target": 0.02, "sign": -1}),
            ("adaptive 2% right", {"mode": "adaptive", "target": 0.02, "sign": 1}),
        ]:
            r = render("10", "S2", method, v)
            cells.append((_label_for(r, f"10 S2/{method} {vlabel}"), _to_img(r["res"]["rgb"], 300)))
        rows.append(cells)
    make_grid(rows, OUT / "B026_PORTRAIT_COMPARISON.png",
              "B-02.6 10 portrait (strong bokeh): S2 adaptive 1-2% target parallax; P1 vs P3 renderer")


def indoor_figure():
    rows = []
    for method in ("P1", "P3"):
        cells = []
        for vlabel, v in [
            ("center", {"mode": "center"}),
            ("adaptive 1% left", {"mode": "adaptive", "target": 0.01, "sign": -1}),
            ("adaptive 1% right", {"mode": "adaptive", "target": 0.01, "sign": 1}),
            ("adaptive 2% left", {"mode": "adaptive", "target": 0.02, "sign": -1}),
            ("adaptive 2% right", {"mode": "adaptive", "target": 0.02, "sign": 1}),
        ]:
            r = render("09", "S2", method, v)
            cells.append((_label_for(r, f"09 S2/{method} {vlabel}"), _to_img(r["res"]["rgb"], 300)))
        rows.append(cells)
    make_grid(rows, OUT / "B026_INDOOR_COMPARISON.png",
              "B-02.6 09 indoor room (ordinary near scene): S2 adaptive 1-2% target parallax; P1 vs P3 renderer")


def mapping_figure():
    rows = []
    for key in ("06", "10", "09"):
        cells = []
        for mid in ("D0", "D1_P2P98", "D3_LOG", "D4_ANCHOR"):
            sample = get_sample(key)
            z, mmeta = _map(sample, mid)
            anchor = core.compute_anchor(z, "A1", key, sample["geom"], sample["sample_params"],
                                         raw_depth=sample["depth_work"], roi_list=sample["roi_specs"],
                                         z_lo=mmeta.get("z_near", 1.0), z_hi=mmeta.get("z_far", 10.0))
            refs = core.reference_layers(z)
            sol = core.solve_theta_for_parallax(z, sample["geom"], np.asarray(anchor["anchor_world"], np.float64), 0.02, refs)
            pose = core.orbit_pose_about(np.asarray(anchor["anchor_world"], np.float64), sol["theta_deg"])
            res = core.render_method("P1", sample["rgb"], z, sample["geom"], pose, core.DEFAULT_PARAMS)
            m = core.metric_row(res)
            motion = core.motion_stats(z, sample["geom"], pose, refs, anchor)
            label = f"{key} {mid} a={anchor['anchor_depth']:.2f} deg={sol['theta_deg']:.3f} " \
                    f"uncov {m['uncovered_fraction']*100:.2f}% p {motion['actual_relative_parallax']*100:.2f}%"
            cells.append((label, _to_img(res["rgb"], 300)))
        rows.append(cells)
    make_grid(rows, OUT / "B026_MAPPING_COMPARISON.png",
              "B-02.6 depth mappings (A1 anchor, P1, adaptive 2% right side) - D0/D1/D3_LOG/D4_ANCHOR")


def crop_figure():
    rows = []
    for key in ("06", "10", "19"):
        sample, z, mmeta, anchor, refs = get_state(key, "S2", None, "P1")
        sol = core.solve_theta_for_parallax(z, sample["geom"], np.asarray(anchor["anchor_world"], np.float64), 0.02, refs)
        cells = []
        for sign_name, sign in (("left", -1), ("right", 1)):
            pose = core.orbit_pose_about(np.asarray(anchor["anchor_world"], np.float64), sol["theta_deg"] * sign)
            res = core.render_method("P1", sample["rgb"], z, sample["geom"], pose, core.DEFAULT_PARAMS)
            motion = core.motion_stats(z, sample["geom"], pose, refs, anchor)
            for factor in (1.0, 1.05):
                crgb, cmask, box = run_b026._crop_arrays(res, factor)
                m = core.hole_analysis(cmask)
                label = f"{key} 2% {sign_name} crop {factor:.2f} uncov {m['uncovered_fraction']*100:.2f}% border {m['border_fraction']*100:.2f}% int {m['small_plus_large_fraction']*100:.2f}%"
                cells.append((label, _to_img(crgb, 300)))
        rows.append(cells)
    make_grid(rows, OUT / "B026_SAFE_CROP_COMPARISON.png",
              "B-02.6 safe crop 1.00 vs 1.05 (S2/P1 adaptive 2%, 06/10/19): crop removes border holes, not internal holes")


def resolution_figure():
    rows = []
    for key in ("06", "10"):
        for res_tag in ("518", "770"):
            rid = core.B01_RES_RUNS[res_tag]
            sample, z, mmeta, anchor, refs = get_state(key, "S2", rid, "P1")
            cells = []
            for vlabel, v in [
                ("center", {"mode": "center"}),
                ("adaptive 1% left", {"mode": "adaptive", "target": 0.01, "sign": -1}),
                ("adaptive 1% right", {"mode": "adaptive", "target": 0.01, "sign": 1}),
            ]:
                if v["mode"] == "center":
                    theta = 0.0
                else:
                    sol = core.solve_theta_for_parallax(z, sample["geom"], np.asarray(anchor["anchor_world"], np.float64), v["target"], refs)
                    theta = sol["theta_deg"] * v["sign"]
                pose = core.orbit_pose_about(np.asarray(anchor["anchor_world"], np.float64), theta)
                res = core.render_method("P1", sample["rgb"], z, sample["geom"], pose, core.DEFAULT_PARAMS)
                m = core.metric_row(res)
                cells.append((f"{key} res {res_tag} {vlabel} uncov {m['uncovered_fraction']*100:.2f}% int {m['internal_hole_fraction']*100:.2f}%",
                              _to_img(res["rgb"], 300)))
            rows.append(cells)
    make_grid(rows, OUT / "B026_518_770_COMPARISON.png",
              "B-02.6 518 vs 770 depth resolution (S2/P1, 06/10, adaptive 1%)")


def sequence_figure():
    rows = []
    with open(MAIN / "stage6_sequence.csv", newline="", encoding="utf-8-sig") as f:
        all_rows = list(csv.DictReader(f))
    for key in ("06", "10", "19"):
        cells = []
        rr = [r for r in all_rows if r["sample"] == key]
        rr_sorted = sorted(rr, key=lambda r: int(r["frame_index"]))
        for idx in (0, 3, 6, 9, 12):
            r = rr_sorted[idx]
            p = MAIN / "sequence" / key / f"frame_{idx:02d}.png"
            im = Image.open(p).convert("RGB").resize((300, 400), Image.Resampling.LANCZOS)
            label = f"{key} frame {idx:02d} theta {float(r['theta_used_deg']):.3f}deg p {float(r['actual_relative_parallax'])*100:.2f}%"
            cells.append((label, im))
        rows.append(cells)
    make_grid(rows, OUT / "B026_SEQUENCE_CONTACT_SHEET.png",
              "B-02.6 sequence contact sheet (S2/P1 adaptive 1.5%, 13 frames, frames 0/3/6/9/12)")


def hole_overlay(res: dict) -> Image.Image:
    rgb = np.asarray(res["rgb"], dtype=np.float32).copy()
    mask = np.asarray(res["mask"], dtype=bool)
    h, w = mask.shape
    uncovered = ~mask
    border = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if uncovered[y, x] and not border[y, x]:
                border[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if uncovered[y, x] and not border[y, x]:
                border[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            yy, xx = y + dy, x + dx
            if 0 <= yy < h and 0 <= xx < w and uncovered[yy, xx] and not border[yy, xx]:
                border[yy, xx] = True
                q.append((yy, xx))
    rem = uncovered & ~border
    small = np.zeros((h, w), dtype=bool)
    large = np.zeros((h, w), dtype=bool)
    seen = np.zeros((h, w), dtype=bool)
    for ys, xs in zip(*np.nonzero(rem)):
        if seen[ys, xs]:
            continue
        comp = []
        q = deque([(ys, xs)])
        seen[ys, xs] = True
        while q:
            y, x = q.popleft()
            comp.append((y, x))
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                yy, xx = y + dy, x + dx
                if 0 <= yy < h and 0 <= xx < w and rem[yy, xx] and not seen[yy, xx]:
                    seen[yy, xx] = True
                    q.append((yy, xx))
        for y, x in comp:
            if len(comp) <= 4:
                small[y, x] = True
            else:
                large[y, x] = True
    colors = np.zeros((h, w, 3), dtype=np.float32)
    colors[border] = (0.2, 0.45, 1.0)
    colors[small] = (1.0, 0.85, 0.1)
    colors[large] = (1.0, 0.1, 0.1)
    alpha = 0.75
    overlay = rgb.copy()
    for cls in (border, small, large):
        overlay[cls] = (1 - alpha) * rgb[cls] + alpha * colors[cls]
    arr = np.clip(overlay * 255 + 0.5, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def hole_figure():
    rows = []
    for key in ("06", "10", "19", "09"):
        r = render(key, "S2", "P1", {"mode": "adaptive", "target": 0.02, "sign": 1})
        rgb_im = _to_img(r["res"]["rgb"], 300)
        ov_im = hole_overlay(r["res"]).resize((300, int(round(300 * r["res"]["rgb"].shape[0] / r["res"]["rgb"].shape[1]))), Image.Resampling.LANCZOS)
        m = r["metrics"]
        lab = f"{key} S2/P1 adaptive 2% right: uncov {m['uncovered_fraction']*100:.2f}% border {m['border_fraction']*100:.2f}% small {m['small_hole_fraction']*100:.2f}% large {m['large_hole_fraction']*100:.2f}%"
        rows.append([(lab, rgb_im), ("hole overlay: blue=border, yellow=small(<=4px), red=large(>4px)", ov_im)])
    make_grid(rows, OUT / "B026_HOLE_COMPARISON.png",
              "B-02.6 hole classification overlay (S2/P1 adaptive 2% right; 06/10/19/09)", panel_w=360)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    anchor_figure()
    architecture_figure()
    portrait_figure()
    indoor_figure()
    mapping_figure()
    crop_figure()
    resolution_figure()
    sequence_figure()
    hole_figure()


if __name__ == "__main__":
    main()
