"""Shared read-only helpers, PLY hashing, color-space conversion, and PyTorch CUDA
1.18M-Gaussian depth & anisotropy stretch rasterizer for C-04C.

Strictly scoped to G:\\NRK-Spatial\\experiments\\C04C\\.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import torch
import torch.nn.functional as F

ROOT = Path(r"G:\NRK-Spatial")
EXP = Path(__file__).resolve().parents[1]
SCRIPTS = EXP / "scripts"
SRC = EXP / "src"
TESTS = EXP / "tests"
DATA = EXP / "data"
RENDERS = EXP / "renders"
MASKS = EXP / "masks"
CROPS = EXP / "crops"
FIGURES = EXP / "figures"
VIDEOS = EXP / "videos"
LOGS = EXP / "logs"

DEG = math.pi / 180.0
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

SAMPLES: Dict[str, Dict[str, Any]] = {
    "test_10_portrait": {
        "label": "10_portrait (人像与汽车)",
        "ply": ROOT / "ML-SHARP" / "outputs" / "dimensity" / "test_10_portrait.ply",
        "expected_sha256": "b58d1b1bf6806094cf701daefe94707d2fc52bd033730fc56e4e9ae35bb5d56d",
    },
    "test_02_macro": {
        "label": "02_macro (松针与水滴微距)",
        "ply": ROOT / "ML-SHARP" / "outputs" / "dimensity" / "test_02_macro.ply",
        "expected_sha256": "643bc04b57821dbde9df75073355d3e0f8afa4f0f837de86b393d3f02963d672",
    },
    "06_architecture_blue_sky": {
        "label": "06_architecture (大景深建筑与蓝天)",
        "ply": ROOT / "ML-SHARP" / "outputs" / "quality-compare" / "windows-fp32" / "06_architecture_blue_sky" / "06_architecture_blue_sky.ply",
        "expected_sha256": "4684f312d5f6c9f61f482692ed4797e28566de1442048815a702942c1411638d",
    },
    "heic_landscape": {
        "label": "heic_landscape (OPPO HEIC 横向树林水面天鹅)",
        "ply": Path(r"G:\NRK-Backups\HEIC-OPPO-20261217\landscape.ply"),
        "expected_sha256": "feb497f2e672f13fa5cb878c958ab8a282b1cf72fbdf76207ea6b664c6c25c56",
    },
    "heic_portrait": {
        "label": "heic_portrait (OPPO HEIC 纵向树林水面皮划艇)",
        "ply": Path(r"G:\NRK-Backups\HEIC-OPPO-20261217\portrait.ply"),
        "expected_sha256": "f22b13d8d605f01714971067c8919f35c4f18483061fa14cddc231bee29f0b09",
    },
}


def ensure_dirs() -> None:
    for d in (SCRIPTS, SRC, TESTS, DATA, RENDERS, MASKS, CROPS, FIGURES, VIDEOS, LOGS):
        d.mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_input_ply_hashes() -> Dict[str, str]:
    out = {}
    for k, spec in SAMPLES.items():
        actual = sha256_file(spec["ply"])
        if actual != spec["expected_sha256"]:
            raise RuntimeError(f"SHA mismatch on {k}: {actual}")
        out[k] = actual
    return out


def next_run_log_path(prefix: str = "regression") -> Path:
    ensure_dirs()
    idx = 1
    while (LOGS / f"run_{idx:02d}_{prefix}.txt").exists():
        idx += 1
    return LOGS / f"run_{idx:02d}_{prefix}.txt"


def srgb_to_linear_np(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0).astype(np.float32)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


def linear_to_srgb_np(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0).astype(np.float32)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * (np.maximum(x, 1e-8) ** (1.0 / 2.4)) - 0.055).astype(np.float32)


def srgb_to_linear_t(x: torch.Tensor) -> torch.Tensor:
    x = x.clamp(0.0, 1.0)
    return torch.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055).clamp_min(1e-8).pow(2.4))


def linear_to_srgb_t(x: torch.Tensor) -> torch.Tensor:
    x = x.clamp(0.0, 1.0)
    return torch.where(x <= 0.0031308, x * 12.92, 1.055 * x.clamp_min(1e-8).pow(1.0 / 2.4) - 0.055)


def parse_ply_vertices_and_meta(path: Path) -> Tuple[np.ndarray, Dict[str, Any]]:
    with open(path, "rb") as f:
        data = f.read(64 * 1024)
    end = data.find(b"end_header")
    line_end = data.find(b"\n", end) + 1
    text = data[:line_end].decode("latin1")
    elements = []
    cur = None
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "element":
            cur = {"name": parts[1], "count": int(parts[2]), "properties": []}
            elements.append(cur)
        elif parts[0] == "property" and cur is not None:
            cur["properties"].append((parts[1], parts[2]))
    type_map = {
        "char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1",
        "short": "i2", "int16": "i2", "ushort": "u2", "uint16": "u2",
        "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4",
        "float": "f4", "float32": "f4", "double": "f8", "float64": "f8",
    }
    offset = line_end
    verts = None
    meta: Dict[str, Any] = {}
    for el in elements:
        dt = np.dtype({"names": [n for _, n in el["properties"]], "formats": ["<" + type_map[t] for t, _ in el["properties"]]})
        nbytes = dt.itemsize * el["count"]
        if el["name"] == "vertex":
            mm = np.memmap(path, dtype=dt, mode="r", offset=offset, shape=(el["count"],))
            verts = np.array(mm)
        else:
            raw = np.fromfile(path, dtype=dt, count=el["count"], offset=offset)
            if len(el["properties"]) == 1:
                meta[el["name"]] = raw[el["properties"][0][1]].tolist()
        offset += nbytes
    intr = meta.get("intrinsic")
    size = meta.get("image_size")
    if intr and size:
        fx, fy, w, h = float(intr[0]), float(intr[4]), int(size[0]), int(size[1])
        meta["fov_y_deg"] = math.degrees(2.0 * math.atan(h / (2.0 * fy)))
        meta["fov_x_deg"] = math.degrees(2.0 * math.atan(w / (2.0 * fx)))
        meta["width"], meta["height"] = w, h
    return verts, meta


def camera_basis_t(pose: Dict[str, Any], device: torch.device = DEVICE):
    pitch = math.radians(float(pose["angles"]["x"]))
    yaw = math.radians(float(pose["angles"]["y"]))
    cp, sp = math.cos(pitch), math.sin(pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)
    f = torch.tensor([-sy * cp, sp, -cy * cp], device=device, dtype=torch.float32)
    r = torch.tensor([cy, 0.0, -sy], device=device, dtype=torch.float32)
    u = torch.cross(r, f, dim=0)
    pos = torch.tensor([float(pose["position"]["x"]), float(pose["position"]["y"]), float(pose["position"]["z"])], device=device, dtype=torch.float32)
    return pos, r, u, f


def view_tans(width: int, height: int, fov_deg: float, horizontal_fov: bool) -> Tuple[float, float]:
    aspect = width / max(1, height)
    half = math.tan(math.radians(fov_deg) * 0.5)
    if horizontal_fov:
        return half, half / aspect
    return half * aspect, half


class PlyDepthAnisoProxy:
    """Fast PyTorch CUDA proxy rasterizer over ALL 1,179,648 PLY Gaussians.

    Produces pixel-aligned:
    - z_near (H, W): nearest confident opaque surface depth (used for foreground/background separation & P3 reprojection)
    - z_far  (H, W): weighted mean depth of visible splats
    - aniso_max (H, W): max projected Gaussian axis ratio (anisotropy stretch proxy)
    - proj_rad (H, W): max projected Gaussian footprint radius in pixels
    - density  (H, W): accumulated opacity mass per pixel
    """

    def __init__(self, sample_key: str):
        self.sample_key = sample_key
        verts, meta = parse_ply_vertices_and_meta(SAMPLES[sample_key]["ply"])
        self.meta = meta
        xyz = np.empty((verts.shape[0], 3), dtype=np.float32)
        xyz[:, 0] = -verts["x"].astype(np.float32)
        xyz[:, 1] = -verts["y"].astype(np.float32)
        xyz[:, 2] = verts["z"].astype(np.float32)
        op = np.clip(verts["opacity"].astype(np.float32), -40.0, 40.0)
        alpha = np.where(op >= 0, 1.0 / (1.0 + np.exp(-op)), np.exp(op) / (1.0 + np.exp(op))).astype(np.float32)
        sc = np.exp(np.clip(np.column_stack([verts["scale_0"], verts["scale_1"], verts["scale_2"]]).astype(np.float32), -20.0, 20.0))
        ratio = (sc.max(axis=1) / np.maximum(sc.min(axis=1), 1e-8)).astype(np.float32)
        r_max = sc.max(axis=1).astype(np.float32)
        # Keep alpha >= 0.03 points for geometric depth & stretch proxy (cuts noise, preserves real surfaces)
        keep = np.isfinite(xyz).all(axis=1) & np.isfinite(alpha) & (alpha >= 0.03)
        self.xyz = torch.from_numpy(xyz[keep]).to(DEVICE)
        self.alpha = torch.from_numpy(alpha[keep]).to(DEVICE)
        self.ratio = torch.from_numpy(ratio[keep]).to(DEVICE)
        self.r_max = torch.from_numpy(r_max[keep]).to(DEVICE)
        self.n_kept = int(keep.sum())

    @torch.no_grad()
    def render_maps(self, pose: Dict[str, Any], width: int, height: int, horizontal_fov: bool) -> Dict[str, np.ndarray]:
        t0 = time.perf_counter()
        pos, r, u, f = camera_basis_t(pose, DEVICE)
        tan_h, tan_v = view_tans(width, height, float(pose["fov"]), horizontal_fov)
        d = self.xyz - pos[None, :]
        z = d @ f
        vis = z > 0.05
        if not bool(vis.any()):
            zeros = np.zeros((height, width), dtype=np.float32)
            return {"z_near": zeros, "z_bg": zeros, "aniso_max": zeros, "proj_rad": zeros, "density": zeros, "ms": 0.0}

        d = d[vis]
        z = z[vis]
        alp = self.alpha[vis]
        rat = self.ratio[vis]
        rmax = self.r_max[vis]
        xc = d @ r
        yc = d @ u
        un = xc / (z * tan_h)
        vn = yc / (z * tan_v)
        in_f = (un >= -1.02) & (un <= 1.02) & (vn >= -1.02) & (vn <= 1.02)
        un, vn, z, alp, rat, rmax = un[in_f], vn[in_f], z[in_f], alp[in_f], rat[in_f], rmax[in_f]

        # Compute pixel coordinates (y=0 top matches PNG image rows!)
        px = ((un + 1.0) * 0.5 * width).long()
        py = ((1.0 - (vn + 1.0) * 0.5) * height).long()
        ok = (px >= 0) & (px < width) & (py >= 0) & (py < height)
        px, py, z, alp, rat, rmax = px[ok], py[ok], z[ok], alp[ok], rat[ok], rmax[ok]
        idx = py * width + px
        n_pix = width * height

        # Pixel focal scale (square pixels: width/(2*tan_h) == height/(2*tan_v))
        f_px = 0.5 * width / tan_h
        proj_r_px = (rmax * f_px / z).clamp(0.0, 200.0)

        # Opacity-gated nearest surface depth (alpha >= 0.15 prevents ghost wisps owning z_near)
        op_mask = alp >= 0.15
        z_near = torch.full((n_pix,), float("inf"), device=DEVICE, dtype=torch.float32)
        if bool(op_mask.any()):
            z_near.scatter_reduce_(0, idx[op_mask], z[op_mask], reduce="amin", include_self=True)
        # Fill remaining empty center pixels with any alpha >= 0.03 nearest depth
        z_any = torch.full((n_pix,), float("inf"), device=DEVICE, dtype=torch.float32)
        z_any.scatter_reduce_(0, idx, z, reduce="amin", include_self=True)
        z_near = torch.where(torch.isfinite(z_near), z_near, z_any)

        # Background-side max reliable depth per pixel (for occlusion detection)
        z_bg = torch.zeros((n_pix,), device=DEVICE, dtype=torch.float32)
        if bool(op_mask.any()):
            z_bg.scatter_reduce_(0, idx[op_mask], z[op_mask], reduce="amax", include_self=True)

        # Weighted density & max anisotropic stretch proxy (only count visible front-surface contributors!)
        density = torch.zeros((n_pix,), device=DEVICE, dtype=torch.float32)
        density.scatter_add_(0, idx, alp)

        # Front-band mask: splat within 12% of pixel's z_near (prevents hidden stretched BG splats flagging clean FG!)
        front_ok = op_mask & torch.isfinite(z_near[idx]) & (z <= z_near[idx] * 1.12 + 0.05)
        aniso_max = torch.zeros((n_pix,), device=DEVICE, dtype=torch.float32)
        proj_rad = torch.zeros((n_pix,), device=DEVICE, dtype=torch.float32)
        if bool(front_ok.any()):
            aniso_max.scatter_reduce_(0, idx[front_ok], rat[front_ok], reduce="amax", include_self=True)
            proj_rad.scatter_reduce_(0, idx[front_ok], proj_r_px[front_ok], reduce="amax", include_self=True)

        # Slight 3x3 closing for sparse point-center gaps in z_near (conservative minimum-valid fill)
        zn_2d = z_near.view(1, 1, height, width)
        valid_zn = torch.isfinite(zn_2d).float()
        zn_safe = torch.where(torch.isfinite(zn_2d), zn_2d, torch.zeros_like(zn_2d))
        inv_z = torch.where(torch.isfinite(zn_2d), 1.0 / zn_2d.clamp_min(0.05), torch.zeros_like(zn_2d))
        # Take max inverse depth (= nearest surface) only when center pixel had no splat center hit
        inv_dil = F.max_pool2d(inv_z, 3, stride=1, padding=1)
        z_filled = torch.where(valid_zn > 0.5, zn_safe, torch.where(inv_dil > 0, 1.0 / inv_dil.clamp_min(1e-6), torch.zeros_like(zn_safe)))

        if DEVICE.type == "cuda":
            torch.cuda.synchronize()
        ms = (time.perf_counter() - t0) * 1000.0
        return {
            "z_near": z_filled[0, 0].cpu().numpy(),
            "z_raw_valid": valid_zn[0, 0].cpu().numpy() > 0.5,
            "z_bg": z_bg.view(height, width).cpu().numpy(),
            "aniso_max": aniso_max.view(height, width).cpu().numpy(),
            "proj_rad": proj_rad.view(height, width).cpu().numpy(),
            "density": density.view(height, width).cpu().numpy(),
            "ms": ms,
        }


def json_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return v if math.isfinite(v) else None
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    if isinstance(obj, np.ndarray):
        return json_safe(obj.tolist())
    if isinstance(obj, Path):
        return str(obj)
    return obj
