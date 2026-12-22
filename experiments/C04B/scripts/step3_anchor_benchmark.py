"""C04B-02 Adaptive Anchor Benchmark (A0-A5) across 5 PLYs and viewports.

Evaluates:
- A0: fixed distance = 5.0
- A1: central 50% visible median depth (filtered finite, optional alpha>=0.05)
- A2: center * opacity * clamped projected area weighted median depth
- A3: dominant log-depth cluster weighted median
- A4: manual ground-truth subject ROI depth (upper reference)
- A5: foreground-biased dominant cluster with horizon-aware spatial prior (our design)
"""
from __future__ import annotations

import json
import math
import time
from typing import Dict, Any, Tuple

import numpy as np

from c04b_common import (
    DATA, LOGS, SAMPLES, VIEWPORTS, DEG, ensure_dirs,
    base_pose, project_point, view_tans, orbit_pose_around_point, camera_to_pixel, json_safe,
)

# Manual ground-truth subject ROI boxes in NDC (u, v) verified from base renders
A4_SUBJECT_ROIS = {
    "test_10_portrait": {"label": "人物面部与肩部", "u": (-0.10, 0.52), "v": (-0.30, 0.92)},
    "test_02_macro": {"label": "松针与水滴主体", "u": (-0.18, 0.25), "v": (-0.60, 0.72)},
    "06_architecture_blue_sky": {"label": "主建筑立面与塔楼", "u": (-0.52, 0.08), "v": (-0.82, 0.35)},
    "heic_landscape": {"label": "黑天鹅与中景树岛", "u": (-0.52, 0.35), "v": (-0.92, 0.30)},
    "heic_portrait": {"label": "河道皮划艇与近景水面", "u": (-0.25, 0.35), "v": (-0.95, -0.45)},
}


def weighted_median(values: np.ndarray, weights: np.ndarray) -> float:
    if len(values) == 0:
        return 5.0
    w = np.maximum(weights, 0.0)
    s = float(w.sum())
    if not math.isfinite(s) or s <= 0:
        return float(np.median(values))
    order = np.argsort(values)
    vs = values[order]
    ws = w[order]
    cdf = np.cumsum(ws) / s
    idx = int(np.searchsorted(cdf, 0.5))
    return float(vs[min(idx, len(vs) - 1)])


def visible_subset(pose, aspect, hf, xyz, alpha, scales):
    u, v, d = project_point(pose, aspect, hf, xyz)
    valid = (
        np.isfinite(u) & np.isfinite(v) & np.isfinite(d)
        & (d > 1e-4) & (np.abs(u) <= 1.0) & (np.abs(v) <= 1.0)
    )
    return {
        "mask": valid,
        "u": u[valid],
        "v": v[valid],
        "d": d[valid],
        "xyz": xyz[valid],
        "alpha": alpha[valid],
        "scales": scales[valid],
    }


def estimate_anchors(pose, aspect, hf, xyz, alpha, scales, sample_key: str) -> Dict[str, Dict[str, Any]]:
    vis = visible_subset(pose, aspect, hf, xyz, alpha, scales)
    u, v, d, a, sc = vis["u"], vis["v"], vis["d"], vis["alpha"], vis["scales"]
    tan_h, tan_v = view_tans(aspect, pose["fov"], hf)

    results = {}

    # A0: fixed distance = 5.0
    results["A0"] = {"depth": 5.0, "ms": 0.0, "count": len(d)}

    # A1: central 50% visible median (alpha >= 0.05)
    t0 = time.perf_counter()
    m1 = (np.abs(u) <= 0.5) & (np.abs(v) <= 0.5) & (a >= 0.05)
    if m1.sum() < 16:
        m1 = (np.abs(u) <= 0.5) & (np.abs(v) <= 0.5)
    z1 = float(np.median(d[m1])) if m1.any() else 5.0
    results["A1"] = {"depth": z1, "ms": (time.perf_counter() - t0) * 1000.0, "count": int(m1.sum())}

    # A2: center * opacity * clamped projected area weighted median
    t0 = time.perf_counter()
    m2 = a >= 0.05
    if m2.sum() < 16:
        m2 = np.ones_like(a, dtype=bool)
    u2, v2, d2, a2, sc2 = u[m2], v[m2], d[m2], a[m2], sc[m2]
    w_center = np.exp(-(u2 * u2 + v2 * v2) / (2.0 * 0.45 * 0.45))
    r3d = np.cbrt(np.maximum(sc2[:, 0] * sc2[:, 1] * sc2[:, 2], 1e-24))
    proj_area = (r3d / np.maximum(d2 * tan_v, 1e-4)) ** 2
    p10, p95 = np.quantile(proj_area, [0.10, 0.95])
    w_area = np.clip(proj_area, max(p10, 1e-12), max(p95, 1e-12))
    w2 = w_center * a2 * w_area
    z2 = weighted_median(d2, w2)
    results["A2"] = {"depth": z2, "ms": (time.perf_counter() - t0) * 1000.0, "count": int(m2.sum())}

    # A3: dominant depth layer clustering (log-depth weighted histogram mode in central 60%)
    t0 = time.perf_counter()
    m3 = (np.abs(u) <= 0.65) & (np.abs(v) <= 0.65) & (a >= 0.05)
    if m3.sum() < 24:
        m3 = a >= 0.05
    d3, a3 = d[m3], a[m3]
    u3, v3 = u[m3], v[m3]
    w3 = np.exp(-(u3 * u3 + v3 * v3) / (2.0 * 0.5 * 0.5)) * a3
    logd = np.log(np.maximum(d3, 1e-3))
    lo, hi = float(np.quantile(logd, 0.02)), float(np.quantile(logd, 0.98))
    if hi - lo < 1e-4:
        z3 = float(np.median(d3))
    else:
        nbins = 28
        hist, edges = np.histogram(logd, bins=nbins, range=(lo, hi), weights=w3)
        smooth = np.convolve(hist, [0.25, 0.5, 0.25], mode="same")
        peak_bin = int(np.argmax(smooth))
        c_lo = edges[max(0, peak_bin - 2)]
        c_hi = edges[min(nbins, peak_bin + 3)]
        in_c = (logd >= c_lo) & (logd <= c_hi)
        z3 = weighted_median(d3[in_c], w3[in_c]) if in_c.any() else weighted_median(d3, w3)
    results["A3"] = {"depth": z3, "ms": (time.perf_counter() - t0) * 1000.0, "count": int(m3.sum())}

    # A4: manual ground-truth subject ROI
    t0 = time.perf_counter()
    roi = A4_SUBJECT_ROIS[sample_key]
    m4 = (
        (u >= roi["u"][0]) & (u <= roi["u"][1])
        & (v >= roi["v"][0]) & (v <= roi["v"][1])
        & (a >= 0.08)
    )
    if m4.sum() < 8:
        m4 = (u >= roi["u"][0]) & (u <= roi["u"][1]) & (v >= roi["v"][0]) & (v <= roi["v"][1])
    # Use 35th percentile inside ROI so background gaps inside ROI box don't pull anchor back
    z4 = float(np.quantile(d[m4], 0.35)) if m4.any() else z3
    results["A4"] = {"depth": z4, "ms": (time.perf_counter() - t0) * 1000.0, "count": int(m4.sum())}

    # A5: Foreground-cluster anchor with horizon-aware spatial prior & valley segmentation
    # Groups contiguous occupied log-depth bins so sparse foregrounds separated by a depth gap
    # (e.g., macro pine needles over bokeh BG) are never crushed by edge smoothing or bokeh mass.
    t0 = time.perf_counter()
    m5 = (np.abs(u) <= 0.65) & (v >= -0.92) & (v <= 0.65) & (a >= 0.08)
    if m5.sum() < 24:
        m5 = a >= 0.05
    u5, v5, d5, a5 = u[m5], v[m5], d[m5], a[m5]
    # Mild downward shift (-0.18) avoids upper sky dominating landscape/portrait scenes
    w5 = np.exp(-((u5 * u5) / (2.0 * 0.48 * 0.48) + ((v5 + 0.18) ** 2) / (2.0 * 0.58 * 0.58))) * a5
    logd5 = np.log(np.maximum(d5, 1e-3))
    lo5, hi5 = float(np.quantile(logd5, 0.01)), float(np.quantile(logd5, 0.98))
    if hi5 - lo5 < 1e-4:
        z5 = float(np.median(d5))
    else:
        nbins = 24
        hist5, edges5 = np.histogram(logd5, bins=nbins, range=(lo5, hi5), weights=w5)
        cnt5, _ = np.histogram(logd5, bins=nbins, range=(lo5, hi5))
        total_w = float(hist5.sum())
        # Segment contiguous non-empty clusters (bin weight >= 0.4% of total_w)
        # Bridging single 1-bin dips if needed, keeping genuine >=2-bin depth valleys separate.
        occ = (hist5 >= 0.004 * total_w) if total_w > 0 else (cnt5 > 0)
        clusters = []
        b = 0
        while b < nbins:
            if not occ[b]:
                b += 1
                continue
            start = b
            while b < nbins and (occ[b] or (b + 1 < nbins and occ[b + 1])):
                b += 1
            end = b  # exclusive
            cw = float(hist5[start:end].sum())
            cc = int(cnt5[start:end].sum())
            clusters.append((start, end, cw, cc))
        chosen = None
        for cl in clusters:
            # First (nearest) cluster with >= 5% weight and >= 25 samples
            if total_w > 0 and cl[2] >= 0.05 * total_w and cl[3] >= 25:
                chosen = cl
                break
        if chosen is None and clusters:
            chosen = max(clusters, key=lambda c: c[2])
        if chosen is not None:
            c_lo5, c_hi5 = edges5[chosen[0]], edges5[chosen[1]]
            in_c5 = (logd5 >= c_lo5) & (logd5 <= c_hi5)
            # If the chosen cluster is broad (e.g. continuous landscape), refine around its weighted peak
            if in_c5.any():
                sub_ld = logd5[in_c5]
                sub_w = w5[in_c5]
                sub_d = d5[in_c5]
                if chosen[1] - chosen[0] > 6:
                    # Pick the closest prominent local peak (>= 35% of max peak) inside the broad cluster
                    sh, se = np.histogram(sub_ld, bins=12, weights=sub_w)
                    sm = np.convolve(sh, [0.25, 0.5, 0.25], mode="same")
                    max_s = float(sm.max())
                    pk = int(np.argmax(sm))
                    for bi in range(12):
                        l = sm[bi - 1] if bi > 0 else -1.0
                        r = sm[bi + 1] if bi + 1 < 12 else -1.0
                        if sm[bi] >= l and sm[bi] >= r and sm[bi] >= 0.35 * max_s:
                            pk = bi
                            break
                    p_lo, p_hi = se[max(0, pk - 2)], se[min(12, pk + 3)]
                    in_pk = (sub_ld >= p_lo) & (sub_ld <= p_hi)
                    z5 = weighted_median(sub_d[in_pk], sub_w[in_pk]) if in_pk.any() else weighted_median(sub_d, sub_w)
                else:
                    z5 = weighted_median(sub_d, sub_w)
            else:
                z5 = weighted_median(d5, w5)
        else:
            z5 = weighted_median(d5, w5)
    results["A5"] = {"depth": float(max(0.5, min(5000.0, z5))), "ms": (time.perf_counter() - t0) * 1000.0, "count": int(m5.sum())}

    return results


def f1_exact_fov(cam_meta, vp_w, vp_h):
    aspect = vp_w / vp_h
    hf = aspect > 1
    tan_v = min(math.tan(cam_meta["fov_y_deg"] * DEG * 0.5), math.tan(cam_meta["fov_x_deg"] * DEG * 0.5) / aspect)
    tan_h = tan_v * aspect
    return math.degrees(2.0 * math.atan(tan_h if hf else tan_v))


def eval_subject_drift(base, aspect, hf, vp_size, anchor_depth: float, gt_subject_3d: np.ndarray, yaw_deg: float = 2.0):
    anchor = np.array([0.0, 0.0, anchor_depth], dtype=np.float64)
    pose = orbit_pose_around_point(base, anchor, yaw_deg=yaw_deg, pitch_deg=0.0)
    p0 = camera_to_pixel(base, aspect, hf, gt_subject_3d, vp_size)
    p1 = camera_to_pixel(pose, aspect, hf, gt_subject_3d, vp_size)
    drift_px = math.hypot(p1["px"] - p0["px"], p1["py"] - p0["py"])
    return drift_px, drift_px / vp_size[0] * 100.0


def main() -> None:
    ensure_dirs()
    audit = json.loads((DATA / "c04b_inputs_audit.json").read_text(encoding="utf-8"))
    summary = {}
    md_lines = [
        "# C-04B-02 自适应锚点评测 (A0–A5)",
        "",
        "## 1. 桌面 1264×805 (F0 / F1_exact) 锚点深度与主体 ROI 漂移 (2° 环绕对照)",
        "",
        "| 样本 | 视口模式 | A0(固定5) | A1(中心中位) | A2(加权稳健) | A3(主层聚类) | A4(手工ROI参考) | A5(前景偏置主簇) | 2°环绕ROI漂移% (A0→A1→A3→A5) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]

    rng = np.random.default_rng(42)

    for key, rec in audit.items():
        npz = np.load(DATA / f"{key}_samples4096.npz")
        xyz, alpha, scales = npz["xyz"], npz["alpha"], npz["scales"]
        cam_meta = rec["camera"]
        summary[key] = {}

        for vp_name, vp_w, vp_h in [("desktop_1264x805", 1264, 805), ("oppo_360x792", 360, 792)]:
            aspect = vp_w / vp_h
            hf = aspect > 1.0
            for fov_tag, fov_val in [
                ("F0", round(cam_meta["fov_y_deg"], 2)),
                ("F1_exact", f1_exact_fov(cam_meta, vp_w, vp_h)),
            ]:
                if vp_name == "oppo_360x792" and fov_tag == "F1_exact":
                    continue
                bp = base_pose(fov_val, distance=5.0)
                est = estimate_anchors(bp, aspect, hf, xyz, alpha, scales, key)

                # Ground-truth subject 3D centroid at A4 depth along ROI center
                roi = A4_SUBJECT_ROIS[key]
                uc = 0.5 * (roi["u"][0] + roi["u"][1])
                vc = 0.5 * (roi["v"][0] + roi["v"][1])
                tan_h, tan_v = view_tans(aspect, fov_val, hf)
                z_a4 = est["A4"]["depth"]
                gt_3d = np.array([
                    -uc * z_a4 * tan_h,  # note: rightVec at yaw=-180 is [-1, 0, 0]
                    vc * z_a4 * tan_v,
                    z_a4,
                ], dtype=np.float64)

                # Stability test: 1024-pt subsampling CV + +/-1 deg pose perturbation
                boot = {k: [] for k in ("A1", "A2", "A3", "A5")}
                for _ in range(10):
                    sub = rng.choice(len(xyz), size=1024, replace=False)
                    eb = estimate_anchors(bp, aspect, hf, xyz[sub], alpha[sub], scales[sub], key)
                    for k in boot:
                        boot[k].append(eb[k]["depth"])
                stability = {
                    k: {"mean": float(np.mean(v)), "std": float(np.std(v)), "cv_pct": float(np.std(v) / max(1e-6, np.mean(v)) * 100.0)}
                    for k, v in boot.items()
                }

                # Evaluate 2-deg orbit subject drift for each anchor
                drifts = {}
                for ak in ("A0", "A1", "A2", "A3", "A4", "A5"):
                    dpx, dpct = eval_subject_drift(bp, aspect, hf, (vp_w, vp_h), est[ak]["depth"], gt_3d, yaw_deg=2.0)
                    drifts[ak] = {"px": round(dpx, 2), "pct_width": round(dpct, 3)}

                tag = f"{vp_name}_{fov_tag}"
                summary[key][tag] = {
                    "estimates": est,
                    "gt_subject_3d": gt_3d.tolist(),
                    "stability_1024": stability,
                    "drift_at_2deg": drifts,
                }
                if vp_name == "desktop_1264x805" or fov_tag == "F0":
                    md_lines.append(
                        f"| {key} | {vp_name}/{fov_tag} | {est['A0']['depth']:.2f} | {est['A1']['depth']:.2f} | "
                        f"{est['A2']['depth']:.2f} | {est['A3']['depth']:.2f} | {est['A4']['depth']:.2f} | "
                        f"{est['A5']['depth']:.2f} | "
                        f"{drifts['A0']['pct_width']:.2f}% → {drifts['A1']['pct_width']:.2f}% → {drifts['A3']['pct_width']:.2f}% → {drifts['A5']['pct_width']:.2f}% |"
                    )

    (DATA / "c04b02_anchor_benchmark.json").write_text(json.dumps(json_safe(summary), ensure_ascii=False, indent=2), encoding="utf-8")
    (LOGS / "c04b02_anchor_table.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print("\n".join(md_lines))


if __name__ == "__main__":
    main()
