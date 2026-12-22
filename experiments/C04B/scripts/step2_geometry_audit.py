"""C04B-01 Camera Geometry Audit across 5 PLYs and 4 viewports (F0 / F1 / F2).

Compares:
- F0: Production behavior (PlyPreviewServer sends fov_y; SuperSplat sets horizontalFov = width > height without converting fov; panByPixels uses tan(fov/2)/height ignoring horizontalFov).
- F1: Axis-consistent from original intrinsics (matches original photo vertical FOV when aspect >= img_aspect or horizontal FOV when fitting, and fixes panByPixels to use tan_v).
- F2: Keeps initial F0 framing identical, fixes interaction scale (panByPixels uses tan_v) and decouples anchor/distance.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from c04b_common import (
    DATA, LOGS, SAMPLES, VIEWPORTS, DEG, ensure_dirs,
    base_pose, camera_to_pixel, project_point, view_tans,
)


def compute_view_params(mode: str, cam_meta: dict, vp_w: int, vp_h: int) -> dict:
    vp_aspect = vp_w / vp_h
    img_aspect = cam_meta["aspect"]
    horizontal_fov = vp_aspect > 1.0
    fov_y_img = cam_meta["fov_y_deg"]
    fov_x_img = cam_meta["fov_x_deg"]

    if mode == "F0":
        # Production: server always sends fov_y_deg (rounded 2 decimals like PlyPreviewServer.kt)
        fov = round(fov_y_img, 2)
        tan_h, tan_v = view_tans(vp_aspect, fov, horizontal_fov)
        pan_tan_v = math.tan(fov * DEG * 0.5)  # bug in F0 virtual-camera.js: ignores horizontalFov
    elif mode == "F1_contain":
        # Axis-consistent "contain" (no cropping of original photo along either axis):
        # ensure both vertical >= fov_y_img and horizontal >= fov_x_img
        # tan_v >= tan(fov_y_img/2) and tan_h = tan_v * vp_aspect >= tan(fov_x_img/2)
        tan_v_req = max(
            math.tan(fov_y_img * DEG * 0.5),
            math.tan(fov_x_img * DEG * 0.5) / vp_aspect,
        )
        tan_h_req = tan_v_req * vp_aspect
        fov = math.degrees(2.0 * math.atan(tan_h_req if horizontal_fov else tan_v_req))
        tan_h, tan_v = view_tans(vp_aspect, fov, horizontal_fov)
        pan_tan_v = tan_v
    elif mode == "F1_cover_fy":
        # Axis-consistent preserving vertical FOV = fov_y_img across all viewports
        # (matches PlyPreviewServer's original intent: vertical FOV = fov_y_img)
        tan_v_req = math.tan(fov_y_img * DEG * 0.5)
        tan_h_req = tan_v_req * vp_aspect
        fov = math.degrees(2.0 * math.atan(tan_h_req if horizontal_fov else tan_v_req))
        tan_h, tan_v = view_tans(vp_aspect, fov, horizontal_fov)
        pan_tan_v = tan_v
    elif mode == "F2":
        # Keep exact F0 initial framing, fix panByPixels vertical tan to tan_v
        fov = round(fov_y_img, 2)
        tan_h, tan_v = view_tans(vp_aspect, fov, horizontal_fov)
        pan_tan_v = tan_v
    else:
        raise ValueError(mode)

    eff_fov_x = math.degrees(2.0 * math.atan(tan_h))
    eff_fov_y = math.degrees(2.0 * math.atan(tan_v))
    return {
        "mode": mode,
        "viewport_size": [vp_w, vp_h],
        "vp_aspect": vp_aspect,
        "horizontalFov": horizontal_fov,
        "pose_fov_deg": fov,
        "eff_fov_x_deg": eff_fov_x,
        "eff_fov_y_deg": eff_fov_y,
        "tan_h": tan_h,
        "tan_v": tan_v,
        "pan_tan_v": pan_tan_v,
        "pan_ratio_actual_vs_world": pan_tan_v / tan_v,  # 1.0 means 100px drag moves world at anchor by exact 100px
        "fov_x_ratio_vs_photo": eff_fov_x / fov_x_img,
        "fov_y_ratio_vs_photo": eff_fov_y / fov_y_img,
    }


def main() -> None:
    ensure_dirs()
    audit = json.loads((DATA / "c04b_inputs_audit.json").read_text(encoding="utf-8"))
    modes = ["F0", "F1_cover_fy", "F1_contain", "F2"]
    results = []
    md_lines = [
        "# C-04B-01 摄影机几何审计（F0 / F1 / F2 × 5 样本 × 4 视口）",
        "",
        "| 样本 | 视口 | 方案 | horizontalFov | pose.fov | 实际水平FOV | 实际垂直FOV | 相对原片W/H比 | pan比例误差 | 可见采样数 | 初始裁切损失(相对原图视锥) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]

    for key, rec in audit.items():
        cam_meta = rec["camera"]
        samp_npz = np.load(DATA / f"{key}_samples4096.npz")
        xyz = samp_npz["xyz"]
        # Reference points strictly inside the photo's original pinhole frustum
        bp_img = base_pose(cam_meta["fov_y_deg"])
        ui, vi, di = project_point(bp_img, cam_meta["aspect"], False, xyz)
        in_photo = (di > 1e-4) & (np.abs(ui) <= 1.0) & (np.abs(vi) <= 1.0)
        photo_count = int(in_photo.sum())

        for vp_name, vp in VIEWPORTS.items():
            vp_w, vp_h = vp["width"], vp["height"]
            for mode in modes:
                vp_info = compute_view_params(mode, cam_meta, vp_w, vp_h)
                bp = base_pose(vp_info["pose_fov_deg"])
                u, v, d = project_point(bp, vp_info["vp_aspect"], vp_info["horizontalFov"], xyz)
                vis = (d > 1e-4) & (np.abs(u) <= 1.0) & (np.abs(v) <= 1.0)
                vis_in_photo = int((vis & in_photo).sum())
                photo_crop_pct = (1.0 - vis_in_photo / max(1, photo_count)) * 100.0

                # Measure interaction sensitivity: 100px drag pan error & 1deg yaw pixel shift
                # 100px pan at z=5 (or z_med) vs real projection shift:
                dist = 5.0
                upp_used = 2.0 * dist * vp_info["pan_tan_v"] / vp_h
                upp_true = 2.0 * dist * vp_info["tan_v"] / vp_h
                pan_100px_world = 100.0 * upp_used
                pan_100px_screen_px = pan_100px_world / upp_true

                # 1 deg yaw shift in screen width fraction
                yaw_1deg_frac = math.tan(1.0 * DEG) / (2.0 * vp_info["tan_h"])
                # 0.5 deg orbit around z_med vs z=5: compute parallax sensitivity
                row = {
                    "sample": key,
                    "viewport": vp_name,
                    "vp_w": vp_w,
                    "vp_h": vp_h,
                    "img_w": cam_meta["width"],
                    "img_h": cam_meta["height"],
                    "img_fov_x": round(cam_meta["fov_x_deg"], 3),
                    "img_fov_y": round(cam_meta["fov_y_deg"], 3),
                    **vp_info,
                    "visible_samples": int(vis.sum()),
                    "photo_samples": photo_count,
                    "photo_crop_pct": round(photo_crop_pct, 3),
                    "pan_100px_screen_px": round(pan_100px_screen_px, 2),
                    "yaw_1deg_width_pct": round(yaw_1deg_frac * 100.0, 3),
                }
                results.append(row)
                md_lines.append(
                    f"| {key} | {vp_w}×{vp_h} | {mode} | {vp_info['horizontalFov']} | "
                    f"{vp_info['pose_fov_deg']:.2f}° | {vp_info['eff_fov_x_deg']:.2f}° | {vp_info['eff_fov_y_deg']:.2f}° | "
                    f"{vp_info['fov_x_ratio_vs_photo']:.2f} / {vp_info['fov_y_ratio_vs_photo']:.2f} | "
                    f"{vp_info['pan_ratio_actual_vs_world']:.3f}× ({pan_100px_screen_px:.1f}px) | "
                    f"{vis.sum()} | {photo_crop_pct:.1f}% |"
                )

    (DATA / "c04b01_geometry_audit.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (LOGS / "c04b01_geometry_table.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(results)} rows to c04b01_geometry_audit.json")

    # Print key findings summary
    for key in audit:
        sub = [r for r in results if r["sample"] == key and r["mode"] in ("F0", "F1_cover_fy", "F1_contain", "F2")]
        print(f"\n=== {key} (img {sub[0]['img_w']}x{sub[0]['img_h']}, fov_x={sub[0]['img_fov_x']}°, fov_y={sub[0]['img_fov_y']}°) ===")
        for vp_name in VIEWPORTS:
            rows = [r for r in sub if r["viewport"] == vp_name]
            parts = [
                f"{r['mode']}:eff=({r['eff_fov_x_deg']:.1f}x{r['eff_fov_y_deg']:.1f}) pan={r['pan_100px_screen_px']:.1f}px crop={r['photo_crop_pct']:.1f}%"
                for r in rows
            ]
            print(f"  {vp_name:16s} | " + " ; ".join(parts))


if __name__ == "__main__":
    main()
