"""Additional atlas/source-map/layers summary figures and video decode verification for C-04N."""
from __future__ import annotations

import json
import subprocess

from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from isolation import C04N_DIR, FFMPEG_PATH, IDS, SPLITS, IsolatedSequenceReader

_CJK_FONT = None
for _fp in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
    if Path(_fp).exists():
        _CJK_FONT = ImageFont.truetype(_fp, 15)
        break


def label_tile(im: np.ndarray, title: str, size=(420, 560)) -> np.ndarray:
    c = np.array(Image.fromarray(im).resize(size, Image.Resampling.BILINEAR))
    out = np.full((size[1] + 28, size[0], 3), 20, np.uint8)
    out[28:] = c
    p = Image.fromarray(out)
    ImageDraw.Draw(p).text((8, 5), title, fill=(240, 242, 246), font=_CJK_FONT)
    return np.array(p)


def make_source_maps():
    rows = []
    for k in IDS:
        seq = IsolatedSequenceReader(k)
        center = seq[SPLITS[k]["center"]]
        m = np.load(C04N_DIR / "data" / f"{k}_M.npz")
        n = np.load(C04N_DIR / "data" / f"{k}_N.npz")
        m_vis = center.copy()
        n_vis = center.copy()
        src_vis = (center.astype(np.float32) * 0.42).astype(np.uint8)
        line_vis = center.copy()
        for li in reversed(range(len(m["depth"]))):
            m_vis[m["wt"][li] > 0.25] = m["color"][li][m["wt"][li] > 0.25]
            n_vis[n["wt"][li] > 0.25] = n["color"][li][n["wt"][li] > 0.25]
            src_vis[n["types"][li] == 1] = (35, 220, 130)   # real donor
            src_vis[n["types"][li] == 2] = (245, 190, 40)   # barrier-safe gap
            src_vis[n["refused_mask"][li]] = (225, 65, 65)  # refused
            line_vis[n["struct_lines_mask"][li]] = (0, 230, 255)
        row = np.hstack([
            label_tile(center, f"{k} {SPLITS[k]['name']} 中心帧", (288, 384)),
            label_tile(m_vis, f"{k} M隔离图集", (288, 384)),
            label_tile(n_vis, f"{k} N保护图集", (288, 384)),
            label_tile(src_vis, f"{k} 来源(绿实黄隙红拒)", (288, 384)),
            label_tile(line_vis, f"{k} 一致直线屏障", (288, 384)),
        ])
        rows.append(row)
        # Save per-sample full-res source map board
        Image.fromarray(row).save(C04N_DIR / "figures" / f"{k}_atlas_sources.png")
    Image.fromarray(np.vstack(rows)).save(C04N_DIR / "figures" / "all_samples_atlas_sources.png")
    print("Saved atlas source maps.")


def verify_videos():
    expected = {
        "4_adaptive_M_vs_N.mp4": 64,
        "4_adaptive_base_M_N.mp4": 64,
        "4_8_M_vs_N.mp4": 64,
        "14_14_M_vs_N.mp4": 48,
    }
    report = {}
    for name, exp_n in expected.items():
        path = C04N_DIR / "videos" / name
        assert path.exists(), f"Missing video: {path}"
        raw = subprocess.check_output(
            [str(FFMPEG_PATH), "-v", "error", "-xerror", "-i", str(path), "-vf", "scale=72:96", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
        )
        count = len(raw) // (72 * 96 * 3)
        assert count == exp_n, f"Frame count mismatch for {name}: got {count}, expected {exp_n}"
        report[name] = {"frames": count, "bytes": int(path.stat().st_size), "decode_ok": True}
    (C04N_DIR / "logs" / "video_decode.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Video decode verified:", report)


if __name__ == "__main__":
    make_source_maps()
    verify_videos()
