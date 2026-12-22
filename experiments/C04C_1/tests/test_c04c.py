"""Targeted unit tests for C-04C color-seam repair guarantees."""
from __future__ import annotations

import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from c04c_common import verify_input_ply_hashes
from c04c_repair import (
    SRC_ORIGINAL, SRC_REPROJECTED, SRC_ESTIMATED, SRC_UNREPAIRED,
    P3HistoryCache, repair_frame,
)
from step2_gt_occlusion_bench import make_synthetic_scene, mask_and_synthesize_inputs


def test_lossless_bypass():
    gt_u8, z_near, _, _, _, _ = make_synthetic_scene()
    H, W = gt_u8.shape[:2]
    hole = np.zeros((H, W), dtype=bool)
    hole[80:120, 175:185] = True
    p0, blk, mag = mask_and_synthesize_inputs(gt_u8, hole)
    pose = {"position": {"x": 0, "y": 0, "z": 0}, "angles": {"x": 0, "y": -180, "z": 0}, "distance": 5, "fov": 25}
    res = repair_frame("P3", p0, blk, mag, pose, W, H, True, {"z_near": z_near, "aniso_max": np.ones((H, W), np.float32), "proj_rad": np.ones((H, W), np.float32)}, repair_enabled=False)
    assert np.array_equal(res["rgb_u8"], p0)
    print("PASS: test_lossless_bypass")


def test_dark_hair_protection_and_no_fg_bleed():
    gt_u8, z_near, fg_mask, dark_hair_mask, _, _ = make_synthetic_scene()
    H, W = gt_u8.shape[:2]
    hole = np.zeros((H, W), dtype=bool)
    hole[60:180, 175:185] = True  # 10px seam next to bright orange FG
    p0, blk, mag = mask_and_synthesize_inputs(gt_u8, hole)
    zm = z_near.copy()
    zm[hole] = 0.0
    dm = {"z_near": zm, "aniso_max": np.ones((H, W), np.float32), "proj_rad": np.ones((H, W), np.float32)}
    pose = {"position": {"x": 0, "y": 0, "z": 0}, "angles": {"x": 0, "y": -180, "z": 0}, "distance": 5, "fov": 25}
    r1 = repair_frame("P1", p0, blk, mag, pose, W, H, True, dm)
    r2 = repair_frame("P2_ext", p0, blk, mag, pose, W, H, True, dm)
    # Dark hair MUST stay bit-exact untouched!
    assert np.array_equal(r2["rgb_u8"][dark_hair_mask], gt_u8[dark_hair_mask])
    assert np.all(r2["source_map"][dark_hair_mask] == SRC_ORIGINAL)
    # P2_ext must beat P1 on GT MAE next to orange FG
    mae1 = float(np.abs(r1["rgb_u8"][hole].astype(np.float32) - gt_u8[hole].astype(np.float32)).mean())
    mae2 = float(np.abs(r2["rgb_u8"][hole].astype(np.float32) - gt_u8[hole].astype(np.float32)).mean())
    assert mae2 < mae1, f"Expected P2_ext MAE ({mae2:.2f}) < P1 MAE ({mae1:.2f})"
    print(f"PASS: test_dark_hair_protection_and_no_fg_bleed (P1 MAE={mae1:.2f}, P2_ext MAE={mae2:.2f})")


def test_p3_no_history_propagation_and_jump_invalidation():
    gt_u8, z_near, _, _, _, _ = make_synthetic_scene()
    H, W = gt_u8.shape[:2]
    dm = {"z_near": z_near, "aniso_max": np.ones((H, W), np.float32), "proj_rad": np.ones((H, W), np.float32)}
    cache = P3HistoryCache(jump_pos_m=0.5, jump_angle_deg=10.0)
    p0_pose = {"position": {"x": 0, "y": 0, "z": 0}, "angles": {"x": 0, "y": -180, "z": 0}, "distance": 5, "fov": 25}
    # Frame 0 clean center
    repair_frame("P3", gt_u8, gt_u8, gt_u8, p0_pose, W, H, True, dm, cache=cache, frame_idx=0, is_center_frame=True)
    # Frame 1 with hole -> estimated/reprojected pixels MUST NOT enter history reliable_mask!
    hole = np.zeros((H, W), dtype=bool)
    hole[80:140, 175:185] = True
    p0, blk, mag = mask_and_synthesize_inputs(gt_u8, hole)
    p1_pose = {"position": {"x": -0.05, "y": 0, "z": 0}, "angles": {"x": 0, "y": -180.5, "z": 0}, "distance": 5, "fov": 25}
    repair_frame("P3", p0, blk, mag, p1_pose, W, H, True, dm, cache=cache, frame_idx=1)
    assert len(cache.history) == 1
    assert not bool(cache.history[-1].reliable_mask[hole].any()), "Guessed pixels leaked into P3 history cache!"
    # Jump frame triggers cache invalidation
    jump_pose = {"position": {"x": 2.0, "y": 0, "z": 0}, "angles": {"x": 0, "y": -195.0, "z": 0}, "distance": 5, "fov": 25}
    r_jump = repair_frame("P3", p0, blk, mag, jump_pose, W, H, True, dm, cache=cache, frame_idx=2)
    assert r_jump["cache_invalidated"] is True
    assert cache.invalidations >= 1
    print("PASS: test_p3_no_history_propagation_and_jump_invalidation")


def test_ply_hashes_intact():
    h = verify_input_ply_hashes()
    assert len(h) == 5
    print("PASS: test_ply_hashes_intact (5/5)")


if __name__ == "__main__":
    test_lossless_bypass()
    test_dark_hair_protection_and_no_fg_bleed()
    test_p3_no_history_propagation_and_jump_invalidation()
    test_ply_hashes_intact()
    print("ALL C04C UNIT TESTS PASSED (4/4)")
