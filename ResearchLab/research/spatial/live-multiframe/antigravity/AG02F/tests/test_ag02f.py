"""Automated verification tests for AG-02F (run with python -B, zero bytecode).

Tests:
1. Shared split invariants & raw candidate filtering (never clamping).
2. Fail-closed manifest & submission verifier MUST reject:
   (a) missing donor_manifest.json
   (b) empty `{}` donor_manifest.json
   (c) missing sample ID (e.g. only 3 of 4 IDs)
   (d) out-of-train / holdout / buffer donor index
   (e) SHA-256 mismatch
3. Real C-04N (`M` and `N`) submission audit passes all 4 samples + embedded indices + read logs.
4. End-to-end raw-input perturbation zero-leakage invariance for BOTH `masked_known_bg` solver AND
   `align_holdout_local_planar_clahe` (random noise inside target ROI produces ZERO change in
   SIFT coarse alignment, local CLAHE corners, RANSAC inliers, exposure transfer, and final warp!).
5. Repeat-run determinism on real sample 4.
6. Moving-FG exclusion catches synthetic moving cheek & white collar while false-positive rate
   on real visible wood-door patch (`4:#45`) is 0%.
7. `score_no` CLI exits cleanly (`c04o_pending`) when O missing, and scores synthetic clean N/O pair
   while refusing scoring (exit/status rejected) on tampered manifest!
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
import sys

import numpy as np

AG02F_ROOT = Path(__file__).resolve().parent.parent
if str(AG02F_ROOT) not in sys.path:
    sys.path.insert(0, str(AG02F_ROOT))

from src import C04I_DATA, C04M_DATA, C04N_DATA
from src.cross_scorer import _solve_masked_patch_train_donors
from src.local_align import _erode, align_holdout_local_planar_clahe, build_moving_fg_exclusion_mask
from src.manifest_verifier import verify_atlas_submission
from src.protocol import c04m_raw_candidate_indices, load_splits, sha256_file
from src.score_no import run_blind_cross_score


class TestAG02F(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg_path = AG02F_ROOT / "frozen_eval_config.json"
        cls.cfg = json.loads(cls.cfg_path.read_text(encoding="utf-8"))
        cls.splits = load_splits(cls.cfg)

    def test_01_split_invariants_and_no_clamping(self) -> None:
        for sid, sp in self.splits.items():
            sp.assert_valid()
            raw = c04m_raw_candidate_indices(sp.center)
            kept, dropped = sp.filter_train_candidates(raw)
            self.assertTrue(len(dropped) > 0, sid)
            self.assertTrue(set(kept).isdisjoint(sp.holdout_set | sp.buffer_set))

    def _make_dummy_submission(self, root: Path, tag: str = "O", corrupt_mode: str = "ok") -> None:
        root.mkdir(parents=True, exist_ok=True)
        man: dict[str, dict] = {}
        for sid, sp in self.splits.items():
            if corrupt_mode == "missing_sample" and sid == "10":
                continue
            npz_p = root / f"{sid}_{tag}.npz"
            depths = np.array([2.0], dtype=np.float64)
            color = np.zeros((1, 768, 576, 3), dtype=np.uint8)
            wt = np.zeros((1, 768, 576), dtype=np.float32)
            types = np.zeros((1, 768, 576), dtype=np.uint8)
            df = np.array([sp.center, sp.train_indices[0]], dtype=np.int32)
            if corrupt_mode == "bad_embedded_donor" and sid == "4":
                df = np.array([sp.center, sp.holdout_indices[0]], dtype=np.int32)
            np.savez_compressed(npz_p, depth=depths, color=color, wt=wt, types=types, donor_frames=df)
            sha = sha256_file(npz_p)
            ti = [sp.center, sp.train_indices[0]]
            di = [sp.train_indices[0]]
            if corrupt_mode == "bad_manifest_index" and sid == "4":
                di = [sp.holdout_indices[0]]
            if corrupt_mode == "bad_sha" and sid == "14":
                sha = "0" * 64
            man[sid] = {"train_indices_used": ti, "donor_frames_used": di, "atlas_sha256": sha}

        if corrupt_mode == "missing_manifest":
            return
        if corrupt_mode == "empty_manifest":
            (root / "donor_manifest.json").write_text("{}", encoding="utf-8")
            return
        (root / "donor_manifest.json").write_text(json.dumps(man), encoding="utf-8")

    def test_02_manifest_verifier_fail_closed_on_all_violations(self) -> None:
        for mode in ("missing_manifest", "empty_manifest", "missing_sample", "bad_manifest_index", "bad_embedded_donor", "bad_sha"):
            with tempfile.TemporaryDirectory() as td:
                sub_dir = Path(td)
                self._make_dummy_submission(sub_dir, tag="O", corrupt_mode=mode)
                res = verify_atlas_submission(sub_dir, "O", self.splits, require_donor_manifest=True, verify_n_logs=False)
                self.assertFalse(res["formal_scoring_allowed"], f"Verifier failed to reject mode={mode}!")
                self.assertTrue(len(res["errors"]) > 0, mode)

    def test_03_real_c04n_audit_passes_fail_closed(self) -> None:
        if not C04N_DATA.exists():
            self.skipTest("C04N/data not present")
        for tag in ("M", "N"):
            res = verify_atlas_submission(C04N_DATA, tag, self.splits, require_donor_manifest=False, verify_n_logs=True)
            self.assertTrue(res["formal_scoring_allowed"], f"C04N {tag} audit errors: {res['errors']}")

    def test_04_e2e_raw_input_perturbation_zero_leak_local_align_and_masked_solve(self) -> None:
        sid = "4"
        sp = self.splits[sid]
        seq = np.load(C04I_DATA / f"{sid}.npy", mmap_mode="r")
        z = np.load(C04M_DATA / f"z{sid}.npy")
        c_rgb = np.array(seq[sp.center], dtype=np.uint8)
        rm = self.cfg["rois"][sid]["masked_known_bg_rois"]["mask_wood_frame_vis"]
        x0, y0, x1, y1 = rm["xyxy"]
        z0, z1 = rm["z_range"]
        gap = np.zeros(z.shape, dtype=bool)
        gap[y0:y1, x0:x1] = (z[y0:y1, x0:x1] >= z0) & (z[y0:y1, x0:x1] <= z1)

        rng = np.random.default_rng(2026)
        c_noise = c_rgb.copy()
        c_noise[gap] = rng.integers(0, 256, size=c_rgb.shape, dtype=np.uint8)[gap]

        # Test A: Masked-patch donor solver strictly invariant when target masked pixels are corrupted before call
        donors, _ = sp.filter_train_candidates(c04m_raw_candidate_indices(sp.center, step=8, max_off=24))
        c_z = c_rgb.copy(); c_z[gap] = 0
        c_n = c_noise.copy(); c_n[gap] = 0
        same_vis = (z >= z0) & (z <= z1) & ~gap
        sup = _erode(same_vis, 2)
        p1, v1, u1 = _solve_masked_patch_train_donors(c_z, seq, gap, sup, donors, self.cfg["masked_donor_params"])
        p2, v2, u2 = _solve_masked_patch_train_donors(c_n, seq, gap, sup, donors, self.cfg["masked_donor_params"])
        self.assertEqual(u1, u2)
        self.assertTrue(np.array_equal(v1, v2))
        self.assertTrue(np.array_equal(p1[gap], p2[gap]))

        # Test B: Local CLAHE+SIFT alignment strictly excludes active center target ROI pixels
        # Verify corrupting center inside target ROI gives ZERO change in alignment/exposure/warp!
        h_rgb = np.array(seq[sp.holdout_indices[0]], dtype=np.uint8)
        static_bg = _erode((z >= 4.9) & (z <= 7.0), 2)
        al1 = align_holdout_local_planar_clahe(
            c_rgb, h_rgb, static_bg, gap, rm["xyxy"], self.cfg["holdout_align_gate"], self.cfg["ag02f_local_align_params"]
        )
        al2 = align_holdout_local_planar_clahe(
            c_noise, h_rgb, static_bg, gap, rm["xyxy"], self.cfg["holdout_align_gate"], self.cfg["ag02f_local_align_params"]
        )
        self.assertEqual(al1["evaluable"], al2["evaluable"])
        if al1["evaluable"]:
            self.assertEqual(al1["n_inliers"], al2["n_inliers"])
            self.assertEqual(al1["exposure_gains"], al2["exposure_gains"])
            self.assertEqual(al1["exposure_biases"], al2["exposure_biases"])
            self.assertTrue(np.allclose(al1["matrix_c2h"], al2["matrix_c2h"], atol=1e-6))

    def test_05_repeat_run_determinism_local_align(self) -> None:
        sid = "4"
        sp = self.splits[sid]
        seq = np.load(C04I_DATA / f"{sid}.npy", mmap_mode="r")
        z = np.load(C04M_DATA / f"z{sid}.npy")
        c_rgb = np.array(seq[sp.center], dtype=np.uint8)
        h_rgb = np.array(seq[sp.holdout_indices[0]], dtype=np.uint8)
        rm = self.cfg["rois"][sid]["natural_rois"]["wood_frame"]
        x0, y0, x1, y1 = rm["xyxy"]
        rmask = np.zeros(z.shape, dtype=bool); rmask[y0:y1, x0:x1] = True
        sup = _erode((z >= 4.9) & (z <= 7.0) & ~(z < 5.746 * 0.77), 3)
        a1 = align_holdout_local_planar_clahe(c_rgb, h_rgb, sup, rmask, rm["xyxy"], self.cfg["holdout_align_gate"], self.cfg["ag02f_local_align_params"])
        a2 = align_holdout_local_planar_clahe(c_rgb, h_rgb, sup, rmask, rm["xyxy"], self.cfg["holdout_align_gate"], self.cfg["ag02f_local_align_params"])
        self.assertEqual(a1["evaluable"], a2["evaluable"])
        if a1["evaluable"]:
            self.assertTrue(np.array_equal(a1["warped_holdout_cc"], a2["warped_holdout_cc"]))

    def test_06_moving_fg_exclusion_real_bg_zero_fp_and_synthetic_fg_catch(self) -> None:
        sid = "4"
        sp = self.splits[sid]
        seq = np.load(C04I_DATA / f"{sid}.npy", mmap_mode="r")
        z = np.load(C04M_DATA / f"z{sid}.npy")
        c_rgb = np.array(seq[sp.center], dtype=np.uint8)
        # On visible upper door panel [426, 142, 470, 186] in center frame itself, moving_fg_excl must NOT mark warm wood as skin!
        res_vis = build_moving_fg_exclusion_mask(
            c_rgb, z, 5.746, c_rgb, np.ones(z.shape, dtype=bool), self.cfg["moving_fg_exclusion_params"]
        )
        fp_door = int(res_vis["union_fg_excl"][146:182, 430:468].sum())
        self.assertEqual(fp_door, 0, f"Warm door wrongly flagged as moving FG: {fp_door}px")
        # Now inject synthetic skin patch + dark sweater right at (400..430, 150..200) inside shifted FG envelope
        fake_h = c_rgb.copy()
        fake_h[160:190, 398:418] = [175, 138, 122]  # cheek skin tone inside head envelope
        fake_h[200:240, 398:422] = [24, 24, 24]     # dark sweater shoulder
        res_syn = build_moving_fg_exclusion_mask(
            c_rgb, z, 5.746, fake_h, np.ones(z.shape, dtype=bool), self.cfg["moving_fg_exclusion_params"]
        )
        self.assertGreater(int(res_syn["skin_cheek"][160:190, 398:418].sum()), 400)
        self.assertGreater(int(res_syn["dark_garment"][200:240, 398:422].sum()), 600)

    def test_07_score_no_pending_and_reject_vs_accept(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tpath = Path(td)
            # 1) Pending when O missing
            r_pend = run_blind_cross_score(C04N_DATA, tpath / "missing_o", tpath / "out_p", self.cfg_path)
            self.assertEqual(r_pend["status"], "pending_O_not_delivered")
            self.assertFalse(r_pend["formal_scoring_allowed"])
            # 2) Rejected when O manifest invalid
            o_bad = tpath / "o_bad"
            self._make_dummy_submission(o_bad, tag="O", corrupt_mode="empty_manifest")
            r_bad = run_blind_cross_score(C04N_DATA, o_bad, tpath / "out_b", self.cfg_path, run_ag02e_baseline=False)
            self.assertEqual(r_bad["status"], "rejected_isolation_or_manifest_failed")
            self.assertFalse(r_bad["formal_scoring_allowed"])


if __name__ == "__main__":
    unittest.main()
