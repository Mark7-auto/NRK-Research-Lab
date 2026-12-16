from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import config


def _font(size=14):
    for name in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            pass
    return ImageFont.load_default()


def depth_to_gray(depth, lo, hi):
    d = np.asarray(depth, dtype=np.float32)
    lo = float(lo)
    hi = float(hi)
    if hi <= lo:
        hi = lo + 1e-6
    x = np.clip((d - lo) / (hi - lo), 0.0, 1.0)
    return (x * 255.0 + 0.5).astype(np.uint8)


def save_gray(path, arr_u8):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr_u8, mode="L").save(path)


def save_rgb(path, arr_u8):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr_u8, mode="RGB").save(path)


def save_roi_crops(run_dir, sample_id, rgb, out, rois, viz_lo, viz_hi, algo_id):
    sample_dirname = config.SAMPLE_DIRS[sample_id]
    base = Path(run_dir) / "roi_png" / sample_dirname
    rgb_dir = base / "rgb"
    rgb_dir.mkdir(parents=True, exist_ok=True)
    depth_dir = base / algo_id
    depth_dir.mkdir(parents=True, exist_ok=True)
    for roi in rois:
        x0, y0, x1, y1 = roi["box_xyxy"]
        rgb_crop = rgb[y0:y1, x0:x1]
        save_rgb(rgb_dir / f"{roi['roi_id']}.png", rgb_crop)
        d_crop = out[y0:y1, x0:x1]
        save_gray(depth_dir / f"{roi['roi_id']}.png", depth_to_gray(d_crop, viz_lo, viz_hi))


def _thumb(path, size=240):
    with Image.open(path) as im:
        im = im.convert("RGB")
        return im.resize((size, size), Image.Resampling.LANCZOS)


def compose_edge_comparison(run_dir, params, out_path, thumb=240):
    run_dir = Path(run_dir)
    pad = 6
    label_h = 22
    header_h = 30
    cols = ["RGB"] + config.ALGORITHM_IDS
    ncols = len(cols)
    row_ids = []
    for sid in config.SAMPLE_IDS:
        for roi in params["samples"][sid]["rois"]:
            row_ids.append((sid, roi["roi_id"], roi["focus"]))
    width = pad + ncols * (thumb + pad)
    height = header_h + len(row_ids) * (label_h + thumb + pad) + pad
    sheet = Image.new("RGB", (width, height), (16, 16, 20))
    draw = ImageDraw.Draw(sheet)
    f = _font(14)
    small = _font(12)
    for j, c in enumerate(cols):
        x = pad + j * (thumb + pad)
        draw.text((x + 4, 6), c, fill=(230, 230, 235), font=f)
    y = header_h
    for sid, roi_id, focus in row_ids:
        sample_dir = config.SAMPLE_DIRS[sid]
        label = f"{sid} {sample_dir} / {roi_id} — {focus}"
        draw.text((pad, y + 3), label[:110], fill=(225, 225, 230), font=small)
        y += label_h
        x = pad
        rgb_path = run_dir / "roi_png" / sample_dir / "rgb" / f"{roi_id}.png"
        if rgb_path.exists():
            sheet.paste(_thumb(rgb_path, thumb), (x, y))
        x += thumb + pad
        for aid in config.ALGORITHM_IDS:
            dp = run_dir / "roi_png" / sample_dir / aid / f"{roi_id}.png"
            if dp.exists():
                sheet.paste(_thumb(dp, thumb), (x, y))
            x += thumb + pad
        y += thumb + pad
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return out_path


def compose_reprojection_contact_sheet(repro_dir, params, out_path, thumb_w=224):
    repro_dir = Path(repro_dir)
    keys = []
    for sid in config.SAMPLE_IDS:
        sample_dir = config.SAMPLE_DIRS[sid]
        for method in params["reproject"].get("methods", []):
            keys.append((sid, sample_dir, method))
    views = params["reproject"]["views_deg"]
    cols = [f"{v:+.0f}deg" if v != 0 else "0deg" for v in views]
    pad = 4
    label_h = 20
    header_h = 26
    thumb_h = int(round(thumb_w * 9 / 16))
    width = pad + len(cols) * (thumb_w + pad)
    height = header_h + len(keys) * (label_h + thumb_h + pad) + pad
    sheet = Image.new("RGB", (width, height), (16, 16, 20))
    draw = ImageDraw.Draw(sheet)
    f = _font(12)
    for j, c in enumerate(cols):
        draw.text((pad + j * (thumb_w + pad) + 3, 5), c, fill=(230, 230, 235), font=f)
    y = header_h
    for sid, sample_dir, method in keys:
        draw.text((pad, y + 2), f"{sid} {sample_dir} | {method}", fill=(225, 225, 230), font=f)
        y += label_h
        for j, v in enumerate(views):
            vn = f"view_{v:+.0f}".replace("+0", "0") if v != 0 else "view_0"
            p = repro_dir / "views" / sample_dir / method / vn / "rgb.png"
            if p.exists():
                with Image.open(p) as im:
                    im = im.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
                    sheet.paste(im, (pad + j * (thumb_w + pad), y))
        y += thumb_h + pad
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return out_path


def compose_hole_analysis(repro_dir, params, out_path, thumb_w=384):
    repro_dir = Path(repro_dir)
    keys = []
    for sid in config.SAMPLE_IDS:
        sample_dir = config.SAMPLE_DIRS[sid]
        for method in params["reproject"].get("methods", []):
            keys.append((sid, sample_dir, method))
    views = [-4.0, 0.0, 4.0]
    pad = 4
    label_h = 20
    header_h = 26
    thumb_h = int(round(thumb_w * 9 / 16))
    width = pad + len(views) * (thumb_w + pad)
    height = header_h + len(keys) * (label_h + thumb_h + pad) + pad
    sheet = Image.new("RGB", (width, height), (16, 16, 20))
    draw = ImageDraw.Draw(sheet)
    f = _font(12)
    for j, v in enumerate(views):
        draw.text((pad + j * (thumb_w + pad) + 3, 5), f"{v:+.0f}deg holes", fill=(230, 230, 235), font=f)
    y = header_h
    for sid, sample_dir, method in keys:
        draw.text((pad, y + 2), f"{sid} {sample_dir} | {method}", fill=(225, 225, 230), font=f)
        y += label_h
        for j, v in enumerate(views):
            vn = "view_0" if v == 0 else f"view_{v:+.0f}"
            p = repro_dir / "views" / sample_dir / method / vn / "holes.png"
            if p.exists():
                with Image.open(p) as im:
                    im = im.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
                    sheet.paste(im, (pad + j * (thumb_w + pad), y))
        y += thumb_h + pad
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return out_path
