"""Measure genuine frame-to-frame temporal pixel diff directly from encoded T0 vs T4 MP4s."""
from __future__ import annotations

import json
import subprocess
import numpy as np
from pathlib import Path

from c04b_common import DATA, VIDEOS, SAMPLES, json_safe

FFMPEG = r"G:\NRK-Spatial\tools\ffmpeg-win-x86_64-v7.1.exe"
W, H = 1280, 460


def read_mp4_frames(path: Path) -> np.ndarray:
    cmd = [
        FFMPEG, "-v", "error", "-i", str(path),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    arr = np.frombuffer(proc.stdout, dtype=np.uint8)
    n = len(arr) // (W * H * 3)
    return arr[: n * W * H * 3].reshape(n, H, W, 3)


def main() -> None:
    live = json.loads((DATA / "c04b_live_interaction_and_videos.json").read_text(encoding="utf-8"))
    for key in SAMPLES:
        mp4 = VIDEOS / f"{key}__T0_vs_T4_compare.mp4"
        frames = read_mp4_frames(mp4).astype(np.float32)
        # Left panel: T0 [56:460, 0:636], Right panel: T4 [56:460, 644:1280]
        left = frames[:, 56:460, 0:636, :]
        right = frames[:, 56:460, 644:1280, :]
        dl = np.abs(left[1:] - left[:-1]).mean(axis=(1, 2, 3))
        dr = np.abs(right[1:] - right[:-1]).mean(axis=(1, 2, 3))
        # Also check phase jump at frame 47->48 (horizontal->vertical switch) vs intra-sweep frames
        intra = np.ones(len(dl), dtype=bool)
        if len(intra) > 48:
            intra[47] = False
        stats = {
            "frames": int(frames.shape[0]),
            "t0Mean": float(dl[intra].mean()),
            "t0P95": float(np.quantile(dl[intra], 0.95)),
            "t0MaxIntra": float(dl[intra].max()),
            "t4Mean": float(dr[intra].mean()),
            "t4P95": float(np.quantile(dr[intra], 0.95)),
            "t4MaxIntra": float(dr[intra].max()),
        }
        live[key]["temporal"] = stats
        live[key]["video"]["bytes"] = int(mp4.stat().st_size)
        live[key]["recenterActive"] = bool(live[key]["recenterActive"])
        live[key]["calibration"]["clamped"] = bool(live[key]["calibration"]["clamped"])
        if live[key]["calibration"].get("peakMeasure"):
            live[key]["calibration"]["peakMeasure"]["valid"] = bool(live[key]["calibration"]["peakMeasure"]["valid"])
        print(
            f"{key:24s} | frames={stats['frames']} | "
            f"T0 mean={stats['t0Mean']:.2f} p95={stats['t0P95']:.2f} max={stats['t0MaxIntra']:.2f} | "
            f"T4 mean={stats['t4Mean']:.2f} p95={stats['t4P95']:.2f} max={stats['t4MaxIntra']:.2f}"
        )
    (DATA / "c04b_live_interaction_and_videos.json").write_text(json.dumps(json_safe(live), ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
