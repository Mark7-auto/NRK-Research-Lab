"""AG-02D: Real Live-frame color sampling & headset occlusion-edge inpainting benchmark.

Read-only namespace extension pointing to AG02C/src, AG02B/src, and AG02/src utilities.
AG02D's own modules take highest precedence; all writes stay strictly inside AG02D/.
"""

from __future__ import annotations

from pathlib import Path

AG02D_ROOT = Path(__file__).resolve().parent.parent
AG02C_ROOT = AG02D_ROOT.parent / "AG02C"
AG02B_ROOT = AG02D_ROOT.parent / "AG02B"
AG02_ROOT = AG02D_ROOT.parent / "AG02"

for _p in (str(AG02C_ROOT / "src"), str(AG02B_ROOT / "src"), str(AG02_ROOT / "src")):
    if _p not in __path__:
        __path__.append(_p)
