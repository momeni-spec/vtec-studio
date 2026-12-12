"""
crx2_epochs.py  -  read the EPOCH LINES of a Hatanaka-compressed RINEX 2.11 file
(CRINEX 1.0, ".d.gz") directly from the .gz, in memory, without converting it.

Written for project COTE 2024 (Phase 1.03). No external GNSS library is used.

How CRINEX 1.0 stores an epoch (Hatanaka 2008, "A Compression Format and Tools for GNSS
Observation Data", Bull. GSI 55):
  1 epoch line   - the RINEX epoch line with the FULL satellite list on one line.
                   If it starts with '&' it is written in full ('&' stands for the
                   leading blank). Otherwise it is a TEXT DIFFERENCE against the previous
                   epoch line: ' ' = character unchanged, '&' = becomes a blank,
                   any other character replaces the old one.
  1 clock line   - receiver clock offset (empty at COTE)
  n data lines   - one line per satellite (numerical differences of the observables)
Event records (epoch flag 2-5) are copied verbatim: epoch line + n special records
(n = "number of satellites" field), no clock line.
"""
import gzip
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

INTERVAL_S = 30
N_EXPECTED = 86400 // INTERVAL_S  # 2880


def read_gz_lines(path):
    """Decompress a .gz file in memory and return its text lines."""
    with gzip.open(path, "rb") as f:
        return f.read().decode("ascii", errors="replace").splitlines()


def split_header(lines):
    """Return (crinex_version, header_lines, body_lines)."""
    crx_ver = lines[0][:20].strip()
    for i, l in enumerate(lines):
        if l[60:73] == "END OF HEADER":
            return crx_ver, lines[: i + 1], lines[i + 1:]
    raise ValueError("END OF HEADER not found")


def _apply_diff(prev, diff):
    """CRINEX 1.0 text difference: ' ' keep, '&' blank, other char replaces."""
    out = list(prev.ljust(len(diff)))
    for j, c in enumerate(diff):
        if c == "&":
            out[j] = " "
        elif c != " ":
            out[j] = c
    return "".join(out)


def _parse_epoch(line):
    """RINEX 2.11 epoch line -> (datetime, flag, n, satellite list)."""
    yy, mo, dd, hh, mi = (int(line[k:k + 3]) for k in (0, 3, 6, 9, 12))
    sec = float(line[15:26])
    flag = int(line[28])
    n = int(line[29:32])
    year = yy + (2000 if yy < 80 else 1900)
    t = datetime(year, mo, dd, hh, mi) + timedelta(seconds=sec)
    sats = line[32:].replace(" ", "0")  # 'G 1' style -> 'G01'
    sats = [sats[3 * k:3 * k + 3] for k in range(n)] if flag in (0, 1, 6) else []
    return t, flag, n, sats


def epoch_records(path):
    """
    Read all epoch records of one CRINEX 1.0 / RINEX 2.11 file.
    Returns (DataFrame, info). One DataFrame row per epoch line:
      epoch (GPS time), flag, n (satellites, or special-record count for flags 2-5),
      sats (list of PRN strings), n_G, n_R, n_other, line (line number in decompressed file).
    """
    lines = read_gz_lines(path)
    crx_ver, header, body = split_header(lines)
    if crx_ver != "1.0":
        raise ValueError(f"{Path(path).name}: CRINEX {crx_ver!r} not supported (only 1.0)")
    rows, prev, i, n_body = [], "", 0, len(body)
    h0 = len(header)
    while i < n_body:
        raw = body[i]
        cur = " " + raw[1:] if raw.startswith("&") else _apply_diff(prev, raw)
        t, flag, n, sats = _parse_epoch(cur)
        prev = cur
        rows.append((t, flag, n, sats, h0 + i + 1))
        i += 1 + (1 + n if flag in (0, 1, 6) else n)  # clock line + n data lines
    if i != n_body:
        raise ValueError(f"{Path(path).name}: record structure ends at line {i}, body has {n_body}")
    df = pd.DataFrame(rows, columns=["epoch", "flag", "n", "sats", "line"])
    first = df["sats"].map(lambda s: [p[0] for p in s])
    df["n_G"] = first.map(lambda s: s.count("G"))
    df["n_R"] = first.map(lambda s: s.count("R"))
    df["n_other"] = df["n"].where(df["flag"].isin([0, 1, 6]), 0) - df["n_G"] - df["n_R"]
    info = {"crinex": crx_ver, "header_lines": len(header), "body_lines": n_body, "total_lines": len(lines)}
    return df, info


def find_gaps(epochs, day_start, interval=INTERVAL_S, n_expected=N_EXPECTED):
    """
    Compare observed epochs with the full 30-s grid of one day.
    Returns (gaps DataFrame, grid summary dict).
    A gap = a run of consecutive missing grid epochs; position = start / inside / end / whole day.
    """
    sec = (pd.to_datetime(pd.Series(epochs)) - pd.Timestamp(day_start)).dt.total_seconds().to_numpy()
    on_grid = np.isclose(sec % interval, 0) | np.isclose(sec % interval, interval)
    idx = np.rint(sec / interval).astype(int)
    in_day = (idx >= 0) & (idx < n_expected)
    present = np.zeros(n_expected, bool)
    present[idx[on_grid & in_day]] = True
    u, c = np.unique(idx[on_grid & in_day], return_counts=True)
    summary = {
        "expected": n_expected,
        "present_unique": int(present.sum()),
        "missing": int((~present).sum()),
        "duplicates": int((c > 1).sum()),
        "off_grid": int((~on_grid).sum()),
        "outside_day": int((on_grid & ~in_day).sum()),
    }
    miss = ~present
    edges = np.flatnonzero(np.diff(np.r_[0, miss.astype(int), 0]))
    gaps = []
    for a, b in zip(edges[::2], edges[1::2]):  # [a, b) missing grid indices
        pos = ("whole day" if a == 0 and b == n_expected else
               "start" if a == 0 else "end" if b == n_expected else "inside")
        t0 = pd.Timestamp(day_start) + pd.Timedelta(seconds=int(a) * interval)
        gaps.append({"gap_start": t0, "gap_end": t0 + pd.Timedelta(seconds=int(b - a - 1) * interval),
                     "n_epochs": int(b - a), "minutes": (b - a) * interval / 60, "position": pos})
    return pd.DataFrame(gaps, columns=["gap_start", "gap_end", "n_epochs", "minutes", "position"]), summary
