"""Automated unit, analytical-geometry, determinism, and input-integrity tests for AG-02."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch

from src.analyzer import DEFAULT_CONFIG, analyze_single_sample, classify_sample
from src.container import (
    decode_live_video,
    detect_static_bottom_watermark_rows,
    parse_motion_photo_container,
    sha256_file,
)
from src.geometry import analyze_frame_pair_geometry
from src.tracking import detect_grid_features

RAW_DIR = Path(r"G:\NRK-Spatial\ML-SHARP\test-library\live-raw")
MANIFEST_PATH = RAW_DIR / "live_manifest.json"
AG02_ROOT = Path(r"G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02")


def _project_points(X: np.ndarray, K: np.ndarray, R: np.ndarray, t: np.ndarray) -> np.ndarray:
    Xc = (R @ X.T).T + t.reshape(1, 3)
    proj = (K @ Xc.T).T
    return proj[:, :2] / proj[:, 2:3]


def _rot_y(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)


class TestAG02AnalyticalAndIntegrity(unittest.TestCase):
    def test_01_decode_error_handling(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            # Missing file
            vid, err = decode_live_video(tdp / "nonexistent.jpg", tmp_dir=tdp)
            self.assertIsNone(vid)
            self.assertEqual(err, "file_not_found")

            # Corrupt / JPEG without MP4
            fake = tdp / "no_mp4.jpg"
            fake.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 4096 + b"\xff\xd9")
            vid2, err2 = decode_live_video(fake, tmp_dir=tdp)
            self.assertIsNone(vid2)
            self.assertEqual(err2, "no_embedded_mp4_found")

            # Tiny file
            res = parse_motion_photo_container(b"abc")
            self.assertFalse(res["ok"])
            self.assertEqual(res["error"], "file_too_small")

    def test_02_rotation_and_timestamps_real_sample(self) -> None:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        rec = next(s for s in manifest["samples"] if s["id"] == "LP-25")
        with tempfile.TemporaryDirectory() as td:
            vid, err = decode_live_video(RAW_DIR / rec["file"], tmp_dir=Path(td), max_long_edge=320)
            self.assertIsNone(err)
            self.assertIsNotNone(vid)
            assert vid is not None
            # LP-25 is portrait (-90 deg rotation): display H > W
            self.assertGreater(vid.decoded_size[1], vid.decoded_size[0])
            self.assertAlmostEqual(vid.rotation_deg, -90.0, places=1)
            self.assertGreater(len(vid.timestamps_s), 20)
            # Timestamps must be strictly non-decreasing
            self.assertTrue(np.all(np.diff(vid.timestamps_s) >= -1e-4))
            self.assertIsNotNone(vid.presentation_ts_s)

    def test_03_low_texture_degradation(self) -> None:
        rng = np.random.default_rng(7)
        flat = np.full((360, 480), 0.5, dtype=np.float32) + rng.normal(0, 1e-4, (360, 480)).astype(np.float32)
        pts = detect_grid_features(flat, device=torch.device("cpu"))
        self.assertLess(len(pts), 10)
        st, reasons = classify_sample(
            {
                "decoded_ok": True,
                "n_valid_geometry_frames": 3,
                "best_n_tracks": len(pts),
                "best_spatial_coverage_16": 0.0,
            },
            DEFAULT_CONFIG,
        )
        self.assertEqual(st, "not_suitable")
        self.assertTrue(any("low_texture" in r for r in reasons))

    def test_04_pure_rotation_not_misclassified(self) -> None:
        """Analytical 3D scene with large depth range under pure 3.5 deg rotation -> must NOT be candidate."""
        rng = np.random.default_rng(101)
        w, h = 640, 480
        K = np.array([[600.0, 0.0, 320.0], [0.0, 600.0, 240.0], [0.0, 0.0, 1.0]])
        u = rng.uniform(40, w - 40, 260)
        v = rng.uniform(40, h - 40, 260)
        z = rng.uniform(1.5, 10.0, 260)
        X = np.stack([(u - 320.0) * z / 600.0, (v - 240.0) * z / 600.0, z], axis=1)

        p0 = _project_points(X, K, np.eye(3), np.zeros(3))
        p1 = _project_points(X, K, _rot_y(3.5), np.zeros(3)) + rng.normal(0, 0.15, (260, 2))
        inv_d = (1.0 / z - 1.0 / 10.0) / (1.0 / 1.5 - 1.0 / 10.0)

        geo = analyze_frame_pair_geometry(p0, p1, w, h, inv_depth_at_pts0=inv_d)
        self.assertTrue(geo["valid"])
        self.assertLess(geo["static_h_err_p90_px"], 1.0)
        self.assertLess(geo["nf_mag_px"], 0.6)
        st, _ = classify_sample(
            {
                "decoded_ok": True,
                "n_valid_geometry_frames": 5,
                "best_n_tracks": 260,
                "best_spatial_coverage_16": 1.0,
                "best_nf_pct_axis": max(geo["nf_pct_w"], geo["nf_pct_h"]),
                "best_static_h_p90_px": geo["static_h_err_p90_px"],
                "best_gric_diff": geo["gric_diff"],
                "best_depth_rho": geo["depth_spearman_rho"],
                "best_loo_ratio": geo["loo_min_nf_px"] / max(geo["nf_mag_px"], 1e-6),
                "cross_frame_dir_consistency": 0.95,
                "best_dynamic_outlier_ratio": geo["dynamic_outlier_ratio"],
                "best_parallax_cells_16": geo["parallax_cells_16"],
                "best_zoom_scale_dev": 0.0,
            },
            DEFAULT_CONFIG,
        )
        self.assertEqual(st, "not_suitable")

    def test_05_local_moving_object_not_misclassified_as_candidate(self) -> None:
        """Pure rotation background (80%) + localized moving object in 1 quadrant (20%, 14px shift) -> NOT candidate."""
        rng = np.random.default_rng(202)
        w, h = 640, 480
        K = np.array([[600.0, 0.0, 320.0], [0.0, 600.0, 240.0], [0.0, 0.0, 1.0]])

        # Static background across whole frame
        u_bg = rng.uniform(30, w - 30, 220)
        v_bg = rng.uniform(30, h - 30, 220)
        z_bg = rng.uniform(4.0, 10.0, 220)
        X_bg = np.stack([(u_bg - 320.0) * z_bg / 600.0, (v_bg - 240.0) * z_bg / 600.0, z_bg], axis=1)

        # Localized moving object in bottom-right quadrant only (closer depth, moving +14px)
        u_mv = rng.uniform(420, 580, 55)
        v_mv = rng.uniform(280, 440, 55)
        z_mv = rng.uniform(1.8, 2.2, 55)
        X_mv = np.stack([(u_mv - 320.0) * z_mv / 600.0, (v_mv - 240.0) * z_mv / 600.0, z_mv], axis=1)

        X = np.vstack([X_bg, X_mv])
        z = np.concatenate([z_bg, z_mv])
        p0 = _project_points(X, K, np.eye(3), np.zeros(3))
        p1 = _project_points(X, K, _rot_y(2.0), np.zeros(3))
        p1[220:, 0] += 14.0  # pure local object translation
        p1 += rng.normal(0, 0.15, p1.shape)
        inv_d = (1.0 / z - 1.0 / 10.0) / (1.0 / 1.8 - 1.0 / 10.0)

        geo = analyze_frame_pair_geometry(p0, p1, w, h, inv_depth_at_pts0=inv_d)
        self.assertTrue(geo["valid"])
        loo_ratio = geo["loo_min_nf_px"] / max(geo["nf_mag_px"], 1e-6)
        st, _ = classify_sample(
            {
                "decoded_ok": True,
                "n_valid_geometry_frames": 5,
                "best_n_tracks": len(p0),
                "best_spatial_coverage_16": 1.0,
                "best_nf_pct_axis": max(geo["nf_pct_w"], geo["nf_pct_h"]),
                "best_static_h_p90_px": geo["static_h_err_p90_px"],
                "best_gric_diff": geo["gric_diff"],
                "best_depth_rho": geo["depth_spearman_rho"],
                "best_loo_ratio": loo_ratio,
                "cross_frame_dir_consistency": 0.90,
                "best_dynamic_outlier_ratio": geo["dynamic_outlier_ratio"],
                "best_parallax_cells_16": geo["parallax_cells_16"],
                "best_zoom_scale_dev": 0.0,
            },
            DEFAULT_CONFIG,
        )
        self.assertNotEqual(st, "candidate")

    def test_06_true_translation_detected_as_candidate(self) -> None:
        """Analytical 3D multi-depth scene under 0.08m lateral translation -> MUST be candidate."""
        rng = np.random.default_rng(303)
        w, h = 640, 480
        K = np.array([[600.0, 0.0, 320.0], [0.0, 600.0, 240.0], [0.0, 0.0, 1.0]])
        u = rng.uniform(40, w - 40, 260)
        v = rng.uniform(40, h - 40, 260)
        z = rng.uniform(1.5, 10.0, 260)
        X = np.stack([(u - 320.0) * z / 600.0, (v - 240.0) * z / 600.0, z], axis=1)

        p0 = _project_points(X, K, np.eye(3), np.zeros(3))
        p1 = _project_points(X, K, _rot_y(0.5), np.array([0.08, 0.0, 0.0])) + rng.normal(0, 0.15, (260, 2))
        inv_d = (1.0 / z - 1.0 / 10.0) / (1.0 / 1.5 - 1.0 / 10.0)

        geo = analyze_frame_pair_geometry(p0, p1, w, h, inv_depth_at_pts0=inv_d)
        self.assertTrue(geo["valid"])
        self.assertGreater(geo["nf_mag_px"], 10.0)
        self.assertGreater(geo["depth_spearman_rho"], 0.85)
        self.assertGreater(geo["gric_diff"], 100.0)
        loo_ratio = geo["loo_min_nf_px"] / max(geo["nf_mag_px"], 1e-6)
        st, _ = classify_sample(
            {
                "decoded_ok": True,
                "n_valid_geometry_frames": 5,
                "best_n_tracks": 260,
                "best_spatial_coverage_16": 1.0,
                "best_nf_pct_axis": max(geo["nf_pct_w"], geo["nf_pct_h"]),
                "best_static_h_p90_px": geo["static_h_err_p90_px"],
                "best_gric_diff": geo["gric_diff"],
                "best_depth_rho": geo["depth_spearman_rho"],
                "best_loo_ratio": loo_ratio,
                "cross_frame_dir_consistency": 0.95,
                "best_dynamic_outlier_ratio": geo["dynamic_outlier_ratio"],
                "best_parallax_cells_16": geo["parallax_cells_16"],
                "best_zoom_scale_dev": 0.0,
            },
            DEFAULT_CONFIG,
        )
        self.assertEqual(st, "candidate")

    def test_07_repeat_run_determinism(self) -> None:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        rec = next(s for s in manifest["samples"] if s["id"] == "LP-31")
        cfg = dict(DEFAULT_CONFIG)
        cfg["decode_max_long_edge"] = 384
        with tempfile.TemporaryDirectory() as td:
            r1 = analyze_single_sample(rec, RAW_DIR, Path(td), cfg, depth_cue=None, device=torch.device("cpu"))
            r2 = analyze_single_sample(rec, RAW_DIR, Path(td), cfg, depth_cue=None, device=torch.device("cpu"))
        self.assertEqual(r1["status"], r2["status"])
        self.assertEqual(r1["ref_idx"], r2["ref_idx"])
        self.assertEqual(r1["best_idx"], r2["best_idx"])
        self.assertEqual(r1["best_static_h_p90_px"], r2["best_static_h_p90_px"])
        self.assertEqual(r1["best_gric_diff"], r2["best_gric_diff"])

    def test_08_all_31_input_hashes_unchanged(self) -> None:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["samples"]), 31)
        for s in manifest["samples"]:
            p = RAW_DIR / s["file"]
            self.assertTrue(p.is_file(), f"Missing input file: {s['id']}")
            self.assertEqual(sha256_file(p), s["sha256"], f"Hash changed for {s['id']}")

    def test_09_static_watermark_crop_detection(self) -> None:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        rec_wm = next(s for s in manifest["samples"] if s["id"] == "LP-01")
        rec_no = next(s for s in manifest["samples"] if s["id"] == "LP-25")
        with tempfile.TemporaryDirectory() as td:
            v_wm, _ = decode_live_video(RAW_DIR / rec_wm["file"], tmp_dir=Path(td), max_long_edge=320)
            v_no, _ = decode_live_video(RAW_DIR / rec_no["file"], tmp_dir=Path(td), max_long_edge=320)
        assert v_wm is not None and v_no is not None
        crop_wm = detect_static_bottom_watermark_rows(v_wm.frames_rgb)
        crop_no = detect_static_bottom_watermark_rows(v_no.frames_rgb)
        self.assertGreater(crop_wm, 20)
        self.assertEqual(crop_no, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
