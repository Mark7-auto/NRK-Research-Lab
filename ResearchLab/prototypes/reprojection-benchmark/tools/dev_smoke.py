import sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from b025.camera import make_geometry, lateral_pose, orbit_pose, anchor_depth, map_depth_to_z, parallax_baseline
from b025.synthetic import render_scene, target_gt, SCENES
from b025.algorithms import render_method
from b025.metrics import synthetic_metrics


def main():
    for name, w, h, vfov, desc in SCENES:
        src = render_scene(name, w, h, None, vfov)
        geom = src["geom"]
        z = src["depth"]
        anchor = anchor_depth(z)
        # quick baseline for lateral 2%
        pb = parallax_baseline(z, geom, 0.02)
        B = pb["baseline_x"] if pb else 0.05
        pose = lateral_pose(B) if pb else orbit_pose(4.0, anchor)
        gt = target_gt(name, w, h, pose, vfov)
        print(f"\n{name} {w}x{h} anchor={anchor:.3f} baseline={B:.4f} cls={gt['class_fractions']}")
        for m in ["P0", "P1", "P2", "P4", "P3", "P3_nocull"]:
            t0 = time.time()
            res = render_method(m, src["rgb"], z, geom, pose)
            dt = (time.time() - t0) * 1000
            met = synthetic_metrics(res, gt)
            print(
                f"  {m:9s} {dt:7.1f} ms mask={met['mask_iou_common']:.3f} "
                f"miss={met['common_visible_miss_rate']:.4f} wrong={met['wrong_coverage_fraction']:.3f} "
                f"psnr={met['psnr_common']:.2f} ssim={met['ssim_common']:.3f} "
                f"small={met['small_hole_fraction']:.4f} large={met['large_hole_fraction']:.4f}"
                + (f" lowconf={met.get('low_confidence_fraction', 0):.3f}" if "low_confidence_fraction" in met else "")
            )


if __name__ == "__main__":
    main()
