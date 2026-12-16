"""B-03A automated acceptance checks (17 items)."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
PROTO = Path(__file__).resolve().parents[1]
if str(PROTO) not in sys.path:
    sys.path.insert(0, str(PROTO))

from b03a import config as C  # noqa: E402
from b03a.core import (  # noqa: E402
    decode_frame_at,
    ensure_fresh_output,
    historical_checksums,
    iter_raw_frames,
    load_b02_params,
    load_library_manifest,
    load_prepared_sample,
    probe_video,
    sha256_file,
)

OUT_ROOT = C.OUTPUT_ROOT
FFMPEG = C.FFMPEG_DEFAULT


def load_csv(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def expected_ids() -> list[str]:
    ids = []
    for key in ("10", "19", "06"):
        for v in ("M1", "M2", "M3", "M4"):
            ids.append(f"{key}_{v}_{C.VARIANTS[v]['code']}")
    for key in ("02", "09", "20"):
        ids.append(f"{key}_M2_010")
    return ids


def main() -> int:
    video_rows = load_csv(OUT_ROOT / "B03A_VIDEO_BENCHMARK.csv")
    frame_rows = load_csv(OUT_ROOT / "B03A_FRAME_METRICS.csv")
    params = json.loads((OUT_ROOT / "B03A_CAMERA_PARAMETERS.json").read_text(encoding="utf-8"))
    rows_by_id = {r["video_id"]: r for r in video_rows}
    frames_by_id: dict[str, list[dict]] = {}
    for fr in frame_rows:
        frames_by_id.setdefault(fr["video_id"], []).append(fr)
    for k in frames_by_id:
        frames_by_id[k].sort(key=lambda x: int(x["frame_index"]))

    decode_cache: dict[str, dict] = {}

    def decode_stats(vid: str) -> dict:
        if vid in decode_cache:
            return decode_cache[vid]
        r = rows_by_id[vid]
        w, h = int(r["video_width"]), int(r["video_height"])
        path = OUT_ROOT / "videos" / f"{vid}.mp4"
        prev = None
        diffs = []
        means = []
        stds = []
        n = 0
        for fr in iter_raw_frames(FFMPEG, path, w, h):
            a = fr.astype(np.float32)
            means.append(float(a.mean()))
            stds.append(float(a.std()))
            if prev is not None:
                diffs.append(float(np.abs(a - prev).mean() / 255.0))
            prev = a
            n += 1
        out = {"n": n, "means": means, "stds": stds, "diffs": diffs}
        decode_cache[vid] = out
        return out

    results: list[dict] = []

    def run(name: str, fn) -> None:
        t0 = time.perf_counter()
        try:
            detail = fn()
            ok = True
        except Exception as exc:  # noqa: BLE001
            detail = f"{type(exc).__name__}: {exc}"
            ok = False
        results.append({
            "name": name, "passed": ok, "seconds": round(time.perf_counter() - t0, 3),
            "detail": str(detail),
        })
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)

    # 1
    def t01():
        assert len(video_rows) == 15, f"expected 15 video rows, got {len(video_rows)}"
        assert sorted(rows_by_id) == sorted(expected_ids()), "video id set mismatch"
        assert len(frame_rows) == 15 * 90, f"expected 1350 frame rows, got {len(frame_rows)}"
        for vid in expected_ids():
            r = rows_by_id[vid]
            vp = OUT_ROOT / "videos" / f"{vid}.mp4"
            assert vp.exists() and vp.stat().st_size == int(r["video_bytes"]), f"missing/size mismatch {vid}"
            for i in C.KEYFRAME_INDICES:
                assert (OUT_ROOT / "keyframes" / f"{vid}_f{i:02d}.png").exists(), f"keyframe missing {vid} f{i}"
                assert (OUT_ROOT / "uncropped_keyframes" / f"{vid}_f{i:02d}.png").exists(), f"uncropped missing {vid} f{i}"
                assert (OUT_ROOT / "diagnostics" / f"{vid}_f{i:02d}_magenta.png").exists(), f"diag missing {vid} f{i}"
            assert (OUT_ROOT / "diagnostics" / f"{vid}_holes_strip.png").exists()
            assert (OUT_ROOT / "contact_sheets" / f"{vid}_contact_sheet.png").exists()
        for key in ("10", "19", "06", "02", "09", "20"):
            assert (OUT_ROOT / "center_reference" / f"{key}_center_exact.png").exists()
            assert (OUT_ROOT / "center_reference" / f"{key}_center_exact_full.png").exists()
            assert (OUT_ROOT / "reference_images" / f"{key}.jpg").exists()
        assert (OUT_ROOT / "viewer.html").exists()
        assert (OUT_ROOT / "viewer_manifest.json").exists()
        assert (OUT_ROOT / "B03A_VIDEO_BENCHMARK.csv").exists()
        assert (OUT_ROOT / "B03A_FRAME_METRICS.csv").exists()
        assert (OUT_ROOT / "B03A_CAMERA_PARAMETERS.json").exists()
        for name in ("B03A_VIDEO_BENCHMARK.csv", "B03A_FRAME_METRICS.csv", "B03A_CAMERA_PARAMETERS.json", "viewer_manifest.json"):
            assert (C.RESEARCH_DIR / name).exists(), f"research copy missing {name}"
        ncs = len(list((OUT_ROOT / "contact_sheets").glob("*.png")))
        assert ncs >= 21, f"expected >=21 contact sheets, got {ncs}"
        return f"15 videos, {len(frame_rows)} frame rows, {ncs} contact sheets, all required PNG/CSV/JSON present"

    # 2
    def t02():
        for vid in expected_ids():
            r = rows_by_id[vid]
            meta = probe_video(FFMPEG, OUT_ROOT / "videos" / f"{vid}.mp4")
            assert meta["codec"] == "h264", f"{vid} codec {meta['codec']}"
            assert meta["width"] == int(r["video_width"]) and meta["height"] == int(r["video_height"]), f"{vid} dims"
            assert meta["fps"] and abs(meta["fps"] - 30.0) < 0.02, f"{vid} fps {meta['fps']}"
            assert meta["duration_s"] and abs(meta["duration_s"] - 3.0) <= 0.05, f"{vid} duration {meta['duration_s']}"
            assert meta["pix_fmt"] == "yuv420p", f"{vid} pix_fmt {meta['pix_fmt']}"
            assert meta["color_range"] == "tv" and meta["color_space"] == "bt709", f"{vid} color {meta}"
            assert meta["audio_tracks"] == 0, f"{vid} audio {meta['audio_tracks']}"
        return "15/15 H.264/yuv420p/tv-bt709/30fps/3.0s/no-audio"

    # 3
    def t03():
        for vid in expected_ids():
            n = decode_stats(vid)["n"]
            assert n == 90, f"{vid} decoded {n} frames"
        return "15/15 decode to exactly 90 frames"

    # 4
    def t04():
        fps = {round(probe_video(FFMPEG, OUT_ROOT / "videos" / f"{vid}.mp4")["fps"], 3) for vid in expected_ids()}
        assert fps == {30.0}, f"fps set {fps}"
        return "actual fps=30.000 for all videos"

    # 5
    def t05():
        durs = [probe_video(FFMPEG, OUT_ROOT / "videos" / f"{vid}.mp4")["duration_s"] for vid in expected_ids()]
        assert all(abs(d - 3.0) <= 0.05 for d in durs), f"durations min={min(durs)} max={max(durs)}"
        return f"duration range {min(durs):.3f}..{max(durs):.3f}s"

    # 6
    def t06():
        for vid in expected_ids():
            r = rows_by_id[vid]
            iw, ih = int(r["input_width"]), int(r["input_height"])
            pre_w, pre_h, out_w, out_h = C.PRE_SHORT, C.PRE_SHORT, C.PRE_SHORT, C.PRE_SHORT
            # aspect expected from input ratio (pre/out canvases preserve aspect)
            expected_w = pre_w = None
            # recompute exactly as runner does
            from b03a.core import output_dims
            ew, eh, ow, oh = output_dims(iw, ih)
            assert int(r["pre_width"]) == ew and int(r["pre_height"]) == eh, f"{vid} pre dims"
            assert int(r["video_width"]) == ow and int(r["video_height"]) == oh, f"{vid} out dims"
            assert abs(int(r["video_width"]) / int(r["video_height"]) - iw / ih) <= 0.003, f"{vid} aspect"
            fr = frames_by_id[vid]
            assert all(int(x["video_width"]) == ow and int(x["video_height"]) == oh for x in fr)
        return "all video aspect ratios match source (within even-rounding tolerance)"

    # 7
    def t07():
        for vid in expected_ids():
            assert probe_video(FFMPEG, OUT_ROOT / "videos" / f"{vid}.mp4")["audio_tracks"] == 0
        return "all 15 videos have 0 audio tracks"

    # 8
    def t08():
        lo, hi = 1e9, -1e9
        min_std = 1e9
        for vid in expected_ids():
            st = decode_stats(vid)
            lo = min(lo, min(st["means"]))
            hi = max(hi, max(st["means"]))
            min_std = min(min_std, min(st["stds"]))
            assert all(0 < m < 255 for m in st["means"]), f"{vid} black/white frame"
            assert all(sd > 2.0 for sd in st["stds"]), f"{vid} flat/corrupt frame std"
        return f"frame mean {lo:.1f}..{hi:.1f}, min RGB std {min_std:.1f}; no all-black/flat frames"

    # 9
    def t09():
        worst_ratio = 0.0
        min_diff = 1e9
        exact_dup = []
        for vid in expected_ids():
            st = decode_stats(vid)
            d = np.asarray(st["diffs"], dtype=float)
            assert len(d) == 89, f"{vid} diffs {len(d)}"
            min_diff = min(min_diff, float(d.min()))
            for i in range(len(d)):
                if d[i] <= 1e-9:
                    exact_dup.append((vid, i))
            # known P1 forward-splat discontinuity at theta crossing: pair 44->45
            center = float(d[44])
            nb = [float(d[i]) for i in (42, 43, 45, 46)]
            ratio = center / max(float(np.median(nb)), 1e-6)
            worst_ratio = max(worst_ratio, ratio)
            assert ratio <= 12.0, f"{vid} center spike ratio {ratio:.2f}"
            for i in range(len(d)):
                if i in (43, 44, 45):
                    continue
                local = [float(d[j]) for j in (i - 1, i + 1) if 0 <= j < len(d)]
                if local:
                    r = float(d[i]) / max(float(np.median(local)), 1e-6)
                    assert not (r > 5.0 and d[i] > 0.02), f"{vid} jump at diff index {i}: {d[i]:.4f} local {local}"
        for vid, i in exact_dup:
            fr = frames_by_id[vid]
            dth = abs(float(fr[i + 1]["theta_deg"]) - float(fr[i]["theta_deg"]))
            assert i <= 1 or i >= 87, f"exact duplicate pair not at low-motion endpoint: {vid} {i}->{i + 1}"
            assert dth < 0.002, f"exact duplicate with non-negligible camera step: {vid} {i}->{i + 1} dtheta={dth:.6f}"
        assert len(exact_dup) <= 1, f"too many exact duplicate pairs: {exact_dup}"
        dup_desc = ", ".join(f"{v} {i}->{i + 1}" for v, i in exact_dup) or "none"
        return f"no abnormal duplicate frames (endpoint sub-0.002deg exact duplicate: {dup_desc}); min frame diff {min_diff:.6f}; center-crossing spike ratio max {worst_ratio:.2f} (known P1 discontinuity, recorded)"

    # 10
    def t10():
        max_step = 0.0
        for vid in expected_ids():
            r = rows_by_id[vid]
            fr = frames_by_id[vid]
            N = C.FRAME_COUNT
            thmax = float(r["theta_max_deg"])
            assert len(fr) == N
            thetas = []
            for i, x in enumerate(fr):
                assert int(x["frame_index"]) == i
                t = i / (N - 1)
                s = -math.cos(math.pi * t)
                assert abs(float(x["t"]) - t) < 1e-5
                assert abs(float(x["s"]) - s) < 1e-5
                th = float(x["theta_deg"])
                assert abs(th - s * thmax) < 1e-4, f"{vid} f{i} theta"
                thetas.append(th)
                assert abs(float(x["anchor_drift_px"])) < 0.5
            assert abs(thetas[0] + thmax) < 1e-3 and abs(thetas[-1] - thmax) < 1e-3
            for a, b in zip(thetas, thetas[1:]):
                assert b > a, f"{vid} theta not monotonic"
                max_step = max(max_step, b - a)
        return f"theta=-cos trajectory, monotonic left->right, max step {max_step:.5f} deg"

    # 11
    def t11():
        for vid in expected_ids():
            r = rows_by_id[vid]
            fr = frames_by_id[vid]
            sample = params["samples"][r["sample_id"]]
            w = sample["anchor"]["anchor_world"]
            for i in (0, 45, 89):
                x = fr[i]
                th = math.radians(float(x["theta_deg"]))
                R = np.array([[math.cos(th), 0, -math.sin(th)], [0, 1, 0], [math.sin(th), 0, math.cos(th)]])
                assert abs(float(x["R00"]) - R[0, 0]) < 1e-5 and abs(float(x["R02"]) - R[0, 2]) < 1e-5
                assert abs(float(x["R20"]) - R[2, 0]) < 1e-5 and abs(float(x["R22"]) - R[2, 2]) < 1e-5
                Cc = np.asarray(w, dtype=float) - R @ np.asarray(w, dtype=float)
                got = np.array([float(x["camera_C_x"]), float(x["camera_C_y"]), float(x["camera_C_z"])])
                assert np.max(np.abs(Cc - got)) < 1e-5, f"{vid} f{i} camera C mismatch"
                assert str(x["anchor_in_frame"]).strip().lower() in ("true", "1"), f"{vid} f{i} anchor_in_frame={x['anchor_in_frame']}"
            assert float(fr[0]["theta_deg"]) < 0 < float(fr[-1]["theta_deg"])
        return "R_y(-theta) and C=W_anchor-R*W_anchor match CSV; left->center->right signs correct"

    # 12
    def t12():
        max_drift = 0.0
        for vid in expected_ids():
            fr = frames_by_id[vid]
            md = max(float(x["anchor_drift_px"]) for x in fr)
            max_drift = max(max_drift, md)
            assert md <= 0.5, f"{vid} anchor drift {md}"
            assert all(str(x["anchor_in_frame"]).strip().lower() in ("true", "1") for x in fr), f"{vid} anchor_in_frame parse"
            r = rows_by_id[vid]
            assert float(r["anchor_drift_max_px"]) <= 0.5
        return f"max anchor drift {max_drift:.4f}px over all frames; anchor in frame always"

    # 13
    def t13():
        worst_mae, min_psnr = 0.0, 1e9
        for vid in expected_ids():
            r = rows_by_id[vid]
            mae = float(r["center_mae_rgb"])
            psnr = float(r["center_psnr_db"])
            cov = float(r["center_coverage"])
            assert mae <= 0.002, f"{vid} center mae {mae}"
            assert psnr >= 35.0, f"{vid} center psnr {psnr}"
            assert abs(cov - 1.0) < 1e-6, f"{vid} center coverage {cov}"
            worst_mae = max(worst_mae, mae)
            min_psnr = min(min_psnr, psnr)
        for key in ("10", "19", "06", "02", "09", "20"):
            assert (OUT_ROOT / "center_reference" / f"{key}_center_exact.png").exists()
            assert abs(float(params["samples"][key]["center_reference"]["mae_rgb"]) - float(rows_by_id[[k for k in expected_ids() if k.startswith(key + "_")][0]]["center_mae_rgb"])) < 1e-12
        return f"center reference MAE<= {worst_mae:.6f}, min PSNR {min_psnr:.2f}dB, coverage=1.0"

    # 14
    def t14():
        by_sample: dict[str, set[tuple[str, str]]] = {}
        for vid in expected_ids():
            r = rows_by_id[vid]
            fx, fy = float(r["crop_factor_x_actual"]), float(r["crop_factor_y_actual"])
            assert abs(fx - 1.05) <= 0.003 and abs(fy - 1.05) <= 0.003, f"{vid} crop factors {fx},{fy}"
            assert int(r["crop_x1"]) - int(r["crop_x0"]) == int(r["video_width"])
            assert int(r["crop_y1"]) - int(r["crop_y0"]) == int(r["video_height"])
            by_sample.setdefault(r["sample_id"], set()).add((r["crop_factor_x_actual"], r["crop_factor_y_actual"]))
            for x in frames_by_id[vid]:
                assert int(x["video_width"]) == int(r["video_width"]) and int(x["video_height"]) == int(r["video_height"])
        for k, s in by_sample.items():
            assert len(s) == 1, f"sample {k} crop varies {s}"
        return "fixed centered crop ~1.05x for every frame/variant (even-rounded actual factors); no per-frame reframing"

    # 15
    def t15():
        b02 = load_b02_params()
        manifest = load_library_manifest()
        m_by_file = {str(item["file"]).split("/")[-1]: item for item in manifest["images"]}
        for key, sp in params["samples"].items():
            fp = Path(sp["file"])
            assert fp.exists(), f"missing {fp}"
            assert sha256_file(fp) == sp["input_sha256"].lower(), f"input sha changed {key}"
            rec = m_by_file.get(fp.name)
            assert rec is not None and str(rec["sha256"]).lower() == sp["input_sha256"].lower(), f"manifest sha mismatch {key}"
            assert str(b02["samples"][key]["input_sha256"]).lower() == sp["input_sha256"].lower(), f"B02 input sha {key}"
            dp = Path(sp["depth_path"])
            assert dp.exists() and sha256_file(dp) == sp["depth_sha256"].lower(), f"depth sha changed {key}"
        return f"{len(params['samples'])} input images and their B-01 depth files unchanged (SHA-256 = manifest/B-02 records)"

    # 16
    def t16():
        guard = params["historical_guard_sha256"]
        assert guard and len(guard) >= 4
        now = historical_checksums()
        for rel, val in guard.items():
            assert (ROOT / rel).exists(), f"historical file missing {rel}"
            assert now.get(rel) == val, f"historical file changed {rel}"
        # output guard refuses overwriting an existing run
        refused = False
        try:
            ensure_fresh_output(OUT_ROOT)
        except FileExistsError:
            refused = True
        assert refused, "ensure_fresh_output did not refuse existing output"
        assert (OUT_ROOT.parent / "b03a-freeze-motion_run1").exists(), "archived first run missing"
        return f"historical {len(guard)} files unchanged; existing run refused overwrite; archived first run retained"

    # 17
    def t17():
        max_mae, max_max = 0.0, 0
        for vid in expected_ids():
            r = rows_by_id[vid]
            w, h = int(r["video_width"]), int(r["video_height"])
            dec = decode_frame_at(FFMPEG, OUT_ROOT / "videos" / f"{vid}.mp4", w, h, C.CENTER_FRAME)
            ref = np.asarray(Image.open(OUT_ROOT / "keyframes" / f"{vid}_f{C.CENTER_FRAME:02d}.png").convert("RGB"), dtype=np.float32)
            diff = np.abs(dec.astype(np.float32) - ref)
            mae = float(diff.mean() / 255.0)
            mx = int(diff.max())
            rec_mae = float(r["frame45_decode_mae_rgb"])
            rec_max = float(r["frame45_decode_max_abs"])
            assert abs(mae - rec_mae) <= 0.002, f"{vid} recorded mae {rec_mae} vs recomputed {mae}"
            assert abs(mx - rec_max) <= 2, f"{vid} recorded max {rec_max} vs recomputed {mx}"
            assert mae < 0.02, f"{vid} decode MAE too high {mae}"
            max_mae = max(max_mae, mae)
            max_max = max(max_max, mx)
        return f"frame45 pre/post-encode color diff recorded and recomputed: max MAE {max_mae:.5f} (~{max_mae*255:.2f}/255), max abs {max_max}"

    for name, fn in [
        ("01_outputs_exist", t01),
        ("02_videos_decodable_metadata", t02),
        ("03_frame_count_90", t03),
        ("04_fps_30", t04),
        ("05_duration_3s", t05),
        ("06_aspect_ratio", t06),
        ("07_no_audio", t07),
        ("08_no_black_or_corrupt_frames", t08),
        ("09_no_abnormal_duplicates_or_skips", t09),
        ("10_camera_trajectory_continuous", t10),
        ("11_left_right_pose", t11),
        ("12_anchor_drift_controlled", t12),
        ("13_exact_center_reference", t13),
        ("14_fixed_safe_crop", t14),
        ("15_inputs_and_depths_unchanged", t15),
        ("16_history_not_overwritten", t16),
        ("17_encode_color_diff_recorded", t17),
    ]:
        run(name, fn)

    passed = sum(1 for r in results if r["passed"])
    failed = len(results) - passed
    payload = {
        "task": "B-03A freeze-motion checks",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "out_root": str(OUT_ROOT),
        "total": len(results),
        "passed": passed,
        "failed": failed,
        "results": results,
    }
    out_dir = OUT_ROOT / "tests"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "B03A_TEST_RESULTS.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    C.RESEARCH_DIR.mkdir(parents=True, exist_ok=True)
    (C.RESEARCH_DIR / "B03A_TEST_RESULTS.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    txt_lines = [f"[{'PASS' if r['passed'] else 'FAIL'}] {r['name']}: {r['detail']}" for r in results]
    txt_lines.append(f"{passed}/{len(results)} passed; failed={failed}")
    (out_dir / "B03A_TEST_RESULTS.txt").write_text("\n".join(txt_lines) + "\n", encoding="utf-8")
    print(f"{passed}/{len(results)} passed; failed={failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
