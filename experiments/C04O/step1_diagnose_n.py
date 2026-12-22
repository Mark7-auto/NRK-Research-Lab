"""Step 1: Reproduce C-04N adaptive frames 16 (+6°) and 48 (-4°) with fixed projector/baseline,
and decompose every gap / artifact into:
  (A) All TRAIN donors occluded / foreground / out-of-frame
  (B) Donor visible but global registration drifted / high spread / unstable
  (C) Donor stable but blocked by barrier / small component / anchor threshold
  (D) Atlas has support (wt>0.25) but projection depth guard or dark mask occluded it
"""
from __future__ import annotations

import json
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from isolation_o import (
    C04I_DIR,
    C04J_DIR,
    C04N_DIR,
    C04O_DIR,
    SPLITS,
    IsolatedSequenceReader,
    audit_c04n_existing,
)

# Reuse C04N's projector logic read-only without changing cwd or writing outside C04O.
sys.path.insert(0, str(C04J_DIR))
import baseline as j_baseline  # noqa: E402
from baseline import F, PlyDepthAnisoProxy, box, byte, camera_basis_t, rgb, smooth, tensor, torch  # noqa: E402


def _safe_read(tag: str):
    root = C04I_DIR if "orbit" in tag else C04J_DIR
    return tuple(
        np.array(Image.open(root / f / f"{tag}__{s}.png").convert("RGB"))
        for f, s in [("renders", "p0"), ("masks", "blk"), ("masks", "mag")]
    )


j_baseline.read = _safe_read

_CJK_FONT = None
for _fp in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
    from pathlib import Path
    if Path(_fp).exists():
        _CJK_FONT = ImageFont.truetype(_fp, 15)
        break


def strip(images, labels):
    h, w = images[0].shape[:2]
    bar = 30
    gap = 4
    canvas = Image.new("RGB", (w * len(images) + gap * (len(images) - 1), h + bar), (18, 22, 26))
    draw = ImageDraw.Draw(canvas)
    for i, (im, txt) in enumerate(zip(images, labels)):
        x = i * (w + gap)
        canvas.paste(Image.fromarray(im), (x, bar))
        draw.text((x + 6, 6), str(txt), fill=(240, 242, 246), font=_CJK_FONT)
    return np.array(canvas)


def project_with_diagnostics(k: str, atlas_npz_path, row: dict):
    j_baseline.SAMPLES[k] = {"ply": C04I_DIR / "models" / f"I{k}.ply"}
    draw = j_baseline.make(k)
    proxy = PlyDepthAnisoProxy(k)
    a = draw(row)[1]
    z = tensor(proxy.render_maps(row["pose"], 576, 768, False)["z_near"])
    center_z = tensor(np.load(C04N_DIR / "data" / f"z{k}.npy"))
    data = np.load(atlas_npz_path)
    colors = rgb(data["color"])
    wt = tensor(data["wt"])
    depths = tensor(data["depth"])[:, None, None]
    types = tensor(data["types"]).float()
    layers = torch.cat(
        [colors * wt[..., None], wt[..., None], (center_z[None] / depths)[..., None], types[..., None]],
        dim=3,
    ).permute(0, 3, 1, 2)

    y, x = torch.meshgrid(torch.arange(768, device=wt.device), torch.arange(576, device=wt.device), indexing="ij")
    p = row["pose"]
    pos, r, u, f = camera_basis_t(p)
    focal = 384.0 / np.tan(np.radians(p["fov"] / 2.0))
    ray = f + ((x - 287.5) / focal)[..., None] * r - ((y - 383.5) / focal)[..., None] * u
    dist = (depths - pos[2]) / ray[..., 2]
    sx = 287.5 - focal * (pos[0] + dist * ray[..., 0]) / depths
    sy = 383.5 - focal * (pos[1] + dist * ray[..., 1]) / depths
    grid = torch.stack([(sx + 0.5) / 288.0 - 1.0, (sy + 0.5) / 384.0 - 1.0], 3)
    hits = F.grid_sample(layers, grid, align_corners=False).permute(0, 2, 3, 1)

    base = rgb(a)
    out = base.clone()
    dark = base.amax(2) < 0.20
    alpha = torch.zeros_like(z)
    l0_near = l0_guard_blk = l0_hit_wt = None
    for i in range(len(depths)):
        col = hits[i, :, :, :3] / hits[i, :, :, 3:4].clamp_min(0.001)
        zfg = hits[i, :, :, 4] * depths[i]
        near = (z > 0.05) & (z < torch.maximum(zfg * 1.12, dist[i] * 0.74))
        guard = box(near.float(), 2)
        visible = (guard < 0.48) & ~dark & ~near
        motion = (x - sx[i]).abs() + (y - sy[i]).abs()
        w = hits[i, :, :, 3] * visible * smooth((0.48 - guard) / 0.38) * smooth(motion / 9.0)
        out = torch.lerp(out, col, w[..., None])
        alpha = torch.maximum(alpha, w)
        if i == 0:
            l0_near = near.cpu().numpy()
            l0_guard_blk = (guard >= 0.48).cpu().numpy()
            l0_hit_wt = hits[i, :, :, 3].cpu().numpy()
    b = byte(out)
    return {
        "a": a,
        "b": b,
        "alpha": alpha.cpu().numpy(),
        "z_pose": z.cpu().numpy(),
        "l0_sx": sx[0].cpu().numpy(),
        "l0_sy": sy[0].cpu().numpy(),
        "l0_hit_wt": l0_hit_wt,
        "l0_near": l0_near,
        "l0_guard_blk": l0_guard_blk,
        "dark": dark.cpu().numpy(),
    }


def diagnose_sample4():
    c04n_audit = audit_c04n_existing()
    adaptive = json.loads((C04J_DIR / "data" / "adaptive.json").read_text(encoding="utf-8"))["captures"]
    n_npz = np.load(C04N_DIR / "data" / "4_N.npz")
    raw_npz = np.load(C04N_DIR / "data" / "4_raw.npz")
    fits_meta = json.loads((C04N_DIR / "data" / "4_fits.json").read_text(encoding="utf-8"))
    z4 = np.load(C04N_DIR / "data" / "z4.npy")
    seq = IsolatedSequenceReader("4")
    center_img = seq[SPLITS["4"]["center"]]

    # Warp ALL layer-0 fits (TRAIN only) to check where TRAIN donors actually saw the background!
    fits0 = fits_meta["layers"][0]["fits"]
    d0 = float(n_npz["depth"][0])
    warped_all = []
    frame_ids = []
    for f in fits0:
        idx = int(f["frame"])
        frame_ids.append(idx)
        wim = cv2.warpAffine(seq[idx], np.array(f["matrix"]), (576, 768), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        warped_all.append(np.clip(wim + f["bias"], 0, 255).astype(np.uint8))
    warped_arr = np.array(warped_all)  # (F, H, W, 3)

    # Specifically analyze center-atlas space in key problematic regions of N:
    # (1) shoulder_door_gap where N refused fill vs N filled
    # (2) top_lintel_wall_bleed (y=90..140, x=375..445)
    # (3) left hair/wall disocclusion (exposed in adaptive_48, x=230..315, y=60..220)
    # For each pixel in center atlas space where z4 < 0.90 * d0 (occluded background candidate in center frame),
    # classify why N didn't fill it with real donor!
    fg_cand = (z4 < 0.90 * d0)
    n_t = n_npz["types"][0]
    n_w = n_npz["wt"][0]
    n_ref = n_npz["refused_mask"][0]
    raw_w = raw_npz["wt"][0]
    lines_m = n_npz["struct_lines_mask"][0]

    # Check how many TRAIN frames show non-dark pixels different from center foreground `a`
    diff_from_a = np.abs(warped_arr.astype(np.int16) - center_img[None].astype(np.int16)).max(3) > 22
    non_dark_donor = warped_arr.max(3) > 55  # avoid dark sweater sleeve
    # Count per-pixel how many right-side (f>=64) and left-side (f<=28) frames see non-dark pixels
    r_idx = [i for i, fid in enumerate(frame_ids) if fid >= 64]
    l_idx = [i for i, fid in enumerate(frame_ids) if fid <= 28]
    r_vis_cnt = (diff_from_a[r_idx] & non_dark_donor[r_idx]).sum(0)
    l_vis_cnt = (diff_from_a[l_idx] & non_dark_donor[l_idx]).sum(0)
    # Check temporal stability in right [72,76,80] and left [12,16,20] and shifted window [60,64,68]
    def trip_stable(fids):
        ii = [i for i, fid in enumerate(frame_ids) if fid in fids]
        if len(ii) < 3:
            return np.zeros((768, 576), bool), np.zeros((768, 576), np.float32)
        sub = warped_arr[ii].astype(np.float32)
        ptp = np.ptp(sub, axis=0).max(2)
        return (ptp < 22) & (sub.mean(0).max(2) > 48), ptp

    st_r1, ptp_r1 = trip_stable((72, 76, 80))
    st_r2, ptp_r2 = trip_stable((60, 64, 68))
    st_l1, ptp_l1 = trip_stable((12, 16, 20))
    st_l2, ptp_l2 = trip_stable((24, 28, 32))
    any_trip_st = st_r1 | st_r2 | st_l1 | st_l2

    report = {"c04n_audit": c04n_audit, "frames": {}, "atlas_l0_diagnosis": {}}

    # Quantify in key center-atlas problem areas:
    # A) Shoulder/door-frame gap area: fg_cand & n_ref (where M tried and N refused)
    ref_area = fg_cand & n_ref
    report["atlas_l0_diagnosis"]["refused_area_breakdown"] = {
        "total_refused_in_fg_px": int(ref_area.sum()),
        "no_triplet_stable_px_occluded_or_dark_sleeve": int((ref_area & ~any_trip_st).sum()),
        "has_triplet_stable_but_blocked_by_barrier_or_comp": int((ref_area & any_trip_st).sum()),
        "in_r_vis_ge3_but_high_ptp": int((ref_area & (r_vis_cnt >= 3) & ~(st_r1 | st_r2)).sum()),
        "in_l_vis_ge3_but_high_ptp": int((ref_area & (l_vis_cnt >= 3) & ~(st_l1 | st_l2)).sum()),
    }

    # Check adaptive frames 16 and 48 specifically under fixed projector!
    p16 = project_with_diagnostics("4", C04N_DIR / "data" / "4_N.npz", adaptive[16])
    p48 = project_with_diagnostics("4", C04N_DIR / "data" / "4_N.npz", adaptive[48])

    for tag, p in (("adaptive_16", p16), ("adaptive_48", p48)):
        # Newly exposed background in target pose = z_pose is far (> 3.5m) whereas center frame at warped (sx, sy) was near foreground (< 3.5m)
        sx = np.clip(np.round(p["l0_sx"]).astype(int), 0, 575)
        sy = np.clip(np.round(p["l0_sy"]).astype(int), 0, 767)
        in_bounds = (p["l0_sx"] >= 0) & (p["l0_sx"] <= 575) & (p["l0_sy"] >= 0) & (p["l0_sy"] <= 767)
        z_center_at_s = z4[sy, sx]
        pose_disocc = in_bounds & (p["z_pose"] > 3.5) & (z_center_at_s < 3.5)
        covered_n = pose_disocc & (p["alpha"] > 0.25)
        missing_n = pose_disocc & (p["alpha"] <= 0.25)

        # Map missing_n back to atlas center coordinates (sy, sx) to classify why N missed!
        atlas_type_at_s = n_t[sy, sx]
        atlas_wt_at_s = n_w[sy, sx]
        has_atlas_but_proj_blk = missing_n & (atlas_wt_at_s > 0.25)
        no_atlas_sup = missing_n & (atlas_wt_at_s <= 0.25)
        cat_d_near_guard = has_atlas_but_proj_blk & (p["l0_near"] | p["l0_guard_blk"] | p["dark"])
        cat_d_other = has_atlas_but_proj_blk & ~cat_d_near_guard
        cat_c_blocked = no_atlas_sup & any_trip_st[sy, sx]
        cat_b_reg_unstable = no_atlas_sup & (~any_trip_st[sy, sx]) & ((r_vis_cnt[sy, sx] >= 2) | (l_vis_cnt[sy, sx] >= 2))
        cat_a_donor_occl = no_atlas_sup & (~any_trip_st[sy, sx]) & (r_vis_cnt[sy, sx] < 2) & (l_vis_cnt[sy, sx] < 2)

        report["frames"][tag] = {
            "pose_disocc_l0_px": int(pose_disocc.sum()),
            "covered_n_px": int(covered_n.sum()),
            "missing_n_px": int(missing_n.sum()),
            "A_all_donors_occluded_px": int(cat_a_donor_occl.sum()),
            "B_donor_visible_but_reg_unstable_px": int(cat_b_reg_unstable.sum()),
            "C_triplet_stable_but_barrier_or_comp_blocked_px": int(cat_c_blocked.sum()),
            "D_atlas_ok_but_proj_guard_or_dark_blocked_px": int(cat_d_near_guard.sum()),
            "D_atlas_hit_wt_below_25_px": int(cat_d_other.sum()),
        }

        # Render diagnostic visualization panel
        vis_cause = np.zeros_like(p["a"])
        vis_cause[covered_n] = (30, 210, 120)          # Green: N covered
        vis_cause[cat_a_donor_occl] = (140, 140, 150)  # Gray: A donor occluded
        vis_cause[cat_b_reg_unstable] = (245, 195, 45) # Yellow: B visible but unstable/reg jitter
        vis_cause[cat_c_blocked] = (235, 95, 40)       # Orange: C stable in triplet but blocked
        vis_cause[cat_d_near_guard | cat_d_other] = (190, 70, 230) # Purple: D proj depth guard blocked
        crop = (slice(50, 390), slice(220, 560))
        board = strip(
            [p["a"][crop], p["b"][crop], vis_cause[crop]],
            [f"{tag} 基线", "N 渲染", "红橙C阻 紫D遮 灰A缺 黄B抖 绿已补"],
        )
        Image.fromarray(board).save(C04O_DIR / "figures" / f"step1_diag_{tag}.png")

    # Save top lintel & shoulder zoom of N vs warped frame 72/76/80 to inspect lintel wall bleed!
    med72_80 = np.median(warped_arr[[i for i, f in enumerate(frame_ids) if f in (72, 76, 80)]], axis=0).astype(np.uint8)
    zc = (slice(75, 295), slice(340, 480))
    n_at = center_img.copy()
    n_at[n_w > 0.25] = n_npz["color"][0][n_w > 0.25]
    n_at[lines_m] = (0, 230, 255)
    zboard = strip(
        [
            cv2.resize(center_img[zc], (0, 0), fx=2, fy=2, interpolation=cv2.INTER_NEAREST),
            cv2.resize(med72_80[zc], (0, 0), fx=2, fy=2, interpolation=cv2.INTER_NEAREST),
            cv2.resize(n_at[zc], (0, 0), fx=2, fy=2, interpolation=cv2.INTER_NEAREST),
            cv2.resize(p16["b"][zc], (0, 0), fx=2, fy=2, interpolation=cv2.INTER_NEAREST),
        ],
        ["中心帧 45", "TRAIN[72,76,80]中值", "N L0图集+直线屏障", "N adaptive_16渲染"],
    )
    Image.fromarray(zboard).save(C04O_DIR / "figures" / "step1_lintel_shoulder_zoom.png")

    out_json = C04O_DIR / "logs" / "step1_diagnosis_4.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    diagnose_sample4()
