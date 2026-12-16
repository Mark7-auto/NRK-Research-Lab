"""Fetch the pinned Depth Anything V2 Small model files with hash checks.

Only the single approved model is supported. This script is not invoked automatically.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = "depth-anything/Depth-Anything-V2-Small-hf"
REVISION = "5426e4f0f36572d16453bbda7a8389317b1bef99"
MODEL_SHA256 = "3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70"
FILES = ("config.json", "preprocessor_config.json", "README.md", "model.safetensors")
LICENSE_URL = "https://raw.githubusercontent.com/DepthAnything/Depth-Anything-V2/main/LICENSE"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "nrk-b01-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        while True:
            b = r.read(8 * 1024 * 1024)
            if not b:
                break
            f.write(b)
    os.replace(tmp, dst)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: fetch_model.py <model_dir>")
        return 2
    model_dir = Path(sys.argv[1])
    endpoint = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    model_dir.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        dst = model_dir / name
        if dst.exists():
            print(f"exists: {dst}")
            continue
        url = f"{endpoint}/{REPO}/resolve/{REVISION}/{name}"
        print(f"download: {url}")
        download(url, dst)
    actual = sha256_file(model_dir / "model.safetensors")
    if actual != MODEL_SHA256:
        print(f"SHA mismatch: {actual} != {MODEL_SHA256}", file=sys.stderr)
        return 1
    license_path = model_dir / "LICENSE-Depth-Anything-V2.txt"
    if not license_path.exists():
        try:
            download(LICENSE_URL, license_path)
        except Exception as exc:
            print(f"WARN: license download failed ({exc}); fetch it manually", file=sys.stderr)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest = {
        "model_name": REPO,
        "source_url": f"https://huggingface.co/{REPO}",
        "model_revision": REVISION,
        "model_license": "apache-2.0 (model card); code Apache-2.0",
        "license_source": f"https://huggingface.co/{REPO} and {LICENSE_URL}",
        "license_file": license_path.name,
        "model_file": "model.safetensors",
        "model_sha256": actual,
        "model_bytes": (model_dir / "model.safetensors").stat().st_size,
        "downloaded_utc": stamp,
        "downloaded_via": "tools/fetch_model.py",
        "verified_local_sha256": actual,
        "notes": "Small variant; evaluation-only local prototype.",
    }
    (model_dir / "model_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (model_dir / "SOURCE.txt").write_text(
        f"url=https://huggingface.co/{REPO}\nrevision={REVISION}\n"
        f"downloaded_utc={stamp}\nreference_sha256={MODEL_SHA256}\nlocal_sha256={actual}\n",
        encoding="utf-8",
    )
    print(f"OK: {model_dir} sha256={actual}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
