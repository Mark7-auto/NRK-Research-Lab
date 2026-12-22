"""Full 3-way (N vs R vs O) & 3-table evaluation for C-04O (ZERO HOLD frame reads!).

Generates:
  - Table 1 (Natural disocclusion on unused TRAIN extreme verification frames, strictly non-HOLD!)
    Split by common_supported / N_only / O_only / neither_supported + full composite (incl. fallback).
  - Table 2 (Artificial masked known background on center frames using AG02E masked_known_bg_rois)
    Runs true end-to-end masked R/O rebuild vs N baseline (zero input leakage).
  - Table 3 (Virtual rendering across all trajectories & poses: N vs R vs O vs base)
    Covers sample 4 adaptive (-4..+6, 65f), 6 (±6, 65f), 8 (±8 stress, 65f), plus 14 (49f), 17 (9f), 10 (9f).
    Reports door seam continuity, offset, bidirectional bleed, local sharpness, fixed 3D-point flicker + drift,
    spot checks (face, black sweater, hair, collar), round-trip, dark & zero-weight pixel identity.
  - Synchronized M/N/R/O videos, zoom crops, source/refused transition maps, and failure evidence figures.
"""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from build_ro import fit_dense_train_frames, recover_real_donors_layer, structural_bridge_o
from eval_metrics_o import door_frame_line_metrics, score_mask_bundle, sharpness_metrics
from isolation_o import (
    AG02E_CONFIG_PATH,
    C04I_DIR,
    C04J_DIR,
    C04L_DIR,
    C04N_DIR,
    C04O_DIR,
    FFMPEG_PATH,
    IDS,
    SPLITS,
    IsolatedSequenceReader,
    assert_train_only,
)

sys.path.insert(0, str(C04J_DIR))
import baseline as j_baseline  # noqa: E402
from baseline import F, PlyDepthAnisoProxy, box, byte, camera_basis_t, rgb, smooth, tensor, torch  # noqa: E402

CFG = json.loads(AG02E_CONFIG_PATH.read_text(encoding="utf-8"))
RULES = CFG["material_and_error_rules"]
GATE = CFG["holdout_align_gate"]


def _safe_read(tag: str):
    root = C04I_DIR if "orbit" in tag else C04J_DIR
    return tuple(
        np.array(Image.open(root / f / f"{tag}__{s}.png").convert("RGB"))
        for f, s in [("renders", "p0"), ("masks", "blk"), ("masks", "mag")]
    )


j_baseline.read = _safe_read
INFO = json.loads((C04I_DIR / "data" / "poses.json").read_text(encoding="utf-8"))["captures"]

_CJK_FONT = None
for _fp in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
    if Path(_fp).exists():
        _CJK_FONT = ImageFont.truetype(_fp, 16)
        break


def strip(images, labels):
    h, w = images[0].shape[:2]
    bar = 32
    gap = 6
    canvas = Image.new("RGB", (w * len(images) + gap * (len(images) - 1), h + bar), (18, 22, 26))
    draw = ImageDraw.Draw(canvas)
    for i, (im, txt) in enumerate(zip(images, labels)):
        x = i * (w + gap)
        canvas.paste(Image.fromarray(im), (x, bar))
        draw.text((x + 8, 6), str(txt), fill=(240, 242, 246), font=_CJK_FONT)
    return np.array(canvas)


def enc(out_path: Path, w: int, h: int, fps: int = 16):
    return subprocess.Popen(
        [
            str(FFMPEG_PATH), "-v", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-crf", "14",
            str(out_path),
        ],
        stdin=subprocess.PIPE,
    )


class FixedProjector:
    def __init__(self, k: str):
        self.k = str(k)
        j_baseline.SAMPLES[self.k] = {"ply": C04I_DIR / "models" / f"I{self.k}.ply"}
        self._draw = j_baseline.make(self.k)
        self._proxy = PlyDepthAnisoProxy(self.k)
        self.center = tensor(np.load(C04N_DIR / "data" / f"z{self.k}.npy"))
        self.y, self.x = torch.meshgrid(
            torch.arange(768, device=self.center.device),
            torch.arange(576, device=self.center.device),
            indexing="ij",
        )
        self._cache: dict[str, tuple[np.ndarray, torch.Tensor]] = {}

    def get_base_z(self, row: dict):
        tag = row["tag"]
        if tag not in self._cache:
            a = self._draw(row)[1]
            z = tensor(self._proxy.render_maps(row["pose"], 576, 768, False)["z_near"])
            self._cache[tag] = (a, z)
        return self._cache[tag]

    def load(self, npz_path: Path):
        data = np.load(npz_path)
        colors = rgb(data["color"])
        wt = tensor(data["wt"])
        depths = tensor(data["depth"])[:, None, None]
        types = tensor(data["types"]).float()
        layers = torch.cat(
            [colors * wt[..., None], wt[..., None], (self.center[None] / depths)[..., None], types[..., None]],
            dim=3,
        ).permute(0, 3, 1, 2)
        return {"layers": layers, "depths": depths}

    def render(self, row: dict, atlas: dict):
        a, z = self.get_base_z(row)
        p = row["pose"]
        pos, r, u, f = camera_basis_t(p)
        focal = 384.0 / np.tan(np.radians(p["fov"] / 2.0))
        ray = f + ((self.x - 287.5) / focal)[..., None] * r - ((self.y - 383.5) / focal)[..., None] * u
        depths = atlas["depths"]
        dist = (depths - pos[2]) / ray[..., 2]
        sx = 287.5 - focal * (pos[0] + dist * ray[..., 0]) / depths
        sy = 383.5 - focal * (pos[1] + dist * ray[..., 1]) / depths
        grid = torch.stack([(sx + 0.5) / 288.0 - 1.0, (sy + 0.5) / 384.0 - 1.0], 3)
        hits = F.grid_sample(atlas["layers"], grid, align_corners=False).permute(0, 2, 3, 1)

        base = rgb(a)
        out = base.clone()
        dark = base.amax(2) < 0.20
        alpha = torch.zeros_like(z)
        src_type = torch.zeros_like(z)
        for i in range(len(depths)):
            col = hits[i, :, :, :3] / hits[i, :, :, 3:4].clamp_min(0.001)
            zfg = hits[i, :, :, 4] * depths[i]
            near = (z > 0.05) & (z < torch.maximum(zfg * 1.12, dist[i] * 0.74))
            guard = box(near.float(), 2)
            visible = (guard < 0.48) & ~dark & ~near
            motion = (self.x - sx[i]).abs() + (self.y - sy[i]).abs()
            w = hits[i, :, :, 3] * visible * smooth((0.48 - guard) / 0.38) * smooth(motion / 9.0)
            out = torch.lerp(out, col, w[..., None])
            take = w > alpha
            src_type = torch.where(take, hits[i, :, :, 5].round(), src_type)
            alpha = torch.maximum(alpha, w)

        b = byte(out)
        dark_np = dark.cpu().numpy()
        alpha_np = alpha.cpu().numpy()
        frozen = dark_np | (alpha_np == 0.0)
        assert np.array_equal(b[frozen], a[frozen]), "Dark or zero-weight pixel identity violated!"
        return a, b, alpha_np, src_type.cpu().numpy().astype(np.uint8)


def get_groups(k: str):
    if k == "4":
        adaptive = json.loads((C04J_DIR / "data" / "adaptive.json").read_text(encoding="utf-8"))["captures"]
        poses = json.loads((C04J_DIR / "data" / "poses.json").read_text(encoding="utf-8"))["captures"]
        return [("adaptive", adaptive[0:65]), ("6", poses[0:65]), ("8", poses[65:130])]
    return [(k, [r for r in INFO if r["kind"] == "orbit" and r["group"] == k])]


def _align_eval_frame_ag02e_gate(center_u8: np.ndarray, eval_u8: np.ndarray, roi_xyxy, exclude_rois):
    """Align a held-out TRAIN verification frame to center using exact AG02E holdout_align_gate thresholds."""
    h, w = center_u8.shape[:2]
    x0, y0, x1, y1 = roi_xyxy
    excl = np.zeros((h, w), dtype=bool)
    for rx0, ry0, rx1, ry1 in exclude_rois:
        excl[max(0, ry0 - 6) : min(h, ry1 + 6), max(0, rx0 - 6) : min(w, rx1 + 6)] = True
    static_bg = ~excl

    g_eval = cv2.cvtColor(eval_u8, cv2.COLOR_RGB2GRAY)
    g_cen = cv2.cvtColor(center_u8, cv2.COLOR_RGB2GRAY)
    pts = cv2.goodFeaturesToTrack(g_eval, 2000, 0.004, 7, mask=static_bg.astype(np.uint8), blockSize=5)
    if pts is None or len(pts) < int(GATE["min_features_outside_roi"]):
        return False, "few_features", None

    opt = dict(winSize=(21, 21), maxLevel=4)
    p1, ok1, _ = cv2.calcOpticalFlowPyrLK(g_eval, g_cen, pts, None, **opt)
    p0b, ok2, _ = cv2.calcOpticalFlowPyrLK(g_cen, g_eval, p1, None, **opt)
    fb = np.linalg.norm(p0b[:, 0] - pts[:, 0], axis=1)
    good = (ok1[:, 0] > 0) & (ok2[:, 0] > 0) & (fb < float(GATE["lk_fb_max_px"]))
    if int(good.sum()) < int(GATE["min_inliers"]):
        return False, "few_lk_tracks", None

    p_src = pts[good, 0]
    p_dst = p1[good, 0]
    mat, inl = cv2.estimateAffinePartial2D(
        p_src, p_dst, method=cv2.RANSAC, ransacReprojThreshold=float(GATE["ransac_reproj_thresh_px"]), maxIters=2000
    )
    if mat is None:
        return False, "ransac_none", None
    in_mask = inl[:, 0] > 0
    if int(in_mask.sum()) < int(GATE["min_inliers"]) or float(in_mask.mean()) < float(GATE["min_inlier_ratio"]):
        return False, "low_inliers", None
    in_pts = p_dst[in_mask]
    if float(np.ptp(in_pts, axis=0).min()) < float(GATE["min_spread_px"]):
        return False, "low_spread", None

    # Check reprojection & nearest inlier distance to ROI
    pred_dst = (mat[:, :2] @ p_src[in_mask].T + mat[:, 2:3]).T
    reproj_med = float(np.median(np.linalg.norm(pred_dst - p_dst[in_mask], axis=1)))
    if reproj_med > float(GATE["max_reproj_med_px"]):
        return False, f"high_reproj({reproj_med:.2f})", None

    rc_x, rc_y = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    nearest_d = float(np.min(np.hypot(in_pts[:, 0] - rc_x, in_pts[:, 1] - rc_y)))
    if nearest_d > float(GATE["max_roi_nearest_inlier_px"]):
        return False, f"weak_spatial_support({nearest_d:.1f}px)", None

    warped = cv2.warpAffine(eval_u8, mat, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    cov_static = static_bg & (warped.max(2) > 5)
    mad = float(np.abs(warped[cov_static].astype(np.float32) - center_u8[cov_static].astype(np.float32)).mean())
    if mad > float(GATE["max_static_bg_mad"]):
        return False, f"high_static_bg_mad({mad:.2f})", None

    return True, "ok", warped


def run_table1_natural_train(eval_read_log: dict[str, set[int]]) -> tuple[list[dict], dict]:
    """Table 1: Natural disocclusion on unused extreme TRAIN frames (NEVER touches HOLD or GAP!)."""
    # Select odd-indexed extreme TRAIN frames completely disjoint from build_ro's even-step TRAIN inputs!
    unused_train_eval = {
        "4": [9, 11, 13, 15, 73, 75, 77, 79],   # Note: 73,75,77,79 were never in N or O build inputs!
        "14": [9, 11, 63, 65, 67],
        "17": [9, 11, 61, 63, 65],
        "10": [9, 11, 71, 73, 75],
    }
    build_log = json.loads((C04O_DIR / "logs" / "build_ro_log.json").read_text(encoding="utf-8"))
    rows_out = []
    details = {}

    for k in IDS:
        # Assert none of these unused TRAIN verification frames were in build's train_indices_used or HOLD/GAP!
        assert_train_only(k, unused_train_eval[k], f"table1_unused_train[{k}]")
        used_in_build = set(build_log[k]["train_indices_used"])
        # Filter strictly to frames NOT in build_ro's train_indices_used
        eval_ix = [f for f in unused_train_eval[k] if f not in used_in_build]
        seq = IsolatedSequenceReader(k)
        c_idx = SPLITS[k]["center"]
        center_im = seq[c_idx]
        eval_read_log[k].add(c_idx)
        eval_imgs = {f: seq[f] for f in eval_ix}
        eval_read_log[k].update(eval_ix)

        z = np.load(C04N_DIR / "data" / f"z{k}.npy")
        n_np = np.load(C04N_DIR / "data" / f"{k}_N.npz")
        r_np = np.load(C04O_DIR / "data" / f"{k}_R.npz")
        o_np = np.load(C04O_DIR / "data" / f"{k}_O.npz")

        roi_cfg = CFG["rois"][k]
        excl = list(roi_cfg["fg_protect_rois"].values()) + [r["xyxy"] for r in roi_cfg["natural_rois"].values()]

        for roi_name, rspec in roi_cfg["natural_rois"].items():
            x0, y0, x1, y1 = rspec["xyxy"]
            roi_box = np.zeros((768, 576), dtype=bool)
            roi_box[y0:y1, x0:x1] = True

            # Find matching depth layer (first layer >= target_layer_min_z or layer 0)
            li = 0
            for idx_l, dv in enumerate(o_np["depth"]):
                if float(dv) >= float(rspec["target_layer_min_z"]) * 0.8:
                    li = idx_l
                    break

            def atlas_composite(np_d):
                comp = center_im.copy()
                w = np_d["wt"][li] > float(RULES["eval_wt_threshold"])
                comp[w] = np_d["color"][li][w]
                return comp, w

            n_comp, n_sup = atlas_composite(n_np)
            r_comp, r_sup = atlas_composite(r_np)
            o_comp, o_sup = atlas_composite(o_np)

            # Restrict to occluded background inside ROI where target_layer depth is behind center FG
            min_z = float(rspec["target_layer_min_z"])
            fg_mask = roi_box & (z < min_z * 0.85)

            evaluable_cnt = 0
            reject_reasons = {}
            per_frame_recs = []
            for fid in eval_ix:
                ok, reason, warped_gt = _align_eval_frame_ag02e_gate(center_im, eval_imgs[fid], rspec["xyxy"], excl)
                if not ok:
                    reject_reasons[reason] = reject_reasons.get(reason, 0) + 1
                    continue
                evaluable_cnt += 1
                # Natural disocclusion denominator: aligned GT pixel differs from center FG (>18) & valid non-black warped pixel
                valid_gt = (warped_gt.max(2) > 10) & (np.abs(warped_gt.astype(np.float32) - center_im.astype(np.float32)).mean(2) > float(RULES["nat_disocc_bg_vs_center_diff_min"]))
                denom = fg_mask & valid_gt
                # Subsets: common, N_only, O_only, neither, full_roi
                common_m = denom & n_sup & o_sup
                n_only_m = denom & n_sup & ~o_sup
                o_only_m = denom & ~n_sup & o_sup
                neither_m = denom & ~n_sup & ~o_sup
                per_frame_recs.append({
                    "frame": fid,
                    "denom_px": int(denom.sum()),
                    "N_full": score_mask_bundle(n_comp, warped_gt, denom, RULES),
                    "R_full": score_mask_bundle(r_comp, warped_gt, denom, RULES),
                    "O_full": score_mask_bundle(o_comp, warped_gt, denom, RULES),
                    "N_common": score_mask_bundle(n_comp, warped_gt, common_m, RULES),
                    "O_common": score_mask_bundle(o_comp, warped_gt, common_m, RULES),
                    "N_only": score_mask_bundle(n_comp, warped_gt, n_only_m, RULES),
                    "O_only_on_Oonly": score_mask_bundle(o_comp, warped_gt, o_only_m, RULES),
                    "N_on_Oonly_fallback": score_mask_bundle(n_comp, warped_gt, o_only_m, RULES),
                    "neither_px": int(neither_m.sum()),
                })

            def agg_metric(key_path):
                vals = []
                a, b = key_path
                for rec in per_frame_recs:
                    v = rec[a][b]
                    if isinstance(v, (int, float)):
                        vals.append(float(v))
                return round(float(np.median(vals)), 2) if vals else "NA"

            row = {
                "table": "natural_train_unused",
                "sample": k,
                "roi": roi_name,
                "total_eval_frames": len(eval_ix),
                "evaluable_frames": evaluable_cnt,
                "reject_rate_pct": round(100.0 * (len(eval_ix) - evaluable_cnt) / max(1, len(eval_ix)), 1),
                "reject_reasons": json.dumps(reject_reasons, ensure_ascii=False),
                "denom_med_px": int(np.median([r["denom_px"] for r in per_frame_recs])) if per_frame_recs else 0,
                "N_sup_in_fg_px": int((n_sup & fg_mask).sum()),
                "R_sup_in_fg_px": int((r_sup & fg_mask).sum()),
                "O_sup_in_fg_px": int((o_sup & fg_mask).sum()),
                "N_full_mae": agg_metric(("N_full", "mae")),
                "R_full_mae": agg_metric(("R_full", "mae")),
                "O_full_mae": agg_metric(("O_full", "mae")),
                "N_common_mae": agg_metric(("N_common", "mae")),
                "O_common_mae": agg_metric(("O_common", "mae")),
                "O_only_mae": agg_metric(("O_only_on_Oonly", "mae")),
                "N_fallback_on_Oonly_mae": agg_metric(("N_on_Oonly_fallback", "mae")),
                "N_full_bleed_pct": agg_metric(("N_full", "bleed_pct")),
                "O_full_bleed_pct": agg_metric(("O_full", "bleed_pct")),
            }
            rows_out.append(row)
            details[f"{k}/{roi_name}"] = {"summary": row, "per_frame": per_frame_recs}
    return rows_out, details


def run_table2_masked_known_bg(eval_read_log: dict[str, set[int]]) -> tuple[list[dict], dict]:
    """Table 2: True end-to-end masked known background evaluation on AG02E masked_known_bg_rois."""
    rows_out = []
    details = {}
    for k in IDS:
        seq = IsolatedSequenceReader(k)
        c_idx = SPLITS[k]["center"]
        center_gt = seq[c_idx].copy()
        eval_read_log[k].add(c_idx)
        z = np.load(C04N_DIR / "data" / f"z{k}.npy")
        n_np = np.load(C04N_DIR / "data" / f"{k}_N.npz")
        fits_meta = json.loads((C04N_DIR / "data" / f"{k}_fits.json").read_text(encoding="utf-8"))

        for roi_name, rspec in CFG["rois"][k]["masked_known_bg_rois"].items():
            x0, y0, x1, y1 = rspec["xyxy"]
            roi_m = np.zeros((768, 576), dtype=bool)
            roi_m[y0:y1, x0:x1] = True
            # True known background on center layer: pixels inside ROI within z_range
            z_lo, z_hi = rspec["z_range"]
            gt_mask = roi_m & (z >= z_lo) & (z <= z_hi)

            # Build true masked-input R & O (center frame masked to 0 inside ROI, z forced to fake near FG so R/O must recover from TRAIN donors!)
            a_masked = center_gt.copy()
            a_masked[roi_m] = 0
            z_masked = z.copy()
            d = float(n_np["depth"][0])
            z_masked[roi_m] = d * 0.50  # Simulate occlusion at center frame!

            # Run isolated fit & R/O recovery strictly on masked center (zero leakage!)
            layer_mask = np.abs(z_masked / d - 1.0) < 0.18
            center_bg = layer_mask & ~(z_masked < d * 0.77)
            support = cv2.erode(layer_mask.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0

            # N baseline inside masked ROI has wt=0 (unobserved in N unless N extrapolated; replicate zero-seed neighbor-only N!)
            empty_col = a_masked.copy()
            empty_wt = np.zeros_like(z_masked, dtype=np.float32)
            empty_typ = np.zeros_like(z_masked, dtype=np.uint8)
            # Populate outside-ROI with N's existing types/color as neighbor anchors (excluding masked gt_mask!)
            ext_ok = (~roi_m) & (n_np["wt"][0] > 0.25)
            empty_col[ext_ok] = n_np["color"][0][ext_ok]
            empty_wt[ext_ok] = n_np["wt"][0][ext_ok]
            empty_typ[ext_ok] = n_np["types"][0][ext_ok]

            fits_l = next((q["fits"] for q in fits_meta["layers"] if abs(q["depth"] - d) < 1e-4), [])
            aligned_frames, allowed_ix, _ = fit_dense_train_frames(a_masked, seq, k, support, fits_l)
            eval_read_log[k].update(allowed_ix)

            r_res = recover_real_donors_layer(a_masked, z_masked, d, empty_col, empty_wt, empty_typ, aligned_frames, center_bg, support, c_idx)
            o_res = structural_bridge_o(a_masked, z_masked, d, r_res, center_bg)

            # For N baseline comparison on masked ROI: use N-style barrier-blocked short neighbor fallback (same as N's small gap fill <= 6px from outside)
            n_pred = a_masked.copy()
            n_sup_m = np.zeros_like(gt_mask)  # In N without masked GT pixels, small gap fills <= 6px edge only
            # Specifically measure what N baseline had from N's small gap fill outside ROI:
            if (empty_typ == 1).any():
                dist_n, n_idx = cv2.distanceTransformWithLabels((~(empty_typ == 1)).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
                # Use scipy edt for exact nearest color fallback <= 6 px (matching N's 6px max tiny gap)
                from scipy import ndimage as ndi
                d_edt, i_edt = ndi.distance_transform_edt(~(empty_typ == 1), return_indices=True)
                fill_n = gt_mask & (d_edt <= 6.0)
                n_pred[fill_n] = empty_col[tuple(i_edt)][fill_n]
                n_sup_m[fill_n] = True

            r_pred = a_masked.copy()
            r_sup_m = gt_mask & (r_res["wt"] > 0.25)
            r_pred[r_sup_m] = r_res["color"][r_sup_m]

            o_pred = a_masked.copy()
            o_sup_m = gt_mask & (o_res["wt"] > 0.25)
            o_pred[o_sup_m] = o_res["color"][o_sup_m]

            common_m = gt_mask & n_sup_m & o_sup_m
            o_only_m = gt_mask & ~n_sup_m & o_sup_m
            n_only_m = gt_mask & n_sup_m & ~o_sup_m
            neither_m = gt_mask & ~n_sup_m & ~o_sup_m

            rec = {
                "table": "masked_known_bg_train",
                "sample": k,
                "roi": roi_name,
                "denom_px": int(gt_mask.sum()),
                "N_sup_px": int(n_sup_m.sum()),
                "R_sup_px": int(r_sup_m.sum()),
                "O_sup_px": int(o_sup_m.sum()),
                "O_refused_pct": round(100.0 * (1.0 - o_sup_m.sum() / max(1, int(gt_mask.sum()))), 2),
                "common_px": int(common_m.sum()),
                "N_only_px": int(n_only_m.sum()),
                "O_only_px": int(o_only_m.sum()),
                "neither_px": int(neither_m.sum()),
                "N_sup_metrics": score_mask_bundle(n_pred, center_gt, n_sup_m, RULES),
                "R_sup_metrics": score_mask_bundle(r_pred, center_gt, r_sup_m, RULES),
                "O_sup_metrics": score_mask_bundle(o_pred, center_gt, o_sup_m, RULES),
                "N_common": score_mask_bundle(n_pred, center_gt, common_m, RULES),
                "O_common": score_mask_bundle(o_pred, center_gt, common_m, RULES),
                "O_only": score_mask_bundle(o_pred, center_gt, o_only_m, RULES),
                "O_full_incl_fallback": score_mask_bundle(o_pred, center_gt, gt_mask, RULES),
            }
            rows_out.append({
                "table": rec["table"],
                "sample": k,
                "roi": roi_name,
                "denom_px": rec["denom_px"],
                "N_sup_px": rec["N_sup_px"],
                "R_sup_px": rec["R_sup_px"],
                "O_sup_px": rec["O_sup_px"],
                "O_refused_pct": rec["O_refused_pct"],
                "N_sup_mae": rec["N_sup_metrics"]["mae"],
                "R_sup_mae": rec["R_sup_metrics"]["mae"],
                "O_sup_mae": rec["O_sup_metrics"]["mae"],
                "O_only_mae": rec["O_only"]["mae"],
                "O_sup_psnr": rec["O_sup_metrics"]["psnr_db"],
                "O_sup_bleed_pct": rec["O_sup_metrics"]["bleed_pct"],
                "O_sup_lap_var": rec["O_sup_metrics"]["lap_var"],
                "O_full_incl_fallback_mae": rec["O_full_incl_fallback"]["mae"],
            })
            details[f"{k}/{roi_name}"] = rec

            # Save masked recovery figure for key sample 4 wood_frame & wall_upper
            if k == "4" and roi_name in ("mask_wood_frame_vis", "mask_wall_upper"):
                pad = 24
                yc0, yc1 = max(0, y0 - pad), min(768, y1 + pad)
                xc0, xc1 = max(0, x0 - pad), min(576, x1 + pad)
                def zc(im): return cv2.resize(im[yc0:yc1, xc0:xc1], (0, 0), fx=2, fy=2, interpolation=cv2.INTER_NEAREST)
                src_v = (center_gt.astype(np.float32) * 0.4).astype(np.uint8)
                src_v[gt_mask & (o_res["types"] == 1)] = (30, 225, 130)
                src_v[gt_mask & (o_res["types"] == 2)] = (245, 190, 40)
                src_v[neither_m] = (225, 65, 65)
                vis = strip(
                    [zc(a_masked), zc(center_gt), zc(n_pred), zc(r_pred), zc(o_pred), zc(src_v)],
                    ["遮挡输入", "中心真值", "N 局部推断", "R 仅增实拍", "O 实拍+延续", "来源(绿实黄推红拒)"],
                )
                Image.fromarray(vis).save(C04O_DIR / "figures" / f"table2_{k}_{roi_name}.png")
    return rows_out, details


def compute_temporal_flicker_and_drift(
    track_n: list[np.ndarray],
    track_r: list[np.ndarray],
    track_o: list[np.ndarray],
    track_wn: list[np.ndarray],
    track_wo: list[np.ndarray],
    adaptive_rows: list[dict],
):
    """Fixed 3D-point color flicker (RGB std) + spatial sliding/drift check (LK vs 3D projection)."""
    atlas_l = np.load(C04L_DIR / "data" / "atlas.npz")
    z_l = np.load(C04J_DIR / "data" / "z.npy")
    valid = (z_l > 0) & (z_l < 2.35) & (atlas_l["source"] == 2)
    y, x = np.nonzero(valid)
    f0 = 384.0 / np.tan(np.radians(59.96 / 2.0))
    X = np.column_stack([(287.5 - x) / f0, (383.5 - y) / f0, np.ones(len(y))]) * 5.85

    tracks = []
    cov_n_frames, cov_o_frames = [], []
    for idx, r in enumerate(adaptive_rows[4:17]):
        pos, right, up, front = [v.cpu().numpy() for v in camera_basis_t(r["pose"])]
        p = X - pos
        u = (287.5 + f0 * (p @ right) / (p @ front)).astype(np.float32)[:, None]
        v = (383.5 - f0 * (p @ up) / (p @ front)).astype(np.float32)[:, None]
        sn = cv2.remap(track_n[idx], u, v, cv2.INTER_LINEAR)[:, 0]
        sr = cv2.remap(track_r[idx], u, v, cv2.INTER_LINEAR)[:, 0]
        so = cv2.remap(track_o[idx], u, v, cv2.INTER_LINEAR)[:, 0]
        tracks.append(np.stack([sn, sr, so], axis=1).astype(np.float32))
        cov_n_frames.append(cv2.remap(track_wn[idx], u, v, cv2.INTER_LINEAR)[:, 0] > 0.5)
        cov_o_frames.append(cv2.remap(track_wo[idx], u, v, cv2.INTER_LINEAR)[:, 0] > 0.5)

    t = np.stack(tracks)  # (T, P, 3, 3)
    cov_n_stack = np.stack(cov_n_frames)
    cov_o_stack = np.stack(cov_o_frames)
    std_all = np.std(t, axis=0).mean(-1)  # (P, 3) -> cols: N, R, O

    both_6 = (cov_n_stack & cov_o_stack).sum(0) >= 6
    o_only_6 = ((~cov_n_stack) & cov_o_stack).sum(0) >= 6
    o_cov_6 = cov_o_stack.sum(0) >= 6

    # Analytical spatial drift test on frame 10 -> 16 rendered frames via LK on common covered points:
    r16 = adaptive_rows[16]
    pos16, right16, up16, front16 = [v.cpu().numpy() for v in camera_basis_t(r16["pose"])]
    p16 = X[both_6] - pos16
    u16 = (287.5 + f0 * (p16 @ right16) / (p16 @ front16)).astype(np.float32)
    v16 = (383.5 - f0 * (p16 @ up16) / (p16 @ front16)).astype(np.float32)

    pos10, right10, up10, front10 = [v.cpu().numpy() for v in camera_basis_t(adaptive_rows[10]["pose"])]
    p10 = X[both_6] - pos10
    u10 = (287.5 + f0 * (p10 @ right10) / (p10 @ front10)).astype(np.float32)
    v10 = (383.5 - f0 * (p10 @ up10) / (p10 @ front10)).astype(np.float32)
    pts10 = np.column_stack([u10, v10])[:, None, :]
    pts16_expected = np.column_stack([u16, v16])

    def lk_drift(img_a, img_b):
        if len(pts10) < 20:
            return "NA", "NA"
        ga = cv2.cvtColor(img_a, cv2.COLOR_RGB2GRAY)
        gb = cv2.cvtColor(img_b, cv2.COLOR_RGB2GRAY)
        p_out, ok, _ = cv2.calcOpticalFlowPyrLK(ga, gb, pts10, pts16_expected[:, None, :].copy(), winSize=(15, 15), maxLevel=2, flags=cv2.OPTFLOW_USE_INITIAL_FLOW)
        valid_lk = ok[:, 0] > 0
        if not valid_lk.any():
            return "NA", "NA"
        err = np.linalg.norm(p_out[valid_lk, 0] - pts16_expected[valid_lk], axis=1)
        return round(float(np.median(err)), 3), round(float(np.percentile(err, 90)), 3)

    drift_n_med, drift_n_p90 = lk_drift(track_n[6], track_n[12])
    drift_o_med, drift_o_p90 = lk_drift(track_o[6], track_o[12])

    return {
        "total_points": int(len(X)),
        "both_covered_ge6_points": int(both_6.sum()),
        "o_only_ge6_points": int(o_only_6.sum()),
        "o_covered_ge6_points": int(o_cov_6.sum()),
        "all_mean_std_N_R_O": [round(float(std_all[:, i].mean()), 4) for i in range(3)],
        "both_mean_std_N_R_O": [round(float(std_all[both_6, i].mean()), 4) for i in range(3)] if both_6.any() else "NA",
        "both_p90_std_N_R_O": [round(float(np.percentile(std_all[both_6, i], 90)), 4) for i in range(3)] if both_6.any() else "NA",
        "o_only_mean_std_N_R_O": [round(float(std_all[o_only_6, i].mean()), 4) for i in range(3)] if o_only_6.any() else "NA",
        "drift_10to16_N_med_p90_px": [drift_n_med, drift_n_p90],
        "drift_10to16_O_med_p90_px": [drift_o_med, drift_o_p90],
    }


def _spot_checks(a: np.ndarray, b: np.ndarray) -> dict:
    rois = {
        "face": (slice(105, 195), slice(305, 370)),
        "black_sweater": (slice(240, 390), slice(270, 360)),
        "hair_right": (slice(84, 139), slice(362, 393)),
        "hair_left": (slice(80, 145), slice(255, 295)),
        "white_collar": (slice(165, 235), slice(300, 365)),
        "shoulder_door_gap": (slice(175, 285), slice(425, 495)),
        "door_upper_lintel": (slice(85, 140), slice(415, 495)),
    }
    diff = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(2)
    out = {}
    for name, (ys, xs) in rois.items():
        d = diff[ys, xs]
        out[name] = {"changed_gt5_px": int((d > 5).sum()), "mean_diff": round(float(d.mean()), 3), "max_diff": int(d.max())}
    return out


def run_table3_virtual_and_videos() -> tuple[list[dict], dict]:
    """Table 3: Full virtual rendering benchmark (N vs R vs O vs base) + synchronized videos & local crops."""
    ref16 = np.load(C04L_DIR / "data" / "adaptive_16.npz")["new"]
    table3_rows = []
    full_report = {}

    for k in IDS:
        proj = FixedProjector(k)
        an = proj.load(C04N_DIR / "data" / f"{k}_N.npz")
        ar = proj.load(C04O_DIR / "data" / f"{k}_R.npz")
        ao = proj.load(C04O_DIR / "data" / f"{k}_O.npz")
        n_meta = np.load(C04N_DIR / "data" / f"{k}_N.npz")
        o_meta = np.load(C04O_DIR / "data" / f"{k}_O.npz")

        csv_rows = []
        s_rep = {"sample": k, "name": SPLITS[k]["name"], "groups": {}}

        for name, group in get_groups(k):
            do_video = (k == "4" and name in ("adaptive", "8")) or (k == "14")
            if do_video:
                vid_no = enc(C04O_DIR / "videos" / f"{k}_{name}_N_vs_O.mp4", 1158, 800)
                vid_4 = enc(C04O_DIR / "videos" / f"{k}_{name}_base_N_R_O.mp4", 2322, 800) if name == "adaptive" else None

            first_a = first_n = first_r = first_o = None
            track_n, track_r, track_o, track_wn, track_wo = [], [], [], [], []
            g_stats = []
            roundtrip = {}

            for j, row in enumerate(group):
                a, bn, wn, tn = proj.render(row, an)
                _, br, wr, tr = proj.render(row, ar)
                _, bo, wo, to = proj.render(row, ao)

                if j == 0:
                    first_a, first_n, first_r, first_o = a, bn, br, bo
                if j in (0, len(group) // 2, len(group) - 1):
                    assert not wn.any() and not wr.any() and not wo.any()
                    assert np.array_equal(a, bn) and np.array_equal(a, br) and np.array_equal(a, bo)
                    roundtrip[str(j)] = {
                        "N": round(float(np.abs(first_n.astype(np.float32) - bn).mean()), 5),
                        "R": round(float(np.abs(first_r.astype(np.float32) - br).mean()), 5),
                        "O": round(float(np.abs(first_o.astype(np.float32) - bo).mean()), 5),
                    }
                dark = a.max(2) < 51
                assert np.array_equal(bn[dark], a[dark]) and np.array_equal(br[dark], a[dark]) and np.array_equal(bo[dark], a[dark])

                if k == "4" and name == "adaptive" and 4 <= j <= 16:
                    track_n.append(bn)
                    track_r.append(br)
                    track_o.append(bo)
                    track_wn.append(wn.copy())
                    track_wo.append(wo.copy())

                refused_n_at_pose = (wn <= 0.25) & (wo > 0.25)  # pixels where N fell back / missed, O succeeded
                n_ref_mask_pose = (wn <= 0.25)
                rec_real_pose = int((n_ref_mask_pose & (wo > 0.25) & (to == 1)).sum())
                rec_infer_pose = int((n_ref_mask_pose & (wo > 0.25) & (to == 2)).sum())

                rec = {
                    "sample": k,
                    "group": name,
                    "frame_idx": j,
                    "n_wt_gt25": int((wn > 0.25).sum()),
                    "r_wt_gt25": int((wr > 0.25).sum()),
                    "o_wt_gt25": int((wo > 0.25).sum()),
                    "o_real_t1_px": int(((wo > 0.25) & (to == 1)).sum()),
                    "o_infer_t2_px": int(((wo > 0.25) & (to == 2)).sum()),
                    "o_recovered_real_from_N_miss": rec_real_pose,
                    "o_recovered_infer_from_N_miss": rec_infer_pose,
                    "no_mean_diff": round(float(np.abs(bn.astype(np.int16) - bo).max(2).mean()), 4),
                }
                g_stats.append(rec)
                csv_rows.append(rec)

                if do_video and j < len(group) - 1:
                    lbl_o = "O 实拍+延续" if name != "8" else "O 实拍+延续 (±8°压力)"
                    lbl_n = "N 直线保护" if name != "8" else "N 直线保护 (±8°压力)"
                    vid_no.stdin.write(strip([bn, bo], [lbl_n, lbl_o]).tobytes())
                    if vid_4 is not None:
                        vid_4.stdin.write(strip([a, bn, br, bo], ["外缘补偿基线", lbl_n, "R 仅增实拍", lbl_o]).tobytes())

                q1, q3 = len(group) // 4, 3 * (len(group) // 4)
                if j in (q1, q3):
                    src_img = (a.astype(np.float32) * 0.42).astype(np.uint8)
                    src_img[(wo > 0.25) & (to == 1)] = (30, 225, 130)
                    src_img[(wo > 0.25) & (to == 2)] = (245, 190, 40)
                    chg_img = (a.astype(np.float32) * 0.42).astype(np.uint8)
                    chg_img[(wn <= 0.25) & (wo > 0.25) & (to == 1)] = (30, 225, 130)   # Recovered real from N gap
                    chg_img[(wn <= 0.25) & (wo > 0.25) & (to == 2)] = (245, 190, 40)   # Taken by O struct infer
                    if k == "4":
                        crop = (slice(45, 395), slice(225, 565))
                        board = strip(
                            [v[crop] for v in (a, bn, br, bo, src_img, chg_img)],
                            [f"{name}_{j} 基线", "N", "R(仅增实拍)", "O(实拍+延续)", "O来源(绿实黄推)", "N缺失转化"],
                        )
                        Image.fromarray(board).save(C04O_DIR / "figures" / f"4_{name}_{j}_nro.png")

                        if j == q1 and name in ("adaptive", "8"):
                            zc = (slice(70, 290), slice(410, 510))
                            zboard = strip(
                                [cv2.resize(v[zc], (0, 0), fx=2, fy=2, interpolation=cv2.INTER_NEAREST) for v in (a, bn, br, bo, chg_img)],
                                ["基线2x", "N 2x", "R 2x", "O 2x", "绿实拍恢复/黄推断接管"],
                            )
                            Image.fromarray(zboard).save(C04O_DIR / "figures" / f"4_{name}_{j}_door_zoom.png")
                    else:
                        board = strip(
                            [a, bn, br, bo, src_img],
                            [f"{k}_{j} 基线", "N", "R(仅增实拍)", "O(实拍+延续)", "O来源(绿实黄推)"],
                        )
                        Image.fromarray(board).resize((1450, 400)).save(C04O_DIR / "figures" / f"{k}_{j}_nro.png")

                # Detailed adaptive_16 & adaptive_48 & 8_16 virtual-render metrics!
                if k == "4" and name == "adaptive" and j == 16:
                    # Common vs N-only vs O-only vs Full ROI (including fallback!) against C04L offline reference in door zone
                    sup_n = wn > 0.25
                    sup_o = wo > 0.25
                    door_roi = np.zeros((768, 576), dtype=bool)
                    door_roi[75:310, 415:505] = True  # includes lintel, shoulder gap, door jamb
                    sh_n = sharpness_metrics(bn, door_roi)
                    sh_r = sharpness_metrics(br, door_roi)
                    sh_o = sharpness_metrics(bo, door_roi)
                    sh_common_o = sharpness_metrics(bo, door_roi & sup_n & sup_o)
                    sh_common_n = sharpness_metrics(bn, door_roi & sup_n & sup_o)

                    # Score door-frame continuity at rendered band x=438..495, y=95..295 vs C04L offline ref
                    dm_n = door_frame_line_metrics(bn, ref16, np.ones_like(sup_n), (438, 495), (95, 295), RULES)
                    dm_r = door_frame_line_metrics(br, ref16, np.ones_like(sup_n), (438, 495), (95, 295), RULES)
                    dm_o = door_frame_line_metrics(bo, ref16, np.ones_like(sup_n), (438, 495), (95, 295), RULES)
                    sc_full_n = score_mask_bundle(bn, ref16, door_roi, RULES)
                    sc_full_r = score_mask_bundle(br, ref16, door_roi, RULES)
                    sc_full_o = score_mask_bundle(bo, ref16, door_roi, RULES)
                    sc_o_only = score_mask_bundle(bo, ref16, door_roi & ~sup_n & sup_o, RULES)
                    sc_n_fallback_on_o_only = score_mask_bundle(bn, ref16, door_roi & ~sup_n & sup_o, RULES)
                    s_rep["adaptive_16_detail"] = {
                        "door_line_N": dm_n, "door_line_R": dm_r, "door_line_O": dm_o,
                        "door_roi_full_incl_fallback": {"N": sc_full_n, "R": sc_full_r, "O": sc_full_o},
                        "door_roi_O_only": {"O": sc_o_only, "N_fallback": sc_n_fallback_on_o_only},
                        "sharpness_full_roi": {"N": sh_n, "R": sh_r, "O": sh_o},
                        "sharpness_common_sup": {"N": sh_common_n, "O": sh_common_o},
                        "spot_checks": {"N": _spot_checks(a, bn), "R": _spot_checks(a, br), "O": _spot_checks(a, bo)},
                    }
                    # Also save failure/limitation evidence zoomed at lower shoulder sleeve gap (y=210..310)
                    lim_c = (slice(195, 315), slice(420, 505))
                    lim_v = strip(
                        [cv2.resize(v[lim_c], (0, 0), fx=3, fy=3, interpolation=cv2.INTER_NEAREST) for v in (a, bn, bo, chg_img)],
                        ["base 肩下局限", "N", "O (接上部分)", "仍回退区(未伪造)"],
                    )
                    Image.fromarray(lim_v).save(C04O_DIR / "figures" / "limitations_4_shoulder_lower_gap.png")

                if k == "4" and name == "adaptive" and j == 48:
                    s_rep["adaptive_48_spot_checks"] = {"N": _spot_checks(a, bn), "R": _spot_checks(a, br), "O": _spot_checks(a, bo)}

            if do_video:
                vid_no.stdin.close()
                assert vid_no.wait() == 0
                if vid_4 is not None:
                    vid_4.stdin.close()
                    assert vid_4.wait() == 0

            grp_sum = {
                "frames": len(group),
                "roundtrip": roundtrip,
                "max_N_wt_gt25": max(r["n_wt_gt25"] for r in g_stats),
                "max_R_wt_gt25": max(r["r_wt_gt25"] for r in g_stats),
                "max_O_wt_gt25": max(r["o_wt_gt25"] for r in g_stats),
                "mean_N_wt_gt25": round(float(np.mean([r["n_wt_gt25"] for r in g_stats])), 1),
                "mean_R_wt_gt25": round(float(np.mean([r["r_wt_gt25"] for r in g_stats])), 1),
                "mean_O_wt_gt25": round(float(np.mean([r["o_wt_gt25"] for r in g_stats])), 1),
                "max_O_rec_real_from_N_miss": max(r["o_recovered_real_from_N_miss"] for r in g_stats),
                "max_O_rec_infer_from_N_miss": max(r["o_recovered_infer_from_N_miss"] for r in g_stats),
            }
            if k == "4" and name == "adaptive" and len(track_n) == 13:
                grp_sum["temporal_stability_4_16"] = compute_temporal_flicker_and_drift(track_n, track_r, track_o, track_wn, track_wo, group)
            s_rep["groups"][name] = grp_sum
            table3_rows.append({"table": "virtual_render", "sample": k, "group": name, **grp_sum})

        csv_path = C04O_DIR / "logs" / f"{k}_per_frame_stats.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
            writer.writeheader()
            writer.writerows(csv_rows)
        full_report[k] = s_rep
        print(f"virtual[{k}] done.", flush=True)

    return table3_rows, full_report


def verify_videos():
    expected = {
        "4_adaptive_N_vs_O.mp4": 64,
        "4_adaptive_base_N_R_O.mp4": 64,
        "4_8_N_vs_O.mp4": 64,
        "14_14_N_vs_O.mp4": 48,
    }
    report = {}
    for name, exp_n in expected.items():
        path = C04O_DIR / "videos" / name
        raw = subprocess.check_output(
            [str(FFMPEG_PATH), "-v", "error", "-xerror", "-i", str(path), "-vf", "scale=72:96", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
        )
        cnt = len(raw) // (72 * 96 * 3)
        assert cnt == exp_n, f"Video frame count mismatch {name}: {cnt} != {exp_n}"
        report[name] = {"frames": cnt, "bytes": int(path.stat().st_size), "decode_ok": True}
    return report


def save_csv(path: Path, rows: list[dict]):
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main():
    t0 = time.time()
    eval_read_log = {k: set() for k in IDS}

    t1_rows, t1_det = run_table1_natural_train(eval_read_log)
    t2_rows, t2_det = run_table2_masked_known_bg(eval_read_log)
    t3_rows, t3_det = run_table3_virtual_and_videos()
    vid_rep = verify_videos()

    # Final assertion on ALL frames read during evaluation
    iso_audit = {}
    for k in IDS:
        used = assert_train_only(k, eval_read_log[k], f"eval_o_all_reads[{k}]")
        iso_audit[k] = {"eval_read_indices": used, "all_in_train": True}

    save_csv(C04O_DIR / "logs" / "table1_natural_train.csv", t1_rows)
    save_csv(C04O_DIR / "logs" / "table2_masked_known_bg.csv", t2_rows)
    save_csv(C04O_DIR / "logs" / "table3_virtual_render.csv", [
        {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in r.items()} for r in t3_rows
    ])

    summary = {
        "elapsed_sec": round(time.time() - t0, 2),
        "isolation_audit": iso_audit,
        "video_decode": vid_rep,
        "table1_natural_train": t1_det,
        "table2_masked_known_bg": t2_det,
        "table3_virtual_render": t3_det,
    }
    (C04O_DIR / "logs" / "eval_o_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"All 3 tables + videos finished cleanly in {summary['elapsed_sec']}s!")


if __name__ == "__main__":
    main()
