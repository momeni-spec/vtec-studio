"""Which satellite systems an observation file contains (v0.22.13, Project 1.1 part 4).

Reads a RINEX 2 or 3 observation file (plain, gzip, .Z, zip, Hatanaka) and counts the satellites of every system
(G GPS, R GLONASS, E Galileo, C BeiDou, J QZSS, I NavIC, S SBAS) seen during the day. Used on a sample of the chosen
days, so the Project page can say which systems the data hold before anything is computed. Read-only.
"""
from __future__ import annotations

import math
import statistics
from datetime import date
from pathlib import Path

NAMES = {"G": "GPS", "R": "GLONASS", "E": "Galileo", "C": "BeiDou", "J": "QZSS", "I": "NavIC", "S": "SBAS"}
_CACHE: dict = {}


def _text(path: Path) -> str:
    from .crinex import decompress
    return decompress(Path(path)).decode("ascii", "replace")


def _rinex2(lines: list[str], i: int, nobs: int) -> dict[str, set]:
    sats: dict[str, set] = {}
    per = max(1, math.ceil(nobs / 5))
    n_lines = len(lines)
    while i < n_lines:
        ln = lines[i]
        try:
            flag, n = int(ln[28]), int(ln[29:32])
            int(ln[1:3]), int(ln[4:6]), int(ln[7:9])
        except (ValueError, IndexError):
            i += 1
            continue
        if flag > 1:                                   # event record: n header lines follow
            i += 1 + n
            continue
        txt = ln[32:68]
        i += 1
        for _ in range(math.ceil(n / 12) - 1):         # more than 12 satellites: continuation lines
            if i < n_lines:
                txt += lines[i][32:68]
                i += 1
        for j in range(n):
            sv = txt[3 * j:3 * j + 3]
            if len(sv) < 3 or not sv[1:].strip().isdigit():
                continue
            sys_ = sv[0] if sv[0] != " " else "G"      # RINEX 2: blank = GPS
            sats.setdefault(sys_, set()).add(int(sv[1:]))
        i += n * per
    return sats


def _rinex3(lines: list[str], i: int) -> dict[str, set]:
    sats: dict[str, set] = {}
    for ln in lines[i:]:
        if len(ln) >= 3 and ln[0] in NAMES and ln[1:3].isdigit():
            sats.setdefault(ln[0], set()).add(int(ln[1:3]))
    return sats


def count(path) -> dict:
    """{'version': 2.11, 'sats': {'G': 31, 'R': 22, ...}} for one observation file; {'error': ...} if unreadable.
    Cached per file and modification time."""
    p = Path(path)
    try:
        key = (str(p), p.stat().st_mtime_ns)
    except OSError as e:
        return {"error": str(e)}
    if key in _CACHE:
        return _CACHE[key]
    try:
        lines = _text(p).splitlines()
        ver, nobs, i = 0.0, 0, 0
        for i, ln in enumerate(lines):
            lab = ln[60:].strip()
            if lab == "RINEX VERSION / TYPE":
                ver = float(ln[:9] or 0)
            elif lab == "# / TYPES OF OBSERV" and not nobs:
                nobs = int(ln[:6])
            elif lab == "END OF HEADER":
                i += 1
                break
        s = _rinex3(lines, i) if ver >= 3 else _rinex2(lines, i, nobs or 1)
        out = {"version": ver, "sats": {k: len(v) for k, v in s.items()}}
    except Exception as e:                             # noqa: BLE001
        out = {"error": f"{type(e).__name__}: {e}"}
    _CACHE[key] = out
    return out


def sample_days(days: list[date], n: int = 12) -> list[date]:
    """At most n days spread evenly over the list (first and last included)."""
    days = sorted(days)
    if len(days) <= n:
        return days
    return sorted({days[round(k * (len(days) - 1) / (n - 1))] for k in range(n)})


def survey(scan, dates: list[date], n: int = 12) -> dict:
    """The satellite systems in the observation files of a sample of the chosen days.
    {'sampled': k, 'with_obs': m, 'read': j, 'errors': [...], 'per_sys': {'G': {'days': x, 'min': a, 'med': b, 'max': c}}}"""
    g = scan.group("obs") if scan is not None else None
    files: dict = {}
    if g:
        for h in g.hits:
            if h.day and h.day not in files:
                files[h.day] = h.path
    have = [d for d in sorted(set(dates)) if d in files]
    pick = sample_days(have, n)
    per: dict[str, list] = {}
    errors, read = [], 0
    for d in pick:
        c = count(files[d])
        if "error" in c:
            errors.append(f"{d:%Y} DOY {d.timetuple().tm_yday:03d}: {c['error']}")
            continue
        read += 1
        for k, v in c["sats"].items():
            per.setdefault(k, []).append(v)
    return {"sampled": len(pick), "with_obs": len(have), "read": read, "errors": errors,
            "per_sys": {k: {"days": len(v), "min": min(v), "med": int(statistics.median(v)), "max": max(v)}
                        for k, v in per.items()}}


def nav_days(scan, dates: list[date]) -> dict[str, int]:
    """Chosen days with a navigation file usable for GPS (G) and GLONASS (R): own files or mixed RINEX 3 files."""
    days = set(dates)

    def d_of(cat):
        g = scan.group(cat) if scan is not None else None
        return {h.day for h in g.hits if h.day} & days if g else set()
    mixed = d_of("nav_mixed")
    return {"G": len(d_of("nav_gps") | mixed), "R": len(d_of("nav_glo") | mixed)}
