from pathlib import Path

paths = [
    r"G:\NRK-Spatial\ML-SHARP\outputs\dimensity\test_10_portrait.ply",
    r"G:\NRK-Spatial\ML-SHARP\outputs\dimensity\test_02_macro.ply",
    r"G:\NRK-Spatial\ML-SHARP\outputs\quality-compare\windows-fp32\06_architecture_blue_sky\06_architecture_blue_sky.ply",
]
for p in paths:
    print("=====", p)
    b = bytearray()
    with open(p, "rb") as f:
        while b"end_header" not in b:
            chunk = f.read(4096)
            if not chunk:
                break
            b.extend(chunk)
    text = bytes(b).split(b"end_header")[0].decode("ascii", "replace")
    lines = text.splitlines()
    print("\n".join(lines[:25]))
    print("... total header lines", len(lines))
    print("\n".join(lines[-25:]))
