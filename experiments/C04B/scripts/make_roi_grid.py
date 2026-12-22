"""Build a single 5-sample labeled (u,v) coordinate grid sheet for A4 ROI selection."""
from __future__ import annotations
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from c04b_common import FIGURES, RENDERS, SAMPLES, DATA, ensure_dirs

ensure_dirs()
# Remove temp _fov_*.png files in data/ if present
for p in DATA.glob("_fov_*.png"):
    p.unlink()
for p in RENDERS.glob("_smoke_*.png"):
    p.unlink()

TILE_W, TILE_H = 632, 402
COLS = 2
ROWS = 3
FONT = "C:/Windows/Fonts/msyh.ttc"
try:
    f14 = ImageFont.truetype(FONT, 14)
    f18 = ImageFont.truetype(FONT, 18)
except Exception:
    f14 = f18 = ImageFont.load_default()

canvas = Image.new("RGB", (COLS * TILE_W, ROWS * (TILE_H + 30)), (18, 20, 24))
draw = ImageDraw.Draw(canvas)

keys = list(SAMPLES.keys())
for idx, key in enumerate(keys):
    r, c = divmod(idx, COLS)
    x0, y0 = c * TILE_W, r * (TILE_H + 30)
    src = RENDERS / f"{key}__base_F0_1264x805.png"
    img = Image.open(src).convert("RGB").resize((TILE_W, TILE_H), Image.LANCZOS)
    canvas.paste(img, (x0, y0 + 28))
    draw.text((x0 + 8, y0 + 4), f"{key} (F0 1264x805)", font=f18, fill=(240, 240, 240))
    # Draw u,v grid lines at -0.5, 0, +0.5
    for val, col in [(-0.5, (255, 220, 80)), (0.0, (80, 255, 120)), (0.5, (255, 220, 80))]:
        gx = int(x0 + (val + 1) * 0.5 * TILE_W)
        gy = int(y0 + 28 + (1 - (val + 1) * 0.5) * TILE_H)
        draw.line([(gx, y0 + 28), (gx, y0 + 28 + TILE_H)], fill=col, width=1)
        draw.line([(x0, gy), (x0 + TILE_W, gy)], fill=col, width=1)
        draw.text((gx + 2, y0 + 30), f"u={val:g}", font=f14, fill=col)
        draw.text((x0 + 4, gy + 2), f"v={val:g}", font=f14, fill=col)

out = FIGURES / "c04b02_base_roi_grid.png"
canvas.save(out)
print("Saved", out)
