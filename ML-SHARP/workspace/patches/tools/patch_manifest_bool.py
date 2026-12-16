#!/usr/bin/env python3
"""Patch a boolean attribute inside a compiled Android binary manifest (AXML).

Used to flip ``android:required`` on ``<uses-native-library>`` without a full
Gradle rebuild, so the shipped APK can be installed on devices that do not
provide the vendor library (e.g. libcdsprpc.so on MediaTek phones).

The patch only rewrites the 4-byte typed-value payload of the attribute, so the
chunk sizes and the string pool stay untouched.
"""
from __future__ import annotations

import argparse
import struct
import sys

RES_XML_TYPE = 0x0003
RES_STRING_POOL_TYPE = 0x0001
RES_XML_START_ELEMENT_TYPE = 0x0102
RES_XML_END_ELEMENT_TYPE = 0x0103
UTF8_FLAG = 0x100
TYPE_INT_BOOLEAN = 0x12


def parse_string_pool(data: bytes, off: int) -> list[str]:
    _, header_size, size = struct.unpack_from("<HHI", data, off)
    str_count, style_count, flags, strings_start, _styles_start = struct.unpack_from(
        "<IIIII", data, off + 8
    )
    utf8 = bool(flags & UTF8_FLAG)
    offsets = struct.unpack_from("<%dI" % str_count, data, off + header_size)
    base = off + strings_start
    out: list[str] = []
    for rel in offsets:
        p = base + rel
        if utf8:
            # utf16 length (u8 varint), then utf8 length (u8 varint)
            n = data[p]
            p += 2 if n & 0x80 else 1
            n = data[p]
            if n & 0x80:
                n = ((n & 0x7F) << 8) | data[p + 1]
                p += 2
            else:
                p += 1
            out.append(data[p : p + n].decode("utf-8", "replace"))
        else:
            n = struct.unpack_from("<H", data, p)[0]
            p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, p)[0]
                p += 2
            out.append(data[p : p + n * 2].decode("utf-16-le", "replace"))
    return out


def patch_manifest(data: bytearray, element: str, attr: str, value: bool) -> int:
    strings: list[str] = []
    pos = 8  # skip the XML file header
    total = len(data)
    patched = 0
    while pos + 8 <= total:
        ctype, chdr, csize = struct.unpack_from("<HHI", data, pos)
        if csize < 8:
            break
        if ctype == RES_STRING_POOL_TYPE:
            strings = parse_string_pool(data, pos)
        elif ctype == RES_XML_START_ELEMENT_TYPE:
            body = pos + chdr
            name_idx, attr_start, attr_size, attr_count = struct.unpack_from("<IHHH", data, body + 4)
            elem_name = strings[name_idx] if name_idx < len(strings) else ""
            if elem_name == element:
                for i in range(attr_count):
                    a = body + attr_start + i * attr_size
                    ns_idx, attr_name_idx, raw_idx = struct.unpack_from("<III", data, a)
                    tv_size, _res0, data_type, data_val = struct.unpack_from("<HBBI", data, a + 12)
                    a_name = strings[attr_name_idx] if attr_name_idx < len(strings) else ""
                    if a_name != attr:
                        continue
                    if data_type != TYPE_INT_BOOLEAN:
                        print(
                            f"warn: {element}/{attr} is not a boolean (type=0x{data_type:02x})",
                            file=sys.stderr,
                        )
                        continue
                    struct.pack_into("<I", data, a + 16, 1 if value else 0)
                    if raw_idx != 0xFFFFFFFF:
                        # keep rawValue consistent when it points into the pool
                        want = "true" if value else "false"
                        if strings[raw_idx] != want:
                            print(
                                f"warn: rawValue points at {strings[raw_idx]!r}; leaving it",
                                file=sys.stderr,
                            )
                    patched += 1
        pos += csize
    return patched


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("--element", required=True)
    ap.add_argument("--attr", required=True)
    ap.add_argument("--value", choices=["true", "false"], required=True)
    ap.add_argument("--output")
    args = ap.parse_args()

    with open(args.manifest, "rb") as fh:
        data = bytearray(fh.read())
    n = patch_manifest(data, args.element, args.attr, args.value == "true")
    if n == 0:
        print(f"error: {args.element}/{args.attr} not found", file=sys.stderr)
        return 1
    out = args.output or args.manifest
    with open(out, "wb") as fh:
        fh.write(data)
    print(f"patched {n} attribute(s): {args.element}/{args.attr}={args.value} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
