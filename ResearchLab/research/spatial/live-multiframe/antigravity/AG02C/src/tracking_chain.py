"""Tracking & layered alignment primitives for AG-02C Methods B and C.

Includes:
  - track_seeded_klt: GPU pyramidal KLT initialized from an explicit guess `init_pts1`
  - build_adjacent_chain_in_block: strict contiguous-block adjacent-frame tracking with
    keyframe refinement against t_ref and explicit chain-break logging
  - estimate_coarse_shift_fft: pure PyTorch FFT phase correlation for single-pair init
  - decompose_homography_and_far_similarity: rotation/scale/shear decomposition + rigid
    similarity fit residual check on far-background points
  - align_pair_native_coarse_to_fine: coarse-to-fine 640p -> native seeded KLT +
    FG/BG depth-layered RANSAC homography fitting (zero bridging across other frames!)
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F

from . import AG02_ROOT  # noqa: F401 - mounts AG02/src read-only
from src.geometry import apply_homography, ransac_homography
from src.tracking import (
    _build_pyramid,
    _sample_patches,
    _sobel_gradients,
    compute_spatial_coverage,
    detect_grid_features,
)


def _klt_seeded_one_dir(
    pyr0: list[torch.Tensor],
    pyr1: list[torch.Tensor],
    pts0: torch.Tensor,
    init_pts1: torch.Tensor,
    win_radius: int = 5,
    iters_per_level: int = 8,
    max_step_px: float = 2.0,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Run pyramidal Lucas-Kanade from pyr0 -> pyr1 starting from `init_pts1`."""
    device = pts0.device
    n = pts0.shape[0]
    levels = len(pyr0)
    coords = torch.arange(-win_radius, win_radius + 1, device=device, dtype=torch.float32)
    gy, gx = torch.meshgrid(coords, coords, indexing="ij")
    offsets = torch.stack([gx.reshape(-1), gy.reshape(-1)], dim=-1)  # (P, 2)

    pts1 = init_pts1.clone()
    alive = torch.ones(n, dtype=torch.bool, device=device)

    for lvl in range(levels - 1, -1, -1):
        scale = float(2 ** lvl)
        img0 = pyr0[lvl]
        img1 = pyr1[lvl]
        _, _, h, w = img0.shape
        if h < win_radius * 2 + 4 or w < win_radius * 2 + 4:
            continue

        p0_l = pts0 / scale
        p1_l = pts1 / scale
        gx0, gy0 = _sobel_gradients(img0)
        tmpl = _sample_patches(img0, p0_l, offsets)
        ix = _sample_patches(gx0, p0_l, offsets)
        iy = _sample_patches(gy0, p0_l, offsets)

        gxx = (ix * ix).sum(dim=1)
        gyy = (iy * iy).sum(dim=1)
        gxy = (ix * iy).sum(dim=1)
        det = gxx * gyy - gxy * gxy
        good = det > 1e-6

        for _ in range(iters_per_level):
            warped = _sample_patches(img1, p1_l, offsets)
            err = warped - tmpl
            bx = -(ix * err).sum(dim=1)
            by = -(iy * err).sum(dim=1)
            safe_det = torch.where(good, det, torch.ones_like(det))
            dx = (gyy * bx - gxy * by) / safe_det
            dy = (-gxy * bx + gxx * by) / safe_det
            dx = torch.clamp(dx, -max_step_px, max_step_px)
            dy = torch.clamp(dy, -max_step_px, max_step_px)
            step = torch.stack([dx, dy], dim=-1)
            step = torch.where((good & alive).unsqueeze(-1), step, torch.zeros_like(step))
            p1_l = p1_l + step
            in_bounds = (
                (p1_l[:, 0] >= win_radius)
                & (p1_l[:, 0] < w - win_radius)
                & (p1_l[:, 1] >= win_radius)
                & (p1_l[:, 1] < h - win_radius)
            )
            alive = alive & in_bounds & torch.isfinite(p1_l).all(dim=-1)

        pts1 = p1_l * scale

    return pts1, alive


def track_seeded_klt(
    gray0_np: np.ndarray,
    gray1_np: np.ndarray,
    pts0_np: np.ndarray,
    init_pts1_np: np.ndarray | None = None,
    levels: int = 5,
    win_radius: int = 5,
    iters_per_level: int = 8,
    max_fb_err_px: float = 0.7,
    min_zncc: float = 0.75,
    border_px: int = 4,
    device: torch.device | None = None,
) -> dict[str, np.ndarray]:
    """Bidirectional pyramidal KLT initialized from `init_pts1_np` (defaults to pts0_np)."""
    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    n = len(pts0_np)
    if n == 0:
        return {
            "pts0": np.zeros((0, 2), dtype=np.float32),
            "pts1": np.zeros((0, 2), dtype=np.float32),
            "fb_err": np.zeros((0,), dtype=np.float32),
            "zncc": np.zeros((0,), dtype=np.float32),
            "valid_mask": np.zeros((0,), dtype=bool),
        }

    if init_pts1_np is None:
        init_pts1_np = pts0_np

    h, w = gray0_np.shape
    t0 = torch.from_numpy(gray0_np.astype(np.float32)).to(device).view(1, 1, h, w)
    t1 = torch.from_numpy(gray1_np.astype(np.float32)).to(device).view(1, 1, h, w)
    pyr0 = _build_pyramid(t0, levels)
    pyr1 = _build_pyramid(t1, levels)

    p0 = torch.from_numpy(pts0_np.astype(np.float32)).to(device)
    p1_init = torch.from_numpy(init_pts1_np.astype(np.float32)).to(device)

    p1_fwd, alive_f = _klt_seeded_one_dir(
        pyr0, pyr1, p0, p1_init, win_radius=win_radius, iters_per_level=iters_per_level
    )
    p0_back, alive_b = _klt_seeded_one_dir(
        pyr1, pyr0, p1_fwd, p0, win_radius=win_radius, iters_per_level=iters_per_level
    )
    fb_err = torch.linalg.norm(p0_back - p0, dim=-1)

    # ZNCC at full resolution of this call
    coords = torch.arange(-win_radius, win_radius + 1, device=device, dtype=torch.float32)
    gy, gx = torch.meshgrid(coords, coords, indexing="ij")
    offsets = torch.stack([gx.reshape(-1), gy.reshape(-1)], dim=-1)
    patch0 = _sample_patches(t0, p0, offsets)
    patch1 = _sample_patches(t1, p1_fwd, offsets)
    patch0 = patch0 - patch0.mean(dim=1, keepdim=True)
    patch1 = patch1 - patch1.mean(dim=1, keepdim=True)
    denom = torch.sqrt((patch0 * patch0).sum(dim=1) * (patch1 * patch1).sum(dim=1)).clamp_min(1e-8)
    zncc = (patch0 * patch1).sum(dim=1) / denom

    in_bounds = (
        (p1_fwd[:, 0] >= border_px)
        & (p1_fwd[:, 0] < w - border_px)
        & (p1_fwd[:, 1] >= border_px)
        & (p1_fwd[:, 1] < h - border_px)
    )
    valid = alive_f & alive_b & in_bounds & (fb_err <= max_fb_err_px) & (zncc >= min_zncc)

    valid_np = valid.detach().cpu().numpy()
    p0_np = pts0_np[valid_np].astype(np.float32)
    p1_np = p1_fwd.detach().cpu().numpy()[valid_np].astype(np.float32)
    fb_np = fb_err.detach().cpu().numpy()[valid_np].astype(np.float32)
    zn_np = zncc.detach().cpu().numpy()[valid_np].astype(np.float32)
    return {
        "pts0": p0_np,
        "pts1": p1_np,
        "fb_err": fb_np,
        "zncc": zn_np,
        "valid_mask": valid_np,
    }


def estimate_coarse_shift_fft(
    gray0_np: np.ndarray,
    gray1_np: np.ndarray,
    max_size: int = 256,
    device: torch.device | None = None,
    bg_mask0: np.ndarray | None = None,
) -> tuple[float, float, float]:
    """Estimate coarse global translation (dx, dy) from gray0 -> gray1 via FFT phase correlation.

    Uses Hann windowing + normalized cross-power spectrum. When `bg_mask0` is provided,
    masks foreground pixels in gray0 to zero (after mean subtraction) so the phase peak
    locks onto the static background rather than a centered high-contrast foreground.
    Returns (dx_px, dy_px, peak_ratio) in original gray0 pixel coordinates.
    """
    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    h, w = gray0_np.shape
    scale = min(1.0, float(max_size) / max(h, w))
    hs, ws = max(32, int(round(h * scale))), max(32, int(round(w * scale)))
    t0 = torch.from_numpy(gray0_np.astype(np.float32)).to(device).view(1, 1, h, w)
    t1 = torch.from_numpy(gray1_np.astype(np.float32)).to(device).view(1, 1, h, w)
    s0 = F.interpolate(t0, size=(hs, ws), mode="bilinear", align_corners=False).squeeze()
    s1 = F.interpolate(t1, size=(hs, ws), mode="bilinear", align_corners=False).squeeze()

    s0 = s0 - s0.mean()
    s1 = s1 - s1.mean()
    if bg_mask0 is not None:
        m0 = F.interpolate(
            torch.from_numpy(bg_mask0.astype(np.float32)).to(device).view(1, 1, h, w),
            size=(hs, ws), mode="nearest",
        )
        # Erode mask by 4 px so FG/BG silhouette edges cannot leak into FFT correlation,
        # and high-pass filter both frames so broad intensity steps cannot dominate.
        m_eroded = -F.max_pool2d(-m0, kernel_size=9, stride=1, padding=4)
        if float(m_eroded.mean().item()) >= 0.12:
            s0_hp = s0 - F.avg_pool2d(s0.view(1, 1, hs, ws), kernel_size=9, stride=1, padding=4).squeeze()
            s1_hp = s1 - F.avg_pool2d(s1.view(1, 1, hs, ws), kernel_size=9, stride=1, padding=4).squeeze()
            s0 = s0_hp * m_eroded.squeeze()
            s1 = s1_hp
    wy = torch.hann_window(hs, device=device)
    wx = torch.hann_window(ws, device=device)
    win = wy.unsqueeze(1) * wx.unsqueeze(0)
    f0 = torch.fft.rfft2(s0 * win)
    f1 = torch.fft.rfft2(s1 * win)
    cps = f1 * torch.conj(f0)
    cps = cps / cps.abs().clamp_min(1e-8)
    corr = torch.fft.irfft2(cps, s=(hs, ws))

    peak_val, flat_idx = torch.max(corr.reshape(-1), dim=0)
    py = int(flat_idx.item() // ws)
    px = int(flat_idx.item() % ws)
    dy = py if py <= hs // 2 else py - hs
    dx = px if px <= ws // 2 else px - ws
    med_abs = float(corr.abs().median().item()) + 1e-6
    peak_ratio = float(peak_val.item()) / med_abs
    return float(dx / scale), float(dy / scale), float(peak_ratio)


def find_contiguous_selection_block(
    sel_indices: list[int],
    ts_map: dict[int, float],
    target_idx: int,
    max_step_dt_s: float = 0.055,
) -> tuple[list[int], list[dict[str, Any]]]:
    """Return the maximal contiguous selection segment containing `target_idx` where every
    adjacent frame step has dt <= max_step_dt_s. Also returns break records at both ends.
    """
    sel_sorted = sorted(set(int(i) for i in sel_indices))
    if target_idx not in sel_sorted:
        return [], [{"reason": "target_not_in_selection", "target_idx": target_idx}]
    pos = sel_sorted.index(target_idx)
    breaks: list[dict[str, Any]] = []

    lo = pos
    while lo > 0:
        a, b = sel_sorted[lo - 1], sel_sorted[lo]
        dt = abs(ts_map[b] - ts_map[a])
        if b == a + 1 and dt <= max_step_dt_s:
            lo -= 1
        else:
            breaks.append({
                "side": "left",
                "from_idx": b,
                "to_idx": a,
                "dt_s": round(dt, 4),
                "reason": "holdout_or_guard_gap" if b != a + 1 else "dt_exceeds_max_step",
            })
            break

    hi = pos
    while hi < len(sel_sorted) - 1:
        a, b = sel_sorted[hi], sel_sorted[hi + 1]
        dt = abs(ts_map[b] - ts_map[a])
        if b == a + 1 and dt <= max_step_dt_s:
            hi += 1
        else:
            breaks.append({
                "side": "right",
                "from_idx": a,
                "to_idx": b,
                "dt_s": round(dt, 4),
                "reason": "holdout_or_guard_gap" if b != a + 1 else "dt_exceeds_max_step",
            })
            break

    return sel_sorted[lo : hi + 1], breaks


def build_adjacent_chain_in_block(
    gray_map: dict[int, np.ndarray],
    ts_map: dict[int, float],
    ref_idx: int,
    block_indices: list[int],
    pts_ref: np.ndarray,
    cfg: dict[str, Any],
    device: torch.device,
) -> dict[str, Any]:
    """Build bidirectional adjacent-frame KLT chain from `ref_idx` outward within `block_indices`.

    NEVER steps outside `block_indices` (zero bridging across holdout/guard gaps).
    Performs keyframe refinement directly against `gray_ref` using the chained prediction
    as initial guess, logging exact drift and track survival at every frame.
    """
    max_step_dt = float(cfg.get("chain_max_step_dt_s", 0.055))
    step_fb = float(cfg.get("chain_step_fb_err_px", 0.6))
    step_zn = float(cfg.get("chain_step_min_zncc", 0.78))
    ref_fb = float(cfg.get("chain_refine_fb_err_px", 0.8))
    ref_zn = float(cfg.get("chain_refine_min_zncc", 0.72))
    win_r = int(cfg.get("chain_keyframe_win_radius", 6))
    levels = int(cfg.get("klt_levels", 5))
    iters = int(cfg.get("klt_iters", 8))
    min_alive = int(cfg.get("chain_min_alive_tracks", 25))

    gray_ref = gray_map[ref_idx]
    block_pos = block_indices.index(ref_idx)
    tracks_by_idx: dict[int, dict[str, Any]] = {}
    chain_breaks: list[dict[str, Any]] = []

    def _march(direction: int) -> None:
        alive_mask = np.ones(len(pts_ref), dtype=bool)
        cur_pts_ref = pts_ref.copy().astype(np.float32)
        cur_pts_prev = pts_ref.copy().astype(np.float32)
        prev_idx = ref_idx
        step_idx = block_pos + direction

        while 0 <= step_idx < len(block_indices):
            cur_idx = block_indices[step_idx]
            dt_step = abs(ts_map[cur_idx] - ts_map[prev_idx])
            if abs(cur_idx - prev_idx) != 1 or dt_step > max_step_dt:
                chain_breaks.append({
                    "direction": "forward" if direction > 0 else "backward",
                    "from_idx": prev_idx,
                    "to_idx": cur_idx,
                    "dt_s": round(dt_step, 4),
                    "reason": "non_adjacent_or_large_dt",
                })
                break

            if len(cur_pts_prev) < min_alive:
                chain_breaks.append({
                    "direction": "forward" if direction > 0 else "backward",
                    "from_idx": prev_idx,
                    "to_idx": cur_idx,
                    "dt_s": round(dt_step, 4),
                    "reason": f"alive_tracks_below_min({len(cur_pts_prev)}<{min_alive})",
                })
                break

            # Step 1: adjacent bidirectional KLT (prev -> cur)
            tr_step = track_seeded_klt(
                gray_map[prev_idx],
                gray_map[cur_idx],
                cur_pts_prev,
                init_pts1_np=cur_pts_prev,
                levels=4,
                win_radius=int(cfg.get("klt_win_radius", 5)),
                iters_per_level=iters,
                max_fb_err_px=step_fb,
                min_zncc=step_zn,
                device=device,
            )
            vm = tr_step["valid_mask"]
            n_lost = int(len(cur_pts_prev) - int(vm.sum()))
            cur_pts_ref = cur_pts_ref[vm]
            cur_pts_chain = tr_step["pts1"]

            if len(cur_pts_chain) < min_alive:
                tracks_by_idx[cur_idx] = {
                    "frame_idx": cur_idx,
                    "chain_ok": False,
                    "n_alive_chain": int(len(cur_pts_chain)),
                    "n_lost_step": n_lost,
                    "n_refined": 0,
                    "chain_drift_med_px": None,
                    "pts0": np.zeros((0, 2), dtype=np.float32),
                    "pts1": np.zeros((0, 2), dtype=np.float32),
                }
                chain_breaks.append({
                    "direction": "forward" if direction > 0 else "backward",
                    "from_idx": prev_idx,
                    "to_idx": cur_idx,
                    "dt_s": round(dt_step, 4),
                    "reason": f"track_collapse_after_step({len(cur_pts_chain)}<{min_alive})",
                })
                break

            # Step 2: Keyframe refinement directly against ref_idx seeded by chained guess!
            # Use shallow pyramid (levels=3) because init_pts1_np is already close; avoids coarse FG bleed.
            tr_ref = track_seeded_klt(
                gray_ref,
                gray_map[cur_idx],
                cur_pts_ref,
                init_pts1_np=cur_pts_chain,
                levels=min(3, levels),
                win_radius=win_r,
                iters_per_level=iters,
                max_fb_err_px=ref_fb,
                min_zncc=ref_zn,
                device=device,
            )
            rvm = tr_ref["valid_mask"]
            n_refined = int(len(tr_ref["pts0"]))
            if n_refined >= max(16, min_alive // 2):
                drift_vec = tr_ref["pts1"] - cur_pts_chain[rvm]
                drift_med = float(np.median(np.linalg.norm(drift_vec, axis=1)))
                # Use refined positions both for output AND to reset accumulated drift for next step!
                used_pts0 = tr_ref["pts0"]
                used_pts1 = tr_ref["pts1"]
                used_mode = "refined_keyframe"
                # Update chain state with drift-corrected positions where refined; keep unrefined out
                cur_pts_ref = used_pts0
                cur_pts_prev = used_pts1
            else:
                # Fallback if direct keyframe patch ZNCC drops under strong perspective/scale
                drift_med = float("nan")
                used_pts0 = cur_pts_ref
                used_pts1 = cur_pts_chain
                used_mode = "chain_only_fallback"
                cur_pts_prev = cur_pts_chain

            tracks_by_idx[cur_idx] = {
                "frame_idx": cur_idx,
                "chain_ok": True,
                "mode": used_mode,
                "n_alive_chain": int(len(tr_step["pts1"])),
                "n_lost_step": n_lost,
                "n_refined": n_refined,
                "chain_drift_med_px": None if math.isnan(drift_med) else round(drift_med, 4),
                "pts0": used_pts0,
                "pts1": used_pts1,
            }
            prev_idx = cur_idx
            step_idx += direction

    _march(+1)
    _march(-1)
    return {
        "tracks_by_idx": tracks_by_idx,
        "chain_breaks": chain_breaks,
    }


def decompose_homography_and_far_similarity(
    H: np.ndarray,
    bg_pts0: np.ndarray | None = None,
    bg_pts1: np.ndarray | None = None,
) -> dict[str, Any]:
    """Decompose normalized H and optionally check pure 2D similarity (rotation+scale+translation)
    residual on far-background points to avoid blaming EIS without evidence.
    """
    Hn = H / (H[2, 2] if abs(H[2, 2]) > 1e-12 else 1.0)
    a, b, c, d = float(Hn[0, 0]), float(Hn[0, 1]), float(Hn[1, 0]), float(Hn[1, 1])
    det = a * d - b * c
    sx = math.hypot(a, c)
    sy = abs(det) / max(sx, 1e-9)
    rot_deg = math.degrees(math.atan2(c, a))
    scale_iso = math.sqrt(abs(det)) if abs(det) > 1e-9 else 1.0
    shear = (a * b + c * d) / max(sx * sx, 1e-9)

    out: dict[str, Any] = {
        "scale_iso": round(scale_iso, 4),
        "scale_x": round(sx, 4),
        "scale_y": round(sy, 4),
        "rot_deg": round(rot_deg, 3),
        "shear": round(shear, 4),
        "tx_px": round(float(Hn[0, 2]), 2),
        "ty_px": round(float(Hn[1, 2]), 2),
    }

    if bg_pts0 is not None and bg_pts1 is not None and len(bg_pts0) >= 6:
        # Fit 2D similarity (s*R*x + t) using Umeyama least-squares
        p0 = bg_pts0.astype(np.float64)
        p1 = bg_pts1.astype(np.float64)
        m0 = p0.mean(axis=0)
        m1 = p1.mean(axis=0)
        q0 = p0 - m0
        q1 = p1 - m1
        var0 = float(np.sum(q0 * q0)) / len(p0)
        if var0 > 1e-6:
            cov = (q1.T @ q0) / len(p0)
            U, S, Vt = np.linalg.svd(cov)
            D = np.diag([1.0, 1.0 if np.linalg.det(U @ Vt) >= 0 else -1.0])
            R = U @ D @ Vt
            sc = float(np.sum(S * np.diag(D)) / var0)
            t = m1 - sc * (R @ m0)
            pred = (sc * (p0 @ R.T)) + t
            sim_err = np.linalg.norm(pred - p1, axis=1)
            out["far_sim_scale"] = round(sc, 4)
            out["far_sim_rot_deg"] = round(math.degrees(math.atan2(R[1, 0], R[0, 0])), 3)
            out["far_sim_err_med_px"] = round(float(np.median(sim_err)), 3)
            out["far_sim_err_p90_px"] = round(float(np.percentile(sim_err, 90)), 3)
    return out


def align_pair_native_coarse_to_fine(
    ref_gray_nat: np.ndarray,
    other_gray_nat: np.ndarray,
    inv_depth_ref_nat: np.ndarray,
    cfg: dict[str, Any],
    device: torch.device,
    init_H_640: np.ndarray | None = None,
    dec_wh: tuple[int, int] | None = None,
    use_layered_bg: bool = True,
) -> dict[str, Any]:
    """Align a SINGLE pair (ref_nat -> other_nat) with ZERO bridging across other frames.

    If `init_H_640` is supplied (from Stage 1 Method B/C 640p chain), scales it to native
    coordinates as initial guess for dense 8x8 native seeded KLT.
    If `init_H_640` is None (e.g., Stage 2 independent single holdout frame), computes a
    coarse 320p FFT phase-correlation shift -> 640p seeded KLT -> 640p BG H -> native seeded KLT!
    """
    hn, wn = ref_gray_nat.shape
    min_inl = int(cfg.get("layered_bg_min_inliers", 12))
    bg_q = float(cfg.get("layered_bg_depth_quantile", 0.50))
    fg_q = float(cfg.get("layered_fg_depth_quantile", 0.70))
    nat_thresh = float(cfg.get("layered_native_bg_ransac_thresh_px", 2.5))

    def _rescale_H(H: np.ndarray, from_wh: tuple[int, int], to_wh: tuple[int, int]) -> np.ndarray:
        sx = to_wh[0] / float(from_wh[0])
        sy = to_wh[1] / float(from_wh[1])
        S = np.diag([sx, sy, 1.0])
        Sinv = np.diag([1.0 / sx, 1.0 / sy, 1.0])
        return S @ H @ Sinv

    # Step 1: Obtain native initial homography `H_init_nat`
    H_init_nat: np.ndarray | None = None
    init_source = "none"

    if init_H_640 is not None and dec_wh is not None:
        H_init_nat = _rescale_H(init_H_640, dec_wh, (wn, hn))
        init_source = "stage1_chain_H640"
    else:
        # Independent single-pair coarse-to-fine (for Stage 2 holdout frames; never upscale!)
        sc = min(1.0, 640.0 / max(wn, hn))
        w6, h6 = max(64, int(round(wn * sc))), max(64, int(round(hn * sc)))
        r6 = F.interpolate(
            torch.from_numpy(ref_gray_nat).to(device).view(1, 1, hn, wn),
            size=(h6, w6),
            mode="bilinear",
            align_corners=False,
        ).squeeze().cpu().numpy()
        o6 = F.interpolate(
            torch.from_numpy(other_gray_nat).to(device).view(1, 1, hn, wn),
            size=(h6, w6),
            mode="bilinear",
            align_corners=False,
        ).squeeze().cpu().numpy()
        d6 = F.interpolate(
            torch.from_numpy(inv_depth_ref_nat).to(device).view(1, 1, hn, wn),
            size=(h6, w6),
            mode="bilinear",
            align_corners=False,
        ).squeeze().cpu().numpy()

        # FFT phase correlation coarse shift (BG-masked when layered, unmasked fallback, plus zero-shift)
        bg_mask_d6 = (d6 <= np.percentile(d6, 100.0 * bg_q)) if use_layered_bg else None
        pts6 = detect_grid_features(r6, grid_rows=8, grid_cols=8, max_per_cell=12, min_response=1.0e-4, device=device)

        seed_candidates: list[tuple[str, np.ndarray]] = [("zero_640", pts6.copy())]
        if bg_mask_d6 is not None:
            dxb, dyb, pkb = estimate_coarse_shift_fft(r6, o6, max_size=256, device=device, bg_mask0=bg_mask_d6)
            seed_candidates.append((f"fft_bg_640(peak={pkb:.1f},dx={dxb:.1f},dy={dyb:.1f})", pts6 + np.array([[dxb, dyb]], dtype=np.float32)))
        dx0, dy0, peak_r = estimate_coarse_shift_fft(r6, o6, max_size=256, device=device, bg_mask0=None)
        seed_candidates.append((f"fft_640(peak={peak_r:.1f},dx={dx0:.1f},dy={dy0:.1f})", pts6 + np.array([[dx0, dy0]], dtype=np.float32)))

        best_score = -1
        best_H6 = None
        for label, init_p in seed_candidates:
            # Shallow pyramid (levels=3) when seeded by FFT so coarse blur cannot pull BG onto FG;
            # keep levels=5 only for unseeded zero-shift baseline.
            lv_seed = 5 if label == "zero_640" else 3
            tr_c = track_seeded_klt(r6, o6, pts6, init_pts1_np=init_p, levels=lv_seed, win_radius=6, max_fb_err_px=0.9, min_zncc=0.70, device=device)
            p0_6, p1_6 = tr_c["pts0"], tr_c["pts1"]
            if len(p0_6) < 12:
                continue
            if use_layered_bg:
                ix6 = np.clip(np.round(p0_6[:, 0]).astype(int), 0, w6 - 1)
                iy6 = np.clip(np.round(p0_6[:, 1]).astype(int), 0, h6 - 1)
                dep6 = d6[iy6, ix6]
                bg_m6 = dep6 <= np.percentile(d6, 100.0 * bg_q)
                if int(bg_m6.sum()) < 8:
                    continue
                H6, inl6, _ = ransac_homography(p0_6[bg_m6], p1_6[bg_m6], thresh_px=2.2, max_iters=600)
            else:
                H6, inl6, _ = ransac_homography(p0_6, p1_6, thresh_px=2.2, max_iters=600)
            score = int(inl6.sum()) if H6 is not None else 0
            if score > best_score:
                best_score = score
                best_H6 = H6
                init_source = label

        if best_H6 is not None and best_score >= 8:
            H_init_nat = _rescale_H(best_H6, (w6, h6), (wn, hn))

    # Step 2: Native resolution dense 8x8 seeded KLT refinement
    if H_init_nat is None:
        # Also try pure translation peak directly on native coordinates if 640p init failed
        dx_f, dy_f, _ = estimate_coarse_shift_fft(ref_gray_nat, other_gray_nat, max_size=256, device=device)
        H_init_nat = np.array([[1.0, 0.0, dx_f], [0.0, 1.0, dy_f], [0.0, 0.0, 1.0]], dtype=np.float64)
    pts_nat = detect_grid_features(ref_gray_nat, grid_rows=8, grid_cols=8, max_per_cell=12, min_response=1.0e-4, device=device)
    if H_init_nat is not None and len(pts_nat) > 0:
        init_p1_nat = apply_homography(H_init_nat, pts_nat).astype(np.float32)
    else:
        init_p1_nat = pts_nat.copy()

    # Native seeded KLT uses shallow pyramid (levels=3) because H_init_nat is already close;
    # this prevents coarse 1/16 pyramid blur from pulling BG points onto shifted foreground.
    tr_n = track_seeded_klt(
        ref_gray_nat,
        other_gray_nat,
        pts_nat,
        init_pts1_np=init_p1_nat,
        levels=3,
        win_radius=6,
        iters_per_level=8,
        max_fb_err_px=0.8,
        min_zncc=0.72,
        device=device,
    )
    p0_n, p1_n = tr_n["pts0"], tr_n["pts1"]

    if len(p0_n) < 16:
        return {
            "ok": False,
            "reason": f"too_few_native_tracks({len(p0_n)})",
            "init_source": init_source,
            "n_detected_nat": int(len(pts_nat)),
            "n_tracked_nat": int(len(p0_n)),
            "n_bg_candidates": 0,
            "n_bg_inliers": 0,
            "bg_cov16": 0.0,
            "bg_reproj_err_med_px": None,
            "H_bg": None,
        }

    ix = np.clip(np.round(p0_n[:, 0]).astype(int), 0, wn - 1)
    iy = np.clip(np.round(p0_n[:, 1]).astype(int), 0, hn - 1)
    deps = inv_depth_ref_nat[iy, ix]

    if use_layered_bg:
        # Strict far-background quantile from FULL depth map (never silently pull in FG!)
        bg_cut_global = np.percentile(inv_depth_ref_nat, 100.0 * bg_q)
        bg_mask = deps <= bg_cut_global
        if int(bg_mask.sum()) < int(cfg.get("layered_bg_min_pts", 16)):
            bg_mask = deps <= np.percentile(inv_depth_ref_nat, 65.0)
        if int(bg_mask.sum()) < min_inl:
            return {
                "ok": False,
                "reason": f"bg_layer_too_sparse({int(bg_mask.sum())}<{min_inl})",
                "init_source": init_source,
                "n_detected_nat": int(len(pts_nat)),
                "n_tracked_nat": int(len(p0_n)),
                "n_bg_candidates": int(bg_mask.sum()),
                "n_bg_inliers": 0,
                "bg_cov16": 0.0,
                "bg_reproj_err_med_px": None,
                "H_bg": None,
            }
    else:
        bg_mask = np.ones(len(p0_n), dtype=bool)

    H_bg, inl_bg, errs_bg = ransac_homography(
        p0_n[bg_mask], p1_n[bg_mask], thresh_px=nat_thresh, max_iters=800
    )
    if H_bg is None or int(inl_bg.sum()) < min_inl:
        return {
            "ok": False,
            "reason": f"bg_ransac_insufficient_inliers({int(inl_bg.sum()) if H_bg is not None else 0}<{min_inl})",
            "init_source": init_source,
            "n_detected_nat": int(len(pts_nat)),
            "n_tracked_nat": int(len(p0_n)),
            "n_bg_candidates": int(bg_mask.sum()),
            "n_bg_inliers": int(inl_bg.sum()) if H_bg is not None else 0,
            "bg_cov16": 0.0,
            "bg_reproj_err_med_px": None,
            "H_bg": None,
        }

    # Optional second refinement pass: pull in any additional BG-consistent points in far 65% depth
    # (widens spatial coverage without ever letting near FG points corrupt H_bg!)
    if use_layered_bg:
        far_65 = deps <= np.percentile(inv_depth_ref_nat, 65.0)
        if int(far_65.sum()) > int(bg_mask.sum()):
            all_err = np.linalg.norm(p1_n - apply_homography(H_bg, p0_n), axis=1)
            bg_expand = far_65 & (all_err <= nat_thresh * 1.1)
            if int(bg_expand.sum()) >= int(inl_bg.sum()) + 4:
                H_refit, inl_refit, errs_refit = ransac_homography(
                    p0_n[bg_expand], p1_n[bg_expand], thresh_px=nat_thresh, max_iters=600
                )
                if H_refit is not None and int(inl_refit.sum()) >= int(inl_bg.sum()):
                    H_bg, bg_mask, inl_bg, errs_bg = H_refit, bg_expand, inl_refit, errs_refit

    bg_in_p0 = p0_n[bg_mask][inl_bg]
    bg_in_p1 = p1_n[bg_mask][inl_bg]
    bg_cov16, bg_cells16 = compute_spatial_coverage(bg_in_p0, wn, hn)
    decomp = decompose_homography_and_far_similarity(H_bg, bg_in_p0, bg_in_p1)

    # Foreground shift summary (relative to fitted static background H_bg)
    fg_mask = deps >= np.percentile(deps, 100.0 * fg_q)
    fg_res_vec = [0.0, 0.0]
    fg_res_mag = 0.0
    if int(fg_mask.sum()) >= int(cfg.get("layered_fg_min_pts", 10)):
        fg_err_vec = p1_n[fg_mask] - apply_homography(H_bg, p0_n[fg_mask])
        med_v = np.median(fg_err_vec, axis=0)
        fg_res_vec = [round(float(med_v[0]), 2), round(float(med_v[1]), 2)]
        fg_res_mag = round(float(np.linalg.norm(med_v)), 2)

    return {
        "ok": True,
        "reason": "aligned",
        "init_source": init_source,
        "n_detected_nat": int(len(pts_nat)),
        "n_tracked_nat": int(len(p0_n)),
        "n_bg_candidates": int(bg_mask.sum()),
        "n_bg_inliers": int(inl_bg.sum()),
        "bg_cov16": round(bg_cov16, 3),
        "bg_cells16": int(bg_cells16),
        "bg_reproj_err_med_px": round(float(np.median(errs_bg[inl_bg])), 3),
        "bg_reproj_err_p90_px": round(float(np.percentile(errs_bg[inl_bg], 90)), 3),
        "H_bg": H_bg,
        "H_bg_decomp": decomp,
        "fg_res_vec_nat_px": fg_res_vec,
        "fg_res_mag_nat_px": fg_res_mag,
    }
