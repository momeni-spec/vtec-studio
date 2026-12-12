"""RINEX 3 observation files (.rnx / .crx Hatanaka, plain or .gz / .Z / .zip) -> the table the original chain expects.

The original chain (day_chain / batch) was written for RINEX 2.11 and reads the columns L1 L2 C1 P1 P2 S1 S2 with
LLI_* / SSI_*. Here every system's RINEX 3 signals are mapped once per file onto those names, with fixed
priorities (the first code that the header lists AND that has data in the file):

  GPS      L1 <- L1C L1W L1X      L2 <- L2W L2X L2L L2S      C1 <- C1C C1X      P1 <- C1W      P2 <- C2W C2X C2L C2S
           S1 <- S1C S1W S1X      S2 <- S2W S2X S2L S2S
  GLONASS  L1 <- L1C L1P          L2 <- L2P L2C              C1 <- C1C          P1 <- C1P C1C  P2 <- C2P C2C
           S1 <- S1C S1P          S2 <- S2P S2C

The chain's code pins (frozen_phase3.json) are G: L1 L2 C1 P2 and R: L1 L2 P1 P2, i.e. GPS C/A + P(Y) on L2 and
GLONASS P codes, as at COTE. Constant phase shifts between signal variants (SYS / PHASE SHIFT) are absorbed by the
arc levelling; code differences between variants by the satellite / receiver biases that M3 / M4 estimate.

read_obs3(path, systems=("G", "R")) -> (DataFrame, info) with the columns of crx2_data.read_crx_obs; info has
rinex_version, marker, approx_xyz, interval, receiver, antenna, signals {sys: {name: code}}, n_epochs, n_rows.
"""
from __future__ import annotations

import gzip
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

__version__ = "1.0"
PRIORITY = {
    "G": {"L1": ["L1C", "L1W", "L1X"], "L2": ["L2W", "L2X", "L2L", "L2S"], "C1": ["C1C", "C1X"], "P1": ["C1W"],
          "P2": ["C2W", "C2X", "C2L", "C2S"], "S1": ["S1C", "S1W", "S1X"], "S2": ["S2W", "S2X", "S2L", "S2S"]},
    "R": {"L1": ["L1C", "L1P"], "L2": ["L2P", "L2C"], "C1": ["C1C"], "P1": ["C1P", "C1C"], "P2": ["C2P", "C2C"],
          "S1": ["S1C", "S1P"], "S2": ["S2P", "S2C"]},
}
NAMES = ["L1", "L2", "C1", "P2", "P1", "S1", "S2"]


def _quiet_hatanaka() -> None:
    """hatanaka runs its crx2rnx.exe through subprocess.Popen: on Windows each call opened a console window for a moment
    (the black windows during a run). CREATE_NO_WINDOW keeps it hidden; nothing else changes."""
    import sys
    if not sys.platform.startswith("win"):
        return
    try:
        import subprocess
        from hatanaka import hatanaka as _h
    except ImportError:
        return
    if getattr(_h, "_vtec_quiet", False):
        return
    orig = _h._popen

    def _popen(program, args, **kwargs):
        kwargs.setdefault("creationflags", 0x08000000)          # CREATE_NO_WINDOW
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kwargs.setdefault("startupinfo", si)
        return orig(program, args, **kwargs)
    _h._popen = _popen
    _h._vtec_quiet = True


_quiet_hatanaka()


def is_rinex3(path) -> bool:
    """By the name (RINEX 3 long name) or, for other names, by the version in the first header line."""
    n = Path(path).name
    if len(n) > 30 and "_" in n and n[:9].isalnum():
        return True
    try:
        head = open_text(path, limit=4096)
    except Exception:
        return False
    for ln in head.splitlines()[:3]:
        if "RINEX VERSION / TYPE" in ln:
            try:
                return float(ln[:9]) >= 3.0
            except ValueError:
                return False
    return False


def open_text(path, limit: int | None = None) -> str:
    """Decompressed RINEX text (gzip / unix-compress / zip, and Hatanaka CRINEX via the hatanaka package)."""
    raw = Path(path).read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    elif raw[:2] == b"\x1f\x9d":
        import hatanaka
        raw = hatanaka.decompress(raw)
        if isinstance(raw, str):
            raw = raw.encode()
    elif raw[:2] == b"PK":
        with zipfile.ZipFile(Path(path)) as z:
            raw = z.read(z.namelist()[0])
    if b"COMPACT RINEX" in raw[:200]:
        if limit is not None:
            return raw[:limit].decode("ascii", "replace")
        import hatanaka
        raw = hatanaka.decompress(raw)
        if isinstance(raw, str):
            return raw
    return raw.decode("ascii", "replace") if limit is None else raw[:limit].decode("ascii", "replace")


def read_header(lines: list[str]) -> dict:
    h = {"obs_types": {}, "approx_xyz": None, "interval": None, "marker": "", "receiver": "", "antenna": ""}
    cur = None
    for i, ln in enumerate(lines):
        lab = ln[60:].strip()
        if lab == "RINEX VERSION / TYPE":
            h["rinex_version"], h["sat_system"] = ln[:9].strip(), ln[40:60].strip()
        elif lab == "MARKER NAME":
            h["marker"] = ln[:60].strip()
        elif lab == "REC # / TYPE / VERS":
            h["receiver"] = (ln[20:40].strip() + " " + ln[40:60].strip()).strip()
        elif lab == "ANT # / TYPE":
            h["antenna"] = ln[20:40].strip()
        elif lab == "APPROX POSITION XYZ":
            h["approx_xyz"] = tuple(float(ln[14 * k: 14 * k + 14]) for k in range(3))
        elif lab == "INTERVAL":
            h["interval"] = float(ln[:10])
        elif lab == "SYS / # / OBS TYPES":
            if ln[0] != " ":
                cur = ln[0]
                h["obs_types"][cur] = []
            h["obs_types"][cur] += ln[7:60].split()
        elif lab == "END OF HEADER":
            h["n_header_lines"] = i + 1
            return h
    raise ValueError("END OF HEADER not found")


def read_obs3(path, systems=("G", "R")):
    text = open_text(path)
    lines = text.splitlines()
    hdr = read_header(lines)
    if float(hdr.get("rinex_version", "0") or 0) < 3:
        raise ValueError(f"{Path(path).name}: RINEX {hdr.get('rinex_version')} - not a RINEX 3 file")
    types = {s: hdr["obs_types"].get(s, []) for s in systems}
    # field positions of every candidate code
    cand = {s: {nm: [(c, types[s].index(c)) for c in PRIORITY[s][nm] if c in types[s]] for nm in NAMES}
            for s in systems if s in PRIORITY}
    need = {s: sorted({j for nm in NAMES for _, j in cand[s][nm]}) for s in cand}
    t_ep, sv_l, vals, llis, ssis = [], [], [], [], []
    i, n_ep, N = hdr["n_header_lines"], 0, len(lines)
    while i < N:
        ln = lines[i]
        if not ln.startswith(">"):
            i += 1
            continue
        try:
            flag, nsat = int(ln[31:32] or 0), int(ln[32:35])
        except ValueError:
            i += 1
            continue
        if flag > 1:                                         # event records: skip their lines
            i += 1 + nsat
            continue
        sec = float(ln[19:29])
        t = datetime(int(ln[2:6]), int(ln[7:9]), int(ln[10:12]), int(ln[13:15]), int(ln[16:18]), int(sec),
                     int(round((sec - int(sec)) * 1e6)) % 1000000)
        n_ep += 1
        for ln2 in lines[i + 1: i + 1 + nsat]:
            s = ln2[0:1]
            if s not in need:
                continue
            row_v, row_l, row_s = {}, {}, {}
            for j in need[s]:
                a = 3 + 16 * j
                f = ln2[a: a + 14].strip()
                row_v[j] = float(f) if f else np.nan
                c = ln2[a + 14: a + 15]
                row_l[j] = int(c) if c.strip().isdigit() else -1
                c = ln2[a + 15: a + 16]
                row_s[j] = int(c) if c.strip().isdigit() else -1
            t_ep.append(t)
            sv_l.append(f"{s}{int(ln2[1:3]):02d}")
            vals.append((s, row_v))
            llis.append(row_l)
            ssis.append(row_s)
        i += 1 + nsat
    # choose one code per name and system: the first in priority order that has data
    chosen = {}
    for s in cand:
        idx = [k for k, (ss, _) in enumerate(vals) if ss == s]
        chosen[s] = {}
        for nm in NAMES:
            for c, j in cand[s][nm]:
                if any(np.isfinite(vals[k][1][j]) for k in idx[:20000]):
                    chosen[s][nm] = (c, j)
                    break
    n = len(t_ep)
    out = {"epoch": pd.to_datetime(t_ep), "sv": np.array(sv_l, dtype=object)}
    for nm in NAMES:
        v = np.full(n, np.nan)
        l = np.full(n, -1, np.int8)
        q = np.full(n, -1, np.int8)
        for k, (s, rv) in enumerate(vals):
            cj = chosen.get(s, {}).get(nm)
            if cj is not None:
                j = cj[1]
                v[k], l[k], q[k] = rv[j], llis[k][j], ssis[k][j]
        out[nm], out[f"LLI_{nm}"], out[f"SSI_{nm}"] = v, l, q
    cols = ["epoch", "sv"] + NAMES + [f"{p}_{nm}" for nm in NAMES for p in ("LLI", "SSI")]
    df = pd.DataFrame(out)[cols]
    info = {k: hdr.get(k) for k in ("rinex_version", "sat_system", "marker", "approx_xyz", "interval", "receiver",
                                    "antenna", "n_header_lines")}
    info.update(obs_types=NAMES, signals={s: {nm: cj[0] for nm, cj in chosen[s].items()} for s in chosen},
                n_epochs=n_ep, n_rows=n, reader=f"rinex3 {__version__}",
                header_types={s: types[s] for s in types})
    return df, info


def describe(info: dict) -> str:
    """'GPS L1C L2W C1C C2W; GLONASS L1C L2P C1P C2P' - the signals used."""
    name = {"G": "GPS", "R": "GLONASS"}
    out = []
    for s, m in info.get("signals", {}).items():
        out.append(f"{name.get(s, s)}: " + " ".join(f"{k}={v}" for k, v in m.items()))
    return "; ".join(out)


# ---------------------------------------------------------------- navigation (RINEX 3 mixed / GPS / GLONASS)
GPS_COLS = [["iode", "crs", "dn", "m0"], ["cuc", "e", "cus", "sqrta"], ["toe", "cic", "omega0", "cis"],
            ["i0", "crc", "omega", "omegadot"], ["idot", "l2codes", "week", "l2pflag"], ["ura", "health", "tgd", "iodc"],
            ["ttm", "fit", "spare1", "spare2"]]
GLO_COLS = [["x", "xdot", "xacc", "health"], ["y", "ydot", "yacc", "k"], ["z", "zdot", "zacc", "age"]]
LINES = {"G": 8, "E": 8, "C": 8, "J": 8, "I": 8, "R": 4, "S": 4}
WEEK_S = 604800.0
GPS0 = datetime(1980, 1, 6)


def _f(s: str) -> float:
    s = s.strip().replace("D", "E").replace("d", "e")
    return float(s) if s else np.nan


def read_nav3(path):
    """RINEX 3 navigation (BRDC00IGS_R_..._MN.rnx and the like) -> (gps, glonass) DataFrames with the columns of
    rnx2nav.read_nav2 (toc as datetime, toc_s, toe_s, ttm_s for GPS; GLONASS x y z in km, toc in UTC as written)."""
    lines = open_text(path).splitlines()
    nh = next(i for i, ln in enumerate(lines) if "END OF HEADER" in ln) + 1
    g_rows, r_rows, bad = [], [], 0
    i, N = nh, len(lines)
    while i < N:
        ln = lines[i]
        s = ln[:1]
        if s not in LINES or not ln[1:3].strip().isdigit():
            i += 1
            continue
        per = LINES[s]
        chunk = [x.ljust(80) for x in lines[i:i + per]]
        i += per
        if s not in ("G", "R"):
            continue
        try:
            c = chunk[0]
            t = datetime(int(c[4:8]), int(c[9:11]), int(c[12:14]), int(c[15:17]), int(c[18:20]), int(c[21:23]))
            v0 = [_f(c[23 + 19 * k: 42 + 19 * k]) for k in range(3)]
            rec = {"sv": f"{s}{int(c[1:3]):02d}", "toc": t}
            if s == "G":
                rec.update(af0=v0[0], af1=v0[1], af2=v0[2])
            else:
                rec.update(taun=v0[0], gamman=v0[1], tk=v0[2])
            for k, names in enumerate(GPS_COLS if s == "G" else GLO_COLS, start=1):
                for j, name in enumerate(names):
                    rec[name] = _f(chunk[k][4 + 19 * j: 23 + 19 * j]) if k < len(chunk) else np.nan
            (g_rows if s == "G" else r_rows).append(rec)
        except (ValueError, IndexError):
            bad += 1
    G, R = pd.DataFrame(g_rows), pd.DataFrame(r_rows)
    if len(G):
        G["toc_s"] = (G["toc"] - GPS0).dt.total_seconds()
        G = G.drop(columns=["spare1", "spare2"], errors="ignore")
        G["toe_s"] = G["week"] * WEEK_S + G["toe"]
        tt = G["week"] * WEEK_S + G["ttm"]
        d = tt - G["toe_s"]
        G["ttm_s"] = tt - WEEK_S * (d > WEEK_S / 2) + WEEK_S * (d < -WEEK_S / 2)
        for c_ in ("health", "iode", "iodc", "week"):
            G[c_] = G[c_].round().astype("Int64")
    if len(R):
        R["toc_s"] = (R["toc"] - GPS0).dt.total_seconds()
        for c_ in ("health", "k", "age"):
            R[c_] = R[c_].round().astype("Int64")
    return G, R, {"n_gps": len(G), "n_glo": len(R), "n_bad": bad}
