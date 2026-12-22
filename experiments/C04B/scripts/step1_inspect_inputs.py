"""Step 1: Verify all 5 input PLYs, hashes, intrinsics, and structural summaries."""
from __future__ import annotations

import json
import math
import time
import numpy as np

from c04b_common import (
    DATA, LOGS, SAMPLES, ensure_dirs, sha256_file, load_ply,
    camera_fov_from_meta, extract_viewer_samples, base_pose, project_point,
)


def main() -> None:
    ensure_dirs()
    out = {}
    lines = ["# C-04B Step 1: 5-Sample Input Verification & Audit", ""]
    for key, spec in SAMPLES.items():
        ply = spec["ply"]
        assert ply.is_file(), f"Missing PLY: {ply}"
        sha = sha256_file(ply)
        assert sha == spec["expected_sha256"], f"SHA mismatch for {key}: {sha}"
        t0 = time.perf_counter()
        verts, meta = load_ply(ply, with_metadata=True)
        load_ms = (time.perf_counter() - t0) * 1000.0
        cam = camera_fov_from_meta(meta)
        samp = extract_viewer_samples(verts, 4096)

        # Full vertex finite/opacity/scale/depth stats
        xyz = np.column_stack([-verts["x"], -verts["y"], verts["z"]]).astype(np.float64)
        finite_xyz = np.isfinite(xyz).all(axis=1)
        op = verts["opacity"].astype(np.float64)
        posinf_op = int(np.isposinf(op).sum())
        neginf_op = int(np.isneginf(op).sum())
        nan_op = int(np.isnan(op).sum())
        from c04b_common import sigmoid_stable
        alpha = sigmoid_stable(op)
        scales = np.exp(np.clip(np.column_stack([verts["scale_0"], verts["scale_1"], verts["scale_2"]]).astype(np.float64), -25.0, 25.0))
        max_ax = scales.max(axis=1)
        min_ax = np.maximum(scales.min(axis=1), 1e-12)
        ratio = max_ax / min_ax

        # Sample visibility at nominal 1264x805 F0 (fov_y in horizontalFov=True) & native aspect
        vp_w, vp_h = 1264, 805
        bp = base_pose(cam["fov_y_deg"])
        u, v, d = project_point(bp, vp_w / vp_h, True, samp["xyz"])
        vis = (d > 1e-4) & (np.abs(u) <= 1.0) & (np.abs(v) <= 1.0)
        vis_d = d[vis]

        # Native image aspect visibility (vertical FOV)
        un, vn, dn = project_point(bp, cam["aspect"], False, samp["xyz"])
        vis_n = (dn > 1e-4) & (np.abs(un) <= 1.0) & (np.abs(vn) <= 1.0)
        vis_dn = dn[vis_n]

        rec = {
            "sample": key,
            "label": spec["label"],
            "backend": spec["backend"],
            "ply": str(ply),
            "file_size_bytes": meta["file_size"],
            "sha256": sha,
            "vertex_count": meta["vertex_count"],
            "data_offset": meta["data_offset"],
            "load_ms": round(load_ms, 2),
            "intrinsic": meta.get("intrinsic"),
            "extrinsic": meta.get("extrinsic"),
            "image_size": meta.get("image_size"),
            "disparity": meta.get("disparity"),
            "color_space": meta.get("color_space"),
            "version": meta.get("version"),
            "camera": cam,
            "stats": {
                "finite_xyz_count": int(finite_xyz.sum()),
                "opacity_posinf": posinf_op,
                "opacity_neginf": neginf_op,
                "opacity_nan": nan_op,
                "alpha_lt_005_pct": float((alpha < 0.05).mean() * 100.0),
                "alpha_lt_010_pct": float((alpha < 0.10).mean() * 100.0),
                "alpha_mean": float(alpha.mean()),
                "ratio_gt_20_pct": float((ratio > 20.0).mean() * 100.0),
                "min_axis_lt_1e4_pct": float((min_ax < 1e-4).mean() * 100.0),
                "max_axis_q50": float(np.median(max_ax)),
                "z_all_q05_q50_q95": [float(x) for x in np.quantile(xyz[:, 2], [0.05, 0.5, 0.95])],
                "sample_vis_desktop_f0_count": int(vis.sum()),
                "sample_vis_desktop_f0_depth_q25_q50_q75_q95": [float(x) for x in np.quantile(vis_d, [0.25, 0.5, 0.75, 0.95])],
                "sample_vis_native_count": int(vis_n.sum()),
                "sample_vis_native_depth_q25_q50_q75_q95": [float(x) for x in np.quantile(vis_dn, [0.25, 0.5, 0.75, 0.95])],
            },
        }
        out[key] = rec
        line = (
            f"- {key}: size={meta['file_size']:,} B, verts={meta['vertex_count']:,}, "
            f"img={cam['width']}x{cam['height']}, fx={cam['fx']:.2f}, fy={cam['fy']:.2f}, "
            f"fov_x={cam['fov_x_deg']:.2f}°, fov_y={cam['fov_y_deg']:.2f}°, "
            f"disp=[{meta['disparity'][0]:.4f}, {meta['disparity'][1]:.4f}], "
            f"native_z_q50={rec['stats']['sample_vis_native_depth_q25_q50_q75_q95'][1]:.2f} "
            f"(q25={rec['stats']['sample_vis_native_depth_q25_q50_q75_q95'][0]:.2f}, q95={rec['stats']['sample_vis_native_depth_q25_q50_q75_q95'][3]:.2f}), "
            f"alpha<0.05={rec['stats']['alpha_lt_005_pct']:.2f}%, ratio>20={rec['stats']['ratio_gt_20_pct']:.3f}%"
        )
        lines.append(line)
        print(line)

        # Save lightweight 4096-sample cache in C04B/data for fast iterative anchor/trajectory experiments
        np.savez_compressed(
            DATA / f"{key}_samples4096.npz",
            idx=samp["idx"],
            xyz=samp["xyz"],
            alpha=samp["alpha"],
            scales=samp["scales"],
            rgb=samp["rgb"],
        )

    (DATA / "c04b_inputs_audit.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    (LOGS / "step1_inputs_audit.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
