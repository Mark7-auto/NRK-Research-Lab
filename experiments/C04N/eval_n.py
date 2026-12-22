"""Comprehensive isolated M vs N evaluation for NRK Spatial C-04N.

Evaluates:
  - Sample 4: full round-trip adaptive (-4°..+6°, 65 frames), stress ±8° (65 frames), and ±6° (65 frames).
  - Samples 14, 17, 10: all available orbit frames (center & both ends + full stats).
  - Door-frame broken-line length, boundary offset, wall-wood color bleed (evaluation-only windows).
  - Filled area (wt > 0.25), changed area, spot-checks (hair, face, shoulder, clothing).
  - Fixed 3D-point temporal fluctuation (RGB std) over adaptive frames 4..16.
  - Round-trip pixel-identity at j=0, mid, end; strict dark (max RGB<0.20) & zero-weight pixel identity.
  - Synchronized M vs N videos, endpoint local crops, source maps, and refused-fill / limitation figures.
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

from isolation import C04I_DIR, C04J_DIR, C04L_DIR, C04N_DIR, FFMPEG_PATH, IDS, SPLITS
from project_n import IsolatedProjector, get_groups

sys.path.insert(0, str(C04J_DIR))
from baseline import camera_basis_t  # noqa: E402

_CJK_FONT = None
for _fp in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
    if Path(_fp).exists():
        _CJK_FONT = ImageFont.truetype(_fp, 17)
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


def _is_white_wall(im: np.ndarray) -> np.ndarray:
    lum = im.mean(2)
    sat = im.max(2) - im.min(2)
    return (lum > 155) & (sat < 35)


def _is_wood(im: np.ndarray) -> np.ndarray:
    r = im[..., 0].astype(np.int16)
    g = im[..., 1].astype(np.int16)
    b = im[..., 2].astype(np.int16)
    return (r - b > 35) & (r > g) & (g >= b - 5) & (r > 70)


def _is_dark_coat(im: np.ndarray) -> np.ndarray:
    return im.max(2) < 60


def measure_door_metrics(im: np.ndarray, ref_im: np.ndarray | None = None) -> dict:
    """Evaluate door-frame vertical line continuity, boundary offset, and wall-wood color bleed.

    NOTE: Evaluation-only window derived from the rendered frame's visible door region (x=440..500, y=95..300).
    ZERO information from this function is ever used during atlas construction or rendering.
    """
    res = {}
    x_lo, x_hi = 440, 500
    if ref_im is not None:
        ys = np.arange(95, 305)
        ref_edges = []
        im_edges = []
        ref_total = 0
        broken_rows = 0
        wall_on_wood = 0
        wood_on_wall = 0
        for y in ys:
            row_r = ref_im[y, x_lo:x_hi]
            row_i = im[y, x_lo:x_hi]
            rw = _is_wood(row_r[None])[0]
            rwall = _is_white_wall(row_r[None])[0]
            iw = _is_wood(row_i[None])[0]
            iwall = _is_white_wall(row_i[None])[0]
            edge_r = None
            for x in range(4, len(rw) - 4):
                if rw[x : x + 3].all() and rwall[max(0, x - 8) : x].sum() >= 2:
                    edge_r = x_lo + x
                    break
            if edge_r is None:
                continue
            ref_total += 1
            # Bleed inside the wood frame (+0..+12 px) and adjacent wall (-12..0 px)
            wx = slice(max(0, edge_r - x_lo), min(len(iw), edge_r - x_lo + 12))
            lx = slice(max(0, edge_r - x_lo - 12), max(0, edge_r - x_lo))
            wall_on_wood += int(iwall[wx].sum())
            wood_on_wall += int(iw[lx].sum())
            edge_i = None
            for x in range(4, len(iw) - 4):
                if iw[x : x + 3].all() and iwall[max(0, x - 8) : x].sum() >= 2:
                    edge_i = x_lo + x
                    break
            if edge_i is None:
                broken_rows += 1
            else:
                off = abs(edge_i - edge_r)
                ref_edges.append(edge_r)
                im_edges.append(edge_i)
                if off > 4:
                    broken_rows += 1
        offsets = [abs(a - b) for a, b in zip(im_edges, ref_edges)]
        res["ref_valid_rows"] = int(ref_total)
        res["broken_line_px"] = int(broken_rows)
        res["mean_boundary_offset_px"] = round(float(np.mean(offsets)), 3) if offsets else None
        res["p90_boundary_offset_px"] = round(float(np.percentile(offsets, 90)), 3) if offsets else None
        res["max_boundary_offset_px"] = int(np.max(offsets)) if offsets else None
        res["wall_on_wood_bleed_px"] = int(wall_on_wood)
        res["wood_on_wall_bleed_px"] = int(wood_on_wall)

        coat_ref = _is_dark_coat(ref_im[150:320, 515:565])
        if coat_ref.any():
            res["coat_bleed_px"] = int((_is_wood(im[150:320, 515:565]) & coat_ref).sum())
            res["coat_white_bleed_px"] = int((_is_white_wall(im[150:320, 515:565]) & coat_ref).sum())
    else:
        sub = im[95:295, 435:505]
        wmask = _is_wood(sub)
        wal = _is_white_wall(sub)
        edges = []
        broken = 0
        for row in range(sub.shape[0]):
            found = None
            for x in range(4, sub.shape[1] - 4):
                if wmask[row, x : x + 3].all() and wal[row, max(0, x - 8) : x].sum() >= 2:
                    found = 435 + x
                    break
            if found is None:
                broken += 1
            else:
                edges.append(found)
        med = float(np.median(edges)) if edges else None
        jitter = float(np.std(edges)) if len(edges) > 2 else None
        res["ref_free_detected_rows"] = int(len(edges))
        res["ref_free_broken_rows"] = int(broken)
        res["ref_free_edge_median_x"] = round(med, 2) if med is not None else None
        res["ref_free_edge_std_x"] = round(jitter, 2) if jitter is not None else None
    return res


def compute_spot_checks(a: np.ndarray, b: np.ndarray) -> dict:
    """Spot-check hair, face, shoulder, and clothing regions on sample 4."""
    # Fixed evaluation-only windows in 576x768 canvas; NEVER used in extraction/rendering.
    rois = {
        "hair_right": (slice(84, 139), slice(362, 393)),
        "hair_left": (slice(80, 145), slice(255, 295)),
        "face": (slice(105, 195), slice(305, 370)),
        "shoulder_right": (slice(195, 295), slice(355, 415)),
        "door_upper_lintel": (slice(92, 130), slice(395, 455)),
        "door_jamb_lower": (slice(229, 330), slice(309, 390)),
        "clothing_sweater": (slice(240, 390), slice(270, 360)),
    }
    diff = np.abs(a.astype(np.int16) - b.astype(np.int16))
    out = {}
    for name, (ys, xs) in rois.items():
        d = diff[ys, xs].max(2)
        out[name] = {
            "changed_gt5_px": int((d > 5).sum()),
            "mean_diff": round(float(d.mean()), 3),
            "max_diff": int(d.max()),
        }
    return out


def compute_temporal_stability(track_m: list[np.ndarray], track_n: list[np.ndarray], adaptive_rows: list[dict], wm_last: np.ndarray | None = None, wn_last: np.ndarray | None = None):
    """Exact C04M compare.py method: 3D-reprojected fixed background points on adaptive frames 4..16.

    Note: z.npy lives in C04J/data/z.npy (matching C04M compare.py cwd). Also reports union-covered subset.
    """
    atlas_l = np.load(C04L_DIR / "data" / "atlas.npz")
    z_l = np.load(C04J_DIR / "data" / "z.npy")
    valid = (z_l > 0) & (z_l < 2.35) & (atlas_l["source"] == 2)
    y, x = np.nonzero(valid)
    f0 = 384.0 / np.tan(np.radians(59.96 / 2.0))
    X = np.column_stack([(287.5 - x) / f0, (383.5 - y) / f0, np.ones(len(y))]) * 5.85

    tracks = []
    # Match C04M compare.py: filter to points reliably unoccluded in C04L wt > 0.93 when available!
    tracks_l = []
    for idx, r in enumerate(adaptive_rows[4:17]):
        pos, right, up, front = [v.cpu().numpy() for v in camera_basis_t(r["pose"])]
        p = X - pos
        u = (287.5 + f0 * (p @ right) / (p @ front)).astype(np.float32)[:, None]
        v = (383.5 - f0 * (p @ up) / (p @ front)).astype(np.float32)[:, None]
        sm = cv2.remap(track_m[idx], u, v, cv2.INTER_LINEAR)[:, 0]
        sn = cv2.remap(track_n[idx], u, v, cv2.INTER_LINEAR)[:, 0]
        tracks.append(np.stack([sm, sn], axis=1).astype(np.float32))
        l_npz = C04L_DIR / "data" / f"adaptive_{idx + 4}.npz"
        if l_npz.exists():
            wl = np.load(l_npz)["weight"]
            tracks_l.append(cv2.remap(wl.astype(np.float32), u, v, cv2.INTER_LINEAR)[:, 0] > 0.93)
        else:
            tracks_l.append(np.ones(len(X), dtype=bool))
    t = np.stack(tracks)  # (T, P, 2, 3)
    l_ok = np.stack(tracks_l)  # (T, P)
    # 1) Unmasked full 3D point set
    std_all = np.std(t, axis=0).mean(-1)
    # 2) C04M-comparable reliable subset (wt_L > 0.93 in >= 6 frames)
    t_masked = t.copy()
    t_masked[~l_ok] = np.nan
    keep_l = np.isfinite(t_masked[:, :, 0, 0]).sum(0) >= 6
    std_l = np.nanstd(t_masked[:, keep_l], axis=0).mean(-1) if keep_l.any() else std_all
    out = {
        "total_points": int(std_all.shape[0]),
        "c04m_reliable_points": int(keep_l.sum()),
        "c04m_m_mean_std": round(float(std_l[:, 0].mean()), 4),
        "c04m_n_mean_std": round(float(std_l[:, 1].mean()), 4),
        "c04m_m_p90_std": round(float(np.percentile(std_l[:, 0], 90)), 4),
        "c04m_n_p90_std": round(float(np.percentile(std_l[:, 1], 90)), 4),
        "unmasked_m_mean_std": round(float(std_all[:, 0].mean()), 4),
        "unmasked_n_mean_std": round(float(std_all[:, 1].mean()), 4),
    }
    if wm_last is not None and wn_last is not None:
        r_last = adaptive_rows[16]
        pos, right, up, front = [v.cpu().numpy() for v in camera_basis_t(r_last["pose"])]
        p = X - pos
        u = (287.5 + f0 * (p @ right) / (p @ front)).astype(np.float32)[:, None]
        v = (383.5 - f0 * (p @ up) / (p @ front)).astype(np.float32)[:, None]
        cov_m = cv2.remap(wm_last, u, v, cv2.INTER_LINEAR)[:, 0] > 0.5
        cov_n = cv2.remap(wn_last, u, v, cv2.INTER_LINEAR)[:, 0] > 0.5
        both = cov_m & cov_n
        out["both_covered_points"] = int(both.sum())
        if both.any():
            std_both = std_all[both]
            out["both_m_mean_std"] = round(float(std_both[:, 0].mean()), 4)
            out["both_n_mean_std"] = round(float(std_both[:, 1].mean()), 4)
            out["both_m_p90_std"] = round(float(np.percentile(std_both[:, 0], 90)), 4)
            out["both_n_p90_std"] = round(float(np.percentile(std_both[:, 1], 90)), 4)
        out["n_covered_points"] = int(cov_n.sum())
        if cov_n.any():
            std_nc = std_all[cov_n]
            out["ncov_m_mean_std"] = round(float(std_nc[:, 0].mean()), 4)
            out["ncov_n_mean_std"] = round(float(std_nc[:, 1].mean()), 4)
    return out


def make_source_map_img(base_im: np.ndarray, src_type: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Colorize render-space source map: G=real donor (1), Y=barrier-safe gap (2), dark=base/unchanged."""
    out = (base_im.astype(np.float32) * 0.45).astype(np.uint8)
    m1 = (w > 0.25) & (src_type == 1)
    m2 = (w > 0.25) & (src_type == 2)
    out[m1] = (30, 225, 130)
    out[m2] = (245, 190, 40)
    return out


def run_sample(k: str) -> dict:
    t0 = time.time()
    proj = IsolatedProjector(k)
    am = proj.load_atlas(C04N_DIR / "data" / f"{k}_M.npz")
    an = proj.load_atlas(C04N_DIR / "data" / f"{k}_N.npz")
    n_meta = np.load(C04N_DIR / "data" / f"{k}_N.npz")
    m_meta = np.load(C04N_DIR / "data" / f"{k}_M.npz")

    groups = get_groups(k)
    summary = {
        "sample": k,
        "name": SPLITS[k]["name"],
        "atlas_M": {
            "depths": [round(float(x), 4) for x in m_meta["depth"]],
            "wt_gt25": [int((w > 0.25).sum()) for w in m_meta["wt"]],
            "t1": [int((t == 1).sum()) for t in m_meta["types"]],
            "t2": [int((t == 2).sum()) for t in m_meta["types"]],
            "donor_frames": [int(x) for x in m_meta["donor_frames"]],
        },
        "atlas_N": {
            "depths": [round(float(x), 4) for x in n_meta["depth"]],
            "wt_gt25": [int((w > 0.25).sum()) for w in n_meta["wt"]],
            "t1": [int((t == 1).sum()) for t in n_meta["types"]],
            "t2": [int((t == 2).sum()) for t in n_meta["types"]],
            "refused_t3": [int(r.sum()) for r in n_meta["refused_mask"]],
            "donor_frames": [int(x) for x in n_meta["donor_frames"]],
        },
        "groups": {},
    }

    csv_rows = []
    # Load C04L adaptive_16 offline evaluation reference ONLY for metric scoring on sample 4.
    ref16 = np.load(C04L_DIR / "data" / "adaptive_16.npz")["new"] if k == "4" else None

    for name, group in groups:
        do_video = (k == "4" and name in ("adaptive", "8")) or (k == "14")
        if do_video:
            vid_mn = enc(C04N_DIR / "videos" / f"{k}_{name}_M_vs_N.mp4", 1158, 800)
            vid_3 = enc(C04N_DIR / "videos" / f"{k}_{name}_base_M_N.mp4", 1740, 800) if name == "adaptive" else None

        first_a = first_m = first_n = None
        wm_16 = wn_16 = None
        track_m, track_n = [], []
        g_stats = []
        roundtrip = {}

        for j, row in enumerate(group):
            a, bm, wm, tm = proj.render(row, am)
            _, bn, wn, tn = proj.render(row, an)
            cm = np.abs(a.astype(np.int16) - bm).max(2) > 5
            cn = np.abs(a.astype(np.int16) - bn).max(2) > 5
            diff_mn = np.abs(bm.astype(np.int16) - bn).max(2)

            if j == 0:
                first_a, first_m, first_n = a, bm, bn
            if j in (0, len(group) // 2, len(group) - 1):
                assert not wm.any() and not wn.any(), f"Nonzero weight at zero pose {k}/{name}/{j}"
                assert np.array_equal(a, bm) and np.array_equal(a, bn), f"Zero pose mismatch {k}/{name}/{j}"
                rt_m = float(np.abs(first_m.astype(np.float32) - bm).mean())
                rt_n = float(np.abs(first_n.astype(np.float32) - bn).mean())
                roundtrip[str(j)] = {"m_mean_diff": round(rt_m, 5), "n_mean_diff": round(rt_n, 5)}
                assert rt_m < 0.05 and rt_n < 0.05, f"Round-trip drift {k}/{name}/{j}: {rt_m}, {rt_n}"

            # Extra explicit dark-area identity check (max RGB < 0.20 = < 51 in uint8 space)
            dark_mask = a.max(2) < 51
            assert np.array_equal(bm[dark_mask], a[dark_mask])
            assert np.array_equal(bn[dark_mask], a[dark_mask])

            if k == "4" and name == "adaptive" and 4 <= j <= 16:
                track_m.append(bm)
                track_n.append(bn)
                if j == 16:
                    wm_16, wn_16 = wm.copy(), wn.copy()

            rec = {
                "sample": k,
                "group": name,
                "frame_idx": j,
                "m_wt_gt25": int((wm > 0.25).sum()),
                "n_wt_gt25": int((wn > 0.25).sum()),
                "m_changed_gt5": int(cm.sum()),
                "n_changed_gt5": int(cn.sum()),
                "refused_at_pose_px": int(((wm > 0.25) & (wn < 0.10)).sum()),
                "mn_mean_diff": round(float(diff_mn.mean()), 4),
                "mn_max_diff": int(diff_mn.max()),
            }
            if k == "4":
                sc_m = compute_spot_checks(a, bm)
                sc_n = compute_spot_checks(a, bn)
                rec["hair_right_m"] = sc_m["hair_right"]["changed_gt5_px"]
                rec["hair_right_n"] = sc_n["hair_right"]["changed_gt5_px"]
                rec["door_lower_m"] = sc_m["door_jamb_lower"]["changed_gt5_px"]
                rec["door_lower_n"] = sc_n["door_jamb_lower"]["changed_gt5_px"]
                rec["shoulder_m"] = sc_m["shoulder_right"]["changed_gt5_px"]
                rec["shoulder_n"] = sc_n["shoulder_right"]["changed_gt5_px"]
            g_stats.append(rec)
            csv_rows.append(rec)

            if do_video and j < len(group) - 1:
                lbl_m = "M 基线 (TRAIN隔离)" if name != "8" else "M 基线 (±8°压力)"
                lbl_n = "N 线/材质保护" if name != "8" else "N 线/材质保护 (±8°压力)"
                vid_mn.stdin.write(strip([bm, bn], [lbl_m, lbl_n]).tobytes())
                if vid_3 is not None:
                    vid_3.stdin.write(strip([a, bm, bn], ["外缘补偿基线", lbl_m, lbl_n]).tobytes())

            # Save endpoint visual comparisons & source maps!
            q1 = len(group) // 4
            q3 = 3 * (len(group) // 4)
            if j in (q1, q3):
                src_n = make_source_map_img(a, tn, wn)
                ref_vis = bn.copy()
                ref_vis[(wm > 0.25) & (wn < 0.10)] = (230, 65, 65)
                if k == "4":
                    crop = (slice(45, 395), slice(270, 570))
                    board = strip(
                        [v[crop] for v in (a, bm, bn, src_n, ref_vis)],
                        [f"{name}_{j} 基线", "M 自动分层(隔离)", "N 线/材质保护", "N 来源(绿实黄隙)", "红=N拒填"],
                    )
                    Image.fromarray(board).save(C04N_DIR / "figures" / f"4_{name}_{j}_mn.png")
                    # Save door-frame & shoulder zoomed-in local crops for adaptive_16 & 8_16!
                    if j == q1 and name in ("adaptive", "8"):
                        zcrop = (slice(80, 310), slice(385, 530))
                        zboard = strip(
                            [cv2.resize(v[zcrop], (0, 0), fx=2, fy=2, interpolation=cv2.INTER_NEAREST) for v in (a, bm, bn, ref_vis)],
                            ["基线放大(含门框)", "M 放大", "N 放大", "红=N拒填"],
                        )
                        Image.fromarray(zboard).save(C04N_DIR / "figures" / f"4_{name}_{j}_door_zoom.png")
                        if name == "adaptive" and ref16 is not None:
                            dm_m = measure_door_metrics(bm, ref16)
                            dm_n = measure_door_metrics(bn, ref16)
                            # Record limitation figure clearly pointing out sleeve-occluded gap
                            lim = zboard.copy()
                            Image.fromarray(lim).save(C04N_DIR / "figures" / "limitations_4_shoulder_gap.png")
                            summary["door_eval_adaptive_16"] = {"M": dm_m, "N": dm_n}
                            summary["spot_checks_adaptive_16"] = {"M": compute_spot_checks(a, bm), "N": compute_spot_checks(a, bn)}
                        elif name == "8":
                            summary["door_eval_stress_8_16"] = {
                                "M": measure_door_metrics(bm, None),
                                "N": measure_door_metrics(bn, None),
                            }
                else:
                    board = strip(
                        [a, bm, bn, src_n, ref_vis],
                        [f"{k}_{j} 基线", "M(隔离)", "N 线/材质保护", "N 来源(绿实黄隙)", "红=N拒填"],
                    )
                    Image.fromarray(board).resize((1450, 400)).save(C04N_DIR / "figures" / f"{k}_{j}_mn.png")

            if k == "4" and name == "adaptive" and j == q3:
                summary["spot_checks_adaptive_48"] = {"M": compute_spot_checks(a, bm), "N": compute_spot_checks(a, bn)}
                summary["door_eval_adaptive_48"] = {
                    "M": measure_door_metrics(bm, None),
                    "N": measure_door_metrics(bn, None),
                }

        if do_video:
            vid_mn.stdin.close()
            assert vid_mn.wait() == 0
            if vid_3 is not None:
                vid_3.stdin.close()
                assert vid_3.wait() == 0

        grp_sum = {
            "frames": len(group),
            "roundtrip": roundtrip,
            "max_m_wt_gt25": max(r["m_wt_gt25"] for r in g_stats),
            "max_n_wt_gt25": max(r["n_wt_gt25"] for r in g_stats),
            "mean_m_wt_gt25": round(float(np.mean([r["m_wt_gt25"] for r in g_stats])), 1),
            "mean_n_wt_gt25": round(float(np.mean([r["n_wt_gt25"] for r in g_stats])), 1),
            "max_refused_at_pose": max(r["refused_at_pose_px"] for r in g_stats),
        }
        if k == "4" and name == "adaptive" and len(track_m) == 13:
            grp_sum["temporal_stability_4_16"] = compute_temporal_stability(track_m, track_n, group, wm_16, wn_16)
        summary["groups"][name] = grp_sum
        print(f"eval[{k}/{name}] {grp_sum}", flush=True)

    # Save per-frame CSV
    csv_path = C04N_DIR / "logs" / f"{k}_per_frame_stats.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
        writer.writeheader()
        writer.writerows(csv_rows)

    summary["elapsed_sec"] = round(time.time() - t0, 2)
    return summary


if __name__ == "__main__":
    targets = sys.argv[1:] or IDS
    all_sum = {}
    for k in targets:
        all_sum[k] = run_sample(k)
    out = C04N_DIR / "logs" / "eval_summary.json"
    out.write_text(json.dumps(all_sum, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Saved:", out)
