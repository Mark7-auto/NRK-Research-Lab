"""Synthetic ray-cast scenes with exact target-view ground truth for B-02.5.

Scene list:
  S0: single constant-depth plane
  S1: tilted textured plane
  S2: two side-by-side depth planes (left near, right far)
  S3: foreground rectangle occluding a farther background plane
  S4: thin rods/branches in front of a background plane
  S5: sphere in front of a background plane
  S6: sky/building step-depth silhouette
  S7: portrait-aspect occlusion scene (S3-style, different aspect)

Ray format: P(t) = C + t * R_c2w @ [a, b, 1], where a=(px+0.5-cx)/fx,
b=(py+0.5-cy)/fy; t is camera-space optical-axis depth (z_cam).
"""

from __future__ import annotations

import math
from typing import Dict, Optional, Tuple

import numpy as np

from .camera import make_geometry, project_world_points


def _texture(u: np.ndarray, v: np.ndarray, sid: int) -> np.ndarray:
    u = np.asarray(u, dtype=np.float32)
    v = np.asarray(v, dtype=np.float32)
    s = float(sid) * 0.73
    r = 0.5 + 0.5 * np.sin(4.1 * u + 2.7 * v + 0.8 + s)
    g = 0.5 + 0.5 * np.sin(2.3 * u - 3.6 * v + 1.7 + s)
    b = 0.5 + 0.5 * np.sin(5.2 * u * v + 0.4 + s)
    checker = (((np.floor(3.0 * u) + np.floor(3.0 * v)) % 2) * 2 - 1) * 0.10
    stripe = np.sin(22.0 * u + 5.0 * v) * 0.08
    out = np.stack([r, g, b], axis=-1)
    out = out + (checker + stripe)[..., None] * np.array([0.9, 0.7, 1.0], dtype=np.float32)
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def _rays(width: int, height: int, geom: Dict[str, float], pose: Optional[Dict[str, np.ndarray]]):
    h, w = height, width
    yy, xx = np.mgrid[0:h, 0:w]
    a = ((xx + 0.5) - geom["cx"]) / geom["fx"]
    b = ((yy + 0.5) - geom["cy"]) / geom["fy"]
    if pose is None:
        c = np.zeros(3, dtype=np.float64)
        r = np.eye(3, dtype=np.float64)
    else:
        c = np.asarray(pose["C"], dtype=np.float64)
        r = np.asarray(pose["R"], dtype=np.float64)
    # world direction = R @ [a, b, 1]
    dx = a * r[0, 0] + b * r[0, 1] + r[0, 2]
    dy = a * r[1, 0] + b * r[1, 1] + r[1, 2]
    dz = a * r[2, 0] + b * r[2, 1] + r[2, 2]
    return c, dx.astype(np.float64), dy.astype(np.float64), dz.astype(np.float64)


def _plane_hit(c, dx, dy, dz, z0):
    denom = np.where(np.abs(dz) < 1e-9, 1e-9, dz)
    t = (z0 - c[2]) / denom
    x = c[0] + t * dx
    y = c[1] + t * dy
    return t, x, y


def _cyl_vertical_hit(c, dx, dy, dz, xc, zc, radius):
    # (x-xc)^2 + (z-zc)^2 = r^2, with x=Cx+t dx, z=Cz+t dz
    A = dx * dx + dz * dz
    B = 2.0 * ((c[0] - xc) * dx + (c[2] - zc) * dz)
    Cc = (c[0] - xc) ** 2 + (c[2] - zc) ** 2 - radius * radius
    disc = B * B - 4.0 * A * Cc
    ok = disc >= 0
    t = np.full_like(disc, np.inf, dtype=np.float64)
    sq = np.sqrt(np.maximum(disc, 0.0))
    t1 = (-B - sq) / (2.0 * np.maximum(A, 1e-12))
    t2 = (-B + sq) / (2.0 * np.maximum(A, 1e-12))
    t = np.where(ok & (t1 > 0.05), t1, np.where(ok & (t2 > 0.05), t2, np.inf))
    return t


def _cyl_horizontal_hit(c, dx, dy, dz, yc, zc, radius):
    A = dy * dy + dz * dz
    B = 2.0 * ((c[1] - yc) * dy + (c[2] - zc) * dz)
    Cc = (c[1] - yc) ** 2 + (c[2] - zc) ** 2 - radius * radius
    disc = B * B - 4.0 * A * Cc
    ok = disc >= 0
    t = np.full_like(disc, np.inf, dtype=np.float64)
    sq = np.sqrt(np.maximum(disc, 0.0))
    t1 = (-B - sq) / (2.0 * np.maximum(A, 1e-12))
    t2 = (-B + sq) / (2.0 * np.maximum(A, 1e-12))
    t = np.where(ok & (t1 > 0.05), t1, np.where(ok & (t2 > 0.05), t2, np.inf))
    return t


def render_scene(name: str, width: int, height: int, pose: Optional[Dict[str, np.ndarray]] = None, vfov_deg: float = 45.0):
    geom = make_geometry(width, height, vfov_deg)
    c, dx, dy, dz = _rays(width, height, geom, pose)
    h, w = height, width
    # Defaults: background plane
    t = np.full((h, w), np.inf, dtype=np.float64)
    sid = np.full((h, w), -1, dtype=np.int32)
    rgb = np.zeros((h, w, 3), dtype=np.float32)

    def assign(hit, surface_id, texture_u, texture_v):
        nonlocal t, sid, rgb
        better = hit > 0.05
        better &= hit < t
        if not np.any(better):
            return
        t = np.where(better, hit, t)
        sid = np.where(better, surface_id, sid)
        tu = np.where(better, np.nan_to_num(texture_u, nan=0.0, posinf=0.0, neginf=0.0), 0.0)
        tv = np.where(better, np.nan_to_num(texture_v, nan=0.0, posinf=0.0, neginf=0.0), 0.0)
        tex = _texture(tu, tv, surface_id)
        rgb = np.where(better[..., None], tex, rgb)

    if name == "S0":
        th, x, y = _plane_hit(c, dx, dy, dz, 3.0)
        assign(th, 1, x, y)
    elif name == "S1":
        z0, kx, ky = 3.5, 0.25, 0.10
        denom = dz - kx * dx - ky * dy
        denom = np.where(np.abs(denom) < 1e-9, 1e-9, denom)
        th = (z0 + kx * c[0] + ky * c[1] - c[2]) / denom
        x = c[0] + th * dx
        y = c[1] + th * dy
        assign(th, 1, x, y)
    elif name == "S2":
        # left half plane z=2 (x<=0), right half plane z=4 (x>0)
        t1, x1, y1 = _plane_hit(c, dx, dy, dz, 2.0)
        hit1 = np.where((t1 > 0.05) & (x1 <= 0.0), t1, np.inf)
        assign(hit1, 1, x1, y1)
        t2, x2, y2 = _plane_hit(c, dx, dy, dz, 4.0)
        hit2 = np.where((t2 > 0.05) & (x2 > 0.0), t2, np.inf)
        assign(hit2, 2, x2, y2)
        # fallback near seam for rays that skipped both half conditions
        miss = ~np.isfinite(t)
        if np.any(miss):
            tb = np.where(t1 > 0.05, t1, t2)
            xb = c[0] + tb * dx
            yb = c[1] + tb * dy
            sidb = np.where(t1 > 0.05, 1, 2)
            assign(np.where(miss, tb, np.inf), 1, xb, yb)
    elif name in ("S3", "S7"):
        if name == "S3":
            hx, hy = 0.9, 0.65
        else:
            hx, hy = 0.55, 0.50
        tb, xb, yb = _plane_hit(c, dx, dy, dz, 5.0)
        assign(tb, 2, xb, yb)
        tf, xf, yf = _plane_hit(c, dx, dy, dz, 2.0)
        hitf = np.where((tf > 0.05) & (np.abs(xf) <= hx) & (np.abs(yf) <= hy), tf, np.inf)
        assign(hitf, 1, xf, yf)
    elif name == "S4":
        tb, xb, yb = _plane_hit(c, dx, dy, dz, 6.0)
        assign(tb, 2, xb, yb)
        rods_v = [(-0.70, 2.5, 0.045), (-0.35, 2.5, 0.045), (0.0, 2.5, 0.050), (0.35, 2.5, 0.045), (0.70, 2.5, 0.045)]
        for k, (xc, zc, r) in enumerate(rods_v):
            th = _cyl_vertical_hit(c, dx, dy, dz, xc, zc, r)
            xh = c[0] + th * dx
            yh = c[1] + th * dy
            assign(th, 10 + k, xh, yh)
        rods_h = [(0.28, 2.4, 0.075), (-0.30, 2.45, 0.055)]
        for k, (yc, zc, r) in enumerate(rods_h):
            th = _cyl_horizontal_hit(c, dx, dy, dz, yc, zc, r)
            xh = c[0] + th * dx
            yh = c[1] + th * dy
            assign(th, 20 + k, xh, yh)
    elif name == "S5":
        tb, xb, yb = _plane_hit(c, dx, dy, dz, 8.0)
        assign(tb, 2, xb, yb)
        # sphere center (0,0,4), radius 1
        sc = np.array([0.0, 0.0, 4.0])
        oc = c - sc
        A = dx * dx + dy * dy + dz * dz
        B = 2.0 * (oc[0] * dx + oc[1] * dy + oc[2] * dz)
        Cc = oc[0] ** 2 + oc[1] ** 2 + oc[2] ** 2 - 1.0
        disc = B * B - 4.0 * A * Cc
        ok = disc >= 0
        sq = np.sqrt(np.maximum(disc, 0.0))
        t1 = (-B - sq) / (2.0 * np.maximum(A, 1e-12))
        t2 = (-B + sq) / (2.0 * np.maximum(A, 1e-12))
        th = np.where(ok & (t1 > 0.05), t1, np.where(ok & (t2 > 0.05), t2, np.inf))
        xh = c[0] + th * dx
        yh = c[1] + th * dy
        zh = c[2] + th * dz
        assign(th, 1, xh, yh + 0.3 * zh)
    elif name == "S6":
        ts, xs, ys = _plane_hit(c, dx, dy, dz, 12.0)
        assign(ts, 9, xs, ys)
        tb, xb, yb = _plane_hit(c, dx, dy, dz, 3.0)
        building = (
            ((yb >= -0.25) & (yb <= 1.6) & (np.abs(xb) <= 1.35))
            | ((yb >= -1.15) & (yb < -0.25) & (np.abs(xb) <= 0.09))
            | ((yb >= -0.65) & (yb < -0.25) & (np.abs(xb) >= 0.65) & (np.abs(xb) <= 0.95))
        )
        hitb = np.where((tb > 0.05) & building, tb, np.inf)
        assign(hitb, 1, xb, yb)
    else:
        raise ValueError(f"unknown synthetic scene {name}")

    valid = np.isfinite(t)
    depth = np.where(valid, t, 0.0).astype(np.float32)
    return {
        "geom": geom,
        "rgb": rgb.astype(np.float32),
        "depth": depth,
        "surface": sid,
        "valid": valid,
    }


def target_gt(name: str, width: int, height: int, pose: Dict[str, np.ndarray], vfov_deg: float = 45.0):
    """Render target ground truth and classify each target pixel relative to the source view."""
    geom = make_geometry(width, height, vfov_deg)
    src = render_scene(name, width, height, pose=None, vfov_deg=vfov_deg)
    tgt = render_scene(name, width, height, pose=pose, vfov_deg=vfov_deg)
    c, dx, dy, dz = _rays(width, height, geom, pose)
    t = tgt["depth"].astype(np.float64)
    # world point for each target pixel at depth t (along camera z)
    # direction in world * t gives the offset from camera in world
    pxw = c[0] + t * dx
    pyw = c[1] + t * dy
    pzw = c[2] + t * dz
    pts = np.stack([pxw, pyw, pzw], axis=-1).reshape(-1, 3)
    u, v, zs = project_world_points(pts, geom, {"C": np.zeros(3), "R": np.eye(3)})
    u = u.reshape(height, width)
    v = v.reshape(height, width)
    zs = zs.reshape(height, width)
    inb = (zs > 0.05) & (u >= 0) & (u < width) & (v >= 0) & (v < height)
    ix = np.clip(np.floor(u).astype(np.int64), 0, width - 1)
    iy = np.clip(np.floor(v).astype(np.int64), 0, height - 1)
    src_sid = src["surface"][iy, ix]
    src_z = src["depth"][iy, ix]
    common = inb & (src_sid == tgt["surface"]) & (np.abs(src_z - zs) <= 0.01 * np.maximum(1.0, zs))
    cls = np.where(common, 0, np.where(inb, 1, 2)).astype(np.int8)
    return {
        "geom": geom,
        "rgb": tgt["rgb"],
        "depth": tgt["depth"],
        "surface": tgt["surface"],
        "valid": tgt["valid"],
        "cls": cls,
        "class_fractions": {
            "common": float((cls == 0).mean()),
            "new_exposed": float((cls == 1).mean()),
            "out_of_source": float((cls == 2).mean()),
        },
    }


SCENES = [
    ("S0", 384, 288, 45.0, "constant plane z=3"),
    ("S1", 384, 288, 45.0, "tilted plane z=3.5+0.25x+0.10y"),
    ("S2", 384, 288, 45.0, "side-by-side planes z=2 (x<=0), z=4 (x>0)"),
    ("S3", 384, 288, 45.0, "foreground rectangle z=2 on background z=5"),
    ("S4", 384, 288, 45.0, "thin vertical/horizontal rods z~2.5 on background z=6"),
    ("S5", 384, 288, 45.0, "sphere r=1 at z=4 on background z=8"),
    ("S6", 384, 288, 45.0, "building z=3 on sky z=12"),
    ("S7", 288, 384, 45.0, "portrait occlusion (S3-style) on z=5"),
]
