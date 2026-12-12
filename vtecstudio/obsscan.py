"""One pass over a RINEX observation file (CRINEX 1 / 3 or plain RINEX 2 / 3, any compression) WITHOUT decoding the
observation values: what layer 2 needs to describe a station's data.

  scan(path) -> dict
    header      receiver, antenna, firmware, position, interval, observation types (stainv.read_obs_header)
    epochs      epoch times (datetime64), events, re-initialisations, gaps
    bins        per satellite a boolean 5-min occupancy over the file's day (288 bins)
    se          per satellite the number of epochs
    presence    per (system, observable) the number of satellite-epochs WITH a value
    sat_obs     per (satellite, observable) the number of epochs with a value (GLONASS L1-only test etc.)
    lli         per (system, observable) the number of loss-of-lock indicators (LLI bit 0 set)

Why no decoding: in CRINEX the data line of a satellite holds one field per observable separated by single spaces;
an EMPTY field is a missing observation, whatever the difference order of the others (Hatanaka 2008). The LLI / SSI
flags are a text difference per satellite. So presence and loss-of-lock counts come from the compressed text, and a
day is scanned in about a second (the Hatanaka program and the numeric decoding are not needed).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

NB = 288                                    # 5-min bins per day


def _repair(old: str, diff: str) -> str:
    if len(diff) > len(old):
        old = old.ljust(len(diff))
    out = list(old)
    for i, c in enumerate(diff):
        if c != " ":
            out[i] = " " if c == "&" else c
    return "".join(out)


def _present(field: str) -> bool:
    """v0.21.18 (reminder M10): a field holds an observation when it is not blank AND not exactly zero - RINEX allows
    0.0 for a missing value and stream files write L2 = C2W = S2W = 0.000 (the same rule as legacy.zero_to_nan)."""
    t = field.strip()
    if not t:
        return False
    try:
        return float(t) != 0.0
    except ValueError:
        return True


def _crx_value(st, f: str):
    """CRINEX field -> (new state, integer value in 1/1000 units, None if blank). Same recursion as crinex.py:
    'k&v' starts an arc of order k with value v; later fields are the current highest-order difference."""
    if f == "":
        return None, None
    if f[1:2] == "&":
        try:
            order, arc = -1, int(f[0])
        except ValueError:
            return None, None
        prev, f = [0] * 7, f[2:]
    elif st is None:
        return None, None                     # arc not initialized (corrupt) - counted as present, as before
    else:
        order, arc, prev = st
    from .crinex import _cint
    u = [0] * 7
    u[0] = _cint(f)
    if order < arc:
        order += 1
        for k in range(order):
            u[k + 1] = u[k] + prev[k]
    else:
        for k in range(order):
            u[k + 1] = u[k] + prev[k + 1]
    return [order, arc, u], u[order]


def _split(line: str, n: int):
    fields, p, L = [], 0, len(line)
    for _ in range(n):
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


def _ep2(e):
    yy = int(e[1:3])
    t = datetime(2000 + yy if yy < 80 else 1900 + yy, int(e[4:6]), int(e[7:9]), int(e[10:12]), int(e[13:15]))
    return t + timedelta(seconds=float(e[15:26])), int(e[28]), int(e[29:32])


def _ep3(e):
    t = datetime(int(e[2:6]), int(e[7:9]), int(e[10:12]), int(e[13:15]), int(e[16:18]))
    return t + timedelta(seconds=float(e[18:29])), int(e[31]), int(e[32:35])


def _sv(s: str) -> str:
    s = s.ljust(3)
    return (s[0] if s[0] != " " else "G") + s[1:3].replace(" ", "0")


def scan(path, day: datetime | None = None) -> dict:
    from . import legacy
    (stainv,) = legacy.load("stainv")
    lines = stainv.open_lines(Path(path))
    h = stainv.read_obs_header(lines)
    crx, v3 = bool(h["crinex_version"]), h["major"] >= 3
    types = h["obs3"] if v3 else None
    t2 = h["obs2"]
    ntypes = (lambda s: len(types.get(s, []))) if v3 else (lambda s: len(t2))
    tnames = (lambda s: types.get(s, [])) if v3 else (lambda s: t2)
    i, N = h["n_header_lines"], len(lines)
    ep = ""
    flags_prev: dict[str, str] = {}
    crx_state: dict[str, list] = {}         # CRINEX: per satellite, per type the difference state
    n_zero = 0                              # fields written as 0.000 (counted as missing)
    times = []
    bins: dict[str, np.ndarray] = {}
    se: dict[str, int] = {}
    pres: dict[tuple, int] = {}
    satobs: dict[tuple, int] = {}
    lli: dict[tuple, int] = {}
    n_ev = n_init = 0
    d0 = None
    while i < N:
        d = lines[i]
        if not d.strip():
            i += 1
            continue
        if crx:
            if (v3 and d.startswith(">")) or (not v3 and d.startswith("&")):
                ep = d if v3 else " " + d[1:]
                n_init += 1
                flags_prev = {}
                crx_state = {}
            else:
                ep = _repair(ep, d)
        else:
            ep = d
        try:
            t, flag, n = (_ep3 if v3 else _ep2)(ep)
        except (ValueError, IndexError):
            i += 1
            continue
        i += 1
        if 2 <= flag <= 5:
            n_ev += 1
            i += n
            continue
        if d0 is None:
            d0 = day or datetime(t.year, t.month, t.day)
        b = int((t - d0).total_seconds() // 300)
        times.append(t)
        if crx:
            i += 1                                                 # clock line
            c0 = 41 if v3 else 32
            svs = [_sv(ep[c0 + 3 * k: c0 + 3 * k + 3]) for k in range(n)]
            data = lines[i: i + n]
            i += n
            parsed = []
            new_state = {}
            for sv, dl in zip(svs, data):
                s = sv[0]
                f, fl = _split(dl, ntypes(s))
                old = flags_prev.get(sv, "")
                fl = _repair(old, fl)
                flags_prev[sv] = fl
                prev = crx_state.get(sv, [])
                sts, pr = [], []
                for j, x in enumerate(f):
                    st, val = _crx_value(prev[j] if j < len(prev) else None, x)
                    sts.append(st)
                    ok = x != "" and val != 0
                    n_zero += int(x != "" and val == 0)
                    pr.append(ok)
                new_state[sv] = sts
                parsed.append((sv, pr, fl))
            crx_state = new_state
        elif v3:
            parsed = []
            for dl in lines[i: i + n]:
                sv = _sv(dl[:3])
                nt = ntypes(sv[0])
                pr, fl = [], []
                for j in range(nt):
                    a = 3 + 16 * j
                    pr.append(_present(dl[a:a + 14]))
                    n_zero += int(bool(dl[a:a + 14].strip()) and not pr[-1])
                    fl.append(dl[a + 14:a + 16].ljust(2))
                parsed.append((sv, pr, "".join(fl)))
            i += n
        else:
            sl = ep[32:68]
            extra = (n - 1) // 12
            for k in range(extra):
                sl += lines[i + k][32:68]
            i += extra
            nl = max(1, -(-len(t2) // 5))
            parsed = []
            for k in range(n):
                sv = _sv(sl[3 * k:3 * k + 3])
                txt = "".join(lines[i + m][:80].ljust(80) for m in range(nl) if i + m < N)
                pr, fl = [], []
                for j in range(len(t2)):
                    a = 16 * j + 0 * (j // 5)
                    row, col = divmod(j, 5)
                    a = 80 * row + 16 * col
                    pr.append(_present(txt[a:a + 14]))
                    n_zero += int(bool(txt[a:a + 14].strip()) and not pr[-1])
                    fl.append(txt[a + 14:a + 16])
                parsed.append((sv, pr, "".join(fl)))
                i += nl
        for sv, pr, fl in parsed:
            s = sv[0]
            se[sv] = se.get(sv, 0) + 1
            if 0 <= b < NB:
                bins.setdefault(sv, np.zeros(NB, bool))[b] = True
            names = tnames(s)
            for j, ok in enumerate(pr):
                if not ok or j >= len(names):
                    continue
                o = names[j]
                pres[(s, o)] = pres.get((s, o), 0) + 1
                satobs[(sv, o)] = satobs.get((sv, o), 0) + 1
                c = fl[2 * j: 2 * j + 1] if 2 * j < len(fl) else ""
                if c.strip().isdigit() and int(c) & 1:
                    lli[(s, o)] = lli.get((s, o), 0) + 1
    tt = np.array(times, dtype="datetime64[s]")
    gaps = np.diff(np.sort(tt).astype(np.int64)) if len(tt) > 1 else np.array([])
    return {"header": h, "epochs": tt, "n_events": n_ev, "n_reinit": n_init, "n_zero_fields": n_zero, "bins": bins, "se": se,
            "presence": pres, "sat_obs": satobs, "lli": lli, "max_gap_s": float(gaps.max()) if len(gaps) else np.nan,
            "day0": d0}
