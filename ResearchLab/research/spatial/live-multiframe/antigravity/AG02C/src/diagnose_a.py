"""Diagnostic script for Step 2: dissect Method A failures on N-3619, N-3635, N-3642 (+ controls).

Strictly uses ONLY selection_indices from frozen_split_manifest.json.
Outputs JSON report to AG02C/outputs/method_a_diagnosis.json.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import torch

AG02C_ROOT = Path(__file__).resolve().parent.parent
if str(AG02C_ROOT) not in sys.path:
    sys.path.insert(0, str(AG02C_ROOT))

from src.container import (
    compute_sharpness_laplacian,
    decode_live_video,
    decode_selected_native_frames,
    detect_static_bottom_watermark_rows,
)
from src.depth_cue import LocalDepthCue
from src.geometry import ransac_homography
from src.tracking import compute_spatial_coverage, detect_grid_features, track_bidirectional

DATA_DIR = Path(r"G:\NRK-Spatial\ML-SHARP\test-library\live-20261219-1234")
SPLIT_PATH = DATA_DIR / "check" / "outputs" / "frozen_split_manifest.json"
S1_BASE_PATH = DATA_DIR / "check" / "outputs" / "stage1_selection_frozen.json"
MANIFEST_PATH = DATA_DIR / "manifest.json"
OUT_PATH = AG02C_ROOT / "outputs" / "method_a_diagnosis.json"


def _gray(rgb: np.ndarray) -> np.ndarray:
    return (
        0.299 * rgb[..., 0].astype(np.float32)
        + 0.587 * rgb[..., 1].astype(np.float32)
        + 0.114 * rgb[..., 2].astype(np.float32)
    ) / 255.0


def _decompose_affine_2x2(H: np.ndarray) -> dict[str, float]:
    """Decompose normalized upper-left 2x2 of H (H / H[2,2]) into scale_x, scale_y, rot_deg, shear."""
    Hn = H / (H[2, 2] if abs(H[2, 2]) > 1e-12 else 1.0)
    a, b, c, d = float(Hn[0, 0]), float(Hn[0, 1]), float(Hn[1, 0]), float(Hn[1, 1])
    det = a * d - b * c
    sx = math.hypot(a, c)
    sy = abs(det) / max(sx, 1e-9)
    rot_deg = math.degrees(math.atan2(c, a))
    scale_iso = math.sqrt(abs(det)) if abs(det) > 1e-9 else 1.0
    shear = (a * b + c * d) / max(sx * sx, 1e-9)
    return {
        "scale_iso": round(scale_iso, 4),
        "scale_x": round(sx, 4),
        "scale_y": round(sy, 4),
        "rot_deg": round(rot_deg, 3),
        "shear": round(shear, 4),
        "tx_px": round(float(Hn[0, 2]), 2),
        "ty_px": round(float(Hn[1, 2]), 2),
    }


def _find_contiguous_block(sel_indices: list[int], target_idx: int) -> list[int]:
    sel_set = set(sel_indices)
    if target_idx not in sel_set:
        return []
    lo = target_idx
    while (lo - 1) in sel_set:
        lo -= 1
    hi = target_idx
    while (hi + 1) in sel_set:
        hi += 1
    return list(range(lo, hi + 1))


def diagnose() -> None:
    cfg = json.loads((AG02C_ROOT / "config_ag02c_frozen.json").read_text(encoding="utf-8"))
    manifest = {r["id"]: r for r in json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))["samples"]}
    splits = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))["splits"]
    s1_base = json.loads(S1_BASE_PATH.read_text(encoding="utf-8"))["samples"]

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    depth_cue = LocalDepthCue(device=device)
    tmp_dir = AG02C_ROOT / "_tmp_diag"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {}

    for sid in cfg["target_ids"]:
        rec = manifest[sid]
        sp = splits[sid]
        base = s1_base[sid]
        img_path = DATA_DIR / rec["file"]

        sel_indices = [int(i) for i in sp["selection_indices"]]
        ver_indices = set(int(i) for i in sp["verify_indices"])
        ref_idx = int(base["ref_idx"])
        best_idx = int(base["best_idx"])
        assert ref_idx in sel_indices and best_idx in sel_indices
        assert ref_idx not in ver_indices and best_idx not in ver_indices

        decoded, err = decode_live_video(img_path, tmp_dir=tmp_dir, max_long_edge=640)
        assert decoded is not None, err

        # Strictly slice ONLY selection_indices
        ts_map = {int(i): float(decoded.timestamps_s[i]) for i in sel_indices}
        frame_map = {int(i): decoded.frames_rgb[i] for i in sel_indices}
        del decoded

        ref_rgb_640 = frame_map[ref_idx]
        ref_gray_640 = _gray(ref_rgb_640)
        ref_sharp = compute_sharpness_laplacian(ref_gray_640)
        best_rgb_640 = frame_map[best_idx]
        best_gray_640 = _gray(best_rgb_640)
        best_sharp = compute_sharpness_laplacian(best_gray_640)
        inv_depth_640 = depth_cue.predict_inv_depth(ref_rgb_640)

        h640, w640 = ref_gray_640.shape

        # Contiguous selection block containing ref_idx
        block = _find_contiguous_block(sel_indices, ref_idx)

        # Sharpness profile across selection frames in block
        block_sharp = {
            str(i): round(compute_sharpness_laplacian(_gray(frame_map[i])) / max(ref_sharp, 1e-6), 3)
            for i in block
        }

        # Adjacent step median flow along contiguous block (using 6x6 grid on prev frame)
        step_flows: list[dict[str, Any]] = []
        for a, b in zip(block[:-1], block[1:]):
            ga = _gray(frame_map[a])
            gb = _gray(frame_map[b])
            pa = detect_grid_features(ga, grid_rows=6, grid_cols=6, max_per_cell=12, min_response=1.5e-4, device=device)
            tr_ab = track_bidirectional(ga, gb, pa, levels=5, win_radius=5, max_fb_err_px=0.6, min_zncc=0.78, device=device)
            if len(tr_ab["pts0"]) > 0:
                fm = np.linalg.norm(tr_ab["pts1"] - tr_ab["pts0"], axis=1)
                flow_med = round(float(np.median(fm)), 2)
                flow_p90 = round(float(np.percentile(fm, 90)), 2)
            else:
                flow_med = flow_p90 = 0.0
            step_flows.append({
                "pair": f"{a}->{b}",
                "dt_s": round(ts_map[b] - ts_map[a], 4),
                "n_trk": int(len(tr_ab["pts0"])),
                "flow_med_640": flow_med,
                "flow_p90_640": flow_p90,
            })

        # Direct 640p ref -> best breakdown (Method A)
        pts_640 = detect_grid_features(ref_gray_640, grid_rows=6, grid_cols=6, max_per_cell=12, min_response=1.5e-4, device=device)
        tr_640 = track_bidirectional(ref_gray_640, best_gray_640, pts_640, levels=5, win_radius=5, max_fb_err_px=0.5, min_zncc=0.80, device=device)
        p0_640, p1_640 = tr_640["pts0"], tr_640["pts1"]
        cov_640, cells_640 = compute_spatial_coverage(p0_640, w640, h640)
        flow_640 = np.linalg.norm(p1_640 - p0_640, axis=1) if len(p0_640) > 0 else np.zeros((0,))
        H_all_640, inl_all_640, _ = ransac_homography(p0_640, p1_640, thresh_px=1.5) if len(p0_640) >= 8 else (None, np.zeros((0,), dtype=bool), np.zeros((0,)))

        # Native resolution _fit_background_homography breakdown (EXACT replica of AG02/src/disocclusion.py)
        nat_map = decode_selected_native_frames(img_path, [ref_idx, best_idx], tmp_dir=tmp_dir)
        ref_nat = nat_map[ref_idx]
        best_nat = nat_map[best_idx]
        hn, wn = ref_nat.shape[:2]
        ref_gray_nat = _gray(ref_nat)
        best_gray_nat = _gray(best_nat)

        inv_d_nat = (
            torch.nn.functional.interpolate(
                torch.from_numpy(inv_depth_640).unsqueeze(0).unsqueeze(0),
                size=(hn, wn),
                mode="bilinear",
                align_corners=False,
            )
            .squeeze()
            .numpy()
        )

        pts_nat = detect_grid_features(ref_gray_nat, grid_rows=8, grid_cols=8, max_per_cell=12, min_response=1.0e-4, device=device)
        tr_nat = track_bidirectional(ref_gray_nat, best_gray_nat, pts_nat, levels=5, win_radius=6, max_fb_err_px=0.6, min_zncc=0.78, device=device)
        p0_n, p1_n = tr_nat["pts0"], tr_nat["pts1"]
        n_det_nat = int(len(pts_nat))
        n_trk_nat = int(len(p0_n))
        nat_bg_info: dict[str, Any] = {
            "native_wh": [wn, hn],
            "n_detected_8x8": n_det_nat,
            "n_tracked_direct": n_trk_nat,
            "track_survival_pct": round(100.0 * n_trk_nat / max(1, n_det_nat), 1),
        }
        if n_trk_nat > 0:
            ix = np.clip(np.round(p0_n[:, 0]).astype(int), 0, wn - 1)
            iy = np.clip(np.round(p0_n[:, 1]).astype(int), 0, hn - 1)
            deps = inv_d_nat[iy, ix]
            bg_cut = np.percentile(deps, 50.0)
            bg_mask = deps <= bg_cut
            cov_all_n, cells_all_n = compute_spatial_coverage(p0_n, wn, hn)
            cov_bg_n, cells_bg_n = compute_spatial_coverage(p0_n[bg_mask], wn, hn)
            fm_n = np.linalg.norm(p1_n - p0_n, axis=1)
            nat_bg_info.update({
                "n_bg_candidates": int(bg_mask.sum()),
                "n_fg_candidates": int((~bg_mask).sum()),
                "all_cov16": round(cov_all_n, 3),
                "bg_cov16": round(cov_bg_n, 3),
                "bg_cells16": int(cells_bg_n),
                "flow_nat_med_px": round(float(np.median(fm_n)), 2),
                "flow_nat_p90_px": round(float(np.percentile(fm_n, 90)), 2),
                "expected_flow_nat_from_640_px": round(float(base["best_flow_med_px"]) * (wn / float(w640)), 2),
                "discrepancy_note": "Direct native KLT with 5 levels (top level 1/16 scale) loses lock when shift > ~100-140 native px!",
            })
            if n_trk_nat >= 16 and int(bg_mask.sum()) >= 4:
                H_bg, inl_bg, err_bg = ransac_homography(p0_n[bg_mask], p1_n[bg_mask], thresh_px=2.0, max_iters=600)
                nat_bg_info["bg_ransac_ok"] = bool(H_bg is not None)
                nat_bg_info["bg_ransac_inliers"] = int(inl_bg.sum()) if H_bg is not None else 0
                if H_bg is not None:
                    nat_bg_info["bg_reproj_err_med_px"] = round(float(np.median(err_bg[inl_bg])), 3) if int(inl_bg.sum()) > 0 else None
                    nat_bg_info["H_bg_decomp"] = _decompose_affine_2x2(H_bg)
        else:
            nat_bg_info["bg_ransac_ok"] = False

        # Breakdown of N-3619 normal strip dropout (why 24/25!)
        strip_drop: dict[str, Any] = {}
        if sid == "N-3619" and nat_bg_info.get("bg_ransac_ok") and nat_bg_info.get("bg_ransac_inliers", 0) >= 10:
            # Re-trace exact counts inside normal_strip logic
            from src.disocclusion import warp_image_by_homography
            from src.normal_strip import _compute_depth_boundaries_and_normals, _local_texture_non_repetitive
            wb, vb = warp_image_by_homography(best_nat, H_bg, (hn, wn), device=device)
            diff_b = np.mean(np.abs(wb.astype(np.float32) - ref_nat.astype(np.float32)), axis=2)
            pts_b, nrms_b, _, valid_inner = _compute_depth_boundaries_and_normals(inv_d_nat)
            nf_nat = (
                float(base["best_nf_vec_px"][0]) * (wn / float(w640)),
                float(base["best_nf_vec_px"][1]) * (hn / float(h640)),
            )
            vmag = math.hypot(*nf_nat)
            ux, uy = nf_nat[0] / vmag, nf_nat[1] / vmag
            ref_f = ref_nat.astype(np.float32)
            wb_f = wb.astype(np.float32)
            c_dir = c_oob = c_bgmad = c_flat = c_width = c_ok = 0
            for i in range(len(pts_b)):
                x0, y0 = float(pts_b[i, 0]), float(pts_b[i, 1])
                nx, ny = float(nrms_b[i, 0]), float(nrms_b[i, 1])
                if ux * (-nx) + uy * (-ny) < 0.25:
                    continue
                c_dir += 1
                bg_steps = np.arange(4, 19, dtype=np.float32)
                bx = np.round(x0 + bg_steps * nx).astype(np.int32)
                by = np.round(y0 + bg_steps * ny).astype(np.int32)
                inb = (bx >= 0) & (bx < wn) & (by >= 0) & (by < hn)
                bx, by = bx[inb], by[inb]
                if len(bx) < 6 or not np.all(vb[by, bx]):
                    c_oob += 1
                    continue
                if float(np.mean(diff_b[by, bx])) > 12.0:
                    c_bgmad += 1
                    continue
                if not _local_texture_non_repetitive(ref_gray_nat[by, bx]):
                    c_flat += 1
                    continue
                bg_mean = np.mean(ref_f[by, bx], axis=0)
                bg_std = np.std(ref_f[by, bx], axis=0) + 12.0
                fg_steps = np.arange(14, 28, dtype=np.float32)
                fx = np.clip(np.round(x0 - fg_steps * nx).astype(np.int32), 0, wn - 1)
                fy = np.clip(np.round(y0 - fg_steps * ny).astype(np.int32), 0, hn - 1)
                fg_mean = np.mean(ref_f[fy, fx], axis=0)
                run = 0
                miss = 0
                for s in range(1, 61):
                    px, py = int(round(x0 - s * nx)), int(round(y0 - s * ny))
                    if px < 0 or px >= wn or py < 0 or py >= hn or not vb[py, px] or not valid_inner[py, px]:
                        break
                    dv = float(diff_b[py, px])
                    pb = wb_f[py, px]
                    dbg = float(np.mean(np.abs(pb - bg_mean)))
                    dfg = float(np.mean(np.abs(pb - fg_mean)))
                    wband = float(np.mean(np.abs(pb - bg_mean) / bg_std)) <= 2.8
                    if dv >= 12.0 and ((dbg < dfg * 1.15) or wband):
                        run += 1
                        miss = 0
                    else:
                        miss += 1
                        if miss >= 2:
                            break
                if run >= 2:
                    c_ok += 1
                else:
                    c_width += 1
            strip_drop = {
                "total_boundary_pts": int(len(pts_b)),
                "after_dir_gate": c_dir,
                "drop_oob_or_invalid_warp": c_oob,
                "drop_local_bg_mad_gt_12": c_bgmad,
                "drop_flat_or_periodic_bg": c_flat,
                "drop_strip_width_lt_2": c_width,
                "valid_normals": c_ok,
            }

        report[sid] = {
            "ref_idx": ref_idx,
            "best_idx": best_idx,
            "ref_ts_s": round(ts_map[ref_idx], 4),
            "best_ts_s": round(ts_map[best_idx], 4),
            "best_dt_s": round(ts_map[best_idx] - ts_map[ref_idx], 4),
            "contiguous_ref_block": [block[0], block[-1], len(block)] if block else [],
            "best_in_contiguous_ref_block": best_idx in block,
            "ref_sharpness_lap": round(ref_sharp, 3),
            "best_sharpness_ratio_vs_ref": round(best_sharp / max(ref_sharp, 1e-6), 3),
            "block_min_sharpness_ratio": min(block_sharp.values()) if block_sharp else None,
            "n_valid_geometry_frames_base": int(base["n_valid_geometry_frames"]),
            "base_640p": {
                "n_det_6x6": int(len(pts_640)),
                "n_trk_direct": int(len(p0_640)),
                "cov16": round(cov_640, 3),
                "flow_med_640": round(float(np.median(flow_640)), 2) if len(flow_640) > 0 else 0.0,
                "flow_p90_640": round(float(np.percentile(flow_640, 90)), 2) if len(flow_640) > 0 else 0.0,
                "H_all_decomp": _decompose_affine_2x2(H_all_640) if H_all_640 is not None else None,
                "H_all_inlier_ratio": round(float(inl_all_640.mean()), 3) if len(inl_all_640) > 0 else 0.0,
            },
            "native_bg_align_breakdown": nat_bg_info,
            "strip_dropout_breakdown": strip_drop,
            "step_flows_in_ref_block_summary": {
                "n_steps": len(step_flows),
                "max_step_flow_med_640": max((s["flow_med_640"] for s in step_flows), default=0.0),
                "median_step_flow_med_640": round(float(np.median([s["flow_med_640"] for s in step_flows])), 2) if step_flows else 0.0,
                "min_step_tracks": min((s["n_trk"] for s in step_flows), default=0),
            },
        }
        print(
            f"[DIAG] {sid}: block={block[0]}..{block[-1]} best_in={best_idx in block} "
            f"640_trk={len(p0_640)}/{len(pts_640)} flow640={report[sid]['base_640p']['flow_med_640']} "
            f"nat_trk={n_trk_nat}/{n_det_nat} bg_inl={nat_bg_info.get('bg_ransac_inliers', 0)} "
            f"step_max={report[sid]['step_flows_in_ref_block_summary']['max_step_flow_med_640']}"
        )
        if strip_drop:
            print(f"       strip_drop: {strip_drop}")

    # Clean tmp
    for p in tmp_dir.glob("*"):
        try:
            p.unlink()
        except Exception:
            pass
    try:
        tmp_dir.rmdir()
    except Exception:
        pass

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved diagnosis to {OUT_PATH}")


if __name__ == "__main__":
    diagnose()
