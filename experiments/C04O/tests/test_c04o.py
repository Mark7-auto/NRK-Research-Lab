"""Automated test suite for NRK Spatial C-04O."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import numpy as np

C04O_ROOT = Path(__file__).resolve().parent.parent
if str(C04O_ROOT) not in sys.path:
    sys.path.insert(0, str(C04O_ROOT))

from isolation_o import (  # noqa: E402
    C04N_DIR,
    C04O_DIR,
    IDS,
    SPLITS,
    IsolatedSequenceReader,
    assert_train_only,
    audit_c04n_existing,
    filter_train_candidates,
    gap_indices,
    hold_indices,
    sha256_file,
)
from eval_o import FixedProjector, get_groups  # noqa: E402


class TestC04O(unittest.TestCase):
    def test_01_zero_clamp_and_hold_rejection(self):
        for k in IDS:
            lo, hi = SPLITS[k]["train"]
            raw = [lo - 10, lo - 1, lo, SPLITS[k]["center"], hi, hi + 1, hi + 10]
            allowed, dropped = filter_train_candidates(k, raw)
            self.assertEqual(allowed, sorted({lo, SPLITS[k]["center"], hi}))
            self.assertIn(lo - 1, dropped)
            self.assertIn(hi + 1, dropped)
            reader = IsolatedSequenceReader(k)
            for bad in (next(iter(hold_indices(k))), next(iter(gap_indices(k)))):
                with self.assertRaises(AssertionError):
                    _ = reader[bad]

    def test_02_c04n_and_c04o_donor_manifest_strict_train(self):
        n_audit = audit_c04n_existing()
        for k, rec in n_audit.items():
            self.assertTrue(rec["all_clean"], f"C04N audit failed for {k}")

        man_path = C04O_DIR / "data" / "donor_manifest.json"
        self.assertTrue(man_path.exists())
        man = json.loads(man_path.read_text(encoding="utf-8"))
        self.assertEqual(set(man.keys()), set(IDS))
        for k in IDS:
            rec = man[k]
            self.assertIn("train_indices_used", rec)
            self.assertIn("donor_frames_used", rec)
            self.assertIn("atlas_sha256", rec)
            assert_train_only(k, rec["train_indices_used"], f"manifest train_indices_used[{k}]")
            assert_train_only(k, rec["donor_frames_used"], f"manifest donor_frames_used[{k}]")
            o_path = C04O_DIR / "data" / f"{k}_O.npz"
            self.assertEqual(rec["atlas_sha256"], sha256_file(o_path))

    def test_03_npz_schema_and_real_vs_infer_never_mixed(self):
        req_keys = {"depth", "color", "wt", "types", "donor_frames", "source_frame"}
        for k in IDS:
            with (
                np.load(C04N_DIR / "data" / f"{k}_N.npz") as n_npz,
                np.load(C04O_DIR / "data" / f"{k}_R.npz") as r_npz,
                np.load(C04O_DIR / "data" / f"{k}_O.npz") as o_npz,
            ):
                for npz in (r_npz, o_npz):
                    self.assertTrue(req_keys.issubset(npz.files))
                    self.assertEqual(npz["color"].shape, n_npz["color"].shape)
                    self.assertEqual(npz["wt"].shape, n_npz["wt"].shape)
                    self.assertTrue(np.allclose(npz["depth"], n_npz["depth"]))
                    self.assertTrue(np.isfinite(npz["wt"]).all())
                    self.assertTrue((npz["wt"] >= 0).all() and (npz["wt"] <= 1.001).all())
                    self.assertTrue(set(np.unique(npz["types"]).tolist()).issubset({0, 1, 2, 3}))
                    assert_train_only(k, npz["donor_frames"].tolist(), f"{k} donor_frames")
                    src = npz["source_frame"]
                    pos_src = [int(x) for x in np.unique(src) if int(x) >= 0]
                    assert_train_only(k, pos_src, f"{k} source_frame")
                # Crucial anti-cheating invariant: inferred pixels (types==2) in O must NEVER have real source_frame >= 0!
                inf_mask = o_npz["types"] == 2
                if inf_mask.any():
                    self.assertTrue((o_npz["source_frame"][inf_mask] < 0).all(), f"Mixed infer & real source on {k}!")
                # R strictly must not invent any new type=2 pixels beyond N (it may only upgrade N's type=2 -> type=1 real!).
                new_r_inf = (r_npz["types"] == 2) & (n_npz["types"] != 2)
                self.assertEqual(int(new_r_inf.sum()), 0, f"R invented new type=2 pixels on {k}")

    def test_04_dark_zero_weight_roundtrip_and_occlusion_guard(self):
        for k in IDS:
            proj = FixedProjector(k)
            ar = proj.load(C04O_DIR / "data" / f"{k}_R.npz")
            ao = proj.load(C04O_DIR / "data" / f"{k}_O.npz")
            for name, group in get_groups(k):
                picks = sorted({0, len(group) // 4, len(group) // 2, 3 * (len(group) // 4), len(group) - 1})
                first_r = first_o = None
                for idx in picks:
                    row = group[idx]
                    a, br, wr, _ = proj.render(row, ar)
                    _, bo, wo, _ = proj.render(row, ao)
                    dark = a.max(2) < 51
                    self.assertTrue(np.array_equal(br[dark], a[dark]))
                    self.assertTrue(np.array_equal(bo[dark], a[dark]))
                    self.assertTrue(np.array_equal(br[wr == 0], a[wr == 0]))
                    self.assertTrue(np.array_equal(bo[wo == 0], a[wo == 0]))
                    if idx == 0:
                        first_r, first_o = br, bo
                        self.assertFalse(wr.any() or wo.any())
                    elif idx in (len(group) // 2, len(group) - 1):
                        self.assertFalse(wr.any() or wo.any())
                        self.assertLess(float(np.abs(first_r.astype(np.float32) - br).mean()), 0.05)
                        self.assertLess(float(np.abs(first_o.astype(np.float32) - bo).mean()), 0.05)

    def test_05_eval_artifacts_and_no_pyc_cache(self):
        eval_sum = json.loads((C04O_DIR / "logs" / "eval_o_summary.json").read_text(encoding="utf-8"))
        for k, iso in eval_sum["isolation_audit"].items():
            assert_train_only(k, iso["eval_read_indices"], f"eval_o[{k}]")
        for vname, vrec in eval_sum["video_decode"].items():
            self.assertTrue(vrec["decode_ok"], f"Bad decode: {vname}")
        for tbl in ("table1_natural_train.csv", "table2_masked_known_bg.csv", "table3_virtual_render.csv"):
            self.assertTrue((C04O_DIR / "logs" / tbl).exists(), f"Missing {tbl}")
        # Confirm zero __pycache__ inside C04O
        pycaches = list(C04O_ROOT.rglob("__pycache__"))
        self.assertEqual(pycaches, [], f"Unexpected __pycache__: {pycaches}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
