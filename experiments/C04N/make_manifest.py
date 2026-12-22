"""Build input/output manifest, SHA256SUMS.txt, and disk budget check (<= 3 GiB) for C-04N."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from isolation import C04I_DIR, C04J_DIR, C04N_DIR, IDS, SPLITS


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    # Record key read-only input hashes.
    inputs = {}
    for k in IDS:
        for rel in (
            C04I_DIR / "models" / f"I{k}.ply",
            C04I_DIR / "data" / f"{k}.npy",
            C04I_DIR / "data" / f"{k}_bank.npz",
        ):
            inputs[str(rel)] = {"bytes": int(rel.stat().st_size), "sha256": sha256(rel)}
    for rel in (
        C04I_DIR / "data" / "poses.json",
        C04I_DIR / "data" / "gates.json",
        C04I_DIR / "data" / "verified.json",
        C04J_DIR / "data" / "adaptive.json",
        C04J_DIR / "data" / "poses.json",
    ):
        inputs[str(rel)] = {"bytes": int(rel.stat().st_size), "sha256": sha256(rel)}

    # Hash all generated files inside C04N (excluding SHA256SUMS.txt, manifest.json, and C04N_HANDOFF.md).
    skip = {"SHA256SUMS.txt", "C04N_HANDOFF.md", "manifest.json"}
    outputs = []
    total_bytes = 0
    sum_lines = []
    for p in sorted(C04N_DIR.rglob("*")):
        if not p.is_file():
            continue
        if p.name in skip:
            continue
        rel = p.relative_to(C04N_DIR).as_posix()
        sz = int(p.stat().st_size)
        dg = sha256(p)
        total_bytes += sz
        outputs.append({"path": rel, "bytes": sz, "sha256": dg})
        sum_lines.append(f"{dg}  {rel}")

    total_gib = total_bytes / (1024 ** 3)
    assert total_gib <= 3.0, f"Budget exceeded: {total_gib:.3f} GiB > 3.0 GiB"

    (C04N_DIR / "SHA256SUMS.txt").write_text("\n".join(sum_lines) + "\n", encoding="utf-8")
    manifest = {
        "task": "C-04N",
        "splits": SPLITS,
        "output_file_count": len(outputs),
        "total_output_bytes": total_bytes,
        "total_output_mib": round(total_bytes / (1024 ** 2), 2),
        "budget_gib": 3.0,
        "within_budget": total_gib <= 3.0,
        "inputs": inputs,
        "outputs": outputs,
    }
    (C04N_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Manifest written: {len(outputs)} outputs, {manifest['total_output_mib']} MiB (budget 3072 MiB)")


if __name__ == "__main__":
    main()
