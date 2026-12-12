"""
crx2_data.py -- full decoder of CRINEX 1.0 (Hatanaka) / RINEX 2.11 observation files,
in memory, from the raw .d.gz (or .d) file. No conversion, no temporary files.

Part of the COTE 2024 RINEX -> VTEC project (Phase 1.04). Extends crx2_epochs.py:
crx2_epochs reads only the epoch lines; this module also decodes the data lines
(numeric differences) and the LLI / SSI flag strings.

How CRINEX 1.0 stores the data (Hatanaka 2008)
----------------------------------------------
* Epoch line: text-differenced against the previous epoch line
  (' ' = character unchanged, '&' = character is a space, other = new character).
  A line starting with '&' re-initialises the epoch line (and all satellites).
* Clock-offset line: one line after each epoch line (blank at COTE).
* One data line per satellite: N numeric fields (one per observable, separated by one
  space) followed by the LLI/SSI flag string.
    - empty field          -> observation missing
    - 'k&value'            -> start of an arc: difference order k, value = RINEX value
                              without the decimal point (integer, unit 0.001)
    - 'd'                  -> the k-th order difference (order ramps 1, 2, .. k after start)
  The flag string (2 characters per observable: LLI, SSI) is text-differenced against
  the same satellite's flags in the previous epoch.

Public functions
----------------
read_header(path)       -> dict (obs types, version, approx position, ...)
read_crx_obs(path)      -> (pandas DataFrame, info dict)
field_bytes(path)       -> (pandas DataFrame, info dict)   [v1.1]
      byte budget of the decompressed CRINEX text: per constellation and observable,
      number and characters of arc-start ('k&value') fields, difference fields and blank
      fields; flag, separator, epoch-line and clock-line characters; closure check
      one row per (epoch, satellite): epoch, sv, <obs> value (float, NaN = missing),
      LLI_<obs> and SSI_<obs> (int8, -1 = blank)
"""
from __future__ import annotations

import gzip
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

__version__ = "1.1 (P1_04 Cell 3)"


# ----------------------------------------------------------------------------- I/O
def _open_text(path):
    path = Path(path)
    raw = path.read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("ascii", errors="replace").splitlines()


# -------------------------------------------------------------------------- header
def _parse_header(lines):
    if "CRINEX VERS" not in lines[0][60:]:
        raise ValueError("not a CRINEX file (first line is not 'CRINEX VERS / TYPE')")
    crx_version = lines[0][:20].strip()
    if not crx_version.startswith("1."):
        raise ValueError(f"CRINEX version {crx_version}: only 1.x (RINEX 2) is supported")
    hdr = {"crinex_version": crx_version, "obs_types": []}
    n_types = None
    for i, line in enumerate(lines):
        label = line[60:].strip()
        if label == "RINEX VERSION / TYPE":
            hdr["rinex_version"] = line[:9].strip()
            hdr["sat_system"] = line[40:60].strip()
        elif label == "# / TYPES OF OBSERV":
            if n_types is None:
                n_types = int(line[:6])
            for k in range(9):
                t = line[6 + 6 * k: 12 + 6 * k].strip()
                if t:
                    hdr["obs_types"].append(t)
        elif label == "APPROX POSITION XYZ":
            hdr["approx_xyz"] = tuple(float(line[14 * k: 14 * k + 14]) for k in range(3))
        elif label == "INTERVAL":
            hdr["interval"] = float(line[:10])
        elif label == "MARKER NAME":
            hdr["marker"] = line[:60].strip()
        elif label == "END OF HEADER":
            hdr["n_header_lines"] = i + 1
            break
    else:
        raise ValueError("END OF HEADER not found")
    if n_types is None or len(hdr["obs_types"]) != n_types:
        raise ValueError(f"obs types: header says {n_types}, found {hdr['obs_types']}")
    return hdr


def read_header(path):
    return _parse_header(_open_text(path))


# ---------------------------------------------------------------- text differences
def _repair(old: str, diff: str) -> str:
    """Apply a CRINEX text difference: ' ' keep, '&' -> space, other -> replace."""
    if len(diff) > len(old):
        old = old.ljust(len(diff))
    out = list(old)
    for i, c in enumerate(diff):
        if c != " ":
            out[i] = " " if c == "&" else c
    return "".join(out)


def _split_data_line(line: str, n_obs: int):
    """Split a CRINEX 1 data line into n_obs numeric fields + the flag difference."""
    fields = []
    p, L = 0, len(line)
    for _ in range(n_obs):
        if p >= L:
            fields.append("")
            continue
        q = line.find(" ", p)
        if q < 0:
            fields.append(line[p:])
            p = L
        else:
            fields.append(line[p:q])
            p = q + 1
    return fields, (line[p:] if p < L else "")


def _num_update(field: str, st):
    """Update one observable's difference state. st = [arc_order, [D0, D1, ..]] or None.
    Returns the new state (None if the observation is missing)."""
    if field == "":
        return None
    amp = field.find("&")
    if amp >= 0:                                    # start of a new arc
        return [int(field[:amp]), [int(field[amp + 1:])]]
    if st is None:
        raise ValueError(f"difference '{field}' without an initialised arc")
    k, D = st
    if len(D) - 1 < k:                              # order ramps up to arc_order
        D.append(0)
    j = len(D) - 1
    D[j] = int(field)
    for i in range(j, 0, -1):                       # integrate the differences
        D[i - 1] += D[i]
    return st


def _sat_id(s: str) -> str:
    sys = s[0] if s[0] != " " else "G"
    return f"{sys}{int(s[1:3]):02d}"


def _parse_epoch(line: str):
    yy = int(line[1:3])
    t = datetime(2000 + yy if yy < 80 else 1900 + yy, int(line[4:6]), int(line[7:9]),
                 int(line[10:12]), int(line[13:15]))
    sec = float(line[15:26])
    t = t + timedelta(seconds=sec)
    flag = int(line[28])
    n = int(line[29:32])
    sats = [_sat_id(line[32 + 3 * k: 35 + 3 * k]) for k in range(n)]
    return t, flag, n, sats


# --------------------------------------------------------------------------- reader
def read_crx_obs(path):
    """Decode a whole CRINEX 1.0 file. Returns (DataFrame, info)."""
    lines = _open_text(path)
    hdr = _parse_header(lines)
    obs = hdr["obs_types"]
    n_obs = len(obs)

    ep_line = ""
    clk_state = None
    prev = {}                    # sv -> (list of numeric states, flag string)
    rows_t, rows_sv = [], []
    vals, flags_out = [], []
    n_epochs = n_init_epochs = n_arc_starts = 0
    arc_starts = {}              # (sv, obs index) -> number of 'k&value' arc starts
    i = hdr["n_header_lines"]
    N = len(lines)
    while i < N:
        d = lines[i]
        if d.startswith("&"):                        # epoch re-initialisation
            ep_line = " " + d[1:]
            prev = {}
            n_init_epochs += 1
        else:
            ep_line = _repair(ep_line, d)
        t, flag, n, sats = _parse_epoch(ep_line)
        if flag > 1:
            raise NotImplementedError(f"event flag {flag} at line {i + 1} (not expected at COTE)")
        clk = lines[i + 1] if i + 1 < N else ""
        if clk.strip():
            clk_state = _num_update(clk.strip(), clk_state)
        i += 2
        cur = {}
        for sv in sats:
            if i >= N:
                raise ValueError("file ends inside an epoch record")
            fields, fdiff = _split_data_line(lines[i], n_obs)
            i += 1
            st_old, fl_old = prev.get(sv, ([None] * n_obs, ""))
            st_new = []
            row_v = np.full(n_obs, np.nan)
            for k, f in enumerate(fields):
                s0 = st_old[k]
                if "&" in f:
                    n_arc_starts += 1
                    arc_starts[(sv, k)] = arc_starts.get((sv, k), 0) + 1
                s = _num_update(f, s0)          # in place: old epoch state is discarded
                st_new.append(s)
                if s is not None:
                    row_v[k] = s[1][0] / 1000.0
            fl = _repair(fl_old, fdiff).ljust(2 * n_obs)
            if None in st_new:              # rnx2crx rule: flags of a missing field reset to blank
                fl = "".join("  " if st_new[k] is None else fl[2 * k: 2 * k + 2]
                             for k in range(n_obs)) + fl[2 * n_obs:]
            cur[sv] = (st_new, fl)
            rows_t.append(t)
            rows_sv.append(sv)
            vals.append(row_v)
            flags_out.append(fl.ljust(2 * n_obs)[: 2 * n_obs])
        prev = cur
        n_epochs += 1

    V = np.vstack(vals) if vals else np.empty((0, n_obs))
    F = np.array([list(f) for f in flags_out], dtype="U1").reshape(-1, 2 * n_obs)

    def _flag_int(col):
        out = np.full(col.shape, -1, dtype=np.int8)
        m = np.char.isdigit(col)
        out[m] = col[m].astype(np.int8)
        return out

    df = pd.DataFrame({"epoch": pd.to_datetime(rows_t), "sv": rows_sv})
    for k, o in enumerate(obs):
        df[o] = V[:, k]
    for k, o in enumerate(obs):
        lli = _flag_int(F[:, 2 * k])
        ssi = _flag_int(F[:, 2 * k + 1])
        missing = np.isnan(V[:, k])
        lli[missing] = -1
        ssi[missing] = -1
        df[f"LLI_{o}"] = lli
        df[f"SSI_{o}"] = ssi
    arcs = pd.DataFrame([(sv, obs[k], c) for (sv, k), c in arc_starts.items()],
                        columns=["sv", "obs", "arc_starts"])
    arcs = (arcs.pivot(index="sv", columns="obs", values="arc_starts")
            .reindex(columns=obs).fillna(0).astype(int).sort_index())
    info = dict(hdr)
    info["arc_starts"] = arcs           # sv x obs table: CRINEX arc starts (lock/blank restarts)
    info.update(n_epochs=n_epochs, n_rows=len(df), n_init_epochs=n_init_epochs,
                n_arc_starts=n_arc_starts, n_lines=N, reader=__version__)
    return df, info


# ------------------------------------------------------------------- byte budget
def field_bytes(path):
    """Where do the bytes of a CRINEX 1.0 file go?  No integration, only text accounting.

    Returns (df, info).  df: one row per (sys, obs) with n_init, b_init (characters of
    'k&value' arc starts), n_diff, b_diff (characters of difference fields), n_blank.
    info: header/epoch/clock/flag/separator/terminator bytes per file, totals and a closure
    test (sum of parts == decompressed size)."""
    raw = Path(path).read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    text = raw.decode("ascii", errors="replace")
    lines = text.splitlines()
    hdr = _parse_header(lines)
    obs = hdr["obs_types"]
    n_obs = len(obs)
    nh = hdr["n_header_lines"]
    acc = {}                                  # sys -> list of [n_init, b_init, n_diff, b_diff, n_blank] per obs
    flag_b, sep_b = {}, {}
    b_header = sum(len(l) for l in lines[:nh])
    b_epoch = b_clock = 0
    ep_line = ""
    i, N = nh, len(lines)
    while i < N:
        d = lines[i]
        b_epoch += len(d)
        ep_line = (" " + d[1:]) if d.startswith("&") else _repair(ep_line, d)
        _, _, n, sats = _parse_epoch(ep_line)
        b_clock += len(lines[i + 1]) if i + 1 < N else 0
        i += 2
        for sv in sats:
            line = lines[i]
            i += 1
            sys = sv[0]
            a = acc.get(sys)
            if a is None:
                a = acc[sys] = [[0, 0, 0, 0, 0] for _ in range(n_obs)]
                flag_b[sys] = sep_b[sys] = 0
            parts = line.split(" ", n_obs)
            nf = min(len(parts), n_obs)
            for k in range(n_obs):
                f = parts[k] if k < nf else ""
                r = a[k]
                if not f:
                    r[4] += 1
                elif "&" in f:
                    r[0] += 1
                    r[1] += len(f)
                else:
                    r[2] += 1
                    r[3] += len(f)
            fl = len(parts[n_obs]) if len(parts) > n_obs else 0
            flag_b[sys] += fl
            sep_b[sys] += len(line) - fl - sum(len(parts[k]) for k in range(nf))
    rows = []
    for sys, a in sorted(acc.items()):
        for k, o in enumerate(obs):
            n_i, b_i, n_d, b_d, n_b = a[k]
            rows.append(dict(sys=sys, obs=o, n_init=n_i, b_init=b_i, n_diff=n_d, b_diff=b_d, n_blank=n_b))
    df = pd.DataFrame(rows)
    b_term = len(raw) - sum(len(l) for l in lines)
    b_fields = int(df["b_init"].sum() + df["b_diff"].sum()) if len(df) else 0
    parts_sum = b_header + b_epoch + b_clock + b_fields + sum(flag_b.values()) + sum(sep_b.values()) + b_term
    info = dict(bytes_text=len(raw), b_header=b_header, b_epoch=b_epoch, b_clock=b_clock,
                b_fields=b_fields, b_flags=sum(flag_b.values()), b_sep=sum(sep_b.values()),
                b_term=b_term, closure_ok=(parts_sum == len(raw)),
                flag_bytes=flag_b, sep_bytes=sep_b, reader=__version__)
    return df, info
