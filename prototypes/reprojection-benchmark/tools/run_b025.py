"""B-02.5 Camera Geometry & Reprojection Benchmark runner."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from b025.algorithms import DEFAULT_PARAMS, render_method
from b025.camera import (
    anchor_depth,
    lateral_pose,
    motion_metrics,
    orbit_pose,
    parallax_baseline,
)
from b025.metrics import hole_analysis, real_metrics, synthetic_metrics
from b025.real_data import SAMPLE_ORDER, load_real_sample
from b025.synthetic import SCENES, render_scene, target_gt

REPO = Path(__file__).resolve().parents[3]
OUT_ROOT = REPO / "outputs" / "b025-reprojection"
RESEARCH = REPO / "research" / "spatial" / "freeze-motion"
METHODS = ["P0", "P1", "P2", "P3", "P4"]
METHODS_ALL = ["P0", "P1", "P2", "P3", "P3_nocull", "P4"]
SYNTH_W, SYNTH_H = 384, 288
REAL_H = 360
FINAL_H = 720
SYNTH_VIEWS = [("zero", "zero"), ("lat+2pct", "lat+2pct"), ("lat-2pct", "lat-2pct"),
               ("orbit+1", 1.0), ("orbit-1", -1.0), ("orbit+2", 2.0), ("orbit-2", -2.0),
               ("orbit+4", 4.0), ("orbit-4", -4.0)]
REAL_VIEWS = ["0", "1", "-1", "2", "-2", "4", "-4"]


def ensure_dir(p: Path, overwrite=False):
    if p.exists() and any(p.iterdir()) and not overwrite:
        raise FileExistsError(f"output directory exists and is not empty: {p}")
    p.mkdir(parents=True, exist_ok=True)


def numpy_rgb_to_pil(rgb: np.ndarray, w=None):
    arr = np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr)
    if w:
        im = im.resize((w, max(1, round(im.height * w / im.width))), Image.LANCZOS)
    return im


def tiles_grid(tiles, cols, pad=8, label_h=20):
    """tiles: list of (label, PIL.Image)"""
    w = max(t.width for _, t in tiles)
    h = max(t.height for _, t in tiles)
    rows = (len(tiles) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * (w + pad) + pad, rows * (h + label_h + pad) + pad), (18, 18, 22))
    draw = ImageDraw.Draw(canvas)
    for i, (lab, im) in enumerate(tiles):
        r, c = divmod(i, cols)
        x = pad + c * (w + pad)
        y = pad + r * (h + label_h + pad)
        draw.text((x + 2, y + 2), lab[:110], fill=(235, 235, 235))
        canvas.paste(im, (x, y + label_h))
    return canvas


def synth_pose_and_baseline(scene, width, height, vfov, pose_name):
    src = render_scene(scene, width, height, None, vfov)
    geom = src["geom"]
    z = src["depth"]
    if pose_name == "zero":
        return {"C": np.zeros(3), "R": np.eye(3)}, None
    if pose_name.startswith("lat"):
        sign = -1.0 if pose_name.startswith("lat-") else 1.0
        p = 0.02
        pb = parallax_baseline(z, geom, p, 10, 90)
        if pb is None:
            a = anchor_depth(z)
            bx = p * width * a / geom["fx"]
        else:
            bx = pb["baseline_x"]
        return lateral_pose(sign * bx), sign * bx
    th = float(pose_name.replace("orbit", "").replace("+", ""))
    return orbit_pose(th, anchor_depth(z)), None


def run_synth(out_dir: Path):
    ensure_dir(out_dir)
    rows = []
    fig_tiles = []
    for scene, *_ in SCENES:
        vfov = 45.0
        src = render_scene(scene, SYNTH_W, SYNTH_H, None, vfov)
        for pose_name, _ in SYNTH_VIEWS:
            pose, bx = synth_pose_and_baseline(scene, SYNTH_W, SYNTH_H, vfov, pose_name)
            gt = target_gt(scene, SYNTH_W, SYNTH_H, pose, vfov)
            for method in METHODS_ALL:
                t0 = time.perf_counter()
                res = render_method(method, src["rgb"], src["depth"], src["geom"], pose, DEFAULT_PARAMS)
                ms = (time.perf_counter() - t0) * 1000.0
                m = synthetic_metrics(res, gt)
                row = {
                    "scene": scene, "pose": pose_name, "baseline_x": bx, "method": method,
                    "render_ms": round(ms, 2), **m,
                }
                rows.append(row)
                if scene in ("S0", "S2", "S3", "S4", "S6", "S7") and pose_name == "lat+2pct" and method in METHODS + ["P3_nocull"]:
                    lab = f"{scene} {pose_name} {method}"
                    if method == "P3_nocull":
                        continue
                    fig_tiles.append((lab, numpy_rgb_to_pil(res["rgb"], 256)))
            if pose_name == "lat+2pct" and scene in ("S0", "S2", "S3", "S4", "S6", "S7"):
                fig_tiles.insert(len(fig_tiles) - 5, (f"{scene} GT", numpy_rgb_to_pil(gt["rgb"], 256)))
    write_csv(out_dir / "synth_results.csv", rows)
    # 6 rows (GT + 5 methods) x 6 scenes -> transpose into scenes as rows
    grid_w = 256
    rows_img = []
    # rebuild ordered tiles per scene
    ordered = []
    for scene in ("S0", "S2", "S3", "S4", "S6", "S7"):
        ordered.append((scene, None))
    by_scene = {}
    src_cache = {}
    for scene in ("S0", "S2", "S3", "S4", "S6", "S7"):
        vfov = 45.0
        src = render_scene(scene, SYNTH_W, SYNTH_H, None, vfov)
        pose, _ = synth_pose_and_baseline(scene, SYNTH_W, SYNTH_H, vfov, "lat+2pct")
        gt = target_gt(scene, SYNTH_W, SYNTH_H, pose, vfov)
        tiles = [(f"{scene} GT", numpy_rgb_to_pil(gt["rgb"], grid_w))]
        for method in METHODS:
            res = render_method(method, src["rgb"], src["depth"], src["geom"], pose, DEFAULT_PARAMS)
            tiles.append((f"{scene} {method}", numpy_rgb_to_pil(res["rgb"], grid_w)))
        by_scene[scene] = tiles
    for scene in ("S0", "S2", "S3", "S4", "S6", "S7"):
        ordered = by_scene[scene]
        tiles_grid(ordered, cols=6, pad=4, label_h=16).save(Path(RESEARCH) / f"_tmp_{scene}.png")
    # simply stack per-scene grids vertically
    grids = [Image.open(Path(RESEARCH) / f"_tmp_{s}.png") for s in ("S0", "S2", "S3", "S4", "S6", "S7")]
    width = max(g.width for g in grids)
    height = sum(g.height for g in grids)
    sheet = Image.new("RGB", (width, height), (18, 18, 22))
    y = 0
    for g in grids:
        sheet.paste(g, (0, y))
        y += g.height
    for s in ("S0", "S2", "S3", "S4", "S6", "S7"):
        (Path(RESEARCH) / f"_tmp_{s}.png").unlink(missing_ok=True)
    sheet.save(Path(RESEARCH) / "B025_SYNTHETIC_COMPARISON.png")
    print(f"[synth] rows={len(rows)} -> {out_dir/'synth_results.csv'}")


def write_csv(path: Path, rows):
    if not rows:
        return
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in r.items()})


def real_pose(sample, view: str, work_h: int):
    z = sample["z"]
    geom = sample["geom"]
    anchor = sample["anchor_depth"]
    if view == "0":
        return {"C": np.zeros(3), "R": np.eye(3)}
    if view.startswith("lat"):
        sign = -1.0 if view.startswith("lat-") else 1.0
        p = 0.02
        pb = parallax_baseline(z, geom, p, 10, 90)
        bx = pb["baseline_x"] if pb is not None else p * geom["width"] * anchor / geom["fx"]
        return lateral_pose(sign * bx)
    return orbit_pose(float(view), anchor)


def run_real(out_dir: Path, height: int, variants=("R0",), methods=METHODS_ALL, views=REAL_VIEWS,
             save_views=("2", "-4"), run_tag="real"):
    ensure_dir(out_dir)
    rows = []
    for key in SAMPLE_ORDER:
        for variant in variants:
            s = load_real_sample(key, work_height=height, depth_variant=variant)
            for view in views:
                pose = real_pose(s, view, height)
                mm = motion_metrics(s["z"], s["geom"], pose, s["anchor_depth"])
                for method in methods:
                    t0 = time.perf_counter()
                    res = render_method(method, s["rgb"], s["z"], s["geom"], pose, DEFAULT_PARAMS)
                    ms = (time.perf_counter() - t0) * 1000.0
                    m = real_metrics(res)
                    row = {
                        "run": run_tag, "sample": s["sample_dir"], "variant": variant, "view": view,
                        "method": method, "work_w": s["work_width"], "work_h": s["work_height"],
                        "anchor_depth": s["anchor_depth"], "render_ms": round(ms, 2),
                        **{f"motion_{k}": v for k, v in mm.items() if not isinstance(v, (list, dict))},
                        **m,
                    }
                    rows.append(row)
                    if view in save_views:
                        d = out_dir / "images" / s["sample_dir"] / variant / method
                        d.mkdir(parents=True, exist_ok=True)
                        numpy_rgb_to_pil(res["rgb"]).save(d / f"view_{view}.png")
                        if variant == "R0" and method in ("P0", "P1", "P2", "P3", "P4") and view == "2" and key in ("10", "02", "06", "19", "20", "09"):
                            d.mkdir(parents=True, exist_ok=True)
                            np.save(d / "mask.npy", res["mask"])
    write_csv(out_dir / f"{run_tag}_results.csv", rows)
    print(f"[{run_tag}] rows={len(rows)} -> {out_dir/f'{run_tag}_results.csv'}")
    return rows


def run_motion_sweep(out_dir: Path):
    ensure_dir(out_dir)
    bands = [0.005, 0.01, 0.02, 0.04, 0.06]
    rows = []
    for key in SAMPLE_ORDER:
        s = load_real_sample(key, work_height=REAL_H, depth_variant="R0")
        for p in bands:
            pb = parallax_baseline(s["z"], s["geom"], p, 10, 90)
            if pb is None:
                bx = p * s["geom"]["width"] * s["anchor_depth"] / s["geom"]["fx"]
            else:
                bx = pb["baseline_x"]
            pose = lateral_pose(bx)
            mm = motion_metrics(s["z"], s["geom"], pose, s["anchor_depth"])
            for method in METHODS:
                t0 = time.perf_counter()
                res = render_method(method, s["rgb"], s["z"], s["geom"], pose, DEFAULT_PARAMS)
                ms = (time.perf_counter() - t0) * 1000.0
                m = real_metrics(res)
                row = {
                    "sample": s["sample_dir"], "p_fraction": p, "baseline_x": bx,
                    "work_w": s["work_width"], "work_h": s["work_height"], "method": method,
                    "render_ms": round(ms, 2),
                    **{f"motion_{k}": v for k, v in mm.items() if not isinstance(v, (list, dict))},
                    **m,
                }
                rows.append(row)
                d = out_dir / "images" / s["sample_dir"] / method
                d.mkdir(parents=True, exist_ok=True)
                numpy_rgb_to_pil(res["rgb"]).save(d / f"p{int(round(p*1000)):03d}.png")
    write_csv(out_dir / "motion_sweep_results.csv", rows)
    print(f"[motion] rows={len(rows)}")


def aggregate_synth(rows):
    out = []
    for method in METHODS_ALL:
        sub = [r for r in rows if r["method"] == method and r["pose"] not in ("zero",)]
        out.append({
            "dataset": "synthetic", "method": method, "n": len(sub),
            "common_visible_miss_rate": float(np.mean([r["common_visible_miss_rate"] for r in sub])),
            "wrong_coverage_fraction": float(np.mean([r["wrong_coverage_fraction"] for r in sub])),
            "mask_iou_common": float(np.mean([r["mask_iou_common"] for r in sub])),
            "psnr_common": float(np.mean([r["psnr_common"] for r in sub])),
            "ssim_common": float(np.mean([r["ssim_common"] for r in sub])),
            "depth_mae_common": float(np.mean([r["depth_mae_common"] for r in sub])),
            "sharpness_ratio": float(np.mean([r["sharpness_ratio"] for r in sub])),
            "mean_coverage_confidence": float(np.mean([r["mean_coverage_confidence"] for r in sub])),
            "render_ms": float(np.mean([r["render_ms"] for r in sub])),
        })
    return out


def aggregate_real(rows):
    out = []
    for method in METHODS_ALL:
        sub = [r for r in rows if r["method"] == method]
        out.append({
            "dataset": "real", "method": method, "n": len(sub),
            "uncovered_fraction": float(np.mean([r["uncovered_fraction"] for r in sub])),
            "border_fraction": float(np.mean([r["border_fraction"] for r in sub])),
            "small_hole_fraction": float(np.mean([r["small_hole_fraction"] for r in sub])),
            "large_hole_fraction": float(np.mean([r["large_hole_fraction"] for r in sub])),
            "sharpness_luma_grad_mean": float(np.mean([r["sharpness_luma_grad_mean"] for r in sub])),
            "conflict_fraction": float(np.mean([r.get("conflict_fraction", 0.0) or 0.0 for r in sub])),
            "render_ms": float(np.mean([r["render_ms"] for r in sub])),
        })
    return out


def run_final720(out_dir: Path, skip_r0: bool = False):
    if skip_r0 and (out_dir / "final720_r0_results.csv").exists():
        r0_rows = []
    else:
        ensure_dir(out_dir)
        r0_rows = run_real(out_dir, FINAL_H, variants=("R0",), methods=METHODS_ALL,
                           views=REAL_VIEWS, save_views=("2", "-4", "4"), run_tag="final720_r0")
    ref_rows = []
    for key in SAMPLE_ORDER:
        for variant in ("R0", "R3", "R4"):
            s = load_real_sample(key, work_height=FINAL_H, depth_variant=variant)
            for view in ("2", "-2", "4", "-4"):
                pose = real_pose(s, view, FINAL_H)
                for method in ("P0", "P1", "P3"):
                    t0 = time.perf_counter()
                    res = render_method(method, s["rgb"], s["z"], s["geom"], pose, DEFAULT_PARAMS)
                    ms = (time.perf_counter() - t0) * 1000.0
                    m = real_metrics(res)
                    row = {
                        "run": "final720_refine", "sample": s["sample_dir"], "variant": variant, "view": view,
                        "method": method, "work_w": s["work_width"], "work_h": s["work_height"],
                        "anchor_depth": s["anchor_depth"], "render_ms": round(ms, 2),
                        **m,
                    }
                    ref_rows.append(row)
                    if view in ("2", "-4"):
                        d = out_dir / "images" / s["sample_dir"] / variant / method
                        d.mkdir(parents=True, exist_ok=True)
                        numpy_rgb_to_pil(res["rgb"]).save(d / f"view_{view}.png")
    write_csv(out_dir / "final720_refine_results.csv", ref_rows)
    print(f"[final720_refine] rows={len(ref_rows)}")
    # contact sheets: reprojection comparison at +2 (R0 all methods)
    for view, name in (("2", "B025_REPROJECTION_COMPARISON.png"), ("-4", "B025_REPROJECTION_COMPARISON_minus4.png")):
        tiles = []
        for key in SAMPLE_ORDER:
            s = load_real_sample(key, work_height=FINAL_H, depth_variant="R0")
            pose = real_pose(s, view, FINAL_H)
            for method in METHODS:
                res = render_method(method, s["rgb"], s["z"], s["geom"], pose, DEFAULT_PARAMS)
                tiles.append((f"{s['sample_dir']} {method} view={view}", numpy_rgb_to_pil(res["rgb"], 300)))
        tiles_grid(tiles, cols=5, pad=4, label_h=16).save(RESEARCH / name)
    # hole comparison: 06/10/02 at +2 R0 P0-P4 (uncovered magenta overlay)
    tiles = []
    for key in ("06", "10", "02"):
        s = load_real_sample(key, work_height=FINAL_H, depth_variant="R0")
        pose = real_pose(s, "2", FINAL_H)
        for method in METHODS:
            res = render_method(method, s["rgb"], s["z"], s["geom"], pose, DEFAULT_PARAMS)
            rgb = res["rgb"].copy()
            mask = res["mask"]
            holes = ~mask
            rgb[holes] = (rgb[holes] * 0.35 + np.array([0.9, 0.1, 0.7]) * 0.65)
            tiles.append((f"{s['sample_dir']} {method} +2 deg uncovered={holes.mean():.3f}", numpy_rgb_to_pil(rgb, 300)))
    tiles_grid(tiles, cols=5, pad=4, label_h=16).save(RESEARCH / "B025_HOLE_COMPARISON.png")
    # portrait edge comparison: 10/19/20 R0/R3/R4 x P0/P1/P3 crops of ROI1
    import json as _json
    params = _json.loads((REPO / "outputs" / "b02-depth-refinement" / "b02_refine_20261216b" / "params.json").read_text(encoding="utf-8"))
    tiles = []
    for key in ("10", "19", "20"):
        sp = params["samples"][key]
        roi = sp["rois"][0]["box_xyxy"] if isinstance(sp["rois"], list) and isinstance(sp["rois"][0], dict) else sp["rois"][0]
        x0, y0, x1, y1 = [float(v) for v in roi]
        for variant in ("R0", "R3", "R4"):
            s = load_real_sample(key, work_height=FINAL_H, depth_variant=variant)
            pose = real_pose(s, "2", FINAL_H)
            for method in ("P0", "P1", "P3"):
                res = render_method(method, s["rgb"], s["z"], s["geom"], pose, DEFAULT_PARAMS)
                h, w = res["rgb"].shape[:2]
                sx, sy = w / s["orig_width"], h / s["orig_height"]
                bx0, bx1 = int(max(0, x0 * sx)), int(min(w, x1 * sx))
                by0, by1 = int(max(0, y0 * sy)), int(min(h, y1 * sy))
                crop = res["rgb"][by0:by1, bx0:bx1]
                tiles.append((f"{key} {variant} {method} +2", numpy_rgb_to_pil(crop, 220)))
    tiles_grid(tiles, cols=9, pad=4, label_h=16).save(RESEARCH / "B025_PORTRAIT_EDGE_COMPARISON.png")
    print("[final720] figures saved")
    return r0_rows, ref_rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["synth", "real360", "motion", "final720", "all"])
    args = ap.parse_args()
    out = OUT_ROOT
    t0 = time.time()
    if args.cmd in ("synth", "all"):
        run_synth(out / "synthetic")
    if args.cmd in ("real360", "all"):
        rows = run_real(out / "real360", REAL_H, variants=("R0",), methods=METHODS_ALL,
                       views=REAL_VIEWS, save_views=("2", "-2", "4", "-4"), run_tag="real360")
        write_csv(RESEARCH / "B025_ALGORITHM_COMPARISON.csv", aggregate_synth([]) + aggregate_real(rows))
    if args.cmd in ("motion", "all"):
        run_motion_sweep(out / "motion")
    if args.cmd in ("final720", "all"):
        run_final720(out / "final720", skip_r0=(out / "final720" / "final720_r0_results.csv").exists())
    print(f"done in {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
