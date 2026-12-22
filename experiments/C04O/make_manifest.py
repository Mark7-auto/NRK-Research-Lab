"""Build input/output manifest, SHA256SUMS.txt, and disk budget check (<= 3 GiB) for C-04O."""
from __future__ import annotations

import json
from pathlib import Path

from isolation_o import AG02E_CONFIG_PATH, C04I_DIR, C04J_DIR, C04N_DIR, C04O_DIR, IDS, SPLITS, sha256_file


def main():
    inputs = {}
    for k in IDS:
        for p in (
            C04I_DIR / "models" / f"I{k}.ply",
            C04I_DIR / "data" / f"{k}.npy",
            C04I_DIR / "data" / f"{k}_bank.npz",
            C04N_DIR / "data" / f"{k}_N.npz",
            C04N_DIR / "data" / f"z{k}.npy",
        ):
            inputs[str(p)] = {"bytes": int(p.stat().st_size), "sha256": sha256_file(p)}
    for p in (
        AG02E_CONFIG_PATH,
        C04I_DIR / "data" / "poses.json",
        C04I_DIR / "data" / "gates.json",
        C04J_DIR / "data" / "adaptive.json",
        C04J_DIR / "data" / "poses.json",
    ):
        inputs[str(p)] = {"bytes": int(p.stat().st_size), "sha256": sha256_file(p)}

    skip = {"SHA256SUMS.txt", "manifest.json", "C04O_HANDOFF.md"}
    outputs = []
    sum_lines = []
    total_bytes = 0
    for p in sorted(C04O_DIR.rglob("*")):
        if not p.is_file() or p.name in skip or "__pycache__" in p.parts:
            continue
        rel = p.relative_to(C04O_DIR).as_posix()
        sz = int(p.stat().st_size)
        dg = sha256_file(p)
        total_bytes += sz
        outputs.append({"path": rel, "bytes": sz, "sha256": dg})
        sum_lines.append(f"{dg}  {rel}")

    total_gib = total_bytes / (1024 ** 3)
    assert total_gib <= 3.0, f"Budget exceeded: {total_gib:.3f} GiB > 3.0 GiB"

    (C04O_DIR / "SHA256SUMS.txt").write_text("\n".join(sum_lines) + "\n", encoding="utf-8")
    manifest = {
        "task": "C-04O",
        "splits": SPLITS,
        "output_file_count": len(outputs),
        "total_output_bytes": total_bytes,
        "total_output_mib": round(total_bytes / (1024 ** 2), 2),
        "budget_gib": 3.0,
        "within_budget": True,
        "inputs": inputs,
        "outputs": outputs,
    }
    (C04O_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Manifest written: {len(outputs)} files, {manifest['total_output_mib']} MiB (budget 3072 MiB)")


if __name__ == "__main__":
    main()
