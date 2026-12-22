"""Shared read-only helpers and geometry primitives for C-04B experiments.

Does NOT modify any original PLY, C04A files, or production Android/Web files.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path(r"G:\NRK-Spatial")
EXP = ROOT / "experiments" / "C04B"
SCRIPTS = EXP / "scripts"
SRC = EXP / "src"
TESTS = EXP / "tests"
DATA = EXP / "data"
RENDERS = EXP / "renders"
CROPS = EXP / "crops"
FIGURES = EXP / "figures"
VIDEOS = EXP / "videos"
LOGS = EXP / "logs"

DEG = math.pi / 180.0
MAX_PITCH = 85.0
AUTO_MAX_SWING_DEG = 6.0
GYRO_CAMERA_LIMIT_DEG = 3.0
SH_C0 = 0.28209479177387814

# Only the five explicitly authorized PLY inputs (no scanning of G:\NRK-Backups).
SAMPLES: Dict[str, Dict[str, Any]] = {
    "test_10_portrait": {
        "label": "10_portrait (人像与汽车)",
        "short": "10_portrait",
        "backend": "Android QNN full (dimensity)",
        "ply": ROOT / "ML-SHARP" / "outputs" / "dimensity" / "test_10_portrait.ply",
        "expected_sha256": "b58d1b1bf6806094cf701daefe94707d2fc52bd033730fc56e4e9ae35bb5d56d",
        "scene_type": "portrait",
    },
    "test_02_macro": {
        "label": "02_macro (松针与水滴微距)",
        "short": "02_macro",
        "backend": "Android QNN full (dimensity)",
        "ply": ROOT / "ML-SHARP" / "outputs" / "dimensity" / "test_02_macro.ply",
        "expected_sha256": "643bc04b57821dbde9df75073355d3e0f8afa4f0f837de86b393d3f02963d672",
        "scene_type": "macro",
    },
    "06_architecture_blue_sky": {
        "label": "06_architecture (大景深建筑与蓝天)",
        "short": "06_architecture",
        "backend": "Windows FP32 CUDA",
        "ply": ROOT / "ML-SHARP" / "outputs" / "quality-compare" / "windows-fp32" / "06_architecture_blue_sky" / "06_architecture_blue_sky.ply",
        "expected_sha256": "4684f312d5f6c9f61f482692ed4797e28566de1442048815a702942c1411638d",
        "scene_type": "architecture",
    },
    "heic_landscape": {
        "label": "heic_landscape (OPPO HEIC 横向树林水面天鹅)",
        "short": "heic_landscape",
        "backend": "Android QNN full (OPPO HEIC)",
        "ply": Path(r"G:\NRK-Backups\HEIC-OPPO-20261217\landscape.ply"),
        "expected_sha256": "feb497f2e672f13fa5cb878c958ab8a282b1cf72fbdf76207ea6b664c6c25c56",
        "scene_type": "landscape_water",
    },
    "heic_portrait": {
        "label": "heic_portrait (OPPO HEIC 纵向树林水面皮划艇)",
        "short": "heic_portrait",
        "backend": "Android QNN full (OPPO HEIC)",
        "ply": Path(r"G:\NRK-Backups\HEIC-OPPO-20261217\portrait.ply"),
        "expected_sha256": "f22b13d8d605f01714971067c8919f35c4f18483061fa14cddc231bee29f0b09",
        "scene_type": "portrait_water",
    },
}

VIEWPORTS = {
    "desktop_1264x805": {"width": 1264, "height": 805, "label": "1264×805 桌面横屏"},
    "oppo_360x792": {"width": 360, "height": 792, "label": "360×792 OPPO 等比例竖屏"},
    "mobile_412x915": {"width": 412, "height": 915, "label": "412×915 手机竖屏"},
    "mobile_800x360": {"width": 800, "height": 360, "label": "800×360 手机横屏"},
}


def ensure_dirs() -> None:
    for d in (SCRIPTS, SRC, TESTS, DATA, RENDERS, CROPS, FIGURES, VIDEOS, LOGS):
        d.mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_header(path: Path) -> Dict[str, Any]:
    with open(path, "rb") as f:
        data = f.read(64 * 1024)
    end = data.find(b"end_header")
    if end < 0:
        raise ValueError(f"end_header not found in {path}")
    line_end = data.find(b"\n", end)
    if line_end < 0:
        raise ValueError(f"unterminated header in {path}")
    line_end += 1
    text = data[:line_end].decode("latin1")
    fmt = None
    elements: List[Dict[str, Any]] = []
    cur = None
    comments: List[str] = []
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "format":
            fmt = parts[1]
        elif parts[0] == "comment":
            comments.append(line[len("comment"):].strip())
        elif parts[0] == "element":
            cur = {"name": parts[1], "count": int(parts[2]), "properties": []}
            elements.append(cur)
        elif parts[0] == "property" and cur is not None:
            cur["properties"].append((parts[1], parts[2]))
    return {
        "path": str(path),
        "format": fmt,
        "header_bytes": line_end,
        "comments": comments,
        "elements": elements,
        "text": text,
    }


def element_dtype(el: Dict[str, Any], endian: str = "<") -> np.dtype:
    type_map = {
        "char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1",
        "short": "i2", "int16": "i2", "ushort": "u2", "uint16": "u2",
        "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4",
        "float": "f4", "float32": "f4", "double": "f8", "float64": "f8",
    }
    names, formats = [], []
    for typ, name in el["properties"]:
        names.append(name)
        formats.append(endian + type_map[typ])
    return np.dtype({"names": names, "formats": formats})


def load_ply(path: Path, with_metadata: bool = True) -> Tuple[np.ndarray, Dict[str, Any]]:
    header = parse_header(path)
    if header["format"] != "binary_little_endian":
        raise ValueError(f"unexpected PLY format {header['format']}")
    offset = header["header_bytes"]
    meta: Dict[str, Any] = {}
    verts = None
    for el in header["elements"]:
        dt = element_dtype(el)
        nbytes = dt.itemsize * el["count"]
        if el["name"] == "vertex":
            mm = np.memmap(path, dtype=dt, mode="r", offset=offset, shape=(el["count"],))
            verts = np.array(mm)
        elif with_metadata:
            raw = np.fromfile(path, dtype=dt, count=el["count"], offset=offset)
            if len(el["properties"]) == 1:
                meta[el["name"]] = raw[el["properties"][0][1]].tolist()
            else:
                meta[el["name"]] = raw.tolist()
        offset += nbytes
    if verts is None:
        raise ValueError("no vertex element")
    meta["header"] = header
    meta["vertex_count"] = int(verts.shape[0])
    meta["vertex_dtype"] = str(verts.dtype)
    meta["vertex_bytes"] = int(verts.dtype.itemsize * verts.shape[0])
    meta["data_offset"] = int(header["header_bytes"])
    meta["file_size"] = int(path.stat().st_size)
    return verts, meta


def camera_fov_from_meta(meta: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    intr = meta.get("intrinsic")
    size = meta.get("image_size")
    if not intr or not size:
        return None
    fx, fy, cx, cy = float(intr[0]), float(intr[4]), float(intr[2]), float(intr[5])
    w, h = int(size[0]), int(size[1])
    return {
        "fx": fx,
        "fy": fy,
        "cx": cx,
        "cy": cy,
        "width": w,
        "height": h,
        "aspect": w / h,
        "fov_y_deg": math.degrees(2.0 * math.atan(h / (2.0 * fy))),
        "fov_x_deg": math.degrees(2.0 * math.atan(w / (2.0 * fx))),
    }


def sigmoid_stable(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    out = np.empty_like(x, dtype=np.float64)
    pos = x >= 0
    neg = ~pos
    out[pos] = 1.0 / (1.0 + np.exp(-np.clip(x[pos], -80.0, 80.0)))
    ex = np.exp(np.clip(x[neg], -80.0, 80.0))
    out[neg] = ex / (1.0 + ex)
    out[np.isposinf(x)] = 1.0
    out[np.isneginf(x)] = 0.0
    return out


def viewer_xyz(v: np.ndarray) -> np.ndarray:
    xyz = np.empty((v.shape[0], 3), dtype=np.float64)
    xyz[:, 0] = -v["x"].astype(np.float64)
    xyz[:, 1] = -v["y"].astype(np.float64)
    xyz[:, 2] = v["z"].astype(np.float64)
    return xyz


def sample_indices(vertex_count: int, max_points: int = 4096) -> np.ndarray:
    desired = min(max_points, vertex_count)
    return np.floor((np.arange(desired) + 0.5) * vertex_count / desired).astype(np.int64)


def extract_viewer_samples(verts: np.ndarray, max_points: int = 4096) -> Dict[str, np.ndarray]:
    idx = sample_indices(len(verts), max_points)
    sub = verts[idx]
    xyz = viewer_xyz(sub)
    alpha = sigmoid_stable(sub["opacity"])
    scales = np.exp(
        np.clip(
            np.column_stack([sub["scale_0"], sub["scale_1"], sub["scale_2"]]).astype(np.float64),
            -25.0,
            25.0,
        )
    )
    rgb = np.clip(
        0.5 + SH_C0 * np.column_stack([sub["f_dc_0"], sub["f_dc_1"], sub["f_dc_2"]]).astype(np.float64),
        0.0,
        1.0,
    )
    return {"idx": idx, "xyz": xyz, "alpha": alpha, "scales": scales, "rgb": rgb}


def forward_vec(angles: Dict[str, float]) -> np.ndarray:
    pitch = angles["x"] * DEG
    yaw = angles["y"] * DEG
    cp = math.cos(pitch)
    return np.array([-math.sin(yaw) * cp, math.sin(pitch), -math.cos(yaw) * cp], dtype=np.float64)


def right_vec(angles: Dict[str, float]) -> np.ndarray:
    yaw = angles["y"] * DEG
    return np.array([math.cos(yaw), 0.0, -math.sin(yaw)], dtype=np.float64)


def up_vec(forward: np.ndarray, right: np.ndarray) -> np.ndarray:
    return np.cross(right, forward)


def clone_pose(pose: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "position": {"x": float(pose["position"]["x"]), "y": float(pose["position"]["y"]), "z": float(pose["position"]["z"])},
        "angles": {"x": float(pose["angles"]["x"]), "y": float(pose["angles"]["y"]), "z": float(pose["angles"]["z"])},
        "distance": float(pose["distance"]),
        "fov": float(pose["fov"]),
    }


def base_pose(fov: float, distance: float = 5.0) -> Dict[str, Any]:
    return {
        "position": {"x": 0.0, "y": 0.0, "z": 0.0},
        "angles": {"x": 0.0, "y": -180.0, "z": 0.0},
        "distance": float(distance),
        "fov": float(fov),
    }


def focus_point(pose: Dict[str, Any], distance_override: Optional[float] = None) -> Dict[str, float]:
    f = forward_vec(pose["angles"])
    d = float(pose["distance"] if distance_override is None else distance_override)
    p = pose["position"]
    return {"x": p["x"] + f[0] * d, "y": p["y"] + f[1] * d, "z": p["z"] + f[2] * d}


def camera_basis(angles: Dict[str, float]) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    f = forward_vec(angles)
    r = right_vec(angles)
    u = up_vec(f, r)
    return r, u, f


def orbit_pose_around_point(
    base: Dict[str, Any],
    anchor: np.ndarray | Dict[str, float],
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
) -> Dict[str, Any]:
    """Orbit camera rigidly around an arbitrary 3D anchor point.

    Rotates camera basis from base.angles to (pitch+pitch_deg, yaw+yaw_deg) and
    transforms (p0 - anchor) by the exact relative basis rotation R_new @ R_base^T
    so the anchor's screen projection stays invariant even when off-axis.
    """
    pose = clone_pose(base)
    if not yaw_deg and not pitch_deg:
        return pose
    if isinstance(anchor, dict):
        a = np.array([anchor["x"], anchor["y"], anchor["z"]], dtype=np.float64)
    else:
        a = np.asarray(anchor, dtype=np.float64)
    p0 = np.array([base["position"]["x"], base["position"]["y"], base["position"]["z"]], dtype=np.float64)
    r0, u0, f0 = camera_basis(base["angles"])
    R0 = np.column_stack([r0, u0, f0])  # camera local -> world

    pitch = max(-MAX_PITCH, min(MAX_PITCH, base["angles"]["x"] + pitch_deg))
    yaw = base["angles"]["y"] + yaw_deg
    new_angles = {"x": pitch, "y": yaw, "z": base["angles"]["z"]}
    r1, u1, f1 = camera_basis(new_angles)
    R1 = np.column_stack([r1, u1, f1])

    p1 = a + R1 @ (R0.T @ (p0 - a))
    pose["position"] = {"x": float(p1[0]), "y": float(p1[1]), "z": float(p1[2])}
    pose["angles"] = new_angles
    return pose


def view_tans(aspect: float, fov_deg: float, horizontal_fov: bool = True) -> Tuple[float, float]:
    half = math.tan(fov_deg * DEG * 0.5)
    if horizontal_fov:
        return half, half / aspect
    return half * aspect, half


def project_point(
    pose: Dict[str, Any], aspect: float, horizontal_fov: bool, xyz: np.ndarray
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    f = forward_vec(pose["angles"])
    r = right_vec(pose["angles"])
    u = up_vec(f, r)
    tan_h, tan_v = view_tans(aspect, pose["fov"], horizontal_fov)
    d = xyz - np.array([pose["position"]["x"], pose["position"]["y"], pose["position"]["z"]])
    depth = d @ f
    xc = d @ r
    yc = d @ u
    with np.errstate(divide="ignore", invalid="ignore"):
        uu = xc / (depth * tan_h)
        vv = yc / (depth * tan_v)
    return uu, vv, depth


def camera_to_pixel(
    pose: Dict[str, Any],
    aspect: float,
    horizontal_fov: bool,
    point: Any,
    viewport: Tuple[int, int] = (1264, 805),
) -> Dict[str, Any]:
    if isinstance(point, dict):
        point = [point["x"], point["y"], point["z"]]
    uu, vv, depth = project_point(pose, aspect, horizontal_fov, np.asarray(point, dtype=np.float64))
    w, h = viewport
    return {
        "u": float(uu),
        "v": float(vv),
        "depth": float(depth),
        "px": float((uu + 1.0) * 0.5 * w),
        "py": float((1.0 - (vv + 1.0) * 0.5) * h),
        "in_frame": bool(depth > 1e-4 and -1.0 <= uu <= 1.0 and -1.0 <= vv <= 1.0),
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
