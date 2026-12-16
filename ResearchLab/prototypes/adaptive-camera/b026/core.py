"""B-02.6 adaptive camera, depth-mapping and anchor helpers.

Read-only reuse of B-01 depth outputs, B-02 ROI definitions and B-02.5 renderers.
All coordinates assume continuous pixels: pixel centres at (i+0.5, j+0.5).
"""

from __future__ import annotations

import csv
import ctypes
import json
import math
import sys
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageOps

REPO_ROOT = Path(__file__).resolve().parents[3]
B025_ROOT = REPO_ROOT / "prototypes" / "reprojection-benchmark"
if str(B025_ROOT) not in sys.path:
    sys.path.insert(0, str(B025_ROOT))

from b025.algorithms import DEFAULT_PARAMS, render_method  # noqa: E402
from b025.camera import (  # noqa: E402
    _anchor_plane_out_of_view,
    make_geometry,
    map_depth_to_z,
    project_world_points,
    source_world_points,
)
from b025.metrics import hole_analysis, real_metrics  # noqa: E402

B01_RUN_ID = "b01_main_fp32_20261216"
B01_RES_RUNS = {
    "518": "b01_res518_20261216",
    "770": "b01_res770_20261216",
}
B02_PARAMS_PATH = (
    REPO_ROOT / "outputs" / "b02-depth-refinement" / "b02_refine_20261216b" / "params.json"
)
LIBRARY_DIR = Path(r"G:\NRK-Spatial\ML-SHARP\test-library\images")
SAMPLE_ORDER = ["10", "02", "06", "19", "20", "09"]
VFOV_DEG = 50.0
WORK_HEIGHT = 720

MAPPING_IDS = [
    "D0",
    "D1_P2P98",
    "D1_P5P95",
    "D2_R2",
    "D2_R4",
    "D2_R6",
    "D2_R10",
    "D3_LOG",
    "D3_GAMMA",
    "D4_ANCHOR",
]
MAPPING_DESCRIPTIONS = {
    "D0": "B-02.5 fixed mapping: B-01 depth_map p1/p99 -> invdepth 1/10..1; clip [1,10]",
    "D1_P2P98": "robust quantile normalization P2/P98 -> invdepth 1/10..1; clip [1,10]",
    "D1_P5P95": "robust quantile normalization P5/P95 -> invdepth 1/10..1; clip [1,10]",
    "D2_R2": "robust P2/P98 -> invdepth 1/2..1; finite near/far ratio 1:2; clip [1,2]",
    "D2_R4": "robust P2/P98 -> invdepth 1/4..1; finite near/far ratio 1:4; clip [1,4]",
    "D2_R6": "robust P2/P98 -> invdepth 1/6..1; finite near/far ratio 1:6; clip [1,6]",
    "D2_R10": "robust P2/P98 -> invdepth 1/10..1; finite near/far ratio 1:10; clip [1,10]",
    "D3_LOG": "t from P2/P98; z = 10 * (1/10)**t; nonlinear log z spacing [1,10]",
    "D3_GAMMA": "t from P2/P98; z = 1 + 9*(1-t)**0.5; nonlinear gamma=0.5 [1,10]",
    "D4_ANCHOR": "rel from P2/P98; central-50% rel median r_a; z = clip(4*r_a/max(rel,eps),1,10)",
}
ANCHOR_IDS = ["A0", "A1", "A2", "A3", "A4"]
A4_ROI_CHOICE = {"10": 0, "02": 0, "06": 0, "19": 0, "20": 0, "09": 1}
SCHEME_DEFS = {
    "B025": ("A0", "D0"),
    "S1": ("A1", "D1_P2P98"),
    "S2": ("A1", "D3_LOG"),
    "S3": ("A3", "D2_R4"),
}
FIXED_ANGLES_DEG = [-4.0, -2.0, -1.0, 1.0, 2.0, 4.0]
TARGET_PARALLAX_BANDS = [0.0025, 0.005, 0.01, 0.015, 0.02, 0.03]
CROP_FACTORS = [1.0, 1.02, 1.05, 1.08, 1.10]
THETA_MAX_DEG = 15.0


def load_b02_params() -> dict:
    with open(B02_PARAMS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _resize_depth(depth: np.ndarray, width: int, height: int) -> np.ndarray:
    t = torch.from_numpy(np.ascontiguousarray(depth, dtype=np.float32))[None, None]
    t = F.interpolate(t, size=(height, width), mode="bicubic", align_corners=False)
    return t[0, 0].numpy().astype(np.float32)


def load_sample(
    key: str,
    work_height: int = WORK_HEIGHT,
    b01_run_id: str = B01_RUN_ID,
    params: Optional[dict] = None,
    vfov_deg: float = VFOV_DEG,
) -> Dict[str, object]:
    params = params or load_b02_params()
    s = params["samples"][key]
    sample_dir = s["sample_dir"]
    img_path = Path(s["sample_file"])
    if not img_path.is_absolute():
        img_path = LIBRARY_DIR / img_path.name
    if not img_path.exists():
        img_path = LIBRARY_DIR / f"{sample_dir}.jpg"
    img = ImageOps.exif_transpose(Image.open(img_path)).convert("RGB")
    orig_w, orig_h = img.size
    work_w = max(2, int(round(orig_w * work_height / orig_h)))
    if work_w % 2:
        work_w += 1
    rgb = np.asarray(
        img.resize((work_w, work_height), Image.Resampling.LANCZOS), dtype=np.float32
    ) / 255.0
    sample_out = REPO_ROOT / "outputs" / "b01-depth" / b01_run_id / sample_dir
    depth_path = sample_out / "depth_aligned.npy"
    depth = np.load(depth_path).astype(np.float32)
    if depth.ndim == 3:
        depth = depth[0]
    if depth.shape != (work_height, work_w):
        depth_work = _resize_depth(depth, work_w, work_height)
    else:
        depth_work = depth
    dm = s["depth_map"]
    z0, rel0, inv0 = map_depth_to_z(
        depth_work, float(dm["p1"]), float(dm["p99"]), float(dm["z_near"]), float(dm["z_far"])
    )
    run_json = {}
    run_json_path = sample_out / "run.json"
    if run_json_path.exists():
        with open(run_json_path, "r", encoding="utf-8") as f:
            run_json = json.load(f)
    return {
        "key": key,
        "sample_dir": sample_dir,
        "sample_params": s,
        "image_path": str(img_path),
        "depth_path": str(depth_path),
        "b01_run_id": b01_run_id,
        "orig_width": int(orig_w),
        "orig_height": int(orig_h),
        "work_width": int(work_w),
        "work_height": int(work_height),
        "rgb": rgb.astype(np.float32),
        "depth_work": depth_work.astype(np.float32),
        "z0": z0.astype(np.float32),
        "geom": make_geometry(work_w, work_height, vfov_deg),
        "depth_map": dm,
        "roi_specs": params.get("roi_specs", {}).get(key, []),
        "b01_run_json": run_json,
    }


def apply_mapping(depth: np.ndarray, mapping_id: str, sample_params: dict) -> Tuple[np.ndarray, dict]:
    depth = np.asarray(depth, dtype=np.float32)
    finite = np.isfinite(depth)
    d = np.where(finite, depth, 0.0)
    meta: Dict[str, object] = {"mapping_id": mapping_id, "description": MAPPING_DESCRIPTIONS[mapping_id]}
    if mapping_id == "D0":
        dm = sample_params["depth_map"]
        p1, p99 = float(dm["p1"]), float(dm["p99"])
        z, rel, _ = map_depth_to_z(depth, p1, p99, float(dm["z_near"]), float(dm["z_far"]))
        meta.update({"p_lo": p1, "p_hi": p99, "z_near": float(dm["z_near"]), "z_far": float(dm["z_far"])})
    elif mapping_id.startswith("D1_") or mapping_id.startswith("D2_"):
        if mapping_id == "D1_P2P98":
            lo, hi = np.percentile(d, [2.0, 98.0])
            z_far = 10.0
        elif mapping_id == "D1_P5P95":
            lo, hi = np.percentile(d, [5.0, 95.0])
            z_far = 10.0
        else:
            lo, hi = np.percentile(d, [2.0, 98.0])
            z_far = float(mapping_id.split("_R")[1])
        lo, hi = float(lo), float(hi)
        rel = np.clip((d - lo) / max(hi - lo, 1e-8), 0.0, 1.0).astype(np.float32)
        inv = (1.0 / z_far + rel * (1.0 - 1.0 / z_far)).astype(np.float32)
        z = (1.0 / inv).astype(np.float32)
        meta.update({"p_lo": lo, "p_hi": hi, "z_near": 1.0, "z_far": z_far})
    elif mapping_id == "D3_LOG":
        lo, hi = np.percentile(d, [2.0, 98.0])
        lo, hi = float(lo), float(hi)
        t = np.clip((d - lo) / max(hi - lo, 1e-8), 0.0, 1.0).astype(np.float32)
        z = (10.0 * (0.1 ** t)).astype(np.float32)
        meta.update({"p_lo": lo, "p_hi": hi, "z_near": 1.0, "z_far": 10.0, "gamma": None})
    elif mapping_id == "D3_GAMMA":
        lo, hi = np.percentile(d, [2.0, 98.0])
        lo, hi = float(lo), float(hi)
        t = np.clip((d - lo) / max(hi - lo, 1e-8), 0.0, 1.0).astype(np.float32)
        z = (1.0 + 9.0 * np.sqrt(np.maximum(1.0 - t, 0.0))).astype(np.float32)
        meta.update({"p_lo": lo, "p_hi": hi, "z_near": 1.0, "z_far": 10.0, "gamma": 0.5})
    elif mapping_id == "D4_ANCHOR":
        lo, hi = np.percentile(d, [2.0, 98.0])
        lo, hi = float(lo), float(hi)
        rel = np.clip((d - lo) / max(hi - lo, 1e-8), 0.0, 1.0).astype(np.float32)
        h, w = rel.shape
        y0, y1 = int(round(h * 0.25)), int(round(h * 0.75))
        x0, x1 = int(round(w * 0.25)), int(round(w * 0.75))
        r_a = float(np.median(rel[y0:y1, x0:x1]))
        r_a = max(r_a, 1e-5)
        z = np.clip(4.0 * r_a / np.maximum(rel, 1e-6), 1.0, 10.0).astype(np.float32)
        meta.update({"p_lo": lo, "p_hi": hi, "z_near": 1.0, "z_far": 10.0, "anchor_target_z": 4.0, "center_rel_median": r_a})
    else:
        raise ValueError(f"unknown mapping {mapping_id}")
    z = np.where(finite, z, 1.0).astype(np.float32)
    meta["clip_low_fraction"] = float((d < float(meta["p_lo"])).mean()) if "p_lo" in meta else 0.0
    meta["clip_high_fraction"] = float((d > float(meta["p_hi"])).mean()) if "p_hi" in meta else 0.0
    zn = float(meta.get("z_near", 1.0))
    zf = float(meta.get("z_far", 10.0))
    meta["z_out_of_range_fraction"] = float(((z <= zn + 1e-6) | (z >= zf - 1e-6)).mean())
    meta["finite"] = bool(np.isfinite(z).all() and (z > 0).all())
    return z, meta


def compute_anchor(
    z: np.ndarray,
    strategy: str,
    key: str,
    geom: Dict[str, float],
    sample_params: dict,
    raw_depth: Optional[np.ndarray] = None,
    roi_list: Optional[list] = None,
    z_lo: float = 1.0,
    z_hi: float = 10.0,
) -> Dict[str, object]:
    z = np.asarray(z, dtype=np.float32)
    h, w = z.shape
    valid = np.isfinite(z) & (z > 0)
    yy, xx = np.mgrid[0:h, 0:w]
    region = ""
    pixel = [float(w) * 0.5, float(h) * 0.5]
    raw_regions = None
    if strategy == "A0":
        frac = 0.30
        y0, y1 = int(round(h * (0.5 - frac / 2))), int(round(h * (0.5 + frac / 2)))
        x0, x1 = int(round(w * (0.5 - frac / 2))), int(round(w * (0.5 + frac / 2)))
        patch = z[y0:y1, x0:x1]
        vals = patch[np.isfinite(patch) & (patch > 0)]
        anchor = float(np.median(vals)) if vals.size else float(np.median(z[valid]))
        region = "central_30pct_box"
        raw_regions = (y0, y1, x0, x1)
    elif strategy == "A1":
        y0, y1 = int(round(h * 0.25)), int(round(h * 0.75))
        x0, x1 = int(round(w * 0.25)), int(round(w * 0.75))
        patch = z[y0:y1, x0:x1]
        vals = patch[np.isfinite(patch) & (patch > 0)]
        anchor = float(np.median(vals)) if vals.size else float(np.median(z[valid]))
        region = "central_50pct_box"
        raw_regions = (y0, y1, x0, x1)
    elif strategy == "A2":
        sx = 0.25 * w
        sy = 0.25 * h
        weights = np.exp(-0.5 * (((xx + 0.5 - w / 2.0) / sx) ** 2 + ((yy + 0.5 - h / 2.0) / sy) ** 2))
        v = valid
        vals = z[v]
        wts = weights[v].astype(np.float64)
        order = np.argsort(vals)
        vals_s = vals[order].astype(np.float64)
        wts_s = wts[order]
        cum = np.cumsum(wts_s)
        anchor = float(vals_s[np.searchsorted(cum, 0.5 * cum[-1])])
        pixel = [
            float(((xx[v] + 0.5) * wts).sum() / wts.sum()),
            float(((yy[v] + 0.5) * wts).sum() / wts.sum()),
        ]
        region = "gaussian_weighted_median_sigma=0.25Wx0.25H"
    elif strategy == "A3":
        vals = z[valid]
        hist, edges = np.histogram(vals, bins=128, range=(1.0, 10.0))
        bi = int(np.argmax(hist))
        lo, hi = float(edges[bi]), float(edges[bi + 1])
        mask = valid & (z >= lo) & (z <= hi if bi == len(hist) - 1 else z < hi)
        if not mask.any():
            mask = valid
        anchor = float(np.median(z[mask]))
        pixel = [float((xx[mask] + 0.5).mean()), float((yy[mask] + 0.5).mean())]
        region = f"dominant_layer_bin_{bi}[{lo:.3f},{hi:.3f}] fraction={float(mask.mean()):.4f}"
    elif strategy == "A4":
        idx = A4_ROI_CHOICE.get(key, 0)
        roi = roi_list[idx] if roi_list and idx < len(roi_list) else None
        if roi is None:
            raise ValueError(f"A4 needs ROI spec for {key}")
        cx, cy = float(roi["center"][0]), float(roi["center"][1])
        size_px = float(roi["size"])
        ow = float(sample_params["input_width"])
        oh = float(sample_params["input_height"])
        half_w = 0.5 * size_px / ow * w
        half_h = 0.5 * size_px / oh * h
        x0, x1 = max(0, int(round(cx * w - half_w))), min(w, int(round(cx * w + half_w)))
        y0, y1 = max(0, int(round(cy * h - half_h))), min(h, int(round(cy * h + half_h)))
        patch = z[y0:y1, x0:x1]
        vals = patch[np.isfinite(patch) & (patch > 0)]
        anchor = float(np.median(vals)) if vals.size else float(np.median(z[valid]))
        pixel = [cx * w, cy * h]
        region = f"manual_roi:{roi['roi_id']} center=({cx:.3f},{cy:.3f}) size={size_px:.0f}px_box=({x0},{y0},{x1},{y1})"
        raw_regions = (y0, y1, x0, x1)
    else:
        raise ValueError(f"unknown anchor strategy {strategy}")
    anchor = float(np.clip(anchor, 1.0, 10.0))
    raw_med = None
    if raw_depth is not None and raw_regions is not None:
        y0, y1, x0, x1 = raw_regions
        rp = np.asarray(raw_depth, dtype=np.float32)[y0:y1, x0:x1]
        rv = rp[np.isfinite(rp)]
        if rv.size:
            raw_med = float(np.median(rv))
    # world anchor point at displayed pixel coordinate and mapped depth
    u, v = float(pixel[0]), float(pixel[1])
    w_anchor = np.array(
        [
            (u - geom["cx"]) / geom["fx"] * anchor,
            (v - geom["cy"]) / geom["fy"] * anchor,
            anchor,
        ],
        dtype=np.float64,
    )
    return {
        "strategy": strategy,
        "anchor_depth": anchor,
        "anchor_pixel_x": u,
        "anchor_pixel_y": v,
        "anchor_world": w_anchor,
        "anchor_region": region,
        "anchor_valid_samples": int(valid.sum()),
        "anchor_far_saturated": bool(anchor >= float(z_hi) - 1e-3),
        "anchor_near_saturated": bool(anchor <= float(z_lo) + 1e-3),
        "raw_depth_median": raw_med,
    }


def orbit_pose_about(w_anchor: np.ndarray, theta_deg: float) -> Dict[str, np.ndarray]:
    th = math.radians(float(theta_deg))
    c, s = math.cos(th), math.sin(th)
    r = np.array([[c, 0.0, -s], [0.0, 1.0, 0.0], [s, 0.0, c]], dtype=np.float64)
    cpos = np.asarray(w_anchor, dtype=np.float64) - r @ np.asarray(w_anchor, dtype=np.float64)
    return {"C": cpos, "R": r}


def reference_layers(z: np.ndarray) -> Dict[str, float]:
    good = z[np.isfinite(z) & (z > 0)]
    z_near = float(np.percentile(good, 10.0))
    z_far = float(np.percentile(good, 90.0))
    return {
        "z_near_ref": z_near,
        "z_far_ref": z_far,
        "near_count": int((good <= z_near + 1e-6).sum()),
        "far_count": int((good >= z_far - 1e-6).sum()),
        "good_count": int(good.size),
    }


def _parallax_from_points(
    pts: np.ndarray,
    zflat: np.ndarray,
    u0: np.ndarray,
    width: int,
    geom: Dict[str, float],
    pose: Dict[str, np.ndarray],
    near_mask: np.ndarray,
    far_mask: np.ndarray,
) -> Dict[str, float]:
    u, v, zc = project_world_points(pts, geom, pose)
    du = u - u0
    valid = zc > 0.05
    near = near_mask & valid
    far = far_mask & valid
    du_near = float(np.median(du[near])) if near.any() else 0.0
    du_far = float(np.median(du[far])) if far.any() else 0.0
    rel = abs(du_far - du_near) / float(width)
    absd = np.abs(du[valid])
    if absd.size == 0:
        absd = np.zeros(1)
    q = {p: float(np.percentile(absd, p)) for p in (50, 90, 95, 99)}
    return {
        "relative_parallax": rel,
        "du_near_median": du_near,
        "du_far_median": du_far,
        "disp_p50": q[50],
        "disp_p90": q[90],
        "disp_p95": q[95],
        "disp_p99": q[99],
        "disp_max": float(absd.max()),
        "disp_mean": float(absd.mean()),
    }


def motion_stats(
    z: np.ndarray,
    geom: Dict[str, float],
    pose: Dict[str, np.ndarray],
    refs: Dict[str, float],
    anchor: Dict[str, object],
) -> Dict[str, object]:
    zflat = z.reshape(-1).astype(np.float32)
    pts = source_world_points(z, geom)
    u0 = np.tile(np.arange(geom["width"]) + 0.5, geom["height"]).astype(np.float64)
    near = zflat <= refs["z_near_ref"] + 1e-6
    far = zflat >= refs["z_far_ref"] - 1e-6
    p = _parallax_from_points(pts, zflat, u0, geom["width"], geom, pose, near, far)
    c = np.asarray(pose["C"], dtype=np.float64)
    # anchor drift
    w_a = np.asarray(anchor["anchor_world"], dtype=np.float64)
    uu, vv, zc = project_world_points(w_a[None, :], geom, pose)
    drift_px = float(np.hypot(float(uu[0]) - float(anchor["anchor_pixel_x"]), float(vv[0]) - float(anchor["anchor_pixel_y"])))
    in_frame = bool(
        0 <= float(uu[0]) <= geom["width"]
        and 0 <= float(vv[0]) <= geom["height"]
        and float(zc[0]) > 0.05
    )
    out = {
        "camera_translation_units": float(np.linalg.norm(c)),
        "camera_C_x": float(c[0]),
        "camera_C_y": float(c[1]),
        "camera_C_z": float(c[2]),
        "actual_relative_parallax": p["relative_parallax"],
        "disp_p50": p["disp_p50"],
        "disp_p90": p["disp_p90"],
        "disp_p95": p["disp_p95"],
        "disp_p99": p["disp_p99"],
        "disp_max": p["disp_max"],
        "disp_mean": p["disp_mean"],
        "anchor_drift_px": drift_px,
        "anchor_drift_width_fraction": drift_px / geom["width"],
        "anchor_in_frame": in_frame,
        "theoretical_border_exposure_anchor_plane": float(
            _anchor_plane_out_of_view(geom, pose, float(anchor["anchor_depth"]))
        ),
    }
    return out


def solve_theta_for_parallax(
    z: np.ndarray,
    geom: Dict[str, float],
    anchor_world: np.ndarray,
    target_fraction: float,
    refs: Dict[str, float],
    stride: int = 2,
    theta_max: float = THETA_MAX_DEG,
    iters: int = 30,
) -> Dict[str, object]:
    zflat = z.reshape(-1).astype(np.float32)[::stride]
    pts = source_world_points(z, geom)[::stride]
    u0 = np.tile(np.arange(geom["width"]) + 0.5, geom["height"]).astype(np.float64)[::stride]
    near = zflat <= refs["z_near_ref"] + 1e-6
    far = zflat >= refs["z_far_ref"] - 1e-6
    target = float(target_fraction)
    width = geom["width"]

    def f(theta):
        pose = orbit_pose_about(anchor_world, theta)
        return _parallax_from_points(pts, zflat, u0, width, geom, pose, near, far)["relative_parallax"]

    hi = float(theta_max)
    fhi = f(hi)
    if fhi <= target * 1e-6:
        return {"theta_deg": 0.0, "reached": False, "actual_at_theta": fhi, "fhi": fhi, "iters": 0}
    if fhi < target:
        return {"theta_deg": hi, "reached": False, "actual_at_theta": fhi, "fhi": fhi, "iters": 0}
    lo = 0.0
    used = 0
    for i in range(iters):
        mid = 0.5 * (lo + hi)
        fm = f(mid)
        used = i + 1
        if fm < target:
            lo = mid
        else:
            hi = mid
        if abs(fm - target) <= max(1e-7, target * 2e-4):
            break
    theta = 0.5 * (lo + hi)
    return {"theta_deg": float(theta), "reached": True, "actual_at_theta": float(f(theta)), "fhi": fhi, "iters": used}


def process_memory_peak_mb() -> float:
    try:
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
        return float(pmc.PeakWorkingSetSize) / (1024.0 * 1024.0)
    except Exception:
        return float("nan")


def render_for(
    sample: dict,
    z: np.ndarray,
    anchor: Dict[str, object],
    method: str,
    theta_deg: float,
) -> Dict[str, object]:
    pose = orbit_pose_about(np.asarray(anchor["anchor_world"], dtype=np.float64), theta_deg)
    t0 = time.perf_counter()
    res = render_method(method, sample["rgb"], z, sample["geom"], pose, DEFAULT_PARAMS)
    ms = (time.perf_counter() - t0) * 1000.0
    return {"pose": pose, "result": res, "render_ms": ms}


def metric_row(res: dict) -> Dict[str, float]:
    m = real_metrics(res)
    out = {
        "uncovered_fraction": float(m["uncovered_fraction"]),
        "border_fraction": float(m["border_fraction"]),
        "small_hole_fraction": float(m["small_hole_fraction"]),
        "large_hole_fraction": float(m["large_hole_fraction"]),
        "internal_hole_fraction": float(m["small_plus_large_fraction"]),
        "covered_fraction": float(m["covered_fraction"]),
        "sharpness_luma_grad_mean": float(m["sharpness_luma_grad_mean"]),
    }
    if "conflict_fraction" in m:
        out["conflict_fraction"] = float(m["conflict_fraction"])
    return out


def save_rgb_png(rgb: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.clip(np.asarray(rgb, dtype=np.float32) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    Image.fromarray(arr, mode="RGB").save(path)


def write_csv(path: Path, rows: Iterable[dict]) -> None:
    rows = list(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    keys: List[str] = []
    for r in rows:
        for k in r.keys():
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in keys})
