"""AG-02B: Frame-level holdout re-verification and directional occlusion-boundary strip measurement.

Read-only namespace extension of AG02/src so AG-02 low-level modules (container, tracking,
geometry, depth_cue, analyzer, disocclusion) are imported read-only without copying or
modifying any file in AG02/.
"""

from __future__ import annotations

from pathlib import Path

AG02B_ROOT = Path(__file__).resolve().parent.parent
AG02_ROOT = AG02B_ROOT.parent / "AG02"
_AG02_SRC = str(AG02_ROOT / "src")

if _AG02_SRC not in __path__:
    __path__.append(_AG02_SRC)
