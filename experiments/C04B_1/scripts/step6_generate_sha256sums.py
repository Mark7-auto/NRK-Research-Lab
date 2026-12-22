"""Generate and verify SHA256SUMS.txt inside experiments/C04B_1/.

Excludes SHA256SUMS.txt itself, temporary caches (tmp_cache/), and C04B_1_HANDOFF.md
(which is written last after SHA256SUMS.txt verification).
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

EXP = Path(r"G:\NRK-Spatial\experiments\C04B_1")
EXCLUDED = {"SHA256SUMS.txt", "C04B_1_HANDOFF.md"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_files() -> list[Path]:
    files = []
    for p in sorted(EXP.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(EXP).as_posix()
        if rel in EXCLUDED or rel.startswith("tmp_cache/") or "/__pycache__/" in f"/{rel}":
            continue
        files.append(p)
    return files


def generate() -> None:
    files = collect_files()
    lines = [f"{sha256(p)}  {p.relative_to(EXP).as_posix()}" for p in files]
    out = EXP / "SHA256SUMS.txt"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(lines)} checksums to {out}")


def verify() -> None:
    manifest = EXP / "SHA256SUMS.txt"
    if not manifest.is_file():
        raise FileNotFoundError(manifest)
    entries = []
    for line in manifest.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        digest, rel = line.split("  ", 1)
        entries.append((digest, rel))
    current = {p.relative_to(EXP).as_posix(): p for p in collect_files()}
    assert len(entries) == len(current), f"Count mismatch: manifest={len(entries)} current={len(current)}"
    for digest, rel in entries:
        assert rel in current, f"Missing file in manifest: {rel}"
        actual = sha256(current[rel])
        assert actual == digest, f"Hash mismatch for {rel}: expected {digest}, got {actual}"
    print(f"Verified {len(entries)}/{len(entries)} files in SHA256SUMS.txt PASS")


if __name__ == "__main__":
    if "--verify" in sys.argv:
        verify()
    else:
        generate()
        verify()
