"""C-04B.1 Experiment 1:
1. Reproduce C-04B adaptive_safe @ 3% records: H 10/10, V 9/10, UR 2/5, DL 0/5.
2. Separately isolate 6 root causes across 4 quadrants + H/V:
   (a) Vertical parallax projection sign bug (du*dx + dv*dy vs du*dx - dv*dy)
   (b) Axis normalization & diagonal metric definitions (angle L2 vs unnormalized vs aspect-matched;
       NDC projection vs NDC 2-norm vs pixel diagonal / hypot(W,H))
   (c) Aspect ratio (1:1 vs 1264x805 vs 360x792)
   (d) Frustum retention & early stopping (visibility_or_crop_guard vs max_angle vs monotonic)
   (e) True directional asymmetry (+dir vs -dir on real PLYs vs mirror-symmetric synthetic dual-plane)
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Dict, Any, List, Tuple

import numpy as np

from c04b1_common import (
    C04B_RO, DATA, LOGS, SAMPLES, DEG, ALL_8_DIRECTIONS,
    ensure_dirs, ensure_sample_caches, base_pose, project_point, view_tans,
    estimate_a5_anchor, classify_scene_risk, build_pose, json_safe,
)


def prepare_robust(base: Dict[str, Any], aspect: float, hf: bool, xyz: np.ndarray, alpha: np.ndarray):
    u, v, d = project_point(base, aspect, hf, xyz)
    vis = (
        np.isfinite(u) & np.isfinite(v) & np.isfinite(d)
        & (d > 1e-4) & (np.abs(u) <= 1.0) & (np.abs(v) <= 1.0)
        & (alpha >= 0.03)
    )
    idx = np.nonzero(vis)[0]
    order = idx[np.argsort(d[idx], kind="stable")]
    layer = max(1, len(order) // 4)
    return {
        "idx": order,
        "xyz": xyz[order],
        "alpha": alpha[order],
        "u": u[order],
        "v": v[order],
        "d": d[order],
        "layer": layer,
        "aspect": aspect,
        "hf": hf,
    }


def measure_diag_variants(
    prep: Dict[str, Any],
    pose: Dict[str, Any],
    dir_vec: Tuple[float, float],
    vp_w: int,
    vp_h: int,
    sign_mode: str = "fixed",   # "orig_bug" | "fixed"
    norm_mode: str = "ndc_proj",  # "ndc_proj" | "ndc_norm" | "pixel_diag"
) -> Dict[str, Any]:
    u, v, d = project_point(pose, prep["aspect"], prep["hf"], prep["xyz"])
    in_frame = np.isfinite(u) & np.isfinite(v) & np.isfinite(d) & (d > 1e-4) & (np.abs(u) <= 1.0) & (np.abs(v) <= 1.0)
    n = len(prep["d"])
    layer = prep["layer"]
    idx = np.arange(n)
    near_mask = (idx < layer) & in_frame
    far_mask = (idx >= n - layer) & in_frame
    kept_pct = float(in_frame.mean() * 100.0) if n > 0 else 0.0
    crop_est_pct = 100.0 - kept_pct
    near_n = int(near_mask.sum())
    far_n = int(far_mask.sum())
    if near_n < 12 or far_n < 12:
        return {
            "valid": False, "parallax": 0.0, "signed_parallax": 0.0,
            "ndc_proj": 0.0, "ndc_norm": 0.0, "pixel_diag_pct": 0.0,
            "kept_pct": kept_pct, "crop_est_pct": crop_est_pct,
            "near_count": near_n, "far_count": far_n,
        }

    du = (u - prep["u"]) * 0.5
    dv = (v - prep["v"]) * 0.5
    dx_d, dy_d = dir_vec
    if abs(dy_d) < 1e-12:
        # Pure horizontal
        ex_img, ey_img = (1.0 if dx_d >= 0 else -1.0), 0.0
    elif abs(dx_d) < 1e-12:
        # Pure vertical: +pitch moves camera -up => far-near shifts -v when fixed; keep abs for vertical check
        ex_img, ey_img = 0.0, (-1.0 if sign_mode == "fixed" else 1.0) * (1.0 if dy_d >= 0 else -1.0)
    else:
        if sign_mode == "orig_bug":
            # Original C04B bug: dotted camera (yaw, pitch) directly with (du, dv), cancelling diagonal!
            ex_img, ey_img = dx_d, dy_d
        else:
            # Image-plane parallax direction for camera motion (+dx_d*right, -dy_d*up)
            nx, ny = dx_d, -dy_d
            nrm = math.hypot(nx, ny)
            ex_img, ey_img = nx / nrm, ny / nrm

    disp_proj = du * ex_img + dv * ey_img
    near_p = float(np.median(disp_proj[near_mask]))
    far_p = float(np.median(disp_proj[far_mask]))
    signed_proj = far_p - near_p
    ndc_proj = abs(signed_proj)

    du_med = float(np.median(du[far_mask]) - np.median(du[near_mask]))
    dv_med = float(np.median(dv[far_mask]) - np.median(dv[near_mask]))
    ndc_norm = math.hypot(du_med, dv_med)
    px_diag = math.hypot(du_med * vp_w, dv_med * vp_h)
    pixel_diag_pct = px_diag / math.hypot(vp_w, vp_h)

    if norm_mode == "ndc_norm":
        primary = ndc_norm
    elif norm_mode == "pixel_diag":
        primary = pixel_diag_pct
    else:
        primary = ndc_proj

    return {
        "valid": True,
        "parallax": primary,
        "signed_parallax": signed_proj,
        "ndc_proj": ndc_proj,
        "ndc_norm": ndc_norm,
        "pixel_diag_pct": pixel_diag_pct,
        "du_layer": du_med,
        "dv_layer": dv_med,
        "kept_pct": kept_pct,
        "crop_est_pct": crop_est_pct,
        "near_count": near_n,
        "far_count": far_n,
    }


def solve_variant(
    base: Dict[str, Any],
    prep: Dict[str, Any],
    dir_vec: Tuple[float, float],
    a5_depth: float,
    orbit_blend: float,
    target: float,
    vp_w: int,
    vp_h: int,
    max_s: float,
    min_kept: float,
    max_crop: float,
    sign_mode: str = "fixed",
    norm_mode: str = "ndc_proj",
    check_monotonic: bool = True,
) -> Dict[str, Any]:
    steps = [0.0]
    c = 0.02
    while c < max_s:
        steps.append(c)
        c *= 1.25
    steps.append(max_s)

    prev_s = 0.0
    prev_p = 0.0
    prev_m = measure_diag_variants(prep, base, dir_vec, vp_w, vp_h, sign_mode, norm_mode)
    stop_reason = "max_s"
    bracket = None

    for s in steps[1:]:
        pose, _ = build_pose("T4", s, base, dir_vec, a5_depth, orbit_blend)
        m = measure_diag_variants(prep, pose, dir_vec, vp_w, vp_h, sign_mode, norm_mode)
        if not m["valid"] or m["kept_pct"] < min_kept or m["crop_est_pct"] > max_crop:
            stop_reason = "visibility_or_crop_guard"
            break
        if check_monotonic and m["parallax"] + 1e-6 < prev_p:
            stop_reason = "non_monotonic_drop"
            break
        if m["parallax"] >= target:
            bracket = (prev_s, s)
            stop_reason = "target_reached"
            break
        prev_s, prev_p, prev_m = s, m["parallax"], m

    if bracket is not None:
        lo, hi = bracket
        for _ in range(24):
            mid = 0.5 * (lo + hi)
            pm, _ = build_pose("T4", mid, base, dir_vec, a5_depth, orbit_blend)
            mm = measure_diag_variants(prep, pm, dir_vec, vp_w, vp_h, sign_mode, norm_mode)
            if not mm["valid"] or mm["parallax"] < target:
                lo = mid
            else:
                hi = mid
        s_f = 0.5 * (lo + hi)
        pf, rot_f = build_pose("T4", s_f, base, dir_vec, a5_depth, orbit_blend)
        mf = measure_diag_variants(prep, pf, dir_vec, vp_w, vp_h, sign_mode, norm_mode)
        met = bool(mf["valid"] and abs(mf["parallax"] - target) <= 0.05 * target)
    else:
        s_f = prev_s
        pf, rot_f = build_pose("T4", s_f, base, dir_vec, a5_depth, orbit_blend)
        mf = prev_m
        met = False

    return {
        "s_deg": s_f,
        "rot_deg": rot_f,
        "achieved": mf["parallax"],
        "ndc_proj": mf["ndc_proj"],
        "ndc_norm": mf["ndc_norm"],
        "pixel_diag_pct": mf["pixel_diag_pct"],
        "du_layer": mf.get("du_layer", 0.0),
        "dv_layer": mf.get("dv_layer", 0.0),
        "kept_pct": mf["kept_pct"],
        "crop_est_pct": mf["crop_est_pct"],
        "target_met": met,
        "stop_reason": stop_reason,
    }


def make_symmetric_two_plane(z_fg: float = 20.0, z_bg: float = 100.0, aspect: float = 1264 / 805, hf: bool = True, fov: float = 28.0) -> Tuple[np.ndarray, np.ndarray]:
    """Perfect 4-quadrant mirror-symmetric scene (near 25% + mid 50% + far 25%) for unit symmetry check."""
    tan_h, tan_v = view_tans(aspect, fov, hf)
    pts, alp = [], []
    vals_fg = np.linspace(-0.75, 0.75, 8)   # 64 pts = 25%
    vals_bg = np.linspace(-0.75, 0.75, 8)   # 64 pts = 25%
    vals_mu = np.linspace(-0.75, 0.75, 16)
    vals_mv = np.linspace(-0.75, 0.75, 8)
    z_mid = 2.0 / (1.0 / z_fg + 1.0 / z_bg)
    for u in vals_fg:
        for v in vals_fg:
            pts.append([-u * z_fg * tan_h, v * z_fg * tan_v, z_fg])
            alp.append(0.95)
    for u in vals_mu:
        for v in vals_mv:
            pts.append([-u * z_mid * tan_h, v * z_mid * tan_v, z_mid])
            alp.append(0.95)
    for u in vals_bg:
        for v in vals_bg:
            pts.append([-u * z_bg * tan_h, v * z_bg * tan_v, z_bg])
            alp.append(0.95)
    return np.array(pts, dtype=np.float64), np.array(alp, dtype=np.float64)


def main() -> None:
    ensure_dirs()
    audit = ensure_sample_caches()

    # 1. Cross-check original C04B CSV read-only at adaptive_safe @ 3%
    c04b_csv = C04B_RO / "data" / "C04B_TRAJECTORY_GRID.csv"
    ro_counts: Dict[str, Tuple[int, int]] = {}
    if c04b_csv.exists():
        rows_ro = [
            r for r in csv.DictReader(c04b_csv.open(encoding="utf-8-sig"))
            if r["regime"] == "adaptive_safe" and float(r["target_parallax"]) == 0.03
        ]
        for d in ("h_right", "h_left", "v_up", "v_down", "diag_ur", "diag_dl"):
            sub = [r for r in rows_ro if r["direction"] == d]
            ro_counts[d] = (sum(1 for r in sub if r["target_met"] == "True"), len(sub))

    vp_w, vp_h = 1264, 805
    aspect = vp_w / vp_h
    hf = True

    # Ablation variants for factor decomposition
    variants = [
        ("V0_orig_bug", "orig_bug", "ndc_proj", vp_w, vp_h, True, "angle_l2"),
        ("V1_fix_sign_only", "fixed", "ndc_proj", vp_w, vp_h, True, "angle_l2"),
        ("V2_fix_sign_ndc_norm", "fixed", "ndc_norm", vp_w, vp_h, True, "angle_l2"),
        ("V3_fix_sign_pixel_diag", "fixed", "pixel_diag", vp_w, vp_h, True, "angle_l2"),
        ("V4_unnorm_axis_1_1", "fixed", "ndc_proj", vp_w, vp_h, True, "unnorm_1_1"),
        ("V5_aspect_matched_ndc45", "fixed", "ndc_proj", vp_w, vp_h, True, "aspect_ndc45"),
        ("V6_square_1to1_viewport", "fixed", "ndc_proj", 800, 800, True, "angle_l2"),
        ("V7_portrait_360x792", "fixed", "ndc_proj", 360, 792, True, "angle_l2"),
        ("V8_noguard_s12", "fixed", "ndc_proj", vp_w, vp_h, False, "angle_l2"),
    ]

    all_rows: List[Dict[str, Any]] = []
    pass_matrix: Dict[str, Dict[str, str]] = {}

    for vname, sign_mode, norm_mode, vw, vh, use_safe_guard, dir_scale in variants:
        vhf = vw > vh
        vaspect = vw / vh
        pass_matrix[vname] = {}
        by_dir: Dict[str, int] = {d[0]: 0 for d in ALL_8_DIRECTIONS}

        for key, rec in audit.items():
            npz = np.load(DATA / f"{key}_samples4096.npz")
            xyz, alpha, scales = npz["xyz"], npz["alpha"], npz["scales"]
            fov_f0 = round(rec["camera"]["fov_y_deg"], 2)
            base = base_pose(fov_f0, distance=5.0)
            a5 = estimate_a5_anchor(base, vaspect, vhf, xyz, alpha)
            risk = classify_scene_risk(base, vaspect, vhf, xyz, alpha, scales, a5)
            prep = prepare_robust(base, vaspect, vhf, xyz, alpha)
            tan_h, tan_v = view_tans(vaspect, fov_f0, vhf)

            max_s = risk["max_angle_deg"] if use_safe_guard else 12.0
            min_kept = risk["min_kept_pct"] if use_safe_guard else 50.0
            max_crop = risk["max_crop_pct"] if use_safe_guard else 50.0

            for dname, dvec_std, ax_mode in ALL_8_DIRECTIONS:
                if ax_mode == "diagonal" and dir_scale == "unnorm_1_1":
                    dvec = (math.copysign(1.0, dvec_std[0]), math.copysign(1.0, dvec_std[1]))
                elif ax_mode == "diagonal" and dir_scale == "aspect_ndc45":
                    # Choose angle ratio (tanH, tanV) so du/2 == dv/2 in NDC space
                    rx = math.copysign(tan_h, dvec_std[0])
                    ry = math.copysign(tan_v, dvec_std[1])
                    nrm = math.hypot(rx, ry)
                    dvec = (rx / nrm, ry / nrm)
                else:
                    dvec = dvec_std

                res = solve_variant(
                    base, prep, dvec, a5, risk["orbit_blend"], 0.03,
                    vw, vh, max_s, min_kept, max_crop, sign_mode, norm_mode,
                )
                if res["target_met"]:
                    by_dir[dname] += 1
                all_rows.append({
                    "variant": vname,
                    "sample": key,
                    "viewport": f"{vw}x{vh}",
                    "direction": dname,
                    "axis_mode": ax_mode,
                    "risk_tier": risk["risk_tier"],
                    **res,
                })

        pass_matrix[vname] = {d: f"{cnt}/5" for d, cnt in by_dir.items()}
        pass_matrix[vname]["H_total"] = f"{by_dir['h_right'] + by_dir['h_left']}/10"
        pass_matrix[vname]["V_total"] = f"{by_dir['v_up'] + by_dir['v_down']}/10"
        pass_matrix[vname]["DIAG4_total"] = f"{by_dir['diag_ur'] + by_dir['diag_ul'] + by_dir['diag_dr'] + by_dir['diag_dl']}/20"

    # Synthetic symmetric dual-plane 4-quadrant mirror verification
    sym_report = {}
    for vp_name, vw, vh in [("desktop_1264x805", 1264, 805), ("oppo_360x792", 360, 792)]:
        sym_xyz, sym_alp = make_symmetric_two_plane(20.0, 100.0, vw / vh, vw > vh, 28.0)
        b_sym = base_pose(28.0, distance=5.0)
        prep_sym = prepare_robust(b_sym, vw / vh, vw > vh, sym_xyz, sym_alp)
        quads = {}
        for dname, dvec, _ in ALL_8_DIRECTIONS[4:]:
            quads[dname] = solve_variant(b_sym, prep_sym, dvec, 20.0, 0.70, 0.03, vw, vh, 5.5, 90.0, 6.0, "fixed", "ndc_proj")
        s_vals = [q["s_deg"] for q in quads.values()]
        ach_vals = [q["achieved"] for q in quads.values()]
        crop_vals = [q["crop_est_pct"] for q in quads.values()]
        sym_report[vp_name] = {
            "quads": quads,
            "max_s_diff_deg": max(s_vals) - min(s_vals),
            "max_achieved_diff": max(ach_vals) - min(ach_vals),
            "max_crop_diff_pct": max(crop_vals) - min(crop_vals),
        }

    # Print per-sample V0 vs V1 vs V3 vs V7 diagonal highlights
    print("\n=== Per-sample Diagonal Details (V0_orig_bug -> V1_fix_sign_only -> V7_portrait_360x792) ===")
    for vn in ("V0_orig_bug", "V1_fix_sign_only", "V3_fix_sign_pixel_diag", "V7_portrait_360x792"):
        print(f"--- {vn} ---")
        for s in SAMPLES:
            sub = [r for r in all_rows if r["variant"] == vn and r["sample"] == s and r["axis_mode"] == "diagonal"]
            txt = " | ".join(
                f"{r['direction']}:{'OK' if r['target_met'] else 'NO'}({r['achieved']*100:.2f}%,s={r['s_deg']:.2f}°,crop={r['crop_est_pct']:.1f}%,{r['stop_reason']})"
                for r in sub
            )
            print(f"  {s[:16]:16s}: {txt}")

    out_csv = DATA / "c04b1_step1_decomposition.csv"
    with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)

    summary = {
        "c04b_readonly_csv_counts": ro_counts,
        "pass_matrix_target_3pct": pass_matrix,
        "symmetric_two_plane_4quad": sym_report,
    }
    (DATA / "c04b1_step1_decomposition.json").write_text(json.dumps(json_safe(summary), ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== Read-only C04B adaptive_safe @ 3% ===")
    print(ro_counts)
    print("\n=== Factor Ablation Pass Matrix (Target 3%) ===")
    for vn, pm in pass_matrix.items():
        print(f"{vn:24s} | H={pm['H_total']:5s} V={pm['V_total']:5s} UR={pm['diag_ur']} UL={pm['diag_ul']} DR={pm['diag_dr']} DL={pm['diag_dl']} | DIAG4={pm['DIAG4_total']}")
    print("\n=== Synthetic Symmetric 4-Quadrant Mirror Diff ===")
    for vp, sr in sym_report.items():
        print(f"{vp:18s} | max_s_diff={sr['max_s_diff_deg']:.2e}° | max_ach_diff={sr['max_achieved_diff']:.2e} | max_crop_diff={sr['max_crop_diff_pct']:.2e}%")


if __name__ == "__main__":
    main()
