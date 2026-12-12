"""ionex.py - IONEX (global ionosphere map) reader and interpolation, pure Python + numpy. COTE 2024.

v1.0 (P2_04 Cell 4, 2026-11-19).
  open_text(path)                 text of a .INX / .INX.gz / .INX.Z / .??i file (uses dcb.unlzw for .Z)
  read_ionex(path)                -> dict: header, t (GPS s of each map), lat, lon (grid, deg), hgt (km),
                                     base_radius (km), tec / rms (n_map, n_lat, n_lon) in TECU (NaN = 9999),
                                     dcb (DataFrame kind, sys, prn, station, domes, bias_ns, rms_ns),
                                     comments (list), mapping (header string)
  grid_value(ix, field, k, lat, lon)   bilinear value of map k at (lat, lon); latitude clamped to the grid
  interp(ix, t, lat, lon, field='tec', rotate=True)
                                  value at GPS seconds t: bilinear in space, linear in time between the two
                                  neighbouring maps; rotate=True = the IONEX-recommended 'rotated maps'
                                  (each map shifted in longitude by the Earth rotation, i.e. interpolation
                                  in a sun-fixed frame; Schaer et al. 1998, IONEX 1.0, eq. 3)
  outside_lat(ix, lat)            True where |lat| is beyond the grid (value taken at the edge row)

IONEX 1.0/1.1 (Schaer, Gurtner & Feltens 1998): header labels in columns 61-80; each map
'START OF TEC MAP' / 'EPOCH OF CURRENT MAP' (6I6) / per latitude 'LAT/LON1/LON2/DLON/H' (2X,5F6.1) then
the values (16I5 per line) / 'END OF TEC MAP'; RMS maps likewise ('START OF RMS MAP'). Values are in
10**EXPONENT TECU (an EXPONENT line inside a map overrides the header). The AUX block 'DIFFERENTIAL CODE
BIASES' holds satellite lines 'PRN / BIAS / RMS' (3X,A1,I2.2,2F10.3) and receiver lines
'STATION / BIAS / RMS' (3X,A1,2X,A4,1X,A9,2F10.3), in ns. Epochs are taken as GPS time (IONEX says UT;
the 18 s are irrelevant for 1-h or 2-h maps).
"""
import gzip
import re
from pathlib import Path

import numpy as np
import pandas as pd

__version__ = "1.0 (P2_04 Cell 4)"
GPS_EPOCH = pd.Timestamp("1980-01-06")
_DOMES = re.compile(r"^\d{5}[MS]\d{3}$")


def open_text(path):
    raw = Path(path).read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    elif raw[:2] == b"\x1f\x9d":
        import dcb
        raw = dcb.unlzw(raw)
    return raw.decode("ascii", errors="replace")


def _f(s):
    s = s.strip()
    return float(s) if s else np.nan


def _epoch(s):
    v = [int(float(x)) for x in s[:36].split()[:6]]
    while len(v) < 6:
        v.append(0)
    t = pd.Timestamp(v[0], v[1], v[2]) + pd.Timedelta(hours=v[3], minutes=v[4], seconds=v[5])
    return float((t - GPS_EPOCH).total_seconds())


def _dcb_line(body, label):
    tok = body.split()
    if label.startswith("PRN"):
        m = re.match(r"^([GREC])\s*(\d{1,2})$", tok[0]) if tok else None
        if m is None and len(tok) >= 2 and re.match(r"^[GREC]$", tok[0]) and tok[1].isdigit():
            m = re.match(r"^([GREC])\s*(\d{1,2})$", tok[0] + tok[1])
            tok = [tok[0] + tok[1]] + tok[2:]
        if m is None or len(tok) < 3:
            return None
        return {"kind": "sat", "sys": m.group(1), "prn": f"{m.group(1)}{int(m.group(2)):02d}", "station": "",
                "domes": "", "bias_ns": _f(tok[1]), "rms_ns": _f(tok[2])}
    if len(tok) < 4:
        return None
    sys_ = tok[0] if re.match(r"^[GREC]$", tok[0]) else ""
    rest = tok[1:] if sys_ else tok
    nums, words = rest[-2:], rest[:-2]
    domes = next((w for w in words if _DOMES.match(w)), "")
    site = " ".join(w for w in words if w != domes)
    return {"kind": "station", "sys": sys_, "prn": "", "station": site, "domes": domes,
            "bias_ns": _f(nums[0]), "rms_ns": _f(nums[1])}


def read_ionex(path):
    lines = open_text(path).splitlines()
    hdr, comments, dcb_rows = {}, [], []
    i, n = 0, len(lines)
    in_aux = False
    while i < n:
        ln = lines[i]
        lab, body = ln[60:].strip(), ln[:60]
        i += 1
        if lab == "END OF HEADER":
            break
        if lab == "COMMENT":
            comments.append(body.rstrip())
        elif lab == "START OF AUX DATA":
            in_aux = True
            hdr.setdefault("aux", []).append(body.strip())
        elif lab == "END OF AUX DATA":
            in_aux = False
        elif in_aux and lab in ("PRN / BIAS / RMS", "STATION / BIAS / RMS"):
            r = _dcb_line(body, lab)
            if r:
                dcb_rows.append(r)
        elif lab:
            hdr.setdefault(lab, body.rstrip())
    g = lambda k: hdr.get(k, "")
    exp0 = int(float(g("EXPONENT").split()[0])) if g("EXPONENT").strip() else -1
    la1, la2, dla = (float(x) for x in g("LAT1 / LAT2 / DLAT").split()[:3])
    lo1, lo2, dlo = (float(x) for x in g("LON1 / LON2 / DLON").split()[:3])
    h1 = float(g("HGT1 / HGT2 / DHGT").split()[0]) if g("HGT1 / HGT2 / DHGT").strip() else np.nan
    rb = float(g("BASE RADIUS").split()[0]) if g("BASE RADIUS").strip() else 6371.0
    lat = la1 + dla * np.arange(int(round((la2 - la1) / dla)) + 1)
    lon = lo1 + dlo * np.arange(int(round((lo2 - lo1) / dlo)) + 1)
    nla, nlo = len(lat), len(lon)
    maps = {"TEC": {}, "RMS": {}}
    while i < n:
        lab = lines[i][60:].strip()
        m = re.match(r"START OF (TEC|RMS|HEIGHT) MAP", lab)
        i += 1
        if not m:
            continue
        kind, exp, t, grid = m.group(1), exp0, np.nan, np.full((nla, nlo), np.nan)
        row, vals = None, []
        while i < n:
            ln = lines[i]
            lab = ln[60:].strip()
            i += 1
            if lab.startswith("END OF"):
                break
            if lab == "EPOCH OF CURRENT MAP":
                t = _epoch(ln[:60])
            elif lab == "EXPONENT":
                exp = int(float(ln[:60].split()[0]))
            elif lab == "LAT/LON1/LON2/DLON/H":
                if row is not None:
                    grid[row, :len(vals[:nlo])] = vals[:nlo]
                b = ln[:60]
                la_ = _f(b[2:8])
                row = int(round((la_ - la1) / dla))
                vals = []
            elif row is not None:
                for k in range(0, len(ln.rstrip()), 5):
                    s = ln[k:k + 5].strip()
                    if s:
                        v = float(s)
                        vals.append(np.nan if v == 9999 else v * 10.0 ** exp)
        if row is not None and 0 <= row < nla:
            grid[row, :len(vals[:nlo])] = vals[:nlo]
        if kind in maps and np.isfinite(t):
            maps[kind][t] = grid
    tt = np.array(sorted(maps["TEC"]))
    tec = np.array([maps["TEC"][x] for x in tt]) if len(tt) else np.zeros((0, nla, nlo))
    rms = np.array([maps["RMS"].get(x, np.full((nla, nlo), np.nan)) for x in tt]) if len(tt) else tec.copy()
    dcbf = pd.DataFrame(dcb_rows, columns=["kind", "sys", "prn", "station", "domes", "bias_ns", "rms_ns"])
    return {"header": hdr, "comments": comments, "t": tt, "lat": lat, "lon": lon, "hgt": h1, "base_radius": rb,
            "tec": tec, "rms": rms, "dcb": dcbf, "mapping": g("MAPPING FUNCTION").strip(),
            "n_rms_maps": len(maps["RMS"]), "exponent": exp0, "path": str(path)}


def outside_lat(ix, lat):
    lat = np.asarray(lat, float)
    return (lat < ix["lat"].min()) | (lat > ix["lat"].max())


def grid_value(ix, field, k, lat, lon):
    """Bilinear interpolation of map k (index) at (lat, lon) in degrees. Latitude clamped to the grid;
    longitude wrapped (a global grid with lon2 - lon1 = 360 repeats its first column)."""
    G = ix[field][k]
    la, lo = ix["lat"], ix["lon"]
    lat = np.clip(np.asarray(lat, float), la.min(), la.max())
    lon = np.asarray(lon, float)
    dla, dlo = la[1] - la[0], lo[1] - lo[0]
    span = lo[-1] - lo[0]
    if np.isclose(abs(span), 360.0):
        lon = lo[0] + np.mod(lon - lo[0], 360.0)
    fi = np.clip((lat - la[0]) / dla, 0, len(la) - 1 - 1e-9)
    fj = np.clip((lon - lo[0]) / dlo, 0, len(lo) - 1 - 1e-9)
    i0, j0 = np.floor(fi).astype(int), np.floor(fj).astype(int)
    p, q = fi - i0, fj - j0
    return ((1 - p) * (1 - q) * G[i0, j0] + p * (1 - q) * G[i0 + 1, j0] + (1 - p) * q * G[i0, j0 + 1]
            + p * q * G[i0 + 1, j0 + 1])


def interp(ix, t, lat, lon, field="tec", rotate=True):
    """Value at GPS seconds t (outside the map times: NaN). rotate: IONEX rotated-map interpolation."""
    t = np.asarray(t, float)
    lat, lon = np.broadcast_to(np.asarray(lat, float), t.shape), np.broadcast_to(np.asarray(lon, float), t.shape)
    T = ix["t"]
    out = np.full(t.shape, np.nan)
    ok = (t >= T[0]) & (t <= T[-1])
    k = np.clip(np.searchsorted(T, t, side="right") - 1, 0, len(T) - 2)
    for kk in np.unique(k[ok]):
        m = ok & (k == kk)
        t0, t1 = T[kk], T[kk + 1]
        w = (t[m] - t0) / (t1 - t0)
        s0 = (t[m] - t0) * 360.0 / 86400.0 if rotate else 0.0
        s1 = (t[m] - t1) * 360.0 / 86400.0 if rotate else 0.0
        out[m] = (1 - w) * grid_value(ix, field, kk, lat[m], lon[m] + s0) + w * grid_value(ix, field, kk + 1, lat[m], lon[m] + s1)
    return out
