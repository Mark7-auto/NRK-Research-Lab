"""Pixel-level image proxies and local crop evidence for C-04A."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import c04a_common as c

FIG = c.EXP / "figures"
FIG.mkdir(exist_ok=True)
c.CROPS.mkdir(exist_ok=True)
FONT = "C:/Windows/Fonts/msyh.ttc"
TILE = (400, 258)
LABEL_H = 44
HEADER_H = 34

REGIONS = {
    "test_10_portrait": {
        "face_hair": (600, 0, 1080, 360),
        "shoulder_arm": (560, 260, 1040, 760),
        "right_bg_hair": (820, 160, 1264, 760),
        "car_bg": (0, 230, 520, 805),
    },
    "test_02_macro": {
        "needles_drops": (340, 60, 860, 805),
        "branch": (600, 0, 1180, 345),
        "background_left": (0, 300, 420, 805),
    },
    "06_architecture_blue_sky": {
        "spire_sky": (400, 0, 760, 300),
        "columns_entrance": (280, 330, 900, 805),
        "skyline_edge": (800, 180, 1264, 700),
        "plants_foreground": (760, 580, 1264, 805),
    },
}

LIMIT_CONDITIONS = {
    "左向": [("初始 0%", "base"), ("左 1%", "grid_h_left_1pct"), ("左 2%", "grid_h_left_2pct"),
             ("左 3%", "grid_h_left_3pct"), ("左 5%", "grid_h_left_5pct")],
    "右向": [("初始 0%", "base"), ("右 1%", "grid_h_right_1pct"), ("右 2%", "grid_h_right_2pct"),
             ("右 3%", "grid_h_right_3pct"), ("右 5%", "grid_h_right_5pct")],
    "上向": [("初始 0%", "base"), ("上 1%", "grid_v_pitchpos_1pct"), ("上 2%", "grid_v_pitchpos_2pct"),
             ("上 3%", "grid_v_pitchpos_3pct"), ("上 5%", "grid_v_pitchpos_5pct")],
    "下向": [("初始 0%", "base"), ("下 1%", "grid_v_pitchneg_1pct"), ("下 2%", "grid_v_pitchneg_2pct"),
             ("下 3%", "grid_v_pitchneg_3pct"), ("下 5%", "grid_v_pitchneg_5pct")],
}

DAMAGE_CONDITIONS = {
    "test_10_portrait": [
        ("初始 0°", "base"), ("右 3°", "sweep_h_right_3deg"), ("右 5°", "sweep_h_right_5deg"),
        ("左 5°", "sweep_h_left_5deg"), ("上仰 3°", "sweep_v_pitchpos_3deg"),
        ("上仰 5°", "sweep_v_pitchpos_5deg"), ("下俯 3°", "sweep_v_pitchneg_3deg"),
        ("下俯 5°", "sweep_v_pitchneg_5deg"),
    ],
    "test_02_macro": [
        ("初始 0°", "base"), ("左 2°", "sweep_h_left_2deg"), ("左 3°", "sweep_h_left_3deg"),
        ("左 5°", "sweep_h_left_5deg"), ("右 3°", "sweep_h_right_3deg"),
        ("右 5°", "sweep_h_right_5deg"), ("上仰 2°", "sweep_v_pitchpos_2deg"),
        ("上仰 3°", "sweep_v_pitchpos_3deg"), ("上仰 5°", "sweep_v_pitchpos_5deg"),
        ("下俯 3°", "sweep_v_pitchneg_3deg"), ("下俯 5°", "sweep_v_pitchneg_5deg"),
    ],
    "06_architecture_blue_sky": [
        ("初始 0°", "base"), ("左 1%", "grid_h_left_1pct"), ("左 2%", "grid_h_left_2pct"),
        ("左 3%", "grid_h_left_3pct"), ("右 2%", "grid_h_right_2pct"),
        ("右 5%", "grid_h_right_5pct"), ("纯角 左 12°", "sweep_h_left_12deg"),
        ("纯角 右 12°", "sweep_h_right_12deg"), ("纯角 上 12°", "sweep_v_pitchpos_12deg"),
    ],
}


def font(size=16):
    try:
        return ImageFont.truetype(FONT, size)
    except Exception:
        return ImageFont.load_default()


def luma(arr):
    return 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]


def laplacian(gray):
    g = np.pad(gray, 1, mode="edge")
    return (g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:] - 4 * g[1:-1, 1:-1])


def load_metadata(sample):
    meta = {}
    plan = json.load(open(c.DATA / f"{sample}_browser_plan.json", encoding="utf-8"))
    for item in plan["renders"]:
        name = item["name"].replace(".png", "")
        meta[name] = {"pose": item["pose"], "kind": "grid" if name.startswith("grid_") else ("traj" if name.startswith("traj_") else "base")}
    sweep = json.load(open(c.DATA / f"{sample}_angle_sweep_plan.json", encoding="utf-8"))
    for item in sweep["items"]:
        meta[item["name"]] = {
            "pose": item["pose"], "kind": "sweep", "direction": item.get("direction"),
            "amplitudeDeg": item.get("amplitudeDeg"),
        }
    return meta


def amplitude(pose):
    return abs(pose["angles"]["y"] + 180.0), abs(pose["angles"]["x"])


def compute_metrics(sample, meta):
    base = np.asarray(Image.open(c.RENDERS / f"{sample}__base.png").convert("RGB"), dtype=np.float32)
    H, W = base.shape[:2]
    bmax = base.max(axis=2)
    bgray = luma(base)
    base_mask = bmax > 18  # viewer clear color is (10,10,15)
    # interior to the base content (3px erode) for color-lost detection
    er = base_mask.copy()
    er[:3, :] = er[-3:, :] = er[:, :3] = er[:, -3:] = False
    er &= np.roll(base_mask, 3, 0) & np.roll(base_mask, -3, 0) & np.roll(base_mask, 3, 1) & np.roll(base_mask, -3, 1)
    central = (slice(int(H * 0.1), int(H * 0.9)), slice(int(W * 0.1), int(W * 0.9)))
    base_lap_var = float(np.var(laplacian(bgray)[central]))
    # 4x box downsample reference
    def down(a):
        h4, w4 = (a.shape[0] // 4) * 4, (a.shape[1] // 4) * 4
        return a[:h4, :w4].reshape(h4 // 4, 4, w4 // 4, 4, 3).mean(axis=(1, 3))
    bdown = down(base)
    out = {}
    files = sorted(c.RENDERS.glob(f"{sample}__*.png"))
    for p in files:
        name = p.stem.replace(f"{sample}__", "")
        if name not in meta:
            continue
        arr = np.asarray(Image.open(p).convert("RGB"), dtype=np.float32)
        black = arr.max(axis=2) <= 18
        diff_down = np.abs(down(arr) - bdown).mean(axis=2)
        gray = luma(arr)
        hf = float(np.var(laplacian(gray)[central]))
        yaw, pitch = amplitude(meta[name]["pose"])
        out[name] = {
            "file": str(p),
            "kind": meta[name]["kind"],
            "yawAbsDeg": yaw,
            "pitchAbsDeg": pitch,
            "centralBlackPct": float(black[central].mean() * 100.0),
            "baseInteriorToBlackPct": float((er & black).sum() / max(1, er.sum()) * 100.0),
            "centralLostBasePct": float((base_mask[central] & black[central]).sum() / max(1, base_mask[central].sum()) * 100.0),
            "centralChangedPct": float((diff_down > 10).mean() * 100.0),
            "centralMeanAbsDiff": float(np.abs(down(arr) - bdown).mean()),
            "hfLapVarRatio": float(hf / base_lap_var) if base_lap_var > 0 else None,
            "meanLum": float(gray.mean()),
        }
    return out


def make_sheet(rows, cols, path, title, tile=TILE, label_h=LABEL_H):
    """rows: list of (row_label, [(label, image_path), ...]); cols fixed per row."""
    f = font(15)
    ft = font(20)
    nrows = len(rows)
    W = max(120 + len(row[1]) * tile[0] for row in rows)
    H = 38 + nrows * (tile[1] + label_h)
    im = Image.new("RGB", (W, H), (16, 16, 16))
    d = ImageDraw.Draw(im)
    d.text((10, 7), title, font=ft, fill=(240, 240, 240))
    for r, (row_label, items) in enumerate(rows):
        y = 38 + r * (tile[1] + label_h)
        d.text((8, y + 8), row_label, font=font(16), fill=(255, 230, 150))
        for i, (label, file) in enumerate(items):
            x = 120 + i * tile[0]
            img = Image.open(file).convert("RGB")
            img.thumbnail(tile, Image.LANCZOS)
            ox = x + (tile[0] - img.width) // 2
            oy = y + (tile[1] - img.height) // 2
            im.paste(img, (ox, oy))
            d.rectangle([x, y, x + tile[0] - 1, y + tile[1] - 1], outline=(55, 55, 55))
            d.text((x + 6, y + tile[1] + 4), label, font=f, fill=(225, 225, 225))
    im.save(path)
    print("saved", path, im.size)


def condition_label(sample, label, render, meta):
    pose = meta[render]["pose"]
    yaw, pitch = amplitude(pose)
    deg = yaw if yaw >= pitch else pitch
    if render.startswith("sweep_"):
        return f"{label} ({deg:.0f}°)"
    if render.startswith("grid_"):
        return f"{label} ({deg:.3f}°)"
    return label


def crop_path(sample, region_name, render):
    return c.CROPS / f"{sample}__{region_name}__{render}.png"


def make_crops(sample, meta):
    base_img = Image.open(c.RENDERS / f"{sample}__base.png").convert("RGB")
    for region_name, box in REGIONS[sample].items():
        rows = []
        for row_label, conditions in LIMIT_CONDITIONS.items():
            items = []
            for label, render in conditions:
                src = c.RENDERS / f"{sample}__{render}.png"
                dst = crop_path(sample, region_name, render)
                if not dst.exists():
                    Image.open(src).convert("RGB").crop(box).save(dst)
                items.append((condition_label(sample, label, render, meta), str(dst)))
            rows.append((row_label, items))
        make_sheet(rows, 5, FIG / f"{sample}__crops_{region_name}__limits.png",
                   f"{sample} · {region_name} · 1–5% 网格局部放大")
    # first-damage rows, split every 5 conditions to keep tiles readable
    conditions = DAMAGE_CONDITIONS[sample]
    regions_for_damage = list(REGIONS[sample].keys())
    for region_name in regions_for_damage:
        rows = []
        for r0 in range(0, len(conditions), 5):
            chunk = conditions[r0:r0 + 5]
            items = []
            for label, render in chunk:
                src = c.RENDERS / f"{sample}__{render}.png"
                dst = crop_path(sample, region_name, render)
                if not dst.exists():
                    Image.open(src).convert("RGB").crop(REGIONS[sample][region_name]).save(dst)
                items.append((condition_label(sample, label, render, meta), str(dst)))
            rows.append(("破损初现", items))
        make_sheet(rows, 5, FIG / f"{sample}__crops_{region_name}__damage.png",
                   f"{sample} · {region_name} · 绝对角度扫描与首次破损")


def main():
    all_metrics = {}
    for sample in c.SAMPLES:
        meta = load_metadata(sample)
        m = compute_metrics(sample, meta)
        all_metrics[sample] = m
        print(sample, "renders", len(m))
        make_crops(sample, meta)
    with open(c.DATA / "C04A_visual_metrics.json", "w", encoding="utf-8") as f:
        json.dump(all_metrics, f, ensure_ascii=False, indent=2)
    # CSV for quick inspection
    import csv
    with open(c.DATA / "C04A_visual_metrics.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["sample", "name", "kind", "yawAbsDeg", "pitchAbsDeg", "centralBlackPct",
                    "baseInteriorToBlackPct", "centralLostBasePct", "centralChangedPct",
                    "centralMeanAbsDiff", "hfLapVarRatio", "meanLum"])
        for sample, m in all_metrics.items():
            for name, v in m.items():
                w.writerow([sample, name, v["kind"], round(v["yawAbsDeg"], 4), round(v["pitchAbsDeg"], 4),
                            round(v["centralBlackPct"], 3), round(v["baseInteriorToBlackPct"], 3),
                            round(v["centralLostBasePct"], 3), round(v["centralChangedPct"], 3),
                            round(v["centralMeanAbsDiff"], 3), round(v["hfLapVarRatio"], 3) if v["hfLapVarRatio"] is not None else "",
                            round(v["meanLum"], 2)])


if __name__ == "__main__":
    main()
