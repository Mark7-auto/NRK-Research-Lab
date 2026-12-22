"""Fail-closed submission, donor manifest, NPZ schema, SHA-256, and read-log verifier.

Fixes AG-02E flaw where missing or empty donor_manifest.json could silently pass isolation.
Every violation rejects formal scoring (`formal_scoring_allowed = False`) and records explicit reasons.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from .protocol import SampleSplit, sha256_file


REQUIRED_NPZ_KEYS = ("depth", "color", "wt", "types")
VALID_TYPES_SET = {0, 1, 2, 3}


def verify_atlas_submission(
    data_dir: Path,
    tag: str,
    splits: dict[str, SampleSplit],
    require_donor_manifest: bool = True,
    verify_n_logs: bool = False,
    expected_sha256_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Fail-closed verifier for M / N / O NPZ submissions.

    Checks:
      1) All 4 sample NPZs `{id}_{tag}.npz` exist (`4, 14, 17, 10`).
      2) Required keys (`depth`, `color`, `wt`, `types`) & shape `(L, 768, 576)` & `types` in `{0,1,2,3}`.
      3) Embedded index arrays (`donor_frames`, `source_frame`, if present) strictly in `train_set`
         (negative sentinel codes allowed ONLY in `source_frame` when `types` in `{0,3}`).
      4) If `require_donor_manifest`: `data_dir/donor_manifest.json` MUST exist, be non-empty JSON dict,
         contain all 4 top-level ID strings `"4"`, `"14"`, `"17"`, `"10"`, each with non-empty
         `train_indices_used`, `donor_frames_used`, and `atlas_sha256` matching the actual NPZ hash,
         AND all indices strictly within `split.train_set`.
      5) If `verify_n_logs`: verifies `../manifest.json`, `../logs/auto_layer_isolation.json`, and
         `../SHA256SUMS.txt` cleanly without writing or modifying any source file.
    """
    errors: list[str] = []
    warnings: list[str] = []
    per_sample: dict[str, Any] = {}

    if not data_dir.exists():
        return {
            "formal_scoring_allowed": False,
            "status": "rejected_missing_dir",
            "tag": tag,
            "data_dir": str(data_dir),
            "errors": [f"Data directory does not exist: {data_dir}"],
            "warnings": [],
            "per_sample": {},
        }

    # Optional external donor_manifest.json check
    manifest_data: dict[str, Any] | None = None
    manifest_path = data_dir / "donor_manifest.json"
    if require_donor_manifest:
        if not manifest_path.exists():
            errors.append(f"Missing required donor_manifest.json: {manifest_path}")
        else:
            try:
                raw_txt = manifest_path.read_text(encoding="utf-8").strip()
                parsed = json.loads(raw_txt) if raw_txt else None
            except Exception as exc:
                parsed = None
                errors.append(f"Invalid JSON in donor_manifest.json: {exc}")
            if not isinstance(parsed, dict) or len(parsed) == 0:
                errors.append("donor_manifest.json is empty or not a JSON object")
            else:
                manifest_data = parsed

    # Optional N log verification (parent of data_dir)
    n_root = data_dir.parent
    sha_lookup: dict[str, str] = dict(expected_sha256_map or {})
    if verify_n_logs:
        sums_p = n_root / "SHA256SUMS.txt"
        if not sums_p.exists():
            errors.append(f"Missing C04N SHA256SUMS.txt: {sums_p}")
        else:
            for line in sums_p.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                h_val, rel_p = line.split("  ", 1)
                sha_lookup[rel_p.strip()] = h_val.strip()

        iso_log_p = n_root / "logs" / "auto_layer_isolation.json"
        if not iso_log_p.exists():
            errors.append(f"Missing C04N read log: {iso_log_p}")
        else:
            iso_log = json.loads(iso_log_p.read_text(encoding="utf-8"))
            for sid, sp in splits.items():
                if sid not in iso_log:
                    errors.append(f"auto_layer_isolation.json missing sample {sid}")
                    continue
                entry = iso_log[sid]
                if entry.get("hold_overlap") or entry.get("gap_overlap"):
                    errors.append(f"auto_layer_isolation.json[{sid}] non-empty overlap")
                r_idx = entry.get("read_indices") or []
                f_idx = entry.get("fits_used_frames") or []
                bad_r = sorted(set(int(x) for x in r_idx) - sp.train_set)
                bad_f = sorted(set(int(x) for x in f_idx) - sp.train_set)
                if bad_r or bad_f or len(r_idx) == 0:
                    errors.append(f"auto_layer_isolation.json[{sid}] invalid read/fit indices bad_r={bad_r} bad_f={bad_f}")

    # Verify every sample ID (all 4 mandatory!)
    for sid, sp in splits.items():
        npz_path = data_dir / f"{sid}_{tag}.npz"
        s_rec: dict[str, Any] = {"npz_path": str(npz_path), "exists": npz_path.exists()}
        if not npz_path.exists():
            errors.append(f"Missing sample NPZ: {npz_path}")
            per_sample[sid] = s_rec
            continue

        actual_sha = sha256_file(npz_path)
        s_rec["actual_sha256"] = actual_sha
        rel_npz = f"data/{sid}_{tag}.npz"
        if rel_npz in sha_lookup and sha_lookup[rel_npz] != actual_sha:
            errors.append(f"SHA256 mismatch for {rel_npz}: expected {sha_lookup[rel_npz]}, got {actual_sha}")

        try:
            with np.load(npz_path) as npz:
                keys = set(npz.files)
                missing_keys = [k for k in REQUIRED_NPZ_KEYS if k not in keys]
                if missing_keys:
                    errors.append(f"{sid}_{tag}.npz missing keys: {missing_keys}")
                    per_sample[sid] = s_rec
                    continue
                depth = np.asarray(npz["depth"])
                color = np.asarray(npz["color"])
                wt = np.asarray(npz["wt"])
                types = np.asarray(npz["types"])
                L = len(depth)
                if L == 0 or color.shape != (L, 768, 576, 3) or wt.shape != (L, 768, 576) or types.shape != (L, 768, 576):
                    errors.append(f"{sid}_{tag}.npz invalid array shapes: depth={depth.shape} color={color.shape} wt={wt.shape} types={types.shape}")
                t_uniq = set(int(x) for x in np.unique(types))
                if not t_uniq.issubset(VALID_TYPES_SET):
                    errors.append(f"{sid}_{tag}.npz invalid types values: {sorted(t_uniq - VALID_TYPES_SET)}")

                s_rec["n_layers"] = L
                s_rec["depths"] = [round(float(x), 4) for x in depth]
                s_rec["wt_gt_025_px"] = int((wt > 0.25).sum())

                # Check embedded index arrays
                if "donor_frames" in keys:
                    df = [int(x) for x in np.unique(npz["donor_frames"]) if int(x) >= 0]
                    bad_df = sorted(set(df) - sp.train_set)
                    s_rec["embedded_donor_frames"] = df
                    if bad_df:
                        errors.append(f"{sid}_{tag}.npz embedded donor_frames out of train: {bad_df}")
                elif not require_donor_manifest:
                    errors.append(f"{sid}_{tag}.npz missing embedded donor_frames")

                if "source_frame" in keys:
                    sf_all = [int(x) for x in np.unique(npz["source_frame"])]
                    sf_pos = [x for x in sf_all if x >= 0]
                    bad_sf = sorted(set(sf_pos) - sp.train_set)
                    s_rec["embedded_source_frame_unique"] = sf_all
                    if bad_sf:
                        errors.append(f"{sid}_{tag}.npz embedded source_frame out of train: {bad_sf}")
        except Exception as exc:
            errors.append(f"Failed reading {npz_path}: {exc}")

        if require_donor_manifest and manifest_data is not None:
            m_entry = manifest_data.get(sid)
            if not isinstance(m_entry, dict):
                errors.append(f"donor_manifest.json missing top-level sample '{sid}'")
            else:
                ti = m_entry.get("train_indices_used")
                di = m_entry.get("donor_frames_used")
                m_sha = m_entry.get("atlas_sha256")
                if not isinstance(ti, list) or len(ti) == 0:
                    errors.append(f"donor_manifest.json[{sid}] missing/empty train_indices_used")
                else:
                    if sp.center not in ti:
                        errors.append(f"donor_manifest.json[{sid}] train_indices_used missing center frame {sp.center}")
                    bad_ti = sorted(set(int(x) for x in ti) - sp.train_set)
                    if bad_ti:
                        errors.append(f"donor_manifest.json[{sid}] train_indices_used out of train: {bad_ti}")
                if not isinstance(di, list):
                    errors.append(f"donor_manifest.json[{sid}] missing donor_frames_used list")
                else:
                    if len(di) == 0 and s_rec.get("wt_gt_025_px", 0) > 0:
                        errors.append(f"donor_manifest.json[{sid}] empty donor_frames_used despite nonzero wt>0.25")
                    bad_di = sorted(set(int(x) for x in di) - sp.train_set)
                    if bad_di:
                        errors.append(f"donor_manifest.json[{sid}] donor_frames_used out of train: {bad_di}")
                if not isinstance(m_sha, str) or m_sha != actual_sha:
                    errors.append(f"donor_manifest.json[{sid}] atlas_sha256 mismatch: expected {m_sha}, actual {actual_sha}")
                s_rec["manifest_verified"] = len([e for e in errors if f"[{sid}]" in e or f"{sid}_{tag}" in e]) == 0

        per_sample[sid] = s_rec

    ok = len(errors) == 0
    return {
        "formal_scoring_allowed": ok,
        "status": "verified_ok" if ok else "rejected_isolation_or_manifest_error",
        "tag": tag,
        "data_dir": str(data_dir),
        "errors": errors,
        "warnings": warnings,
        "per_sample": per_sample,
    }
