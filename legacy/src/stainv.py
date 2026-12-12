"""stainv.py - station file inventory for a second GNSS station (MCM4) - headers, epochs, receiver DCBs.

v1.0 (P3_04 Cell 1, 2026-11-21). Pure Python + numpy/pandas; reads the raw files in memory (gz, Unix .Z, plain).
  open_bytes(path) / open_lines(path)   decompressed content (.gz, .Z via dcb.unlzw, plain)
  parse_obs_name(name)                  RINEX 2 short name (mcm4DDD0.24d[.gz|.Z], also .24o) or RINEX 3 long name
                                        (MCM400ATA_R_2024DDD0000_01D_30S_MO.crx[.gz], also .rnx) -> dict or None
  read_obs_header(lines)                RINEX 2 / 3 header (plain or CRINEX 1 / 3): versions, marker, receiver,
                                        antenna, XYZ, interval, observation types (per system for RINEX 3)
  walk_epochs(lines, hdr)               epoch records of a CRINEX 1 / 3 (or plain RINEX 2 / 3) file, without decoding
                                        the data: epochs, events, gaps, satellite-epochs and satellites per system
  scan_obs(path)                        one inventory row (header + epochs + timing); errors caught in 'error'
  decode_crx1(path)                     crx2_data.read_crx_obs, also for .Z files (in memory)
  obs_availability(df, obs_types)       % of satellite-epochs with each observable, per system
  pair_availability(df, pairs)          % of satellite-epochs with the full set L1, L2, code1, code2 (candidate pins)
  gim_station_dcb(path, sites)          receiver DCB lines of a CODE IONEX header (AUX block), header only
  code_dcb_name(name)                   CODE monthly DCB file name -> (type, year, month) or None
  runs(days)                            '1-5, 9, 12-14'

CRINEX layout used by walk_epochs (checked with RNX2CRX 4.1.0 on COTE DOY 077 and on a synthetic RINEX 3 file):
CRINEX 1 epoch line = RINEX 2 epoch line with all satellites on one line, text-differenced against the previous
epoch line ('&' first character = re-initialisation), then one clock line, then ONE line per satellite. CRINEX 3:
'>' first character = re-initialisation, number of satellites in columns 33-35, satellite list from column 42, one
clock line, one line per satellite. Event records (flag 2-5): epoch line (always re-initialised) + n plain special
records, no clock line.
"""
import gzip
import re
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

__version__ = "1.0 (P3_04 Cell 1)"
SYSTEMS = "GRECJSI"


# ----------------------------------------------------------------------------- I/O
def open_bytes(path):
    raw = Path(path).read_bytes()
    if raw[:2] == b"\x1f\x8b":
        return gzip.decompress(raw)
    if raw[:2] == b"\x1f\x9d":
        import dcb
        return dcb.unlzw(raw)
    return raw


def open_lines(path):
    return open_bytes(path).decode("ascii", errors="replace").splitlines()


def header_lines(path, max_lines=3000):
    """Header only (up to END OF HEADER); streams .gz files, decompresses .Z / plain whole."""
    p = Path(path)
    with open(p, "rb") as f:
        magic = f.read(2)
    if magic == b"\x1f\x8b":
        out = []
        with gzip.open(p, "rt", encoding="ascii", errors="replace") as f:
            for ln in f:
                out.append(ln.rstrip("\r\n"))
                if "END OF HEADER" in ln[60:] or len(out) >= max_lines:
                    break
        return out
    lines = open_lines(p)
    for i, ln in enumerate(lines[:max_lines]):
        if "END OF HEADER" in ln[60:]:
            return lines[:i + 1]
    return lines[:max_lines]


# ------------------------------------------------------------------------- names
_R2 = re.compile(r"^([a-z0-9]{4})(\d{3})([a-x0])\.(\d{2})([dDoO])(\.gz|\.Z|\.z)?$", re.I)
_R3 = re.compile(r"^([A-Z0-9]{4})(\d)(\d)([A-Z]{3})_([RSU])_(\d{4})(\d{3})(\d{2})(\d{2})_(\d{2}[MHDU])_(\d{2}[SMHDZ])_"
                 r"([GRECJSIM])O\.(crx|rnx)(\.gz|\.Z)?$", re.I)


def parse_obs_name(name):
    m = _R2.match(name)
    if m:
        yy = int(m.group(4))
        return {"fmt": "rnx2", "site": m.group(1).upper(), "year": 2000 + yy if yy < 80 else 1900 + yy,
                "doy": int(m.group(2)), "session": m.group(3), "hatanaka": m.group(5).lower() == "d",
                "compression": (m.group(6) or "").lower()}
    m = _R3.match(name)
    if m:
        return {"fmt": "rnx3", "site": m.group(1).upper(), "year": int(m.group(6)), "doy": int(m.group(7)),
                "session": f"{m.group(8)}{m.group(9)}", "hatanaka": m.group(13).lower() == "crx",
                "compression": (m.group(14) or "").lower(), "period": m.group(10), "rate": m.group(11)}
    return None


_DCBN = re.compile(r"^(P1P2|P1C1|P2C2)(\d{2})(\d{2})(_ALL)?\.DCB(\.Z|\.gz)?$", re.I)


def code_dcb_name(name):
    m = _DCBN.match(name)
    if not m:
        return None
    return {"type": m.group(1).upper() + ("_ALL" if m.group(4) else ""), "year": 2000 + int(m.group(2)),
            "month": int(m.group(3))}


def runs(days):
    d = sorted({int(x) for x in days})
    if not d:
        return "-"
    out, a, b = [], d[0], d[0]
    for x in d[1:]:
        if x == b + 1:
            b = x
            continue
        out.append(f"{a}" if a == b else f"{a}-{b}")
        a = b = x
    out.append(f"{a}" if a == b else f"{a}-{b}")
    return ", ".join(out)


# ------------------------------------------------------------------------ header
def read_obs_header(lines):
    h = {"crinex_version": "", "rinex_version": "", "marker": "", "marker_number": "", "rec_number": "",
         "rec_type": "", "rec_version": "", "ant_number": "", "ant_type": "", "approx_xyz": (np.nan,) * 3,
         "ant_delta_hen": (np.nan,) * 3, "interval": np.nan, "obs2": [], "obs3": {}, "time_first": "",
         "n_header_lines": 0, "comments": []}
    n2, cur3, n3 = None, None, {}
    for i, ln in enumerate(lines):
        lab, b = ln[60:].strip(), ln[:60]
        if lab == "CRINEX VERS   / TYPE" or lab.startswith("CRINEX VERS"):
            h["crinex_version"] = b[:20].strip()
        elif lab == "RINEX VERSION / TYPE":
            h["rinex_version"] = b[:9].strip()
            h["sat_system"] = b[40:41].strip()
        elif lab == "MARKER NAME":
            h["marker"] = b.strip()
        elif lab == "MARKER NUMBER":
            h["marker_number"] = b[:20].strip()
        elif lab == "REC # / TYPE / VERS":
            h["rec_number"], h["rec_type"], h["rec_version"] = b[:20].strip(), b[20:40].strip(), b[40:60].strip()
        elif lab == "ANT # / TYPE":
            h["ant_number"], h["ant_type"] = b[:20].strip(), b[20:40].strip()
        elif lab == "APPROX POSITION XYZ":
            h["approx_xyz"] = tuple(float(b[14 * k:14 * k + 14]) for k in range(3))
        elif lab == "ANTENNA: DELTA H/E/N":
            h["ant_delta_hen"] = tuple(float(b[14 * k:14 * k + 14]) for k in range(3))
        elif lab == "INTERVAL":
            h["interval"] = float(b[:10])
        elif lab == "TIME OF FIRST OBS":
            h["time_first"] = b[:43].strip()
        elif lab == "COMMENT":
            h["comments"].append(b.rstrip())
        elif lab == "# / TYPES OF OBSERV":
            if n2 is None and b[:6].strip():
                n2 = int(b[:6])
            h["obs2"] += [b[6 + 6 * k:12 + 6 * k].strip() for k in range(9) if b[6 + 6 * k:12 + 6 * k].strip()]
        elif lab == "SYS / # / OBS TYPES":
            if b[0] != " ":
                cur3 = b[0]
                n3[cur3] = int(b[3:6])
                h["obs3"][cur3] = []
            if cur3:
                h["obs3"][cur3] += [b[7 + 4 * k:10 + 4 * k].strip() for k in range(13) if b[7 + 4 * k:10 + 4 * k].strip()]
        elif lab == "END OF HEADER":
            h["n_header_lines"] = i + 1
            break
    if not h["n_header_lines"]:
        raise ValueError("END OF HEADER not found")
    if n2 is not None and len(h["obs2"]) != n2:
        raise ValueError(f"# / TYPES OF OBSERV: header says {n2}, found {len(h['obs2'])}")
    for s, n in n3.items():
        if len(h["obs3"][s]) != n:
            raise ValueError(f"SYS / # / OBS TYPES {s}: header says {n}, found {len(h['obs3'][s])}")
    v = h["rinex_version"][:1]
    h["major"] = int(v) if v.isdigit() else 0
    return h


def obs_types_text(h):
    if h["major"] >= 3:
        return " | ".join(f"{s}: {' '.join(t)}" for s, t in sorted(h["obs3"].items()))
    return " ".join(h["obs2"])


# ------------------------------------------------------------------------ epochs
def _repair(old, diff):
    if len(diff) > len(old):
        old = old.ljust(len(diff))
    out = list(old)
    for i, c in enumerate(diff):
        if c != " ":
            out[i] = " " if c == "&" else c
    return "".join(out)


def _ep2(e):       # RINEX 2 epoch fields (CRINEX 1 line: all satellites on one line)
    yy = int(e[1:3])
    t = datetime(2000 + yy if yy < 80 else 1900 + yy, int(e[4:6]), int(e[7:9]), int(e[10:12]), int(e[13:15]))
    return t + timedelta(seconds=float(e[15:26])), int(e[28]), int(e[29:32]), 32


def _ep3(e):
    t = datetime(int(e[2:6]), int(e[7:9]), int(e[10:12]), int(e[13:15]), int(e[16:18]))
    return t + timedelta(seconds=float(e[18:29])), int(e[31]), int(e[32:35]), 41


def walk_epochs(lines, hdr):
    """Epoch statistics without decoding the data lines. CRINEX 1/3 and plain RINEX 2/3 (plain RINEX 2: data lines
    per satellite = ceil(n_obs / 5), satellite list continued every 12 satellites)."""
    crx = bool(hdr["crinex_version"])
    v3 = hdr["major"] >= 3
    n2 = len(hdr["obs2"])
    i, N = hdr["n_header_lines"], len(lines)
    ep = ""
    times, nsat = [], []
    se = {s: 0 for s in SYSTEMS}
    sats = set()
    n_ev = n_init = n_flag1 = 0
    while i < N:
        d = lines[i]
        if not d.strip():
            i += 1
            continue
        if crx:
            if (v3 and d.startswith(">")) or (not v3 and d.startswith("&")):
                ep = d if v3 else " " + d[1:]
                n_init += 1
            else:
                ep = _repair(ep, d)
        else:
            ep = d
        t, flag, n, c0 = (_ep3 if v3 else _ep2)(ep)
        i += 1
        if 2 <= flag <= 5:                                   # event: n special records, no clock line
            n_ev += 1
            i += n
            continue
        if crx:
            i += 1                                           # clock line
            sl = ep[c0:c0 + 3 * n]
            i += n
        elif v3:
            sl = "".join(lines[i + k][:3] for k in range(n))
            i += n
        else:
            sl = ep[32:68]
            extra = (n - 1) // 12
            for k in range(extra):
                sl += lines[i + k][32:68]
            i += extra + n * max(1, -(-n2 // 5))
        if flag == 1:
            n_flag1 += 1
        times.append(t)
        nsat.append(n)
        for k in range(n):
            sv = sl[3 * k:3 * k + 3]
            s = sv[0] if sv[0] != " " else "G"
            if s in se:
                se[s] += 1
            sats.add(s + sv[1:].replace(" ", "0"))
    tt = pd.to_datetime(times)
    out = {"n_epochs": len(tt), "n_events": n_ev, "n_reinit": n_init, "n_flag1": n_flag1,
           "first": tt.min() if len(tt) else pd.NaT, "last": tt.max() if len(tt) else pd.NaT,
           "sat_epochs": int(sum(se.values())), "mean_sats": float(np.mean(nsat)) if nsat else np.nan}
    for s in SYSTEMS:
        out[f"se_{s}"] = se[s]
        out[f"nsv_{s}"] = sum(1 for x in sats if x[0] == s)
    if len(tt) > 1:
        dt = np.diff(np.sort(tt.values).astype("datetime64[s]").astype(np.int64))
        out["max_gap_s"] = float(dt.max())
        out["n_dup_epochs"] = int((dt == 0).sum())
    else:
        out["max_gap_s"], out["n_dup_epochs"] = np.nan, 0
    out["_times"] = tt
    return out


def scan_obs(path, year=None):
    import time
    p = Path(path)
    row = {"file": p.name, "folder": str(p.parent), "bytes": p.stat().st_size, "mtime": int(p.stat().st_mtime),
           "error": ""}
    nm = parse_obs_name(p.name) or {}
    row.update({k: nm.get(k, "") for k in ("fmt", "site", "year", "doy", "compression")})
    t0 = time.time()
    try:
        lines = open_lines(p)
        h = read_obs_header(lines)
        row.update(crinex=h["crinex_version"], rinex=h["rinex_version"], marker=h["marker"],
                   marker_number=h["marker_number"], rec_number=h["rec_number"], rec_type=h["rec_type"],
                   rec_version=h["rec_version"], ant_type=h["ant_type"], ant_number=h["ant_number"],
                   x=h["approx_xyz"][0], y=h["approx_xyz"][1], z=h["approx_xyz"][2], dH=h["ant_delta_hen"][0],
                   interval=h["interval"], obs_types=obs_types_text(h))
        w = walk_epochs(lines, h)
        tt = w.pop("_times")
        row.update(w)
        dsec = pd.Series(tt).dt.floor("D")
        if len(tt) and row.get("doy"):
            day0 = pd.Timestamp(int(row["year"]), 1, 1) + pd.Timedelta(days=int(row["doy"]) - 1)
            row["epochs_in_day"] = int((dsec == day0).sum())
            row["epochs_other_day"] = int((dsec != day0).sum())
        iv = h["interval"] if np.isfinite(h["interval"]) else 30.0
        row["expected_epochs"] = int(round(86400 / iv))
    except Exception as e:                                       # noqa: BLE001
        row["error"] = f"{type(e).__name__}: {e}"[:200]
    row["scan_s"] = round(time.time() - t0, 2)
    return row


# --------------------------------------------------------------------- decoding
def strip_crx1_events(lines):
    """Remove CRINEX 1 event records (flag 2-5: '&' epoch line + n special records, no clock line). Safe because
    RNX2CRX re-initialises the epoch line and every arc after an event. Returns (lines, n_events_removed)."""
    out, i, n_rm, N = [], 0, 0, len(lines)
    nh = next((k + 1 for k, ln in enumerate(lines) if "END OF HEADER" in ln[60:]), 0)
    out += lines[:nh]
    i = nh
    while i < N:
        d = lines[i]
        if d.startswith("&") and len(d) >= 32 and d[28] in "2345":
            n = int(d[29:32])
            i += 1 + n
            n_rm += 1
            continue
        out.append(d)
        i += 1
    return out, n_rm


def decode_crx1(path):
    """crx2_data.read_crx_obs for .gz, .Z or plain CRINEX 1 files (decompressed in memory, event records removed).
    info['events_removed'] = number of event records taken out before decoding."""
    import crx2_data
    lines, n_rm = strip_crx1_events(open_lines(path))
    orig = crx2_data._open_text
    crx2_data._open_text = lambda _p: lines
    try:
        df, info = crx2_data.read_crx_obs(path)
    finally:
        crx2_data._open_text = orig
    info["events_removed"] = n_rm
    return df, info


def geodetic(x, y, z):
    """WGS84 ECEF (m) -> geodetic latitude, longitude (deg), height (m); Bowring + 3 iterations."""
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    lon = np.degrees(np.arctan2(y, x))
    p = np.hypot(x, y)
    lat = np.arctan2(z, p * (1 - e2))
    for _ in range(5):
        N = a / np.sqrt(1 - e2 * np.sin(lat) ** 2)
        h = p / np.cos(lat) - N
        lat = np.arctan2(z, p * (1 - e2 * N / (N + h)))
    N = a / np.sqrt(1 - e2 * np.sin(lat) ** 2)
    return float(np.degrees(lat)), float(lon), float(p / np.cos(lat) - N)


F1, F2 = 1575.42e6, 1227.60e6
TECU_PER_NS_GPS = (F1 ** 2 * F2 ** 2 / (40.308e16 * (F1 ** 2 - F2 ** 2))) * 0.299792458   # P2 - P1 = 1 ns -> TECU


def obs_availability(df, obs_types):
    rows = []
    for s, g in df.groupby(df.sv.str[0]):
        r = {"sys": s, "sat_epochs": len(g), "satellites": g.sv.nunique()}
        for o in obs_types:
            r[o] = round(100.0 * g[o].notna().mean(), 2) if o in g else np.nan
        rows.append(r)
    return pd.DataFrame(rows)


def pair_availability(df, pairs):
    """pairs: {'G': [('L1','L2','C1','P2'), ...], 'R': [...]} -> % of satellite-epochs with all four observables."""
    rows = []
    for s, lst in pairs.items():
        g = df[df.sv.str[0] == s]
        for q in lst:
            have = [c for c in q if c in g]
            pct = round(100.0 * g[list(q)].notna().all(axis=1).mean(), 2) if len(have) == len(q) and len(g) else 0.0
            nsv = int(g[g[list(q)].notna().all(axis=1)].sv.nunique()) if len(have) == len(q) and len(g) else 0
            rows.append({"sys": s, "set": "+".join(q), "pct_sat_epochs": pct, "satellites": nsv,
                         "missing_types": ",".join(c for c in q if c not in g)})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------------- DCBs
def gim_station_dcb(path, sites):
    """Receiver DCB lines of one IONEX header for the given 4-character sites -> (rows, info)."""
    import ionex
    lines = header_lines(path)
    rows, n_sta, n_sat, in_aux, aux = [], 0, 0, False, ""
    sites = [s.upper() for s in sites]
    for ln in lines:
        lab, body = ln[60:].strip(), ln[:60]
        if lab == "START OF AUX DATA":
            in_aux, aux = True, body.strip()
        elif lab == "END OF AUX DATA":
            in_aux = False
        elif in_aux and lab in ("PRN / BIAS / RMS", "STATION / BIAS / RMS"):
            r = ionex._dcb_line(body, lab)
            if not r:
                continue
            if r["kind"] == "sat":
                n_sat += 1
                continue
            n_sta += 1
            nm = r["station"].split()[0].upper() if r["station"] else ""
            if nm in sites:
                r["site"] = nm
                rows.append(r)
    return rows, {"n_station_lines": n_sta, "n_sat_lines": n_sat, "aux": aux, "header_lines": len(lines)}
