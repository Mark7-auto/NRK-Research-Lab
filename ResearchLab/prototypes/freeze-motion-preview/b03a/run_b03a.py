"""B-03A Freeze Motion first viewable prototype runner."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

_THIS_DIR = Path(__file__).resolve().parent
_PROTO_DIR = _THIS_DIR.parent
if str(_PROTO_DIR) not in sys.path:
    sys.path.insert(0, str(_PROTO_DIR))

from b03a import config as C  # noqa: E402
from b03a.core import (  # noqa: E402
    build_ffmpeg_cmd,
    crop_result,
    decode_frame_at,
    ensure_fresh_output,
    ffmpeg_version,
    historical_checksums,
    iter_raw_frames,
    load_b026_params,
    load_b02_params,
    load_library_manifest,
    load_prepared_sample,
    make_frame_plan,
    manifest_by_file,
    probe_video,
    process_memory_peak_mb,
    render_at_theta,
    render_center_reference,
    resolve_theta_max,
    save_rgb_png,
    sha256_file,
    to_u8,
    video_id,
)
from b03a.viewer import write_viewer  # noqa: E402


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    keys: list[str] = []
    for r in rows:
        for k in r.keys():
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in keys})


def _font(size: int = 16):
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def _text_draw(draw: ImageDraw.ImageDraw, xy, text, size=14, fill=(230, 230, 235)):
    draw.text(xy, text, fill=fill, font=_font(size))


def build_contact_sheet(tiles: list[tuple[Path, str]], out_path: Path, cols: int, tile_w: int, title: str) -> None:
    imgs = [Image.open(p).convert("RGB") for p, _ in tiles]
    labels = [lb for _, lb in tiles]
    h0 = int(round(imgs[0].height * tile_w / imgs[0].width))
    rows = (len(imgs) + cols - 1) // cols
    pad = 8
    header = 34
    cap = 24
    W = cols * tile_w + (cols + 1) * pad
    H = header + rows * (h0 + cap) + (rows + 1) * pad
    canvas = Image.new("RGB", (W, H), (18, 20, 26))
    d = ImageDraw.Draw(canvas)
    _text_draw(d, (pad, 8), title, 16, (245, 245, 250))
    for idx, (im, lb) in enumerate(zip(imgs, labels)):
        r, c = divmod(idx, cols)
        x = pad + c * (tile_w + pad)
        y = header + pad + r * (h0 + cap + pad)
        canvas.paste(im.resize((tile_w, h0), Image.Resampling.LANCZOS), (x, y))
        _text_draw(d, (x, y + h0 + 3), lb, 12, (180, 186, 200))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def build_holes_strip(frames: list[tuple[Path, str]], out_path: Path, title: str, tile_w: int = 360) -> None:
    imgs = [Image.open(p).convert("RGB") for p, _ in frames]
    labels = [lb for _, lb in frames]
    cols = len(imgs)
    h0 = int(round(imgs[0].height * tile_w / imgs[0].width))
    pad = 6
    header = 30
    cap = 20
    W = cols * tile_w + (cols + 1) * pad
    H = header + h0 + cap + 2 * pad
    canvas = Image.new("RGB", (W, H), (18, 20, 26))
    d = ImageDraw.Draw(canvas)
    _text_draw(d, (pad, 6), title, 14, (245, 245, 250))
    for idx, (im, lb) in enumerate(zip(imgs, labels)):
        x = pad + idx * (tile_w + pad)
        y = header + pad
        canvas.paste(im.resize((tile_w, h0), Image.Resampling.LANCZOS), (x, y))
        _text_draw(d, (x, y + h0 + 2), lb, 11, (180, 186, 200))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def env_info() -> dict:
    info = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "processor": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", ""),
        "cpu_count": os.cpu_count(),
        "gpu_name": None,
        "cuda_available": None,
        "gpu_backend": "cpu (NumPy/Python rendering; CUDA not used for B-03A)",
    }
    try:
        import torch
        info["torch"] = torch.__version__
        info["cuda_available"] = bool(torch.cuda.is_available())
        if torch.cuda.is_available():
            info["gpu_name"] = torch.cuda.get_device_name(0)
    except Exception as exc:  # noqa: BLE001
        info["torch_error"] = str(exc)
    return info


def render_video(
    sample: dict, variant: str, ffmpeg: Path, out_root: Path, env: dict, ff_ver: str,
) -> tuple[dict, list[dict]]:
    vinfo = C.VARIANTS[variant]
    vid = video_id(sample["key"], variant)
    target = float(vinfo["target"])
    sol = resolve_theta_max(sample, target)
    theta_max = float(sol["theta_deg"])
    plan = make_frame_plan(theta_max)
    out_w, out_h = sample["out_w"], sample["out_h"]
    crop = sample["crop"]
    video_path = out_root / "videos" / f"{vid}.mp4"
    video_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_ffmpeg_cmd(ffmpeg, video_path, out_w, out_h)
    t_video0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    render_ms_list: list[float] = []
    rows: list[dict] = []
    err = b""
    encode_ok = False
    keyframe_paths: dict[int, Path] = {}
    hole_paths: list[tuple[Path, str]] = []
    frame45_rgb: np.ndarray | None = None
    try:
        for fr in plan:
            theta = fr["theta_deg"]
            out = render_at_theta(sample, theta)
            ms = float(out["render_ms"])
            render_ms_list.append(ms)
            res = out["res"]
            motion = out["motion"]
            mf = out["metrics_full"]
            mc = out["metrics_crop"]
            pose = out["pose"]
            R = np.asarray(pose["R"], dtype=float)
            cpos = np.asarray(pose["C"], dtype=float)
            visible = float(motion["actual_relative_parallax"]) * sample["pre_w"] / sample["out_w"]
            row = {
                "video_id": vid, "sample_id": sample["key"], "variant": variant,
                "target_parallax_pct": round(target * 100.0, 3),
                "frame_index": fr["frame_index"], "time_s": round(fr["time_s"], 5),
                "t": round(fr["t"], 6), "s": round(fr["s"], 6), "theta_deg": round(theta, 6),
                "camera_C_x": float(cpos[0]), "camera_C_y": float(cpos[1]), "camera_C_z": float(cpos[2]),
                "rotation_axis": "y", "rotation_angle_deg": round(theta, 6),
                "R00": float(R[0, 0]), "R01": float(R[0, 1]), "R02": float(R[0, 2]),
                "R10": float(R[1, 0]), "R11": float(R[1, 1]), "R12": float(R[1, 2]),
                "R20": float(R[2, 0]), "R21": float(R[2, 1]), "R22": float(R[2, 2]),
                "target_parallax_full_fraction": target,
                "actual_parallax_full_fraction": float(motion["actual_relative_parallax"]),
                "actual_parallax_visible_fraction": visible,
                "actual_parallax_visible_pct": round(visible * 100.0, 5),
                "anchor_pixel_x": float(sample["anchor"]["anchor_pixel_x"]),
                "anchor_pixel_y": float(sample["anchor"]["anchor_pixel_y"]),
                "anchor_drift_px": float(motion["anchor_drift_px"]),
                "anchor_in_frame": bool(motion["anchor_in_frame"]),
                "render_ms": ms,
                "uncovered_full": float(mf["uncovered_fraction"]),
                "border_full": float(mf["border_fraction"]),
                "internal_full": float(mf["internal_hole_fraction"]),
                "uncovered_crop": float(mc["uncovered_fraction"]),
                "border_crop": float(mc["border_fraction"]),
                "internal_crop": float(mc["internal_hole_fraction"]),
                "covered_crop": float(mc["covered_fraction"]),
                "sharpness_crop": float(mc["sharpness_luma_grad_mean"]),
                "conflict_crop": float(mc.get("conflict_fraction", 0.0)),
                "video_width": out_w, "video_height": out_h,
            }
            rows.append(row)
            u8 = to_u8(res["rgb"])
            if proc.stdin is not None:
                proc.stdin.write(u8.tobytes())
            if fr["frame_index"] in C.KEYFRAME_INDICES:
                kp = out_root / "keyframes" / f"{vid}_f{fr['frame_index']:02d}.png"
                save_rgb_png(res["rgb"], kp)
                keyframe_paths[fr["frame_index"]] = kp
                up = out_root / "uncropped_keyframes" / f"{vid}_f{fr['frame_index']:02d}.png"
                save_rgb_png(out["res_full"]["rgb"], up)
                diag = res["rgb"].copy()
                mask = res["mask"]
                diag[~mask] = np.array([1.0, 0.0, 1.0], dtype=np.float32)
                dp = out_root / "diagnostics" / f"{vid}_f{fr['frame_index']:02d}_magenta.png"
                save_rgb_png(diag, dp)
                hole_paths.append((dp, f"f{fr['frame_index']}"))
                if fr["frame_index"] == C.CENTER_FRAME:
                    frame45_rgb = u8.copy()
    finally:
        if proc.stdin is not None:
            try:
                proc.stdin.close()
            except Exception:
                pass
        err = proc.stderr.read() if proc.stderr is not None else b""
        if proc.stderr is not None:
            proc.stderr.close()
        rc = proc.wait()
        encode_ok = rc == 0
    encode_total_s = time.perf_counter() - t_video0
    if not encode_ok:
        raise RuntimeError(f"ffmpeg failed for {vid}: {err.decode('utf-8', 'replace')[:500]}")
    meta = probe_video(ffmpeg, video_path)
    probe_dims = (meta.get("width"), meta.get("height"))
    if probe_dims != (out_w, out_h):
        raise RuntimeError(f"encoded dims mismatch {vid}: {probe_dims} vs {(out_w, out_h)}")
    dec = decode_frame_at(ffmpeg, video_path, out_w, out_h, C.CENTER_FRAME)
    dec_diff = np.abs(dec.astype(np.float32) - frame45_rgb.astype(np.float32))
    decode_mae = float(dec_diff.mean() / 255.0)
    decode_max = int(dec_diff.max())
    if frame45_rgb is None:
        raise RuntimeError(f"no frame45 captured for {vid}")
    frame45_rgb_int = frame45_rgb
    del frame45_rgb_int

    # per-video contact sheet
    ref_png = out_root / "center_reference" / f"{sample['key']}_center_exact.png"
    tiles = [(ref_png, "center 0deg (exact ref)")] + [
        (keyframe_paths[i], f"frame {i} ({i / C.FPS:.2f}s)") for i in C.KEYFRAME_INDICES
    ]
    build_contact_sheet(
        tiles, out_root / "contact_sheets" / f"{vid}_contact_sheet.png", cols=3, tile_w=480,
        title=f"B-03A | {vid} | {sample['file']} | target {vinfo['label']} | crop 1.05x",
    )
    build_holes_strip(
        hole_paths, out_root / "diagnostics" / f"{vid}_holes_strip.png",
        title=f"B-03A holes (magenta) | {vid} | frames {','.join(str(i) for i in C.KEYFRAME_INDICES)}",
    )

    renders = np.asarray(render_ms_list, dtype=float)
    vbytes = video_path.stat().st_size
    total_s = time.perf_counter() - t_video0
    anchor_drift_max = max(float(r["anchor_drift_px"]) for r in rows)
    ln = sample["mapping_meta"]
    row = {
        "video_id": vid, "sample_id": sample["key"], "sample_name": sample["name"],
        "variant": variant, "target_parallax_pct": round(target * 100.0, 3),
        "sample_file": sample["file"], "input_sha256": sample["input_sha256"],
        "input_width": sample["orig_w"], "input_height": sample["orig_h"],
        "pre_width": sample["pre_w"], "pre_height": sample["pre_h"],
        "video_width": out_w, "video_height": out_h,
        "crop_factor_requested": C.CROP_FACTOR,
        "crop_factor_x_actual": sample["pre_w"] / out_w,
        "crop_factor_y_actual": sample["pre_h"] / out_h,
        "crop_x0": crop["x0"], "crop_y0": crop["y0"], "crop_x1": crop["x1"], "crop_y1": crop["y1"],
        "depth_raw_shape": json.dumps(sample["depth_raw_shape"]),
        "depth_pre_shape": json.dumps(sample["depth_pre_shape"]),
        "depth_mapping": C.DEPTH_MAPPING, "anchor_strategy": C.ANCHOR_STRATEGY,
        "anchor_depth": sample["anchor"]["anchor_depth"],
        "anchor_world_x": float(np.asarray(sample["anchor"]["anchor_world"])[0]),
        "anchor_world_y": float(np.asarray(sample["anchor"]["anchor_world"])[1]),
        "anchor_world_z": float(np.asarray(sample["anchor"]["anchor_world"])[2]),
        "render_method": C.RENDER_METHOD,
        "theta_max_deg": theta_max, "theta_min_deg": -theta_max, "theta_max_positive_deg": theta_max,
        "solver_reached": bool(sol["reached"]), "solver_iterations": int(sol["iters"]),
        "actual_parallax_full_fraction": max(float(r["actual_parallax_full_fraction"]) for r in rows),
        "actual_parallax_visible_fraction": max(float(r["actual_parallax_visible_fraction"]) for r in rows),
        "actual_parallax_visible_pct": round(max(float(r["actual_parallax_visible_fraction"]) for r in rows) * 100.0, 5),
        "ffmpeg_version": ff_ver, "codec": meta["codec"], "pix_fmt": meta["pix_fmt"],
        "color_range": meta["color_range"], "color_space": meta["color_space"],
        "color_primaries": meta["color_primaries"], "color_transfer": meta["color_transfer"],
        "fps_requested": C.FPS, "fps_actual": meta["fps"], "frame_count": C.FRAME_COUNT,
        "duration_s": meta["duration_s"],
        "render_mean_ms": float(renders.mean()), "render_median_ms": float(np.median(renders)),
        "render_p95_ms": float(np.percentile(renders, 95)), "render_total_s": float(renders.sum() / 1000.0),
        "encode_total_s": encode_total_s, "end_to_end_s": total_s,
        "process_peak_ram_mb": float(process_memory_peak_mb()),
        "gpu_name": env.get("gpu_name") or "", "gpu_backend": env.get("gpu_backend", ""),
        "cpu_name": env.get("processor") or "", "compute_backend": "cpu",
        "video_bytes": vbytes, "video_sha256": sha256_file(video_path), "ffmpeg_exit_code": 0,
        "center_mae_rgb": sample["center"]["center_mae_rgb"],
        "center_psnr_db": sample["center"]["center_psnr_db"],
        "center_coverage": sample["center"]["center_coverage"],
        "frame45_decode_mae_rgb": decode_mae, "frame45_decode_max_abs": decode_max,
        "audio_tracks": meta["audio_tracks"],
        "encoded_metadata_raw": " | ".join([ln for ln in (meta["raw"] or "").splitlines() if "Stream" in ln or "Duration" in ln]),
        "anchor_drift_max_px": anchor_drift_max,
    }
    return row, rows


def build_sample_contact_sheet(sample_key: str, out_root: Path) -> Path | None:
    present = [v for v in ("M1", "M2", "M3", "M4") if sample_key in C.VARIANTS[v]["samples"]]
    tiles: list[tuple[Path, str]] = []
    for v in present:
        vid = video_id(sample_key, v)
        for i in C.KEYFRAME_INDICES:
            p = out_root / "keyframes" / f"{vid}_f{i:02d}.png"
            if not p.exists():
                return None
            tiles.append((p, f"{v} {C.VARIANTS[v]['label']} f{i}"))
    if not tiles:
        return None
    out_path = out_root / "contact_sheets" / f"sample_{sample_key}_all_variants_contact_sheet.png"
    build_contact_sheet(
        tiles, out_path, cols=len(C.KEYFRAME_INDICES), tile_w=320,
        title=f"B-03A | sample {sample_key} {C.SAMPLE_NAMES[sample_key]} | keyframes 0,22,45,67,89 | rows={','.join(present)}",
    )
    return out_path


def export_research_copies(out_root: Path) -> None:
    C.RESEARCH_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("B03A_VIDEO_BENCHMARK.csv", "B03A_FRAME_METRICS.csv", "B03A_CAMERA_PARAMETERS.json", "viewer_manifest.json"):
        src = out_root / name
        if src.exists():
            (C.RESEARCH_DIR / name).write_bytes(src.read_bytes())


def run(out_root: Path, ffmpeg: Path, sample_keys: list[str] | None = None, variants: list[str] | None = None) -> int:
    t_all0 = time.perf_counter()
    sample_keys = sample_keys or C.ALL_SAMPLES
    variants = variants or list(C.VARIANTS.keys())
    for k in sample_keys:
        if k not in C.ALL_SAMPLES:
            raise ValueError(f"unknown sample {k}")
    for v in variants:
        if v not in C.VARIANTS:
            raise ValueError(f"unknown variant {v}")
    if not ffmpeg.exists():
        raise FileNotFoundError(f"ffmpeg not found: {ffmpeg}")
    ensure_fresh_output(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    for d in ("videos", "keyframes", "uncropped_keyframes", "diagnostics", "contact_sheets", "center_reference", "reference_images", "tests"):
        (out_root / d).mkdir(parents=True, exist_ok=True)

    b02_params = load_b02_params()
    b26_params = load_b026_params()
    manifest = load_library_manifest()
    m_by_file = manifest_by_file(manifest)
    env = env_info()
    ff_ver = ffmpeg_version(ffmpeg)
    guards = historical_checksums()
    sample_params_by_key = b02_params["samples"]

    print(f"[B-03A] env={env['platform']} cpu={env.get('processor')} gpu={env.get('gpu_name')} cuda={env.get('cuda_available')}", flush=True)
    print(f"[B-03A] ffmpeg={ff_ver}", flush=True)

    requested_pairs = []
    for v in variants:
        for k in C.VARIANTS[v]["samples"]:
            if k in sample_keys:
                requested_pairs.append((k, v))
    if not requested_pairs:
        raise ValueError("no sample/variant pairs selected")

    samples: dict[str, dict] = {}
    for k in sample_keys:
        sample = load_prepared_sample(k, b02_params, b26_params)
        rec = m_by_file.get(sample["file"])
        if rec is None:
            raise RuntimeError(f"sample missing in library manifest: {sample['file']}")
        if str(rec.get("sha256", "")).lower() != str(sample_params_by_key[k].get("input_sha256", "")).lower():
            raise RuntimeError(f"B-02 input sha mismatch for {k}")
        if sha256_file(sample["path"]) != str(rec["sha256"]).lower():
            raise RuntimeError(f"input sha changed for {k}: {sample['path']}")
        sample["input_sha256"] = sha256_file(sample["path"])
        sample["library_manifest_sha256"] = str(rec["sha256"]).lower()
        sample["depth_sha256"] = sha256_file(sample["depth_path"])
        sample["center"] = render_center_reference(sample)
        save_rgb_png(sample["center"]["reference_rgb"], out_root / "center_reference" / f"{k}_center_exact.png")
        save_rgb_png(sample["center"]["res_full"]["rgb"], out_root / "center_reference" / f"{k}_center_exact_full.png")
        samples[k] = sample
        print(f"[B-03A] sample {k} {sample['file']}: {sample['orig_w']}x{sample['orig_h']} pre={sample['pre_w']}x{sample['pre_h']} out={sample['out_w']}x{sample['out_h']} anchor_z={sample['anchor']['anchor_depth']:.4f} center_mae={sample['center']['center_mae_rgb']:.5f}", flush=True)

    video_rows: list[dict] = []
    frame_rows: list[dict] = []
    benchmark_path = out_root / "B03A_VIDEO_BENCHMARK.csv"
    frame_path = out_root / "B03A_FRAME_METRICS.csv"
    for (k, v) in requested_pairs:
        row, frows = render_video(samples[k], v, ffmpeg, out_root, env, ff_ver)
        video_rows.append(row)
        frame_rows.extend(frows)
        write_csv(benchmark_path, video_rows)
        write_csv(frame_path, frame_rows)
        print(f"[B-03A] done {row['video_id']}: {row['video_width']}x{row['video_height']} {row['video_bytes']} B render_mean={row['render_mean_ms']:.1f}ms total={row['end_to_end_s']:.1f}s md5-free sha={row['video_sha256'][:12]}", flush=True)

    # sample-level contact sheets
    for k in sample_keys:
        p = build_sample_contact_sheet(k, out_root)
        if p:
            print(f"[B-03A] contact sheet {p.name}", flush=True)

    # viewer + manifest + reference images
    viewer_path = write_viewer(samples, out_root)

    params = {
        "task": "NRK Research Lab / B-03A Freeze Motion First Viewable Prototype",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "repo": str(C.REPO_ROOT),
        "baseline": {
            "b02_params": str(C.B02_PARAMS_PATH),
            "b026_params": str(C.B026_PARAMS_PATH),
            "b01_run_id": C.B01_RUN_ID,
            "fixed_technique": {"depth_model": "Depth Anything V2 Small", "depth_input_short_side": 518,
                               "refinement": "R0 raw depth", "anchor": C.ANCHOR_STRATEGY,
                               "mapping": C.DEPTH_MAPPING, "renderer": C.RENDER_METHOD},
        },
        "definitions": {
            "working_canvas": {"short_side": C.PRE_SHORT, "vfov_deg": C.VFOV_DEG, "note": "pre-crop 720p-equivalent canvas"},
            "output_video": {"short_side": C.DEPTH_SHORT, "crop_factor": C.CROP_FACTOR,
                             "note": "crop applied after full B-02.6 projection on the pre-crop canvas; fixed for entire video"},
            "target_parallax": "p_full = |median(du_far)-median(du_near)| / pre_width, where near/far are P10/P90 z layers of D3_LOG z; target values follow B-02.6 definition on the pre-crop 720-class canvas",
            "visible_parallax": "p_visible = p_full * pre_width / out_width (about 1.05x p_full after 1.05x centered crop)",
            "trajectory": "t = frame_index/(N-1); s = -cos(pi*t); theta_deg = s * theta_max; camera C = w_anchor - R(theta) @ w_anchor; R = rotation about y axis; left limit -theta_max, center 0 at frame 45 (N=90 has no exact center frame; center reference rendered separately at 0 deg), right limit +theta_max",
            "anchor": "A1: median of D3_LOG z in central 50% box; anchor pixel = image center",
            "near_far_reference": "P10/P90 of valid positive D3_LOG z",
            "holes": "P1 footprint + Z-buffer; holes kept; diagnostics show uncovered pixels in magenta; no AI inpainting/segmentation/refill",
            "color_pipeline": "raw RGB frames -> ffmpeg scale full->limited bt709 matrix -> yuv420p -> libx264; metadata bt709/tv set via setparams and encoder flags",
        },
        "samples": {
            k: {
                "file": str(samples[k]["path"]), "input_sha256": samples[k]["input_sha256"],
                "library_manifest_sha256": samples[k]["library_manifest_sha256"],
                "depth_path": str(samples[k]["depth_path"]), "depth_sha256": samples[k]["depth_sha256"],
                "depth_raw_shape": samples[k]["depth_raw_shape"], "depth_pre_shape": samples[k]["depth_pre_shape"],
                "orig_size": [samples[k]["orig_w"], samples[k]["orig_h"]],
                "pre_size": [samples[k]["pre_w"], samples[k]["pre_h"]],
                "out_size": [samples[k]["out_w"], samples[k]["out_h"]],
                "crop": samples[k]["crop"],
                "crop_factor_x_actual": samples[k]["pre_w"] / samples[k]["out_w"],
                "crop_factor_y_actual": samples[k]["pre_h"] / samples[k]["out_h"],
                "mapping": samples[k]["mapping_meta"],
                "anchor": {kk: (vv.tolist() if isinstance(vv, np.ndarray) else vv) for kk, vv in samples[k]["anchor"].items()},
                "center_reference": {
                    "theta_deg": 0.0, "mae_rgb": samples[k]["center"]["center_mae_rgb"],
                    "psnr_db": samples[k]["center"]["center_psnr_db"],
                    "coverage": samples[k]["center"]["center_coverage"],
                },
            } for k in sample_keys
        },
        "variants": {v: {"target_full_fraction": C.VARIANTS[v]["target"], "target_pct": C.VARIANTS[v]["target"] * 100,
                         "code": C.VARIANTS[v]["code"], "samples": C.VARIANTS[v]["samples"]} for v in C.VARIANTS},
        "solver": {f"{r['video_id']}": r for r in video_rows},
        "videos": {r["video_id"]: r for r in video_rows},
        "environment": env,
        "ffmpeg": {"path": str(ffmpeg), "version": ff_ver, "crf": C.CRF, "preset": C.PRESET},
        "historical_guard_sha256": guards,
        "privacy": "All private images/videos/keyframes stay under outputs/b03a-freeze-motion; research copies contain only CSV/JSON/report figures, no private source photos/videos",
        "artifacts": {"viewer": str(viewer_path), "video_count": len(video_rows)},
        "total_wall_time_s": time.perf_counter() - t_all0,
    }
    (out_root / "B03A_CAMERA_PARAMETERS.json").write_text(json.dumps(params, ensure_ascii=False, indent=2), encoding="utf-8")
    export_research_copies(out_root)
    print(f"[B-03A] finished {len(video_rows)} videos in {time.perf_counter() - t_all0:.1f}s -> {out_root}", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="B-03A Freeze Motion first viewable prototype")
    ap.add_argument("--out-root", default=str(C.OUTPUT_ROOT))
    ap.add_argument("--ffmpeg", default=str(C.FFMPEG_DEFAULT))
    ap.add_argument("--samples", default="")
    ap.add_argument("--variants", default="")
    args = ap.parse_args(argv)
    sample_keys = [s for s in args.samples.split(",") if s] or None
    variants = [s for s in args.variants.split(",") if s] or None
    return run(Path(args.out_root), Path(args.ffmpeg), sample_keys, variants)


if __name__ == "__main__":
    raise SystemExit(main())
