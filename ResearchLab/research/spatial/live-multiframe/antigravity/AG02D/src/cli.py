"""CLI entrypoint for AG-02D."""

from __future__ import annotations

import argparse
from pathlib import Path

from . import AG02D_ROOT
from .runner import run_all


def main() -> None:
    parser = argparse.ArgumentParser(description="AG-02D Live-frame color sampling & occlusion-edge inpainting benchmark")
    parser.add_argument("--data-dir", type=Path, default=Path(r"G:\NRK-Spatial\ML-SHARP\test-library\live-20261219-1234"))
    parser.add_argument("--config", type=Path, default=AG02D_ROOT / "config_ag02d_frozen.json")
    parser.add_argument("--rois", type=Path, default=AG02D_ROOT / "frozen_rois.json")
    parser.add_argument("--out-root", type=Path, default=AG02D_ROOT)
    args = parser.parse_args()
    run_all(args.data_dir, args.config, args.rois, args.out_root)


if __name__ == "__main__":
    main()
