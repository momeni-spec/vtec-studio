"""Plain RINEX 2 observation files (.o, not Hatanaka), any outer compression (v0.21).

Kept apart from rinex3.py on purpose: the code of rinex3.py is part of the fingerprint of every processed RINEX 3 day,
so a change there would make every cached RINEX 3 day count as changed.
"""
from __future__ import annotations

from pathlib import Path

from .rinex3 import open_text


def is_plain_rinex2_obs(path) -> bool:
    """A RINEX 2 observation file in plain text (.o, not Hatanaka CRINEX), any outer compression."""
    try:
        head = open_text(path, limit=400)
    except Exception:
        return False
    first = head.splitlines()[0] if head else ""
    if "COMPACT RINEX" in head[:200] or "RINEX VERSION / TYPE" not in first:
        return False
    try:
        return float(first[:9]) < 3.0 and first[20:21].upper() == "O"
    except ValueError:
        return False


def plain_to_crinex(path, folder) -> Path:
    """The plain RINEX 2 file as Hatanaka CRINEX in folder (in-memory conversion with the hatanaka package), so the
    tested RINEX 2 reader reads it unchanged."""
    import hatanaka
    txt = open_text(path)
    crx = hatanaka.rnx2crx(txt)
    if isinstance(crx, str):
        crx = crx.encode("ascii", "replace")
    out = Path(folder) / (Path(path).name.split(".")[0] + ".crx")
    out.write_bytes(crx)
    return out
