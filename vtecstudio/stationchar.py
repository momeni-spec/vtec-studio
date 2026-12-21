"""Layer 2 part L2.5 - receiver characterisation of the station (decodes every value of the observation files).

Per day (cached in <station>/char/<doy>.json):
  * SNR (S1, S2) per system and 5-deg elevation bin: sum, sum of squares, count
  * code multipath MP1, MP2 (teqc definition, gnss_comb.multipath) after removing the mean of each continuous arc:
    sum of squares and count per system and elevation bin
  * per satellite: mean S1 / S2 above 30 deg; RMS MP1 / MP2 above 30 deg; the 5-min noise of the phase TEC and of the
    code TEC (std of the 10 samples of each 5-min window after removing a straight line, mean over the windows above
    the 10-deg mask)                                                 -> the 'yearly SNR and 5-min noise per satellite'
  * Melbourne-Wubbena noise against C/N0: histogram of |30-s MW difference| per system and S1 bin (the bins of the
    slip detector's frozen noise model) -> robust sigma = 1.4826 median|dMW| / sqrt(2)  -> the station's noise model

L2.6 (same pass, when a GIM of the day is found): receiver DCB of the station
  * from the GIM's AUX block (the station's P1-P2 per system, when the centre estimated it)
  * our own: phase-levelled code GF (arc level = median of code GF - phase GF above 10 deg) minus the GIM slant
    TEC (CODE single layer 506.7 km, MSLM alpha 0.9782, rotated-map interpolation) minus the satellite part
    (P1-P2 from the same GIM's AUX block, GPS P1-C1 from the layer-1 daily OSB or monthly table, else 0) gives the
    receiver part; rows above 30 deg, 5-sigma clipped mean per system -> ns. GPS: the receiver's C1-P2 bias (= P1-P2
    + receiver P1-C1, unknown, usually < 1-2 ns); GLONASS: P1-P2 plus each channel's inter-frequency bias (the
    per-satellite medians show it).

Continuous arc: see arc_breaks (gap, loss of lock, |dMW| > 3 WL cycles, |second difference of phase TEC| > 1 TECU).
Elevations from the layer-1 orbits (5-min grid, interpolated).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

CODE = 7
H_SL = 506.7e3                   # CODE single-layer height (m)
ALPHA_MSLM = 0.9782
R_E = 6371e3
DCB_EL = 30.0
EL_EDGES = np.arange(0, 95, 5.0)
HI_EL = 30.0
MASK = 10.0
MIN_ARC = 20                     # epochs (10 min) for multipath
HBINS = np.logspace(-4, 1, 401)
SNR_EDGES = np.arange(0, 65, 1.0)                 # 1-dB histograms of S1 / S2 per elevation bin (median, percentiles)  # |dMW| histogram edges (WL cycles)
MIN_N = 200


# ------------------------------------------------------------------------------------------------ helpers
def k_map_for(results, year: int, doy: int) -> dict:
    """GLONASS channel per slot for the day: layer 1 table if present, else the frozen COTE table."""
    from . import globalprod as gp, stationcfg
    k = json.loads(stationcfg.legacy_frozen().read_text(encoding="utf-8"))["glonass_k"]
    f = Path(results) / "_global" / str(year) / "tables" / f"L1_3_glonass_k_by_day_{year}.csv"
    if f.exists():
        try:
            K = pd.read_csv(f, index_col=0)
            col = str(doy) if str(doy) in K.columns else None
            if col:
                for sv, v in K[col].dropna().items():
                    try:
                        k[sv] = int(float(str(v).split("/")[0]))
                    except ValueError:
                        pass
        except (OSError, ValueError):
            pass
    _ = gp
    return k


def frozen_bins() -> pd.DataFrame:
    from . import stationcfg
    FR = json.loads(stationcfg.legacy_frozen().read_text(encoding="utf-8"))
    return pd.DataFrame(FR["detector_A"]["mw_noise_vs_s1"])


def _bin_edges(label: str):
    lo, hi = (float(v) for v in label.strip("([])").split(","))
    return lo, hi


def _centre(label: str) -> float:
    """plot position of an S1 bin: midpoint; the open-ended end bins drawn 1.5 dB-Hz beyond their inner edge"""
    lo, hi = _bin_edges(label)
    if lo <= 0:
        return hi - 1.5
    if hi >= 60:
        return lo + 1.5
    return (lo + hi) / 2


def _geom_rows(df, orb, rx, T0):
    """elevation and azimuth (deg) per row: satellite positions on a 5-min grid, interpolated linearly (chord
    error < 0.05 deg at the receiver)."""
    from .stationprod import ecef_to_llh
    el, az = np.full(len(df), np.nan), np.full(len(df), np.nan)
    tg = T0 - 600.0 + 300.0 * np.arange(int(86400 / 300) + 5)
    t = df.t.to_numpy(float)
    lat, lon, _ = ecef_to_llh(*rx)
    E = np.array([-np.sin(lon), np.cos(lon), 0.0])
    N = np.array([-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)])
    U = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    for sv, idx in df.groupby("sv").indices.items():
        pos, _ = orb.at(sv, tg)
        ok = np.isfinite(pos[:, 0])
        if ok.sum() < 2:
            continue
        P = np.column_stack([np.interp(t[idx], tg[ok], pos[ok, j], left=np.nan, right=np.nan) for j in range(3)])
        d = P - rx[None, :]
        r = np.linalg.norm(d, axis=1)
        el[idx] = np.degrees(np.arcsin(np.clip(d @ U / r, -1, 1)))
        az[idx] = np.degrees(np.arctan2(d @ E, d @ N)) % 360
    return el, az


def _ipp(rx, el, az):
    """single-layer pierce point (deg) and MSLM mapping factor (CODE GIM convention)."""
    from .stationprod import ecef_to_llh
    la0, lo0, _ = ecef_to_llh(*rx)
    z = np.radians(90 - el)
    zp = np.arcsin(R_E / (R_E + H_SL) * np.sin(z))
    psi = z - zp
    A = np.radians(az)
    lat = np.arcsin(np.sin(la0) * np.cos(psi) + np.cos(la0) * np.sin(psi) * np.cos(A))
    lon = lo0 + np.arcsin(np.clip(np.sin(psi) * np.sin(A) / np.cos(lat), -1, 1))
    m = 1 / np.sqrt(1 - (R_E / (R_E + H_SL) * np.sin(ALPHA_MSLM * z)) ** 2)
    return np.degrees(lat), np.degrees(lon), m


def p1c1_table(results, year: int):
    """layer-1 satellite biases for L2.6: GPS P1-C1 from the daily OSB table ('daily') and the CODE monthly table
    ('monthly'), and the monthly P1-P2 of every satellite ('p1p2_monthly', fallback when the GIM AUX block lacks a
    system). None if layer 1 has none of them."""
    tab = Path(results) / "_global" / str(year) / "tables"
    out = {}
    try:
        D = pd.read_csv(tab / f"L1_5_satellite_dcb_daily_osb_{year}.csv")
        D = D[D.prn.str.startswith("G") & D.p1c1_ns.notna()]
        if len(D):
            out["daily"] = D.groupby(["doy", "prn"]).p1c1_ns.first().to_dict()
    except (OSError, ValueError, AttributeError, KeyError):
        pass
    try:
        M = pd.read_csv(tab / f"L1_5_satellite_dcb_monthly_{year}.csv")
        c = M[(M.type == "P1-C1") & M.prn.str.startswith("G")]
        if len(c):
            out["monthly"] = c.groupby(["month", "prn"]).value_ns.first().to_dict()
        p = M[M.type == "P1-P2"]
        if len(p):
            out["p1p2_monthly"] = p.groupby(["month", "prn"]).value_ns.first().to_dict()
    except (OSError, ValueError, AttributeError, KeyError):
        pass
    try:
        B = pd.read_csv(tab / f"L1_4_prn_svn_block_{year}.csv")
        out["blocks"] = B[["prn", "from_doy", "to_doy", "block"]].to_dict("records")
    except (OSError, ValueError, AttributeError, KeyError):
        pass
    return out or None


def _month(d, year):
    from datetime import date
    return (date(year, 1, 1) + pd.Timedelta(days=d - 1)).month


def _p1c1_for(tab, d, year, svs, source=None):
    """GPS P1-C1 per satellite for the day; source 'daily' / 'monthly' / None = daily if present, else monthly."""
    if not tab:
        return {}, "none (0 used)"
    for src in ([source] if source else ["daily", "monthly"]):
        if src not in tab:
            continue
        key = d if src == "daily" else _month(d, year)
        v = {sv: tab[src].get((key, sv)) for sv in svs}
        v = {k: x for k, x in v.items() if x is not None and np.isfinite(x)}
        if v:
            return v, {"daily": "daily OSB", "monthly": "monthly DCB"}[src]
    return {}, "none (0 used)"


def block_of(tab, sv, d):
    for r in (tab or {}).get("blocks", []):
        if r["prn"] == sv and r["from_doy"] <= d <= r["to_doy"]:
            return str(r["block"])
    return ""


def _dcb_day(q, d, year, rx, site, gim_path, p1c1tab, kmap, gc):
    """L2.6 for one day. q: dual-frequency rows with arc, gf, gf_code, el, az."""
    from . import legacy
    ionex, dcb, gimcmp = legacy.load("ionex", "dcb", "gimcmp")
    ix = ionex.read_ionex(gim_path)
    D = ix["dcb"]
    sat = {r.prn: r.bias_ns for r in D[D.kind == "sat"].itertuples()} if len(D) else {}
    gim_rx = gimcmp.station_dcb(ix, site) if len(D) else {}
    sat_src = {s_: "GIM AUX" for s_ in ("G", "R") if any(k[0] == s_ for k in sat)}
    for s_ in ("G", "R"):                         # a system missing in the AUX block: CODE monthly P1-P2 (layer 1)
        if s_ not in sat_src and p1c1tab and "p1p2_monthly" in p1c1tab:
            mo = _month(d, year)
            add = {prn: v for (m_, prn), v in p1c1tab["p1p2_monthly"].items() if m_ == mo and prn[0] == s_}
            if add:
                sat.update(add)
                sat_src[s_] = "CODE monthly P1-P2 (not in the GIM AUX block)"
    # levelling: arc level = median(code GF - phase GF) above the mask, arcs of at least MIN_ARC epochs
    a = q[(q.el >= MASK) & q.gf_code.notna()]
    lev = (a.gf_code - a.gf).groupby(a.arc).median()
    na = a.groupby("arc").size()
    lev = lev[na >= MIN_ARC]
    cnt = lambda x: {s_: int((x.sys == s_).sum()) for s_ in ("G", "R")}
    diag = {"dual": cnt(q), "levelled_arcs": cnt(q[q.arc.isin(lev.index)]),
            "above_30": cnt(q[q.arc.isin(lev.index) & (q.el >= DCB_EL)])}
    w = q[q.arc.isin(lev.index) & (q.el >= DCB_EL) & q.sv.isin(list(sat))].copy()
    diag["with_sat_dcb"] = cnt(w)
    if not len(w):
        return {"gim": Path(gim_path).name, "rows": [], "sat": [], "rows_by_step": diag,
                "note": "no levelled rows above 30 deg with a satellite DCB"}
    w["lev"] = w.gf + w.arc.map(lev)
    la, lo, m = _ipp(rx, w.el.to_numpy(float), w.az.to_numpy(float))
    vg = ionex.interp(ix, w.t.to_numpy(float), la, lo)
    w["slant_gim"] = vg * m
    f1, f2 = gc.freqs(w.sv, kmap)
    kap = f1 ** 2 * f2 ** 2 / (f1 ** 2 - f2 ** 2) / (gc.ALPHA * 1e16)
    svs = w.sv.unique().tolist()
    gsv = [v for v in svs if v[0] == "G"]
    pc, pc_src = _p1c1_for(p1c1tab, d, year, gsv)
    p12 = w.sv.map(sat).to_numpy(float)

    def rec(pcd):
        p1c1 = w.sv.map(pcd).fillna(0.0).to_numpy(float)
        part = dcb.sat_part_tecu(w.sv.to_numpy(), kap, p12, np.where(w.sys == "G", p1c1, 0.0))
        return -(w.lev - w.slant_gim - part) / (kap * gc.C * 1e-9)       # receiver part, TECU -> ns
    w["rec_ns"] = rec(pc)
    w["tpn"] = kap * gc.C * 1e-9                                          # slant TECU per ns of this satellite
    w["part_ns"] = dcb.sat_part_tecu(w.sv.to_numpy(), kap, p12, np.where(
        w.sys == "G", w.sv.map(pc).fillna(0.0).to_numpy(float), 0.0)) / w.tpn   # satellite part used (ns)
    alt = {}                                                              # the other P1-C1 source, for comparison
    for src in ("daily", "monthly"):
        pa, lab = _p1c1_for(p1c1tab, d, year, gsv, src)
        if pa and lab != pc_src:
            w["rec_ns_alt"] = rec(pa)
            alt = {"p1c1_alt": lab}
            break
    # GPS with the P code on L1 (C1W) instead of C/A (C1C): satellite part without P1-C1; the block pattern of the
    # per-satellite offsets shrinking with C1W points to C/A signal deformation seen by this receiver
    if "P1" in q and (q.sys == "G").any():
        ag = a[(a.sys == "G") & a.P1.notna() & a.P2.notna()]
        if len(ag):
            fa1, fa2 = gc.freqs(ag.sv, kmap)
            ka = fa1 ** 2 * fa2 ** 2 / (fa1 ** 2 - fa2 ** 2) / (gc.ALPHA * 1e16)
            gp1 = (ag.P2 - ag.P1) * ka
            lev1 = (gp1 - ag.gf).groupby(ag.arc).median()
            lev1 = lev1[ag.groupby("arc").size() >= MIN_ARC]
            wg = w.sys.eq("G") & w.arc.isin(lev1.index)
            part1 = dcb.sat_part_tecu(w.sv.to_numpy(), kap, p12, np.zeros(len(w)))
            v = -((w.gf + w.arc.map(lev1)) - w.slant_gim - part1) / (kap * gc.C * 1e-9)
            w["rec_ns_p1"] = np.where(wg, v, np.nan)
    diag["gim_finite"] = cnt(w[np.isfinite(w.slant_gim)])
    w = w[np.isfinite(w.rec_ns)]
    diag["final"] = cnt(w)
    rows, satrows = [], []
    for s_, g in w.groupby("sys"):
        b, n, sd = gimcmp.cmean(g.rec_ns.to_numpy(float), 5.0)
        row = {"doy": d, "sys": s_, "ours_ns": round(b, 3), "n": n, "sd_ns": round(sd, 3),
               "n_sat": int(g.sv.nunique()), "gim_aux_ns": gim_rx.get(s_), "sat_dcb": sat_src.get(s_, ""),
               "p1c1": pc_src if s_ == "G" else ""}
        if s_ == "G" and "rec_ns_alt" in g:
            row["ours_alt_p1c1_ns"] = round(gimcmp.cmean(g.rec_ns_alt.to_numpy(float), 5.0)[0], 3)
            row["p1c1_alt"] = alt.get("p1c1_alt", "")
        if s_ == "G" and "rec_ns_p1" in g and g.rec_ns_p1.notna().sum() > 100:
            row["ours_c1w_ns"] = round(gimcmp.cmean(g.rec_ns_p1.dropna().to_numpy(float), 5.0)[0], 3)
        rows.append(row)
        for sv, h in g.groupby("sv"):
            if len(h) >= 20:
                sr = {"doy": d, "sv": sv, "rec_ns_med": round(float(h.rec_ns.median()), 3), "n": int(len(h)),
                      "sat_part_ns": round(float(h.part_ns.iloc[0]), 4), "tecu_per_ns": round(float(h.tpn.iloc[0]), 5),
                      "k": int(kmap.get(sv, 0)) if s_ == "R" else None, "block": block_of(p1c1tab, sv, d)}
                if "rec_ns_alt" in h:
                    sr["rec_ns_med_alt"] = round(float(h.rec_ns_alt.median()), 3)
                if "rec_ns_p1" in h and h.rec_ns_p1.notna().sum() >= 20:
                    sr["rec_ns_med_c1w"] = round(float(h.rec_ns_p1.median()), 3)
                satrows.append(sr)
    missing = [s_ for s_ in ("G", "R") if s_ not in sat_src]
    return {"gim": Path(gim_path).name, "centre": Path(gim_path).name[:3].upper(), "rows": rows, "sat": satrows,
            "gim_vtec_median": round(float(np.nanmedian(vg)), 2), "sat_dcb": sat_src, "rows_by_step": diag,
            "n_sat_dcb": {s_: sum(1 for k in sat if k[0] == s_) for s_ in ("G", "R")},
            "note": ("no satellite DCBs for " + ", ".join({"G": "GPS", "R": "GLONASS"}[x] for x in missing) +
                     " (GIM AUX block, layer 1 monthly)") if missing else ""}


def m3_days_dir(results, site: str, year: int, days_dir=None) -> Path:
    """v0.22.19 (N10, SOD3 2024 with elevation mask 20: P3_04_C2 'no bias file'): the daily M3 files of the run's own
    configuration cache (days_dir, from the run), else the default cache, else the newest configuration cache
    <SITE>_<year>__<tag> that has bias files (v0.22.14 keeps one daily cache per configuration)."""
    from . import workspace as ws
    if days_dir is not None:
        return Path(days_dir)
    d0 = ws.cache_root(results, site, year) / "outputs" / "P3_01" / "days"
    if any(d0.glob(f"bias_{year}*.csv")):
        return d0
    cands = []
    for c in Path(results, ws.CACHE_DIR).glob(f"{site.upper()}_{year}__*"):
        d = c / "outputs" / "P3_01" / "days"
        fs = list(d.glob(f"bias_{year}*.csv"))
        if fs:
            cands.append((max(f.stat().st_mtime for f in fs), d))
    return max(cands)[1] if cands else d0


def model_receiver_rows(results, site: str, year: int, S, m4_dir=None, days_dir=None):
    """Per day and satellite: the receiver DCB implied by the layer-3 satellite biases of M3 (daily cache) and M4
    (newest period folder of the station, or m4_dir), converted with the same satellite DCB as L2.6 (rows of the
    L2.6 per-satellite table S): rec = -b / (TECU per ns) + satellite part. None without such rows or bias files.
    days_dir: the M3 day files of the run's configuration (v0.22.19; see m3_days_dir)."""
    if S is None or not len(S) or "sat_part_ns" not in S:
        return None
    days_dir = m3_days_dir(results, site, year, days_dir)
    m4 = {}
    fs = (Path(m4_dir).glob(f"bias_m4_{year}*.csv") if m4_dir else
          Path(results).glob(f"{site.upper()}_{year}_*/outputs/P3_02/m4/bias_m4_{year}*.csv"))
    for f in fs:
        d = int(f.stem[-3:])
        if d not in m4 or f.stat().st_mtime > m4[d].stat().st_mtime:
            m4[d] = f
    rows = []
    for d, g in S.groupby("doy"):
        f3 = days_dir / f"bias_{year}{int(d):03d}.csv"
        if not f3.exists():
            continue
        B = pd.read_csv(f3)[["sv", "b_M3_mslm"]]
        if int(d) in m4:
            try:
                B = B.merge(pd.read_csv(m4[int(d)])[["sv", "b_M4_mslm"]], on="sv", how="left")
            except (KeyError, ValueError):
                pass
        q = g.drop(columns=[c for c in ("sys",) if c in g]).merge(B, on="sv")
        for m in ("M3", "M4"):
            if f"b_{m}_mslm" in q:
                q[f"rec_{m}_ns"] = -q[f"b_{m}_mslm"] / q.tecu_per_ns + q.sat_part_ns
        rows.append(q)
    if not rows:
        return None
    Q = pd.concat(rows, ignore_index=True)
    Q["sys"] = Q.sv.str[0]
    return Q


def m3_check(results, site: str, year: int, D: dict) -> dict | None:
    """Do the daily satellite biases of the layer-3 bias models (M3, and M4 where a period has it) carry the same
    per-satellite pattern as L2.6 (GPS block offsets, GLONASS channel inter-frequency bias)? M3 fits one free bias
    per satellite and day from the levelled phase TEC alone (no GIM): converted with the SAME satellite DCB as L2.6
    it gives a receiver value per satellite; its pattern over the satellites is compared with L2.6's offsets (each
    taken about its own mean over the satellites both have). None when no layer-3 bias file of these days exists."""
    sat = D.get("sat")
    if sat is not None and len(sat) and "rec_ns_med_c1c" in sat:
        # v0.21.16: L2.6 reports C1W as chosen, but M3 / M4 are converted in the C1C convention of the product:
        # compare like with like (C1C), otherwise the receiver level differs by the receiver's C1C - C1W (~1.7 ns)
        sat = sat.assign(rec_ns_med=sat.rec_ns_med_c1c)
    Q = model_receiver_rows(results, site, year, sat)
    if Q is None:
        return None
    ms = [m for m in ("M3", "M4") if f"rec_{m}_ns" in Q and Q[f"rec_{m}_ns"].notna().any()]
    for m in ["L26"] + ms:
        col = "rec_ns_med" if m == "L26" else f"rec_{m}_ns"
        ok = Q[["rec_ns_med"] + [f"rec_{x}_ns" for x in ms]].notna().all(axis=1)
        mean = Q[ok].groupby(["doy", "sys"])[col].transform("mean")
        Q.loc[ok, f"off_{m}"] = Q.loc[ok, col] - mean
    agg = {"block": ("block", "last"), "k": ("k", "first"), "days": ("doy", "nunique"),
           **{f"off_{m}_ns": (f"off_{m}", "mean") for m in ["L26"] + ms}}
    T = Q.dropna(subset=["off_L26"]).groupby("sv").agg(**agg).reset_index()
    T["sys"] = T.sv.str[0]
    stats = {"days": int(Q.doy.nunique()), "models": ms}
    for s_, t in T.groupby("sys"):
        st = {"n_sat": int(len(t))}
        lv = Q[Q.sys == s_].groupby("doy")[["rec_ns_med"] + [f"rec_{m}_ns" for m in ms]].mean()
        for m in ms:
            dif = t[f"off_{m}_ns"] - t.off_L26_ns
            st[m] = {"rms_diff_ns": round(float(np.sqrt((dif ** 2).mean())), 2),
                     "corr": round(float(np.corrcoef(t.off_L26_ns, t[f"off_{m}_ns"])[0, 1]), 3) if len(t) > 2 else None,
                     "spread_ns": round(float(t[f"off_{m}_ns"].std()), 2),
                     "receiver_minus_l26_ns": round(float((lv[f"rec_{m}_ns"] - lv.rec_ns_med).mean()), 2)}
        st["spread_L26_ns"] = round(float(t.off_L26_ns.std()), 2)
        if s_ == "G" and (t.block.fillna("") != "").any():
            st["by_block_ns"] = {b: {c.replace("off_", "").replace("_ns", ""): round(float(v), 2)
                                     for c, v in gg[[f"off_{m}_ns" for m in ["L26"] + ms]].mean().items()} | {"n": int(len(gg))}
                                 for b, gg in t[t.block.fillna("") != ""].groupby("block")}
        if s_ == "R":
            r = t.dropna(subset=["k"])
            if len(r) >= 5 and r.k.nunique() >= 3:
                st["slope_ns_per_k"] = {m: round(float(np.polyfit(r.k.astype(float), r[f"off_{m}_ns"], 1)[0]), 3)
                                        for m in ["L26"] + ms}
        stats[s_] = st
    return {"table": T.round(3), "stats": stats}


MW_JUMP = 3.0          # WL cycles between consecutive epochs (about 4 sigma of the noisiest POTS GLONASS bin)
GF_JUMP = 1.0          # TECU, second difference of the phase TEC (a smooth trend - also at low elevation - passes)


def arc_breaks(q, max_dt=30):
    """True where a new continuous arc starts (rows sorted by sv, t; gf / mw present): new satellite, gap (> max_dt),
    loss-of-lock flag, |dMW| > MW_JUMP, or a phase-TEC jump = |second difference| > GF_JUMP. A jump J at t gives
    +J at t and -J at t + 1 in the second difference; the echo at t + 1 is not a new arc."""
    same = q.sv.eq(q.sv.shift())
    dt = q.t.diff()
    cont = same & (dt <= max_dt)
    d1 = q.gf.diff().where(cont)
    d2 = (d1 - d1.shift()).where(cont & cont.shift(fill_value=False))
    cand = d2.abs() > GF_JUMP
    echo = cand & cand.shift(fill_value=False) & (np.sign(d2) != np.sign(d2.shift())) & \
        ((d2 + d2.shift()).abs() < 0.5 * d2.shift().abs())
    lli = _lli(q.get("LLI_L1")) | _lli(q.get("LLI_L2"))
    mwj = q.mw.diff().where(cont).abs() > MW_JUMP
    return (~cont | lli | mwj | (cand & ~echo)).to_numpy()


def _lli(v):
    v = np.nan_to_num(np.asarray(v, float), nan=-1)
    return (v >= 0) & ((np.clip(v, 0, None).astype(int) & 1) == 1)


# ------------------------------------------------------------------------------------------------ one day
def char_day(path, d: int, year: int, orb, rx, kmap: dict, day_chain, site: str = "", gim_path=None,
             p1c1tab=None) -> dict:
    from . import globalprod as gp, legacy
    from datetime import date
    (gc,) = legacy.load("gnss_comb")
    T0 = gp.gps_seconds(date(year, 1, 1) + pd.Timedelta(days=d - 1))
    df, _ = day_chain.decode(path)
    keep = [c for c in ("sv", "t", "sys", "L1", "L2", "C1", "P1", "P2", "S1", "S2", "LLI_L1", "LLI_L2") if c in df]
    df = df.loc[(df.t >= T0) & (df.t < T0 + 86400) & df.sys.isin(["G", "R"]), keep].reset_index(drop=True)
    for c in ("S1", "S2", "LLI_L1", "LLI_L2"):                 # small values: float32 halves their memory
        if c in df:
            df[c] = df[c].astype("float32")
    df = day_chain.combos(df, kmap)
    rx = np.asarray(rx, float)
    df["el"], df["az"] = _geom_rows(df, orb, rx, T0)
    f1, f2 = gc.freqs(df.sv, kmap)
    c1 = np.where(df.sys == "G", df.C1, df.P1).astype(float)
    df["mp1"] = gc.multipath(c1, df.L1.to_numpy(float), df.L2.to_numpy(float), f1, f2, 1)
    df["mp2"] = gc.multipath(df.P2.to_numpy(float), df.L1.to_numpy(float), df.L2.to_numpy(float), f1, f2, 2)
    # continuous arcs on the rows with both phases
    dual = df.gf.notna().to_numpy()
    q = df[dual].copy()
    same = q.sv.eq(q.sv.shift())
    dt = q.t.diff()
    dmw = q.mw.diff()
    dgf = q.gf.diff()
    brk = arc_breaks(q, 30)
    q["arc"] = np.cumsum(brk)
    q["dmw"] = np.where(brk, np.nan, dmw)
    n_arc = q.groupby("arc").arc.transform("size")
    for c in ("mp1", "mp2"):
        v = q[c] - q.groupby("arc")[c].transform("mean")
        v[(n_arc < MIN_ARC) | (v.abs() > 15)] = np.nan
        q[c + "_r"] = v
    # elevation profile (SNR on every row with an elevation; MP on the arcs)
    out_el = []
    df["eb"] = pd.cut(df.el, EL_EDGES, labels=EL_EDGES[:-1] + 2.5)
    q["eb"] = pd.cut(q.el, EL_EDGES, labels=EL_EDGES[:-1] + 2.5)
    for (s, eb), g in df.groupby(["sys", "eb"], observed=True):
        row = {"sys": s, "el": float(eb)}
        for c in ("S1", "S2"):
            v = g[c].dropna().to_numpy(float)
            row.update({f"{c}_n": int(len(v)), f"{c}_sum": float(v.sum()), f"{c}_ss": float((v ** 2).sum()),
                        f"{c}_h": np.histogram(np.clip(v, 0, 63.99), SNR_EDGES)[0].tolist()})
        out_el.append(row)
    mp_el = {}
    for (s, eb), g in q.groupby(["sys", "eb"], observed=True):
        for c in ("mp1_r", "mp2_r"):
            v = g[c].dropna().to_numpy(float)
            mp_el[(s, float(eb), c)] = (int(len(v)), float((v ** 2).sum()))
    for r in out_el:
        for c in ("mp1_r", "mp2_r"):
            n, ss = mp_el.get((r["sys"], r["el"], c), (0, 0.0))
            r[f"{c[:3].upper()}_n"], r[f"{c[:3].upper()}_ss"] = n, ss
    # per satellite: SNR and MP above 30 deg; 5-min noise of phase / code TEC above the mask
    hi = df[df.el >= HI_EL]
    qh = q[q.el >= HI_EL]
    w = q[q.el >= MASK].copy()
    w["win"] = (w.t - T0) // 300
    win = []
    for c, name in (("gf", "noise5_phase_tecu"), ("gf_code", "noise5_code_tecu")):
        x = w.t.astype(float) - T0
        g = w.assign(x=x, y=w[c], xx=x * x, yy=w[c] ** 2, xy=x * w[c]).dropna(subset=["y"]) \
             .groupby(["sv", "arc", "win"])
        S = g.agg(n=("y", "size"), sx=("x", "sum"), sy=("y", "sum"), sxx=("xx", "sum"), syy=("yy", "sum"),
                  sxy=("xy", "sum"))
        S = S[S.n >= 8]
        vx = S.sxx - S.sx ** 2 / S.n
        vy = S.syy - S.sy ** 2 / S.n
        cxy = S.sxy - S.sx * S.sy / S.n
        res = (vy - cxy ** 2 / vx.where(vx > 0)).clip(lower=0)
        S[name] = np.sqrt(res / (S.n - 2))
        win.append(S[name].groupby(level="sv").mean())
    sat = []
    for sv in sorted(df.sv[df.el.notna()].unique()):          # satellites without an orbit (e.g. R25, R26) left out
        h = hi[hi.sv == sv]
        qq = qh[qh.sv == sv]
        r = {"doy": d, "sv": sv, "hours_hi": round(len(h) * 30 / 3600, 2)}
        for c in ("S1", "S2"):
            v = h[c].dropna()
            r[f"{c}_hi_mean"] = round(float(v.mean()), 2) if len(v) else None
        for c in ("mp1_r", "mp2_r"):
            v = qq[c].dropna()
            r[f"{c[:3].upper()}_hi_rms_m"] = round(float(np.sqrt((v ** 2).mean())), 3) if len(v) >= 20 else None
        for s_ in win:
            v = s_.get(sv)
            r[s_.name] = round(float(v), 4) if v is not None and np.isfinite(v) else None
        sat.append(r)
    # MW noise histograms in the frozen S1 bins
    B = frozen_bins()
    mw = {}
    m = q[np.isfinite(q.dmw) & q.S1.notna()]
    for r in B.itertuples():
        lo, hi_ = _bin_edges(r.S1_bin)
        v = m[(m.sys == r.sys) & (m.S1 > lo) & (m.S1 <= hi_)].dmw.abs().to_numpy(float)
        mw[f"{r.sys}|{r.S1_bin}"] = np.histogram(np.clip(v, HBINS[0], HBINS[-1] * 0.999), HBINS)[0].tolist()
    out = {"code": CODE, "doy": d, "el": out_el, "sat": sat, "mw": mw, "rows": int(len(df))}
    if gim_path:
        try:
            out["dcb"] = _dcb_day(q, d, year, rx, site, gim_path, p1c1tab, kmap, gc)
        except Exception as e:                                       # noqa: BLE001
            out["dcb"] = {"gim": Path(gim_path).name, "rows": [], "sat": [], "note": f"{type(e).__name__}: {e}"}
    return out


# ------------------------------------------------------------------------------------------------ aggregation
def _hist_median(h):
    h = np.asarray(h, float)
    n = h.sum()
    if n <= 0:
        return np.nan
    c = np.cumsum(h)
    i = int(np.searchsorted(c, n / 2))
    lo, hi = HBINS[i], HBINS[i + 1]
    prev = c[i - 1] if i > 0 else 0.0
    return float(np.exp(np.log(lo) + (n / 2 - prev) / max(h[i], 1) * (np.log(hi) - np.log(lo))))


def aggregate(res: list) -> dict:
    E = pd.DataFrame([x for r in res for x in r["el"]])
    out = {}
    if len(E):
        H = {}
        for c in ("S1", "S2"):
            if f"{c}_h" in E:
                for (s_, el), g in E.groupby(["sys", "el"]):
                    hh = np.sum([np.asarray(x, float) for x in g[f"{c}_h"] if isinstance(x, list)], axis=0)
                    H[(s_, el, c)] = hh
        E = E.drop(columns=[c for c in E if c.endswith("_h")]).groupby(["sys", "el"], as_index=False) \
             .sum(numeric_only=True)

        def pct(hh, q):
            if not isinstance(hh, np.ndarray) or hh.sum() <= 0:
                return np.nan
            c = np.cumsum(hh) / hh.sum()
            i = int(np.searchsorted(c, q))
            lo = c[i - 1] if i > 0 else 0.0
            return float(SNR_EDGES[i] + (q - lo) / max(c[i] - lo, 1e-9))
        for c in ("S1", "S2"):
            for q, nm in ((0.1, "p10"), (0.5, "median"), (0.9, "p90")):
                E[f"{c}_{nm}"] = [pct(H.get((r.sys, r.el, c)), q) for r in E.itertuples()]
        for c in ("S1", "S2"):
            n = E[f"{c}_n"].where(E[f"{c}_n"] > 0)
            E[f"{c}_mean"] = E[f"{c}_sum"] / n
            E[f"{c}_std"] = np.sqrt((E[f"{c}_ss"] / n - E[f"{c}_mean"] ** 2).clip(lower=0))
        for c in ("MP1", "MP2"):
            n = E[f"{c}_n"].where(E[f"{c}_n"] >= 50)
            E[f"{c}_rms_m"] = np.sqrt(E[f"{c}_ss"] / n)
        keep = ["sys", "el", "S1_n", "S1_mean", "S1_std", "S1_median", "S1_p10", "S1_p90", "S2_n", "S2_mean",
                "S2_std", "S2_median", "S2_p10", "S2_p90", "MP1_n", "MP1_rms_m", "MP2_n", "MP2_rms_m"]
        keep = [k for k in keep if k in E]
        out["elev"] = E[keep].round(3)
    out["sat"] = pd.DataFrame([x for r in res for x in r["sat"]])
    B = frozen_bins()
    rows = []
    for r in B.itertuples():
        key = f"{r.sys}|{r.S1_bin}"
        h = np.sum([np.asarray(x["mw"].get(key, np.zeros(len(HBINS) - 1)), float) for x in res], axis=0) \
            if res else np.zeros(len(HBINS) - 1)
        n = int(h.sum())
        st = 1.4826 * _hist_median(h) / np.sqrt(2) if n >= MIN_N else np.nan
        rows.append({"sys": r.sys, "S1_bin": r.S1_bin, "n": n, "sigma_station": round(st, 5) if st == st else np.nan,
                     "sigma_reference": float(r.sigma), "ratio": round(st / r.sigma, 3) if st == st and r.sigma else np.nan})
    out["mw"] = pd.DataFrame(rows)
    return out


GPS_L1_CODES = ("C1C", "C1W")


def aggregate_dcb(res: list, gps_code: str = "C1C") -> dict | None:
    """L2.6 tables: receiver DCB per day and system (ours, GIM AUX, difference, outlier flag) and the per-satellite
    offsets (satellite median minus the day's system value: GPS = satellite DCB / P1-C1 mismatch, GLONASS = channel
    inter-frequency bias).
    gps_code: the GPS code on L1 of the main value 'ours_ns'. "C1C" (C/A, default, as the VTEC product) or "C1W"
    (P code: the P1-P2 convention of the CODE GIM AUX receiver DCBs). Both are computed every day; with "C1W" the
    C1C values are kept in ours_c1c_ns / rec_ns_med_c1c (column gps_l1_code says which code each row uses; a GPS day
    without C1W data keeps C1C)."""
    R = pd.DataFrame([x for r in res for x in (r.get("dcb") or {}).get("rows", [])])
    if not len(R):
        return None
    G = pd.DataFrame([{"doy": r["doy"], "gim_file": r["dcb"].get("gim"), "note": r["dcb"].get("note", ""),
                       "gim_vtec_median": r["dcb"].get("gim_vtec_median")} for r in res if r.get("dcb")])
    R = R.merge(G, on="doy", how="left").sort_values(["sys", "doy"])
    code = str(gps_code or "C1C").upper()
    code = code if code in GPS_L1_CODES else "C1C"
    R["gps_l1_code"] = np.where(R.sys == "G", "C1C", "")
    S = pd.DataFrame([x for r in res for x in (r.get("dcb") or {}).get("sat", [])])
    swapped = code == "C1W" and "ours_c1w_ns" in R and R.loc[R.sys == "G", "ours_c1w_ns"].notna().any()
    if swapped:
        R["ours_c1c_ns"] = R.ours_ns
        gw = (R.sys == "G") & R.ours_c1w_ns.notna()
        R.loc[gw, "ours_ns"] = R.loc[gw, "ours_c1w_ns"]
        R.loc[gw, "gps_l1_code"] = "C1W"
        if len(S) and "rec_ns_med" in S:
            S["rec_ns_med_c1c"] = S.rec_ns_med
            wdays = set(R.loc[gw, "doy"])
            isg = S.sv.str[0].eq("G") & S.doy.isin(wdays)
            c1w = S["rec_ns_med_c1w"] if "rec_ns_med_c1w" in S else pd.Series(np.nan, index=S.index)
            S.loc[isg, "rec_ns_med"] = c1w[isg]            # NaN where a satellite has no C1W value that day
    R["diff_ns"] = R.ours_ns - R.gim_aux_ns
    R["flag"] = ""
    stats = {}
    for s_, g in R.groupby("sys"):
        d = g.diff_ns.dropna()
        st = {"days": int(len(g)), "ours_mean_ns": round(float(g.ours_ns.mean()), 2),
              "ours_day_to_day_sd_ns": round(float(g.ours_ns.std()), 2) if len(g) > 1 else None}
        if s_ == "G":
            st["gps_l1_code"] = code if swapped else "C1C"
            st["gps_l1_code_asked"] = code
            if swapped:
                st["ours_c1c_mean_ns"] = round(float(g.ours_c1c_ns.mean()), 2)
                st["days_c1c_kept"] = int((g.gps_l1_code == "C1C").sum())
        if len(d):
            med = float(d.median())
            mad = 1.4826 * float((d - med).abs().median()) if len(d) > 2 else np.nan
            sd = mad if np.isfinite(mad) and mad > 0 else float(d.std()) if len(d) > 1 else np.nan
            out = g.index[(g.diff_ns - med).abs() > 3 * max(sd, 0.1)] if np.isfinite(sd) else []
            R.loc[out, "flag"] = "diff > 3 sigma"
            st.update({"gim_aux_mean_ns": round(float(g.gim_aux_ns.mean()), 2), "diff_mean_ns": round(float(d.mean()), 2),
                       "diff_median_ns": round(med, 2), "diff_sd_ns": round(float(d.std()), 2) if len(d) > 1 else None,
                       "days_flagged": [int(x) for x in g.loc[out, "doy"]]})
        else:
            st["gim_aux"] = "station not in the GIM AUX block"
        stats[s_] = st
    off = None
    if len(S):
        S["sys"] = S.sv.str[0]
        S = S.merge(R[["doy", "sys", "ours_ns"]], on=["doy", "sys"], how="left")
        S["offset_ns"] = S.rec_ns_med - S.ours_ns
        agg = dict(offset_ns=("offset_ns", "mean"), sd_ns=("offset_ns", "std"), days=("doy", "nunique"),
                   k=("k", "first"))
        if "block" in S:
            agg["block"] = ("block", "last")
        if "rec_ns_med_alt" in S and "ours_alt_p1c1_ns" in R:
            S = S.merge(R[["doy", "sys", "ours_alt_p1c1_ns"]], on=["doy", "sys"], how="left")
            S["offset_alt_ns"] = S.rec_ns_med_alt - S.ours_alt_p1c1_ns
            agg["offset_alt_ns"] = ("offset_alt_ns", "mean")
        if "rec_ns_med_c1w" in S and "ours_c1w_ns" in R:
            S = S.merge(R[["doy", "sys", "ours_c1w_ns"]], on=["doy", "sys"], how="left")
            S["offset_c1w_ns"] = S.rec_ns_med_c1w - S.ours_c1w_ns
            agg["offset_c1w_ns"] = ("offset_c1w_ns", "mean")
        if "rec_ns_med_c1c" in S and "ours_c1c_ns" in R:            # gps_code C1W: the C/A offsets kept beside
            S = S.merge(R[["doy", "sys", "ours_c1c_ns"]], on=["doy", "sys"], how="left")
            S["offset_c1c_ns"] = S.rec_ns_med_c1c - S.ours_c1c_ns
            agg["offset_c1c_ns"] = ("offset_c1c_ns", "mean")
        off = S.groupby("sv").agg(**agg).reset_index().round(3)
        g_ = off[off.sv.str[0] == "G"]
        if "offset_c1w_ns" in off and g_.offset_c1w_ns.notna().sum() > 3:
            c1c_col = "offset_c1c_ns" if "offset_c1c_ns" in g_ else "offset_ns"
            stats.setdefault("G", {})["c1w"] = {
                "ours_c1w_mean_ns": round(float(R[R.sys == "G"].ours_c1w_ns.mean()), 2),
                "offset_sd_c1c_ns": round(float(g_[c1c_col].std()), 2),
                "offset_sd_c1w_ns": round(float(g_.offset_c1w_ns.std()), 2)}
        r_ = off[(off.sv.str[0] == "R") & off.k.notna()]
        if len(r_) >= 5 and r_.k.nunique() >= 3:             # GLONASS: offset = a + b k (inter-frequency bias)
            b, a0 = np.polyfit(r_.k.astype(float), r_.offset_ns.astype(float), 1)
            res_ = r_.offset_ns - (a0 + b * r_.k)
            stats.setdefault("R", {})["ifb_fit"] = {
                "slope_ns_per_channel": round(float(b), 3), "intercept_ns": round(float(a0), 2),
                "rms_about_line_ns": round(float(np.sqrt((res_ ** 2).mean())), 2),
                "sd_before_ns": round(float(r_.offset_ns.std()), 2),
                "span_ns": round(float(b * (r_.k.max() - r_.k.min())), 2), "n_sat": int(len(r_))}
            off.loc[r_.index, "ifb_fit_ns"] = (a0 + b * r_.k).round(3)
            off.loc[r_.index, "ifb_residual_ns"] = res_.round(3)
        if "block" in off:
            for s_ in ("G", "R"):
                o_ = off[(off.sv.str[0] == s_) & (off.block != "")]
                if len(o_):
                    cols = ["offset_ns"] + [c for c in ("offset_alt_ns", "offset_c1w_ns", "offset_c1c_ns")
                                            if c in o_ and o_[c].notna().any()]
                    stats.setdefault(s_, {})["offset_by_block_ns"] = {
                        bl: {c: round(float(v), 2) for c, v in gg[cols].mean().items()} | {"n": int(len(gg))}
                        for bl, gg in o_.groupby("block")}
                    stats[s_]["offset_sd_ns"] = round(float(o_.offset_ns.std()), 2)
                    if "offset_alt_ns" in o_:
                        stats[s_]["offset_alt_sd_ns"] = round(float(o_.offset_alt_ns.std()), 2)
    return {"receiver": R.round(3), "sat": S.round(3) if len(S) else S, "offsets": off, "stats": stats}


def snr_steps(S: pd.DataFrame, tab=None, col="S2_hi_mean", min_db=1.0, min_t=6.0, min_side=3) -> pd.DataFrame:
    """per satellite: the one day where the daily mean SNR (above 30 deg) changes most (two-segment fit); kept when
    |step| >= min_db and |t| >= min_t. The other signal's change at the same day is given for contrast (a step in
    S2 alone points to the satellite's L2 power, a step in both to the receiver or antenna)."""
    other = "S1_hi_mean" if col == "S2_hi_mean" else "S2_hi_mean"
    rows = []
    for sv, g in S[S.hours_hi >= 2].sort_values("doy").groupby("sv"):
        y = g[col].to_numpy(float)
        ok = np.isfinite(y)
        y, d, z = y[ok], g.doy.to_numpy()[ok], g[other].to_numpy(float)[ok]
        best = None
        for k in range(min_side, len(y) - min_side + 1):
            a, b = y[:k], y[k:]
            sd = np.sqrt(((a - a.mean()) ** 2).sum() + ((b - b.mean()) ** 2).sum()) / np.sqrt(max(len(y) - 2, 1))
            t = (b.mean() - a.mean()) / (max(sd, 0.05) * np.sqrt(1 / len(a) + 1 / len(b)))
            if best is None or abs(t) > abs(best[1]):
                best = (k, t, a.mean(), b.mean(), np.nanmean(z[:k]) if k else np.nan, np.nanmean(z[k:]))
        if best and abs(best[3] - best[2]) >= min_db and abs(best[1]) >= min_t:
            k, t, a, b, za, zb = best
            rows.append({"sv": sv, "block": block_of(tab, sv, int(d[k])), "first_doy_after": int(d[k]),
                         "before_db": round(a, 2), "after_db": round(b, 2), "step_db": round(b - a, 2),
                         "t": round(float(t), 1), f"{other[:2]}_step_db": round(zb - za, 2)})
    return pd.DataFrame(rows)


def noise_table(results, site: str, year: int) -> pd.DataFrame | None:
    """The station's MW noise against S1 measured by L2.5 (None if L2.5 has not run)."""
    from .stationprod import root
    f = root(results, site, year) / "tables" / f"L2_5_mw_noise_vs_s1_{year}.csv"
    try:
        return pd.read_csv(f)
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------------------------------------ figures
def figures(out: Path, o, A: dict, I: pd.DataFrame, save):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import BoundaryNorm, ListedColormap
    site = o.site.upper()
    names = {"G": "GPS", "R": "GLONASS"}
    E = A.get("elev")
    if E is not None and len(E):
        fig, axs = plt.subplots(1, 2, figsize=(12, 4.2), sharey=True)
        for ax, s in zip(axs, ("G", "R")):
            e = E[E.sys == s]
            for c, col in (("S1", "#1e5a8a"), ("S2", "#c62828")):
                ok = e[f"{c}_n"] > 50
                if f"{c}_median" in e and e[f"{c}_median"][ok].notna().any():
                    ax.plot(e.el[ok], e[f"{c}_median"][ok], "o-", c=col, ms=3, label=f"{c} median")
                    ax.fill_between(e.el[ok], e[f"{c}_p10"][ok], e[f"{c}_p90"][ok], color=col, alpha=0.15,
                                    label=f"{c} 10-90 %")
                else:
                    ax.plot(e.el[ok], e[f"{c}_mean"][ok], "o-", c=col, ms=3, label=c)
                    ax.fill_between(e.el[ok], (e[f"{c}_mean"] - e[f"{c}_std"])[ok],
                                    (e[f"{c}_mean"] + e[f"{c}_std"])[ok], color=col, alpha=0.15)
            ax.set_title(names[s], fontsize=9)
            ax.set_xlabel("elevation (deg)")
            ax.grid(alpha=0.3)
            ax.legend(fontsize=8)
        axs[0].set_ylabel("C/N0 (dB-Hz): median, band 10-90 %")
        fig.suptitle(f"FO5 - {site} {o.year}: signal-to-noise ratio against elevation ({len(I)} days)", fontsize=10)
        save(fig, "FO5", "snr_elevation")
        fig, axs = plt.subplots(1, 2, figsize=(12, 4.2), sharey=True)
        for ax, s in zip(axs, ("G", "R")):
            e = E[E.sys == s]
            for c, col in (("MP1", "#1e5a8a"), ("MP2", "#c62828")):
                ax.plot(e.el, e[f"{c}_rms_m"], "o-", c=col, ms=3, label=f"{c} RMS")
            ax.set_title(names[s], fontsize=9)
            ax.set_xlabel("elevation (deg)")
            ax.grid(alpha=0.3)
            ax.legend(fontsize=8)
        axs[0].set_ylabel("code multipath + noise, RMS (m)")
        fig.suptitle(f"FO6 - {site} {o.year}: code multipath MP1 / MP2 against elevation (arc means removed)",
                     fontsize=10)
        save(fig, "FO6", "multipath_elevation")
    M = A.get("mw")
    if M is not None and len(M):
        fig, axs = plt.subplots(1, 2, figsize=(12, 4.2), sharey=True)
        for ax, s in zip(axs, ("G", "R")):
            m = M[M.sys == s].copy()
            x = [_centre(b) for b in m.S1_bin]
            ax.plot(x, m.sigma_reference, "s--", c="0.5", label="built-in reference model")
            ax.plot(x, m.sigma_station, "o-", c="#1e5a8a", label=f"{site} (this period)")
            for xi, r in zip(x, m.itertuples()):
                ax.annotate(f"{r.n}", (xi, r.sigma_station if r.sigma_station == r.sigma_station else r.sigma_reference),
                            textcoords="offset points", xytext=(0, 5), fontsize=6, ha="center", color="0.4")
            ax.set_yscale("log")
            ax.set_xlabel("S1 bin centre (dB-Hz)")
            ax.set_title(names[s], fontsize=9)
            ax.grid(alpha=0.3, which="both")
            ax.legend(fontsize=8)
        axs[0].set_ylabel("MW noise per epoch (WL cycles)")
        fig.suptitle(f"FO7 - {site} {o.year}: slip-detector noise model, Melbourne-Wubbena noise against C/N0 "
                     "(numbers = 30-s differences)", fontsize=10)
        save(fig, "FO7", "noise_model")
    Dd = A.get("dcb")
    if Dd is not None:
        R = Dd["receiver"]
        fig, axs = plt.subplots(2, 2, figsize=(13, 6.5), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
        for j, s in enumerate(("G", "R")):
            g = R[R.sys == s]
            ax, bx = axs[0, j], axs[1, j]
            ax.set_title(names[s], fontsize=9)
            if not len(g):
                ax.text(0.5, 0.5, "no estimate", transform=ax.transAxes, ha="center")
                continue
            ax.errorbar(g.doy, g.ours_ns, yerr=g.sd_ns / np.sqrt(g.n_sat.clip(lower=1)), fmt="o-", c="#1e5a8a", ms=3,
                        lw=1, capsize=2, label="ours (levelled code - GIM slant - satellite DCB)")
            if g.gim_aux_ns.notna().any():
                ax.plot(g.doy, g.gim_aux_ns, "s--", c="#c62828", ms=3, lw=1, label=f"{g.gim_file.iloc[0][:3]} GIM AUX")
                st = Dd["stats"][s]
                bx.bar(g.doy, g.diff_ns, color=np.where(g.flag != "", "#c62828", "0.55"), width=0.8)
                bx.axhline(st["diff_median_ns"], c="k", lw=0.8, ls="--")
                bx.text(0.01, 0.95, f"ours - GIM: mean {st['diff_mean_ns']:+.2f} ns, sd {st.get('diff_sd_ns') or 0:.2f} ns"
                        f"; red = > 3 sigma", transform=bx.transAxes, fontsize=7, va="top")
            else:
                bx.text(0.5, 0.5, "the station is not in the GIM AUX block", transform=bx.transAxes, ha="center",
                        fontsize=8)
            ax.legend(fontsize=7)
            ax.grid(alpha=0.3)
            bx.grid(alpha=0.3)
            bx.set_xlabel("day of year")
            bx.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
        gcode = (Dd["stats"].get("G") or {}).get("gps_l1_code", "C1C")
        axs[0, 0].set_ylabel(f"receiver DCB (ns)\nGPS: {gcode} - P2" if "G" in set(Dd["receiver"].sys) else
                             "receiver DCB P1-P2 (ns)")
        axs[1, 0].set_ylabel("ours - GIM (ns)")
        fig.suptitle(f"FO10 - {site} {o.year}: receiver differential code bias per day (error bar = sd / sqrt(satellites))",
                     fontsize=10)
        save(fig, "FO10", "receiver_dcb")
        off = Dd.get("offsets")
        sys_ = [x for x in ("G", "R") if off is not None and (off.sv.str[0] == x).any()]
        if sys_:
            fig, axs = plt.subplots(len(sys_), 1, figsize=(13, 3.4 * len(sys_) + 0.4), squeeze=False)
            pal = plt.get_cmap("tab10")
            for ax, s in zip(axs[:, 0], sys_):
                q = off[off.sv.str[0] == s].sort_values("sv")
                lab = [f"{v}\nk={int(k)}" if s == "R" and k == k else v for v, k in zip(q.sv, q.k)]
                blocks = sorted({b for b in q.get("block", pd.Series([""] * len(q))).fillna("")})
                col = [pal(blocks.index(b) % 10) for b in q.get("block", pd.Series([""] * len(q))).fillna("")]
                ax.bar(range(len(q)), q.offset_ns, yerr=q.sd_ns.fillna(0), color=col, capsize=2)
                if s == "G" and "offset_c1c_ns" in q and q.offset_c1c_ns.notna().any():   # bars = C1W (chosen)
                    ax.plot(range(len(q)), q.offset_c1c_ns, "o", mfc="white", mec="k", ms=5,
                            label="with C1C (C/A code) instead of C1W")
                elif s == "G" and "offset_c1w_ns" in q and q.offset_c1w_ns.notna().any():
                    ax.plot(range(len(q)), q.offset_c1w_ns, "o", mfc="white", mec="k", ms=5,
                            label="with C1W (P code) instead of C1C")
                if "offset_alt_ns" in q and q.offset_alt_ns.notna().any():
                    alt = Dd["receiver"].p1c1_alt.dropna().iloc[0] if "p1c1_alt" in Dd["receiver"] else "other"
                    ax.plot(range(len(q)), q.offset_alt_ns, "kD", ms=4, label=f"with the P1-C1 of the {alt}")
                    ax.legend(fontsize=7, loc="upper right")
                from matplotlib.patches import Patch
                if len(blocks) > 1:
                    ax.legend(handles=[Patch(color=pal(i % 10), label=b or "unknown") for i, b in enumerate(blocks)] +
                              ax.get_legend_handles_labels()[0], fontsize=7, ncol=min(6, len(blocks) + 1),
                              loc="lower right")
                ax.set_xticks(range(len(q)))
                ax.set_xticklabels(lab, fontsize=6)
                ax.axhline(0, c="k", lw=0.6)
                ax.grid(alpha=0.3, axis="y")
                ax.set_ylabel("ns")
                ax.set_title(f"{names[s]}: satellite median minus the day's receiver value (mean over days, bar = sd)"
                             + (" - channel inter-frequency biases" if s == "R" else
                                " - satellite DCB / P1-C1 consistency, coloured by block"), fontsize=9)
            fit = Dd["stats"].get("R", {}).get("ifb_fit")
            if fit and "R" in sys_:
                ax = axs[sys_.index("R"), 0].inset_axes([1.03, 0.08, 0.17, 0.84])
                q = off[off.sv.str[0] == "R"].dropna(subset=["k"])
                ax.plot(q.k, q.offset_ns, "o", c="#c62828", ms=3)
                kk = np.array([q.k.min(), q.k.max()], float)
                ax.plot(kk, fit["intercept_ns"] + fit["slope_ns_per_channel"] * kk, "k-", lw=0.8)
                ax.set_title(f"offset vs channel k\n{fit['slope_ns_per_channel']:+.2f} ns per k, "
                             f"rms {fit['rms_about_line_ns']:.2f} ns", fontsize=7)
                ax.set_xlabel("k", fontsize=7)
                ax.tick_params(labelsize=6)
                ax.grid(alpha=0.3)
            fig.suptitle(f"FO11 - {site} {o.year}: per-satellite offsets of the receiver DCB estimate", fontsize=10)
            fig.tight_layout()
            if fit and "R" in sys_:
                fig.subplots_adjust(right=0.82)
            save(fig, "FO11", "dcb_satellite_offsets")
    M = A.get("m3")
    if M is not None and len(M["table"]):
        T, ms = M["table"], M["stats"]["models"]
        fig, axs = plt.subplots(1, 2, figsize=(12.5, 4.8))
        ax = axs[0]
        pal = plt.get_cmap("tab10")
        gb = sorted({b for b in T[T.sys == "G"].block.fillna("")})
        for i, b in enumerate(gb):
            q = T[(T.sys == "G") & (T.block.fillna("") == b)]
            ax.plot(q.off_L26_ns, q.off_M3_ns, "o", c=pal(i % 10), ms=6, label=f"GPS {b or 'block ?'}")
        q = T[T.sys == "R"]
        if len(q):
            ax.plot(q.off_L26_ns, q.off_M3_ns, "^", c="#c62828", mfc="none", ms=6, label="GLONASS")
        if "M4" in ms:
            ax.plot(T.off_L26_ns, T.off_M4_ns, "k+", ms=5, label="M4 (same satellites)")
        lim = np.nanmax(np.abs(T[[c for c in T if c.startswith("off_")]].to_numpy(float))) * 1.1
        ax.plot([-lim, lim], [-lim, lim], "k-", lw=0.6)
        ax.set_xlim(-lim, lim)
        ax.set_ylim(-lim, lim)
        ax.set_xlabel("L2.6 offset (GIM-based) [ns]")
        ax.set_ylabel("layer-3 M3 offset (no GIM) [ns]")
        txt = "; ".join(f"{names[s_]} rms diff {M['stats'][s_]['M3']['rms_diff_ns']:.2f} ns, r = "
                        f"{M['stats'][s_]['M3']['corr']}" for s_ in ("G", "R") if s_ in M["stats"])
        ax.set_title("per-satellite offset about the satellites' mean\n" + txt, fontsize=8)
        ax.legend(fontsize=7)
        ax.grid(alpha=0.3)
        ax = axs[1]
        q = T[(T.sys == "R")].dropna(subset=["k"])
        if len(q):
            for col, mk, lab in (("off_L26_ns", "o", "L2.6"), ("off_M3_ns", "^", "M3"), ("off_M4_ns", "+", "M4")):
                if col in q:
                    ax.plot(q.k, q[col], mk, ms=6, mfc="none" if mk == "^" else None, label=lab)
                    b, a0 = np.polyfit(q.k.astype(float), q[col], 1)
                    kk = np.array([q.k.min(), q.k.max()], float)
                    ax.plot(kk, a0 + b * kk, "-", lw=0.8, c=ax.lines[-1].get_color())
                    ax.lines[-2].set_label(f"{lab}: {b:+.3f} ns per k")
            ax.legend(fontsize=7)
            ax.set_xlabel("GLONASS channel k")
            ax.set_ylabel("offset [ns]")
            ax.set_title("GLONASS: offset against the channel number", fontsize=8)
            ax.grid(alpha=0.3)
        fig.suptitle(f"FO12 - {site} {o.year}: per-satellite bias pattern, L2.6 (GIM) vs the layer-3 bias model "
                     f"({M['stats']['days']} days)", fontsize=10)
        fig.tight_layout()
        save(fig, "FO12", "m3_bias_check")
    S = A.get("sat")
    if S is not None and len(S):
        days = range(int(I.doy.min()), int(I.doy.max()) + 1)
        svs = sorted(S.sv.unique(), key=lambda v: (v[0] != "G", v))
        ng = sum(1 for v in svs if v[0] == "G")

        def heat(ax, fig, col, label, cmap, levels):
            P = S.pivot_table(index="sv", columns="doy", values=col).reindex(index=svs, columns=days)
            cm = ListedColormap(plt.get_cmap(cmap)(np.linspace(0, 1, len(levels) + 1)))
            cm.set_bad("white")
            im = ax.imshow(np.ma.masked_invalid(P.to_numpy(float)), aspect="auto", interpolation="nearest", cmap=cm,
                           norm=BoundaryNorm(levels, cm.N, extend="both"),
                           extent=(days[0] - 0.5, days[-1] + 0.5, len(svs) - 0.5, -0.5))
            ax.set_yticks(range(len(svs)))
            ax.set_yticklabels(svs, fontsize=5.5)
            if 0 < ng < len(svs):
                ax.axhline(ng - 0.5, c="r", lw=0.8)
            fig.colorbar(im, ax=ax, pad=0.01, label=label)

        def lv(col, step, lo=None, hi=None):
            v = S[col].dropna()
            if not len(v):
                return np.arange(0, 2, 1.0)
            a = np.floor((lo if lo is not None else v.quantile(0.02)) / step) * step
            b = np.ceil((hi if hi is not None else v.quantile(0.98)) / step) * step
            return np.arange(a, b + step / 2, step) if b > a else np.array([a, a + step])

        h = 0.12 * len(svs) + 1.5
        fig, axs = plt.subplots(2, 1, figsize=(13, 2 * h), sharex=True)
        heat(axs[0], fig, "S1_hi_mean", "S1 (dB-Hz)", "viridis", lv("S1_hi_mean", 1.0))
        heat(axs[1], fig, "S2_hi_mean", "S2 (dB-Hz)", "viridis", lv("S2_hi_mean", 1.0))
        axs[0].set_title(f"daily mean S1 above {HI_EL:g} deg per satellite (white = no data)", fontsize=9)
        axs[1].set_title(f"daily mean S2 above {HI_EL:g} deg per satellite", fontsize=9)
        axs[1].set_xlabel("day of year")
        fig.suptitle(f"FO8 - {site} {o.year}: SNR per satellite and day", fontsize=10)
        save(fig, "FO8", "snr_satellite_day")
        fig, axs = plt.subplots(2, 1, figsize=(13, 2 * h), sharex=True)
        heat(axs[0], fig, "noise5_phase_tecu", "TECU", "magma_r", lv("noise5_phase_tecu", 0.002, 0.0))
        heat(axs[1], fig, "noise5_code_tecu", "TECU", "magma_r", lv("noise5_code_tecu", 0.5, 0.0))
        axs[0].set_title(f"5-min noise of the phase TEC (std about a line in each 5-min window, el >= {MASK:g} deg, "
                         "daily mean)", fontsize=9)
        axs[1].set_title("5-min noise of the code TEC (same definition)", fontsize=9)
        axs[1].set_xlabel("day of year")
        fig.suptitle(f"FO9 - {site} {o.year}: 5-min noise per satellite and day", fontsize=10)
        save(fig, "FO9", "noise5_satellite_day")
