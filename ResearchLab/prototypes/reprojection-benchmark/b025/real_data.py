"""Read-only loaders for B-01 RGB/depth and B-02 refined depths (B-02.5)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageOps

from .camera import anchor_depth, make_geometry, map_depth_to_z

REPO_ROOT = Path(__file__).resolve().parents[3]
B01_RUN_DIR = REPO_ROOT / "outputs" / "b01-depth" / "b01_main_fp32_20261216"
B02_PARAMS_PATH = (
    REPO_ROOT / "outputs" / "b02-depth-refinement" / "b02_refine_20261216b" / "params.json"
)
B02_REFINED_DIR = REPO_ROOT / "outputs" / "b02-depth-refinement" / "b02_refine_20261216b" / "refined"
LIBRARY_DIR = Path(r"G:\NRK-Spatial\ML-SHARP\test-library\images")
SAMPLE_ORDER = ["10", "02", "06", "19", "20", "09"]


def load_b02_params() -> dict:
    with open(B02_PARAMS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _resize_depth(depth: np.ndarray, width: int, height: int) -> np.ndarray:
    t = torch.from_numpy(np.ascontiguousarray(depth, dtype=np.float32))[None, None]
    t = F.interpolate(t, size=(height, width), mode="bicubic", align_corners=False)
    return t[0, 0].numpy().astype(np.float32)


def load_real_sample(
    key: str,
    work_height: int = 360,
    depth_variant: str = "R0",
    params: dict | None = None,
    vfov_deg: float = 50.0,
) -> Dict[str, object]:
    params = params or load_b02_params()
    s = params["samples"][key]
    sample_dir = s["sample_dir"]
    img_path = Path(s["sample_file"])
    if not img_path.is_absolute():
        img_path = LIBRARY_DIR / img_path.name
    if not img_path.exists():
        img_path = LIBRARY_DIR / f"{sample_dir}.jpg"
    img = Image.open(img_path)
    img = ImageOps.exif_transpose(img).convert("RGB")
    orig_w, orig_h = img.size
    work_w = int(round(orig_w * work_height / orig_h))
    work_w = max(2, work_w)
    if work_w % 2:
        work_w += 1
    rgb_img = img.resize((work_w, work_height), Image.Resampling.LANCZOS)
    rgb = np.asarray(rgb_img, dtype=np.float32) / 255.0
    if depth_variant == "R0":
        depth_path = B01_RUN_DIR / sample_dir / "depth_aligned.npy"
    else:
        depth_path = B02_REFINED_DIR / f"{sample_dir}__{depth_variant}.npy"
    depth = np.load(depth_path).astype(np.float32)
    if depth.ndim == 3:
        depth = depth[0]
    if depth.shape != (work_height, work_w):
        depth_work = _resize_depth(depth, work_w, work_height)
    else:
        depth_work = depth
    dm = s["depth_map"]
    z, rel, inv = map_depth_to_z(
        depth_work, float(dm["p1"]), float(dm["p99"]), float(dm["z_near"]), float(dm["z_far"])
    )
    geom = make_geometry(work_w, work_height, vfov_deg)
    anchor = anchor_depth(z)
    return {
        "key": key,
        "sample_dir": sample_dir,
        "image_path": str(img_path),
        "depth_variant": depth_variant,
        "depth_path": str(depth_path),
        "orig_width": int(orig_w),
        "orig_height": int(orig_h),
        "work_width": int(work_w),
        "work_height": int(work_height),
        "rgb": rgb.astype(np.float32),
        "z": z.astype(np.float32),
        "rel_depth": rel,
        "depth_p1": float(dm["p1"]),
        "depth_p99": float(dm["p99"]),
        "z_near": float(dm["z_near"]),
        "z_far": float(dm["z_far"]),
        "geom": geom,
        "anchor_depth": float(anchor),
    }
