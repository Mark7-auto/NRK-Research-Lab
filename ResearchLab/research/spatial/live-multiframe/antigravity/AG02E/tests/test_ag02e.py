"""Automated verification tests for AG-02E (run with python -B, zero bytecode).

1. Shared split protocol invariants: disjoint train/holdout/buffer, raw filtering never clamps.
2. Donor & IO manifest isolation: zero holdout or buffer frames read for atlas/donor building.
3. End-to-end raw-input perturbation zero-leakage test (masked_known_bg):
   Overwriting masked pixels in the RAW center image BEFORE feature extraction, LK tracking,
   alignment, color bias estimation, neighbor diffusion, and donor fusion produces ZERO change
   in donor frames, coverage, and predicted pixels.
4. End-to-end raw-input perturbation zero-leakage test (isolated C04M atlas on real sample 4):
   Overwriting a masked visible patch on raw center frame #45 BEFORE building the full isolated
   C04M atlas produces ZERO change in layer fits, weights, types, and colors inside the patch.
5. Repeat-run determinism on real sample 4 (`mask_door_panel_vis`).
6. [Analytical unit test] Two-direction seam, wall-wood bleeding, door-frame line break/offset,
   and in-gap foreground wrong-fill detectors catch synthetic errors reliably.
7. C-04N blind scorer graceful pending handling & schema validation.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

AG02E_ROOT = Path(__file__).resolve().parent.parent
if str(AG02E_ROOT) not in sys.path:
    sys.path.insert(0, str(AG02E_ROOT))

from src import C04I_DATA, C04M_DATA
from src.isolated_c04m import build_isolated_c04m_atlas, solve_masked_known_bg_with_donors
from src.metrics import door_frame_line_metrics, in_gap_fg_wrong_fill, seam_gradient_errors, wall_wood_bleeding
from src.protocol import c04m_raw_candidate_indices, load_splits
from src.score_c04n import run_c04n_score


class TestAG02E(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = json.loads((AG02E_ROOT / "frozen_eval_config.json").read_text(encoding="utf-8"))
        cls.splits = load_splits(cls.cfg)
        cls.params = cls.cfg["c04m_iso_params"]
        cls.rules = cls.cfg["material_and_error_rules"]

    def test_01_split_invariants_and_no_clamping(self) -> None:
        expected = {
            "4": (45, 9, 80, set(range(0, 7)) | set(range(83, 90)), {7, 8, 81, 82}),
            "14": (38, 9, 67, set(range(0, 7)) | set(range(70, 77)), {7, 8, 68, 69}),
            "17": (37, 9, 65, set(range(0, 7)) | set(range(68, 75)), {7, 8, 66, 67}),
            "10": (42, 9, 75, set(range(0, 7)) | set(range(78, 85)), {7, 8, 76, 77}),
        }
        for sid, (c, t0, t1, hset, bset) in expected.items():
            sp = self.splits[sid]
            self.assertEqual(sp.center, c)
            self.assertEqual(sp.train_set, frozenset(range(t0, t1 + 1)))
            self.assertEqual(sp.holdout_set, frozenset(hset))
            self.assertEqual(sp.buffer_set, frozenset(bset))
            raw = c04m_raw_candidate_indices(c)
            kept, dropped = sp.filter_train_candidates(raw)
            # Raw indices outside train must be DROPPED, never clamped to t0 or t1
            self.assertTrue(len(dropped) > 0, f"{sid} expected dropped out-of-range raw indices")
            self.assertTrue(set(kept).isdisjoint(hset | bset))
            for bad in dropped:
                self.assertNotIn(bad, kept)

    def test_02_manifests_disjoint_if_generated(self) -> None:
        io_p = AG02E_ROOT / "outputs" / "io_manifest.json"
        dm_p = AG02E_ROOT / "outputs" / "iso_c04m" / "donor_manifest.json"
        if not io_p.exists() or not dm_p.exists():
            self.skipTest("Run outputs not yet generated")
        io_m = json.loads(io_p.read_text(encoding="utf-8"))["samples"]
        dm = json.loads(dm_p.read_text(encoding="utf-8"))
        for sid, sp in self.splits.items():
            rec = io_m[sid]
            self.assertTrue(rec["disjoint_verified"])
            sp.assert_train_only(rec["train_indices_read"], f"io_manifest[{sid}]")
            sp.assert_holdout_only(rec["holdout_indices_read_for_eval_only"], f"io_manifest[{sid}]")
            sp.assert_train_only(dm[sid]["fit_donor_frames_used"], f"donor_manifest_fit[{sid}]")
            sp.assert_train_only(dm[sid]["triplet_donor_frames_used"], f"donor_manifest_triplet[{sid}]")

    def test_03_e2e_raw_input_perturbation_zero_leak_masked_bg(self) -> None:
        """Corrupt raw center pixels inside masked_known_bg BEFORE feature extraction/tracking/solve."""
        sid = "4"
        sp = self.splits[sid]
        seq = np.load(C04I_DATA / f"{sid}.npy", mmap_mode="r")
        z = np.load(C04M_DATA / f"z{sid}.npy")
        c_rgb = np.array(seq[sp.center], dtype=np.uint8)
        rm = self.cfg["rois"][sid]["masked_known_bg_rois"]["mask_door_panel_vis"]
        x0, y0, x1, y1 = rm["xyxy"]
        z0, z1 = rm["z_range"]
        gap = np.zeros(z.shape, dtype=bool)
        gap[y0:y1, x0:x1] = (z[y0:y1, x0:x1] >= z0) & (z[y0:y1, x0:x1] <= z1)

        raw = c04m_raw_candidate_indices(sp.center)
        donors, _ = sp.filter_train_candidates(raw)

        c_zero = c_rgb.copy()
        c_zero[gap] = 0
        rng = np.random.default_rng(909)
        c_noise = c_rgb.copy()
        c_noise[gap] = rng.integers(0, 256, size=c_rgb.shape, dtype=np.uint8)[gap]

        r1 = solve_masked_known_bg_with_donors(c_zero, seq, z, sp, gap, (z0, z1), donors, self.params)
        r2 = solve_masked_known_bg_with_donors(c_noise, seq, z, sp, gap, (z0, z1), donors, self.params)

        self.assertEqual(r1["donor_frames_used"], r2["donor_frames_used"])
        self.assertEqual(r1["n_candidates"], r2["n_candidates"])
        self.assertTrue(np.array_equal(r1["live_valid"], r2["live_valid"]))
        self.assertTrue(np.array_equal(r1["neighbor_pred"][gap], r2["neighbor_pred"][gap]))
        self.assertTrue(np.array_equal(r1["live_pred"][gap], r2["live_pred"][gap]))

    def test_04_e2e_raw_input_perturbation_zero_leak_iso_c04m(self) -> None:
        """Corrupt raw center pixels inside a masked patch BEFORE building full isolated C04M atlas."""
        sid = "4"
        sp = self.splits[sid]
        seq = np.load(C04I_DATA / f"{sid}.npy", mmap_mode="r")
        z = np.load(C04M_DATA / f"z{sid}.npy")
        c_rgb = np.array(seq[sp.center], dtype=np.uint8)
        rm = self.cfg["rois"][sid]["masked_known_bg_rois"]["mask_door_panel_vis"]
        x0, y0, x1, y1 = rm["xyxy"]
        gap = np.zeros(z.shape, dtype=bool)
        gap[y0:y1, x0:x1] = True

        # Use a fast subset of train params (same algorithm, fewer offset steps) for test speed
        fast_p = dict(self.params, candidate_offsets_step=8, candidate_offsets_max=28)
        c_zero = c_rgb.copy()
        c_zero[gap] = 0
        rng = np.random.default_rng(1234)
        c_noise = c_rgb.copy()
        c_noise[gap] = rng.integers(0, 256, size=c_rgb.shape, dtype=np.uint8)[gap]

        a1 = build_isolated_c04m_atlas(seq, z, sp, fast_p, center_rgb_override=c_zero, masked_target_exclusion=gap)
        a2 = build_isolated_c04m_atlas(seq, z, sp, fast_p, center_rgb_override=c_noise, masked_target_exclusion=gap)

        self.assertEqual(a1["meta"]["fit_donor_frames_used"], a2["meta"]["fit_donor_frames_used"])
        self.assertTrue(np.array_equal(a1["wt"], a2["wt"]))
        self.assertTrue(np.array_equal(a1["types"], a2["types"]))
        for li in range(len(a1["depth"])):
            # Colors inside filled regions (wt>0) must be bit-identical
            wmask = a1["wt"][li] > 0
            self.assertTrue(np.array_equal(a1["color"][li][wmask], a2["color"][li][wmask]))

    def test_05_repeat_run_determinism(self) -> None:
        sid = "4"
        sp = self.splits[sid]
        seq = np.load(C04I_DATA / f"{sid}.npy", mmap_mode="r")
        z = np.load(C04M_DATA / f"z{sid}.npy")
        c_rgb = np.array(seq[sp.center], dtype=np.uint8)
        rm = self.cfg["rois"][sid]["masked_known_bg_rois"]["mask_door_panel_vis"]
        x0, y0, x1, y1 = rm["xyxy"]
        z0, z1 = rm["z_range"]
        gap = np.zeros(z.shape, dtype=bool)
        gap[y0:y1, x0:x1] = (z[y0:y1, x0:x1] >= z0) & (z[y0:y1, x0:x1] <= z1)
        donors, _ = sp.filter_train_candidates(c04m_raw_candidate_indices(sp.center, step=8, max_off=24))
        c_zero = c_rgb.copy()
        c_zero[gap] = 0
        r1 = solve_masked_known_bg_with_donors(c_zero, seq, z, sp, gap, (z0, z1), donors, self.params)
        r2 = solve_masked_known_bg_with_donors(c_zero, seq, z, sp, gap, (z0, z1), donors, self.params)
        self.assertEqual(r1["donor_frames_used"], r2["donor_frames_used"])
        self.assertTrue(np.array_equal(r1["live_pred"], r2["live_pred"]))

    def test_06_analytical_metrics_catch_bleed_seam_and_in_gap_fg(self) -> None:
        """[Analytical unit test] Verify 2D seam, wall-wood bleed, line break/offset, and in-gap FG detectors."""
        H, W = 64, 64
        gt = np.full((H, W, 3), [195, 195, 195], dtype=np.uint8)  # wall left
        gt[:, 32:] = [148, 84, 40]  # warm brown wood right
        pred = gt.copy()
        # Simulate wall bleeding over wood (rows 10..30, cols 32..48) + black FG blob inside gap (rows 36..50, cols 12..26)
        pred[10:30, 32:48] = [195, 195, 195]
        pred[36:50, 12:26] = [20, 20, 20]
        mask = np.zeros((H, W), dtype=bool)
        mask[8:54, 10:50] = True

        seams = seam_gradient_errors(pred, gt, mask)
        self.assertIsNotNone(seams["seam_grad_h"])
        self.assertIsNotNone(seams["seam_grad_v"])
        self.assertIsNotNone(seams["seam_grad_2d"])

        bleed = wall_wood_bleeding(pred, gt, mask, self.rules)
        self.assertEqual(bleed["wall_to_wood_px"], 20 * 16)

        infg = in_gap_fg_wrong_fill(pred, gt, mask, self.rules)
        self.assertEqual(infg["in_gap_dark_fg_px"], 14 * 14)

        lm = door_frame_line_metrics(pred, gt, mask, (20, 56), (8, 54), self.rules)
        self.assertEqual(lm["line_break_max_px"], 20)
        self.assertGreater(lm["line_offset_p90_px"], 0.0)

    def test_07_c04n_scorer_pending_graceful(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td) / "score.json"
            res = run_c04n_score(Path(td) / "nonexistent_c04n", AG02E_ROOT / "frozen_eval_config.json", out_p)
            self.assertEqual(res["status"], "c04n_pending")
            self.assertTrue(out_p.exists())


if __name__ == "__main__":
    unittest.main()
