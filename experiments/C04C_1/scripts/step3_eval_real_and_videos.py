"""Step 3: Evaluate P0, P1, P2_ext, P2_tex, P2_wide, and P3 on ALL real WebGL2 captures
(C04A portrait L5, C04A macro R3, C04B_1 kayak 800x360 R3, and 5 models @ 360x792),
generate 1:1 zoom crops, defect/source maps, worst-case gallery, timing/memory breakdown,
and 3 side-by-side H.264 MP4 videos (hold, reversal, recenter).
"""
from __future__ import annotations

import csv
import json
import math
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont

from c04c_common import (
    CROPS, DATA, DEVICE, FIGURES, LOGS, MASKS, RENDERS, SAMPLES, VIDEOS,
    PlyDepthAnisoProxy, ensure_dirs, json_safe, srgb_to_linear_np,
)
from c04c_repair import (
    DEF_COVERED_STRETCH, DEF_NEAR_TRANSP_HOLE, DEF_OUTER_BOUNDARY, DEF_SEMI_TRANSP_BLEND,
    SRC_ESTIMATED, SRC_ORIGINAL, SRC_REPROJECTED, SRC_UNREPAIRED,
    P3HistoryCache, classify_defects, colorize_defect_map, colorize_source_map,
    extract_matte_linear, repair_frame,
)

FFMPEG = r"G:\NRK-Spatial\tools\ffmpeg-win-x86_64-v7.1.exe"
FONT = "C:/Windows/Fonts/msyh.ttc"
try:
    F13 = ImageFont.truetype(FONT, 13)
    F15 = ImageFont.truetype(FONT, 15)
    F18 = ImageFont.truetype(FONT, 18)
except Exception:
    F13 = F15 = F18 = ImageFont.load_default()


def load_bundle(tag: str):
    p0 = np.asarray(Image.open(RENDERS / f"{tag}__p0.png").convert("RGB"))
    blk = np.asarray(Image.open(MASKS / f"{tag}__blk.png").convert("RGB"))
    mag = np.asarray(Image.open(MASKS / f"{tag}__mag.png").convert("RGB"))
    return p0, blk, mag


def luma_u8(arr: np.ndarray) -> np.ndarray:
    a = arr.astype(np.float32)
    return 0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]


def make_1to1_strip(title: str, panels: List[tuple[str, np.ndarray]], out_path: Path):
    h = max(p.shape[0] for _, p in panels)
    w_tot = sum(p.shape[1] + 8 for _, p in panels) + 8
    im = Image.new("RGB", (w_tot, h + 62), (16, 18, 22))
    d = ImageDraw.Draw(im)
    d.text((10, 6), title, font=F18, fill=(242, 244, 248))
    x = 8
    for lbl, arr in panels:
        im.paste(Image.fromarray(arr), (x, 54))
        d.rectangle([x, 54, x + arr.shape[1] - 1, 54 + arr.shape[0] - 1], outline=(70, 76, 86))
        d.text((x + 4, 32), lbl, font=F13, fill=(220, 225, 232))
        x += arr.shape[1] + 8
    im.save(out_path)
    print("Saved 1:1 crop figure:", out_path.name, im.size)


def make_grid_sheet(title: str, rows: List[tuple[str, List[tuple[str, np.ndarray]]]], out_path: Path, tile=(210, 420)):
    nrows = len(rows)
    ncols = max(len(r[1]) for r in rows)
    W = 160 + ncols * (tile[0] + 6)
    H = 44 + nrows * (tile[1] + 38)
    im = Image.new("RGB", (W, H), (16, 18, 22))
    d = ImageDraw.Draw(im)
    d.text((12, 8), title, font=F18, fill=(242, 244, 248))
    for ri, (rlbl, items) in enumerate(rows):
        y = 44 + ri * (tile[1] + 38)
        d.text((8, y + 10), rlbl, font=F15, fill=(255, 225, 140))
        for ci, (lbl, arr) in enumerate(items):
            x = 160 + ci * (tile[0] + 6)
            pic = Image.fromarray(arr)
            pic.thumbnail(tile, Image.LANCZOS)
            im.paste(pic, (x + (tile[0] - pic.width) // 2, y + (tile[1] - pic.height) // 2))
            d.rectangle([x, y, x + tile[0] - 1, y + tile[1] - 1], outline=(58, 62, 70))
            d.text((x + 4, y + tile[1] + 4), lbl, font=F13, fill=(222, 226, 232))
    im.save(out_path)
    print("Saved figure:", out_path.name, im.size)


def seam_boundary_jump_proxy(rgb_u8: np.ndarray, hole_mask: np.ndarray) -> float:
    """Real-image no-GT proxy: mean luminance jump across inner/outer edge of repaired hole boundary."""
    if not hole_mask.any():
        return 0.0
    lum = luma_u8(rgb_u8)
    pad_m = np.pad(hole_mask, 1, mode="constant", constant_values=False)
    pad_l = np.pad(lum, 1, mode="edge")
    diffs = []
    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        nm = pad_m[1 + dy:1 + dy + hole_mask.shape[0], 1 + dx:1 + dx + hole_mask.shape[1]]
        cross = hole_mask & (~nm)
        if cross.any():
            diffs.append(np.abs(lum[cross] - pad_l[1 + dy:1 + dy + hole_mask.shape[0], 1 + dx:1 + dx + hole_mask.shape[1]][cross]))
    return float(np.concatenate(diffs).mean()) if diffs else 0.0


def pick_blend_space(cs_audit: Dict[str, Any]) -> str:
    # Choose whichever space had lower mean error across captured multi-background semi-transparent pixels
    s_errs = [v.get("meanErrSrgb", 1.0) for v in cs_audit.values()]
    l_errs = [v.get("meanErrLin", 1.0) for v in cs_audit.values()]
    if s_errs and l_errs and float(np.mean(l_errs)) <= float(np.mean(s_errs)):
        return "linear"
    return "srgb"


def main() -> None:
    ensure_dirs()
    man = json.loads((DATA / "c04c_capture_manifest.json").read_text(encoding="utf-8"))
    cs_audit = man.get("colorSpaceAudit", {})
    blend_space = pick_blend_space(cs_audit)
    print(f"Detected WebGL2 blending space from triple/quad clear audit: {blend_space}")

    proxies: Dict[str, PlyDepthAnisoProxy] = {k: PlyDepthAnisoProxy(k) for k in SAMPLES}
    result_rows: List[Dict[str, Any]] = []
    timings: List[Dict[str, Any]] = []

    # Cache base captures for P3 center reprojection keyed by (sample, width, height)
    base_lookup: Dict[tuple[str, int, int], Dict[str, Any]] = {}
    for cap in man["captures"]:
        if cap["kind"] == "base":
            base_lookup[(cap["sample"], cap["width"], cap["height"])] = cap

    saved_panels: Dict[str, Dict[str, np.ndarray]] = {}
    worst_pool = []

    for cap in man["captures"]:
        if cap["kind"] == "base":
            continue
        s = cap["sample"]
        w, h, hf = cap["width"], cap["height"], cap["horizontalFov"]
        p0, blk, mag = load_bundle(cap["tag"])
        proxy = proxies[s]
        dmaps = proxy.render_maps(cap["pose"], w, h, hf)

        # Build P3 center cache from corresponding base_zero frame (STRICTLY ORIGINAL pixels!)
        cache = P3HistoryCache()
        bcap = base_lookup.get((s, w, h))
        if bcap is not None:
            bp0, bblk, bmag = load_bundle(bcap["tag"])
            bdm = proxy.render_maps(bcap["pose"], w, h, bcap["horizontalFov"])
            repair_frame("P3", bp0, bblk, bmag, bcap["pose"], w, h, bcap["horizontalFov"], bdm, cache=cache, frame_idx=0, blend_space=blend_space, is_center_frame=True)

        # Measure real defect mask once for seam jump proxy
        p0_lin, _, alpha_t, _ = extract_matte_linear(p0, blk, mag, blend_space)
        d_info = classify_defects(alpha_t, p0_lin, torch.from_numpy(dmaps["z_near"]).to(DEVICE), torch.from_numpy(dmaps["aniso_max"]).to(DEVICE), torch.from_numpy(dmaps["proj_rad"]).to(DEVICE))
        hole_np = d_info["hole_bin"].cpu().numpy()

        panels_this = {"P0": p0, "defect": colorize_defect_map(d_info["defect_map"].cpu().numpy())}
        for method in ("P0", "P1", "P2_ext", "P2_tex", "P2_wide", "P3"):
            res = repair_frame(method, p0, blk, mag, cap["pose"], w, h, hf, dmaps, cache=(cache if method == "P3" else None), frame_idx=1, blend_space=blend_space)
            # Lossless check for untouched reliable ORIGINAL pixels in P3/P2
            if method == "P0":
                assert np.array_equal(res["rgb_u8"], p0)
            s_jump = seam_boundary_jump_proxy(res["rgb_u8"], hole_np)
            st_d = d_info["stats"]
            st_s = res["source_stats"]
            # Check how many non-defect pixels (defect == 0) were touched — MUST be 0!
            orig_ok_mask = d_info["defect_map"].cpu().numpy() == 0
            hc_mod = int((np.abs(res["rgb_u8"].astype(np.int16) - p0.astype(np.int16)).max(axis=-1)[orig_ok_mask] > 0).sum())
            assert hc_mod == 0, f"Reliable pixel modified on {cap['tag']}/{method}: {hc_mod}"

            row = {
                "group": cap["group"],
                "sample": s,
                "tag": cap["tag"],
                "kind": cap["kind"],
                "viewport": f"{w}x{h}",
                "method": method,
                "blend_space": blend_space,
                "near_transp_hole_pct": round(st_d["near_transp_hole_pct"], 3),
                "semi_transp_blend_pct": round(st_d["semi_transp_blend_pct"], 3),
                "covered_stretch_pct": round(st_d["covered_stretch_pct"], 3),
                "outer_boundary_pct": round(st_d["outer_boundary_pct"], 3),
                "hole_narrow_pct": round(st_d["hole_narrow_pct"], 3),
                "hole_medium_pct": round(st_d["hole_medium_pct"], 3),
                "hole_wide_pct": round(st_d["hole_wide_pct"], 3),
                "hole_very_wide_pct": round(st_d["hole_very_wide_pct"], 3),
                "seam_luma_jump_255": round(s_jump, 3),
                "src_original_pct": round(st_s["original_pct"], 3),
                "src_reprojected_pct": round(st_s["reprojected_pct"], 3),
                "src_estimated_pct": round(st_s["estimated_pct"], 3),
                "src_unrepaired_pct": round(st_s["unrepaired_pct"], 3),
                "high_conf_mod_count": hc_mod,
                "render_ms": round(cap["renderMs"], 2),
                "read_ms": round(cap["readMs"], 2),
                "depth_ms": round(dmaps["ms"], 2),
                "repair_ms": round(res["repair_ms"], 2),
            }
            result_rows.append(row)
            panels_this[method] = res["rgb_u8"]
            if method == "P3":
                panels_this["P3_src"] = colorize_source_map(res["source_map"])
            if method == "P2_wide":
                panels_this["P2_wide_src"] = colorize_source_map(res["source_map"])
            if method == "P3" and cap["group"] in ("repro_c04a", "repro_c04b1", "mobile_360x792"):
                worst_pool.append((st_s["unrepaired_pct"] + st_d["covered_stretch_pct"], cap["tag"], p0, res["rgb_u8"], colorize_source_map(res["source_map"])))

        saved_panels[cap["tag"]] = panels_this

    # Save exact 1:1 pixel zoom crops for the 3 iconic historical seam reproductions!
    # 1. Portrait L5 shoulder & hair ornament (1264x805)
    ptag = "repro_portrait_1264x805__L5"
    if ptag in saved_panels:
        p = saved_panels[ptag]
        y0, x0, ch, cw = 265, 670, 300, 300
        make_1to1_strip(
            "1:1 放大对照 · C04A test_10_portrait 左移 5° 肩部/手臂/背景缝 (1264×805)",
            [
                ("P0 原版", p["P0"][y0:y0+ch, x0:x0+cw]),
                ("P1 邻域加权", p["P1"][y0:y0+ch, x0:x0+cw]),
                ("P2_ext 背景延展", p["P2_ext"][y0:y0+ch, x0:x0+cw]),
                ("P2_tex 纹理匹配", p["P2_tex"][y0:y0+ch, x0:x0+cw]),
                ("P3 实验版", p["P3"][y0:y0+ch, x0:x0+cw]),
                ("P3 来源图", p["P3_src"][y0:y0+ch, x0:x0+cw]),
                ("4类缺陷图", p["defect"][y0:y0+ch, x0:x0+cw]),
            ],
            FIGURES / "c04c_1to1_portrait_L5_hair_shoulder.png",
        )
        # Also dark hair protection crop (top-center-right dark hair!)
        y0h, x0h = 0, 1020
        make_1to1_strip(
            "1:1 暗发与真实黑色保护校验 · test_10_portrait 左移 5° 头发区",
            [
                ("P0 原版", p["P0"][y0h:y0h+240, x0h:x0h+240]),
                ("P2_ext", p["P2_ext"][y0h:y0h+240, x0h:x0h+240]),
                ("P3 实验版", p["P3"][y0h:y0h+240, x0h:x0h+240]),
                ("P3 来源图", p["P3_src"][y0h:y0h+240, x0h:x0h+240]),
                ("4类缺陷图", p["defect"][y0h:y0h+240, x0h:x0h+240]),
            ],
            FIGURES / "c04c_1to1_portrait_dark_hair_protection.png",
        )

    # 2. Macro R3 pine needles & broken branch (1264x805)
    mtag = "repro_macro_1264x805__R3"
    if mtag in saved_panels:
        p = saved_panels[mtag]
        y0, x0, ch, cw = 80, 245, 300, 300
        make_1to1_strip(
            "1:1 放大对照 · C04A test_02_macro 右移 3° 针叶与断枝缝 (1264×805)",
            [
                ("P0 原版", p["P0"][y0:y0+ch, x0:x0+cw]),
                ("P1 邻域加权", p["P1"][y0:y0+ch, x0:x0+cw]),
                ("P2_ext 背景延展", p["P2_ext"][y0:y0+ch, x0:x0+cw]),
                ("P2_tex 纹理匹配", p["P2_tex"][y0:y0+ch, x0:x0+cw]),
                ("P3 实验版", p["P3"][y0:y0+ch, x0:x0+cw]),
                ("P3 来源图", p["P3_src"][y0:y0+ch, x0:x0+cw]),
                ("4类缺陷图", p["defect"][y0:y0+ch, x0:x0+cw]),
            ],
            FIGURES / "c04c_1to1_macro_R3_needles.png",
        )

    # 3. Kayak 800x360 right 3% wide border (10.55% T0 vs 1.64% T4)
    ktag = "repro_kayak_800x360__T0_R3"
    if ktag in saved_panels:
        p = saved_panels[ktag]
        # Full left edge strip 1:1 (first 220px wide x 360 tall)
        x0 = 220
        make_1to1_strip(
            "1:1 宽边界对照 · C04B_1 heic_portrait 800×360 右移 3% (左侧 220px 宽边界)",
            [
                ("P0 原版", p["P0"][:, :x0]),
                ("P2_ext (≤28px)", p["P2_ext"][:, :x0]),
                ("P2_wide (≤48px低频)", p["P2_wide"][:, :x0]),
                ("P3 实验版", p["P3"][:, :x0]),
                ("P2_wide 来源图", p["P2_wide_src"][:, :x0]),
                ("4类缺陷图", p["defect"][:, :x0]),
            ],
            FIGURES / "c04c_1to1_kayak_800x360_wide_border.png",
        )

    # 4. Five-model 360x792 portrait stress overview (manual_R5 + joy_strafe_push)
    rows_360 = []
    for s in SAMPLES:
        t = f"p360_{s}__manual_R5"
        if t in saved_panels:
            p = saved_panels[t]
            rows_360.append((s[:14], [("P0 手动右5°", p["P0"]), ("P1", p["P1"]), ("P2_ext", p["P2_ext"]), ("P3 实验", p["P3"]), ("P3 来源图", p["P3_src"]), ("4类缺陷图", p["defect"])]))
    if rows_360:
        make_grid_sheet("360×792 竖屏五模型手动右拖 5° 断层修补总览", rows_360, FIGURES / "c04c_360x792_5models_manual_R5.png", tile=(160, 352))

    # 5. Worst-case gallery (highest unrepaired + covered stretch)
    worst_pool.sort(key=lambda x: -x[0])
    wrows = [("最差 Top 4", [])]
    for score, tag, p0i, p3i, src_i in worst_pool[:2]:
        wrows[0][1].append((f"{tag[:20]}\nP0", p0i))
        wrows[0][1].append((f"{tag[:20]}\nP3 (红=未修)", p3i))
        wrows[0][1].append((f"来源图", src_i))
    make_grid_sheet("C-04C 最差案例（高未修边界 / 高拉伸保留原图）", wrows, FIGURES / "c04c_worst_cases_gallery.png", tile=(220, 310))

    # 6. Process 3 continuous sequences with P3 real-time cache -> flicker, round-trip diff, and 3 side-by-side MP4s!
    seq_summaries = {}
    for seq_name, sinfo in man["sequences"].items():
        s, w, h, hf = sinfo["sample"], sinfo["width"], sinfo["height"], sinfo["horizontalFov"]
        proxy = proxies[s]
        cache = P3HistoryCache()
        tmp_dir = DATA / f"_tmp_{seq_name}"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        prev_p0 = prev_p3 = None
        f0_p0 = f0_p3 = None
        p0_flick, p3_flick = [], []
        src_rep_list, src_est_list, src_unrep_list = [], [], []
        total_rep_ms, total_dep_ms = [], []

        from motion_check import compare
        prev = None
        metrics = []
        for fr in sinfo["frames"]:
            p0, blk, mag = load_bundle(fr["tag"])
            dm = proxy.render_maps(fr["pose"], w, h, hf)
            total_dep_ms.append(dm["ms"])
            res = repair_frame("P3", p0, blk, mag, fr["pose"], w, h, hf, dm, cache=cache, frame_idx=fr["idx"], blend_space=blend_space, is_center_frame=(fr["idx"] == 0))
            total_rep_ms.append(res["repair_ms"])
            p3 = res["rgb_u8"]
            now = (fr["pose"], dm["z_near"], p0, p3, res["source_map"])
            if prev is not None:
                metrics.append(compare(prev, now, hf))
            prev = now
            src_rgb = colorize_source_map(res["source_map"])
            src_rep_list.append(res["source_stats"]["reprojected_pct"])
            src_est_list.append(res["source_stats"]["estimated_pct"])
            src_unrep_list.append(res["source_stats"]["unrepaired_pct"])

            if fr["idx"] == 0:
                f0_p0, f0_p3 = p0.copy(), p3.copy()
            if prev_p0 is not None:
                p0_flick.append(float(np.abs(p0.astype(np.float32) - prev_p0.astype(np.float32)).mean()))
                p3_flick.append(float(np.abs(p3.astype(np.float32) - prev_p3.astype(np.float32)).mean()))
            prev_p0, prev_p3 = p0, p3

            # Compose side-by-side frame (P0 | P3 | Source Map strip scaled to same height)
            gap = 8
            # Downscale source map to 1/3 width for compact 3-pane composition if wide
            sw = max(160, w // 3)
            src_pic = np.asarray(Image.fromarray(src_rgb).resize((sw, h), Image.NEAREST))
            cw = w * 2 + sw + gap * 4
            # Make even dimensions for libx264 yuv420p!
            cw_e = cw if cw % 2 == 0 else cw + 1
            ch_e = (h + 52) if (h + 52) % 2 == 0 else (h + 53)
            canvas = Image.new("RGB", (cw_e, ch_e), (14, 16, 21))
            cd = ImageDraw.Draw(canvas)
            canvas.paste(Image.fromarray(p0), (gap, 44))
            canvas.paste(Image.fromarray(p3), (gap * 2 + w, 44))
            canvas.paste(Image.fromarray(src_pic), (gap * 3 + w * 2, 44))
            phase = "Start" if fr["idx"] < 12 else ("Hold1" if fr["idx"] < 20 else ("Reverse" if fr["idx"] < 34 else ("Hold2" if fr["idx"] < 40 else "Recenter")))
            cd.text((gap, 6), f"{seq_name} | {phase} | frame {fr['idx']+1}/48 | P0 原版 vs C-04C P3 vs 来源图(青=重投影 黄=估色 红=未修)", font=F15, fill=(242, 244, 248))
            cd.text((gap, 26), "P0 原版 (无修补)", font=F13, fill=(255, 200, 130))
            cd.text((gap * 2 + w, 26), f"P3 实验 (重投{res['source_stats']['reprojected_pct']:.1f}% 估色{res['source_stats']['estimated_pct']:.1f}% 未修{res['source_stats']['unrepaired_pct']:.1f}%)", font=F13, fill=(130, 225, 255))
            cd.text((gap * 3 + w * 2, 26), "来源图", font=F13, fill=(200, 206, 216))
            canvas.save(tmp_dir / f"frame_{fr['idx']:04d}.jpg", quality=92)

        mp4_path = VIDEOS / f"{seq_name}__P0_vs_P3.mp4"
        subprocess.run([
            FFMPEG, "-y", "-framerate", "12", "-i", str(tmp_dir / "frame_%04d.jpg"),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", str(mp4_path),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # Clean temp JPG frames inside data/
        for jp in tmp_dir.glob("*.jpg"):
            jp.unlink()
        tmp_dir.rmdir()

        # Same-pose round-trip diff (frame 47 recenter back at 0° vs frame 0)
        rt_diff_p0 = float(np.abs(prev_p0.astype(np.float32) - f0_p0.astype(np.float32)).mean())
        rt_diff_p3 = float(np.abs(prev_p3.astype(np.float32) - f0_p3.astype(np.float32)).mean())
        (DATA / (seq_name+"_motion.json")).write_text(json.dumps(metrics, indent=2))
        seq_summaries[seq_name] = {
            "sample": s, "viewport": f"{w}x{h}", "frames": 48, "fps": 12,
            "mp4": str(mp4_path), "bytes": mp4_path.stat().st_size,
            "p0_temporal_mad_mean": round(float(np.mean(p0_flick)), 3),
            "p3_temporal_mad_mean": round(float(np.mean(p3_flick)), 3),
            "roundtrip_0deg_diff_p0": round(rt_diff_p0, 3),
            "roundtrip_0deg_diff_p3": round(rt_diff_p3, 3),
            "max_reprojected_pct": round(float(max(src_rep_list)), 3),
            "mean_estimated_pct": round(float(np.mean(src_est_list)), 3),
            "mean_unrepaired_pct": round(float(np.mean(src_unrep_list)), 3),
            "depth_ms_mean": round(float(np.mean(total_dep_ms)), 2),
            "repair_ms_mean": round(float(np.mean(total_rep_ms)), 2),
        }
        print(f"[Video] {mp4_path.name}: {mp4_path.stat().st_size // 1024} KB | rt_diff P0={rt_diff_p0:.3f} P3={rt_diff_p3:.3f} | dep={np.mean(total_dep_ms):.1f}ms rep={np.mean(total_rep_ms):.1f}ms")

    # Save CUDA VRAM peak & outputs
    vram_mb = float(torch.cuda.max_memory_allocated() / (1024 * 1024)) if torch.cuda.is_available() else 0.0
    out_csv = DATA / "c04c_real_results.csv"
    with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(result_rows[0].keys()))
        w.writeheader()
        w.writerows(result_rows)
    (DATA / "c04c_seq_and_perf.json").write_text(json.dumps(json_safe({
        "blend_space": blend_space,
        "color_space_audit": cs_audit,
        "device": str(DEVICE),
        "cuda_peak_vram_mb": round(vram_mb, 1),
        "sequences": seq_summaries,
    }), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(result_rows)} real evaluation rows. Peak CUDA VRAM={vram_mb:.1f} MB")


if __name__ == "__main__":
    main()
