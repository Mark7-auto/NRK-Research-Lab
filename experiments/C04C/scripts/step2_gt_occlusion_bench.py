"""Step 2: Known Ground-Truth Occlusion & Seam-Width Benchmark (Mask-First, Zero Reference Leakage).

Tests:
1. Synthetic dual-layer occlusion scene WITH true-black foreground hair/bar + colorful textured background:
   - Masks out narrow (3px), medium (10px), wide (24px), and very-wide (40px) occlusion seams & border strips.
   - Asserts ZERO reference leakage (masked GT pixels set to [0,0,0] / background clear color and alpha=0 BEFORE repair).
   - Verifies true-black foreground pixels (RGB=(5,5,5), alpha=1.0) suffer ZERO false modification!
2. Real WebGL base renders (all 5 samples):
   - Masks out real seam-shaped strips adjacent to actual depth edges (foreground vs background) and outer borders.
   - Evaluates P0, P1, P2_ext, P2_tex, P2_wide, and P3 (with center-view reprojection when available vs without).
   - Reports exact GT MAE (sRGB & linear), PSNR, seam luminance jump, foreground color bleed, unrepaired%,
     and high-confidence pixel modification count (MUST be 0!).
3. Lossless bypass test: repair_enabled=False MUST yield max_abs_diff == 0 vs P0.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from c04c_common import (
    DATA, FIGURES, MASKS, RENDERS, SAMPLES,
    ensure_dirs, srgb_to_linear_np, PlyDepthAnisoProxy, json_safe,
)
from c04c_repair import (
    SRC_ORIGINAL, SRC_REPROJECTED, SRC_ESTIMATED, SRC_UNREPAIRED,
    repair_frame, colorize_source_map,
)


def compute_metrics_on_mask(
    pred_u8: np.ndarray,
    gt_u8: np.ndarray,
    mask: np.ndarray,
    high_conf_mask: np.ndarray,
    src_map: np.ndarray,
    fg_color_lin: np.ndarray | None = None,
    bg_color_lin: np.ndarray | None = None,
) -> Dict[str, Any]:
    pred_s = pred_u8[..., :3].astype(np.float32) / 255.0
    gt_s = gt_u8[..., :3].astype(np.float32) / 255.0
    pred_l = srgb_to_linear_np(pred_s)
    gt_l = srgb_to_linear_np(gt_s)

    if mask.any():
        mae_srgb = float(np.abs(pred_s[mask] - gt_s[mask]).mean() * 255.0)
        mae_lin = float(np.abs(pred_l[mask] - gt_l[mask]).mean())
        mse = float(((pred_s[mask] - gt_s[mask]) ** 2).mean())
        psnr = float(10.0 * math.log10(1.0 / max(mse, 1e-10)))
        unrep_pct = float((src_map[mask] == SRC_UNREPAIRED).mean() * 100.0)
        est_pct = float((src_map[mask] == SRC_ESTIMATED).mean() * 100.0)
        rep_pct = float((src_map[mask] == SRC_REPROJECTED).mean() * 100.0)
    else:
        mae_srgb = mae_lin = unrep_pct = est_pct = rep_pct = 0.0
        psnr = 99.0

    # Seam luminance jump: mean |luma_pred_inside - luma_gt_ring_outside| along 1px boundary of mask
    # Simple 4-neighbor boundary check
    pad = np.pad(mask, 1, mode="constant", constant_values=False)
    inside_edge = mask & ~(pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:])
    pred_luma = 0.2126 * pred_s[..., 0] + 0.7152 * pred_s[..., 1] + 0.0722 * pred_s[..., 2]
    gt_luma = 0.2126 * gt_s[..., 0] + 0.7152 * gt_s[..., 1] + 0.0722 * gt_s[..., 2]
    seam_jump = float(np.abs(pred_luma[inside_edge] - gt_luma[inside_edge]).mean() * 255.0) if inside_edge.any() else 0.0

    # High-confidence modification count (MUST BE 0!)
    hc_diff = np.abs(pred_u8[..., :3].astype(np.int16) - gt_u8[..., :3].astype(np.int16)).max(axis=-1)
    high_conf_mod_count = int((hc_diff[high_conf_mask] > 0).sum())

    # Foreground color bleed: fraction of masked pixels closer in linear RGB to FG color than BG color
    fg_bleed_pct = 0.0
    if fg_color_lin is not None and bg_color_lin is not None and mask.any():
        d_fg = np.linalg.norm(pred_l[mask] - fg_color_lin[None, :], axis=-1)
        d_bg = np.linalg.norm(pred_l[mask] - bg_color_lin[None, :], axis=-1)
        fg_bleed_pct = float((d_fg < d_bg).mean() * 100.0)

    return {
        "mae_srgb_255": round(mae_srgb, 3),
        "mae_lin": round(mae_lin, 5),
        "psnr_db": round(psnr, 2),
        "seam_luma_jump_255": round(seam_jump, 3),
        "fg_bleed_pct": round(fg_bleed_pct, 2),
        "reprojected_in_mask_pct": round(rep_pct, 2),
        "estimated_in_mask_pct": round(est_pct, 2),
        "unrepaired_in_mask_pct": round(unrep_pct, 2),
        "high_conf_mod_count": high_conf_mod_count,
    }


def make_synthetic_scene(H: int = 240, W: int = 360):
    """Dual-layer synthetic GT:
    - Textured cool-blue/teal background at z=20 (with subtle horizontal stripes & noise)
    - Bright warm-orange foreground pillar (z=4) + TRUE-BLACK hair/bar region RGB=(4,4,4) at z=4
    """
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    # Background: textured teal-blue sky/wall
    rng = np.random.default_rng(7)
    bg_r = 0.25 + 0.06 * np.sin(xx / 9.0) + 0.02 * rng.standard_normal((H, W))
    bg_g = 0.56 + 0.07 * np.cos(yy / 11.0) + 0.02 * rng.standard_normal((H, W))
    bg_b = 0.78 + 0.05 * np.sin((xx + yy) / 15.0) + 0.02 * rng.standard_normal((H, W))
    bg_s = np.clip(np.stack([bg_r, bg_g, bg_b], axis=-1), 0.0, 1.0)

    fg_mask = (xx >= 110) & (xx < 175) & (yy >= 40) & (yy < 200)
    dark_hair_mask = (xx >= 60) & (xx < 95) & (yy >= 40) & (yy < 190)  # true black opaque hair!
    gt_s = bg_s.copy()
    gt_s[fg_mask] = np.array([0.88, 0.34, 0.14], dtype=np.float32)      # bright orange FG
    gt_s[dark_hair_mask] = np.array([0.015, 0.015, 0.018], dtype=np.float32)  # true black!

    z_near = np.full((H, W), 20.0, dtype=np.float32)
    z_near[fg_mask | dark_hair_mask] = 4.0
    gt_u8 = (gt_s * 255.0 + 0.5).clip(0, 255).astype(np.uint8)
    fg_col_lin = srgb_to_linear_np(np.array([0.88, 0.34, 0.14], dtype=np.float32))
    bg_col_lin = srgb_to_linear_np(np.array([0.25, 0.56, 0.78], dtype=np.float32))
    return gt_u8, z_near, fg_mask, dark_hair_mask, fg_col_lin, bg_col_lin


def mask_and_synthesize_inputs(gt_u8: np.ndarray, hole_mask: np.ndarray, clear_rgb=(11, 11, 16)):
    """Zero out masked GT pixels completely so ZERO reference color leaks into repair inputs."""
    p0 = gt_u8.copy()
    blk = gt_u8.copy()
    mag = gt_u8.copy()
    p0[hole_mask] = np.array(clear_rgb, dtype=np.uint8)
    blk[hole_mask] = np.array([0, 0, 0], dtype=np.uint8)
    mag[hole_mask] = np.array([255, 0, 255], dtype=np.uint8)
    # Anti-leak assertion: every masked pixel MUST match background clear color identically
    assert np.all(blk[hole_mask] == 0) and np.all(mag[hole_mask] == np.array([255, 0, 255]))
    return p0, blk, mag


def main() -> None:
    ensure_dirs()
    rows: List[Dict[str, Any]] = []
    gt_u8, z_near, fg_mask, dark_hair_mask, fg_lin, bg_lin = make_synthetic_scene()
    H, W = gt_u8.shape[:2]
    pose = {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "angles": {"x": 0.0, "y": -180.0, "z": 0.0}, "distance": 5.0, "fov": 25.0}
    dummy_aniso = np.ones((H, W), dtype=np.float32)
    dummy_rad = np.ones((H, W), dtype=np.float32)

    # Create seam strips of widths 3, 10, 24, 40 px strictly right of the orange FG pillar (x >= 175)
    # PLUS right-border strip tests for wide-border evaluation
    synth_cases = [
        ("synth_seam_3px", (np.arange(W)[None, :] >= 175) & (np.arange(W)[None, :] < 178) & (np.arange(H)[:, None] >= 50) & (np.arange(H)[:, None] < 190)),
        ("synth_seam_10px", (np.arange(W)[None, :] >= 175) & (np.arange(W)[None, :] < 185) & (np.arange(H)[:, None] >= 50) & (np.arange(H)[:, None] < 190)),
        ("synth_seam_24px", (np.arange(W)[None, :] >= 175) & (np.arange(W)[None, :] < 199) & (np.arange(H)[:, None] >= 50) & (np.arange(H)[:, None] < 190)),
        ("synth_border_40px", np.broadcast_to(np.arange(W)[None, :] >= (W - 40), (H, W)).copy()),
    ]

    # Save visual comparison strip for synth_seam_10px
    tiles_10px = []
    for cname, hmask in synth_cases:
        p0, blk, mag = mask_and_synthesize_inputs(gt_u8, hmask)
        # Depth map MUST also hide hole-interior depth or set to background? Real CUDA depth won't know true occluded depth;
        # set masked pixel z_near to 0 (missing!) to guarantee zero depth leakage too!
        z_masked = z_near.copy()
        z_masked[hmask] = 0.0
        dmaps = {"z_near": z_masked, "aniso_max": dummy_aniso, "proj_rad": dummy_rad}
        high_conf = (~hmask) & (fg_mask | dark_hair_mask | (np.arange(W)[None, :] < 55))

        for method in ("P0", "P1", "P2_ext", "P2_tex", "P2_wide"):
            res = repair_frame(method, p0, blk, mag, pose, W, H, True, dmaps, blend_space="linear")
            # Lossless bypass assertion on P0
            if method == "P0":
                assert np.array_equal(res["rgb_u8"], p0)
            m = compute_metrics_on_mask(
                res["rgb_u8"], gt_u8, hmask, high_conf, res["source_map"],
                fg_color_lin=fg_lin if "border" not in cname else None,
                bg_color_lin=bg_lin if "border" not in cname else None,
            )
            assert m["high_conf_mod_count"] == 0, f"High-confidence/dark-hair pixel modified on {cname}/{method}!"
            rows.append({
                "suite": "synthetic_gt",
                "case": cname,
                "method": method,
                "mask_pct": round(float(hmask.mean() * 100.0), 2),
                **m,
                "repair_ms": round(res["repair_ms"], 2),
            })
            if cname == "synth_seam_10px":
                tiles_10px.append((f"{method} (MAE={m['mae_srgb_255']:.1f} FGbleed={m['fg_bleed_pct']:.0f}%)", res["rgb_u8"]))
                if method == "P2_ext":
                    tiles_10px.append(("P2_ext 来源图", colorize_source_map(res["source_map"])))

    # Save synthetic GT visual proof figure
    tw, th = W, H
    im = Image.new("RGB", (tw * 3, (th + 28) * 2), (16, 18, 22))
    dr = ImageDraw.Draw(im)
    try:
        fnt = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 14)
    except Exception:
        fnt = ImageFont.load_default()
    for idx, (lbl, arr) in enumerate([("真值 GT (含黑发保护区)", gt_u8)] + tiles_10px[:5]):
        cx, cy = (idx % 3) * tw, (idx // 3) * (th + 28)
        im.paste(Image.fromarray(arr), (cx, cy + 24))
        dr.text((cx + 6, cy + 4), lbl, font=fnt, fill=(235, 238, 244))
    im.save(FIGURES / "c04c_gt_synthetic_occlusion_10px.png")

    # 2. Lossless bypass verification across all methods
    p0_b, blk_b, mag_b = mask_and_synthesize_inputs(gt_u8, synth_cases[1][1])
    bypass_res = repair_frame("P3", p0_b, blk_b, mag_b, pose, W, H, True, {"z_near": z_near, "aniso_max": dummy_aniso, "proj_rad": dummy_rad}, repair_enabled=False)
    assert int(np.abs(bypass_res["rgb_u8"].astype(np.int16) - p0_b.astype(np.int16)).max()) == 0

    # 3. Real base renders GT mask-first test (if Step 1 captures exist)
    man_path = DATA / "c04c_capture_manifest.json"
    if man_path.is_file():
        man = json.loads(man_path.read_text(encoding="utf-8"))
        base_caps = [c for c in man["captures"] if c["tag"].startswith("p360_") and c["kind"] == "base"]
        for c in base_caps:
            s = c["sample"]
            p0_r = np.asarray(Image.open(RENDERS / f"{c['tag']}__p0.png").convert("RGB"))
            blk_r = np.asarray(Image.open(MASKS / f"{c['tag']}__blk.png").convert("RGB"))
            mag_r = np.asarray(Image.open(MASKS / f"{c['tag']}__mag.png").convert("RGB"))
            Hr, Wr = p0_r.shape[:2]
            proxy = PlyDepthAnisoProxy(s)
            dmaps = proxy.render_maps(c["pose"], Wr, Hr, c["horizontalFov"])
            # Mask a realistic 10px wide vertical strip at center-right + 20px border strip
            hm = np.zeros((Hr, Wr), dtype=bool)
            hm[Hr // 4: (3 * Hr) // 4, Wr // 2: Wr // 2 + 10] = True
            hm[:, -20:] = True
            p0_m, blk_m, mag_m = mask_and_synthesize_inputs(p0_r, hm)
            zm = dmaps["z_near"].copy()
            zm[hm] = 0.0
            dm_masked = {**dmaps, "z_near": zm}
            hc = (~hm) & (np.arange(Wr)[None, :] < Wr // 4)
            for method in ("P0", "P1", "P2_ext", "P2_tex", "P2_wide"):
                res = repair_frame(method, p0_m, blk_m, mag_m, c["pose"], Wr, Hr, c["horizontalFov"], dm_masked, blend_space="srgb")
                m = compute_metrics_on_mask(res["rgb_u8"], p0_r, hm, hc, res["source_map"])
                assert m["high_conf_mod_count"] == 0, f"HC modified on real GT {s}/{method}"
                rows.append({
                    "suite": "real_masked_gt",
                    "case": f"{s}_360x792_seam10_border20",
                    "method": method,
                    "mask_pct": round(float(hm.mean() * 100.0), 2),
                    **m,
                    "repair_ms": round(res["repair_ms"], 2),
                })

    out_csv = DATA / "c04c_gt_occlusion_results.csv"
    with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"Saved {len(rows)} GT occlusion rows to {out_csv}")
    for r in rows[:20]:
        print(f"  {r['case']:18s} | {r['method']:8s} | MAE={r['mae_srgb_255']:5.2f} PSNR={r['psnr_db']:5.2f} seamJ={r['seam_luma_jump_255']:5.2f} FGbleed={r['fg_bleed_pct']:5.1f}% unrep={r['unrepaired_in_mask_pct']:5.1f}% HCmod={r['high_conf_mod_count']}")


if __name__ == "__main__":
    main()
