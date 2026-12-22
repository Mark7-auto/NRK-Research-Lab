"""Automated tests for AG-02D:
1. All 10 manifest SHA-256 hashes unchanged.
2. Strict holdout isolation: target/donor/flicker indices strictly in selection_indices.
3. Target-gap random perturbation invariance: overwriting hidden target gap pixels produces
   ZERO change in alignment, color transfer, source_map, conf_map, and filled pixels.
4. Repeat-run determinism on real sample N-3619 (target=56, donor=53).
5. [Analytical] Two-plane gap benchmark with exposure shift verifies real donor > neighbor est
   and zero foreground contamination.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

AG02D_ROOT = Path(__file__).resolve().parent.parent
if str(AG02D_ROOT) not in sys.path:
    sys.path.insert(0, str(AG02D_ROOT))

from src.container import decode_selected_native_frames, sha256_file
from src.depth_cue import LocalDepthCue
from src.gap_inpainting import run_simulated_gap_benchmark
from src.runner import _build_synthetic_gap_on_target

DATA_DIR = Path(r"G:\NRK-Spatial\ML-SHARP\test-library\live-20261219-1234")
CONFIG_PATH = AG02D_ROOT / "config_ag02d_frozen.json"
ROIS_PATH = AG02D_ROOT / "frozen_rois.json"
SPLIT5_PATH = AG02D_ROOT.parent / "AG02C" / "outputs" / "frozen_split_5.json"


class TestAG02D(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        cls.rois = json.loads(ROIS_PATH.read_text(encoding="utf-8"))["samples"]
        cls.manifest = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))["samples"]
        cls.mf = {r["id"]: r for r in cls.manifest}
        cls.sp = json.loads(SPLIT5_PATH.read_text(encoding="utf-8"))["splits"]
        cls.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    def test_01_all_manifest_hashes_unchanged(self) -> None:
        self.assertEqual(len(self.manifest), 10)
        for rec in self.manifest:
            p = DATA_DIR / rec["file"]
            self.assertTrue(p.exists(), rec["id"])
            self.assertEqual(sha256_file(p), rec["sha256"], rec["id"])

    def test_02_selection_holdout_disjoint_for_gap_plans(self) -> None:
        plans = {
            "N-3619": (56, 53, [52, 53, 54, 55]),
            "N-3635": (21, 24, [22, 23, 24, 25]),
            "N-3642": (28, 25, [24, 25, 26, 27]),
        }
        for sid, (t_idx, d_idx, f_list) in plans.items():
            sel = set(int(i) for i in self.sp[sid]["selection_indices"])
            ver = set(int(i) for i in self.sp[sid]["verify_indices"])
            grd = set(int(i) for i in self.sp[sid]["guard_indices"])
            self.assertEqual(len(sel & ver), 0)
            self.assertEqual(len(sel & grd), 0)
            for x in [t_idx, d_idx] + f_list:
                self.assertIn(x, sel, f"{sid} frame {x} not in selection!")
                self.assertNotIn(x, ver, f"{sid} frame {x} leaked into verify!")

    def test_03_target_gap_perturbation_zero_effect_real_sample(self) -> None:
        """Corrupting hidden target-gap pixels on real N-3619 must produce ZERO change in solve/fill."""
        sid = "N-3619"
        t_idx, d_idx = 56, 53
        with tempfile.TemporaryDirectory() as td:
            fmap = decode_selected_native_frames(DATA_DIR / self.mf[sid]["file"], [t_idx, d_idx], Path(td))
        t_rgb, d_rgb = fmap[t_idx], fmap[d_idx]
        H, W = t_rgb.shape[:2]
        dc = LocalDepthCue(device=self.device)
        inv_d = F.interpolate(torch.from_numpy(dc.predict_inv_depth(t_rgb))[None, None], (H, W), mode="bilinear", align_corners=False)[0, 0].numpy()

        rbox = self.rois[sid]["headset_rois"]["earcup"]
        bg_box = self.rois[sid]["bg_regions"]["bg_wood_board"]
        gap_m, fg_m = _build_synthetic_gap_on_target(inv_d, rbox, gap_width_px=22, edge_side="right")

        r_clean = run_simulated_gap_benchmark(
            t_rgb, d_rgb, inv_d, gap_m, fg_m, bg_box, self.cfg, self.device, d_idx, t_idx, perturb_gap_callback=None
        )

        def _corrupt(img: np.ndarray, mask: np.ndarray) -> np.ndarray:
            out = img.copy()
            rng = np.random.default_rng(777)
            noise = rng.integers(0, 256, size=out.shape, dtype=np.uint8)
            out[mask] = noise[mask]
            return out

        r_pert = run_simulated_gap_benchmark(
            t_rgb, d_rgb, inv_d, gap_m, fg_m, bg_box, self.cfg, self.device, d_idx, t_idx, perturb_gap_callback=_corrupt
        )

        for k in ("chosen_model", "chosen_bg_inliers", "chosen_reproj_med_px", "color_transfer", "n_real_filled_pixels", "n_seam_est_pixels", "n_rejected_pixels"):
            self.assertEqual(r_clean[k], r_pert[k], f"Target gap leaked into {k}!")
        self.assertTrue(np.array_equal(r_clean["artifacts"]["source_map"], r_pert["artifacts"]["source_map"]))
        self.assertTrue(np.array_equal(r_clean["artifacts"]["conf_map"], r_pert["artifacts"]["conf_map"]))
        self.assertTrue(np.array_equal(r_clean["artifacts"]["img_real"][gap_m], r_pert["artifacts"]["img_real"][gap_m]))
        self.assertTrue(np.array_equal(r_clean["artifacts"]["img_hybrid"][gap_m], r_pert["artifacts"]["img_hybrid"][gap_m]))

    def test_04_repeat_run_determinism_real_sample(self) -> None:
        sid = "N-3619"
        t_idx, d_idx = 56, 53
        with tempfile.TemporaryDirectory() as td:
            fmap = decode_selected_native_frames(DATA_DIR / self.mf[sid]["file"], [t_idx, d_idx], Path(td))
        t_rgb, d_rgb = fmap[t_idx], fmap[d_idx]
        H, W = t_rgb.shape[:2]
        dc = LocalDepthCue(device=self.device)
        inv_d = F.interpolate(torch.from_numpy(dc.predict_inv_depth(t_rgb))[None, None], (H, W), mode="bilinear", align_corners=False)[0, 0].numpy()
        gap_m, fg_m = _build_synthetic_gap_on_target(inv_d, self.rois[sid]["headset_rois"]["earcup"], 22, "right")
        bg_box = self.rois[sid]["bg_regions"]["bg_wood_board"]

        r1 = run_simulated_gap_benchmark(t_rgb, d_rgb, inv_d, gap_m, fg_m, bg_box, self.cfg, self.device, d_idx, t_idx)
        r2 = run_simulated_gap_benchmark(t_rgb, d_rgb, inv_d, gap_m, fg_m, bg_box, self.cfg, self.device, d_idx, t_idx)
        self.assertEqual(r1["chosen_model"], r2["chosen_model"])
        self.assertEqual(r1["chosen_bg_inliers"], r2["chosen_bg_inliers"])
        self.assertEqual(r1["metrics"], r2["metrics"])

    def test_05_analytical_real_donor_beats_neighbor_with_exposure_shift(self) -> None:
        """[Analytical unit test] On textured background with 1.15x exposure shift, real donor reproj
        beats neighbor color estimation and causes zero foreground contamination.
        """
        H, W = 380, 380
        rng = np.random.default_rng(501)
        acc = np.zeros((H, W + 40, 3), dtype=np.float32)
        for k, wt in ((4, 0.35), (10, 0.35), (24, 0.20), (48, 0.10)):
            low = rng.normal(0, 1, (1, 3, max(4, H // k), max(4, (W + 40) // k))).astype(np.float32)
            acc += wt * F.interpolate(torch.from_numpy(low), size=(H, W + 40), mode="bicubic", align_corners=False)[0].permute(1, 2, 0).numpy()
        acc = acc / (np.std(acc) + 1e-6) * 28.0
        bg_wide = np.clip(np.array([175, 160, 138], dtype=np.float32) + acc, 0, 255).astype(np.uint8)

        target = bg_wide[:, :W].copy()
        donor = np.clip(bg_wide[:, 24 : W + 24].astype(np.float32) * 0.88 + 6.0, 0, 255).astype(np.uint8)
        gap_m = np.zeros((H, W), dtype=bool)
        gap_m[120:260, 160:182] = True
        fg_m = np.zeros((H, W), dtype=bool)
        fg_m[120:260, 100:156] = True
        inv_d = np.full((H, W), 0.2, dtype=np.float32)
        inv_d[fg_m] = 0.85

        res = run_simulated_gap_benchmark(
            target, donor, inv_d, gap_m, fg_m, [0, 0, W, H], self.cfg, self.device, 2, 1
        )
        m_re = res["metrics"]["real_frame_reproj"]["common_supported"]
        m_nb = res["metrics"]["neighbor_bg_est"]["common_supported"]
        self.assertGreater(res["coverage_real_pct"], 90.0)
        self.assertEqual(m_re["fg_contamination_px"], 0)
        self.assertLess(m_re["mae"], m_nb["mae"])


if __name__ == "__main__":
    unittest.main()
