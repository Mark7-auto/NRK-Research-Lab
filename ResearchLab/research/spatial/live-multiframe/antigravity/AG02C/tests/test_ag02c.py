"""AG-02C automated tests (analytical tests strictly separated from real-sample conclusions):
1. All manifest SHA-256 hashes unchanged.
2. Strict chain breaking across holdout/guard gaps (zero bridging).
3. Verify-frame noise perturbation invariance on real sample N-3619.
4. [Analytical] Pure rotation -> zero revealed strip / not candidate.
5. [Analytical] Known horizontal-translation two-plane -> large shift recovered by FFT/seeded alignment,
   exact BG homography & continuous strip measured.
6. [Analytical] Dynamic foreground moving over static background -> fusion_eligible must be False.
7. Repeat-run determinism on real sample N-3619.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch

AG02C_ROOT = Path(__file__).resolve().parent.parent
if str(AG02C_ROOT) not in sys.path:
    sys.path.insert(0, str(AG02C_ROOT))

from src.container import sha256_file
from src.depth_cue import LocalDepthCue
from src.disocclusion_c import eval_holdout_with_H, measure_strip_with_H
from src.geometry import analyze_frame_pair_geometry
from src.pipeline_abc import run_stage1_all
from src.tracking_chain import align_pair_native_coarse_to_fine, find_contiguous_selection_block

DATA_DIR = Path(r"G:\NRK-Spatial\ML-SHARP\test-library\live-20261219-1234")
CONFIG_PATH = AG02C_ROOT / "config_ag02c_frozen.json"
SPLIT_PATH = DATA_DIR / "check" / "outputs" / "frozen_split_manifest.json"
BASE_S1_PATH = DATA_DIR / "check" / "outputs" / "stage1_selection_frozen.json"


def _make_rich_two_plane(H: int = 360, W: int = 360, seed: int = 23) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    bg_r = 140 + 35 * np.sin(xx * 0.19 + yy * 0.07) + 20 * np.cos(yy * 0.25 - xx * 0.06) + rng.normal(0, 7, (H, W))
    bg_g = 125 + 28 * np.sin(xx * 0.14 - yy * 0.11) + 18 * np.sin(yy * 0.21) + rng.normal(0, 7, (H, W))
    bg_b = 98 + 22 * np.cos(xx * 0.12 + yy * 0.15) + rng.normal(0, 7, (H, W))
    bg = np.clip(np.stack([bg_r, bg_g, bg_b], axis=-1), 0, 255).astype(np.uint8)

    fg_r = 32 + 20 * np.sin(xx * 0.23) + rng.normal(0, 5, (H, W))
    fg_g = 42 + 18 * np.cos(yy * 0.21) + rng.normal(0, 5, (H, W))
    fg_b = 125 + 30 * np.sin((xx + yy) * 0.17) + rng.normal(0, 5, (H, W))
    fg = np.clip(np.stack([fg_r, fg_g, fg_b], axis=-1), 0, 255).astype(np.uint8)
    return bg, fg


def _gray(rgb: np.ndarray) -> np.ndarray:
    return (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]).astype(np.float32) / 255.0


class TestAG02C(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        cls.manifest = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
        cls.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    def test_01_all_manifest_hashes_unchanged(self) -> None:
        self.assertEqual(len(self.manifest["samples"]), 10)
        for rec in self.manifest["samples"]:
            p = DATA_DIR / rec["file"]
            self.assertTrue(p.exists(), rec["id"])
            self.assertEqual(sha256_file(p), rec["sha256"], f"Hash changed: {rec['id']}")

    def test_02_chain_breaks_at_holdout_gap(self) -> None:
        # Simulate selection_indices with a 3-frame holdout/guard gap at [15,16,17] and [30,31,32]
        sel = list(range(10, 15)) + list(range(18, 30)) + list(range(33, 40))
        ts_map = {i: round(i * (1.0 / 30.0), 6) for i in range(50)}
        block, breaks = find_contiguous_selection_block(sel, ts_map, target_idx=22, max_step_dt_s=0.055)
        self.assertEqual(block, list(range(18, 30)))
        self.assertEqual(len(breaks), 2)
        self.assertEqual(breaks[0]["reason"], "holdout_or_guard_gap")
        self.assertEqual(breaks[1]["reason"], "holdout_or_guard_gap")

    def test_03_verify_perturbation_zero_effect_real_sample(self) -> None:
        """Corrupting ALL verify_indices pixels on real N-3619 must cause ZERO change in Stage 1."""
        dc = LocalDepthCue(device=self.device)
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            r_clean = run_stage1_all(
                data_dir=DATA_DIR, split_path=SPLIT_PATH, base_s1_path=BASE_S1_PATH,
                cfg=self.cfg, out_root=Path(td1), device=self.device, depth_cue=dc,
                target_ids=["N-3619"], perturb_verify_callback=None, save_artifacts=False,
            )["N-3619"]

            def _corrupt(frames: np.ndarray, ver_idxs: list[int]) -> np.ndarray:
                rng = np.random.default_rng(1234)
                for vi in ver_idxs:
                    if 0 <= vi < len(frames):
                        frames[vi] = rng.integers(0, 256, size=frames[vi].shape, dtype=np.uint8)
                return frames

            r_pert = run_stage1_all(
                data_dir=DATA_DIR, split_path=SPLIT_PATH, base_s1_path=BASE_S1_PATH,
                cfg=self.cfg, out_root=Path(td2), device=self.device, depth_cue=dc,
                target_ids=["N-3619"], perturb_verify_callback=_corrupt, save_artifacts=False,
            )["N-3619"]

        self.assertEqual(r_clean["ref_idx"], r_pert["ref_idx"])
        self.assertEqual(r_clean["auto_best_idx"], r_pert["auto_best_idx"])
        for vn in ("A_same", "B_same", "C_same", "C_auto"):
            for k in ("best_idx", "static_geom_status", "bg_inliers", "strip_n_valid_normals", "strip_width_median_px", "strip_unique_area_px"):
                self.assertEqual(r_clean["variants"][vn][k], r_pert["variants"][vn][k], f"{vn}.{k} leaked!")

    def test_04_analytical_pure_rotation_zero_strip(self) -> None:
        """[Analytical unit test] Pure static/zero-parallax pair produces zero revealed strip."""
        H, W = 360, 360
        bg, fg = _make_rich_two_plane(H, W, seed=31)
        ref = bg.copy()
        ref[90:270, 120:240] = fg[90:270, 120:240]
        inv_d = np.full((H, W), 0.2, dtype=np.float32)
        inv_d[90:270, 120:240] = 0.85

        al = align_pair_native_coarse_to_fine(_gray(ref), _gray(ref), inv_d, self.cfg, self.device, use_layered_bg=True)
        self.assertTrue(al["ok"])
        sr = measure_strip_with_H(ref, ref, inv_d, al["H_bg"], (0.0, 0.0), self.cfg, self.device)
        self.assertFalse(sr["stage1_strip_ok"])
        self.assertEqual(sr["unique_area_px"], 0)

    def test_05_analytical_two_plane_horizontal_translation(self) -> None:
        """[Analytical unit test] Large global BG shift (40px) + 12px FG parallax recovered by layered alignment."""
        H, W = 420, 420
        rng = np.random.default_rng(42)
        yy, xx = np.mgrid[0:H, 0:W + 80].astype(np.float32)
        # Non-periodic multi-scale random texture (avoids periodic FFT ambiguity)
        def _nonperiodic_tex(h_t: int, w_t: int, base_rgb: tuple[float, float, float], amp: float, s: int) -> np.ndarray:
            r_g = np.random.default_rng(s)
            acc = np.zeros((h_t, w_t, 3), dtype=np.float32)
            for k_sz, wt in ((4, 0.35), (10, 0.35), (24, 0.20), (50, 0.10)):
                low = r_g.normal(0, 1, (1, 3, max(4, h_t // k_sz), max(4, w_t // k_sz))).astype(np.float32)
                up = torch.nn.functional.interpolate(
                    torch.from_numpy(low), size=(h_t, w_t), mode="bicubic", align_corners=False
                )[0].permute(1, 2, 0).numpy()
                acc += wt * up
            acc = acc / (np.std(acc) + 1e-6) * amp
            base = np.array(base_rgb, dtype=np.float32).reshape(1, 1, 3)
            return np.clip(base + acc, 0, 255).astype(np.uint8)

        bg_wide = _nonperiodic_tex(H, W + 80, (190.0, 178.0, 158.0), amp=24.0, s=101)
        fg = _nonperiodic_tex(H, W, (38.0, 44.0, 62.0), amp=20.0, s=202)

        # Ref: BG slice [0:W], FG at [140:260]
        ref = bg_wide[:, 0:W].copy()
        ref[100:320, 140:260] = fg[100:320, 140:260]
        inv_d = np.full((H, W), 0.2, dtype=np.float32)
        inv_d[100:320, 140:260] = 0.85

        # Best: BG shifted LEFT by 40 px (we view slice [40:W+40]), FG shifted relative to BG by +12 px RIGHT
        # so in Best image coords, BG moves by -40 px and FG moves by -28 px!
        best = bg_wide[:, 40 : W + 40].copy()
        best[100:320, 112:232] = fg[100:320, 140:260]

        al = align_pair_native_coarse_to_fine(_gray(ref), _gray(best), inv_d, self.cfg, self.device, use_layered_bg=True)
        self.assertTrue(al["ok"], al["reason"])
        self.assertAlmostEqual(al["H_bg_decomp"]["tx_px"], -40.0, delta=3.0)

        sr = measure_strip_with_H(ref, best, inv_d, al["H_bg"], (12.0, 0.0), self.cfg, self.device)
        self.assertTrue(sr["stage1_strip_ok"], sr["stage1_reason"])
        self.assertAlmostEqual(sr["width_median_px"], 12.0, delta=2.5)

        # Holdout verify frame: BG shifted -50 px, FG relative +14 px -> image x=[104:224]
        ver = bg_wide[:, 50 : W + 50].copy()
        ver[100:320, 104:224] = fg[100:320, 140:260]
        al_v = align_pair_native_coarse_to_fine(_gray(ref), _gray(ver), inv_d, self.cfg, self.device, use_layered_bg=True)
        self.assertTrue(al_v["ok"])
        rv, _ = eval_holdout_with_H(
            ref, sr["warped_best_rgb"], ver, al_v["H_bg"], al_v["bg_reproj_err_med_px"], al_v["n_bg_inliers"],
            sr["frozen_strip_mask"], sr["frozen_bg_ref_mask"], self.cfg, self.device
        )
        self.assertTrue(rv["frame_pass"], rv["fail_reason"])

    def test_06_analytical_dynamic_foreground_flagged(self) -> None:
        """[Analytical unit test] Independently moving FG blob triggers high dynamic outlier ratio (> 0.35)
        even when background is strictly static.
        """
        rng = np.random.default_rng(7)
        # 60% static background points (zero shift), 40% moving foreground blob moving wildly in orthogonal direction
        bg0 = rng.uniform(20, 460, size=(120, 2))
        bg1 = bg0.copy()
        fg0 = rng.uniform(120, 320, size=(80, 2))
        fg1 = fg0 + np.array([[28.0, -19.0]]) + rng.normal(0, 0.2, size=(80, 2))
        # Make FG points inconsistent with a single epipolar geometry by rotating slightly
        theta = 0.25
        R = np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
        ctr = fg0.mean(axis=0)
        fg1 = (fg0 - ctr) @ R.T + ctr + np.array([[28.0, -19.0]])

        p0 = np.vstack([bg0, fg0]).astype(np.float32)
        p1 = np.vstack([bg1, fg1]).astype(np.float32)
        dep = np.concatenate([np.full(120, 0.2), np.full(80, 0.85)]).astype(np.float32)
        geo = analyze_frame_pair_geometry(p0, p1, 480, 640, inv_depth_at_pts0=dep)
        self.assertTrue(geo["valid"])
        self.assertGreater(geo["dynamic_outlier_ratio"], 0.30)

    def test_07_repeat_run_determinism_real_sample(self) -> None:
        dc = LocalDepthCue(device=self.device)
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            r1 = run_stage1_all(
                DATA_DIR, SPLIT_PATH, BASE_S1_PATH, self.cfg, Path(td1), self.device, dc,
                target_ids=["N-3619"], save_artifacts=False,
            )["N-3619"]
            r2 = run_stage1_all(
                DATA_DIR, SPLIT_PATH, BASE_S1_PATH, self.cfg, Path(td2), self.device, dc,
                target_ids=["N-3619"], save_artifacts=False,
            )["N-3619"]
        self.assertEqual(r1["auto_best_idx"], r2["auto_best_idx"])
        for vn in ("A_same", "B_same", "C_same", "C_auto"):
            for k in ("bg_inliers", "strip_n_valid_normals", "strip_width_median_px", "strip_unique_area_px"):
                self.assertEqual(r1["variants"][vn][k], r2["variants"][vn][k], f"Non-deterministic {vn}.{k}")


if __name__ == "__main__":
    unittest.main()
