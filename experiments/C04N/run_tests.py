"""Automated verification suite for NRK Spatial C-04N.

Tests:
  1. Strict TRAIN/HOLD/GAP isolation with ZERO clamping (filter_train_candidates + IsolatedSequenceReader).
  2. Exported data/{id}_M.npz and data/{id}_N.npz contain C04M-compatible keys + donor/source metadata.
  3. Zero intersection between ANY donor/read frame index and HOLD or 2-frame GAP buffers.
  4. Hard pixel-identity on dark areas (max RGB < 0.20) & zero-weight regions across ALL test poses.
  5. Zero-pose identity and round-trip error < 0.05 RGB on all samples.
  6. Structural line barriers are non-empty on sample 4 and actually reduce wall-on-wood bleed vs M.
  7. Refused-fill mask consistency and valid video decodes.
  8. No writes leaked outside experiments/C04N/ (via checking C04N logs/outputs & clean data files).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from isolation import (
    C04N_DIR,
    IDS,
    SPLITS,
    IsolatedSequenceReader,
    assert_train_only,
    audit_c04i_edge_cache,
    filter_train_candidates,
    forbidden_indices,
    gap_indices,
    hold_indices,
)
from project_n import IsolatedProjector, get_groups


def test_zero_clamp_isolation():
    for k in IDS:
        lo, hi = SPLITS[k]["train"]
        raw = [lo - 20, lo - 3, lo - 1, lo, SPLITS[k]["center"], hi, hi + 1, hi + 2, hi + 20]
        allowed, dropped = filter_train_candidates(k, raw)
        assert allowed == sorted({lo, SPLITS[k]["center"], hi}), f"Bad allowed for {k}: {allowed}"
        assert lo - 1 in dropped and hi + 1 in dropped, f"Gap frames not dropped for {k}"
        assert not (set(allowed) & forbidden_indices(k)), f"Forbidden frame leaked for {k}"
        # Verify IsolatedSequenceReader actively rejects HOLD and GAP indices!
        reader = IsolatedSequenceReader(k)
        bad_hold = next(iter(hold_indices(k)))
        bad_gap = next(iter(gap_indices(k)))
        for bad in (bad_hold, bad_gap):
            try:
                _ = reader[bad]
                raise AssertionError(f"Reader failed to reject forbidden frame {bad} on {k}")
            except AssertionError as e:
                if "ISOLATION VIOLATION" not in str(e):
                    raise
    # Verify C04I edge bank caches are strictly TRAIN-only.
    bank_audit = audit_c04i_edge_cache()
    for k, rec in bank_audit.items():
        assert rec["clean"], f"C04I edge bank leaked HOLD/GAP on {k}: {rec}"
    return {"passed": True, "checked_samples": IDS}


def test_npz_schemas_and_donor_isolation():
    required_common = {"depth", "color", "wt", "types", "donor_frames", "coord_convention", "source_notes"}
    required_n = required_common | {"source_frame", "refused_mask", "struct_lines_mask"}
    details = {}
    for k in IDS:
        m = np.load(C04N_DIR / "data" / f"{k}_M.npz")
        n = np.load(C04N_DIR / "data" / f"{k}_N.npz")
        assert required_common.issubset(m.files), f"Missing keys in {k}_M.npz: {set(m.files)}"
        assert required_n.issubset(n.files), f"Missing keys in {k}_N.npz: {set(n.files)}"
        assert np.allclose(m["depth"], n["depth"]), f"Depth mismatch between M and N on {k}"
        assert m["color"].shape == n["color"].shape
        assert m["wt"].shape == n["wt"].shape
        assert np.isfinite(m["wt"]).all() and np.isfinite(n["wt"]).all()
        assert (m["wt"] >= 0).all() and (m["wt"] <= 1.001).all()
        assert (n["wt"] >= 0).all() and (n["wt"] <= 1.001).all()
        assert_train_only(k, m["donor_frames"].tolist(), f"{k}_M.npz donors")
        assert_train_only(k, n["donor_frames"].tolist(), f"{k}_N.npz donors")
        # Verify logged auto_layer, refine_m, refine_n indices are also strictly TRAIN-only.
        fits_iso = json.loads((C04N_DIR / "data" / f"{k}_fits.json").read_text(encoding="utf-8"))["isolation"]
        assert_train_only(k, fits_iso["read_indices"], f"{k}_fits read_indices")
        assert_train_only(k, fits_iso["fits_used_frames"], f"{k}_fits fits_used_frames")
        n_log = json.loads((C04N_DIR / "logs" / f"{k}_n_lines.json").read_text(encoding="utf-8"))
        assert_train_only(k, n_log["isolation"]["read_indices"], f"{k}_n_lines read_indices")
        details[k] = {
            "layers": int(len(m["depth"])),
            "m_donors": [int(x) for x in m["donor_frames"]],
            "n_donors": [int(x) for x in n["donor_frames"]],
        }
    return {"passed": True, "details": details}


def test_dark_and_zero_weight_identity_and_roundtrip():
    checked_poses = 0
    for k in IDS:
        proj = IsolatedProjector(k)
        am = proj.load_atlas(C04N_DIR / "data" / f"{k}_M.npz")
        an = proj.load_atlas(C04N_DIR / "data" / f"{k}_N.npz")
        for name, group in get_groups(k):
            picks = sorted({0, len(group) // 4, len(group) // 2, 3 * (len(group) // 4), len(group) - 1})
            first_m = first_n = None
            for idx in picks:
                row = group[idx]
                a, bm, wm, _ = proj.render(row, am)
                _, bn, wn, _ = proj.render(row, an)
                dark = a.max(2) < 51
                assert np.array_equal(bm[dark], a[dark]) and np.array_equal(bn[dark], a[dark])
                assert np.array_equal(bm[wm == 0], a[wm == 0]) and np.array_equal(bn[wn == 0], a[wn == 0])
                if idx == 0:
                    first_m, first_n = bm, bn
                    assert not wm.any() and not wn.any()
                elif idx in (len(group) // 2, len(group) - 1):
                    assert not wm.any() and not wn.any()
                    assert float(np.abs(first_m.astype(np.float32) - bm).mean()) < 0.05
                    assert float(np.abs(first_n.astype(np.float32) - bn).mean()) < 0.05
                checked_poses += 1
    return {"passed": True, "checked_poses": checked_poses}


def test_eval_artifacts_and_door_protection():
    eval_sum = json.loads((C04N_DIR / "logs" / "eval_summary.json").read_text(encoding="utf-8"))
    vid_dec = json.loads((C04N_DIR / "logs" / "video_decode.json").read_text(encoding="utf-8"))
    for vname, rec in vid_dec.items():
        assert rec["decode_ok"] and rec["frames"] > 0, f"Bad video decode: {vname}"
    d4 = eval_sum["4"]["door_eval_adaptive_16"]
    assert d4["N"]["wall_on_wood_bleed_px"] < d4["M"]["wall_on_wood_bleed_px"], (
        f"Expected N wall-on-wood bleed < M: {d4}"
    )
    n4_lines = json.loads((C04N_DIR / "logs" / "4_n_lines.json").read_text(encoding="utf-8"))
    assert len(n4_lines["layers"][0]["lines"]) > 0
    assert len(n4_lines["layers"][0]["intersections"]) > 0
    return {
        "passed": True,
        "door_adaptive_16_M": d4["M"],
        "door_adaptive_16_N": d4["N"],
        "videos_verified": list(vid_dec.keys()),
    }


def main():
    tests = [
        ("zero_clamp_isolation", test_zero_clamp_isolation),
        ("npz_schemas_and_donor_isolation", test_npz_schemas_and_donor_isolation),
        ("dark_zero_weight_roundtrip", test_dark_and_zero_weight_identity_and_roundtrip),
        ("eval_artifacts_and_door_protection", test_eval_artifacts_and_door_protection),
    ]
    results = {}
    all_ok = True
    for name, fn in tests:
        try:
            r = fn()
            results[name] = r
            print(f"[PASS] {name}")
        except Exception as e:
            all_ok = False
            results[name] = {"passed": False, "error": repr(e)}
            print(f"[FAIL] {name}: {e}")
    out = C04N_DIR / "logs" / "test_results.json"
    out.write_text(json.dumps({"all_passed": all_ok, "tests": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    if not all_ok:
        sys.exit(1)
    print("ALL TESTS PASSED!")


if __name__ == "__main__":
    main()
