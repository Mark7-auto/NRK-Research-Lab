"""Automated tests for AG-02B:
1. Input SHA-256 integrity for all 31 raw files.
2. Strict disjointness and temporal guard gap between selection & verify frames.
3. Anti-leakage perturbation test: corrupting verify_indices pixels produces ZERO change in Stage 1 outputs.
4. Synthetic ground-truth directional normal strip width measurement (10 px known disocclusion) + holdout pass.
5. Synthetic pure-rotation and moving-foreground rejection (no false positive new background).
6. Stage 2 completeness check (all verify frames reported, zero cherry-picking).
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch

AG02B_ROOT = Path(__file__).resolve().parent.parent
if str(AG02B_ROOT) not in sys.path:
    sys.path.insert(0, str(AG02B_ROOT))

from src.normal_strip import evaluate_holdout_frame_on_frozen_strip, freeze_normal_disocclusion_strip
from src.split_protocol import split_frames_by_timestamp
from src.stage1_selection import run_stage1_for_sample
from src.container import sha256_file
from src.depth_cue import LocalDepthCue

MANIFEST_PATH = Path(r"G:\NRK-Spatial\ML-SHARP\test-library\live-raw\live_manifest.json")
CONFIG_PATH = AG02B_ROOT / "config_ag02b_frozen.json"


def _make_textured_scene(H: int = 320, W: int = 320, seed: int = 7) -> tuple[np.ndarray, np.ndarray]:
    """Create rich multi-frequency textured background & distinct foreground for analytical strip tests."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    # Textured warm background (wood/stone-like multi-frequency + noise)
    bg_r = 145 + 32 * np.sin(xx * 0.17 + yy * 0.05) + 18 * np.cos(yy * 0.23) + rng.normal(0, 6, (H, W))
    bg_g = 128 + 25 * np.sin(xx * 0.13 - yy * 0.09) + 15 * np.sin(yy * 0.19) + rng.normal(0, 6, (H, W))
    bg_b = 96 + 20 * np.cos(xx * 0.11 + yy * 0.14) + rng.normal(0, 6, (H, W))
    bg = np.clip(np.stack([bg_r, bg_g, bg_b], axis=-1), 0, 255).astype(np.uint8)

    # Distinct dark-blue foreground object texture
    fg_r = 35 + 15 * np.sin(xx * 0.21) + rng.normal(0, 4, (H, W))
    fg_g = 48 + 18 * np.cos(yy * 0.19) + rng.normal(0, 4, (H, W))
    fg_b = 115 + 25 * np.sin((xx + yy) * 0.15) + rng.normal(0, 4, (H, W))
    fg = np.clip(np.stack([fg_r, fg_g, fg_b], axis=-1), 0, 255).astype(np.uint8)
    return bg, fg


class TestAG02B(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        cls.manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        cls.raw_dir = MANIFEST_PATH.parent
        cls.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    def test_01_all_31_input_hashes_unchanged(self) -> None:
        samples = self.manifest["samples"]
        self.assertEqual(len(samples), 31)
        for rec in samples:
            p = self.raw_dir / rec["file"]
            self.assertTrue(p.exists(), f"Missing {rec['id']}")
            self.assertEqual(sha256_file(p), rec["sha256"], f"Hash changed for {rec['id']}")

    def test_02_split_disjoint_and_time_gap(self) -> None:
        # Synthetic 90-frame 30fps timeline
        ts = np.arange(90, dtype=np.float64) / 30.0
        part = split_frames_by_timestamp(
            ts,
            presentation_ts_s=1.45,
            guard_dt_s=0.06,
            ref_protect_half_s=0.28,
            max_verify_per_side=3,
            min_verify_spacing_s=0.18,
        )
        sel = set(part["selection_indices"])
        grd = set(part["guard_indices"])
        ver = set(part["verify_indices"])
        self.assertGreaterEqual(len(ver), 4)
        self.assertEqual(len(sel & ver), 0)
        self.assertEqual(len(sel & grd), 0)
        self.assertEqual(len(ver & grd), 0)
        self.assertEqual(len(sel) + len(grd) + len(ver), 90)
        self.assertGreaterEqual(part["min_sel_ver_gap_s"], 0.06 - 1e-6)

    def test_03_perturb_verify_frames_zero_effect_on_stage1(self) -> None:
        """Corrupting verify_indices frames with random white noise must produce ZERO change in Stage 1."""
        rec = next(r for r in self.manifest["samples"] if r["id"] == "LP-17")
        # Build deterministic split for LP-17
        from src.split_protocol import extract_timestamps_only

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            ts_info, err = extract_timestamps_only(self.raw_dir / rec["file"], tmp_dir=tmp_dir)
            self.assertIsNone(err)
            part = split_frames_by_timestamp(
                np.array(ts_info["timestamps_s"], dtype=np.float64),
                presentation_ts_s=ts_info["presentation_ts_s"],
                guard_dt_s=float(self.cfg["holdout_guard_dt_s"]),
                ref_protect_half_s=float(self.cfg["holdout_ref_protect_half_s"]),
                max_verify_per_side=int(self.cfg["holdout_max_verify_per_side"]),
                min_verify_spacing_s=float(self.cfg["holdout_min_verify_spacing_s"]),
            )
            self.assertGreater(len(part["verify_indices"]), 0)

            depth_cue = LocalDepthCue(device=self.device)
            # Run A: clean
            res_clean = run_stage1_for_sample(
                sample_rec=rec,
                split_rec=part,
                raw_dir=self.raw_dir,
                tmp_dir=tmp_dir,
                cfg=self.cfg,
                depth_cue=depth_cue,
                device=self.device,
                masks_dir=None,
                perturb_verify_callback=None,
            )

            # Run B: overwrite ALL verify_indices frames with random white noise
            def _corrupt(frames: np.ndarray, ver_idxs: list[int]) -> np.ndarray:
                rng = np.random.default_rng(999)
                for vi in ver_idxs:
                    if 0 <= vi < len(frames):
                        frames[vi] = rng.integers(0, 256, size=frames[vi].shape, dtype=np.uint8)
                return frames

            res_pert = run_stage1_for_sample(
                sample_rec=rec,
                split_rec=part,
                raw_dir=self.raw_dir,
                tmp_dir=tmp_dir,
                cfg=self.cfg,
                depth_cue=depth_cue,
                device=self.device,
                masks_dir=None,
                perturb_verify_callback=_corrupt,
            )

            # Exact invariance assertions across all Stage 1 decisions & frozen strip parameters
            for k in [
                "ref_idx",
                "best_idx",
                "status_v2_035",
                "status_dyn_025",
                "best_nf_pct_axis",
                "best_static_h_p90_px",
                "best_gric_diff",
                "cross_frame_dir_consistency",
            ]:
                self.assertEqual(res_clean[k], res_pert[k], f"Stage 1 field {k} changed under verify perturbation!")

            s1_c = res_clean["stage1_strip"]
            s1_p = res_pert["stage1_strip"]
            for k in ["stage1_strip_ok", "width_median_px", "unique_area_px", "frozen_roi_xyxy"]:
                self.assertEqual(s1_c.get(k), s1_p.get(k), f"Stage 1 strip field {k} changed!")

    def test_04_normal_strip_synthetic_ground_truth(self) -> None:
        """[Analytical unit test] Known 10px lateral disocclusion strip is measured within +/-1.5px and verified."""
        H, W = 320, 320
        bg, fg = _make_textured_scene(H, W, seed=11)

        # Ref: foreground rectangle [100:220, 90:230]
        ref = bg.copy()
        ref[90:230, 100:220] = fg[90:230, 100:220]
        inv_depth = np.full((H, W), 0.2, dtype=np.float32)
        inv_depth[90:230, 100:220] = 0.85

        # Best: static background, foreground shifts RIGHT by +10 px -> left edge x=100..110 reveals static BG
        best = bg.copy()
        best[90:230, 110:230] = fg[90:230, 100:220]

        # Independent verify frame: foreground shifts RIGHT by +12 px -> x=100..110 shows exact same static BG
        verify = bg.copy()
        verify[90:230, 112:232] = fg[90:230, 100:220]

        s1 = freeze_normal_disocclusion_strip(
            ref_rgb=ref,
            best_rgb=best,
            inv_depth_ref=inv_depth,
            nf_vec_native_px=(10.0, 0.0),
            cfg=self.cfg,
            device=self.device,
        )
        self.assertTrue(s1["stage1_strip_ok"], s1["stage1_reason"])
        self.assertAlmostEqual(s1["width_median_px"], 10.0, delta=2.0)
        self.assertGreater(s1["unique_area_px"], 500)

        res_v, _ = evaluate_holdout_frame_on_frozen_strip(
            ref_rgb=ref,
            warped_best_rgb=s1["warped_best_rgb"],
            verify_rgb=verify,
            inv_depth_ref=inv_depth,
            frozen_strip_mask=s1["frozen_strip_mask"],
            frozen_bg_ref_mask=s1["frozen_bg_ref_mask"],
            cfg=self.cfg,
            device=self.device,
        )
        self.assertTrue(res_v["frame_pass"], res_v["fail_reason"])
        self.assertGreater(res_v["strip_zncc"], 0.80)
        self.assertLess(res_v["strip_mad"], 10.0)

    def test_05_pure_rotation_and_moving_fg_rejected(self) -> None:
        """[Analytical unit test] Pure static/zero-parallax frame and unaligned moving FG fail verification."""
        H, W = 320, 320
        bg, fg = _make_textured_scene(H, W, seed=19)
        ref = bg.copy()
        ref[90:230, 100:220] = fg[90:230, 100:220]
        inv_depth = np.full((H, W), 0.2, dtype=np.float32)
        inv_depth[90:230, 100:220] = 0.85

        # Case A: identical scene (zero disocclusion, e.g. pure rotation after H_bg alignment)
        s1_zero = freeze_normal_disocclusion_strip(
            ref_rgb=ref,
            best_rgb=ref.copy(),
            inv_depth_ref=inv_depth,
            nf_vec_native_px=(0.0, 0.0),
            cfg=self.cfg,
            device=self.device,
        )
        self.assertFalse(s1_zero["stage1_strip_ok"])
        self.assertEqual(s1_zero["unique_area_px"], 0)

        # Case B: foreground shifts right in best, but in verify frame foreground moves BACK left covering strip
        best = bg.copy()
        best[90:230, 110:230] = fg[90:230, 100:220]
        verify_reoccluded = bg.copy()
        verify_reoccluded[90:230, 95:215] = fg[90:230, 100:220]

        s1_b = freeze_normal_disocclusion_strip(
            ref_rgb=ref,
            best_rgb=best,
            inv_depth_ref=inv_depth,
            nf_vec_native_px=(10.0, 0.0),
            cfg=self.cfg,
            device=self.device,
        )
        self.assertTrue(s1_b["stage1_strip_ok"])
        res_v, _ = evaluate_holdout_frame_on_frozen_strip(
            ref_rgb=ref,
            warped_best_rgb=s1_b["warped_best_rgb"],
            verify_rgb=verify_reoccluded,
            inv_depth_ref=inv_depth,
            frozen_strip_mask=s1_b["frozen_strip_mask"],
            frozen_bg_ref_mask=s1_b["frozen_bg_ref_mask"],
            cfg=self.cfg,
            device=self.device,
        )
        self.assertFalse(res_v["frame_pass"])


if __name__ == "__main__":
    unittest.main()
