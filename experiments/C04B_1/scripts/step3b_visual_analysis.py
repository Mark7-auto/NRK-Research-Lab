"""Step 3b: Compute visual metrics (new/total boundary, holes, ROI drift, local stretch, matched comparisons)
and generate comparison figures & worst-case gallery from JS-driven WebGL renders.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from c04b1_common import (
    A4_SUBJECT_ROIS, CROPS, DATA, FIGURES, RENDERS, SAMPLES,
    ensure_dirs, base_pose, camera_to_pixel, json_safe, view_tans,
)

FONT = "C:/Windows/Fonts/msyh.ttc"
try:
    F13 = ImageFont.truetype(FONT, 13)
    F14 = ImageFont.truetype(FONT, 14)
    F16 = ImageFont.truetype(FONT, 16)
    F20 = ImageFont.truetype(FONT, 20)
except Exception:
    F13 = F14 = F16 = F20 = ImageFont.load_default()


def luma(arr: np.ndarray) -> np.ndarray:
    return 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]


def laplacian(gray: np.ndarray) -> np.ndarray:
    g = np.pad(gray, 1, mode="edge")
    return g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:] - 4.0 * g[1:-1, 1:-1]


def grad_anisotropy_ratio(gray: np.ndarray) -> float:
    gx = np.abs(gray[:, 1:] - gray[:, :-1]).mean()
    gy = np.abs(gray[1:, :] - gray[:-1, :]).mean()
    return float(gx / max(gy, 1e-6))


def make_sheet(rows, path: Path, title: str, tile=(210, 462), label_h=56):
    if not rows:
        return
    nrows = len(rows)
    ncols = max(len(r[1]) for r in rows)
    W = 165 + ncols * tile[0]
    H = 44 + nrows * (tile[1] + label_h)
    im = Image.new("RGB", (W, H), (16, 18, 22))
    d = ImageDraw.Draw(im)
    d.text((12, 8), title, font=F20, fill=(242, 244, 248))
    for r_i, (r_label, items) in enumerate(rows):
        y = 44 + r_i * (tile[1] + label_h)
        d.text((10, y + 10), r_label, font=F16, fill=(255, 225, 140))
        for c_i, (lbl, fpath) in enumerate(items):
            x = 165 + c_i * tile[0]
            if Path(fpath).is_file():
                img = Image.open(fpath).convert("RGB")
                img.thumbnail(tile, Image.LANCZOS)
                im.paste(img, (x + (tile[0] - img.width) // 2, y + (tile[1] - img.height) // 2))
            d.rectangle([x, y, x + tile[0] - 1, y + tile[1] - 1], outline=(58, 62, 70))
            # Allow 2-line caption
            lines = str(lbl).split("\n")
            for li, ltxt in enumerate(lines[:2]):
                d.text((x + 5, y + tile[1] + 4 + li * 18), ltxt, font=F13, fill=(225, 228, 232))
    im.save(path)
    print("Saved figure:", path.name, im.size)


def compute_gt_3d(sample: str, fov_y_deg: float, vp_w: int, vp_h: int) -> np.ndarray:
    a4_bench = json.loads((DATA / "c04b1_inputs_audit.json").read_text(encoding="utf-8"))
    npz = np.load(DATA / f"{sample}_samples4096.npz")
    xyz, alpha = npz["xyz"], npz["alpha"]
    bp = base_pose(round(fov_y_deg, 2), distance=5.0)
    aspect = vp_w / vp_h
    hf = vp_w > vp_h
    from c04b1_common import project_point
    u, v, d = project_point(bp, aspect, hf, xyz)
    roi = A4_SUBJECT_ROIS[sample]
    m4 = np.isfinite(d) & (d > 1e-4) & (u >= roi["u"][0]) & (u <= roi["u"][1]) & (v >= roi["v"][0]) & (v <= roi["v"][1]) & (alpha >= 0.08)
    if m4.sum() < 8:
        m4 = np.isfinite(d) & (d > 1e-4) & (u >= roi["u"][0]) & (u <= roi["u"][1]) & (v >= roi["v"][0]) & (v <= roi["v"][1])
    z4 = float(np.quantile(d[m4], 0.35)) if m4.any() else 5.0
    uc = 0.5 * (roi["u"][0] + roi["u"][1])
    vc = 0.5 * (roi["v"][0] + roi["v"][1])
    th, tv = view_tans(aspect, bp["fov"], hf)
    return np.array([-uc * z4 * th, vc * z4 * tv, z4], dtype=np.float64)


def main() -> None:
    ensure_dirs()
    masks = json.loads((DATA / "c04b1_render_masks.json").read_text(encoding="utf-8"))
    audit = json.loads((DATA / "c04b1_inputs_audit.json").read_text(encoding="utf-8"))

    render_rows: List[Dict[str, Any]] = []
    worst_candidates: List[Tuple[str, float, Dict[str, Any]]] = []

    for vp_key in ("oppo_360x792", "mobile_412x915", "mobile_800x360", "desktop_1264x805_spot"):
        for sample, sdata in (masks.get(vp_key) or {}).items():
            items = sdata["items"]
            base_item = items[0]
            base_arr = np.asarray(Image.open(RENDERS / base_item["file"]).convert("RGB"), dtype=np.float32)
            H, W = base_arr.shape[:2]
            cen = (slice(int(H * 0.1), int(H * 0.9)), slice(int(W * 0.1), int(W * 0.9)))
            bgray = luma(base_arr)
            base_lap = float(np.var(laplacian(bgray)[cen]))
            base_aniso = grad_anisotropy_ratio(bgray[cen])
            base_edge = base_item["mask"]["boundaryExposedPct"]
            base_hole = base_item["mask"]["internalHolePct"]

            fov_y = audit[sample]["camera"]["fov_y_deg"]
            gt_3d = compute_gt_3d(sample, fov_y, W, H)
            aspect = W / H
            hf = W > H
            p0 = camera_to_pixel(base_item["pose"], aspect, hf, gt_3d, (W, H))

            for item in items:
                arr = np.asarray(Image.open(RENDERS / item["file"]).convert("RGB"), dtype=np.float32)
                gray = luma(arr)
                hf_ratio = float(np.var(laplacian(gray)[cen])) / max(base_lap, 1e-6)
                aniso_stretch = grad_anisotropy_ratio(gray[cen]) / max(base_aniso, 1e-6)
                m = item["mask"]
                p1 = camera_to_pixel(item["pose"], aspect, hf, gt_3d, (W, H))
                roi_drift_pct = math.hypot(p1["px"] - p0["px"], p1["py"] - p0["py"]) / max(W, H) * 100.0
                net_new_edge = m["boundaryExposedPct"] - base_edge
                net_new_hole = m["internalHolePct"] - base_hole
                row = {
                    "viewport": item["viewport"],
                    "sample": sample,
                    "name": item["name"],
                    "regime": item.get("regime", item.get("traj")),
                    "trajectory": item.get("traj") or item.get("trajectory"),
                    "direction": item.get("direction", "zero"),
                    "requested_parallax": item.get("requestedParallax", 0.0),
                    "capped_parallax": item.get("cappedParallax", 0.0),
                    "achieved_parallax": round(item.get("achievedParallax", 0.0), 6),
                    "over_cap_explore": item.get("overCapExplore", False),
                    "yaw_deg": round(item.get("yawDeg", 0.0), 4),
                    "pitch_deg": round(item.get("pitchDeg", 0.0), 4),
                    "translation_m": round(item.get("translationM", 0.0), 5),
                    "stop_reason": item.get("stopReason", ""),
                    "base_boundary_pct": round(base_edge, 3),
                    "boundary_exposed_pct": round(m["boundaryExposedPct"], 3),
                    "net_new_boundary_pct": round(net_new_edge, 3),
                    "newly_exposed_boundary_px_pct": round(m.get("newlyExposedBoundaryPct", 0.0), 3),
                    "internal_hole_pct": round(m["internalHolePct"], 3),
                    "net_new_hole_pct": round(net_new_hole, 3),
                    "semi_transparent_pct": round(m["semiTransparentPct"], 3),
                    "roi_drift_pct": round(roi_drift_pct, 3),
                    "hf_lap_var_ratio": round(hf_ratio, 3),
                    "grad_aniso_stretch": round(aniso_stretch, 3),
                    "file": item["file"],
                }
                render_rows.append(row)
                if vp_key == "oppo_360x792" and item["name"] != "base_zero" and row["trajectory"] != "T4_old_bug":
                    worst_candidates.append(("new_edge", row["newly_exposed_boundary_px_pct"], row))
                    worst_candidates.append(("hole", row["internal_hole_pct"], row))
                    worst_candidates.append(("roi_drift", row["roi_drift_pct"], row))

            # Build per-sample 360x792 8-dir overview sheet (base + 8 dirs T0 vs T4 @ 3%)
            if vp_key == "oppo_360x792":
                by_name = {r["name"]: r for r in render_rows if r["viewport"] == "oppo_360x792" and r["sample"] == sample}
                r_t0 = []
                r_t4 = []
                r_t0.append((f"0% zero\n边{base_edge:.1f}% 洞{base_hole:.2f}%", RENDERS / base_item["file"]))
                r_t4.append((f"0% zero\n边{base_edge:.1f}% 洞{base_hole:.2f}%", RENDERS / base_item["file"]))
                for d in ("h_right", "h_left", "v_up", "v_down", "diag_ur", "diag_ul", "diag_dr", "diag_dl"):
                    rr0 = by_name.get(f"T0_{d}_3pct")
                    rr4 = by_name.get(f"T4safe_{d}_3pct")
                    if rr0:
                        r_t0.append((
                            f"T0 {d} (实{rr0['achieved_parallax']*100:.2f}%)\n新增边{rr0['newly_exposed_boundary_px_pct']:.2f}% 漂{rr0['roi_drift_pct']:.1f}%",
                            RENDERS / rr0["file"],
                        ))
                    if rr4:
                        r_t4.append((
                            f"T4 {d} (实{rr4['achieved_parallax']*100:.2f}%)\n新增边{rr4['newly_exposed_boundary_px_pct']:.2f}% 漂{rr4['roi_drift_pct']:.1f}%",
                            RENDERS / rr4["file"],
                        ))
                make_sheet(
                    [("T0 基线 (6°)", r_t0), ("修正版 T4", r_t4)],
                    FIGURES / f"{sample}__360x792_8dir_T0_vs_T4.png",
                    f"{sample} · 360×792 竖屏八方向 3% 目标对比 (T0 vs C-04B.1 修正版 T4)",
                    tile=(156, 344),
                    label_h=46,
                )

    # Same-requested vs same-achieved comparison table on oppo_360x792
    oppo_rows = [r for r in render_rows if r["viewport"] == "oppo_360x792"]
    matched_summary = []
    for sample in SAMPLES:
        for d in ("h_right", "h_left", "v_up", "v_down", "diag_ur", "diag_ul", "diag_dr", "diag_dl"):
            for req in (0.02, 0.03):
                tag = f"{int(round(req*100))}pct"
                t0 = next((r for r in oppo_rows if r["sample"] == sample and r["name"] == f"T0_{d}_{tag}"), None)
                t4 = next((r for r in oppo_rows if r["sample"] == sample and r["name"] == f"T4safe_{d}_{tag}"), None)
                if not t0 or not t4:
                    continue
                # Find closest T4 render for T0's achieved parallax (within 15% relative or 0.35% abs)
                t4_pool = [r for r in oppo_rows if r["sample"] == sample and r["direction"] == d and r["regime"] == "adaptive_safe"]
                closest_t4 = min(t4_pool, key=lambda r: abs(r["achieved_parallax"] - t0["achieved_parallax"])) if t4_pool else None
                ach_diff = abs(t0["achieved_parallax"] - t4["achieved_parallax"])
                ach_match = ach_diff <= max(0.0025, 0.12 * max(t0["achieved_parallax"], t4["achieved_parallax"]))
                matched_summary.append({
                    "sample": sample,
                    "direction": d,
                    "requested": req,
                    "t0_achieved": t0["achieved_parallax"],
                    "t4_achieved": t4["achieved_parallax"],
                    "t0_new_edge": t0["newly_exposed_boundary_px_pct"],
                    "t4_new_edge": t4["newly_exposed_boundary_px_pct"],
                    "t0_roi_drift": t0["roi_drift_pct"],
                    "t4_roi_drift": t4["roi_drift_pct"],
                    "t0_hole": t0["internal_hole_pct"],
                    "t4_hole": t4["internal_hole_pct"],
                    "same_req_match_note": "matched" if ach_match else f"unmatched(T0={t0['achieved_parallax']*100:.2f}% vs T4={t4['achieved_parallax']*100:.2f}%)",
                    "closest_t4_for_t0_ach_name": closest_t4["name"] if closest_t4 else "",
                    "closest_t4_new_edge": closest_t4["newly_exposed_boundary_px_pct"] if closest_t4 else "",
                })

    # Build Spotcheck sheet for 412x915 and 800x360 + Worst-case / Old-T4 repro sheet
    spot_rows = []
    for vp_key, tile in [("mobile_412x915", (165, 366)), ("mobile_800x360", (260, 117))]:
        for sample in ("test_02_macro", "test_10_portrait", "heic_portrait", "heic_landscape"):
            if sample not in (masks.get(vp_key) or {}):
                continue
            by_n = {r["name"]: r for r in render_rows if r["viewport"] == vp_key and r["sample"] == sample}
            items_row = []
            for nm in ("base_zero", "T0_diag_ur_3pct", "T4safe_diag_ur_3pct", "T0_diag_dl_3pct", "T4safe_diag_dl_3pct", "T4clamped_overcap6_h_right"):
                rr = by_n.get(nm)
                if rr:
                    items_row.append((f"{nm.replace('_3pct','')}\n实{rr['achieved_parallax']*100:.2f}% 边{rr['boundary_exposed_pct']:.1f}%", RENDERS / rr["file"]))
            if items_row:
                spot_rows.append((f"{vp_key[7:]}\n{sample[:13]}", items_row))
    if spot_rows:
        make_sheet(spot_rows, FIGURES / "c04b1_mobile_viewports_spotcheck.png", "412×915 与 800×360 按风险抽查 (斜向与超上限限幅)", tile=(180, 320), label_h=46)

    # Worst-case + Old broken T4 repro gallery
    worst_edge = sorted([c for c in worst_candidates if c[0] == "new_edge"], key=lambda x: -x[1])[:4]
    worst_hole = sorted([c for c in worst_candidates if c[0] == "hole"], key=lambda x: -x[1])[:4]
    old_repro_row = []
    for sample, sdata in (masks.get("old_t4_repro") or {}).items():
        for it in sdata["items"]:
            mm = it["mask"]
            old_repro_row.append((
                f"旧bug {sample[:10]}\n{it['direction']} s={it['rotDeg']:.2f}° 边{mm['boundaryExposedPct']:.1f}%",
                RENDERS / it["file"],
            ))
    gallery_rows = [
        ("最大新增露底 Top4", [(f"{r['sample'][:11]} {r['name']}\n新增{r['newly_exposed_boundary_px_pct']:.2f}%", RENDERS / r["file"]) for _, _, r in worst_edge]),
        ("最大内部破洞 Top4", [(f"{r['sample'][:11]} {r['name']}\n洞{r['internal_hole_pct']:.3f}%", RENDERS / r["file"]) for _, _, r in worst_hole]),
    ]
    if old_repro_row:
        gallery_rows.append(("旧版T4问题点复现", old_repro_row[:6]))
    make_sheet(gallery_rows, FIGURES / "c04b1_worst_cases_and_old_repro.png", "C-04B.1 最差案例与旧版 T4 斜向/越限问题复现", tile=(220, 310), label_h=46)

    out_csv = DATA / "c04b1_webgl_render_metrics.csv"
    with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(render_rows[0].keys()))
        w.writeheader()
        w.writerows(render_rows)

    match_csv = DATA / "c04b1_same_req_and_matched_parallax.csv"
    with open(match_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(matched_summary[0].keys()))
        w.writeheader()
        w.writerows(matched_summary)

    print(f"Saved {len(render_rows)} WebGL render rows to {out_csv}")


if __name__ == "__main__":
    main()
