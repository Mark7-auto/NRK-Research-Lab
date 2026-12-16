import math
import time
from collections import deque
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from . import algorithms, config, io_utils, visualize


def _work_size(w, h, work_h):
    w2 = int(round(w * work_h / h / 2.0) * 2)
    return w2, int(work_h)


def load_rgb_work(input_path, w, h):
    with Image.open(input_path) as im:
        im = im.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
        return np.ascontiguousarray(np.asarray(im, dtype=np.uint8))


def _resize_depth_to_work(depth_full, w, h):
    t = torch.from_numpy(np.ascontiguousarray(depth_full, dtype=np.float32))[None, None]
    r = F.interpolate(t, size=(h, w), mode="bicubic", align_corners=False)
    return r[0, 0].numpy().astype(np.float32, copy=False)


def load_depth_work(sample_id, method, b01_run_dir, refine_run_dir, w, h):
    sample_dir = Path(b01_run_dir) / config.SAMPLE_DIRS[sample_id]
    if method == "R0":
        full = np.load(sample_dir / "depth_aligned.npy").astype(np.float32)
    elif method in ("R1", "R2"):
        raw = np.load(sample_dir / "depth_raw.npy").astype(np.float32)
        full = algorithms.bilinear(raw, h, w) if method == "R1" else algorithms.bicubic(raw, h, w)
    else:
        p = Path(refine_run_dir) / "refined" / f"{config.SAMPLE_DIRS[sample_id]}__{method}.npy"
        if not p.exists():
            raise FileNotFoundError(f"missing refined full-res depth: {p}; run worker with --save-float for {method}")
        full = np.load(p).astype(np.float32)
    return _resize_depth_to_work(full, w, h)


def map_depth_to_z(depth, p1, p99, z_near, z_far):
    d = np.asarray(depth, dtype=np.float32)
    denom = float(p99) - float(p1)
    if not np.isfinite(denom) or denom <= 1e-12:
        rel = np.zeros_like(d, dtype=np.float32)
    else:
        rel = np.clip((d - float(p1)) / denom, 0.0, 1.0).astype(np.float32)
    inv_min = 1.0 / float(z_far)
    inv_max = 1.0 / float(z_near)
    inv = inv_min + rel * (inv_max - inv_min)
    return (1.0 / inv).astype(np.float32)


def anchor_depth(z_r0):
    h, w = z_r0.shape
    y0 = int(round(h * 0.35))
    y1 = int(round(h * 0.65))
    x0 = int(round(w * 0.35))
    x1 = int(round(w * 0.65))
    crop = z_r0[y0:y1, x0:x1]
    return float(np.median(crop))


def pose_for(theta_deg, anchor):
    th = math.radians(float(theta_deg))
    r = float(anchor)
    c = np.array([r * math.sin(th), 0.0, r * (1.0 - math.cos(th))], dtype=np.float64)
    fwd = np.array([-math.sin(th), 0.0, math.cos(th)], dtype=np.float64)
    right = np.array([math.cos(th), 0.0, math.sin(th)], dtype=np.float64)
    up = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    r_c2w = np.stack([right, up, fwd], axis=1)
    t = np.eye(4, dtype=np.float64)
    t[:3, :3] = r_c2w
    t[:3, 3] = c
    return t, c, r_c2w


def geometry_for(w, h, vfov_deg, anchor):
    vfov = math.radians(vfov_deg)
    fy = (h / 2.0) / math.tan(vfov / 2.0)
    fx = fy
    return {
        "w": int(w), "h": int(h), "fx": fx, "fy": fy, "cx": w / 2.0, "cy": h / 2.0,
        "vfov_deg": float(vfov_deg), "anchor_depth": float(anchor),
    }


def build_points(z, geom):
    h, w = geom["h"], geom["w"]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    x = ((xx + 0.5 - geom["cx"]) / geom["fx"]) * z
    y = ((yy + 0.5 - geom["cy"]) / geom["fy"]) * z
    return np.stack([x, y, z], axis=-1).reshape(-1, 3)


def _classify_holes(hole):
    h, w = hole.shape
    valid_hole = hole
    border = np.zeros_like(hole, dtype=bool)
    visited = np.zeros_like(hole, dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if hole[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if hole[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        border[y, x] = True
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < h and 0 <= nx < w and hole[ny, nx] and not visited[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))
    small = np.zeros_like(hole, dtype=bool)
    large = np.zeros_like(hole, dtype=bool)
    remaining = hole & ~border
    ys, xs = np.nonzero(remaining)
    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if visited[sy, sx]:
            continue
        comp = []
        q.append((sy, sx))
        visited[sy, sx] = True
        while q:
            y, x = q.popleft()
            comp.append((y, x))
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and remaining[ny, nx] and not visited[ny, nx]:
                    visited[ny, nx] = True
                    q.append((ny, nx))
        target = small if len(comp) <= 4 else large
        for y, x in comp:
            target[y, x] = True
    return border, small, large


def render_view(points, rgb_flat, theta_deg, geom, z_near, z_far):
    h, w = geom["h"], geom["w"]
    anchor = geom["anchor_depth"]
    t, c, r_c2w = pose_for(theta_deg, anchor)
    pc = (points - c.astype(np.float32)) @ r_c2w.astype(np.float32)
    zc = pc[:, 2]
    valid = np.isfinite(zc) & (zc > 1e-4)
    u = geom["fx"] * (pc[:, 0] / np.where(valid, zc, 1.0)) + geom["cx"]
    v = geom["fy"] * (pc[:, 1] / np.where(valid, zc, 1.0)) + geom["cy"]
    ix = np.floor(u).astype(np.int32)
    iy = np.floor(v).astype(np.int32)
    inb = valid & (ix >= 0) & (ix < w) & (iy >= 0) & (iy < h)
    zc_ = zc[inb].astype(np.float32)
    flat = (iy[inb].astype(np.int64) * w + ix[inb].astype(np.int64))
    colors = rgb_flat[inb]
    n = h * w
    if zc_.size == 0:
        return {
            "rgb": np.zeros((h, w, 3), np.uint8), "mask": np.zeros((h, w), np.uint8),
            "holes": np.zeros((h, w, 3), np.uint8), "stats": {"theta_deg": float(theta_deg), "projected_in_bounds_points": 0},
        }
    order = np.argsort(zc_, kind="stable")
    idx = flat[order]
    zs = zc_[order]
    cs = colors[order]
    uniq, first_near, counts = np.unique(idx, return_index=True, return_counts=True)
    _, first_far_rev = np.unique(idx[::-1], return_index=True)
    far_idx = len(idx) - 1 - first_far_rev
    out_flat = np.zeros((n, 3), np.uint8)
    out_flat[uniq] = cs[first_near]
    out = out_flat.reshape(h, w, 3)
    mask_bool = np.zeros(n, dtype=bool)
    mask_bool[uniq] = True
    covered = int(uniq.size)
    multi = counts > 1
    z_near_arr = zs[first_near]
    z_far_arr = zs[far_idx]
    conflict = multi & ((z_far_arr - z_near_arr) > geom.get("conflict_rel_anchor", 0.05) * anchor)
    holes = ~mask_bool.reshape(h, w)
    border, small, large = _classify_holes(holes)
    holes_vis = (out.astype(np.float32) * 0.32).astype(np.uint8)
    holes_vis[border] = (60, 120, 255)
    holes_vis[small] = (255, 220, 40)
    holes_vis[large] = (255, 70, 70)
    # center consistency
    center_psnr = None
    center_mae = None
    center_psnr_all = None
    if abs(float(theta_deg)) < 1e-9 and rgb_flat.shape[0] == h * w:
        rgb_in = rgb_flat.reshape(h, w, 3).astype(np.float32)
        mse_valid = float(np.mean((out.astype(np.float32)[mask_bool.reshape(h, w)] - rgb_in[mask_bool.reshape(h, w)]) ** 2))
        center_psnr = float(10.0 * math.log10(255.0 ** 2 / max(mse_valid, 1e-12)))
        center_mae = float(np.mean(np.abs(out.astype(np.float32)[mask_bool.reshape(h, w)] - rgb_in[mask_bool.reshape(h, w)])))
        mse_all = float(np.mean((out.astype(np.float32) - rgb_in) ** 2))
        center_psnr_all = float(10.0 * math.log10(255.0 ** 2 / max(mse_all, 1e-12)))
    total = float(n)
    stats = {
        "theta_deg": float(theta_deg),
        "projected_in_bounds_points": int(zc_.size),
        "covered_pixels": covered,
        "total_pixels": int(n),
        "uncovered_fraction": float((n - covered) / total),
        "occluded_point_fraction": float((zc_.size - covered) / max(zc_.size, 1)),
        "multi_cover_pixels": int(multi.sum()),
        "multi_cover_fraction_of_covered": float(multi.sum() / max(covered, 1)),
        "conflict_pixels": int(conflict.sum()),
        "conflict_fraction_of_covered": float(conflict.sum() / max(covered, 1)),
        "hole_border_pixels": int(border.sum()),
        "hole_small_pixels": int(small.sum()),
        "hole_large_pixels": int(large.sum()),
        "hole_border_fraction_of_image": float(border.sum() / total),
        "hole_small_fraction_of_image": float(small.sum() / total),
        "hole_large_fraction_of_image": float(large.sum() / total),
        "center_psnr_db_valid": center_psnr,
        "center_mae_valid": center_mae,
        "center_psnr_db_all": center_psnr_all,
        "camera_position": c.tolist(),
        "pose_4x4": t.tolist(),
        "translation_norm": float(np.linalg.norm(c)),
        "focal_px": float(geom["fx"]),
        "vfov_deg": float(geom["vfov_deg"]),
        "z_near": float(z_near), "z_far": float(z_far),
    }
    return {"rgb": out, "mask": (mask_bool.reshape(h, w) * 255).astype(np.uint8), "holes": holes_vis, "stats": stats}


def view_name(v):
    return "view_0" if abs(v) < 1e-9 else f"view_{v:+.0f}"


def run_reprojection(refine_run_dir, repro_dir, methods):
    refine_run_dir = Path(refine_run_dir)
    repro_dir = Path(repro_dir)
    if repro_dir.exists() and any(repro_dir.iterdir()):
        raise FileExistsError(f"reprojection directory already exists and is not empty: {repro_dir}")
    repro_dir.mkdir(parents=True, exist_ok=True)
    params = io_utils.load_json(refine_run_dir / "params.json")
    b01_run_dir = Path(params["b01_run_dir"])
    methods = list(methods)
    for m in methods:
        if m not in config.ALGORITHM_IDS:
            raise ValueError(f"bad method {m}")
    meta = {
        "reprojection_params": config.REPROJECTION_PARAMS,
        "methods": methods,
        "views_deg": config.REPROJECTION_PARAMS["views_deg"],
        "samples": {},
    }
    all_stats = {}
    t_start = time.perf_counter()
    for sid in config.SAMPLE_IDS:
        sp = params["samples"][sid]
        sample_dirname = config.SAMPLE_DIRS[sid]
        run = sp["b01_run"]
        w, h = _work_size(sp["input_width"], sp["input_height"], config.REPROJECTION_PARAMS["work_height"])
        rgb_work = load_rgb_work(config.LIBRARY_DIR / run["sample_file"], w, h)
        rgb_flat = rgb_work.reshape(-1, 3)
        z_r0 = load_depth_work(sid, "R0", b01_run_dir, refine_run_dir, w, h)
        dm = sp["depth_map"]
        z_r0 = map_depth_to_z(z_r0, dm["p1"], dm["p99"], config.REPROJECTION_PARAMS["z_near"], config.REPROJECTION_PARAMS["z_far"])
        anchor = anchor_depth(z_r0)
        geom = geometry_for(w, h, config.REPROJECTION_PARAMS["vfov_deg"], anchor)
        geom["conflict_rel_anchor"] = config.REPROJECTION_PARAMS["conflict_rel_anchor"]
        meta["samples"][sid] = {
            "sample_dir": sample_dirname, "input_file": run["sample_file"], "work_width": w, "work_height": h,
            "depth_map": dm, "anchor_depth": anchor, "geometry": geom,
        }
        for method in methods:
            t_m = time.perf_counter()
            if method == "R0":
                z = z_r0
            else:
                d_work = load_depth_work(sid, method, b01_run_dir, refine_run_dir, w, h)
                z = map_depth_to_z(d_work, dm["p1"], dm["p99"], config.REPROJECTION_PARAMS["z_near"], config.REPROJECTION_PARAMS["z_far"])
            points = build_points(z, geom)
            method_stats = {}
            for v in config.REPROJECTION_PARAMS["views_deg"]:
                out = render_view(points, rgb_flat, v, geom, config.REPROJECTION_PARAMS["z_near"], config.REPROJECTION_PARAMS["z_far"])
                vdir = repro_dir / "views" / sample_dirname / method / view_name(v)
                vdir.mkdir(parents=True, exist_ok=True)
                visualize.save_rgb(vdir / "rgb.png", out["rgb"])
                visualize.save_gray(vdir / "mask.png", out["mask"])
                visualize.save_rgb(vdir / "holes.png", out["holes"])
                io_utils.save_json(vdir / "stats.json", out["stats"])
                method_stats[v] = out["stats"]
            all_stats.setdefault(sample_dirname, {})[method] = method_stats
            meta["samples"][sid].setdefault("methods", {})[method] = {"elapsed_ms": (time.perf_counter() - t_m) * 1000.0}
            print(f"REPRO {sid} {method} done in {meta['samples'][sid]['methods'][method]['elapsed_ms']:.0f} ms", flush=True)
        # free references before next sample
        del points, z, z_r0, rgb_flat, rgb_work
    meta["elapsed_ms"] = (time.perf_counter() - t_start) * 1000.0
    io_utils.save_json(repro_dir / "repro_meta.json", meta)
    io_utils.save_json(repro_dir / "reprojection_stats.json", all_stats)
    visualize.compose_reprojection_contact_sheet(repro_dir, {"reproject": {"methods": methods, "views_deg": config.REPROJECTION_PARAMS["views_deg"]}}, config.RESEARCH_DIR / "B02_REPROJECTION_CONTACT_SHEET.png")
    visualize.compose_hole_analysis(repro_dir, {"reproject": {"methods": methods}}, config.RESEARCH_DIR / "B02_HOLE_ANALYSIS.png")
    return repro_dir, meta, all_stats
