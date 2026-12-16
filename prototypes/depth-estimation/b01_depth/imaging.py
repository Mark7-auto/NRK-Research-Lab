"""Image loading, EXIF handling, depth normalization and review image export."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

DEPTH_DIRECTION = "larger = nearer (relative inverse depth; not metric)"
HEADER_H = 40
_COLOR_STOPS = (
    (0.00, (8, 12, 60)),
    (0.25, (0, 96, 170)),
    (0.50, (0, 180, 180)),
    (0.75, (255, 200, 60)),
    (1.00, (255, 250, 220)),
)


def sha256_file(path: str | Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def load_rgb_with_exif(path: str | Path):
    """Return RGB image transposed per EXIF, raw size, oriented size and orientation."""
    path = Path(path)
    try:
        with Image.open(path) as im:
            raw_w, raw_h = im.size
            orientation = int(im.getexif().get(274, 1) or 1)
            img = ImageOps.exif_transpose(im)
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.load()
            oriented_w, oriented_h = img.size
    except Exception as exc:
        raise ValueError(f"invalid or unreadable image: {path}: {exc}") from exc
    return img, raw_w, raw_h, orientation, oriented_w, oriented_h


def _color_lut() -> np.ndarray:
    stops = np.array([s[0] for s in _COLOR_STOPS], dtype=np.float32)
    lut = np.zeros((256, 3), dtype=np.float32)
    xs = np.linspace(0.0, 1.0, 256, dtype=np.float32)
    for c in range(3):
        ys = np.array([s[1][c] for s in _COLOR_STOPS], dtype=np.float32)
        lut[:, c] = np.interp(xs, stops, ys)
    return np.clip(np.rint(lut), 0, 255).astype(np.uint8)


COLOR_LUT = _color_lut()


def normalize_depth(depth: np.ndarray, low_pct: float = 1.0, high_pct: float = 99.0):
    arr = np.asarray(depth, dtype=np.float32)
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        raise ValueError("depth contains no finite values")
    lo = float(np.percentile(finite, low_pct))
    hi = float(np.percentile(finite, high_pct))
    fallback = False
    if not (np.isfinite(lo) and np.isfinite(hi)) or hi <= lo:
        lo, hi = float(finite.min()), float(finite.max())
        fallback = True
    if hi <= lo:
        hi = lo + 1e-6
    norm = np.clip((arr - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)
    meta = {
        "method": "per-sample percentile clipping and linear min-max mapping",
        "low_percentile": low_pct,
        "high_percentile": high_pct,
        "low_value": lo,
        "high_value": hi,
        "fallback_minmax_used": fallback,
        "direction": DEPTH_DIRECTION,
        "gray_mapping": "8-bit, 0 = low clipped depth (far), 255 = high clipped depth (near)",
        "color_mapping": "fixed 256-entry LUT, dark blue = far, warm/white = near",
        "uint16_mapping": "0 = low clipped depth (far), 65535 = high clipped depth (near)",
    }
    return norm, meta


def _font(size: int):
    for name in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            pass
    return ImageFont.load_default()


def save_visualizations(
    sample_dir: Path,
    sample_id: str,
    original_rgb: Image.Image,
    aligned_depth: np.ndarray,
    norm_meta: dict,
    extra_header: str = "",
) -> dict:
    sample_dir.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(aligned_depth, dtype=np.float32)
    lo, hi = norm_meta["low_value"], norm_meta["high_value"]
    norm = np.clip((arr - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)

    gray8 = np.rint(norm * 255.0).astype(np.uint8)
    u16 = np.rint(norm * 65535.0).astype(np.uint16)
    idx = np.rint(norm * 255.0).astype(np.uint8)
    color = COLOR_LUT[idx]

    files = {}
    p = sample_dir / "depth_16bit.png"
    Image.fromarray(u16).save(p)
    files[p.name] = p.stat().st_size
    p = sample_dir / "depth_gray.png"
    Image.fromarray(gray8, mode="L").save(p)
    files[p.name] = p.stat().st_size
    p = sample_dir / "depth_color.png"
    Image.fromarray(color, mode="RGB").save(p)
    files[p.name] = p.stat().st_size

    w, h = original_rgb.size
    header = HEADER_H
    canvas = Image.new("RGB", (w * 3, h + header), (12, 12, 14))
    draw = ImageDraw.Draw(canvas)
    title = (
        f"{sample_id} | oriented {w}x{h} | gray: bright=near | color: warm=near"
        + (f" | {extra_header}" if extra_header else "")
    )
    draw.text((10, 10), title, fill=(230, 230, 230), font=_font(20))
    canvas.paste(original_rgb, (0, header))
    canvas.paste(Image.fromarray(gray8, mode="L").convert("RGB"), (w, header))
    canvas.paste(Image.fromarray(color, mode="RGB"), (w * 2, header))
    p = sample_dir / "comparison.png"
    canvas.save(p)
    files[p.name] = p.stat().st_size
    return files
