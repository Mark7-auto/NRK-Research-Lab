"""Probe local same-layer alignment density & registration error improvement across TRAIN frames."""
from __future__ import annotations

import json
import cv2
import numpy as np

from isolation_o import C04N_DIR, IDS, SPLITS, IsolatedSequenceReader, filter_train_candidates


def local_refine_warp(ref_u8: np.ndarray, warped_u8: np.ndarray, bg_mask: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Refine residual parallax/scale drift within the same depth layer using dense grid block matching.

    Only estimates shifts on `bg_mask` patches with sufficient texture, checks symmetry/smoothness,
    and caps shift magnitude at 6.0 px so foreground contours are NEVER pulled.
    """
    h, w = bg_mask.shape
    ref_g = cv2.cvtColor(ref_u8, cv2.COLOR_RGB2GRAY)
    wrp_g = cv2.cvtColor(warped_u8, cv2.COLOR_RGB2GRAY)

    # Sparse good features ONLY inside bg_mask -> dense smooth residual flow via RBF/grid interpolation
    # Combine with coarse 24px grid of LK points inside bg_mask (where wrp_g > 12)
    valid_bg = bg_mask & (wrp_g > 12) & (ref_g > 12)
    ys, xs = np.mgrid[16:h - 16:20, 16:w - 16:20]
    pts = np.column_stack([xs.ravel(), ys.ravel()]).astype(np.float32)
    keep = valid_bg[pts[:, 1].astype(int), pts[:, 0].astype(int)]
    # Add corner features strictly inside valid_bg
    feats = cv2.goodFeaturesToTrack(ref_g, 800, 0.005, 8, mask=valid_bg.astype(np.uint8), blockSize=5)
    if feats is not None and len(feats) > 0:
        pts_all = np.vstack([pts[keep], feats[:, 0]]) if keep.any() else feats[:, 0]
    else:
        pts_all = pts[keep]
    if len(pts_all) < 12:
        mae_before = float(np.abs(warped_u8.astype(np.float32) - ref_u8)[valid_bg].mean()) if valid_bg.any() else 99.0
        return warped_u8, mae_before, mae_before

    p0 = pts_all[:, None, :].astype(np.float32)
    opt = dict(winSize=(19, 19), maxLevel=2)
    p1, ok1, _ = cv2.calcOpticalFlowPyrLK(ref_g, wrp_g, p0, None, **opt)
    p2, ok2, _ = cv2.calcOpticalFlowPyrLK(wrp_g, ref_g, p1, None, **opt)
    fb = np.linalg.norm(p2[:, 0] - p0[:, 0], axis=1)
    disp = p1[:, 0] - p0[:, 0]
    dnorm = np.linalg.norm(disp, axis=1)
    good = (ok1[:, 0] > 0) & (ok2[:, 0] > 0) & (fb < 0.8) & (dnorm <= 6.0)

    mae_before = float(np.median(np.abs(warped_u8.astype(np.float32) - ref_u8)[valid_bg])) if valid_bg.any() else 99.0
    if good.sum() < 10:
        return warped_u8, mae_before, mae_before

    gp = p0[good, 0]
    gd = disp[good]
    gy_c, gx_c = np.mgrid[0:h + 32:32, 0:w + 32:32].astype(np.float32)
    gx_f, gy_f = gx_c.ravel(), gy_c.ravel()
    dx_map = np.zeros_like(gx_f)
    dy_map = np.zeros_like(gy_f)
    sigma2 = 75.0 ** 2
    for i in range(len(gx_f)):
        d2 = (gp[:, 0] - gx_f[i]) ** 2 + (gp[:, 1] - gy_f[i]) ** 2
        w_i = np.exp(-d2 / sigma2)
        ws = w_i.sum()
        if ws > 1e-3:
            dx_map[i] = float((w_i * gd[:, 0]).sum() / ws)
            dy_map[i] = float((w_i * gd[:, 1]).sum() / ws)
    dx_grid = np.clip(dx_map.reshape(gx_c.shape), -5.0, 5.0)
    dy_grid = np.clip(dy_map.reshape(gx_c.shape), -5.0, 5.0)
    dx_full = cv2.resize(dx_grid, (w + 32, h + 32), interpolation=cv2.INTER_CUBIC)[:h, :w]
    dy_full = cv2.resize(dy_grid, (w + 32, h + 32), interpolation=cv2.INTER_CUBIC)[:h, :w]
    mx = (np.arange(w, dtype=np.float32)[None, :] + dx_full).astype(np.float32)
    my = (np.arange(h, dtype=np.float32)[:, None] + dy_full).astype(np.float32)
    refined = cv2.remap(warped_u8, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    valid_ref = valid_bg & (refined.max(2) > 12)
    mae_after = float(np.median(np.abs(refined.astype(np.float32) - ref_u8)[valid_ref])) if valid_ref.any() else 99.0
    if mae_after > mae_before:
        return warped_u8, mae_before, mae_before
    return refined, mae_before, mae_after


if __name__ == "__main__":
    for k in IDS:
        z = np.load(C04N_DIR / "data" / f"z{k}.npy")
        raw = np.load(C04N_DIR / "data" / f"{k}_raw.npz")
        fits_json = json.loads((C04N_DIR / "data" / f"{k}_fits.json").read_text(encoding="utf-8"))
        seq = IsolatedSequenceReader(k)
        m = SPLITS[k]["center"]
        a = seq[m]
        for l_rec in fits_json["layers"]:
            d = l_rec["depth"]
            bg = (np.abs(z / d - 1.0) < 0.18) & ~(z < d * 0.77)
            fits = l_rec["fits"]
            befs, afts = [], []
            for f in fits[:5] + fits[-5:]:
                w = cv2.warpAffine(seq[int(f["frame"])], np.array(f["matrix"]), (576, 768), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
                w = np.clip(w + f["bias"], 0, 255).astype(np.uint8)
                _, b_mae, a_mae = local_refine_warp(a, w, bg)
                befs.append(b_mae)
                afts.append(a_mae)
            print(f"sample={k} d={d:.2f}: sample_fits={len(fits)} mean_bg_mae {np.mean(befs):.2f} -> {np.mean(afts):.2f}")
