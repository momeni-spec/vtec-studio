"""final_export.py v1.0 (P3_03 Cell 1) - the FINAL COTE VTEC product: one pair of files per day + yearly tables.

User decisions (2026-11-21): main geometry CODE MSLM; products M4 (main, absolute level tied to a running 31-day
bias window) and M3 (day-independent); PyTECGg 350 km (p350) and the M0 baseline carried as extra columns;
VEq total uncertainty sigma_tot = sqrt(sigma_formal^2 + L^2) with L = day-to-day level scatter against the CODE GIM
(measured here, ~1.3 TECU for M4 MSLM); the systematic offset from the GIM is reported, not added to sigma; CSV.gz.

The module only READS earlier outputs (P3_01 days, P3_02 m4 days, P3_01 flags, P3_02 GIM zenith) - no fitting.

  t_day0(year, doy)                     GPS seconds at 00:00 GPST of the day
  gpst_iso(t)                           GPS seconds -> 'YYYY-MM-DDTHH:MM:SS' (GPS time scale, no leap seconds)
  read_veq_day(d301, dm4, year, doy)    P3_01 veq + M4 veq of one day merged on t (M4 columns NaN if absent)
  daily_offsets(V, Z, series, mask_col, factor)
                                        daily mean (VEq - GIM) per series on the epochs inside the data span
  level_terms(DO, series, gim_ok, days) per series: mean offset (systematic), sd, robust sd, day-to-day robust sd
                                        (= the level term L of sigma_tot)
  build_day(doy, ...)                   -> (vtec table, veq table, summary dict) of one day, columns in COLS order
  columns(kind, groups)                 the column dictionary (name, unit, meaning) for the enabled column groups
  readme_text(...)                      README of the product (generated from the same column dictionary)
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

__version__ = "1.0 (P3_03 Cell 1)"
GPS0 = pd.Timestamp("1980-01-06")
GPS_UTC_2024 = 18                                    # s, GPST - UTC throughout 2024

# ------------------------------------------------------------------ column dictionary (single source for files + README)
# (name, unit, meaning, group)  group: base = always; p350 / M0 = optional column groups
VTEC_COLS = [
    ("time_gpst", "ISO", "epoch, GPS time scale (UTC = GPST - 18 s in 2024)", "base"),
    ("t_gps", "s", "epoch, GPS seconds since 1980-01-06 00:00 GPST", "base"),
    ("sv", "-", "satellite (G = GPS, R = GLONASS)", "base"),
    ("arc", "-", "arc number of the satellite in the day (detector A, P2_03)", "base"),
    ("el", "deg", "elevation of the satellite at COTE", "base"),
    ("az", "deg", "azimuth of the satellite at COTE", "base"),
    ("in_fit", "0/1", "1 = elevation >= the calibration mask (row offered to the M3/M4 fit)", "base"),
    ("lat_ipp_mslm", "deg", "IPP geodetic latitude, CODE MSLM shell (506.7 km)", "base"),
    ("lon_ipp_mslm", "deg", "IPP longitude, CODE MSLM shell", "base"),
    ("mf_mslm", "-", "slant-to-vertical factor, MSLM (vtec = stec x mf)", "base"),
    ("stec_M4_mslm", "TECU", "M4 calibrated slant TEC (levelled carrier TEC minus the M4 arc offset), MSLM fit", "base"),
    ("vtec_M4_mslm", "TECU", "M4 vertical TEC at the IPP, MSLM  [MAIN PRODUCT]", "base"),
    ("used_M4", "0/1", "1 = row kept by the M4 MSLM fit (not an outlier)", "base"),
    ("stec_M3_mslm", "TECU", "M3 calibrated slant TEC (day-independent biases), MSLM fit", "base"),
    ("vtec_M3_mslm", "TECU", "M3 vertical TEC at the IPP, MSLM", "base"),
    ("used_M3", "0/1", "1 = row kept by the M3 MSLM fit", "base"),
    ("lat_ipp_p350", "deg", "IPP latitude, PyTECGg thin shell 350 km", "p350"),
    ("lon_ipp_p350", "deg", "IPP longitude, PyTECGg thin shell 350 km", "p350"),
    ("mf_p350", "-", "slant-to-vertical factor, 350 km shell", "p350"),
    ("stec_M4_p350", "TECU", "M4 calibrated slant TEC, 350 km fit", "p350"),
    ("vtec_M4_p350", "TECU", "M4 vertical TEC, 350 km", "p350"),
    ("stec_M3_p350", "TECU", "M3 calibrated slant TEC, 350 km fit", "p350"),
    ("vtec_M3_p350", "TECU", "M3 vertical TEC, 350 km", "p350"),
    ("stec_M0", "TECU", "M0 baseline slant TEC: PyTECGg calculate_tec defaults (one bias per arc, 350 km)", "M0"),
    ("vtec_M0", "TECU", "M0 baseline vertical TEC (350 km shell)", "M0"),
]
VEQ_COLS = [
    ("time_gpst", "ISO", "epoch (5-min grid), GPS time scale", "base"),
    ("t_gps", "s", "epoch, GPS seconds since 1980-01-06", "base"),
    ("in_span", "0/1", "1 = epoch supported by data (sd_M3_mslm <= 3 x the day's median; rule of all validation "
                       "statistics); 0 = extrapolated surface, do not use", "base"),
    ("n_obs", "-", "M4-used epoch-satellite rows within +-150 s of the epoch", "base"),
    ("veq_M4_mslm", "TECU", "M4 vertical equivalent TEC above COTE, MSLM  [MAIN PRODUCT]", "base"),
    ("sd_M4_mslm", "TECU", "formal 1-sigma of veq_M4_mslm (fit covariance)", "base"),
    ("sdtot_M4_mslm", "TECU", "total 1-sigma = sqrt(sd^2 + L^2), L = level term of M4 MSLM (level_terms file)", "base"),
    ("veq_M3_mslm", "TECU", "M3 vertical equivalent TEC, MSLM", "base"),
    ("sd_M3_mslm", "TECU", "formal 1-sigma of veq_M3_mslm", "base"),
    ("sdtot_M3_mslm", "TECU", "total 1-sigma of veq_M3_mslm (its own level term)", "base"),
    ("veq_M4_p350", "TECU", "M4 VEq, 350 km", "p350"),
    ("sd_M4_p350", "TECU", "formal 1-sigma, M4 350 km", "p350"),
    ("sdtot_M4_p350", "TECU", "total 1-sigma, M4 350 km", "p350"),
    ("veq_M3_p350", "TECU", "M3 VEq, 350 km", "p350"),
    ("sd_M3_p350", "TECU", "formal 1-sigma, M3 350 km", "p350"),
    ("sdtot_M3_p350", "TECU", "total 1-sigma, M3 350 km", "p350"),
    ("veq_M0_mslm", "TECU", "M0 model re-solved by our code in MSLM (equal weights), no uncertainty", "M0"),
    ("veq_M0_pyt", "TECU", "PyTECGg calculate_tec batch value at the epoch (30-min batches, 350 km), no uncertainty", "M0"),
    ("gim", "TECU", "CODE final GIM VTEC above COTE (rotated-map interpolation, P3_02 Cell 1)", "base"),
    ("gim_rms", "TECU", "CODE GIM RMS map above COTE", "base"),
    ("qc_day", "-", "P3_01 day flags (empty = not flagged); same on every row of the day", "base"),
]
TEC301 = ("sv", "t", "arc", "el", "az", "used", "lat_ipp_mslm", "lon_ipp_mslm", "m_mslm", "lat_ipp_p350", "lon_ipp_p350",
          "m_p350", "stec_M3_mslm", "vtec_M3_mslm", "stec_M3_p350", "vtec_M3_p350", "stec_M0", "vtec_M0")
TEC_M4 = ("sv", "t", "used_M4", "stec_M4_mslm", "vtec_M4_mslm", "stec_M4_p350", "vtec_M4_p350")
VEQ_M4 = ("t", "veq_M4_mslm", "sd_M4_mslm", "veq_M4_p350", "sd_M4_p350")
DECIMALS = {"el": 3, "az": 3, "lat_ipp_mslm": 4, "lon_ipp_mslm": 4, "lat_ipp_p350": 4, "lon_ipp_p350": 4,
            "mf_mslm": 5, "mf_p350": 5}                # all other floats: 3 decimals (0.001 TECU)


def columns(kind, groups):
    src = VTEC_COLS if kind == "vtec" else VEQ_COLS
    return [c for c in src if c[3] == "base" or c[3] in groups]


def t_day0(year, doy):
    return int(round((pd.Timestamp(f"{year}-01-01") + pd.Timedelta(days=doy - 1) - GPS0).total_seconds()))


def gpst_iso(t):
    return (GPS0 + pd.to_timedelta(np.asarray(t, float).round(), unit="s")).strftime("%Y-%m-%dT%H:%M:%S")


def _bool01(s):
    s = pd.Series(s)
    if s.dtype == bool:
        return s.astype(np.int8)
    return s.astype(str).str.strip().str.lower().isin(["true", "1", "1.0"]).astype(np.int8)


def read_veq_day(d301, dm4, year, doy):
    v3 = pd.read_csv(Path(d301) / f"veq_{year}{doy:03d}.csv")
    f4 = Path(dm4) / f"veq_m4_{year}{doy:03d}.csv"
    if f4.exists():
        v4 = pd.read_csv(f4, usecols=lambda c: c in VEQ_M4)
        v3 = v3.merge(v4, on="t", how="left")
    for c in VEQ_M4[1:]:
        if c not in v3:
            v3[c] = np.nan
    return v3


def daily_offsets(V, Z, series, span_fn, factor=3.0):
    """V: long VEq table (doy, t, series..., sd_M3_mslm); Z: GIM zenith (doy, t, gim, gim_rms). Epochs: span_fn(day
    table, 'sd_M3_mslm', factor) & GIM finite (as P3_02 Cell 2). -> one row per day: off_<series>, gim, gim_rms, n."""
    G = V.merge(Z[["doy", "t", "gim", "gim_rms"]], on=["doy", "t"], how="inner")
    rows = []
    for d, g in G.groupby("doy"):
        mk = span_fn(g, "sd_M3_mslm", factor) & np.isfinite(g.gim.to_numpy(float))
        r = {"doy": int(d), "n_span_gim": int(mk.sum()), "gim_mean": float(g.gim[mk].mean()) if mk.any() else np.nan,
             "gim_rms_mean": float(g.gim_rms[mk].mean()) if mk.any() else np.nan}
        for c in series:
            x = g[c].to_numpy(float)[mk] - g.gim.to_numpy(float)[mk] if c in g else np.array([])
            r[f"off_{c}"] = float(np.nanmean(x)) if np.isfinite(x).any() else np.nan
        rows.append(r)
    return pd.DataFrame(rows)


def level_terms(DO, series, gim_ok, detrend_fn, rsig_fn, days=31):
    """DO: daily offsets (all days, sorted by doy); gim_ok: bool per row. Day-to-day = minus a centred running median
    over ALL days (as P3_02 Cell 2), statistics over gim_ok days only."""
    DO = DO.sort_values("doy").reset_index(drop=True)
    ok = np.asarray(gim_ok, bool)
    rows = []
    for c in series:
        x = DO[f"off_{c}"]
        dt = detrend_fn(x, days)
        xs = x[ok]
        rows.append({"series": c, "days": int(xs.notna().sum()), "mean_offset": float(xs.mean()),
                     "sd": float(xs.std()), "robust_sd": rsig_fn(xs),
                     "robust_sd_day_to_day": rsig_fn(pd.Series(dt)[ok]),
                     "p05": float(xs.quantile(.05)), "p95": float(xs.quantile(.95))})
    return pd.DataFrame(rows)


def build_day(doy, year, d301, dm4, zen_day, opt, L, qc="", span_fn=None):
    """-> (vtec DataFrame, veq DataFrame, summary dict). L: {series: level term (TECU)}. opt keys: el_min_export,
    el_mask, groups, span_sd_factor."""
    groups = set(opt["groups"])
    T0 = t_day0(year, doy)
    tec = pd.read_csv(Path(d301) / f"tec_{year}{doy:03d}.csv.gz", usecols=lambda c: c in TEC301)
    f4 = Path(dm4) / f"tec_m4_{year}{doy:03d}.csv.gz"
    have4 = f4.exists()
    if have4:
        t4 = pd.read_csv(f4, usecols=lambda c: c in TEC_M4)
        n_dup = int(t4.duplicated(["sv", "t"]).sum())
        if n_dup:
            raise ValueError(f"{f4.name}: {n_dup} duplicated (sv, t) rows")
        chk = t4[["sv", "t"]].merge(tec[["sv", "t"]], on=["sv", "t"], how="left", indicator=True)
        n_m4_unmatched = int((chk["_merge"] == "left_only").sum())       # M4 rows without a P3_01 row (must be 0)
        tec = tec.merge(t4, on=["sv", "t"], how="left", validate="one_to_one")
    else:
        n_m4_unmatched = 0
    for c in TEC_M4[2:]:
        if c not in tec:
            tec[c] = np.nan
    tec["used_M4"] = _bool01(tec["used_M4"]) if have4 else np.int8(0)
    tec["used_M3"] = _bool01(tec.pop("used"))
    n_all = len(tec)
    tec = tec[tec.el >= opt["el_min_export"]]
    n_below = n_all - len(tec)
    has_v = tec[["vtec_M4_mslm", "vtec_M3_mslm"]].notna().any(axis=1)
    n_novalue = int((~has_v).sum())
    tec = tec[has_v].sort_values(["t", "sv"]).reset_index(drop=True)
    tec["in_fit"] = (tec.el >= opt["el_mask"]).astype(np.int8)
    tec["time_gpst"] = gpst_iso(tec.t)
    tec = tec.rename(columns={"t": "t_gps", "m_mslm": "mf_mslm", "m_p350": "mf_p350"})
    VT = tec[[c[0] for c in columns("vtec", groups)]]
    # VEq
    v = read_veq_day(d301, dm4, year, doy)
    span = span_fn(v, "sd_M3_mslm", opt["span_sd_factor"])
    used = tec.loc[tec.used_M4 == 1, "t_gps"] if have4 else tec.loc[tec.used_M3 == 1, "t_gps"]
    k = np.clip(np.floor((used.to_numpy(float) - T0 + 150.0) / 300.0).astype(int), 0, len(v) - 1)
    kv = np.clip(np.round((v.t.to_numpy(float) - T0) / 300.0).astype(int), 0, len(v) - 1)
    v["n_obs"] = np.bincount(k, minlength=len(v))[kv] if len(k) else 0
    v["in_span"] = span.astype(np.int8)
    for p in ("M4", "M3"):
        for g in ("mslm", "p350"):
            s = f"veq_{p}_{g}"
            v[f"sdtot_{p}_{g}"] = np.sqrt(v[f"sd_{p}_{g}"].to_numpy(float) ** 2 + L.get(s, np.nan) ** 2)
    if zen_day is not None and len(zen_day):
        v = v.merge(zen_day[["t", "gim", "gim_rms"]], on="t", how="left")
    else:
        v["gim"], v["gim_rms"] = np.nan, np.nan
    v["qc_day"] = qc
    v["time_gpst"] = gpst_iso(v.t)
    v = v.rename(columns={"t": "t_gps"})
    VQ = v[[c[0] for c in columns("veq", groups)]]
    # summary
    sp = VQ.in_span == 1
    m4 = VQ.loc[sp, "veq_M4_mslm"]
    st_ = lambda x, f: float(getattr(x.dropna(), f)()) if x.notna().any() else np.nan     # no all-NaN warnings
    S = {"have_M4": bool(have4), "rows_tec_file": n_all, "rows_exported": len(VT), "rows_below_el": int(n_below),
         "rows_without_value": n_novalue, "m4_rows_unmatched": n_m4_unmatched,
         "n_sats_G": int(VT.sv[VT.sv.str[0] == "G"].nunique()), "n_sats_R": int(VT.sv[VT.sv.str[0] == "R"].nunique()),
         "used_M4_pct": 100 * float(VT.used_M4.mean()) if len(VT) else np.nan,
         "span_h": float(sp.sum() * 300 / 3600),
         "veq_M4_mean": st_(m4, "mean"), "veq_M4_min": st_(m4, "min"), "veq_M4_max": st_(m4, "max"),
         "sd_M4_median": st_(VQ.loc[sp, "sd_M4_mslm"], "median"),
         "sdtot_M4_median": st_(VQ.loc[sp, "sdtot_M4_mslm"], "median"),
         "veq_M3_mean": st_(VQ.loc[sp, "veq_M3_mslm"], "mean"), "sd_M3_median": st_(VQ.loc[sp, "sd_M3_mslm"], "median"),
         "vtec_M4_neg_pct": 100 * float((VT.vtec_M4_mslm[VT.in_fit == 1] < 0).mean()) if (VT.in_fit == 1).any() else np.nan,
         "vtec_check_max": float(np.nanmax(np.abs(VT.stec_M4_mslm * VT.mf_mslm - VT.vtec_M4_mslm))) if have4 and len(VT) else np.nan}
    return VT, VQ, S


def write_csv(df, path, gz):
    out = df.copy()
    for c in out.columns:
        if out[c].dtype.kind == "f":
            out[c] = out[c].round(DECIMALS.get(c, 3))
    tmp = Path(str(path) + ".part")
    out.to_csv(tmp, index=False, compression=({"method": "gzip", "compresslevel": 6, "mtime": 0} if gz else None))
    tmp.replace(path)


def readme_text(meta, groups, LT, opt):
    """meta: dict station/date/versions/... ; LT: level-term table actually used."""
    L = []
    w = L.append
    w(f"COTE {meta['year']} - FINAL GNSS VTEC PRODUCT (single station)  -  generated {meta['created']}")
    w("=" * 110)
    w(f"Station: COTE  receiver position (RINEX header) lat {meta['lat']:.4f} deg, lon {meta['lon']:.4f} deg, "
      f"XYZ {meta['xyz']}")
    w(f"Data: GPS (L1/L2, C1/P2) + GLONASS (L1/L2, P1/P2) 30-s RINEX, {meta['year']} DOY 1-366. Software: own chain on "
      f"PyTECGg 1.5.0 ({meta['versions']}).")
    w("")
    w("PRODUCTS")
    w("  M4 (MAIN)  calibrated with the frozen M3 estimator (Earth-fixed cubic spline surface, 60-min knots, mu = 1,")
    w("             one bias per satellite + arc levelling errors, outlier rule) PLUS a Gaussian prior on every satellite")
    w("             bias: the clipped mean of that satellite's daily M3 biases over DOY-15...DOY+15 (P3_01 flagged days")
    w("             excluded from the window). Fixes the absolute level, which a single station determines only weakly.")
    w("  M3         the same estimator, each day independent (no prior). Kept as the day-independent product; its daily")
    w("             absolute level scatters by ~2.6 slant TECU (P3_02 Cell 1).")
    if "M0" in groups:
        w("  M0         baseline = PyTECGg calculate_tec as a user would call it (350 km, 30-min batches, one bias per arc).")
    g = meta.get("geometries", {}).get("mslm", {"R_km": 6371.0, "H_km": 506.7, "alpha": 0.9782})
    w(f"  Geometry   MSLM = CODE modified single-layer mapping (R {g.get('R_km')} km, H {g.get('H_km')} km, alpha "
      f"{g.get('alpha')}) = main;")
    if "p350" in groups:
        w("             p350 = PyTECGg thin shell 350 km (columns *_p350). Each geometry has its own fit (own biases).")
    w("")
    w("FILES  (folder FINAL)")
    w(f"  COTE_{meta['year']}DDD_vtec.csv.gz   one row per satellite and 30-s levelled epoch with elevation >= "
      f"{opt['el_min_export']} deg and a value")
    w(f"             (rows below the {opt['el_mask']} deg calibration mask have in_fit = 0: calibrated with the day's")
    w("             biases but not part of the fit; kept for ROT/ROTI-type use - avoid them for VTEC maps)")
    w(f"  COTE_{meta['year']}DDD_veq.csv       5-min vertical equivalent TEC above COTE (288 rows)")
    w(f"  COTE_{meta['year']}_daily_summary.csv  one row per day (flags, means, offsets from the GIM, M4 window info)")
    w(f"  COTE_{meta['year']}_level_terms.csv   the level terms L used in sdtot_* and the offsets from the GIM")
    w(f"  export_status_{meta['year']}.csv      restart bookkeeping")
    w("  Times are GPS time (GPST); UTC = GPST - 18 s in 2024. 1 TECU = 1e16 electrons / m^2. Missing values are empty.")
    w("")
    w("UNCERTAINTY OF THE VEq")
    w("  sd_*     formal 1-sigma from the fit covariance (data noise + arc levelling errors as modelled).")
    w("  sdtot_*  = sqrt(sd^2 + L^2). L = robust day-to-day scatter of the daily mean (VEq - CODE GIM) at COTE")
    w(f"           (daily offsets minus a {opt['detrend_days']}-day running median; GIM days "
      f"{_runs(opt['gim_exclude'])} excluded because the")
    w("           GIM is poorly constrained near COTE then). L contains the GIM's own daily noise (~1.1-1.5 TECU), so it")
    w("           is conservative for the level of our product.")
    w("  NOT included: the systematic mean offset from the GIM (below), roughly proportional to TEC (~ -7...-10 % at")
    w("           high TEC; most likely a mapping/effective-height scale difference to CODE). It is inside the GIM's")
    w("           own RMS (2-4.7 TECU) and is documented, not corrected.")
    w(f"  Level terms used (TECU; {LT.source.iloc[0].split(' (M0')[0] if len(LT) else '-'}):")
    for r in LT.itertuples():
        nt = "   (M0 has no formal sigma: no sdtot column; L shown for comparison)" if "M0" in r.series else ""
        w(f"    {r.series:<14} L = {r.L_used:5.2f}   mean (VEq - GIM) {r.mean_offset:+6.2f}   days {r.days}{nt}")
    w("  Epoch-satellite VTEC (vtec file): no per-row sigma; its level carries the same L, plus the arc levelling")
    w("           error (typically 0.3-1 TECU slant, larger for short / low arcs).")
    w("")
    w("QUALITY FLAGS AND USE")
    w("  qc_day (veq file) and qc_flags (summary): P3_01 day flags (GmR = GPS-alone vs GLONASS-alone level > 5 TECU,")
    w("  cuts = many cycle-slip cuts / L2 loss, sigma_v = high post-fit noise, nav = missing broadcast records,")
    w("  activity = known storm). Flagged days were processed with the same frozen configuration (user decision).")
    w("  Use VEq only where in_span = 1. Storm days: the smooth spline surface under-resolves fast structure.")
    w("")
    for kind, title in (("vtec", "COLUMNS - COTE_YYYYDDD_vtec.csv.gz"), ("veq", "COLUMNS - COTE_YYYYDDD_veq.csv")):
        w(title)
        for n, u, d, g in columns(kind, groups):
            w(f"  {n:<15} {u:<5} {d}")
        w("")
    w("PROVENANCE")
    for k, v in meta.get("provenance", {}).items():
        w(f"  {k}: {v}")
    w(f"  options: {json.dumps(meta.get('options', {}), default=str)}")
    return "\n".join(L) + "\n"


def _runs(dd):
    dd = sorted(set(int(x) for x in dd))
    if not dd:
        return "none"
    out, a, b = [], dd[0], dd[0]
    for x in dd[1:]:
        if x == b + 1:
            b = x
        else:
            out.append(f"{a}" if a == b else f"{a}-{b}")
            a = b = x
    out.append(f"{a}" if a == b else f"{a}-{b}")
    return ", ".join(out)
