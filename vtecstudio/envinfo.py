"""One line with the versions of Python and the main libraries, written at the top of every log: a library updated
on the computer (e.g. pandas 2 -> 3) is then visible in the log of the run it affects."""
from __future__ import annotations

import platform


def line() -> str:
    parts = [f"VTEC Studio {__import__('vtecstudio').__version__}", f"Python {platform.python_version()}"]
    for m in ("numpy", "pandas", "matplotlib", "scipy", "astropy", "nicegui", "pytecgg", "polars"):
        try:
            mod = __import__(m)
            v = getattr(mod, "__version__", None)
            if not v:
                from importlib import metadata
                v = metadata.version(m)
            parts.append(f"{m} {v}")
        except Exception:                                          # noqa: BLE001
            parts.append(f"{m} -")
    try:                                         # v0.21.14: hatanaka (compressed RINEX) and its stand-in
        from . import compat
        compat.apply()
        import hatanaka
        parts.append(f"hatanaka {getattr(hatanaka, '__version__', '?')}")
        for n in compat.notices():
            parts.append("NOTE: " + n)
    except Exception:                                          # noqa: BLE001
        parts.append("hatanaka -")
    return "versions: " + " · ".join(parts)
