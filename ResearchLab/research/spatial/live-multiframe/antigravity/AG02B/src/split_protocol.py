"""Stage 0: Timestamp-only frame-level holdout split and protocol freezing.

Strictly reads ONLY timestamps / container metadata (no pixel content used for splitting).
Guarantees disjointness between selection_indices, guard_indices, and verify_indices,
and enforces a minimum temporal gap between any selection frame and any verify frame.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from . import AG02_ROOT  # ensures AG02 is on sys.path
from src.container import (
    FFMPEG_DEFAULT,
    parse_motion_photo_container,
    probe_mp4_stream,
    sha256_file,
)


def sha256_json_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract_timestamps_only(
    image_path: Path,
    tmp_dir: Path,
    ffmpeg_path: Path = FFMPEG_DEFAULT,
) -> tuple[dict[str, Any] | None, str | None]:
    """Extract embedded MP4 timestamps and metadata WITHOUT decoding pixels for selection."""
    if not image_path.exists():
        return None, f"file_not_found:{image_path.name}"
    try:
        raw = image_path.read_bytes()
    except Exception as exc:
        return None, f"read_error:{exc}"

    meta = parse_motion_photo_container(raw)
    if meta["mp4_offset"] is None or meta["mp4_bytes"] < 1024:
        return None, "no_embedded_mp4"

    tmp_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=tmp_dir, suffix=".mp4", delete=False) as tf:
        mp4_path = Path(tf.name)
        tf.write(raw[meta["mp4_offset"] :])

    try:
        probe = probe_mp4_stream(mp4_path, ffmpeg_path=ffmpeg_path)
        if not probe.get("ok", False):
            return None, probe.get("error", "invalid_mp4_stream")

        # Use ffmpeg null sink + showinfo to extract exact PTS timestamps without writing frames
        cmd = [
            str(ffmpeg_path),
            "-hide_banner",
            "-i",
            str(mp4_path),
            "-vf",
            "showinfo",
            "-f",
            "null",
            "-",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45)
        import re

        pts_matches = re.findall(r"pts_time:([0-9eE.+\-]+)", proc.stderr)
        timestamps = np.array([float(x) for x in pts_matches], dtype=np.float64)
        if len(timestamps) < 5:
            return None, f"too_few_timestamps:{len(timestamps)}"

        dur = float(timestamps[-1] - timestamps[0]) if len(timestamps) > 1 else probe["duration_s"]
        return {
            "n_frames_total": int(len(timestamps)),
            "timestamps_s": [round(float(t), 6) for t in timestamps],
            "duration_s": round(float(dur), 4),
            "fps_reported": round(float(probe["fps"]), 3),
            "rotation_deg": float(probe["rotation_deg"]),
            "presentation_ts_s": meta.get("presentation_ts_s"),
            "xmp_owner": meta.get("xmp_owner", ""),
            "olive_version": meta.get("olive_version", ""),
        }, None
    except Exception as exc:
        return None, f"timestamp_extract_error:{exc}"
    finally:
        try:
            mp4_path.unlink(missing_ok=True)
        except Exception:
            pass


def split_frames_by_timestamp(
    timestamps_s: np.ndarray,
    presentation_ts_s: float | None,
    guard_dt_s: float = 0.06,
    ref_protect_half_s: float = 0.28,
    max_verify_per_side: int = 3,
    min_verify_spacing_s: float = 0.18,
) -> dict[str, Any]:
    """Deterministically partition frame indices into selection / guard / verify using ONLY timestamps."""
    n = int(len(timestamps_s))
    ts = np.asarray(timestamps_s, dtype=np.float64)
    if n < 6:
        return {
            "selection_indices": list(range(n)),
            "guard_indices": [],
            "verify_indices": [],
            "anchor_ts_s": float(ts[n // 2]) if n > 0 else 0.0,
            "min_sel_ver_gap_s": None,
            "disjoint_ok": True,
        }

    t_min, t_max = float(ts[0]), float(ts[-1])
    if presentation_ts_s is not None and (t_min - 0.5) <= presentation_ts_s <= (t_max + 0.5):
        anchor_ts = float(np.clip(presentation_ts_s, t_min, t_max))
    else:
        anchor_ts = float(0.5 * (t_min + t_max))

    verify_set: set[int] = set()

    def _pick_side(side_lo: float, side_hi: float) -> list[int]:
        if side_hi - side_lo < 0.08:
            return []
        cand_mask = (ts >= side_lo) & (ts <= side_hi)
        cand_idxs = np.where(cand_mask)[0]
        if len(cand_idxs) == 0:
            return []
        # Number of verify frames on this side scales gently with span
        span = float(ts[cand_idxs[-1]] - ts[cand_idxs[0]])
        k = min(max_verify_per_side, max(1, int(span / max(min_verify_spacing_s, 0.10)) + 1))
        if k == 1:
            targets = [0.5 * (ts[cand_idxs[0]] + ts[cand_idxs[-1]])]
        else:
            # Place targets strictly inside [lo, hi] at 20%, 55%, 85% to leave endpoints available for selection
            fracs = np.linspace(0.20, 0.85, k)
            targets = [float(ts[cand_idxs[0]] + f * span) for f in fracs]

        picked: list[int] = []
        for tgt in targets:
            idx = int(cand_idxs[int(np.argmin(np.abs(ts[cand_idxs] - tgt)))])
            if all(abs(float(ts[idx] - ts[p])) >= min_verify_spacing_s * 0.8 for p in picked):
                picked.append(idx)
        return picked

    left_picks = _pick_side(t_min + 0.04, anchor_ts - ref_protect_half_s)
    right_picks = _pick_side(anchor_ts + ref_protect_half_s, t_max - 0.04)

    for idx in left_picks + right_picks:
        verify_set.add(int(idx))

    # Fallback for very short clips (< 0.7s) where both sides outside ref_protect_half_s are empty
    if not verify_set:
        outer = np.where(np.abs(ts - anchor_ts) >= max(0.15, guard_dt_s * 2.0))[0]
        if len(outer) > 0:
            verify_set.add(int(outer[len(outer) // 2]))

    verify_indices = sorted(verify_set)

    # Guard band: any non-verify frame within guard_dt_s of any verify frame
    guard_set: set[int] = set()
    for i in range(n):
        if i in verify_set:
            continue
        if any(abs(float(ts[i] - ts[v])) < guard_dt_s for v in verify_indices):
            guard_set.add(i)

    selection_indices = [i for i in range(n) if (i not in verify_set and i not in guard_set)]
    guard_indices = sorted(guard_set)

    # Hard assertions
    sel_s, grd_s, ver_s = set(selection_indices), set(guard_indices), set(verify_indices)
    assert len(sel_s & ver_s) == 0, "LEAKAGE: selection and verify overlap!"
    assert len(sel_s & grd_s) == 0, "LEAKAGE: selection and guard overlap!"
    assert len(ver_s & grd_s) == 0, "LEAKAGE: verify and guard overlap!"
    assert len(sel_s) + len(grd_s) + len(ver_s) == n, "Partition does not cover all frames!"

    min_gap = None
    if selection_indices and verify_indices:
        gaps = [abs(float(ts[s] - ts[v])) for s in selection_indices for v in verify_indices]
        min_gap = round(float(min(gaps)), 6)
        assert min_gap >= guard_dt_s - 1e-6, f"Temporal gap violated: {min_gap} < {guard_dt_s}"

    return {
        "anchor_ts_s": round(anchor_ts, 4),
        "n_frames_total": n,
        "selection_indices": selection_indices,
        "guard_indices": guard_indices,
        "verify_indices": verify_indices,
        "selection_timestamps_s": [round(float(ts[i]), 4) for i in selection_indices],
        "verify_timestamps_s": [round(float(ts[i]), 4) for i in verify_indices],
        "min_sel_ver_gap_s": min_gap,
        "disjoint_ok": True,
    }


def build_and_freeze_split_manifest(
    manifest_path: Path,
    config_path: Path,
    out_path: Path,
    tmp_dir: Path,
) -> dict[str, Any]:
    """Verify all 31 input SHA-256 hashes and freeze timestamp-based splits before any pixel analysis."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    cfg_hash = sha256_json_file(config_path)
    raw_dir = manifest_path.parent

    records = manifest["samples"]
    splits: dict[str, Any] = {}
    hash_ok_count = 0

    for rec in records:
        sid = rec["id"]
        img_path = raw_dir / rec["file"]
        actual_hash = sha256_file(img_path)
        expected_hash = rec["sha256"]
        assert actual_hash == expected_hash, f"Input hash mismatch for {sid}: {actual_hash} != {expected_hash}"
        hash_ok_count += 1

        ts_info, err = extract_timestamps_only(img_path, tmp_dir=tmp_dir)
        if err is not None or ts_info is None:
            splits[sid] = {
                "id": sid,
                "sha256_verified": True,
                "timestamp_ok": False,
                "error": err,
                "selection_indices": [],
                "guard_indices": [],
                "verify_indices": [],
            }
            continue

        part = split_frames_by_timestamp(
            np.array(ts_info["timestamps_s"], dtype=np.float64),
            presentation_ts_s=ts_info["presentation_ts_s"],
            guard_dt_s=float(cfg["holdout_guard_dt_s"]),
            ref_protect_half_s=float(cfg["holdout_ref_protect_half_s"]),
            max_verify_per_side=int(cfg["holdout_max_verify_per_side"]),
            min_verify_spacing_s=float(cfg["holdout_min_verify_spacing_s"]),
        )
        splits[sid] = {
            "id": sid,
            "sha256_verified": True,
            "timestamp_ok": True,
            "duration_s": ts_info["duration_s"],
            "fps_reported": ts_info["fps_reported"],
            "rotation_deg": ts_info["rotation_deg"],
            "presentation_ts_s": ts_info["presentation_ts_s"],
            **part,
        }

    frozen = {
        "protocol_version": cfg["config_version"],
        "config_sha256": cfg_hash,
        "manifest_path_rel": "ML-SHARP/test-library/live-raw/live_manifest.json",
        "n_samples": len(records),
        "input_hashes_verified": hash_ok_count,
        "holdout_note": "Frame-level holdout split computed strictly from timestamps before reading any pixels. Because these 31 samples were previously inspected in AG-02, this protocol guarantees frame-level isolation (not sample-level zero-leakage).",
        "splits": splits,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(frozen, indent=2, ensure_ascii=False), encoding="utf-8")
    return frozen
