"""rnx2nav.py - raw reader for RINEX 2.x navigation files (GPS 'N' and GLONASS 'G').

Reads the .gz file in memory (no converted copy), fixed-width fields as in the
RINEX 2.11 standard, Fortran 'D' exponents. No dependency except numpy/pandas.

    hdr, df, info = read_nav2(path)

GPS (8-line records): one row per record with
    sv, toc (datetime, GPS time), af0 af1 af2, iode crs dn m0, cuc e cus sqrta,
    toe cic omega0 cis, i0 crc omega omegadot, idot l2codes week l2pflag,
    ura health tgd iodc, ttm fit,
    toc_s, toe_s, ttm_s  (seconds since GPS epoch 1980-01-06 00:00:00)
GLONASS (4-line records):
    sv, toc (datetime, UTC as written in the file), taun (= -TauN as written),
    gamman, tk, x xdot xacc health, y ydot yacc k, z zdot zacc age,
    toc_s (seconds since 1980-01-06 of the UTC epoch, no leap-second shift)

info: version, type, n_lines, n_header, n_records, n_bad, bad_lines (first 20),
      closure (n_header + lines_per_record*n_records + skipped == n_lines).
"""
from __future__ import annotations

import gzip
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

__version__ = "1.0"
GPS_EPOCH = datetime(1980, 1, 6)
WEEK_S = 604800.0

GPS_COLS = [
    ["iode", "crs", "dn", "m0"],
    ["cuc", "e", "cus", "sqrta"],
    ["toe", "cic", "omega0", "cis"],
    ["i0", "crc", "omega", "omegadot"],
    ["idot", "l2codes", "week", "l2pflag"],
    ["ura", "health", "tgd", "iodc"],
    ["ttm", "fit", "spare1", "spare2"],
]
GLO_COLS = [
    ["x", "xdot", "xacc", "health"],
    ["y", "ydot", "yacc", "k"],
    ["z", "zdot", "zacc", "age"],
]


def _f(s: str) -> float:
    s = s.strip()
    if not s:
        return np.nan
    return float(s.replace("D", "E").replace("d", "e"))


def _open_text(path) -> str:
    path = Path(path)
    raw = path.read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("ascii", errors="replace")


def _parse_header(lines):
    hdr = {"version": None, "type": None, "pgm": "", "ion_alpha": None,
           "ion_beta": None, "delta_utc": None, "leap": None,
           "corr_sys_time": None, "comments": []}
    n = 0
    for n, ln in enumerate(lines, start=1):
        lab = ln[60:].strip()
        if lab == "RINEX VERSION / TYPE":
            hdr["version"] = _f(ln[0:9])
            hdr["type"] = ln[20:21].upper()
        elif lab == "PGM / RUN BY / DATE":
            hdr["pgm"] = ln[0:60].rstrip()
        elif lab == "ION ALPHA":
            hdr["ion_alpha"] = [_f(ln[2 + 12 * j:14 + 12 * j]) for j in range(4)]
        elif lab == "ION BETA":
            hdr["ion_beta"] = [_f(ln[2 + 12 * j:14 + 12 * j]) for j in range(4)]
        elif lab == "DELTA-UTC: A0,A1,T,W":
            hdr["delta_utc"] = ln[0:60].rstrip()
        elif lab == "LEAP SECONDS":
            try:
                hdr["leap"] = int(ln[0:6])
            except ValueError:
                pass
        elif lab == "CORR TO SYSTEM TIME":
            hdr["corr_sys_time"] = ln[0:60].rstrip()
        elif lab == "COMMENT":
            hdr["comments"].append(ln[0:60].rstrip())
        elif lab == "END OF HEADER":
            return hdr, n
    raise ValueError("END OF HEADER not found")


def _epoch_line(ln):
    prn = int(ln[0:2])
    yy = int(ln[2:5]); mo = int(ln[5:8]); dd = int(ln[8:11])
    hh = int(ln[11:14]); mi = int(ln[14:17]); ss = float(ln[17:22])
    yr = yy + (2000 if yy < 80 else 1900)
    t = datetime(yr, mo, dd, hh, mi) + timedelta(seconds=ss)
    vals = [_f(ln[22:41]), _f(ln[41:60]), _f(ln[60:79])]
    return prn, t, vals


def _is_start(ln):
    if len(ln) < 22 or ln[0:3] == "   ":
        return False
    try:
        _epoch_line(ln.ljust(80))
        return True
    except (ValueError, IndexError):
        return False


def read_nav2(path):
    text = _open_text(path)
    lines = text.splitlines()
    hdr, nh = _parse_header(lines)
    typ = hdr["type"]
    if typ not in ("N", "G"):
        raise ValueError(f"unsupported nav type {typ!r}")
    per = 8 if typ == "N" else 4
    cols = GPS_COLS if typ == "N" else GLO_COLS
    body = lines[nh:]
    while body and not body[-1].strip():
        body.pop()
    rows, bad, skipped = [], [], 0
    i, nb = 0, len(body)
    while i < nb:
        chunk = body[i:i + per]
        ok = len(chunk) == per and _is_start(chunk[0]) and all(
            c[0:3] == "   " for c in chunk[1:])
        if ok:
            try:
                c = [x.ljust(80) for x in chunk]
                prn, t, v0 = _epoch_line(c[0])
                rec = {"sv": ("G" if typ == "N" else "R") + f"{prn:02d}", "toc": t}
                if typ == "N":
                    rec.update(af0=v0[0], af1=v0[1], af2=v0[2])
                else:
                    rec.update(taun=v0[0], gamman=v0[1], tk=v0[2])
                for k, names in enumerate(cols, start=1):
                    for j, name in enumerate(names):
                        rec[name] = _f(c[k][3 + 19 * j:22 + 19 * j])
                rows.append(rec)
                i += per
                continue
            except (ValueError, IndexError):
                pass
        bad.append(nh + i + 1)
        skipped += 1
        i += 1
        while i < nb and not _is_start(body[i]):
            skipped += 1
            i += 1
    df = pd.DataFrame(rows)
    if len(df):
        df["toc_s"] = (df["toc"] - GPS_EPOCH).dt.total_seconds()
        if typ == "N":
            df = df.drop(columns=["spare1", "spare2"], errors="ignore")
            df["toe_s"] = df["week"] * WEEK_S + df["toe"]
            tt = df["week"] * WEEK_S + df["ttm"]
            d = tt - df["toe_s"]
            tt = tt - WEEK_S * (d > WEEK_S / 2) + WEEK_S * (d < -WEEK_S / 2)
            df["ttm_s"] = tt
            for c_ in ("health", "iode", "iodc", "week"):
                df[c_] = df[c_].round().astype("Int64")
        else:
            for c_ in ("health", "k", "age"):
                df[c_] = df[c_].round().astype("Int64")
    info = {"version": hdr["version"], "type": typ, "n_lines": len(lines),
            "n_header": nh, "n_records": len(df), "n_bad": len(bad),
            "bad_lines": bad[:20], "skipped_lines": skipped,
            "closure": nh + per * len(df) + skipped == nh + len(body),
            "trailing_blank": len(lines) - nh - len(body)}
    return hdr, df, info


def gps_seconds(dt: datetime) -> float:
    return (dt - GPS_EPOCH).total_seconds()
