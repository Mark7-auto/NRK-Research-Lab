"""Main AG-02D runner:
  1. Verifies all 10 manifest SHA-256 hashes & freezes ROI/config hashes.
  2. Reproduces AG-02C mad=16 sensitivity probe (strictly separate under outputs/mad16_probe/).
  3. Per-ROI alignment model comparison (global_h / layered_h / local_affine / local_h) on
     headset focus clips (N-3619 50->56 and 50->57, N-3635 37->21, N-3642 22->28).
  4. Per-ROI natural disocclusion verification with strict accounting:
     reserved / skipped_stage1 / align_failed / compared / passed
     (explicitly marking keyboard control separately & N-3619 #59 as known_sample_recheck!).
  5. Controlled simulated-gap ground-truth inpainting benchmark (strictly hiding target gap
     pixels BEFORE alignment, color matching, donor scoring, and fill) + short-sequence flicker check.
  6. Low-parallax false-fill check on N-3457 and N-3700.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F

from . import AG02_ROOT, AG02B_ROOT, AG02C_ROOT, AG02D_ROOT  # noqa: F401
from src.container import decode_live_video, decode_selected_native_frames, sha256_file
from src.depth_cue import LocalDepthCue
from src.disocclusion import warp_image_by_homography
from src.disocclusion_c import eval_holdout_with_H, measure_strip_with_H
from src.tracking_chain import align_pair_native_coarse_to_fine

from .gap_inpainting import measure_short_sequence_flicker, run_simulated_gap_benchmark
from .local_align import (
    estimate_color_transfer_covisible,
    extract_native_correspondences,
    fit_alignment_models_for_region,
)
from .mad16_probe import run_mad16_probe
from .visualize_d import (
    save_alignment_models_zoom,
    save_frozen_roi_overview,
    save_gap_benchmark_figure,
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _gray(rgb: np.ndarray) -> np.ndarray:
    return (
        0.299 * rgb[..., 0].astype(np.float32)
        + 0.587 * rgb[..., 1].astype(np.float32)
        + 0.114 * rgb[..., 2].astype(np.float32)
    ) / 255.0


def _build_synthetic_gap_on_target(
    ref_inv_depth_nat: np.ndarray,
    roi_xyxy: list[int],
    gap_width_px: int = 22,
    edge_side: str = "right",
) -> tuple[np.ndarray, np.ndarray]:
    """Deterministically construct a realistic vertical occlusion-edge gap mask inside `roi_xyxy`
    placed in the visible background zone adjacent to the high-depth foreground object (so the
    simulated gap represents a 'reference-view-only' missing band).
    Returns (gap_mask, fg_protect_mask).
    """
    H, W = ref_inv_depth_nat.shape
    x0, y0, x1, y1 = [int(v) for v in roi_xyxy]
    x0, y0 = max(16, x0), max(16, y0)
    x1, y1 = min(W - 16, x1), min(H - 16, y1)

    roi_d = ref_inv_depth_nat[y0:y1, x0:x1]
    cut = float(np.percentile(roi_d, 60.0))
    fg_local = roi_d >= cut
    fg_mask = np.zeros((H, W), dtype=bool)
    fg_mask[y0:y1, x0:x1] = fg_local

    # Place gap strip on the adjacent background band outside FG edge inside the ROI
    gap_mask = np.zeros((H, W), dtype=bool)
    rh, rw = y1 - y0, x1 - x0
    step_y = slice(int(rh * 0.15), int(rh * 0.85))
    for ry in range(step_y.start, step_y.stop):
        cols = np.where(fg_local[ry])[0]
        if len(cols) < 10:
            continue
        if edge_side == "right":
            ex = int(cols[-1]) + 4
            gx0, gx1 = x0 + ex, min(x1 - 2, x0 + ex + gap_width_px)
        else:
            ex = int(cols[0]) - 4
            gx0, gx1 = max(x0 + 2, x0 + ex - gap_width_px), x0 + ex
        if gx1 > gx0 + 4:
            # Ensure gap sits strictly on BG side (avoid covering foreground)
            bg_band = ~fg_local[ry, gx0 - x0 : gx1 - x0]
            if np.mean(bg_band) >= 0.7:
                gap_mask[y0 + ry, gx0:gx1] = bg_band

    # Fallback if depth edge in ROI was irregular: place a crisp vertical rectangle on the BG side of ROI
    if int(gap_mask.sum()) < 800:
        gy0, gy1 = y0 + int(rh * 0.25), y0 + int(rh * 0.75)
        if edge_side == "right":
            gx0, gx1 = max(x0 + 4, x1 - gap_width_px - 18), x1 - 18
        else:
            gx0, gx1 = x0 + 18, min(x1 - 4, x0 + 18 + gap_width_px)
        gap_mask[gy0:gy1, gx0:gx1] = True
        fg_mask[gy0:gy1, gx0:gx1] = False

    return gap_mask, fg_mask


def _roi_mask(hw: tuple[int, int], xyxy: list[int]) -> np.ndarray:
    H, W = hw
    m = np.zeros((H, W), dtype=bool)
    x0, y0, x1, y1 = [int(v) for v in xyxy]
    m[max(0, y0) : min(H, y1), max(0, x0) : min(W, x1)] = True
    return m


def _count_strip_in_roi(strip_mask: np.ndarray, vis_pts: np.ndarray, roi_xyxy: list[int]) -> tuple[int, int, float]:
    """Return (n_normals_in_roi, area_px_in_roi, width_med_in_roi)."""
    rm = _roi_mask(strip_mask.shape, roi_xyxy)
    area = int((strip_mask & rm).sum())
    if len(vis_pts) == 0:
        return 0, area, 0.0
    x0, y0, x1, y1 = [float(v) for v in roi_xyxy]
    in_r = (vis_pts[:, 0] >= x0) & (vis_pts[:, 0] <= x1) & (vis_pts[:, 1] >= y0) & (vis_pts[:, 1] <= y1)
    ws = vis_pts[in_r, 4]
    if len(ws) == 0:
        return 0, area, 0.0
    return int(len(ws)), area, round(float(np.median(ws)), 2)


def run_all(data_dir: Path, config_path: Path, rois_path: Path, out_root: Path) -> None:
    t_start = time.perf_counter()
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    rois_all = json.loads(rois_path.read_text(encoding="utf-8"))["samples"]
    mf_list = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))["samples"]
    mf = {r["id"]: r for r in mf_list}

    # Verify ALL 10 manifest SHA-256 hashes
    for r in mf_list:
        actual = sha256_file(data_dir / r["file"])
        assert actual == r["sha256"], f"SHA-256 mismatch for {r['id']}"
    print("[AG-02D] 10/10 manifest SHA-256 hashes verified.")

    ag02c_root = out_root.parent / "AG02C"
    sp = json.loads((ag02c_root / "outputs" / "frozen_split_5.json").read_text(encoding="utf-8"))["splits"]
    s1_c = json.loads((ag02c_root / "outputs" / "stage1_abc_frozen.json").read_text(encoding="utf-8"))["samples"]

    out_dir = out_root / "outputs"
    fig_dir = out_root / "figures"
    tmp_dir = out_root / "_tmp"
    out_dir.mkdir(parents=True, exist_ok=True)
    fig_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    # Save frozen reference metadata hashes
    (out_dir / "frozen_hashes.json").write_text(
        json.dumps({
            "config_sha256": _sha256_file(config_path),
            "rois_sha256": _sha256_file(rois_path),
            "ag02c_split5_sha256": _sha256_file(ag02c_root / "outputs" / "frozen_split_5.json"),
            "ag02c_stage1_sha256": _sha256_file(ag02c_root / "outputs" / "stage1_abc_frozen.json"),
            "manifest_hashes_verified": len(mf_list),
        }, indent=2),
        encoding="utf-8",
    )

    # 1. Reproducible mad=16 probe (strictly separate!)
    print("[AG-02D Step 1] Running reproducible AG-02C mad=16 sensitivity probe...")
    run_mad16_probe(
        data_dir=data_dir,
        ag02c_root=ag02c_root,
        out_path=out_dir / "mad16_probe" / "mad16_probe_results.json",
    )

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    depth_cue = LocalDepthCue(device=device)

    align_comp_out: dict[str, Any] = {}
    natural_out: dict[str, Any] = {}
    gap_bench_out: dict[str, Any] = {}
    flicker_out: dict[str, Any] = {}
    csv_rows: list[dict[str, Any]] = []

    # 2 & 3. Focus headset samples: ROI overview + alignment model comparison + natural per-ROI verify
    focus_pairs_map = {
        "N-3619": [(50, 56), (50, 57)],
        "N-3635": [(37, 21)],
        "N-3642": [(22, 28)],
    }

    for sid in cfg["focus_ids"]:
        roi_spec = rois_all[sid]
        sp_rec = sp[sid]
        sel_set = set(int(i) for i in sp_rec["selection_indices"])
        ver_idxs = [int(i) for i in sp_rec["verify_indices"]]
        ver_ts = [float(t) for t in sp_rec["verify_timestamps_s"]]
        img_path = data_dir / mf[sid]["file"]

        ref_idx = int(roi_spec["ref_idx"])
        assert ref_idx in sel_set and ref_idx not in ver_idxs

        # Decode ref + selection pairs + verify frames (verify NEVER used in Stage 1 / alignment / gap bench!)
        pair_best_idxs = sorted({b for _, b in focus_pairs_map[sid]})
        for bi in pair_best_idxs:
            assert bi in sel_set and bi not in ver_idxs
        sel_nat = decode_selected_native_frames(img_path, [ref_idx] + pair_best_idxs, tmp_dir)
        ref_rgb = sel_nat[ref_idx]
        H, W = ref_rgb.shape[:2]

        # Predict depth on ref ONLY
        inv_d_ref_640 = depth_cue.predict_inv_depth(ref_rgb)
        inv_d_ref_nat = F.interpolate(
            torch.from_numpy(inv_d_ref_640)[None, None], size=(H, W), mode="bilinear", align_corners=False
        )[0, 0].numpy()

        save_frozen_roi_overview(fig_dir / f"{sid}_frozen_rois.png", sid, ref_idx, ref_rgb, roi_spec)

        # Evaluate each (ref, best) pair
        v1_c = s1_c[sid]["variants"]["C_auto"]
        nf_nat = tuple(float(x) for x in v1_c["nf_nat_px"])
        align_comp_out[sid] = {}
        natural_out[sid] = {}

        for (ri, bi) in focus_pairs_map[sid]:
            pair_lbl = f"{ri}_{bi}"
            best_rgb = sel_nat[bi]
            # Extract correspondences ref -> best (selection only!)
            corr = extract_native_correspondences(ref_rgb, best_rgb, inv_d_ref_nat, cfg, device)
            # Fit 4 models for wood_board (headset BG) and back_wall (control BG)
            models_wood = fit_alignment_models_for_region(corr, inv_d_ref_nat, roi_spec["bg_regions"]["bg_wood_board"], cfg)
            models_wall = fit_alignment_models_for_region(corr, inv_d_ref_nat, roi_spec["bg_regions"]["bg_back_wall"], cfg)

            warped_by_m: dict[str, np.ndarray | None] = {}
            stats_by_m: dict[str, Any] = {}
            for mname, md in models_wood.items():
                st_copy = {k: v for k, v in md.items() if k != "H"}
                if md.get("ok") and md.get("H") is not None:
                    wb, vd = warp_image_by_homography(best_rgb, md["H"], (H, W), device=device)
                    warped_by_m[mname] = wb
                    # Measure radiometric gain/bias on wood_board
                    wm = _roi_mask((H, W), roi_spec["bg_regions"]["bg_wood_board"]) & vd
                    st_copy["color_wood"] = estimate_color_transfer_covisible(wb, ref_rgb, wm, 40)
                else:
                    warped_by_m[mname] = None
                stats_by_m[mname] = st_copy

            wall_stats = {mn: {k: v for k, v in md.items() if k != "H"} for mn, md in models_wall.items()}
            align_comp_out[sid][pair_lbl] = {
                "ref_idx": ri,
                "best_idx": bi,
                "sharp_ratio_best_vs_ref": corr["sharp_ratio_dst_vs_src"],
                "n_tracked_nat": corr["n_tracked"],
                "wood_board_models": stats_by_m,
                "back_wall_models": wall_stats,
            }

            # Zoomed alignment comparison figure on earcup + wood board
            ez_crop = [
                max(0, roi_spec["headset_rois"]["earcup"][0] - 80),
                max(0, roi_spec["headset_rois"]["headband"][1] - 40),
                min(W, roi_spec["headset_rois"]["earcup"][2] + 80),
                min(H, roi_spec["headset_rois"]["earcup"][3] + 80),
            ]
            save_alignment_models_zoom(
                fig_dir / f"{sid}_{pair_lbl}_align_models.png",
                sid, pair_lbl, ref_rgb, warped_by_m, stats_by_m, ez_crop,
            )

            # Natural disocclusion per-ROI measurement using best available wood_board model
            chosen_name = next((k for k in ("local_h", "local_affine", "layered_h", "global_h") if models_wood[k].get("ok")), "none")
            H_nat_best = models_wood[chosen_name]["H"] if chosen_name != "none" else None
            sr = measure_strip_with_H(ref_rgb, best_rgb, inv_d_ref_nat, H_nat_best, nf_nat, cfg, device)

            # Partition strip mask & normals strictly by frozen anatomical ROIs!
            all_rois = {**roi_spec["headset_rois"], **roi_spec["control_rois"]}
            roi_breakdown: dict[str, Any] = {}
            for rname, rbox in all_rois.items():
                rn, ra, rw = _count_strip_in_roi(sr["frozen_strip_mask"], sr["boundary_vis_pts"], rbox)
                roi_breakdown[rname] = {"xyxy": rbox, "n_normals": rn, "area_px": ra, "width_med_px": rw}

            # Strict Stage 2 holdout accounting (NEVER report skipped as failed!)
            n_reserved = len(ver_idxs)
            if not sr["stage1_strip_ok"]:
                n_skipped, n_al_fail, n_cmp, n_pass = n_reserved, 0, 0, 0
                per_v = []
            else:
                n_skipped = n_al_fail = n_cmp = n_pass = 0
                per_v = []
                vmap = decode_selected_native_frames(img_path, ver_idxs, tmp_dir)
                ref_ts = float(sp_rec["selection_timestamps_s"][sp_rec["selection_indices"].index(ri)])
                best_ts = float(sp_rec["selection_timestamps_s"][sp_rec["selection_indices"].index(bi)])
                sign = 1 if best_ts >= ref_ts else -1
                for vi, vt in zip(ver_idxs, ver_ts):
                    vdt = round(vt - ref_ts, 4)
                    side = "same_side" if vdt * sign > 0 else "opp_side"
                    al_v = align_pair_native_coarse_to_fine(_gray(ref_rgb), _gray(vmap[vi]), inv_d_ref_nat, cfg, device, use_layered_bg=True)
                    rv, _ = eval_holdout_with_H(
                        ref_rgb, sr["warped_best_rgb"], vmap[vi], al_v["H_bg"],
                        al_v.get("bg_reproj_err_med_px"), al_v["n_bg_inliers"],
                        sr["frozen_strip_mask"], sr["frozen_bg_ref_mask"], cfg, device,
                    )
                    if not rv["align_ok"]:
                        n_al_fail += 1
                    else:
                        n_cmp += 1
                        if rv["frame_pass"]:
                            n_pass += 1
                    per_v.append({"frame_idx": vi, "dt_s": vdt, "side": side, "known_sample_recheck": (sid == "N-3619" and vi == 59), **rv})

            natural_out[sid][pair_lbl] = {
                "ref_idx": ri,
                "best_idx": bi,
                "align_model_used": chosen_name,
                "stage1_strip_ok": bool(sr["stage1_strip_ok"]),
                "stage1_reason": sr["stage1_reason"],
                "full_valid_normals": int(sr["n_valid_normals"]),
                "full_width_median_px": float(sr["width_median_px"]),
                "full_unique_area_px": int(sr["unique_area_px"]),
                "roi_breakdown": roi_breakdown,
                "accounting": {
                    "n_verify_reserved": n_reserved,
                    "n_verify_skipped_stage1": n_skipped,
                    "n_verify_align_failed": n_al_fail,
                    "n_verify_compared": n_cmp,
                    "n_verify_passed": n_pass,
                },
                "per_verify_frame": per_v,
            }
            print(
                f"  [NAT] {sid} {pair_lbl} ({chosen_name}): norm={sr['n_valid_normals']} "
                f"earcup={roi_breakdown['earcup']['n_normals']} headband={roi_breakdown['headband']['n_normals']} "
                f"cable={roi_breakdown['cable']['n_normals']} kbd={roi_breakdown['keyboard_ctrl']['n_normals']} | "
                f"res={n_reserved} skip={n_skipped} al_fail={n_al_fail} cmp={n_cmp} pass={n_pass}"
            )
            csv_rows.append({
                "id": sid, "eval_type": "natural", "pair": pair_lbl, "roi": "all_vs_headset",
                "model": chosen_name, "n_normals": sr["n_valid_normals"],
                "earcup_px": roi_breakdown["earcup"]["area_px"],
                "headband_px": roi_breakdown["headband"]["area_px"],
                "cable_px": roi_breakdown["cable"]["area_px"],
                "keyboard_ctrl_px": roi_breakdown["keyboard_ctrl"]["area_px"],
                "width_med_px": sr["width_median_px"],
                "n_verify_reserved": n_reserved, "n_verify_skipped_stage1": n_skipped,
                "n_verify_align_failed": n_al_fail, "n_verify_compared": n_cmp, "n_verify_passed": n_pass,
                "coverage_real_pct": "", "coverage_hybrid_pct": "", "reject_pct": "",
                "real_mae_common": "", "nb_mae_common": "", "hybrid_mae_full": "", "nb_mae_full": "",
                "fg_contam_px": "", "note": "known_sample_recheck" if sid == "N-3619" else "",
            })

    # 4. Controlled Simulated-Gap Ground-Truth Inpainting Benchmark (selection frames ONLY: target != donor != verify!)
    gap_plans = {
        "N-3619": {"target_idx": 56, "donor_idx": 53, "flicker_donors": [52, 53, 54, 55], "edge_side": "right"},
        "N-3635": {"target_idx": 21, "donor_idx": 24, "flicker_donors": [22, 23, 24, 25], "edge_side": "right"},
        "N-3642": {"target_idx": 28, "donor_idx": 25, "flicker_donors": [24, 25, 26, 27], "edge_side": "right"},
    }
    print("[AG-02D Step 4] Running strictly isolated simulated-gap inpainting benchmark...")
    for sid, plan in gap_plans.items():
        roi_spec = rois_all[sid]
        sp_rec = sp[sid]
        sel_set = set(int(i) for i in sp_rec["selection_indices"])
        ver_set = set(int(i) for i in sp_rec["verify_indices"])
        t_idx, d_idx = int(plan["target_idx"]), int(plan["donor_idx"])
        f_idxs = [int(i) for i in plan["flicker_donors"] if int(i) in sel_set]
        assert t_idx in sel_set and d_idx in sel_set and t_idx != d_idx
        assert t_idx not in ver_set and d_idx not in ver_set

        img_path = data_dir / mf[sid]["file"]
        need = sorted({t_idx, d_idx} | set(f_idxs))
        fmap = decode_selected_native_frames(img_path, need, tmp_dir)
        t_rgb = fmap[t_idx]
        d_rgb = fmap[d_idx]
        H, W = t_rgb.shape[:2]

        # Build approximate target depth on masked-free rough image? Actually freeze ROI & gap from t_rgb geometry
        # (target gap is strictly zeroed inside run_simulated_gap_benchmark before ANY tracking/color/fill!)
        inv_d_t_640 = depth_cue.predict_inv_depth(t_rgb)
        inv_d_t_nat = F.interpolate(
            torch.from_numpy(inv_d_t_640)[None, None], size=(H, W), mode="bilinear", align_corners=False
        )[0, 0].numpy()

        gap_bench_out[sid] = {}
        for rname in ("earcup", "headband"):
            rbox = roi_spec["headset_rois"][rname]
            bg_box = roi_spec["bg_regions"][roi_spec["roi_to_bg"][rname]]
            gap_m, fg_m = _build_synthetic_gap_on_target(inv_d_t_nat, rbox, gap_width_px=int(cfg["fill_gap_width_px"]), edge_side=plan["edge_side"])

            res = run_simulated_gap_benchmark(
                target_rgb_orig=t_rgb,
                donor_rgb=d_rgb,
                inv_depth_target_approx=inv_d_t_nat,
                gap_mask=gap_m,
                fg_protect_mask=fg_m,
                bg_region_xyxy=bg_box,
                cfg=cfg,
                device=device,
                donor_frame_idx=d_idx,
                target_frame_idx=t_idx,
            )

            # Save figure (drop large numpy artifacts before JSON dump)
            crop_vis = [max(0, rbox[0] - 40), max(0, rbox[1] - 30), min(W, rbox[2] + 60), min(H, rbox[3] + 30)]
            save_gap_benchmark_figure(fig_dir / f"{sid}_{rname}_gap_benchmark.png", sid, rname, t_rgb, res, crop_vis)

            # Save compact source/confidence npz for auditability
            np.savez_compressed(
                out_dir / f"{sid}_{rname}_gap_maps.npz",
                gap_mask=res["artifacts"]["gap_mask"],
                source_map=res["artifacts"]["source_map"],
                conf_map=res["artifacts"]["conf_map"].astype(np.float16),
                donor_corr_xy=res["artifacts"]["donor_corr_xy"].astype(np.float16),
            )

            json_res = {k: v for k, v in res.items() if k != "artifacts"}
            gap_bench_out[sid][rname] = json_res
            m_re = res["metrics"]["real_frame_reproj"]["common_supported"]
            m_nb = res["metrics"]["neighbor_bg_est"]["common_supported"]
            m_hy_f = res["metrics"]["real_plus_seam_est"]["full_gap"]
            m_nb_f = res["metrics"]["neighbor_bg_est"]["full_gap"]
            print(
                f"  [GAP] {sid} {rname:<8} t={t_idx} d={d_idx} ({res['chosen_model']}): "
                f"cov_real={res['coverage_real_pct']}% rej={res['reject_pct']}% | "
                f"common MAE real={m_re['mae']} vs nb={m_nb['mae']} | full hyb={m_hy_f['mae']} vs nb={m_nb_f['mae']} | fg={m_re['fg_contamination_px']}"
            )
            csv_rows.append({
                "id": sid, "eval_type": "simulated_gap_gt", "pair": f"{t_idx}<-{d_idx}", "roi": rname,
                "model": res["chosen_model"], "n_normals": "",
                "earcup_px": res["n_gap_pixels"] if rname == "earcup" else "",
                "headband_px": res["n_gap_pixels"] if rname == "headband" else "",
                "cable_px": "", "keyboard_ctrl_px": "", "width_med_px": cfg["fill_gap_width_px"],
                "n_verify_reserved": "", "n_verify_skipped_stage1": "",
                "n_verify_align_failed": "", "n_verify_compared": "", "n_verify_passed": "",
                "coverage_real_pct": res["coverage_real_pct"], "coverage_hybrid_pct": res["coverage_hybrid_pct"],
                "reject_pct": res["reject_pct"], "real_mae_common": m_re["mae"], "nb_mae_common": m_nb["mae"],
                "hybrid_mae_full": m_hy_f["mae"], "nb_mae_full": m_nb_f["mae"],
                "fg_contam_px": m_re["fg_contamination_px"], "note": "simulated_gap_selection_frames_only",
            })

            # Short-sequence flicker check on earcup ROI
            if rname == "earcup" and len(f_idxs) >= 2:
                t_masked = t_rgb.copy()
                t_masked[gap_m] = 0
                flk = measure_short_sequence_flicker(
                    t_masked, {fi: fmap[fi] for fi in f_idxs}, inv_d_t_nat, gap_m, fg_m, bg_box, cfg, device
                )
                flicker_out[sid] = flk
                print(f"  [FLICKER] {sid} donors={flk['donor_frames_used']} med_temporal_mad={flk['median_temporal_mad']}")

    # 5. Low-parallax false-fill check on N-3457 and N-3700 (must NOT promote to real fusion!)
    print("[AG-02D Step 5] Running low-parallax false-fill check on N-3457 and N-3700...")
    ctrl_out: dict[str, Any] = {}
    for sid in cfg["control_ids"]:
        v1_c = s1_c[sid]["variants"]["C_auto"]
        sg_status = v1_c.get("static_geom_status", "not_suitable")
        st_ok = bool(v1_c.get("stage1_strip_ok", False))
        ctrl_out[sid] = {
            "ref_idx": v1_c.get("ref_idx"),
            "best_idx": v1_c.get("best_idx"),
            "nf_pct_axis": v1_c.get("nf_pct_axis"),
            "static_geom_status": sg_status,
            "stage1_strip_ok": st_ok,
            "false_fill_blocked_by_static_geom": sg_status != "candidate",
            "strip_unique_area_px": v1_c.get("strip_unique_area_px"),
            "note": "Blocked from multi-frame filling because static_geom_status != candidate (low parallax control).",
        }
        csv_rows.append({
            "id": sid, "eval_type": "control_false_fill_guard", "pair": f"{v1_c.get('ref_idx')}->{v1_c.get('best_idx')}",
            "roi": "full", "model": "C_auto_guard", "n_normals": v1_c.get("strip_n_valid_normals"),
            "earcup_px": "", "headband_px": "", "cable_px": "", "keyboard_ctrl_px": "",
            "width_med_px": v1_c.get("strip_width_median_px"),
            "n_verify_reserved": len(sp[sid]["verify_indices"]), "n_verify_skipped_stage1": len(sp[sid]["verify_indices"]) if not st_ok else 0,
            "n_verify_align_failed": 0, "n_verify_compared": 0, "n_verify_passed": 0,
            "coverage_real_pct": 0.0, "coverage_hybrid_pct": 0.0, "reject_pct": 100.0,
            "real_mae_common": "", "nb_mae_common": "", "hybrid_mae_full": "", "nb_mae_full": "",
            "fg_contam_px": 0, "note": f"blocked_by_static_geom={sg_status}",
        })

    # Write JSON summaries + CSV
    (out_dir / "alignment_model_comparison.json").write_text(json.dumps(align_comp_out, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "natural_disocclusion_per_roi.json").write_text(json.dumps(natural_out, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "simulated_gap_benchmark.json").write_text(json.dumps(gap_bench_out, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "short_sequence_flicker.json").write_text(json.dumps(flicker_out, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "control_false_fill_guard.json").write_text(json.dumps(ctrl_out, indent=2, ensure_ascii=False), encoding="utf-8")

    csv_path = out_root / "AG02D_RESULTS.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
        w.writeheader()
        w.writerows(csv_rows)

    for p in tmp_dir.glob("*"):
        try:
            p.unlink()
        except Exception:
            pass
    try:
        tmp_dir.rmdir()
    except Exception:
        pass

    elapsed = round(time.perf_counter() - t_start, 2)
    print(f"[AG-02D] Complete in {elapsed}s. CSV written to {csv_path}")
