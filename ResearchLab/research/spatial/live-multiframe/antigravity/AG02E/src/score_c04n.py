"""Reusable blind scorer entrypoint for C-04N (`experiments/C04N/data/{id}_{M,N}.npz`).

Reads `depth`, `color`, `wt`, `types` + optional donor manifest, verifies strict train-vs-holdout
frame isolation, and scores M vs N side-by-side on the exact same frozen AG-02E ROIs and holdout frames.
Exits cleanly with `c04n_pending` record if C-04N has not been delivered yet (never polls!).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

AG02E_ROOT = Path(__file__).resolve().parent.parent
if str(AG02E_ROOT) not in sys.path:
    sys.path.insert(0, str(AG02E_ROOT))

from src import C04I_DATA, C04M_DATA, C04N_DATA
from src.holdout_eval import score_npz_atlas
from src.protocol import load_splits, save_json, sha256_file


def _check_donor_manifest(manifest_path: Path, splits: dict[str, Any]) -> dict[str, Any]:
    if not manifest_path.exists():
        return {"found": False, "isolation_verified": False, "note": "donor manifest not found"}
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    issues = []
    for sid, sp in splits.items():
        rec = data.get(sid) or data.get("samples", {}).get(sid)
        if not rec:
            continue
        used = rec.get("train_indices_used") or rec.get("donor_frames_used") or rec.get("used_frames") or []
        bad = sorted(set(int(i) for i in used) - sp.train_set)
        if bad:
            issues.append(f"{sid}: non-train frames {bad}")
    return {"found": True, "isolation_verified": len(issues) == 0, "issues": issues}


def run_c04n_score(c04n_data_dir: Path, config_path: Path, out_path: Path) -> dict[str, Any]:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    splits = load_splits(cfg)
    if not c04n_data_dir.exists():
        res = {
            "status": "c04n_pending",
            "c04n_data_dir": str(c04n_data_dir),
            "config_sha256": sha256_file(config_path),
            "note": "experiments/C04N/data/ does not exist yet. Rerun this exact command once C-04N is delivered.",
        }
        save_json(out_path, res)
        print(f"[score_c04n] c04n_pending: {c04n_data_dir} not delivered yet.")
        return res

    results: dict[str, Any] = {
        "status": "ok",
        "config_sha256": sha256_file(config_path),
        "samples": {},
    }
    for sid, sp in splits.items():
        m_path = c04n_data_dir / f"{sid}_M.npz"
        n_path = c04n_data_dir / f"{sid}_N.npz"
        seq = np.load(C04I_DATA / f"{sid}.npy", mmap_mode="r")
        z = np.load(C04M_DATA / f"z{sid}.npy")
        s_out: dict[str, Any] = {}
        for tag, npz_path in (("M", m_path), ("N", n_path)):
            if not npz_path.exists():
                s_out[tag] = {"status": "missing", "path": str(npz_path)}
                continue
            npz = dict(np.load(npz_path))
            for k in ("depth", "color", "wt", "types"):
                if k not in npz:
                    raise KeyError(f"{npz_path} missing required key '{k}'")
            sc = score_npz_atlas(
                sample_id=sid,
                atlas_npz=npz,
                seq_mmap=seq,
                center_z=z,
                split=sp,
                roi_spec=cfg["rois"][sid],
                gate=cfg["holdout_align_gate"],
                rules=cfg["material_and_error_rules"],
                atlas_label=f"C04N_{tag}",
            )
            sc.pop("_vis", None)
            sc["npz_sha256"] = sha256_file(npz_path)
            s_out[tag] = sc
        results["samples"][sid] = s_out

    results["manifest_check"] = _check_donor_manifest(c04n_data_dir / "donor_manifest.json", splits)
    save_json(out_path, results)
    print(f"[score_c04n] Saved blind comparison to {out_path}")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Blind-score C-04N M/N NPZ atlases using frozen AG-02E protocol")
    parser.add_argument("--c04n-data", type=Path, default=C04N_DATA)
    parser.add_argument("--config", type=Path, default=AG02E_ROOT / "frozen_eval_config.json")
    parser.add_argument("--out", type=Path, default=AG02E_ROOT / "outputs" / "c04n_blind_score.json")
    args = parser.parse_args()
    run_c04n_score(args.c04n_data, args.config, args.out)


if __name__ == "__main__":
    main()
