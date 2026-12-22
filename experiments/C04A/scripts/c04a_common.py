"""Shared read-only helpers for C-04A diagnostics.

Geometry and parallax formulas are a direct Python port of the production
viewer's virtual-camera.js (measurement only; production files are not touched).
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(r"G:\NRK-Spatial")
EXP = ROOT / "experiments" / "C04A"
DATA = EXP / "data"
RENDERS = EXP / "renders"
CROPS = EXP / "crops"
VIDEOS = EXP / "videos"
LOGS = EXP / "logs"

DEG = math.pi / 180.0
MAX_PITCH = 85.0
AUTO_MAX_SWING_DEG = 6.0
GYRO_CAMERA_LIMIT_DEG = 3.0

SAMPLES = {
    "test_10_portrait": {
        "label": "10_portrait (人像与汽车)",
        "short": "10_portrait",
        "ply": ROOT / "ML-SHARP" / "outputs" / "dimensity" / "test_10_portrait.ply",
        "fov_expected": 20.31,
    },
    "test_02_macro": {
        "label": "02_macro (松针微距)",
        "short": "02_macro",
        "ply": ROOT / "ML-SHARP" / "outputs" / "dimensity" / "test_02_macro.ply",
        "fov_expected": 8.61,
    },
    "06_architecture_blue_sky": {
        "label": "06_architecture (建筑与天空)",
        "short": "06_architecture",
        "ply": ROOT / "ML-SHARP" / "outputs" / "quality-compare" / "windows-fp32"
        / "06_architecture_blue_sky" / "06_architecture_blue_sky.ply",
        "fov_expected": 63.43,
    },
}

HEADER_FIELDS = [
    "x", "y", "z",
    "f_dc_0", "f_dc_1", "f_dc_2",
    "opacity",
    "scale_0", "scale_1", "scale_2",
    "rot_0", "rot_1", "rot_2", "rot_3",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_header(path: Path):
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
    lines = text.splitlines()
    fmt = None
    elements = []
    cur = None
    comments = []
    for line in lines:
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


def element_dtype(el, endian="<"):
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


def load_ply(path: Path, with_metadata=True):
    """Return (vertices structured array, metadata dict)."""
    header = parse_header(path)
    if header["format"] != "binary_little_endian":
        raise ValueError(f"unexpected PLY format {header['format']}")
    offset = header["header_bytes"]
    meta = {}
    verts = None
    for el in header["elements"]:
        dt = element_dtype(el)
        nbytes = dt.itemsize * el["count"]
        if el["name"] == "vertex":
            mm = np.memmap(path, dtype=dt, mode="r", offset=offset, shape=(el["count"],))
            verts = np.array(mm)
        elif with_metadata:
            raw = np.fromfile(path, dtype=dt, count=el["count"], offset=offset)
            if el["name"] in ("extrinsic", "intrinsic", "image_size", "frame", "disparity", "color_space", "version"):
                meta[el["name"]] = raw.tolist()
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


def camera_fov_from_meta(meta):
    intr = meta.get("intrinsic")
    size = meta.get("image_size")
    if not intr or not size:
        return None
    # row-major 3x3 intrinsic: fx 0 cx / 0 fy cy / 0 0 1
    fx, fy, cx, cy = intr[0], intr[4], intr[2], intr[5]
    w, h = int(size[0]), int(size[1])
    return {
        "fx": fx, "fy": fy, "cx": cx, "cy": cy, "width": w, "height": h,
        "aspect": w / h,
        "fov_y_deg": math.degrees(2 * math.atan(h / (2 * fy))),
    }


def viewer_xyz(v):
    """PLY -> viewer world: entity rotation (0,0,180 deg) => (-x,-y,z)."""
    xyz = np.empty((v.shape[0], 3), dtype=np.float64)
    xyz[:, 0] = -v["x"].astype(np.float64)
    xyz[:, 1] = -v["y"].astype(np.float64)
    xyz[:, 2] = v["z"].astype(np.float64)
    return xyz


def forward_vec(angles):
    pitch = angles["x"] * DEG
    yaw = angles["y"] * DEG
    cp = math.cos(pitch)
    return np.array([-math.sin(yaw) * cp, math.sin(pitch), -math.cos(yaw) * cp])


def right_vec(angles):
    yaw = angles["y"] * DEG
    return np.array([math.cos(yaw), 0.0, -math.sin(yaw)])


def up_vec(forward, right):
    return np.cross(right, forward)


def clone_pose(pose):
    return {
        "position": dict(pose["position"]),
        "angles": dict(pose["angles"]),
        "distance": pose["distance"],
        "fov": pose["fov"],
    }


def base_pose(fov):
    return {
        "position": {"x": 0.0, "y": 0.0, "z": 0.0},
        "angles": {"x": 0.0, "y": -180.0, "z": 0.0},
        "distance": 5.0,
        "fov": float(fov),
    }


def focus_point(pose):
    f = forward_vec(pose["angles"])
    d = pose["distance"]
    p = pose["position"]
    return {
        "x": p["x"] + f[0] * d,
        "y": p["y"] + f[1] * d,
        "z": p["z"] + f[2] * d,
    }


def orbit_pose_around_anchor(base, yaw_deg=0.0, pitch_deg=0.0):
    pose = clone_pose(base)
    if not yaw_deg and not pitch_deg:
        return pose
    anchor = focus_point(base)
    pitch = max(-MAX_PITCH, min(MAX_PITCH, base["angles"]["x"] + pitch_deg))
    yaw = base["angles"]["y"] + yaw_deg
    f = forward_vec({"x": pitch, "y": yaw, "z": 0.0})
    d = base["distance"]
    pose["position"] = {
        "x": anchor["x"] - f[0] * d,
        "y": anchor["y"] - f[1] * d,
        "z": anchor["z"] - f[2] * d,
    }
    pose["angles"] = {"x": pitch, "y": yaw, "z": base["angles"]["z"]}
    return pose


def view_tans(aspect, fov_deg, horizontal_fov=True):
    half = math.tan(fov_deg * DEG * 0.5)
    if horizontal_fov:
        return half, half / aspect
    return half * aspect, half


def project_point(pose, aspect, horizontal_fov, xyz):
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


def prepare_visible(base, view, viewer_samples):
    """Port of virtual-camera.js prepareVisible over 4096 viewer sample points."""
    s = np.asarray(viewer_samples, dtype=np.float64)
    if s.shape[0] < 6:
        return None
    f = forward_vec(base["angles"])
    r = right_vec(base["angles"])
    u = up_vec(f, r)
    tan_h, tan_v = view_tans(view["aspect"], base["fov"], view["horizontalFov"])
    p = np.array([base["position"]["x"], base["position"]["y"], base["position"]["z"]])
    d = s - p
    depth = d @ f
    xc = d @ r
    yc = d @ u
    mask = (depth > 1e-4)
    with np.errstate(divide="ignore", invalid="ignore"):
        uu = xc / (depth * tan_h)
        vv = yc / (depth * tan_v)
    mask &= (uu >= -1) & (uu <= 1) & (vv >= -1) & (vv <= 1)
    idx = np.nonzero(mask)[0]
    order = idx[np.argsort(depth[idx], kind="stable")]
    layer = max(1, len(order) // 4)
    return {
        "count": int(s.shape[0]),
        "visible_idx": order,
        "xyz": s[order],
        "u": uu[order],
        "v": vv[order],
        "depth": depth[order],
        "layerSize": layer,
        "tanH": tan_h,
        "aspect": view["aspect"],
        "horizontalFov": view["horizontalFov"],
        "nearDepthMedian": float(depth[order][layer >> 1]),
        "farDepthMedian": float(depth[order][len(order) - 1 - (layer >> 1)]),
    }


def measure_pose(base, view, prepared, pose, axis="horizontal"):
    """Same metric as measurePrepared, generalized to an arbitrary pose/fov."""
    tan_h, tan_v = view_tans(prepared["aspect"], pose["fov"], prepared["horizontalFov"])
    f = forward_vec(pose["angles"])
    r = right_vec(pose["angles"])
    u = up_vec(f, r)
    p = np.array([pose["position"]["x"], pose["position"]["y"], pose["position"]["z"]])
    d = prepared["xyz"] - p
    depth = d @ f
    valid = depth > 1e-4
    xc = d @ r
    yc = d @ u
    if axis == "vertical":
        disp = (yc / (depth * tan_v) - prepared["v"]) * 0.5
    else:
        disp = (xc / (depth * tan_h) - prepared["u"]) * 0.5
    disp = disp[valid]
    # Recompute layering only over points valid after the move, matching JS skip logic.
    # JS: i < layerSize => near (over original sorted list, skipping invalid); far uses
    # i >= visible.length - layerSize on original index. For normal poses all valid;
    # emulate exactly using original indices for near/far membership.
    n = len(prepared["depth"])
    layer = prepared["layerSize"]
    orig_idx = np.nonzero(valid)[0]
    near_mask = orig_idx < layer
    far_mask = orig_idx >= n - layer
    near_disp = disp[near_mask]
    far_disp = disp[far_mask]
    if len(near_disp) == 0 or len(far_disp) == 0:
        return None
    near_med = float(np.median(near_disp))
    far_med = float(np.median(far_disp))
    all_abs = np.abs(disp)
    sorted_abs = np.sort(all_abs)
    p95 = float(sorted_abs[min(len(sorted_abs) - 1, int(len(sorted_abs) * 0.95))])
    result = {
        "axis": axis,
        "parallax": abs(far_med - near_med),
        "nearMedian": near_med,
        "farMedian": far_med,
        "visibleAtBase": int(n),
        "visibleNow": int(valid.sum()),
        "nearCount": int(len(near_disp)),
        "farCount": int(len(far_disp)),
        "medianAbs": float(np.median(all_abs)),
        "p95Abs": p95,
        "rmsAbs": float(np.sqrt(np.mean(all_abs * all_abs))),
        "nearDepthMedian": prepared["nearDepthMedian"],
        "farDepthMedian": prepared["farDepthMedian"],
        "depthMinNow": float(depth[valid].min()) if valid.any() else None,
        "depthMaxNow": float(depth[valid].max()) if valid.any() else None,
    }
    return result


def measure_parallax(base, view, samples, yaw_deg, pitch_deg=0.0, axis="horizontal"):
    prep = prepare_visible(base, view, samples)
    pose = orbit_pose_around_anchor(base, yaw_deg, pitch_deg)
    return measure_pose(base, view, prep, pose, axis)


def solve_signed(base, view, samples, target, axis="horizontal", sign=1, max_deg=6.0, iterations=40):
    """Solve signed rotation amplitude for target parallax; None if unreachable."""
    prep = prepare_visible(base, view, samples)
    if prep is None:
        return None
    if target <= 0:
        pose = clone_pose(base)
        res = measure_pose(base, view, prep, pose, axis)
        return {"amplitudeDeg": 0.0, "pose": pose, "measure": res}

    def at(deg):
        yaw = sign * deg if axis == "horizontal" else 0.0
        pitch = deg if axis == "vertical" else 0.0
        pitch = sign * deg if axis == "vertical" else 0.0
        pose = orbit_pose_around_anchor(base, yaw, pitch)
        return measure_pose(base, view, prep, pose, axis)

    at_max = at(max_deg)
    if at_max is None or at_max["parallax"] <= target:
        return {"amplitudeDeg": float(max_deg), "pose": orbit_pose_around_anchor(
            base, sign * max_deg if axis == "horizontal" else 0.0,
            sign * max_deg if axis == "vertical" else 0.0),
            "measure": at_max, "unreachable": True}
    lo, hi = 0.0, max_deg
    for _ in range(iterations):
        mid = (lo + hi) * 0.5
        m = at(mid)
        if m is None:
            hi = mid
            continue
        if m["parallax"] < target:
            lo = mid
        else:
            hi = mid
    amp = (lo + hi) * 0.5
    pose = orbit_pose_around_anchor(
        base,
        sign * amp if axis == "horizontal" else 0.0,
        sign * amp if axis == "vertical" else 0.0,
    )
    return {"amplitudeDeg": float(amp), "pose": pose, "measure": measure_pose(base, view, prep, pose, axis)}


def camera_to_pixel(pose, aspect, horizontal_fov, point, viewport=(1264, 805)):
    if isinstance(point, dict):
        point = [point["x"], point["y"], point["z"]]
    uu, vv, depth = project_point(pose, aspect, horizontal_fov, np.asarray(point, dtype=np.float64))
    w, h = viewport
    return {
        "u": float(uu), "v": float(vv), "depth": float(depth),
        "px": float((uu + 1) * 0.5 * w),
        "py": float((1 - (vv + 1) * 0.5) * h),
        "in_frame": bool(depth > 1e-4 and -1 <= uu <= 1 and -1 <= vv <= 1),
    }


def load_viewer_json(sample):
    """Load exported browser viewer data (samples are viewer world coordinates)."""
    p = DATA / f"{sample}_viewer_data.json"
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def samples_array(viewer_data):
    s = np.asarray(viewer_data["samples"], dtype=np.float64).reshape(-1, 3)
    return s


def safety_pose_json(base, pose, fov):
    """Write viewer-style pose JSON."""
    return {
        "position": pose["position"],
        "angles": pose["angles"],
        "distance": pose["distance"],
        "fov": pose["fov"],
    }
