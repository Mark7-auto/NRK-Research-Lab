#!/usr/bin/env python3
"""Repack a directory into an APK the platform accepts for targetSdk >= 30.

``resources.arsc`` must be STORED (uncompressed) and 4-byte aligned; native
libraries may stay deflated because the app ships with
``android:extractNativeLibs="true"``. Entries are written in the original APK
order so the resulting archive stays close to the release layout.
"""
from __future__ import annotations

import argparse
import os
import sys
import zipfile

STORED_NAMES = {"resources.arsc"}
STORED_SUFFIXES = ()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("srcdir")
    ap.add_argument("outapk")
    ap.add_argument("--order-from", help="existing APK to copy the entry order from")
    args = ap.parse_args()

    files: list[str] = []
    for dirpath, _dirnames, filenames in os.walk(args.srcdir):
        for name in filenames:
            full = os.path.join(dirpath, name)
            files.append(os.path.relpath(full, args.srcdir).replace(os.sep, "/"))

    if args.order_from:
        with zipfile.ZipFile(args.order_from) as src:
            original = src.namelist()
        rank = {n: i for i, n in enumerate(original)}
        files.sort(key=lambda n: (rank.get(n, len(rank)), n))
    else:
        files.sort()

    stored = 0
    with zipfile.ZipFile(args.outapk, "w", allowZip64=True) as out:
        for rel in files:
            full = os.path.join(args.srcdir, rel)
            use_store = rel in STORED_NAMES or rel.endswith(STORED_SUFFIXES)
            if use_store:
                stored += 1
            info = zipfile.ZipInfo(rel, date_time=(2024, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED if use_store else zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(full, "rb") as fh:
                data = fh.read()
            out.writestr(info, data, compresslevel=None if use_store else 9)

    print(f"repacked {len(files)} entries ({stored} stored) -> {args.outapk}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
