"""day_chain.py v1.0 (P3_01 Cell 1) - the frozen Phase-2 chain for ONE day, as functions (moved from the P2 cells).

  t_day0(year, doy)                      GPS seconds of the day's 00:00
  find_obs(data, year, doy)              observation file (raw .gz) or None
  decode(path)                           crx2_data.read_crx_obs -> GPS + GLONASS rows (t = GPS s), header info  [P2_03 C1]
  nav_day(nav_g, nav_r, T0)              screened records (nav_clean, policy_ok) of DOY-1..DOY+1, duplicates dropped [P2_02 C1]
  positions(df, nav_g, nav_r, val)       our ECEF positions at the observed epochs (Decision A)               [P2_02 C1]
  ipp350(xyz, rec)                       PyTECGg calculate_ipp (350 km): lat_ipp, lon_ipp, ele, azi           [P2_04 C1]
  combos(df, k_map)                      GF phase, GF code (TECU), MW (WL cycles) with the code pins          [P2_03 C1]
  detector_A(df, frozen, k_map, T0)      grids + MW noise model + slips.detect(method A) + levelling          [P2_04 C1]
  arc_table(A, G0, ELE, svs)             per-arc start/end, n, n_code, el_med, cut type at the start
  pyt_m0(...)                            PyTECGg calculate_tec / calculate_vertical_equivalent as a user calls them
  mw_qc(G0, A, meta)                     daily QC: MW quiet-epoch exceedance rate (> 5 sigma of the frozen model), LLI rate
"""
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

import crx2_data
import geom
import gnss_comb
import slips

__version__ = "1.0 (P3_01 Cell 1)"
NT = 2880
GPS_EPOCH = pd.Timestamp("1980-01-06")
GPS_UNIX = 315964800.0
GROUPS = {"GLONASS weak signal": ["R06", "R13", "R19", "R20"], "GLONASS L1-only": ["R10", "R23"]}
DET_A = dict(use_gf=False, use_lli=True)          # Phase-3 detector (user decision 2026-11-18 20:33)


def group_of(sv):
    sv = pd.Series(sv)
    g = np.where(sv.str[0] == "G", "GPS", "GLONASS")
    for name, lst in GROUPS.items():
        g = np.where(sv.isin(lst), name, g)
    return g


def t_day0(year, doy):
    return int(round((pd.Timestamp(f"{year}-01-01") + pd.Timedelta(days=doy - 1) - GPS_EPOCH).total_seconds()))


def find_obs(data, year, doy):
    folder = Path(data) / "observation"
    return next(iter(sorted(folder.glob(f"*{doy:03d}0.{year % 100:02d}[dD]*"))), None) if folder.exists() else None


# ------------------------------------------------------------------ observations
def decode(path):
    raw, info = crx2_data.read_crx_obs(path)
    df = raw[raw.sv.str[0].isin(["G", "R"])].copy()
    df["t"] = ((df.epoch - GPS_EPOCH).dt.total_seconds()).round().astype(np.int64)
    df = df.sort_values(["sv", "t"]).reset_index(drop=True)
    df["sys"] = df.sv.str[0]
    return df, info


def combos(df, k_map):
    f1, f2 = gnss_comb.freqs(df.sv, k_map)
    c1 = np.where(df.sys == "G", df.C1, df.P1).astype(float)              # code pins (2.01)
    gfp, gfc, _, mw_c = gnss_comb.combos(df.L1.to_numpy(float), df.L2.to_numpy(float), c1, df.P2.to_numpy(float), f1, f2)
    df["gf"], df["gf_code"], df["mw"] = gfp, gfc, mw_c
    return df


# ------------------------------------------------------------------ navigation and geometry
def nav_day(nav_g, nav_r, T0):
    """records of DOY-1 .. DOY+1 with policy_ok, one per (sv, t) - as P2_02 Cell 1 (window = (T0 - 1 d, T0 + 2 d))."""
    out = []
    for nv in (nav_g, nav_r):
        q = nv[(nv.t > T0 - 86400.0) & (nv.t < T0 + 2 * 86400.0)]
        q = q[q.policy_ok.astype(bool)].drop_duplicates(["sv", "t"]).reset_index(drop=True)
        out.append(q)
    return out


def positions(key, nav_g, nav_r, val):
    """key: DataFrame sv, t (observed epochs). Returns xyz (n, 3), and the record age dt (s)."""
    n = len(key)
    X, dt = np.full((n, 3), np.nan), np.full(n, np.nan)
    sysk = key.sv.str[0].to_numpy()
    for s_, nav_, fun in (("G", nav_g, geom.gps_positions), ("R", nav_r, geom.glo_positions)):
        m = sysk == s_
        if m.any() and len(nav_):
            xyz, idx, d = fun(nav_, key.sv[m], key.t[m].to_numpy(float), val[s_])
            X[m], dt[m] = xyz, d
    return X, dt


def ipp350(xyz, rec, h_ipp=350e3):
    """PyTECGg calculate_ipp on our positions (Decision A): lat_ipp, lon_ipp, ele, azi (rows with NaN position -> NaN)."""
    import polars as pl
    from pytecgg.context import GNSSContext
    from pytecgg.satellites import calculate_ipp
    ctx = GNSSContext(receiver_pos=tuple(rec), receiver_name="COTE", rinex_version="2.11", systems=["G", "R"], h_ipp=h_ipp)
    out = {c: np.full(len(xyz), np.nan) for c in ("lat_ipp", "lon_ipp", "ele", "azi")}
    ok = np.isfinite(xyz).all(1)
    if ok.any():
        ip = calculate_ipp(pl.DataFrame({"sat_x": xyz[ok, 0], "sat_y": xyz[ok, 1], "sat_z": xyz[ok, 2]}), ctx)
        for c in out:
            out[c][ok] = ip[c].to_numpy()
    return out, ctx


# ------------------------------------------------------------------ arcs (detector A)
def frozen_tables(frozen):
    d = frozen["detector_A"]
    nm = pd.DataFrame(d["mw_noise_model"])
    s1only = pd.DataFrame(d["mw_noise_vs_s1"])
    return nm, s1only, d["mw_step_sigma_WLcyc"], d["gf_step_sigma_TECU"]


def detector_A(df, frozen, k_map, T0):
    """P2_04 Cell 1 section 2 on the decoded day (df with gf, gf_code, mw, S1, LLI_L1, LLI_L2)."""
    nm, s1only, mw_sig, gf_sig = frozen_tables(frozen)
    svs = sorted(df.sv.unique())
    it = ((df.t - T0) // 30).astype(int).to_numpy()
    ok = (it >= 0) & (it < NT)
    isv = pd.Index(svs).get_indexer(df.sv)

    def grid(v, fill=np.nan):
        G = np.full((len(svs), NT), fill)
        G[isv[ok], it[ok]] = np.asarray(v, float)[ok]
        return G

    lli_bit0 = lambda v: (v >= 0) & ((np.clip(v, 0, None).astype(int) & 1) == 1)
    ev = lli_bit0(df.LLI_L1.fillna(-1)) & df.gf.notna() | lli_bit0(df.LLI_L2.fillna(-1)) & df.gf.notna()
    G0 = {"mw": grid(df.mw), "gf": grid(df.gf), "gfc": grid(df.gf_code), "lli": grid(ev.astype(float), 0.0) > 0}
    S1g = grid(df.S1)
    sys_row = np.array([s[0] for s in svs])
    f1, f2 = gnss_comb.freqs(pd.Series(svs), k_map)
    lam1, lam2 = gnss_comb.C / f1, gnss_comb.C / f2
    kap = f1 ** 2 * f2 ** 2 / (f1 ** 2 - f2 ** 2) / (gnss_comb.ALPHA * 1e16)
    meta = {"sys_row": sys_row, "gf_sig_q": dict(gf_sig), "lam1": lam1, "lam2": lam2, "kap": kap}
    TACQ = slips.t_acq_minutes(G0["mw"])
    m_ = np.isfinite(G0["mw"])
    SIGMW = np.full(G0["mw"].shape, np.nan)
    SIGMW[m_] = slips.mw_sigma(np.broadcast_to(sys_row[:, None], m_.shape)[m_], S1g[m_], TACQ[m_], nm, s1only, dict(mw_sig))
    G0["sig_mw"] = SIGMW
    P = dict(slips.DEFAULTS, **frozen["detector_A"].get("slips_overrides", {}))
    A = slips.detect(G0, meta, DET_A, P)
    n_dual = int((np.isfinite(G0["mw"]) & np.isfinite(G0["gf"])).sum())
    return dict(svs=svs, G0=G0, S1=S1g, A=A, meta=meta, sys_row=sys_row, kap=kap, isv=isv, it=it, inday=ok,
                n_dual=n_dual, n_cut=int((A["events"].decision == "cut").sum()),
                n_repair=int((A["events"].decision == "repair").sum()),
                pct_levelled=100 * A["valid"].sum() / max(n_dual, 1), P=P)


def arc_table(det, ELE):
    """one row per valid arc (P2_04 Cell 1 section 5) + the cut type at the arc start."""
    A, G0, svs = det["A"], det["G0"], det["svs"]
    cuts = set(zip(A["events"].row[A["events"].decision == "cut"], A["events"].j[A["events"].decision == "cut"]))
    have = np.isfinite(G0["mw"]) & np.isfinite(G0["gf"])
    rows = []
    for a in np.unique(A["arc"][A["valid"]]):
        msk = A["arc"] == a
        r_ = int(np.flatnonzero(msk.any(1))[0])
        jj = np.flatnonzero(msk[r_])
        j0 = int(jj[0])
        if (r_, j0) in cuts:
            kind = "WL cut"
        elif have[r_, max(0, j0 - 20):j0].any():
            kind = "gap"
        else:
            kind = "acquisition"
        el = ELE[msk]
        rows.append({"arc": f"{svs[r_]}_{a:04d}", "sv": svs[r_], "row": r_, "j0": j0, "j1": int(jj[-1]), "n": len(jj),
                     "n_code": int(np.isfinite(G0["gfc"][msk]).sum()),
                     "el_med": float(np.nanmedian(el)) if np.isfinite(el).any() else np.nan,
                     "el_max": float(np.nanmax(el)) if np.isfinite(el).any() else np.nan, "start_type": kind})
    AB = pd.DataFrame(rows, columns=["arc", "sv", "row", "j0", "j1", "n", "n_code", "el_med", "el_max", "start_type"])
    AB["group"] = group_of(AB.sv) if len(AB) else []
    return AB


def mw_qc(det, k_alarm=5.0, nbr=5, near_cut=10):
    """MW quiet-epoch exceedance: |MW step| / sigma_MW(S1, t_acq) > k_alarm at epochs without LLI bit 0 within +-nbr
    and farther than near_cut epochs from an accepted cut/repair (the frozen DOY-077 noise model is honest if the rate
    stays near its DOY-077 value). Also LLI bit-0 epochs per 1000 dual-frequency epochs."""
    G0, A, P = det["G0"], det["A"], det["P"]
    valid = np.isfinite(G0["mw"]) & np.isfinite(G0["gf"])
    st = slips.step_mw(np.where(valid, G0["mw"], np.nan), P["n_mw"], P["nmin"])
    z = np.abs(st) / G0["sig_mw"]
    L = G0["lli"].astype(float)
    k = 2 * nbr + 1
    Ln = pd.DataFrame(L.T).rolling(k, center=True, min_periods=1).max().to_numpy().T > 0
    C = np.zeros(L.shape)
    E = A["events"]
    for r_, j_ in zip(E.row[E.decision != "keep"], E.j[E.decision != "keep"]):
        C[int(r_), max(0, int(j_) - near_cut):int(j_) + near_cut + 1] = 1
    q = valid & np.isfinite(z) & ~Ln & (C == 0)
    out = {"mw_quiet_epochs": int(q.sum()), "mw_exceed_pct": 100 * float((z[q] > k_alarm).mean()) if q.any() else np.nan,
           "lli_bit0_per_1000": 1000 * float((G0["lli"] & valid).sum()) / max(int(valid.sum()), 1)}
    for s_ in ("G", "R"):
        qs = q & (det["sys_row"] == s_)[:, None]
        out[f"mw_exceed_pct_{s_}"] = 100 * float((z[qs] > k_alarm).mean()) if qs.any() else np.nan
    return out


# ------------------------------------------------------------------ PyTECGg baseline (M0 as a user calls it)
def pyt_m0(det, IPP, ctx, T0, el_mask=10.0, systems=("G", "R"), deg=3, batch=30):
    """P2_04 Cell 1 run(): calculate_tec on levelled arcs with el >= mask; returns arc biases (Series by arc id),
    the bias grid, and PyTECGg's per-batch VEq (Series by GPS second of the batch centre)."""
    import polars as pl
    from pytecgg.tec_calibration import calculate_tec, calculate_vertical_equivalent
    A, svs, sys_row = det["A"], det["svs"], det["sys_row"]
    LAT, LON, ELE, AZI = IPP
    lev = A["lev"]
    have = np.isfinite(lev) & np.isfinite(ELE)
    m = have & np.isin(sys_row, systems)[:, None]
    if el_mask is not None:
        m &= ELE >= el_mask
    r, j = np.nonzero(m)
    EP = (np.datetime64("1980-01-06T00:00:00", "us") + (T0 + 30 * np.arange(NT)).astype("timedelta64[s]"))
    arc_id = np.array([f"{svs[a]}_{b:04d}" for a, b in zip(r, A["arc"][r, j])], dtype=object)
    fr = pl.DataFrame({"epoch": pl.Series("epoch", EP[j]), "sv": np.array(svs, dtype=object)[r].tolist(),
                       "id_arc_valid": arc_id.tolist(), "gflc_levelled": lev[r, j], "ele": ELE[r, j],
                       "azi": AZI[r, j], "lat_ipp": LAT[r, j], "lon_ipp": LON[r, j]})
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        out = calculate_tec(fr, ctx, max_polynomial_degree=deg, batch_size_epochs=batch)
        vq = calculate_vertical_equivalent(out, ctx, max_polynomial_degree=deg, batch_size_epochs=batch)
    B = pd.Series(out["bias"].cast(pl.Float64).to_numpy(), index=out["id_arc_valid"].to_list()).groupby(level=0).first()
    vp = vq.select("epoch", "veq").unique().sort("epoch")
    vt = np.round(vp["epoch"].dt.epoch("us").to_numpy() / 1e6 - GPS_UNIX).astype(np.int64)
    return B, pd.Series(vp["veq"].to_numpy(), index=vt)
