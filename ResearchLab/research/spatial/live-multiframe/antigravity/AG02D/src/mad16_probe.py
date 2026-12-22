"""Reproducible AG-02C mad=16 sensitivity probe (strictly separate from primary frozen thresholds).

Explicitly reports separate accounting columns:
  reserved / skipped_stage1 / align_failed / compared / passed
and marks N-3619 frame #59 as `known_sample_recheck` (previously seen in AG-02C).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import torch

AG02D_ROOT = Path(__file__).resolve().parent.parent
if str(AG02D_ROOT) not in sys.path:
    sys.path.insert(0, str(AG02D_ROOT))

from src.container import decode_selected_native_frames
from src.disocclusion_c import eval_holdout_with_H, measure_strip_with_H
from src.tracking_chain import align_pair_native_coarse_to_fine


def _gray(rgb: np.ndarray) -> np.ndarray:
    return (
        0.299 * rgb[..., 0].astype(np.float32)
        + 0.587 * rgb[..., 1].astype(np.float32)
        + 0.114 * rgb[..., 2].astype(np.float32)
    ) / 255.0


def run_mad16_probe(
    data_dir: Path,
    ag02c_root: Path,
    out_path: Path,
    mad_override: float = 16.0,
    reveal_override: float = 12.0,
) -> dict[str, Any]:
    cfg_c = json.loads((ag02c_root / "config_ag02c_frozen.json").read_text(encoding="utf-8"))
    sp = json.loads((ag02c_root / "outputs" / "frozen_split_5.json").read_text(encoding="utf-8"))["splits"]
    s1 = json.loads((ag02c_root / "outputs" / "stage1_abc_frozen.json").read_text(encoding="utf-8"))["samples"]
    mf = {r["id"]: r for r in json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))["samples"]}

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tmp_dir = out_path.parent / "_tmp_mad16"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    results: dict[str, Any] = {}
    for sid in ["N-3619", "N-3642", "N-3635"]:
        v1 = s1[sid]["variants"]["C_auto"]
        npz = np.load(ag02c_root / v1["frozen_mask_file"])
        ref_rgb = npz["ref_rgb"]
        inv_d = npz["inv_depth_ref"].astype(np.float32)
        best_idx = int(v1["best_idx"])
        best_rgb = decode_selected_native_frames(data_dir / mf[sid]["file"], [best_idx], tmp_dir)[best_idx]

        sr = measure_strip_with_H(
            ref_rgb=ref_rgb,
            best_rgb=best_rgb,
            inv_depth_ref=inv_d,
            H_bg_best=np.array(v1["H_bg_best_list"], dtype=np.float64),
            nf_vec_native_px=tuple(v1["nf_nat_px"]),
            cfg=cfg_c,
            device=device,
            override_local_bg_mad=mad_override,
            override_reveal_diff=reveal_override,
            override_min_normals=25,
        )

        # Strict accounting: reserved -> skipped_stage1 OR align_failed OR compared -> passed
        vidxs = [int(i) for i in sp[sid]["verify_indices"]]
        vts = [float(t) for t in sp[sid]["verify_timestamps_s"]]
        vmap = decode_selected_native_frames(data_dir / mf[sid]["file"], vidxs, tmp_dir)
        sign = 1 if float(v1["best_dt_s"]) >= 0 else -1

        n_reserved = len(vidxs)
        n_skipped = 0
        n_align_failed = 0
        n_compared = 0
        n_passed = 0
        per_frame: list[dict[str, Any]] = []

        for vi, vt in zip(vidxs, vts):
            vdt = round(vt - float(v1["ref_ts_s"]), 4)
            side = "same_side" if vdt * sign > 0 else "opp_side"
            is_seen = sid == "N-3619" and vi == 59

            # Sensitivity probe evaluates pixels even when normals < 25 ONLY to record sensitivity behavior;
            # primary AG-02C status remains strictly `rejected_stage1_strip` (0 compared)!
            al = align_pair_native_coarse_to_fine(
                _gray(ref_rgb), _gray(vmap[vi]), inv_d, cfg_c, device, use_layered_bg=True
            )
            rv, _ = eval_holdout_with_H(
                ref_rgb, sr["warped_best_rgb"], vmap[vi], al["H_bg"],
                al.get("bg_reproj_err_med_px"), al["n_bg_inliers"],
                sr["frozen_strip_mask"], sr["frozen_bg_ref_mask"], cfg_c, device,
            )
            if not rv["align_ok"]:
                n_align_failed += 1
            else:
                n_compared += 1
                if rv["frame_pass"]:
                    n_passed += 1

            per_frame.append({
                "frame_idx": vi,
                "ts_s": round(vt, 4),
                "dt_s": vdt,
                "side": side,
                "known_sample_recheck": is_seen,
                "align_ok": bool(rv["align_ok"]),
                "bg_inliers": int(al["n_bg_inliers"]),
                "bg_mad": rv["bg_ref_mad"],
                "strip_zncc": rv["strip_zncc"],
                "strip_mad": rv["strip_mad"],
                "vs_ref_mad": rv["strip_vs_ref_mad"],
                "frame_pass": bool(rv["frame_pass"]),
                "fail_reason": rv["fail_reason"],
            })

        results[sid] = {
            "sensitivity_only_note": "Strictly separate from primary frozen thresholds (25 normals, local_bg_mad<=12.0). Never used to declare primary pass.",
            "ref_idx": int(v1["ref_idx"]),
            "best_idx": best_idx,
            "local_bg_mad_override": mad_override,
            "reveal_diff_override": reveal_override,
            "n_valid_normals_probe": int(sr["n_valid_normals"]),
            "passes_25_normals_probe": int(sr["n_valid_normals"]) >= 25,
            "width_median_px": float(sr["width_median_px"]),
            "unique_area_px": int(sr["unique_area_px"]),
            "accounting": {
                "n_verify_reserved": n_reserved,
                "n_verify_skipped_stage1": n_skipped,
                "n_verify_align_failed": n_align_failed,
                "n_verify_compared": n_compared,
                "n_verify_passed": n_passed,
            },
            "per_verify_frame": per_frame,
        }
        print(
            f"[mad16_probe] {sid} ref={v1['ref_idx']} best={best_idx}: "
            f"normals={sr['n_valid_normals']}/25 w_med={sr['width_median_px']}px area={sr['unique_area_px']}px | "
            f"res={n_reserved} skip={n_skipped} al_fail={n_align_failed} cmp={n_compared} pass={n_passed}"
        )

    for p in tmp_dir.glob("*"):
        try:
            p.unlink()
        except Exception:
            pass
    try:
        tmp_dir.rmdir()
    except Exception:
        pass

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Reproduce AG-02C mad=16 sensitivity probe")
    parser.add_argument("--data-dir", type=Path, default=Path(r"G:\NRK-Spatial\ML-SHARP\test-library\live-20261219-1234"))
    parser.add_argument("--ag02c-root", type=Path, default=AG02D_ROOT.parent / "AG02C")
    parser.add_argument("--out", type=Path, default=AG02D_ROOT / "outputs" / "mad16_probe" / "mad16_probe_results.json")
    parser.add_argument("--mad-max", type=float, default=16.0)
    parser.add_argument("--reveal-min", type=float, default=12.0)
    args = parser.parse_args()
    run_mad16_probe(args.data_dir, args.ag02c_root, args.out, args.mad_max, args.reveal_min)


if __name__ == "__main__":
    main()
