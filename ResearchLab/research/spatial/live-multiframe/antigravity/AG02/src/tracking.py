"""Pure PyTorch/NumPy grid-stratified Shi-Tomasi detector and Pyramidal KLT tracker."""
from __future__ import annotations

import numpy as np
import torch
import torch.nn.functional as F


def _gaussian_kernel1d(sigma: float, radius: int, device: torch.device) -> torch.Tensor:
    x = torch.arange(-radius, radius + 1, dtype=torch.float32, device=device)
    k = torch.exp(-0.5 * (x / sigma) ** 2)
    return k / k.sum()


def _blur2d(img: torch.Tensor, sigma: float = 1.0, radius: int = 2) -> torch.Tensor:
    k1 = _gaussian_kernel1d(sigma, radius, img.device)
    kx = k1.view(1, 1, 1, -1)
    ky = k1.view(1, 1, -1, 1)
    out = F.conv2d(F.pad(img, (radius, radius, 0, 0), mode="reflect"), kx)
    out = F.conv2d(F.pad(out, (0, 0, radius, radius), mode="reflect"), ky)
    return out


def _sobel_gradients(img: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    kx = torch.tensor(
        [[-1.0, 0.0, 1.0], [-2.0, 0.0, 2.0], [-1.0, 0.0, 1.0]],
        dtype=torch.float32,
        device=img.device,
    ).view(1, 1, 3, 3) / 8.0
    ky = kx.transpose(2, 3)
    padded = F.pad(img, (1, 1, 1, 1), mode="reflect")
    return F.conv2d(padded, kx), F.conv2d(padded, ky)


def detect_grid_features(
    gray_np: np.ndarray,
    grid_rows: int = 6,
    grid_cols: int = 6,
    max_per_cell: int = 12,
    min_response: float = 1.5e-4,
    min_dist: int = 7,
    border_frac: float = 0.04,
    device: torch.device | None = None,
) -> np.ndarray:
    """Detect Shi-Tomasi corners stratified across a grid for uniform spatial coverage.

    Returns (N, 2) float32 array of (x, y) pixel coordinates.
    """
    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    h, w = gray_np.shape
    img = torch.from_numpy(gray_np.astype(np.float32)).to(device).view(1, 1, h, w)
    ix, iy = _sobel_gradients(img)
    ixx = _blur2d(ix * ix, sigma=1.2, radius=2)
    iyy = _blur2d(iy * iy, sigma=1.2, radius=2)
    ixy = _blur2d(ix * iy, sigma=1.2, radius=2)

    trace = ixx + iyy
    det_term = torch.clamp((ixx - iyy) ** 2 + 4.0 * ixy * ixy, min=0.0)
    lam_min = 0.5 * (trace - torch.sqrt(det_term))

    # Local 3x3 non-maximum suppression
    nms_pool = F.max_pool2d(lam_min, kernel_size=3, stride=1, padding=1)
    is_max = (lam_min == nms_pool) & (lam_min >= min_response)
    resp = (lam_min * is_max.float())[0, 0].detach().cpu().numpy()

    bx = max(6, int(round(w * border_frac)))
    by = max(6, int(round(h * border_frac)))
    resp[:by, :] = 0.0
    resp[h - by :, :] = 0.0
    resp[:, :bx] = 0.0
    resp[:, w - bx :] = 0.0

    ys_grid = np.linspace(by, h - by, grid_rows + 1, dtype=int)
    xs_grid = np.linspace(bx, w - bx, grid_cols + 1, dtype=int)

    pts: list[tuple[float, float]] = []
    min_dist_sq = float(min_dist * min_dist)

    for r in range(grid_rows):
        for c in range(grid_cols):
            y0, y1 = int(ys_grid[r]), int(ys_grid[r + 1])
            x0, x1 = int(xs_grid[c]), int(xs_grid[c + 1])
            cell = resp[y0:y1, x0:x1]
            if cell.size == 0:
                continue
            nz_y, nz_x = np.nonzero(cell > min_response)
            if len(nz_y) == 0:
                continue
            vals = cell[nz_y, nz_x]
            order = np.argsort(-vals)
            cell_pts: list[tuple[float, float]] = []
            for k in order:
                px = float(x0 + nz_x[k])
                py = float(y0 + nz_y[k])
                if all((px - qx) ** 2 + (py - qy) ** 2 >= min_dist_sq for qx, qy in cell_pts):
                    cell_pts.append((px, py))
                    if len(cell_pts) >= max_per_cell:
                        break
            pts.extend(cell_pts)

    if not pts:
        return np.zeros((0, 2), dtype=np.float32)
    return np.asarray(pts, dtype=np.float32)


def _build_pyramid(img: torch.Tensor, levels: int) -> list[torch.Tensor]:
    pyr = [img]
    cur = img
    for _ in range(1, levels):
        blurred = _blur2d(cur, sigma=1.0, radius=2)
        cur = F.interpolate(blurred, scale_factor=0.5, mode="bilinear", align_corners=False)
        pyr.append(cur)
    return pyr


def _sample_patches(
    img: torch.Tensor,
    pts_xy: torch.Tensor,
    offsets_xy: torch.Tensor,
) -> torch.Tensor:
    """Sample (N, P) patches around pts_xy (N, 2) using bilinear grid_sample."""
    _, _, h, w = img.shape
    # pts_xy: (N, 1, 2), offsets_xy: (1, P, 2) -> (N, P, 2)
    coords = pts_xy.unsqueeze(1) + offsets_xy.unsqueeze(0)
    gx = 2.0 * coords[..., 0] / max(1.0, float(w - 1)) - 1.0
    gy = 2.0 * coords[..., 1] / max(1.0, float(h - 1)) - 1.0
    grid = torch.stack([gx, gy], dim=-1).unsqueeze(0)  # (1, N, P, 2)
    sampled = F.grid_sample(img, grid, mode="bilinear", padding_mode="border", align_corners=True)
    return sampled[0, 0]  # (N, P)


def _klt_one_direction(
    pyr0: list[torch.Tensor],
    pyr1: list[torch.Tensor],
    pts0: torch.Tensor,
    win_radius: int = 5,
    iters_per_level: int = 8,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Inverse-compositional pyramidal KLT from pyr0 -> pyr1.

    Returns (pts1_xy, zncc_scores).
    """
    device = pts0.device
    levels = len(pyr0)
    offs = torch.arange(-win_radius, win_radius + 1, dtype=torch.float32, device=device)
    oy, ox = torch.meshgrid(offs, offs, indexing="ij")
    offsets_xy = torch.stack([ox.reshape(-1), oy.reshape(-1)], dim=-1)  # (P, 2)

    scale0 = 2.0 ** (levels - 1)
    pts1 = pts0 / scale0

    for lvl in range(levels - 1, -1, -1):
        im0 = pyr0[lvl]
        im1 = pyr1[lvl]
        scale = 2.0 ** lvl
        p0_lvl = pts0 / scale
        if lvl < levels - 1:
            pts1 = pts1 * 2.0

        ix, iy = _sobel_gradients(im0)
        t_patch = _sample_patches(im0, p0_lvl, offsets_xy)
        gx = _sample_patches(ix, p0_lvl, offsets_xy)
        gy = _sample_patches(iy, p0_lvl, offsets_xy)

        # Structure tensor H = J^T J per point (N, 2, 2)
        h00 = (gx * gx).sum(dim=1) + 1e-6
        h01 = (gx * gy).sum(dim=1)
        h11 = (gy * gy).sum(dim=1) + 1e-6
        det = h00 * h11 - h01 * h01
        valid_det = det > 1e-10
        inv_det = torch.where(valid_det, 1.0 / torch.clamp(det, min=1e-10), torch.zeros_like(det))

        for _ in range(iters_per_level):
            i1_patch = _sample_patches(im1, pts1, offsets_xy)
            err = i1_patch - t_patch  # (N, P)
            b0 = (gx * err).sum(dim=1)
            b1 = (gy * err).sum(dim=1)
            dx = -(h11 * b0 - h01 * b1) * inv_det
            dy = -(-h01 * b0 + h00 * b1) * inv_det
            step = torch.stack([dx, dy], dim=-1)
            step = torch.clamp(step, -2.5, 2.5)
            pts1 = pts1 + step
            if float(step.abs().max().item()) < 1e-3:
                break

    # Final ZNCC at finest level
    p0_fin = _sample_patches(pyr0[0], pts0, offsets_xy)
    p1_fin = _sample_patches(pyr1[0], pts1, offsets_xy)
    p0_c = p0_fin - p0_fin.mean(dim=1, keepdim=True)
    p1_c = p1_fin - p1_fin.mean(dim=1, keepdim=True)
    num = (p0_c * p1_c).sum(dim=1)
    den = torch.sqrt((p0_c * p0_c).sum(dim=1) * (p1_c * p1_c).sum(dim=1) + 1e-10)
    zncc = num / den
    return pts1, zncc


def track_bidirectional(
    gray0_np: np.ndarray,
    gray1_np: np.ndarray,
    pts0_np: np.ndarray,
    levels: int = 4,
    win_radius: int = 5,
    iters_per_level: int = 8,
    max_fb_err_px: float = 0.5,
    min_zncc: float = 0.80,
    border_px: int = 4,
    device: torch.device | None = None,
) -> dict[str, np.ndarray]:
    """Track pts0 from gray0 -> gray1 with forward-backward and ZNCC consistency checks."""
    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    if len(pts0_np) == 0:
        return {
            "pts0": np.zeros((0, 2), dtype=np.float32),
            "pts1": np.zeros((0, 2), dtype=np.float32),
            "fb_err": np.zeros((0,), dtype=np.float32),
            "zncc": np.zeros((0,), dtype=np.float32),
            "valid_mask": np.zeros((0,), dtype=bool),
        }

    h, w = gray0_np.shape
    t0 = torch.from_numpy(gray0_np.astype(np.float32)).to(device).view(1, 1, h, w)
    t1 = torch.from_numpy(gray1_np.astype(np.float32)).to(device).view(1, 1, h, w)
    pts0 = torch.from_numpy(pts0_np.astype(np.float32)).to(device)

    with torch.no_grad():
        pyr0 = _build_pyramid(t0, levels)
        pyr1 = _build_pyramid(t1, levels)
        pts1, zncc_fwd = _klt_one_direction(pyr0, pyr1, pts0, win_radius, iters_per_level)
        pts0_back, zncc_bwd = _klt_one_direction(pyr1, pyr0, pts1, win_radius, iters_per_level)

        fb_err = torch.linalg.norm(pts0_back - pts0, dim=-1)
        zncc = torch.minimum(zncc_fwd, zncc_bwd)

        in_bounds = (
            (pts1[:, 0] >= border_px)
            & (pts1[:, 0] <= w - 1 - border_px)
            & (pts1[:, 1] >= border_px)
            & (pts1[:, 1] <= h - 1 - border_px)
        )
        valid = in_bounds & (fb_err <= max_fb_err_px) & (zncc >= min_zncc) & torch.isfinite(fb_err)

    return {
        "pts0": pts0_np[valid.cpu().numpy()],
        "pts1": pts1.cpu().numpy()[valid.cpu().numpy()],
        "fb_err": fb_err.cpu().numpy()[valid.cpu().numpy()],
        "zncc": zncc.cpu().numpy()[valid.cpu().numpy()],
        "valid_mask": valid.cpu().numpy(),
    }


def compute_spatial_coverage(
    pts_xy: np.ndarray,
    width: int,
    height: int,
    grid_rows: int = 4,
    grid_cols: int = 4,
    min_pts_per_cell: int = 2,
) -> tuple[float, int]:
    """Return (coverage_ratio, active_cell_count) over grid_rows x grid_cols."""
    if len(pts_xy) == 0:
        return 0.0, 0
    cx = np.clip((pts_xy[:, 0] / max(1.0, float(width)) * grid_cols).astype(int), 0, grid_cols - 1)
    cy = np.clip((pts_xy[:, 1] / max(1.0, float(height)) * grid_rows).astype(int), 0, grid_rows - 1)
    counts = np.zeros((grid_rows, grid_cols), dtype=int)
    np.add.at(counts, (cy, cx), 1)
    active = int((counts >= min_pts_per_cell).sum())
    return float(active / float(grid_rows * grid_cols)), active
