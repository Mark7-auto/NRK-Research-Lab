"""C-04C Color-Seam Defect Classification & Repair Prototypes (P0, P1, P2_ext, P2_tex, P2_wide, P3).

Key guarantees:
- Works in linear-light premultiplied alpha space (avoids dark halos on semi-transparent hair/needle edges).
- Never classifies holes by brightness (protects dark hair, true black pixels, and reliable opaque surfaces).
- P2 strictly gates donors to the BACKGROUND side of depth edges (inspired by freeze-motion-b03a1/renderer.py extend()).
- P2_tex performs non-mirrored background-only local patch matching (never mirrors people/trunks/text).
- P3 maintains a bounded cache of strictly ORIGINAL reliable observations (never propagates guessed/estimated colors),
  with depth-occlusion check, round-trip error check, color-difference rejection, temporal decay, and jump invalidation.
- Outputs per-pixel source map: 0=ORIGINAL, 1=REPROJECTED, 2=ESTIMATED, 3=UNREPAIRED.
- When repair_enabled=False, returns bit-exact P0 copy (max_abs_diff == 0).
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn.functional as F

from c04c_common import DEVICE, camera_basis_t, linear_to_srgb_t, srgb_to_linear_t, view_tans

# Source map labels
SRC_ORIGINAL = 0
SRC_REPROJECTED = 1
SRC_ESTIMATED = 2
SRC_UNREPAIRED = 3

# 4-class defect map labels
DEF_NONE = 0
DEF_NEAR_TRANSP_HOLE = 1     # interior alpha < 0.08
DEF_SEMI_TRANSP_BLEND = 2    # 0.08 <= alpha < 0.85
DEF_COVERED_STRETCH = 3      # alpha >= 0.85 with strong anisotropy/footprint stretch evidence
DEF_OUTER_BOUNDARY = 4       # border-connected alpha < 0.08


def extract_matte_linear(
    p0_u8: np.ndarray,
    blk_u8: np.ndarray,
    mag_u8: np.ndarray,
    blend_space: str = "linear",
) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    """Extract (p0_lin, blk_pre_lin, alpha, p0_srgb_f) tensors on DEVICE from triple-clear WebGL2 frames."""
    p0_s = torch.from_numpy(p0_u8[..., :3].astype(np.float32) / 255.0).to(DEVICE)
    blk_s = torch.from_numpy(blk_u8[..., :3].astype(np.float32) / 255.0).to(DEVICE)
    mag_s = torch.from_numpy(mag_u8[..., :3].astype(np.float32) / 255.0).to(DEVICE)

    p0_lin = srgb_to_linear_t(p0_s)
    blk_lin = srgb_to_linear_t(blk_s)
    mag_lin = srgb_to_linear_t(mag_s)

    if blend_space == "srgb":
        # WebGL blended in sRGB directly: C_mag - C_blk = (1 - alpha) * (1, 0, 1)
        transp = (0.5 * ((mag_s[..., 0] - blk_s[..., 0]) + (mag_s[..., 2] - blk_s[..., 2]))).clamp(0.0, 1.0)
    else:
        # WebGL blended in linear light before sRGB encode: lin(C_mag) - lin(C_blk) = (1 - alpha) * (1, 0, 1)
        transp = (0.5 * ((mag_lin[..., 0] - blk_lin[..., 0]) + (mag_lin[..., 2] - blk_lin[..., 2]))).clamp(0.0, 1.0)
    alpha = (1.0 - transp).clamp(0.0, 1.0)
    if blend_space == "srgb":
        # Undo premultiplication before the nonlinear transfer function.
        a = alpha.unsqueeze(-1)
        blk_lin = srgb_to_linear_t((blk_s / a.clamp_min(1/255)).clamp(0,1)) * a
    return p0_lin, blk_lin, alpha, p0_s


def _border_connected_holes(hole_mask: torch.Tensor, max_iters: int = 256) -> torch.Tensor:
    """Exact GPU iterative flood-fill (4-connected) from all 4 outer viewport borders inside hole_mask."""
    H, W = hole_mask.shape
    h_f = hole_mask.float().unsqueeze(0).unsqueeze(0)
    seed = torch.zeros_like(h_f)
    seed[:, :, 0, :] = h_f[:, :, 0, :]
    seed[:, :, H - 1, :] = h_f[:, :, H - 1, :]
    seed[:, :, :, 0] = h_f[:, :, :, 0]
    seed[:, :, :, W - 1] = h_f[:, :, :, W - 1]
    # Cross 3x3 kernel approximates 4-connectivity via separate H/V max pool
    for _ in range(max_iters):
        up_dn = F.max_pool2d(seed, kernel_size=(3, 1), stride=1, padding=(1, 0))
        lt_rt = F.max_pool2d(seed, kernel_size=(1, 3), stride=1, padding=(0, 1))
        nxt = torch.maximum(up_dn, lt_rt) * h_f
        if torch.equal(nxt, seed):
            break
        seed = nxt
    return seed[0, 0] > 0.5


def _distance_to_reliable(reliable_mask: torch.Tensor, max_dist: int = 64) -> torch.Tensor:
    """Fast GPU Chebyshev/Chamfer-like distance (pixels) from nearest True in reliable_mask, capped at max_dist."""
    H, W = reliable_mask.shape
    front = reliable_mask.float().unsqueeze(0).unsqueeze(0)
    dist = torch.full((1, 1, H, W), float(max_dist + 1), device=reliable_mask.device, dtype=torch.float32)
    dist = torch.where(front > 0.5, torch.zeros_like(dist), dist)
    cur = front
    for step in range(1, max_dist + 1):
        exp = F.max_pool2d(cur, kernel_size=3, stride=1, padding=1)
        newly = (exp > 0.5) & (cur < 0.5)
        dist = torch.where(newly, torch.full_like(dist, float(step)), dist)
        cur = exp
        if not bool((cur < 0.5).any()):
            break
    return dist[0, 0]


def classify_defects(
    alpha: torch.Tensor,
    p0_lin: torch.Tensor,
    z_near: Optional[torch.Tensor] = None,
    aniso_max: Optional[torch.Tensor] = None,
    proj_rad: Optional[torch.Tensor] = None,
    aniso_thresh: float = 28.0,
    proj_rad_thresh: float = 10.0,
) -> Dict[str, Any]:
    """Classify pixels into 4 defect classes without using brightness to detect holes."""
    t0 = time.perf_counter()
    hole_bin = alpha < 0.08
    semi_bin = (alpha >= 0.08) & (alpha < 0.85)
    reliable_bin = alpha >= 0.85

    outer_boundary = _border_connected_holes(hole_bin)
    near_transp_hole = hole_bin & (~outer_boundary)

    # Covered-but-stretched artifact proxy: requires high front-band Gaussian anisotropy + large footprint + shear gradient
    covered_stretch = torch.zeros_like(hole_bin)
    if aniso_max is not None and proj_rad is not None:
        gray = (0.2126 * p0_lin[..., 0] + 0.7152 * p0_lin[..., 1] + 0.0722 * p0_lin[..., 2]).unsqueeze(0).unsqueeze(0)
        gx = torch.abs(F.pad(gray[:, :, :, 1:] - gray[:, :, :, :-1], (0, 1)))
        gy = torch.abs(F.pad(gray[:, :, 1:, :] - gray[:, :, :-1, :], (0, 0, 0, 1)))
        g_max = torch.maximum(gx, gy)
        g_min = torch.minimum(gx, gy)
        grad_aniso = (g_max / (g_min + 0.01))[0, 0]
        covered_stretch = (
            reliable_bin
            & (aniso_max > aniso_thresh)
            & (proj_rad > proj_rad_thresh)
            & (grad_aniso > 2.4)
        )

    defect_map = torch.zeros(alpha.shape, device=alpha.device, dtype=torch.uint8)
    defect_map[near_transp_hole] = DEF_NEAR_TRANSP_HOLE
    defect_map[semi_bin] = DEF_SEMI_TRANSP_BLEND
    defect_map[covered_stretch] = DEF_COVERED_STRETCH
    defect_map[outer_boundary] = DEF_OUTER_BOUNDARY

    # Seam distance transform from reliable non-stretched pixels
    donor_ok = reliable_bin & (~covered_stretch)
    dist_map = _distance_to_reliable(donor_ok, max_dist=64)

    # Width bands for holes (near_transp_hole | outer_boundary)
    any_hole = hole_bin
    band_narrow = any_hole & (dist_map <= 3)
    band_medium = any_hole & (dist_map > 3) & (dist_map <= 11)
    band_wide = any_hole & (dist_map > 11) & (dist_map <= 31)
    band_very_wide = any_hole & (dist_map > 31)

    n_pix = float(alpha.numel())
    stats = {
        "near_transp_hole_pct": float(near_transp_hole.sum().item() / n_pix * 100.0),
        "semi_transp_blend_pct": float(semi_bin.sum().item() / n_pix * 100.0),
        "covered_stretch_pct": float(covered_stretch.sum().item() / n_pix * 100.0),
        "outer_boundary_pct": float(outer_boundary.sum().item() / n_pix * 100.0),
        "reliable_pct": float(donor_ok.sum().item() / n_pix * 100.0),
        "hole_narrow_pct": float(band_narrow.sum().item() / n_pix * 100.0),
        "hole_medium_pct": float(band_medium.sum().item() / n_pix * 100.0),
        "hole_wide_pct": float(band_wide.sum().item() / n_pix * 100.0),
        "hole_very_wide_pct": float(band_very_wide.sum().item() / n_pix * 100.0),
        "classify_ms": (time.perf_counter() - t0) * 1000.0,
    }
    return {
        "defect_map": defect_map,
        "hole_bin": hole_bin,
        "outer_boundary": outer_boundary,
        "near_transp_hole": near_transp_hole,
        "semi_bin": semi_bin,
        "covered_stretch": covered_stretch,
        "donor_ok": donor_ok,
        "dist_map": dist_map,
        "stats": stats,
    }


def _norm_conv_multiscale(
    color_lin: torch.Tensor,   # (H, W, 3)
    weight_map: torch.Tensor,  # (H, W)
    radii: List[Tuple[int, int]],
    low_freq_blur: bool = False,
) -> Tuple[torch.Tensor, torch.Tensor]:
    """Multi-scale normalized convolution from original donors only (b03a1 extend() pattern)."""
    H, W, _ = color_lin.shape
    data = torch.cat([color_lin * weight_map.unsqueeze(-1), weight_map.unsqueeze(-1)], dim=-1)
    data = data.permute(2, 0, 1).unsqueeze(0)  # (1, 4, H, W)
    out = torch.zeros_like(color_lin)
    remain = torch.ones((H, W), device=color_lin.device, dtype=torch.float32)

    for ry, rx in radii:
        # Use replicate padding? Zero padding avoids artificial border smear bias; weight handles edges.
        pool = F.avg_pool2d(data, kernel_size=(2 * ry + 1, 2 * rx + 1), stride=1, padding=(ry, rx))
        if low_freq_blur:
            pool = F.avg_pool2d(pool, kernel_size=(5, 5), stride=1, padding=2)
        p_hwc = pool[0].permute(1, 2, 0)
        w_sum = p_hwc[..., 3]
        est = p_hwc[..., :3] / w_sum.clamp_min(1e-8).unsqueeze(-1)
        # Accept scale once donor mass passes conservative threshold
        area = float((2 * ry + 1) * (2 * rx + 1))
        a = (w_sum * area * 0.35).clamp(0.0, 1.0)
        out = out + (remain * a).unsqueeze(-1) * est
        remain = remain * (1.0 - a)
        if not bool((remain > 1e-3).any()):
            break
    filled = remain < 0.35
    return out / (1-remain).clamp_min(1e-6).unsqueeze(-1), filled


def _background_donor_weights(
    donor_ok: torch.Tensor,
    z_near: Optional[torch.Tensor],
    depth_bias_pow: float = 3.0,
    discont_ratio: float = 1.25,
    bg_gate_frac: float = 0.72,
) -> Tuple[torch.Tensor, Optional[torch.Tensor]]:
    """Restrict donors near depth discontinuities to the BACKGROUND side so dark hair/needles never bleed."""
    if z_near is None:
        return donor_ok.float(), None

    valid_d = donor_ok & torch.isfinite(z_near) & (z_near > 0.05)
    z_clean = torch.where(valid_d, z_near, torch.zeros_like(z_near)).unsqueeze(0).unsqueeze(0)
    # Span a 24 px gap plus a full 24 px donor kernel. Separable square max.
    def maximum(t, r=24):
        k = 2*r+1
        h = F.max_pool2d(t, (1,k), stride=1, padding=(0,r))
        return F.max_pool2d(h, (k,1), stride=1, padding=(r,0))[0,0]
    z_max_loc = maximum(z_clean)
    z_inf = torch.where(valid_d, z_near, torch.full_like(z_near, 1e6))[None,None]
    z_min_loc = -maximum(-z_inf)

    # Only expand depth search near internal horizontal gaps with two visible banks.
    # Do not suppress distant edge donors along open borders or thin gaps.
    x = torch.arange(donor_ok.shape[1], device=donor_ok.device)[None,:]
    left = torch.cummax(torch.where(donor_ok, x, -10000), dim=1).values
    right = torch.cummin(torch.where(donor_ok, x, 100000).flip(1), dim=1).values.flip(1)
    gap = right - left - 1
    wide = ((gap >= 16) & (gap <= 48)).float()[None,None]
    expanded = F.max_pool2d(wide, (17,49), stride=1, padding=(8,24))[0,0] > 0
    z_max_loc = torch.where(expanded, maximum(z_clean,49), z_max_loc)
    z_min_loc = torch.where(expanded, -maximum(-z_inf,49), z_min_loc)
    has_edge = (z_max_loc > 0.05) & (z_min_loc < 1e5) & (z_max_loc / z_min_loc.clamp_min(0.05) > discont_ratio)
    # On depth edges: keep ONLY background-side donors (>= bg_gate_frac * z_max_loc); on flat regions keep all donors
    is_bg_side = (~has_edge) | (z_near >= bg_gate_frac * z_max_loc)
    bg_donor_mask = valid_d & is_bg_side

    # Smooth continuous depth bias inspired by b03a1 renderer.py extend(): pow(z_rel, 3)
    # Strictly ZERO on near foreground donors near depth discontinuities so orange pillars / dark hair NEVER bleed!
    z_rel = (z_near / z_max_loc.clamp_min(0.05)).clamp(0.1, 1.5)
    w = torch.where(bg_donor_mask, z_rel.pow(depth_bias_pow), 0.)
    return w, z_max_loc


def _patch_texture_match_bg(
    target_mask: torch.Tensor,     # (H, W) bool pixels needing texture fill
    seed_lin: torch.Tensor,        # (H, W, 3) P2_ext initial color
    donor_bg_mask: torch.Tensor,   # (H, W) bool strictly reliable BACKGROUND donors (no FG!)
    orig_lin: torch.Tensor,        # (H, W, 3) original reliable linear colors
    patch_r: int = 2,              # 5x5 patch
    max_search: int = 12,          # non-mirrored background-only offset search radius
) -> Tuple[torch.Tensor, torch.Tensor]:
    """Conservative non-mirrored local patch texture match using ONLY background donors.

    Never mirrors/flips images (prevents duplicating people, trunks, or text).
    Samples candidate offsets strictly inside reliable background area and blends when SSD improves.
    """
    H, W, _ = orig_lin.shape
    out = seed_lin.clone()
    matched = torch.zeros_like(target_mask)
    if not bool(target_mask.any()) or not bool(donor_bg_mask.any()):
        return out, matched

    # Candidate non-mirrored directional offsets (multi-ring, favoring horizontal/vertical/diagonal background neighbors)
    offsets: List[Tuple[int, int]] = []
    for d in (4, 7, 11):
        if d <= max_search:
            offsets.extend([(0, d), (0, -d), (d, 0), (-d, 0), (d, d), (d, -d), (-d, d), (-d, -d)])

    # Check high-texture / structured donors (exclude sharp foreground edges or huge variance -> avoids copying trunks/text)
    d_mask_f = donor_bg_mask.float().unsqueeze(0).unsqueeze(0)
    k = 2 * patch_r + 1
    orig_nchw = orig_lin.permute(2, 0, 1).unsqueeze(0)
    mean_c = F.avg_pool2d(orig_nchw * d_mask_f, k, stride=1, padding=patch_r) / F.avg_pool2d(d_mask_f, k, stride=1, padding=patch_r).clamp_min(1e-6)
    sq_c = F.avg_pool2d((orig_nchw * orig_nchw) * d_mask_f, k, stride=1, padding=patch_r) / F.avg_pool2d(d_mask_f, k, stride=1, padding=patch_r).clamp_min(1e-6)
    var_c = (sq_c - mean_c * mean_c).clamp_min(0.0).mean(dim=1)[0]
    # Purely donor-supported patches with mild/moderate natural texture variance (0.0001..0.06)
    full_donor_patch = (F.avg_pool2d(d_mask_f, k, stride=1, padding=patch_r)[0, 0] > 0.96) & (var_c < 0.06)

    best_ssd = torch.full((H, W), 1e9, device=orig_lin.device, dtype=torch.float32)
    best_col = seed_lin.clone()

    # Use seed_lin around seam boundary as the target query template (only reliable match region matters)
    for dy, dx in offsets:
        # Shifted donor pixel -> target (y, x) gets value from (y + dy, x + dx)
        if abs(dy) >= H or abs(dx) >= W:
            continue
        pad_l, pad_r = max(0, -dx), max(0, dx)
        pad_t, pad_b = max(0, -dy), max(0, dy)
        shifted_ok = F.pad(full_donor_patch.float().unsqueeze(0).unsqueeze(0), (pad_l, pad_r, pad_t, pad_b))[0, 0]
        shifted_col = F.pad(orig_nchw, (pad_l, pad_r, pad_t, pad_b), mode="replicate")[0]
        y0, x0 = max(0, dy), max(0, dx)
        cand_ok = shifted_ok[y0:y0 + H, x0:x0 + W] > 0.5
        cand_col = shifted_col[:, y0:y0 + H, x0:x0 + W].permute(1, 2, 0)

        diff = ((cand_col - seed_lin) ** 2).mean(dim=-1, keepdim=False)
        # Smooth SSD over 5x5 patch for texture consistency
        ssd = F.avg_pool2d(diff.unsqueeze(0).unsqueeze(0), k, stride=1, padding=patch_r)[0, 0]
        better = target_mask & cand_ok & (ssd < best_ssd) & (ssd < 0.03)
        best_ssd = torch.where(better, ssd, best_ssd)
        best_col = torch.where(better.unsqueeze(-1), cand_col, best_col)
        matched = matched | better

    # Soft blend 65% matched background texture + 35% low-freq seed to avoid patch seams
    out = torch.where(matched.unsqueeze(-1), 0.65 * best_col + 0.35 * seed_lin, seed_lin)
    return out, matched


@dataclass
class HistoryEntry:
    frame_idx: int
    pose: Dict[str, Any]
    width: int
    height: int
    horizontal_fov: bool
    rgb_lin: torch.Tensor      # (H, W, 3) ONLY ORIGINAL reliable pixels
    z_near: torch.Tensor       # (H, W)
    reliable_mask: torch.Tensor  # (H, W) bool (source == ORIGINAL && alpha >= 0.90)
    is_center: bool = False


@dataclass
class P3HistoryCache:
    """Bounded cache storing strictly ORIGINAL reliable observations (never estimated/reprojected)."""
    max_history: int = 8
    decay_frames: float = 18.0
    jump_pos_m: float = 0.8
    jump_angle_deg: float = 12.0
    center: Optional[HistoryEntry] = None
    history: List[HistoryEntry] = field(default_factory=list)
    invalidations: int = 0
    held_pose: Optional[dict] = None
    held_refs: tuple = ()

    def reset(self) -> None:
        self.held_pose, self.held_refs = None, ()
        self.center = None
        self.history.clear()
        self.invalidations += 1

    def maybe_invalidate(self, pose: Dict[str, Any], width: int, height: int, horizontal_fov: bool) -> bool:
        if not self.history and self.center is None:
            return False
        last = self.history[-1] if self.history else self.center
        if last.width != width or last.height != height or last.horizontal_fov != horizontal_fov:
            self.reset()
            return True
        if abs(float(last.pose["fov"]) - float(pose["fov"])) > 0.5:
            self.reset()
            return True
        dpos = math.dist(
            [last.pose["position"]["x"], last.pose["position"]["y"], last.pose["position"]["z"]],
            [pose["position"]["x"], pose["position"]["y"], pose["position"]["z"]],
        )
        dang = max(
            abs(float(last.pose["angles"]["x"]) - float(pose["angles"]["x"])),
            abs(float(last.pose["angles"]["y"]) - float(pose["angles"]["y"])),
        )
        if dpos > self.jump_pos_m or dang > self.jump_angle_deg:
            self.reset()
            return True
        return False

    def push_original(self, entry: HistoryEntry) -> None:
        if entry.is_center:
            self.center = entry
            return
        self.history.append(entry)
        if len(self.history) > self.max_history:
            self.history.pop(0)


def _reproject_from_ref(
    curr_pose: Dict[str, Any],
    curr_z_est: torch.Tensor,
    curr_bg_seed_lin: torch.Tensor,
    target_mask: torch.Tensor,
    width: int,
    height: int,
    horizontal_fov: bool,
    ref: HistoryEntry,
    depth_rel_tol: float = 0.14,
    roundtrip_px_tol: float = 0.75,
    color_l1_tol: float = 0.35,
) -> Tuple[torch.Tensor, torch.Tensor]:
    """Reproject current target pixels into a reliable ORIGINAL reference frame with full geometric/color checks."""
    H, W = height, width
    out_col = torch.zeros((H, W, 3), device=DEVICE, dtype=torch.float32)
    accepted = torch.zeros((H, W), device=DEVICE, dtype=torch.bool)
    if not bool(target_mask.any()):
        return out_col, accepted

    ys, xs = torch.nonzero(target_mask, as_tuple=True)
    zc = curr_z_est[ys, xs]
    valid_z = torch.isfinite(zc) & (zc > 0.05)
    if not bool(valid_z.any()):
        return out_col, accepted
    ys, xs, zc = ys[valid_z], xs[valid_z], zc[valid_z]

    # Current pixel -> world 3D point
    pc, rc, uc, fc = camera_basis_t(curr_pose, DEVICE)
    th_c, tv_c = view_tans(W, H, float(curr_pose["fov"]), horizontal_fov)
    u_ndc = ((xs.float() + 0.5) / W) * 2.0 - 1.0
    v_ndc = 1.0 - ((ys.float() + 0.5) / H) * 2.0
    pw = (
        pc[None, :]
        + (u_ndc * zc * th_c)[:, None] * rc[None, :]
        + (v_ndc * zc * tv_c)[:, None] * uc[None, :]
        + zc[:, None] * fc[None, :]
    )

    # World -> reference pixel
    pr, rr, ur, fr = camera_basis_t(ref.pose, DEVICE)
    th_r, tv_r = view_tans(ref.width, ref.height, float(ref.pose["fov"]), ref.horizontal_fov)
    dr = pw - pr[None, :]
    zr = dr @ fr
    ur_n = (dr @ rr) / (zr.clamp_min(0.05) * th_r)
    vr_n = (dr @ ur) / (zr.clamp_min(0.05) * tv_r)
    in_r = (zr > 0.05) & (ur_n >= -1.0) & (ur_n <= 1.0) & (vr_n >= -1.0) & (vr_n <= 1.0)
    if not bool(in_r.any()):
        return out_col, accepted
    ys, xs, zc, zr, ur_n, vr_n = ys[in_r], xs[in_r], zc[in_r], zr[in_r], ur_n[in_r], vr_n[in_r]

    rx = torch.clamp(((ur_n + 1.0) * 0.5 * ref.width).long(), 0, ref.width - 1)
    ry = torch.clamp(((1.0 - (vr_n + 1.0) * 0.5) * ref.height).long(), 0, ref.height - 1)

    # 1. Reference reliability check (strictly ORIGINAL only!)
    ref_ok = ref.reliable_mask[ry, rx]
    # 2. Depth occlusion check
    z_ref = ref.z_near[ry, rx]
    depth_ok = torch.isfinite(z_ref) & (z_ref > 0.05) & ((torch.abs(zr - z_ref) / torch.maximum(zr, z_ref).clamp_min(0.05)) <= depth_rel_tol)

    # 3. Round-trip reprojection check using reference's OWN z_ref back to current pixel!
    ur_px = ((rx.float() + 0.5) / ref.width) * 2.0 - 1.0
    vr_px = 1.0 - ((ry.float() + 0.5) / ref.height) * 2.0
    pw_rt = (
        pr[None, :]
        + (ur_px * z_ref * th_r)[:, None] * rr[None, :]
        + (vr_px * z_ref * tv_r)[:, None] * ur[None, :]
        + z_ref[:, None] * fr[None, :]
    )
    dc_rt = pw_rt - pc[None, :]
    zc_rt = dc_rt @ fc
    uc_rt = (dc_rt @ rc) / (zc_rt.clamp_min(0.05) * th_c)
    vc_rt = (dc_rt @ uc) / (zc_rt.clamp_min(0.05) * tv_c)
    x_rt = (uc_rt + 1.0) * 0.5 * W - 0.5
    y_rt = (1.0 - (vc_rt + 1.0) * 0.5) * H - 0.5
    rt_err = torch.hypot(x_rt - xs.float(), y_rt - ys.float())
    rt_ok = (zc_rt > 0.05) & (rt_err <= roundtrip_px_tol)

    # 4. Color difference rejection against local background seed (rejects ghosts / moving edges)
    c_rep = ref.rgb_lin[ry, rx]
    c_seed = curr_bg_seed_lin[ys, xs]
    col_diff = torch.abs(c_rep - c_seed).mean(dim=-1)
    col_ok = col_diff <= color_l1_tol

    good = ref_ok & depth_ok & rt_ok & col_ok
    if bool(good.any()):
        gy, gx, gc = ys[good], xs[good], c_rep[good]
        out_col[gy, gx] = gc
        accepted[gy, gx] = True
    return out_col, accepted


def repair_frame(
    method: str,
    p0_u8: np.ndarray,
    blk_u8: np.ndarray,
    mag_u8: np.ndarray,
    pose: Dict[str, Any],
    width: int,
    height: int,
    horizontal_fov: bool,
    depth_maps: Optional[Dict[str, np.ndarray]] = None,
    cache: Optional[P3HistoryCache] = None,
    frame_idx: int = 0,
    blend_space: str = "linear",
    repair_enabled: bool = True,
    max_extend_px: int = 28,
    max_wide_extend_px: int = 48,
    is_center_frame: bool = False,
) -> Dict[str, Any]:
    """Run one of P0 | P1 | P2_ext | P2_tex | P2_wide | P3 and return RGB uint8, source map, defect map & timings."""
    t_start = time.perf_counter()
    if (not repair_enabled) or method == "P0":
        src = np.zeros((height, width), dtype=np.uint8)
        return {
            "rgb_u8": p0_u8[..., :3].copy(),
            "source_map": src,
            "defect_map": np.zeros((height, width), dtype=np.uint8),
            "defect_stats": {},
            "source_stats": {"original_pct": 100.0, "reprojected_pct": 0.0, "estimated_pct": 0.0, "unrepaired_pct": 0.0},
            "repair_ms": (time.perf_counter() - t_start) * 1000.0,
            "cache_invalidated": False,
        }

    p0_lin, blk_pre_lin, alpha, _ = extract_matte_linear(p0_u8, blk_u8, mag_u8, blend_space)
    z_near = torch.from_numpy(depth_maps["z_near"]).to(DEVICE) if depth_maps is not None else None
    aniso_max = torch.from_numpy(depth_maps["aniso_max"]).to(DEVICE) if depth_maps is not None else None
    proj_rad = torch.from_numpy(depth_maps["proj_rad"]).to(DEVICE) if depth_maps is not None else None

    cls = classify_defects(alpha, p0_lin, z_near, aniso_max, proj_rad)
    hole_bin = cls["hole_bin"]
    semi_bin = cls["semi_bin"]
    outer_boundary = cls["outer_boundary"]
    donor_ok = cls["donor_ok"]
    dist_map = cls["dist_map"]

    # Unpremultiplied original foreground linear color for reliable donors ONLY
    donor_lin = (blk_pre_lin / alpha.clamp_min(0.20).unsqueeze(-1)).clamp(0.0, 1.0)
    out_lin = p0_lin.clone()
    src_map = torch.full((height, width), SRC_ORIGINAL, device=DEVICE, dtype=torch.uint8)
    cache_inv = False

    if method == "P1":
        # Isotropic neighborhood weighted fill (NO depth gating — baseline showing FG bleed!)
        est_lin, filled = _norm_conv_multiscale(donor_lin, donor_ok.float(), [(1, 1), (2, 2), (4, 4), (8, 8), (16, 16)])
        repair_mask = hole_bin & filled & (dist_map <= max_extend_px)
        out_lin = torch.where(repair_mask.unsqueeze(-1), est_lin, out_lin)
        # Composite semi-transparent pixels over isotropic neighbor estimate in linear space
        out_lin = torch.where(semi_bin.unsqueeze(-1), (blk_pre_lin + (1.0 - alpha).unsqueeze(-1) * est_lin).clamp(0.0, 1.0), out_lin)
        src_map[repair_mask | (semi_bin & filled)] = SRC_ESTIMATED
        src_map[hole_bin & (~repair_mask)] = SRC_UNREPAIRED

    elif method in ("P2_ext", "P2_tex", "P2_wide", "P3"):
        # Background-side depth-gated donor weights
        bg_w, z_max_loc = _background_donor_weights(donor_ok, z_near)
        bg_radii = [(1, 2), (2, 5), (4, 12), (8, 24)]
        est_ext_lin, filled_ext = _norm_conv_multiscale(donor_lin, bg_w, bg_radii)

        # Estimate background depth for hole pixels (used by P3 reprojection)
        curr_z_est = z_near if z_near is not None else torch.zeros_like(alpha)
        if z_near is not None and z_max_loc is not None:
            curr_z_est = torch.where(hole_bin & (z_max_loc > 0.05), z_max_loc, curr_z_est)

        est_lin = est_ext_lin
        filled = filled_ext
        eff_max_dist = max_extend_px

        if method == "P2_tex":
            # Apply non-mirrored background-only local patch match on medium/wide holes
            valid_bg_donor = bg_w > 0.25
            tex_mask = hole_bin & (dist_map >= 3) & (dist_map <= max_extend_px)
            tex_lin, matched = _patch_texture_match_bg(tex_mask, est_ext_lin, valid_bg_donor, donor_lin)
            est_lin = tex_lin
            filled = filled_ext | matched

        elif method == "P2_wide":
            # Separate finite-distance low-frequency extend specifically for wide outer borders (>11 px up to 48 px)
            eff_max_dist = max_wide_extend_px
            wide_lin, filled_wide = _norm_conv_multiscale(donor_lin, bg_w, [(4, 8), (8, 16), (16, 32)], low_freq_blur=True)
            is_wide = outer_boundary & (dist_map > 11) & (dist_map <= max_wide_extend_px)
            # Feather smoothly into outer dark border over last 12px of max_wide_extend_px
            fade = ((max_wide_extend_px - dist_map) / 12.0).clamp(0.0, 1.0)
            est_lin = torch.where(is_wide.unsqueeze(-1), wide_lin * fade.unsqueeze(-1) + p0_lin * (1.0 - fade).unsqueeze(-1), est_ext_lin)
            filled = torch.where(is_wide, filled_wide, filled_ext)

        # P3: try center-view + reliable ORIGINAL history reprojection BEFORE P2 estimate!
        reproj_col = torch.zeros_like(out_lin)
        reproj_ok = torch.zeros_like(hole_bin)
        if method == "P3" and cache is not None and z_near is not None:
            cache_inv = cache.maybe_invalidate(pose, width, height, horizontal_fov)
            need_rep = (hole_bin | semi_bin)
            # 1. Center keyframe first (never contaminated by drift)
            refs: List[Tuple[float, HistoryEntry]] = []
            if cache.center is not None:
                refs.append((1.0, cache.center))
            # 2. Recent history frames ordered newest -> oldest with exponential temporal decay
            for h_ent in reversed(cache.history):
                age = max(0, frame_idx - h_ent.frame_idx)
                w_t = math.exp(-age / max(1.0, cache.decay_frames))
                if w_t >= 0.15:
                    refs.append((w_t, h_ent))
            # On returning to the initial camera, reproduce its spatial-only result.
            if cache.center is not None and pose == cache.center.pose:
                refs.clear()
            # Freeze reference selection during a stationary hold in a static PLY.
            if pose == cache.held_pose:
                refs = cache.held_refs
            else:
                cache.held_pose, cache.held_refs = pose, tuple(refs)
            for _wt, ref in refs:
                rem_need = need_rep & (~reproj_ok)
                if not bool(rem_need.any()):
                    break
                rc, rok = _reproject_from_ref(pose, curr_z_est, est_ext_lin, rem_need, width, height, horizontal_fov, ref)
                reproj_col = torch.where(rok.unsqueeze(-1), rc, reproj_col)
                reproj_ok = reproj_ok | rok

        # Final compositing in linear premultiplied space:
        # 1) Hole pixels accepted by P3 reprojection
        hole_rep = hole_bin & reproj_ok
        out_lin = torch.where(hole_rep.unsqueeze(-1), reproj_col, out_lin)
        src_map[hole_rep] = SRC_REPROJECTED

        # 2) Remaining holes filled by P2 estimate (within finite max distance!)
        hole_est = hole_bin & (~reproj_ok) & filled & (dist_map <= eff_max_dist)
        out_lin = torch.where(hole_est.unsqueeze(-1), est_lin, out_lin)
        src_map[hole_est] = SRC_ESTIMATED

        # 3) Holes beyond finite max distance or lacking donor evidence remain UNREPAIRED (preserved P0!)
        hole_unrep = hole_bin & (~hole_rep) & (~hole_est)
        src_map[hole_unrep] = SRC_UNREPAIRED

        # 4) Semi-transparent fringe pixels: composite premultiplied FG over P3 or P2 background estimate!
        semi_rep = semi_bin & reproj_ok
        semi_est = semi_bin & (~reproj_ok) & filled
        out_lin = torch.where(semi_rep.unsqueeze(-1), (blk_pre_lin + (1.0 - alpha).unsqueeze(-1) * reproj_col).clamp(0.0, 1.0), out_lin)
        out_lin = torch.where(semi_est.unsqueeze(-1), (blk_pre_lin + (1.0 - alpha).unsqueeze(-1) * est_lin).clamp(0.0, 1.0), out_lin)
        src_map[semi_rep] = SRC_REPROJECTED
        src_map[semi_est] = SRC_ESTIMATED

        src_map[semi_bin & ~(semi_rep | semi_est)] = SRC_UNREPAIRED

        # Push ONLY strictly reliable ORIGINAL pixels into P3 history cache (NEVER guessed colors!)
        if method == "P3" and cache is not None and z_near is not None:
            orig_reliable_for_cache = (alpha >= 0.90) & (src_map == SRC_ORIGINAL) & (~cls["covered_stretch"]) & torch.isfinite(z_near) & (z_near > 0.05)
            cache.push_original(HistoryEntry(
                frame_idx=frame_idx, pose=pose, width=width, height=height, horizontal_fov=horizontal_fov,
                rgb_lin=p0_lin.detach().clone(), z_near=z_near.detach().clone(),
                reliable_mask=orig_reliable_for_cache.detach().clone(), is_center=is_center_frame,
            ))

    if DEVICE.type == "cuda":
        torch.cuda.synchronize()
    display = linear_to_srgb_t(out_lin).clamp(0,1)
    if method == "P3":
        # Fade only the correction near unsupported pixels. Never extrapolate
        # across the rejection boundary or blur source-image texture.
        reject = (src_map == SRC_UNREPAIRED).float()[None,None]
        distance = torch.zeros_like(reject)
        for _ in range(14):
            distance += 1 - reject
            reject = F.max_pool2d(reject, 3, 1, 1)
        t = distance[0,0] / 14
        fade = t.square() * (3 - 2*t)
        raw = torch.from_numpy(p0_u8.copy()).to(DEVICE).float()/255.
        display = torch.lerp(raw, display, fade[...,None])
    rgb_u8 = (display * 255.0 + 0.5).clamp(0,255).to(torch.uint8).cpu().numpy()
    src_np = src_map.cpu().numpy()
    n_pix = float(src_np.size)
    source_stats = {
        "original_pct": float((src_np == SRC_ORIGINAL).sum() / n_pix * 100.0),
        "reprojected_pct": float((src_np == SRC_REPROJECTED).sum() / n_pix * 100.0),
        "estimated_pct": float((src_np == SRC_ESTIMATED).sum() / n_pix * 100.0),
        "unrepaired_pct": float((src_np == SRC_UNREPAIRED).sum() / n_pix * 100.0),
    }
    return {
        "rgb_u8": rgb_u8,
        "source_map": src_np,
        "defect_map": cls["defect_map"].cpu().numpy(),
        "defect_stats": cls["stats"],
        "source_stats": source_stats,
        "repair_ms": (time.perf_counter() - t_start) * 1000.0,
        "cache_invalidated": cache_inv,
    }


def colorize_source_map(src_map: np.ndarray) -> np.ndarray:
    """RGB legend: 0=ORIGINAL (slate), 1=REPROJECTED (cyan), 2=ESTIMATED (amber), 3=UNREPAIRED (red)."""
    lut = np.array([
        [45, 52, 64],     # 0 ORIGINAL
        [0, 210, 255],    # 1 REPROJECTED
        [255, 190, 40],   # 2 ESTIMATED
        [235, 55, 70],    # 3 UNREPAIRED
    ], dtype=np.uint8)
    return lut[np.clip(src_map, 0, 3)]


def colorize_defect_map(defect_map: np.ndarray) -> np.ndarray:
    """RGB legend: 0=OK (dark), 1=interior hole (magenta), 2=semi-transp (yellow), 3=stretch (orange), 4=outer border (red)."""
    lut = np.array([
        [28, 32, 38],     # 0 OK
        [225, 65, 225],   # 1 near_transparent_hole
        [245, 215, 70],   # 2 semi_transparent_blend
        [255, 125, 30],   # 3 covered_stretch_artifact
        [220, 45, 60],    # 4 outer_boundary_unobserved
    ], dtype=np.uint8)
    return lut[np.clip(defect_map, 0, 4)]
