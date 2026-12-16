"""Reprojection algorithms P0-P4 for B-02.5 (pure NumPy + PyTorch, no new deps).

All methods share the same source depth -> points -> target camera geometry.
Pixel-centre convention: continuous pixel coordinates (u, v) in [0,W]x[0,H],
pixel centres at (i+0.5, j+0.5); pixel index coordinates at integers (i, j).
"""

from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import torch

DEFAULT_PARAMS: Dict[str, object] = {
    "depth_tol_anchor": 0.05,
    "p2": {"sigma_px": 0.5, "radius_px": 1},
    "p3": {
        "cull_depth": True,
        "max_depth_rel_jump": 0.15,
        "max_aspect": 10.0,
        "max_edge_px": 12.0,
        "max_bbox_px": 12,
        "degenerate_area2": 1e-4,
        "sample_eps": 1e-4,
    },
    "p4": {"tau_rel": 0.05, "conf_min": 0.25},
}


def _project(z: np.ndarray, geom: Dict[str, float], pose: Dict[str, np.ndarray]):
    h, w = z.shape
    yy, xx = torch.meshgrid(
        torch.arange(h, dtype=torch.float32),
        torch.arange(w, dtype=torch.float32),
        indexing="ij",
    )
    x = (xx + 0.5 - geom["cx"]) / geom["fx"]
    y = (yy + 0.5 - geom["cy"]) / geom["fy"]
    zt = torch.from_numpy(np.ascontiguousarray(z, dtype=np.float32))
    pts = torch.stack([x * zt, y * zt, zt], dim=-1).reshape(-1, 3)
    r = torch.from_numpy(np.asarray(pose["R"], dtype=np.float32))
    c = torch.from_numpy(np.asarray(pose["C"], dtype=np.float32))
    xc = (pts - c) @ r
    zc = xc[:, 2]
    safe = torch.where(zc.abs() < 1e-8, torch.full_like(zc, 1e-8), zc)
    u = geom["fx"] * xc[:, 0] / safe + geom["cx"]
    v = geom["fy"] * xc[:, 1] / safe + geom["cy"]
    return u.numpy(), v.numpy(), zc.numpy()


def _rgb_float(rgb: np.ndarray) -> np.ndarray:
    arr = np.asarray(rgb, dtype=np.float32)
    if arr.size and float(np.nanmax(arr)) > 1.5:
        arr = arr / 255.0
    return arr


def _flatten_rgb(rgb: np.ndarray) -> np.ndarray:
    return _rgb_float(rgb).reshape(-1, 3)


def _group_bounds(idx: np.ndarray):
    """Sort by pixel index; return order, unique idx, group starts, counts, inverse group id."""
    order = np.argsort(idx, kind="stable")
    idx_s = idx[order]
    if idx_s.size == 0:
        return order, np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    uniq, starts, counts = np.unique(idx_s, return_index=True, return_counts=True)
    grp_sorted = np.repeat(np.arange(uniq.size, dtype=np.int64), counts)
    grp = np.empty(idx.size, dtype=np.int64)
    grp[order] = grp_sorted
    return order, uniq, starts, counts, grp


def _minmax_per_pixel(idx: np.ndarray, z: np.ndarray, npix: int):
    order, uniq, starts, counts, grp = _group_bounds(idx)
    if uniq.size == 0:
        zmin = np.full(npix, np.inf, dtype=np.float32)
        zmax = np.full(npix, -np.inf, dtype=np.float32)
    else:
        zs = z[order]
        zmin_u = np.minimum.reduceat(zs, starts)
        zmax_u = np.maximum.reduceat(zs, starts)
        zmin = np.full(npix, np.inf, dtype=np.float32)
        zmax = np.full(npix, -np.inf, dtype=np.float32)
        zmin[uniq] = zmin_u
        zmax[uniq] = zmax_u
    return zmin, zmax, grp


def _zbuffer_select(idx: np.ndarray, z: np.ndarray, npix: int):
    """Nearest-z selection per pixel with deterministic lexsort (idx, z)."""
    if idx.size == 0:
        return (
            np.zeros(npix, dtype=np.int64),
            np.zeros(npix, dtype=np.float32),
            np.zeros(npix, dtype=bool),
        )
    order = np.lexsort((z, idx))
    idx_s = idx[order]
    z_s = z[order]
    first = np.ones(idx_s.size, dtype=bool)
    first[1:] = idx_s[1:] != idx_s[:-1]
    sel_idx = idx_s[first]
    sel_z = z_s[first]
    pixel = np.full(npix, -1, dtype=np.int64)
    depth = np.zeros(npix, dtype=np.float32)
    pixel[sel_idx] = order[first]
    depth[sel_idx] = sel_z
    return pixel, depth, pixel >= 0


def _weighted_finalize(
    idx: np.ndarray,
    z: np.ndarray,
    weights: np.ndarray,
    colors: np.ndarray,
    npix: int,
    tol: float,
):
    """Depth-tested weighted splat finalisation.

    For each target pixel: zmin over all contributions; contributions with
    z - zmin > tol are rejected; remaining colors are spatially weighted-averaged.
    """
    out_rgb = np.zeros((npix, 3), dtype=np.float32)
    out_depth = np.zeros(npix, dtype=np.float32)
    mask = np.zeros(npix, dtype=bool)
    conflict = np.zeros(npix, dtype=bool)
    if idx.size == 0:
        return out_rgb, out_depth, mask, conflict
    order, uniq, starts, counts, grp = _group_bounds(idx)
    z_s = z[order]
    zmin_u = np.minimum.reduceat(z_s, starts)
    zmax_u = np.maximum.reduceat(z_s, starts)
    conflict_u = (zmax_u - zmin_u) > tol
    conflict[uniq] = conflict_u
    # Reject contributions not within tol of group minimum.
    zmin_contrib = zmin_u[np.searchsorted(uniq, idx)] if False else None
    # Map group id -> uniq array index is grp; zmin_u indexed by grp.
    keep = (z - zmin_u[grp]) <= tol
    idx_k = idx[keep]
    w_k = weights[keep].astype(np.float64)
    c_k = colors[keep].astype(np.float64)
    wsum = np.bincount(idx_k, weights=w_k, minlength=npix)
    mask = wsum > 1e-8
    out_depth[uniq] = zmin_u.astype(np.float32)
    denom = np.where(wsum > 1e-8, wsum, 1.0)
    for ch in range(3):
        out_rgb[:, ch] = (np.bincount(idx_k, weights=w_k * c_k[:, ch], minlength=npix) / denom).astype(np.float32)
    return out_rgb, out_depth, mask, conflict


def _box_sample(rgb: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    h, w = rgb.shape[:2]
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx = (x - x0).astype(np.float32)
    fy = (y - y0).astype(np.float32)
    x0c = np.clip(x0, 0, w - 1)
    x1c = np.clip(x0 + 1, 0, w - 1)
    y0c = np.clip(y0, 0, h - 1)
    y1c = np.clip(y0 + 1, 0, h - 1)
    c00 = rgb[y0c, x0c]
    c10 = rgb[y0c, x1c]
    c01 = rgb[y1c, x0c]
    c11 = rgb[y1c, x1c]
    return (
        c00 * ((1 - fx) * (1 - fy))[:, None]
        + c10 * (fx * (1 - fy))[:, None]
        + c01 * ((1 - fx) * fy)[:, None]
        + c11 * (fx * fy)[:, None]
    )


def _finish(rgb: np.ndarray, depth: np.ndarray, mask: np.ndarray, **extra):
    out = {
        "rgb": np.clip(rgb.reshape(depth_shape_placeholder) if False else rgb, 0, 1),
        "depth": depth,
        "mask": mask,
    }
    out.update(extra)
    return out


def render_p0(rgb: np.ndarray, z: np.ndarray, geom, pose, params=None):
    u, v, zc = _project(z, geom, pose)
    h, w = z.shape
    npix = h * w
    valid = (zc > 0.05) & np.isfinite(u) & np.isfinite(v)
    ix = np.floor(u).astype(np.int64)
    iy = np.floor(v).astype(np.int64)
    inb = valid & (ix >= 0) & (ix < w) & (iy >= 0) & (iy < h)
    idx = iy[inb] * w + ix[inb]
    zz = zc[inb].astype(np.float32)
    colors = _flatten_rgb(rgb)[inb]
    order = np.lexsort((zz, idx))
    idx_s = idx[order]
    z_s = zz[order]
    c_s = colors[order]
    first = np.ones(idx_s.size, dtype=bool)
    first[1:] = idx_s[1:] != idx_s[:-1]
    sel_idx = idx_s[first]
    sel_z = z_s[first]
    sel_c = c_s[first]
    out_rgb = np.zeros((npix, 3), dtype=np.float32)
    out_depth = np.zeros(npix, dtype=np.float32)
    mask = np.zeros(npix, dtype=bool)
    out_rgb[sel_idx] = sel_c
    out_depth[sel_idx] = sel_z
    mask[sel_idx] = True
    # Conflict among all contributions per pixel
    if idx.size:
        zmin_u = np.minimum.reduceat(z_s, np.r_[0, np.flatnonzero(np.diff(idx_s)) + 1])
        uniq, starts = np.unique(idx_s, return_index=True)
        conflict = np.zeros(npix, dtype=bool)
        # compute zmax using reduceat
        zmax_u = np.maximum.reduceat(z_s, starts)
        conflict[uniq] = (zmax_u - zmin_u) > 0.05 * float(anchor_of(z, geom))
        conflict_count = int(conflict.sum())
    else:
        conflict = np.zeros(npix, dtype=bool)
        conflict_count = 0
    return {
        "rgb": np.clip(out_rgb.reshape(h, w, 3), 0, 1),
        "depth": out_depth.reshape(h, w),
        "mask": mask.reshape(h, w),
        "conflict": conflict.reshape(h, w),
        "stats": {"conflict_pixels": conflict_count},
    }


def anchor_of(z: np.ndarray, geom) -> float:
    from .camera import anchor_depth

    return anchor_depth(np.asarray(z))


def render_p1(rgb: np.ndarray, z: np.ndarray, geom, pose, params=None):
    params = params or DEFAULT_PARAMS
    h, w = z.shape
    npix = h * w
    anchor = anchor_of(z, geom)
    tol = float(params.get("depth_tol_anchor", 0.05)) * anchor
    u, v, zc = _project(z, geom, pose)
    valid = (zc > 0.05) & np.isfinite(u) & np.isfinite(v)
    uc = u - 0.5
    vc = v - 0.5
    x0 = np.floor(uc).astype(np.int64)
    y0 = np.floor(vc).astype(np.int64)
    wx = (uc - x0).astype(np.float32)
    wy = (vc - y0).astype(np.float32)
    colors_flat = _flatten_rgb(rgb)
    all_idx, all_z, all_w, all_c = [], [], [], []
    for dx, dy, wgt in (
        (0, 0, (1 - wx) * (1 - wy)),
        (1, 0, wx * (1 - wy)),
        (0, 1, (1 - wx) * wy),
        (1, 1, wx * wy),
    ):
        px = x0 + dx
        py = y0 + dy
        inb = valid & (px >= 0) & (px < w) & (py >= 0) & (py < h) & (wgt > 1e-8)
        if not np.any(inb):
            continue
        all_idx.append(py[inb] * w + px[inb])
        all_z.append(zc[inb].astype(np.float32))
        all_w.append(wgt[inb].astype(np.float32))
        all_c.append(colors_flat[inb])
    if all_idx:
        idx = np.concatenate(all_idx)
        zz = np.concatenate(all_z)
        ww = np.concatenate(all_w)
        cc = np.concatenate(all_c, axis=0)
    else:
        idx = np.zeros(0, dtype=np.int64)
        zz = np.zeros(0, dtype=np.float32)
        ww = np.zeros(0, dtype=np.float32)
        cc = np.zeros((0, 3), dtype=np.float32)
    out_rgb, out_depth, mask, conflict = _weighted_finalize(idx, zz, ww, cc, npix, tol)
    return {
        "rgb": np.clip(out_rgb.reshape(h, w, 3), 0, 1),
        "depth": out_depth.reshape(h, w),
        "mask": mask.reshape(h, w),
        "conflict": conflict.reshape(h, w),
        "stats": {"conflict_pixels": int(conflict.sum()), "contributions": int(idx.size)},
    }


def render_p2(rgb: np.ndarray, z: np.ndarray, geom, pose, params=None):
    params = params or DEFAULT_PARAMS
    p2 = params.get("p2", DEFAULT_PARAMS["p2"])
    sigma = float(p2.get("sigma_px", 0.75))
    radius = int(p2.get("radius_px", 2))
    h, w = z.shape
    npix = h * w
    anchor = anchor_of(z, geom)
    tol = float(params.get("depth_tol_anchor", 0.05)) * anchor
    u, v, zc = _project(z, geom, pose)
    valid = (zc > 0.05) & np.isfinite(u) & np.isfinite(v)
    uc = u - 0.5
    vc = v - 0.5
    cx = np.round(uc).astype(np.int64)
    cy = np.round(vc).astype(np.int64)
    colors_flat = _flatten_rgb(rgb)
    kernel = []
    norm = 0.0
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            d2 = dx * dx + dy * dy
            if d2 > radius * radius:
                continue
            wt = float(np.exp(-d2 / (2.0 * sigma * sigma)))
            kernel.append((dx, dy, wt))
            norm += wt
    kernel = [(dx, dy, wt / norm) for dx, dy, wt in kernel]
    all_idx, all_z, all_w, all_c = [], [], [], []
    for dx, dy, wt in kernel:
        px = cx + dx
        py = cy + dy
        inb = valid & (px >= 0) & (px < w) & (py >= 0) & (py < h)
        if not np.any(inb):
            continue
        all_idx.append(py[inb] * w + px[inb])
        all_z.append(zc[inb].astype(np.float32))
        all_w.append(np.full(int(inb.sum()), wt, dtype=np.float32))
        all_c.append(colors_flat[inb])
    if all_idx:
        idx = np.concatenate(all_idx)
        zz = np.concatenate(all_z)
        ww = np.concatenate(all_w)
        cc = np.concatenate(all_c, axis=0)
    else:
        idx = np.zeros(0, dtype=np.int64)
        zz = np.zeros(0, dtype=np.float32)
        ww = np.zeros(0, dtype=np.float32)
        cc = np.zeros((0, 3), dtype=np.float32)
    out_rgb, out_depth, mask, conflict = _weighted_finalize(idx, zz, ww, cc, npix, tol)
    return {
        "rgb": np.clip(out_rgb.reshape(h, w, 3), 0, 1),
        "depth": out_depth.reshape(h, w),
        "mask": mask.reshape(h, w),
        "conflict": conflict.reshape(h, w),
        "stats": {
            "conflict_pixels": int(conflict.sum()),
            "contributions": int(idx.size),
            "kernel": [dx for dx, _, _ in kernel] if False else f"R{radius} sigma{sigma}",
        },
    }


def render_p4(rgb: np.ndarray, z: np.ndarray, geom, pose, params=None):
    params = params or DEFAULT_PARAMS
    p4 = params.get("p4", DEFAULT_PARAMS["p4"])
    tau_rel = float(p4.get("tau_rel", 0.05))
    conf_min = float(p4.get("conf_min", 0.25))
    h, w = z.shape
    npix = h * w
    anchor = anchor_of(z, geom)
    tol = float(params.get("depth_tol_anchor", 0.05)) * anchor
    tau = max(tau_rel * anchor, 1e-6)
    u, v, zc = _project(z, geom, pose)
    valid = (zc > 0.05) & np.isfinite(u) & np.isfinite(v)
    uc = u - 0.5
    vc = v - 0.5
    x0 = np.floor(uc).astype(np.int64)
    y0 = np.floor(vc).astype(np.int64)
    wx = (uc - x0).astype(np.float32)
    wy = (vc - y0).astype(np.float32)
    colors_flat = _flatten_rgb(rgb)
    all_idx, all_z, all_ws, all_c = [], [], [], []
    for dx, dy, wgt in (
        (0, 0, (1 - wx) * (1 - wy)),
        (1, 0, wx * (1 - wy)),
        (0, 1, (1 - wx) * wy),
        (1, 1, wx * wy),
    ):
        px = x0 + dx
        py = y0 + dy
        inb = valid & (px >= 0) & (px < w) & (py >= 0) & (py < h) & (wgt > 1e-8)
        if not np.any(inb):
            continue
        all_idx.append(py[inb] * w + px[inb])
        all_z.append(zc[inb].astype(np.float32))
        all_ws.append(wgt[inb].astype(np.float32))
        all_c.append(colors_flat[inb])
    if not all_idx:
        return {
            "rgb": np.zeros((h, w, 3), dtype=np.float32),
            "depth": np.zeros((h, w), dtype=np.float32),
            "mask": np.zeros((h, w), dtype=bool),
            "confidence": np.zeros((h, w), dtype=np.float32),
            "low_confidence": np.zeros((h, w), dtype=bool),
            "stats": {"conflict_pixels": 0, "low_conf_pixels": 0, "contributions": 0},
        }
    idx = np.concatenate(all_idx)
    zz = np.concatenate(all_z)
    wws = np.concatenate(all_ws)
    cc = np.concatenate(all_c, axis=0)
    logits = np.log(wws + 1e-12) - zz / tau
    order, uniq, starts, counts, grp = _group_bounds(idx)
    lmax_u = np.maximum.reduceat(logits[order], starts)
    lmax = lmax_u[grp]
    e = np.exp(logits - lmax)
    denom = np.bincount(idx, weights=e.astype(np.float64), minlength=npix)
    mask = denom > 1e-12
    e_norm = (e.astype(np.float64) / np.where(denom > 1e-12, denom, 1.0)[idx]).astype(np.float32)
    wsum = np.bincount(idx, weights=e_norm.astype(np.float64), minlength=npix)
    rgb_flat = np.zeros((npix, 3), dtype=np.float32)
    for ch in range(3):
        rgb_flat[:, ch] = np.bincount(idx, weights=e_norm.astype(np.float64) * cc[:, ch], minlength=npix)
    depth_flat = np.bincount(idx, weights=e_norm.astype(np.float64) * zz, minlength=npix)
    # confidence = max normalised weight per pixel
    maxw = np.zeros(npix, dtype=np.float32)
    order2 = order
    # sorted e_norm by idx already follows order2
    en_s = e_norm[order2]
    maxw_u = np.maximum.reduceat(en_s, starts)
    maxw[uniq] = maxw_u
    low = mask & (maxw < conf_min)
    zmax_u = np.maximum.reduceat(zz[order], starts)
    conflict = np.zeros(npix, dtype=bool)
    conflict[uniq] = (zmax_u - np.minimum.reduceat(zz[order], starts)) > tol
    return {
        "rgb": np.clip(rgb_flat.reshape(h, w, 3), 0, 1),
        "depth": depth_flat.reshape(h, w).astype(np.float32),
        "mask": mask.reshape(h, w),
        "confidence": maxw.reshape(h, w),
        "low_confidence": low.reshape(h, w),
        "conflict": conflict.reshape(h, w),
        "stats": {
            "conflict_pixels": int(conflict.sum()),
            "low_conf_pixels": int(low.sum()),
            "contributions": int(idx.size),
            "tau_rel_anchor": tau_rel,
            "conf_min": conf_min,
        },
    }


def _mesh_triangles(h: int, w: int):
    jj, ii = np.mgrid[0 : h - 1, 0 : w - 1]
    v00 = (jj * w + ii).reshape(-1)
    v10 = (jj * w + (ii + 1)).reshape(-1)
    v01 = ((jj + 1) * w + ii).reshape(-1)
    v11 = ((jj + 1) * w + (ii + 1)).reshape(-1)
    tri = np.concatenate(
        [np.stack([v00, v10, v01], axis=1), np.stack([v10, v11, v01], axis=1)], axis=0
    )
    return tri.astype(np.int64)


def render_p3(rgb: np.ndarray, z: np.ndarray, geom, pose, params=None, cull_depth: bool = True):
    params = params or DEFAULT_PARAMS
    p3 = dict(DEFAULT_PARAMS["p3"])
    p3.update(params.get("p3", {}))
    p3["cull_depth"] = bool(cull_depth)
    h, w = z.shape
    npix = h * w
    # project all vertices
    u, v, zc = _project(z, geom, pose)
    tx = (u - 0.5).reshape(h, w).astype(np.float64)
    ty = (v - 0.5).reshape(h, w).astype(np.float64)
    zz = zc.reshape(h, w).astype(np.float64)
    yy, xx = np.mgrid[0:h, 0:w]
    src_x = xx.astype(np.float64)
    src_y = yy.astype(np.float64)
    tri = _mesh_triangles(h, w)
    X = tx.reshape(-1)[tri]
    Y = ty.reshape(-1)[tri]
    Z = zz.reshape(-1)[tri]
    SX = src_x.reshape(-1)[tri]
    SY = src_y.reshape(-1)[tri]
    total = tri.shape[0]
    valid = (Z > 0.05).all(axis=1) & np.isfinite(X).all(axis=1) & np.isfinite(Y).all(axis=1) & np.isfinite(Z).all(axis=1)
    area2 = (X[:, 1] - X[:, 0]) * (Y[:, 2] - Y[:, 0]) - (X[:, 2] - X[:, 0]) * (Y[:, 1] - Y[:, 0])
    degen = np.abs(area2) < float(p3.get("degenerate_area2", 1e-4))
    zmin_t = Z.min(axis=1)
    zmax_t = Z.max(axis=1)
    rel_jump = (zmax_t - zmin_t) / np.maximum(zmin_t, 1e-6)
    cull_depth_mask = valid & (rel_jump > float(p3.get("max_depth_rel_jump", 0.15))) if p3["cull_depth"] else np.zeros(total, dtype=bool)
    e0 = np.hypot(X[:, 1] - X[:, 2], Y[:, 1] - Y[:, 2])
    e1 = np.hypot(X[:, 2] - X[:, 0], Y[:, 2] - Y[:, 0])
    e2 = np.hypot(X[:, 0] - X[:, 1], Y[:, 0] - Y[:, 1])
    max_edge = np.maximum(np.maximum(e0, e1), e2)
    min_edge = np.minimum(np.minimum(e0, e1), e2)
    aspect = max_edge / (min_edge + 1e-9)
    xmin = np.ceil(X.min(axis=1) - 1e-6).astype(np.int64)
    xmax = np.floor(X.max(axis=1) + 1e-6).astype(np.int64)
    ymin = np.ceil(Y.min(axis=1) - 1e-6).astype(np.int64)
    ymax = np.floor(Y.max(axis=1) + 1e-6).astype(np.int64)
    bw = xmax - xmin + 1
    bh = ymax - ymin + 1
    maxbb = int(p3.get("max_bbox_px", 12))
    cull_elong = (
        (aspect > float(p3.get("max_aspect", 10.0)))
        | (max_edge > float(p3.get("max_edge_px", 12.0)))
        | (bw > maxbb)
        | (bh > maxbb)
        | (bw <= 0)
        | (bh <= 0)
    )
    keep = valid & (~degen) & (~cull_depth_mask) & (~cull_elong)
    idx_keep = np.flatnonzero(keep)
    stats = {
        "triangles_total": int(total),
        "triangles_culled_depth": int((valid & cull_depth_mask).sum()),
        "triangles_culled_elongated": int((valid & (~cull_depth_mask) & cull_elong).sum()),
        "triangles_culled_degenerate": int((valid & degen).sum()),
        "triangles_culled_invalid": int((~valid).sum()),
        "triangles_rendered": int(idx_keep.size),
    }
    if idx_keep.size == 0:
        return {
            "rgb": np.zeros((h, w, 3), dtype=np.float32),
            "depth": np.zeros((h, w), dtype=np.float32),
            "mask": np.zeros((h, w), dtype=bool),
            "stats": stats,
        }
    rgbf = _rgb_float(rgb)
    eps = float(p3.get("sample_eps", 1e-4))
    # bucket triangles by (bw, bh)
    buckets: Dict[tuple, list] = {}
    for ti in idx_keep:
        key = (int(bw[ti]), int(bh[ti]))
        buckets.setdefault(key, []).append(int(ti))
    cand_idx, cand_z, cand_c = [], [], []
    chunk = 20000
    for (bwi, bhi), tids in buckets.items():
        offx = np.arange(bwi, dtype=np.int64)
        offy = np.arange(bhi, dtype=np.int64)
        gx, gy = np.meshgrid(offx, offy)
        gx = gx.reshape(-1)
        gy = gy.reshape(-1)
        npos = gx.size
        for start in range(0, len(tids), chunk):
            tid = np.asarray(tids[start : start + chunk], dtype=np.int64)
            px = xmin[tid][:, None] + gx[None, :]
            py = ymin[tid][:, None] + gy[None, :]
            X0 = X[tid, 0][:, None]
            X1 = X[tid, 1][:, None]
            X2 = X[tid, 2][:, None]
            Y0 = Y[tid, 0][:, None]
            Y1 = Y[tid, 1][:, None]
            Y2 = Y[tid, 2][:, None]
            Z0 = Z[tid, 0][:, None]
            Z1 = Z[tid, 1][:, None]
            Z2 = Z[tid, 2][:, None]
            denom = area2[tid][:, None]
            l0 = ((Y1 - Y2) * (px - X2) + (X2 - X1) * (py - Y2)) / denom
            l1 = ((Y2 - Y0) * (px - X2) + (X0 - X2) * (py - Y2)) / denom
            l2 = 1.0 - l0 - l1
            inside = (
                (l0 >= -eps)
                & (l1 >= -eps)
                & (l2 >= -eps)
                & (px >= 0)
                & (px < w)
                & (py >= 0)
                & (py < h)
            )
            if not np.any(inside):
                continue
            ti_idx, pos_idx = np.nonzero(inside)
            tids_in = tid[ti_idx]
            b0 = l0[ti_idx, pos_idx]
            b1 = l1[ti_idx, pos_idx]
            b2 = l2[ti_idx, pos_idx]
            w0 = b0 / Z0[ti_idx, 0]
            w1 = b1 / Z1[ti_idx, 0]
            w2 = b2 / Z2[ti_idx, 0]
            wsum = w0 + w1 + w2
            zpix = 1.0 / wsum
            su = (w0 * SX[tids_in, 0] + w1 * SX[tids_in, 1] + w2 * SX[tids_in, 2]) / wsum
            sv = (w0 * SY[tids_in, 0] + w1 * SY[tids_in, 1] + w2 * SY[tids_in, 2]) / wsum
            col = _box_sample(rgbf, su, sv)
            flat = py[ti_idx, pos_idx] * w + px[ti_idx, pos_idx]
            cand_idx.append(flat.astype(np.int64))
            cand_z.append(zpix.astype(np.float32))
            cand_c.append(col)
    if not cand_idx:
        stats["candidates"] = 0
        return {
            "rgb": np.zeros((h, w, 3), dtype=np.float32),
            "depth": np.zeros((h, w), dtype=np.float32),
            "mask": np.zeros((h, w), dtype=bool),
            "stats": stats,
        }
    idx = np.concatenate(cand_idx)
    zz_c = np.concatenate(cand_z)
    cc_c = np.concatenate(cand_c, axis=0)
    # Z-buffer selection: nearest z per pixel; conflict before selection
    zmin_all, zmax_all, _ = _minmax_per_pixel(idx, zz_c, npix)
    conflict_flat = (zmax_all - zmin_all) > 0.05 * float(anchor_of(z, geom))
    order = np.lexsort((zz_c, idx))
    idx_s = idx[order]
    z_s = zz_c[order]
    c_s = cc_c[order]
    first = np.ones(idx_s.size, dtype=bool)
    first[1:] = idx_s[1:] != idx_s[:-1]
    sel_idx = idx_s[first]
    out_rgb = np.zeros((npix, 3), dtype=np.float32)
    out_depth = np.zeros(npix, dtype=np.float32)
    mask = np.zeros(npix, dtype=bool)
    out_rgb[sel_idx] = c_s[first]
    out_depth[sel_idx] = z_s[first]
    mask[sel_idx] = True
    stats["candidates"] = int(idx.size)
    stats["conflict_pixels"] = int((conflict_flat & mask).sum())
    return {
        "rgb": np.clip(out_rgb.reshape(h, w, 3), 0, 1),
        "depth": out_depth.reshape(h, w),
        "mask": mask.reshape(h, w),
        "stats": stats,
    }


def render_method(
    name: str,
    rgb: np.ndarray,
    z: np.ndarray,
    geom: Dict[str, float],
    pose: Dict[str, np.ndarray],
    params: Optional[dict] = None,
):
    if name == "P0":
        return render_p0(rgb, z, geom, pose, params)
    if name == "P1":
        return render_p1(rgb, z, geom, pose, params)
    if name == "P2":
        return render_p2(rgb, z, geom, pose, params)
    if name == "P3":
        return render_p3(rgb, z, geom, pose, params, cull_depth=True)
    if name == "P3_nocull":
        return render_p3(rgb, z, geom, pose, params, cull_depth=False)
    if name == "P4":
        return render_p4(rgb, z, geom, pose, params)
    raise ValueError(f"unknown method {name}")
