"""AG-02C: Active horizontal motion Live parallax & disocclusion verification.

Read-only namespace extension pointing to AG02B/src and AG02/src utilities.
AG02C's own modules take precedence; all writes stay strictly inside AG02C/.
"""

from __future__ import annotations

from pathlib import Path

AG02C_ROOT = Path(__file__).resolve().parent.parent
AG02B_ROOT = AG02C_ROOT.parent / "AG02B"
AG02_ROOT = AG02C_ROOT.parent / "AG02"

for _p in (str(AG02B_ROOT / "src"), str(AG02_ROOT / "src")):
    if _p not in __path__:
        __path__.append(_p)
