"""Read-only Motion Photo container parser and on-demand FFmpeg frame/PTS decoder."""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps


FFMPEG_DEFAULT = Path(r"G:\NRK-Spatial\tools\ffmpeg-win-x86_64-v7.1.exe")


@dataclass
class DecodedVideo:
    frames_rgb: np.ndarray          # (N, H, W, 3) uint8
    timestamps_s: np.ndarray        # (N,) float64 actual pts_time
    native_size: tuple[int, int]    # (W_disp, H_disp) after rotation
    decoded_size: tuple[int, int]   # (W_dec, H_dec)
    rotation_deg: float
    duration_s: float
    fps_reported: float
    presentation_ts_s: float | None
    mp4_offset: int
    mp4_bytes: int
    xmp_owner: str
    olive_version: str
    watermark_crop_frac: float = 0.0
    watermark_crop_px: int = 0


def detect_static_bottom_watermark_rows(frames_rgb: np.ndarray) -> int:
    """Detect baked-in static bright OEM watermark bar at the bottom of video frames.

    Checks temporal invariance (std across frames <= 2.5) + bright background (p80 >= 205)
    scanning upward from the bottom edge. Returns number of bottom rows to crop (0 if none).
    """
    n, h, w, _ = frames_rgb.shape
    if n < 3 or h < 64:
        return 0
    max_scan = int(round(h * 0.22))
    min_band = max(12, int(round(h * 0.04)))
    idx = np.linspace(0, n - 1, min(n, 16), dtype=int)
    sub = frames_rgb[idx, h - max_scan :, :, :].astype(np.float32)  # (K, max_scan, W, 3)
    # Per-row temporal std averaged across width & channels
    temp_std = np.mean(np.std(sub, axis=0), axis=(1, 2))  # (max_scan,)
    # Per-row bright background (80th percentile luminance, robust to dark logo text)
    lum = 0.299 * sub[..., 0] + 0.587 * sub[..., 1] + 0.114 * sub[..., 2]
    row_p80 = np.percentile(lum[0], 80.0, axis=1)  # (max_scan,)

    is_wm_row = ((row_p80 >= 155.0) | (np.percentile(lum[0], 20.0, axis=1) <= 30.0)) & (temp_std <= 0.8)
    # Scan upward from bottom
    crop = 0
    for r in range(max_scan - 1, -1, -1):
        if is_wm_row[r]:
            crop += 1
        else:
            break
    if crop < min_band:
        return 0
    return min(max_scan, crop + 4)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_motion_photo_container(raw: bytes) -> dict[str, Any]:
    """Parse XMP MotionPhoto / MicroVideo metadata and locate embedded MP4 bytes."""
    total = len(raw)
    if total < 1024:
        return {"ok": False, "error": "file_too_small"}

    head = raw[:262144].decode("latin1", errors="ignore")
    meta: dict[str, Any] = {}
    for key in [
        "MotionPhoto",
        "MotionPhotoVersion",
        "MotionPhotoPresentationTimestampUs",
        "MotionPhotoPrimaryPresentationTimestampUs",
        "MotionPhotoOwner",
        "OLivePhotoVersion",
        "MotionPhotoEditorFlag",
        "MicroVideo",
        "MicroVideoOffset",
        "MicroVideoPresentationTimestampUs",
    ]:
        m = re.search(rf'{key}\s*=\s*"([^"]+)"', head)
        if m:
            meta[key] = m.group(1)

    mp4_len = 0
    for block in re.findall(r"<Container:Item[^>]*/>|<rdf:li[^>]*>.*?</rdf:li>", head, flags=re.S):
        mime = re.search(r'Item:Mime="([^"]+)"', block)
        sem = re.search(r'Item:Semantic="([^"]+)"', block)
        length = re.search(r'Item:Length="(\d+)"', block)
        if (sem and sem.group(1) == "MotionPhoto") or (mime and mime.group(1) == "video/mp4"):
            if length:
                mp4_len = int(length.group(1))
                break

    if mp4_len <= 0 and "MicroVideoOffset" in meta:
        try:
            mp4_len = int(meta["MicroVideoOffset"])
        except ValueError:
            mp4_len = 0

    mp4_offset = -1
    mp4_sig = ""
    if 0 < mp4_len < total:
        cand = total - mp4_len
        if raw[cand + 4 : cand + 8] == b"ftyp":
            mp4_offset = cand
            mp4_sig = raw[cand + 4 : cand + 12].decode("ascii", errors="replace")

    if mp4_offset < 0:
        # Fallback: scan for trailing MP4 ftyp box
        for pat in (b"ftypmp42", b"ftypisom", b"ftypmp41"):
            idx = raw.rfind(pat)
            if idx >= 4:
                mp4_offset = idx - 4
                mp4_len = total - mp4_offset
                mp4_sig = raw[idx : idx + 8].decode("ascii", errors="replace")
                break

    if mp4_offset < 0 or mp4_len < 1024:
        return {"ok": False, "error": "no_embedded_mp4_found", "meta": meta}

    ts_us = None
    for k in (
        "MotionPhotoPresentationTimestampUs",
        "MotionPhotoPrimaryPresentationTimestampUs",
        "MicroVideoPresentationTimestampUs",
    ):
        if k in meta:
            try:
                v = int(meta[k])
                if v >= 0:
                    ts_us = v
                    break
            except ValueError:
                pass

    return {
        "ok": True,
        "mp4_offset": mp4_offset,
        "mp4_bytes": mp4_len,
        "mp4_sig": mp4_sig,
        "presentation_ts_s": (ts_us / 1e6) if ts_us is not None else None,
        "owner": meta.get("MotionPhotoOwner", "unknown"),
        "olive_version": meta.get("OLivePhotoVersion", meta.get("MotionPhotoEditorFlag", "unknown")),
        "meta": meta,
    }


def probe_mp4_stream(mp4_path: Path, ffmpeg_path: Path = FFMPEG_DEFAULT) -> dict[str, Any]:
    proc = subprocess.run(
        [str(ffmpeg_path), "-hide_banner", "-i", str(mp4_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    stderr = proc.stderr
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", stderr)
    duration_s = (
        int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
        if m_dur
        else 0.0
    )
    m_vid = re.search(
        r"Stream #\d+:\d+.*?Video:\s*([^,\n]+).*?,\s*(\d{3,4})x(\d{3,4})[^,\n]*.*?([\d.]+)\s*fps",
        stderr,
    )
    if not m_vid:
        return {"ok": False, "error": "no_video_stream_in_mp4", "stderr": stderr[-400:]}
    raw_w, raw_h = int(m_vid.group(2)), int(m_vid.group(3))
    fps = float(m_vid.group(4))
    codec = m_vid.group(1).strip().split()[0]

    m_rot = re.search(r"displaymatrix:\s*rotation of\s*([-\d.]+)\s*degrees", stderr)
    rot_deg = float(m_rot.group(1)) if m_rot else 0.0
    if abs(abs(rot_deg) - 90.0) < 1.0:
        disp_w, disp_h = raw_h, raw_w
    else:
        disp_w, disp_h = raw_w, raw_h

    return {
        "ok": True,
        "codec": codec,
        "raw_size": (raw_w, raw_h),
        "display_size": (disp_w, disp_h),
        "rotation_deg": rot_deg,
        "duration_s": duration_s,
        "fps": fps,
    }


def decode_live_video(
    image_path: Path,
    tmp_dir: Path,
    max_long_edge: int = 640,
    ffmpeg_path: Path = FFMPEG_DEFAULT,
) -> tuple[DecodedVideo | None, str | None]:
    """Decode all video frames + exact pts_time from a Motion Photo container."""
    if not image_path.is_file():
        return None, "file_not_found"

    try:
        raw = image_path.read_bytes()
    except Exception as exc:
        return None, f"read_error:{exc}"

    cinfo = parse_motion_photo_container(raw)
    if not cinfo.get("ok"):
        return None, str(cinfo.get("error", "container_parse_failed"))

    tmp_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="ag02_", suffix=".mp4", dir=str(tmp_dir))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw[cinfo["mp4_offset"] :])

        pinfo = probe_mp4_stream(tmp_path, ffmpeg_path=ffmpeg_path)
        if not pinfo.get("ok"):
            return None, str(pinfo.get("error", "probe_failed"))

        disp_w, disp_h = pinfo["display_size"]
        if max_long_edge > 0 and max(disp_w, disp_h) > max_long_edge:
            scale = max_long_edge / float(max(disp_w, disp_h))
            dec_w = max(16, int(round(disp_w * scale / 2.0)) * 2)
            dec_h = max(16, int(round(disp_h * scale / 2.0)) * 2)
        else:
            dec_w, dec_h = disp_w, disp_h

        vf = f"scale={dec_w}:{dec_h}:flags=bicubic,showinfo"
        cmd = [
            str(ffmpeg_path),
            "-hide_banner",
            "-vsync",
            "0",
            "-i",
            str(tmp_path),
            "-vf",
            vf,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=60)
        if proc.returncode != 0:
            err_tail = proc.stderr.decode("utf-8", errors="replace")[-300:]
            return None, f"ffmpeg_decode_failed:{err_tail}"

        stderr_txt = proc.stderr.decode("utf-8", errors="replace")
        pts_list = [
            float(m.group(1))
            for m in re.finditer(r"pts_time:\s*([-+]?\d+(?:\.\d+)?)", stderr_txt)
        ]

        frame_bytes = dec_w * dec_h * 3
        n_frames_buf = len(proc.stdout) // frame_bytes
        if n_frames_buf < 2:
            return None, f"too_few_decoded_frames:{n_frames_buf}"

        frames = np.frombuffer(
            proc.stdout[: n_frames_buf * frame_bytes], dtype=np.uint8
        ).reshape(n_frames_buf, dec_h, dec_w, 3).copy()

        if len(pts_list) >= n_frames_buf:
            ts = np.asarray(pts_list[:n_frames_buf], dtype=np.float64)
        else:
            fps = max(1.0, float(pinfo["fps"]))
            ts = np.arange(n_frames_buf, dtype=np.float64) / fps

        return (
            DecodedVideo(
                frames_rgb=frames,
                timestamps_s=ts,
                native_size=(disp_w, disp_h),
                decoded_size=(dec_w, dec_h),
                rotation_deg=float(pinfo["rotation_deg"]),
                duration_s=float(pinfo["duration_s"]),
                fps_reported=float(pinfo["fps"]),
                presentation_ts_s=cinfo["presentation_ts_s"],
                mp4_offset=int(cinfo["mp4_offset"]),
                mp4_bytes=int(cinfo["mp4_bytes"]),
                xmp_owner=str(cinfo["owner"]),
                olive_version=str(cinfo["olive_version"]),
            ),
            None,
        )
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def decode_selected_native_frames(
    image_path: Path,
    frame_indices: list[int],
    tmp_dir: Path,
    ffmpeg_path: Path = FFMPEG_DEFAULT,
) -> dict[int, np.ndarray]:
    """Decode only specific frame indices at full native display resolution."""
    raw = image_path.read_bytes()
    cinfo = parse_motion_photo_container(raw)
    if not cinfo.get("ok"):
        return {}

    tmp_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="ag02_nat_", suffix=".mp4", dir=str(tmp_dir))
    tmp_path = Path(tmp_name)
    want = sorted(set(int(i) for i in frame_indices))
    out: dict[int, np.ndarray] = {}
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw[cinfo["mp4_offset"] :])
        pinfo = probe_mp4_stream(tmp_path, ffmpeg_path=ffmpeg_path)
        if not pinfo.get("ok"):
            return {}
        disp_w, disp_h = pinfo["display_size"]
        expr = "+".join(f"eq(n\\,{idx})" for idx in want)
        cmd = [
            str(ffmpeg_path),
            "-hide_banner",
            "-vsync",
            "0",
            "-i",
            str(tmp_path),
            "-vf",
            f"select='{expr}'",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=60)
        if proc.returncode != 0:
            return {}
        frame_bytes = disp_w * disp_h * 3
        n_got = len(proc.stdout) // frame_bytes
        for i in range(min(n_got, len(want))):
            buf = proc.stdout[i * frame_bytes : (i + 1) * frame_bytes]
            out[want[i]] = np.frombuffer(buf, dtype=np.uint8).reshape(disp_h, disp_w, 3).copy()
        return out
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def compute_sharpness_laplacian(gray: np.ndarray) -> float:
    """Variance of 4-neighbor Laplacian on float32 [0, 1] grayscale image."""
    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
    )
    return float(np.var(lap) * 1e4)


def select_reference_frame(
    frames_rgb: np.ndarray,
    timestamps_s: np.ndarray,
    presentation_ts_s: float | None,
    window_half_s: float = 0.25,
) -> dict[str, Any]:
    """Select a sharp middle video frame near presentation_ts_s (or clip midpoint)."""
    n = len(frames_rgb)
    grays = (
        0.299 * frames_rgb[..., 0].astype(np.float32)
        + 0.587 * frames_rgb[..., 1].astype(np.float32)
        + 0.114 * frames_rgb[..., 2].astype(np.float32)
    ) / 255.0
    sharpness = np.array([compute_sharpness_laplacian(g) for g in grays], dtype=np.float64)

    t_min, t_max = float(timestamps_s[0]), float(timestamps_s[-1])
    if presentation_ts_s is not None and (t_min - 0.1 <= presentation_ts_s <= t_max + 0.1):
        t_target = float(presentation_ts_s)
        target_source = "xmp_presentation_ts"
    else:
        t_target = 0.5 * (t_min + t_max)
        target_source = "clip_midpoint_fallback"

    # Restrict to middle 60% of clip and within window_half_s of t_target
    lo_idx = max(1, int(0.15 * n))
    hi_idx = min(n - 2, int(0.85 * n))
    cand_indices = [
        i for i in range(lo_idx, hi_idx + 1) if abs(float(timestamps_s[i]) - t_target) <= window_half_s
    ]
    if not cand_indices:
        # Nearest 5 frames to t_target inside [lo_idx, hi_idx]
        order = sorted(range(lo_idx, hi_idx + 1), key=lambda i: abs(float(timestamps_s[i]) - t_target))
        cand_indices = order[: max(1, min(5, len(order)))]

    # Pick sharpest among candidates (tie-break by closeness to t_target)
    best_idx = max(
        cand_indices,
        key=lambda i: (sharpness[i], -abs(float(timestamps_s[i]) - t_target)),
    )
    return {
        "ref_idx": int(best_idx),
        "ref_ts_s": float(timestamps_s[best_idx]),
        "target_ts_s": float(t_target),
        "target_source": target_source,
        "ref_sharpness": float(sharpness[best_idx]),
        "median_sharpness": float(np.median(sharpness)),
        "all_sharpness": sharpness,
        "grays": grays,
    }
