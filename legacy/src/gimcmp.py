"""gimcmp.py v1.0 (P3_02 Cell 1) - our daily products vs CODE global ionosphere maps (GIM), the whole year.

  index_gims(folder, year, prefer)      DOY -> IONEX file (long names COD0OPSFIN_YYYYDDD0000_01D_01H_GIM.INX[.gz|.Z],
                                        short names codgDDD0.YYi[.Z|.gz], case-insensitive, sub-folders searched)
  rec_xyz(path)                         APPROX POSITION XYZ of a RINEX observation file (.gz / plain)
  geodetic(x, y, z)                     WGS84 latitude / longitude (deg)
  zenith(ix, t, lat, lon)               GIM VTEC and GIM RMS above the station (rotated-map interpolation)
  span_mask(vq, sd_col, factor)         5-min epochs where the M3 surface is supported by data (sd <= factor x median)
  veq_offsets(vq, gz, cols, mask)       per VEq series: mean / RMS / sd of (VEq - GIM), correlation
  bias_route(tec, ix, el_mask, clip)    GIM-implied satellite biases b_GIM = clipped mean of (levelled - GIM slant)
                                        over the rays used by M3 (MSLM geometry columns of the tec file)
  station_dcb(ix, site)                 the site's receiver DCB in the GIM's AUX block (ns, per system)
  level_dev(B, col, min_days)           per-satellite yearly median removed -> daily system means (as yearqc.bias_stability)
  line_fit(x, y)                        OLS + Theil-Sen slope, Pearson / Spearman r, residual sd
  detrend(s, days)                      minus a centred running median (day-to-day part)

Sign conventions: offsets are ours - GIM (vertical TECU for VEq, slant TECU for biases). A larger common bias
level means a lower sTEC/VTEC, so if the daily level wanders by estimation noise, (VEq - GIM) and the common bias
level are ANTI-correlated with slope ~ -(mean mapping factor of the rays).
"""
import gzip
import re
from pathlib import Path

import numpy as np
import pandas as pd

import ionex

__version__ = "1.0 (P3_02 Cell 1)"
_LONG = re.compile(r"^(?P<ac>[A-Z0-9]{3})0(?P<camp>[A-Z]{3})(?P<typ>[A-Z]{3})_(?P<y>\d{4})(?P<d>\d{3})0000_01D_"
                   r"(?P<smp>\d\d[HM])_GIM\.INX(\.GZ|\.Z)?$", re.I)
_SHORT = re.compile(r"^(?P<ac>[a-z]{3})[a-z](?P<d>\d{3})0\.(?P<yy>\d{2})i(\.z|\.gz)?$", re.I)


def index_gims(folder, year, prefer=("COD", "IGS", "ESA", "JPL", "UPC", "EMR")):
    """-> DataFrame doy, path, centre, name_kind, n_candidates (one row per DOY; preferred centre, then FIN, then
    long name). Unknown names are ignored."""
    folder = Path(folder)
    if not folder.exists():
        return pd.DataFrame(columns=["doy", "path", "centre", "name_kind", "n_candidates"])
    rows = []
    for p in folder.rglob("*"):
        if not p.is_file():
            continue
        m = _LONG.match(p.name)
        if m and int(m.group("y")) == year:
            rows.append({"doy": int(m.group("d")), "path": str(p), "centre": m.group("ac").upper(), "name_kind": "long",
                         "fin": m.group("typ").upper() == "FIN"})
            continue
        m = _SHORT.match(p.name)
        if m and int(m.group("yy")) == year % 100:
            rows.append({"doy": int(m.group("d")), "path": str(p), "centre": m.group("ac").upper(), "name_kind": "short",
                         "fin": m.group("ac").lower().endswith(("cod", "igs"))})
    if not rows:
        return pd.DataFrame(columns=["doy", "path", "centre", "name_kind", "n_candidates"])
    R = pd.DataFrame(rows)
    rank = {c: i for i, c in enumerate(prefer)}
    R["r_c"] = R.centre.map(lambda c: rank.get(c, len(prefer)))
    R["r_f"] = (~R.fin).astype(int)
    R["r_n"] = (R.name_kind != "long").astype(int)
    R["n_candidates"] = R.groupby("doy").path.transform("size")
    R = R.sort_values(["doy", "r_c", "r_f", "r_n", "path"]).drop_duplicates("doy")
    return R[["doy", "path", "centre", "name_kind", "n_candidates"]].reset_index(drop=True)


def rec_xyz(path):
    raw = Path(path).read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    for ln in raw.decode("ascii", errors="replace").splitlines()[:200]:
        if ln[60:].strip() == "APPROX POSITION XYZ":
            return tuple(float(ln[14 * k:14 * k + 14]) for k in range(3))
        if "END OF HEADER" in ln:
            break
    raise ValueError(f"APPROX POSITION XYZ not found in {path}")


def geodetic(x, y, z):
    a, e2 = 6378137.0, 6.69437999014e-3
    lon = np.arctan2(y, x)
    p = np.hypot(x, y)
    lat = np.arctan2(z, p * (1 - e2))
    for _ in range(6):
        n = a / np.sqrt(1 - e2 * np.sin(lat) ** 2)
        h = p / np.cos(lat) - n
        lat = np.arctan2(z, p * (1 - e2 * n / (n + h)))
    return float(np.degrees(lat)), float(np.degrees(lon))


def robust_sigma(x):
    x = np.asarray(pd.to_numeric(pd.Series(x), errors="coerce").dropna(), float)
    return 1.4826 * float(np.median(np.abs(x - np.median(x)))) if len(x) else np.nan


def cmean(v, clip=5.0):
    """mean with iterated clip x robust-sigma clipping; -> (mean, n kept, robust sd)."""
    v = np.asarray(v, float)
    ok = np.isfinite(v)
    for _ in range(3):
        if ok.sum() < 10:
            break
        s, c = robust_sigma(v[ok]), np.median(v[ok])
        if not np.isfinite(s) or s == 0:
            break
        ok = np.isfinite(v) & (np.abs(v - c) <= clip * s)
    return (float(np.mean(v[ok])) if ok.any() else np.nan), int(ok.sum()), robust_sigma(v[ok]) if ok.any() else np.nan


def zenith(ix, t, lat, lon):
    return ionex.interp(ix, t, lat, lon), ionex.interp(ix, t, lat, lon, field="rms")


def span_mask(vq, sd_col="sd_M3_mslm", factor=3.0):
    sd = vq[sd_col].to_numpy(float) if sd_col in vq else np.full(len(vq), np.nan)
    ok = np.isfinite(sd)
    if not ok.any():
        return np.zeros(len(vq), bool)
    return ok & (sd <= factor * np.nanmedian(sd))


def veq_offsets(vq, gz, cols, mask):
    out = {}
    for c in cols:
        if c not in vq:
            continue
        v = vq[c].to_numpy(float)
        q = mask & np.isfinite(v) & np.isfinite(gz)
        d = v[q] - gz[q]
        out[c] = {"n": int(q.sum()), "mean": float(d.mean()) if len(d) else np.nan,
                  "rms": float(np.sqrt(np.mean(d ** 2))) if len(d) else np.nan,
                  "sd": float(d.std()) if len(d) > 1 else np.nan,
                  "corr": float(np.corrcoef(v[q], gz[q])[0, 1]) if len(d) > 3 and np.std(v[q]) > 0 else np.nan}
    return out


def bias_route(tec, ix, el_mask=10.0, clip=5.0, used_only=True):
    """tec: daily tec file (sv, t, el, levelled, used, lat_ipp_mslm, lon_ipp_mslm, m_mslm). GIM slant prediction
    S = GIM(IPP 506.7 km, t) / m_MSLM; b_GIM(sat) = clipped mean of levelled - S. -> (per-sat table, info dict)."""
    q = tec[(tec.el >= el_mask) & tec.levelled.notna() & tec.lat_ipp_mslm.notna() & tec.m_mslm.notna()]
    if used_only and "used" in q:
        q = q[q.used.astype(str).str.lower().isin(["true", "1", "1.0"])]
    if not len(q):
        return pd.DataFrame(columns=["sv", "b_GIM", "n", "sd_within"]), {"n_rays": 0}
    t, m = q.t.to_numpy(float), q.m_mslm.to_numpy(float)
    vg = ionex.interp(ix, t, q.lat_ipp_mslm.to_numpy(float), q.lon_ipp_mslm.to_numpy(float))
    d = q.levelled.to_numpy(float) - vg / m
    rows = []
    for sv, idx in pd.Series(np.arange(len(q))).groupby(q.sv.to_numpy()):
        b, n, s = cmean(d[idx.to_numpy()], clip)
        rows.append({"sv": sv, "b_GIM": b, "n": n, "sd_within": s})
    info = {"n_rays": int(len(q)), "m_mean": float(np.mean(m)), "gim_ipp_median": float(np.nanmedian(vg)),
            "rays_no_gim_pct": 100 * float(np.mean(~np.isfinite(vg)))}
    return pd.DataFrame(rows), info


def station_dcb(ix, site):
    st = ix["dcb"]
    st = st[(st.kind == "station") & st.station.str.upper().str.startswith(site.upper())]
    return {s: float(g.bias_ns.iloc[0]) for s, g in st.groupby("sys")}


def level_dev(B, col, min_days=60):
    """B: long table doy, sv, col. -> per-sat table, per-day system means of (value - sat yearly median)."""
    B = B[["doy", "sv", col]].dropna()
    g = B.groupby("sv")[col]
    S = pd.DataFrame({"days": g.size(), "median": g.median(), "robust_sd": g.apply(robust_sigma)}).reset_index()
    keep = set(S.sv[S.days >= min_days])
    D = B[B.sv.isin(keep)].merge(S[["sv", "median"]], on="sv")
    D["dev"] = D[col] - D["median"]
    D["sys"] = D.sv.str[0]
    P = D.pivot_table(index="doy", columns="sys", values="dev", aggfunc="mean").reindex(columns=["G", "R"])
    n = D.pivot_table(index="doy", columns="sys", values="dev", aggfunc="size").reindex(columns=["G", "R"]).fillna(0)
    P.columns = ["dev_G", "dev_R"]
    P["n_G"], P["n_R"] = n["G"].to_numpy(), n["R"].to_numpy()
    w = P[["n_G", "n_R"]].to_numpy(float)
    v = P[["dev_G", "dev_R"]].to_numpy(float)
    w = np.where(np.isfinite(v), w, 0.0)
    P["dev_all"] = np.where(w.sum(1) > 0, np.nansum(v * w, 1) / np.maximum(w.sum(1), 1e-9), np.nan)
    return S, P.reset_index()


def theil_sen(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    i, j = np.triu_indices(len(x), 1)
    dx = x[j] - x[i]
    ok = dx != 0
    if not ok.any():
        return np.nan, np.nan
    s = float(np.median((y[j] - y[i])[ok] / dx[ok]))
    return s, float(np.median(y - s * x))


def line_fit(x, y):
    x, y = pd.Series(np.asarray(x, float)), pd.Series(np.asarray(y, float))
    ok = x.notna() & y.notna()
    x, y = x[ok].to_numpy(), y[ok].to_numpy()
    n = len(x)
    if n < 5 or np.std(x) == 0:
        return {"n": n, "r": np.nan, "spearman": np.nan, "slope_ols": np.nan, "icpt_ols": np.nan, "slope_ts": np.nan,
                "icpt_ts": np.nan, "sd_y": float(np.std(y)) if n else np.nan, "sd_resid": np.nan, "r2": np.nan}
    b, a = np.polyfit(x, y, 1)
    st, at = theil_sen(x, y)
    r = float(np.corrcoef(x, y)[0, 1])
    return {"n": n, "r": r, "spearman": float(pd.Series(x).rank().corr(pd.Series(y).rank())), "slope_ols": float(b),
            "icpt_ols": float(a), "slope_ts": st, "icpt_ts": at, "sd_y": float(np.std(y)),
            "sd_resid": float(np.std(y - (a + b * x))), "r2": r * r}


def detrend(s, days=31):
    s = pd.Series(np.asarray(s, float))
    return (s - s.rolling(days, center=True, min_periods=max(3, days // 3)).median()).to_numpy()
