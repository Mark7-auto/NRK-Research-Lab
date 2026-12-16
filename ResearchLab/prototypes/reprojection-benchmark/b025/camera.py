"""Camera geometry, depth mapping and motion parameter helpers for B-02.5.

Conventions (audited against B-02):
- Image width W, height H. Pixel centres are at continuous coordinates (i+0.5, j+0.5);
  pixel index coordinates use integer centres (i, j).
- Vertical FOV defines fy = (H/2) / tan(vfov/2), fx = fy (square pixels),
  cx = W/2, cy = H/2. Horizontal FOV is derived from W/H.
- Camera-to-world pose: P_world = R_c2w @ X_cam + C. R columns are [right, up, forward];
  the camera looks along +Z, +X right, +Y down (image convention).
- Orbits rotate around a world point on the optical axis at depth `anchor`;
  pure lateral motion translates the camera along +X without rotation.
"""

from __future__ import annotations

import math
from typing import Dict, Optional, Tuple

import numpy as np
import torch


def make_geometry(width: int, height: int, vfov_deg: float = 50.0) -> Dict[str, float]:
    fy = (height / 2.0) / math.tan(math.radians(vfov_deg) / 2.0)
    fx = fy
    cx = width / 2.0
    cy = height / 2.0
    hfov = 2.0 * math.degrees(math.atan((width / 2.0) / fx))
    return {
        "width": int(width),
        "height": int(height),
        "vfov_deg": float(vfov_deg),
        "hfov_deg": float(hfov),
        "fx": float(fx),
        "fy": float(fy),
        "cx": float(cx),
        "cy": float(cy),
    }


def anchor_depth(z: np.ndarray, frac: float = 0.30) -> float:
    """Median positive depth in the central frac x frac crop (B-02 convention)."""
    z = np.asarray(z, dtype=np.float32)
    h, w = z.shape
    y0 = int(round(h * (0.5 - frac / 2.0)))
    y1 = int(round(h * (0.5 + frac / 2.0)))
    x0 = int(round(w * (0.5 - frac / 2.0)))
    x1 = int(round(w * (0.5 + frac / 2.0)))
    patch = z[y0:y1, x0:x1]
    patch = patch[np.isfinite(patch) & (patch > 0)]
    if patch.size == 0:
        return float(np.median(z[z > 0])) if np.any(z > 0) else 1.0
    return float(np.median(patch))


def map_depth_to_z(
    depth: np.ndarray,
    p1: float,
    p99: float,
    z_near: float = 1.0,
    z_far: float = 10.0,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Map B-01 relative inverse depth to positive depth.

    Larger input value = nearer (relative inverse depth). p1..p99 are linearly
    mapped to inverse depth 1/z_far .. 1/z_near. Values outside are clipped.
    Returns (z, relative, inverse_depth_effective).
    """
    depth = np.asarray(depth, dtype=np.float32)
    span = max(float(p99 - p1), 1e-8)
    rel = np.clip((depth - p1) / span, 0.0, 1.0).astype(np.float32)
    inv = (1.0 / z_far + rel * (1.0 / z_near - 1.0 / z_far)).astype(np.float32)
    return (1.0 / inv).astype(np.float32), rel, inv


def orbit_pose(theta_deg: float, anchor: float) -> Dict[str, np.ndarray]:
    th = math.radians(float(theta_deg))
    c = np.array(
        [anchor * math.sin(th), 0.0, anchor * (1.0 - math.cos(th))], dtype=np.float64
    )
    forward = np.array([-math.sin(th), 0.0, math.cos(th)], dtype=np.float64)
    right = np.array([math.cos(th), 0.0, math.sin(th)], dtype=np.float64)
    up = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    r = np.stack([right, up, forward], axis=1)
    return {"C": c, "R": r}


def lateral_pose(baseline_x: float) -> Dict[str, np.ndarray]:
    return {"C": np.array([float(baseline_x), 0.0, 0.0], dtype=np.float64), "R": np.eye(3)}


def rotation_only_pose(theta_deg: float) -> Dict[str, np.ndarray]:
    """Pure in-place yaw rotation (C = 0)."""
    th = math.radians(float(theta_deg))
    forward = np.array([-math.sin(th), 0.0, math.cos(th)], dtype=np.float64)
    right = np.array([math.cos(th), 0.0, math.sin(th)], dtype=np.float64)
    up = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    return {"C": np.zeros(3, dtype=np.float64), "R": np.stack([right, up, forward], axis=1)}


def project_world_points(points: np.ndarray, geom: Dict[str, float], pose: Dict[str, np.ndarray]):
    """Project world points (N,3) to target continuous pixel coordinates (u,v) and camera z."""
    r = np.asarray(pose["R"], dtype=np.float64)
    c = np.asarray(pose["C"], dtype=np.float64)
    xc = (np.asarray(points, dtype=np.float64) - c) @ r
    zc = xc[:, 2]
    safe = np.where(np.abs(zc) < 1e-8, 1e-8, zc)
    u = geom["fx"] * xc[:, 0] / safe + geom["cx"]
    v = geom["fy"] * xc[:, 1] / safe + geom["cy"]
    return u, v, zc


def source_world_points(z: np.ndarray, geom: Dict[str, float]) -> np.ndarray:
    """World points for source camera at identity from a depth map (z along optical axis)."""
    z = np.asarray(z, dtype=np.float64)
    h, w = z.shape
    yy, xx = np.mgrid[0:h, 0:w]
    x = (xx + 0.5 - geom["cx"]) / geom["fx"]
    y = (yy + 0.5 - geom["cy"]) / geom["fy"]
    return np.stack([x * z, y * z, z], axis=-1).reshape(-1, 3)


def parallax_baseline(
    z: np.ndarray,
    geom: Dict[str, float],
    p_frac: float,
    q_near: float = 10.0,
    q_far: float = 90.0,
) -> Optional[Dict[str, float]]:
    """Baseline (camera +X translation) for a target near/far relative displacement.

    Uses robust depth quantiles (default q10/q90) of the source depth map.
    Relative horizontal displacement between the two layers equals p_frac * W.
    Returns None if depth dynamic range is negligible (constant plane).
    """
    z = np.asarray(z, dtype=np.float32)
    good = z[np.isfinite(z) & (z > 0)]
    if good.size == 0:
        return None
    z_near = float(np.percentile(good, q_near))
    z_far = float(np.percentile(good, q_far))
    if z_far <= z_near * 1.001:
        return None
    denom = geom["fx"] * abs(1.0 / z_near - 1.0 / z_far)
    if denom < 1e-9:
        return None
    baseline = float(p_frac) * float(geom["width"]) / denom
    return {
        "p_fraction": float(p_frac),
        "baseline_x": baseline,
        "z_near_ref": z_near,
        "z_far_ref": z_far,
        "q_near": float(q_near),
        "q_far": float(q_far),
        "target_relative_displacement_px": float(p_frac) * float(geom["width"]),
    }


def motion_metrics(
    z: np.ndarray,
    geom: Dict[str, float],
    pose: Dict[str, np.ndarray],
    anchor: Optional[float] = None,
) -> Dict[str, object]:
    """Actual camera displacement, horizontal displacement statistics and anchor-plane exposure."""
    z = np.asarray(z, dtype=np.float32)
    pts = source_world_points(z, geom)
    u, v, zc = project_world_points(pts, geom, pose)
    good_src = z.reshape(-1) > 0
    inb = (
        good_src
        & (zc > 0.05)
        & (u >= 0)
        & (u <= geom["width"])
        & (v >= 0)
        & (v <= geom["height"])
    )
    h, w = z.shape
    yy, xx = np.mgrid[0:h, 0:w]
    u0 = (xx.reshape(-1) + 0.5)
    du = np.abs(u - u0)
    du_vals = du[inb]
    if du_vals.size == 0:
        du_vals = np.zeros(1, dtype=np.float64)
    quant = [10, 25, 50, 75, 90, 95, 99]
    q = {f"p{p}": float(np.percentile(du_vals, p)) for p in quant}
    c = np.asarray(pose["C"], dtype=np.float64)
    trans = float(np.linalg.norm(c))
    result = {
        "camera_translation_units": trans,
        "camera_C": [float(x) for x in c],
        "in_target_points": int(inb.sum()),
        "parallax_px_median": q["p50"],
        "parallax_px_p90": q["p90"],
        "parallax_px_p95": q["p95"],
        "parallax_px_p99": q["p99"],
        "parallax_px_max": float(du_vals.max()),
        "parallax_px_mean": float(du_vals.mean()),
        "parallax_px_p10": q["p10"],
        "parallax_px_p25": q["p25"],
        "parallax_px_p75": q["p75"],
        "parallax_width_median": q["p50"] / geom["width"],
    }
    if anchor is not None and anchor > 0:
        result["theoretical_border_exposure_anchor_plane"] = float(
            _anchor_plane_out_of_view(geom, pose, anchor)
        )
    return result


def _anchor_plane_out_of_view(
    geom: Dict[str, float], pose: Dict[str, np.ndarray], anchor: float
) -> float:
    """Fraction of target pixels whose inverse mapping to z=anchor plane falls outside source."""
    h, w = int(geom["height"]), int(geom["width"])
    yy, xx = np.mgrid[0:h, 0:w]
    x = ((xx + 0.5) - geom["cx"]) / geom["fx"]
    y = ((yy + 0.5) - geom["cy"]) / geom["fy"]
    dirs = np.stack([x, y, np.ones_like(x)], axis=-1).reshape(-1, 3)  # target camera coords
    r = np.asarray(pose["R"], dtype=np.float64)
    c = np.asarray(pose["C"], dtype=np.float64)
    world_dirs = dirs @ r.T
    # intersect world plane z = anchor: c_z + s * dir_z = anchor
    dz = world_dirs[:, 2]
    safe = np.where(np.abs(dz) < 1e-9, 1e-9, dz)
    s = (anchor - c[2]) / safe
    p = c[None, :] + s[:, None] * world_dirs
    # project to source camera at identity
    zs = p[:, 2]
    uv = np.stack(
        [
            geom["fx"] * p[:, 0] / np.where(np.abs(zs) < 1e-8, 1e-8, zs) + geom["cx"],
            geom["fy"] * p[:, 1] / np.where(np.abs(zs) < 1e-8, 1e-8, zs) + geom["cy"],
        ],
        axis=1,
    )
    inside = (s > 0) & (uv[:, 0] >= 0) & (uv[:, 0] <= w) & (uv[:, 1] >= 0) & (uv[:, 1] <= h)
    return float(1.0 - inside.mean())


def depth_stats(z: np.ndarray) -> Dict[str, float]:
    z = np.asarray(z, dtype=np.float32)
    good = z[np.isfinite(z) & (z > 0)]
    if good.size == 0:
        return {}
    qs = [1, 5, 10, 25, 50, 75, 90, 95, 99]
    return {
        "z_min": float(good.min()),
        "z_max": float(good.max()),
        "z_mean": float(good.mean()),
        "z_median": float(np.median(good)),
        **{f"z_p{p}": float(np.percentile(good, p)) for p in qs},
    }
