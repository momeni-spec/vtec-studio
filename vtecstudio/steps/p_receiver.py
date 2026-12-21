"""P3_04_C2 - receiver DCB of the station through the period, against CODE and the neighbouring GIM stations.

General version of the P3_04 notebook (written for COTE with MCM4 as the neighbour). For any station:
  - the station's daily receiver DCB (P1-P2, ns) from four independent routes:
      M3  layer-3 satellite biases, each day alone (no GIM)          M4  layer-3 product biases (31-day prior)
      L2.6  levelled code minus the GIM slant TEC (Station check)      CODE  the GIM AUX value of this station, if any
    M3 / M4 are converted with the same satellite DCB as L2.6 (stationchar.model_receiver_rows) and averaged over
    the satellites of the day;
  - the CODE receiver DCB of the nearest stations in the GIM AUX block (IGS positions), as departures from their
    median: a wander common to them is CODE's (a TEC error moved into the bias), not the station's;
  - the station's daily mean (VEq M4 - GIM) from the product, to see whether it follows that wander.
Outputs (outputs/P3_04): receiver_dcb_daily_<year>.csv, neighbours_<year>.csv, summary_<year>.json; figure F01.
Needs the Station check (L2.6 tables) of the same station and year, and the M4 product of the period.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .. import figio, globalprod, stationprod, workspace as ws
from ..registry import implements

NAMES = {"G": "GPS", "R": "GLONASS"}
DATA = Path(__file__).resolve().parent.parent / "data" / "igs_stations.csv"


def _gc_km(lat1, lon1, lat2, lon2):
    p1, p2, dl = map(np.radians, (lat1, lat2, np.asarray(lon2) - lon1))
    c = np.sin(p1) * np.sin(p2) + np.cos(p1) * np.cos(p2) * np.cos(dl)
    return 6371.0 * np.arccos(np.clip(c, -1, 1))


def neighbours(aux: pd.DataFrame, site: str, lat: float, lon: float, n: int, max_km: float) -> pd.DataFrame:
    """The n nearest GIM AUX stations (GPS lines, within max_km), with distance; positions from the IGS list."""
    st = aux[(aux.kind == "station") & (aux.sys == "G")].station.str.upper().str[:4].unique()
    igs = pd.read_csv(DATA, comment="#")
    igs["code"] = igs.name9.str[:4].str.upper()
    igs = igs.drop_duplicates("code").set_index("code")
    rows = [{"station": c, "lat": igs.lat[c], "lon": igs.lon[c]} for c in st if c in igs.index and c != site]
    N = pd.DataFrame(rows)
    if N.empty:
        return N
    N["dist_km"] = _gc_km(lat, lon, N.lat, N.lon)
    return N[N.dist_km <= max_km].sort_values("dist_km").head(n).reset_index(drop=True)


def gps_code_columns(D: pd.DataFrame, R: pd.DataFrame, choice: str = "station"):
    """GPS receiver DCB in both code conventions. M3 / M4 (the product, C1C = C/A code) and L2.6 give the C1C value;
    the C1W (P code, P1-P2, the convention of the CODE GIM AUX values) value of a model = its C1C value minus the
    receiver's own C1C - C1W difference of that day measured by L2.6. Columns added (nothing removed):
    L26_c1c_ns, L26_c1w_ns, rx_c1c_minus_c1w_ns, M3_c1w_ns, M4_c1w_ns, gps_l1_code. choice: 'station' (as chosen in
    the Station check, column gps_l1_code of the L2.6 table), 'C1C' or 'C1W' = the code of the main columns
    L26_ns / M3_ns / M4_ns of the GPS rows; with C1W their C1C values stay in M3_c1c_ns / M4_c1c_ns."""
    R = R.copy()
    c1c = R.ours_c1c_ns.fillna(R.ours_ns) if "ours_c1c_ns" in R else R.ours_ns
    if "gps_l1_code" in R:                      # a C1W row of the L2.6 table holds C1W in ours_ns
        c1c = np.where(R.gps_l1_code.eq("C1W") & ("ours_c1c_ns" not in R), np.nan, c1c)
    R["L26_c1c_ns"] = c1c
    R["L26_c1w_ns"] = R.ours_c1w_ns if "ours_c1w_ns" in R else np.nan
    D = D.merge(R[["doy", "sys", "L26_c1c_ns", "L26_c1w_ns"]], on=["doy", "sys"], how="left")
    D["rx_c1c_minus_c1w_ns"] = np.where(D.sys == "G", D.L26_c1c_ns - D.L26_c1w_ns, np.nan)
    for m in ("M3", "M4"):
        if f"{m}_ns" in D:
            D[f"{m}_c1w_ns"] = D[f"{m}_ns"] - D.rx_c1c_minus_c1w_ns
    want = choice.upper()
    if want == "STATION":
        g = R[R.sys == "G"]
        want = "C1W" if "gps_l1_code" in g and g.gps_l1_code.eq("C1W").any() else "C1C"
    D["gps_l1_code"] = np.where(D.sys == "G", "C1C", "")
    if want != "C1W":
        return D, ""
    g = (D.sys == "G") & D.rx_c1c_minus_c1w_ns.notna()
    if not g.any():
        return D, "GPS receiver DCB: C1W chosen, but L2.6 has no C1W value (no P code on L1 in the files) - C1C kept"
    for m in ("M3", "M4"):
        if f"{m}_ns" in D:
            D[f"{m}_c1c_ns"] = D[f"{m}_ns"]
            D.loc[g, f"{m}_ns"] = D.loc[g, f"{m}_c1w_ns"]
    D["L26_c1c_main_ns"] = D.L26_ns
    D.loc[g, "L26_ns"] = D.loc[g, "L26_c1w_ns"]
    D.loc[g, "gps_l1_code"] = "C1W"
    shift = float(D.loc[g, "rx_c1c_minus_c1w_ns"].mean())
    return D, (f"GPS receiver DCB in the C1W (P code, P1-P2) convention, as the CODE values: M3 / M4 shifted by the "
               f"receiver's own C1C - C1W difference from L2.6 (mean {shift:+.2f} ns, {int(g.sum())} days); the C1C "
               f"values stay in M3_c1c_ns / M4_c1c_ns / L26_c1c_ns")


def drop_corrupt_m3(Q: pd.DataFrame, root, y: int, log=print) -> pd.DataFrame:
    """v0.22.8 (WTZZ 2024: GLONASS M3 receiver DCB +11.02 / day-to-day sd 211 ns from R19 DOY 109, b_M3 -176768 TECU):
    the M3 value of a satellite-day with a corrupt arc (outputs/P3_02/m4/corrupt_arcs_<y>.csv, the check before M4)
    is left out of the daily mean. M4 already left those arcs out."""
    f = Path(root) / "outputs" / "P3_02" / "m4" / f"corrupt_arcs_{y}.csv"
    if "rec_M3_ns" not in Q or not f.exists():
        return Q
    try:
        F = pd.read_csv(f)
    except (OSError, ValueError):
        return Q
    F = F[F.action == "remove"]
    bad = set(zip(F.doy.astype(int), F.sv.astype(str)))
    k = np.array([(int(d), str(s)) in bad for d, s in zip(Q.doy, Q.sv)], bool)
    if k.any():
        Q = Q.copy()
        Q.loc[k, "rec_M3_ns"] = np.nan
        log(f"M3 receiver DCB: {int(k.sum())} satellite-day(s) with a corrupt arc left out of the daily mean ("
            + ", ".join(sorted({f"DOY {int(d):03d} {s}" for d, s in zip(Q.doy[k], Q.sv[k])})[:12]) + ")")
    return Q


@implements("P3_04_C2")
def receiver_period(ctx):
    o = ctx.options("P3_04_C2")
    site = ctx.recipe.site.upper()
    y = ctx.years()[0]
    root = ctx.year_root(y)
    out = root / "outputs" / "P3_04"
    out.mkdir(parents=True, exist_ok=True)
    tab = stationprod.root(ctx.out_dir, site, y) / "tables"
    fs, fr = tab / f"L2_6_receiver_dcb_per_satellite_{y}.csv", tab / f"L2_6_receiver_dcb_{y}.csv"
    if not fs.exists() or not fr.exists():
        raise RuntimeError(f"needs the Station check of {site} {y} with L2.6 (receiver DCB): run it first")
    doys = set(ws.doys_of(ctx.recipe, y))
    S = pd.read_csv(fs)
    S = S[S.doy.isin(doys)]
    from .. import stationchar as sc
    days_dir = ctx.cache_root(y) / "outputs" / "P3_01" / "days"        # v0.22.19 (N10): this run's configuration
    Q = sc.model_receiver_rows(ctx.out_dir, site, y, S, m4_dir=root / "outputs" / "P3_02" / "m4", days_dir=days_dir)
    if Q is None:
        raise RuntimeError(f"no bias file of 4 · VTEC products for these days in {days_dir} (the daily processing "
                           "must have run)")
    Q = drop_corrupt_m3(Q, root, y, ctx.log)
    R = pd.read_csv(fr)
    R = R[R.doy.isin(doys)]
    ms = [m for m in ("M3", "M4") if f"rec_{m}_ns" in Q and Q[f"rec_{m}_ns"].notna().any()]
    D = Q.groupby(["doy", "sys"]).agg(n_sat=("sv", "nunique"), **{f"{m}_ns": (f"rec_{m}_ns", "mean") for m in ms}
                                      ).reset_index()
    D = D.merge(R[["doy", "sys", "ours_ns", "gim_aux_ns"]].rename(columns={"ours_ns": "L26_ns", "gim_aux_ns": "CODE_ns"}),
                on=["doy", "sys"], how="left")
    D, code_note = gps_code_columns(D, R, str(o.get("gps_l1_code", "station")))
    if code_note:
        ctx.log(code_note)
    # daily mean (VEq M4 - GIM) of the product
    fin = root / "outputs" / "FINAL"
    off = {}
    for d in sorted(doys):
        f = fin / f"{site}_{y}{d:03d}_veq.csv"
        if f.exists():
            V = pd.read_csv(f, usecols=lambda c: c in ("veq_M4_mslm", "gim"))
            if {"veq_M4_mslm", "gim"} <= set(V):
                off[d] = float((V.veq_M4_mslm - V.gim).mean())
    D["M4_minus_gim_tecu"] = D.doy.map(off)
    # neighbours in the GIM AUX block
    lat, lon = float(ctx.profile.get("latitude_deg", np.nan)), float(ctx.profile.get("longitude_deg", np.nan))
    fa = globalprod.root(ctx.out_dir, y) / "tables" / f"L1_6_gim_aux_dcb_{y}.csv.gz"
    NB, W = pd.DataFrame(), pd.DataFrame()
    if fa.exists() and math.isfinite(lat):
        A = pd.read_csv(fa)
        A = A[(A.centre == "COD") & A.doy.isin(doys)]
        NB = neighbours(A, site, lat, lon, int(o.get("n_neighbours", 4)), float(o.get("max_km", 2000)))
        if len(NB):
            a = A[(A.kind == "station") & (A.sys == "G")].assign(code=lambda x: x.station.str.upper().str[:4])
            W = a[a.code.isin(NB.station)].pivot_table(index="doy", columns="code", values="bias_ns")
            W = W - W.median()                              # departures from each station's own median
            NB["days"] = NB.station.map(W.notna().sum()).fillna(0).astype(int)
            NB["sd_ns"] = NB.station.map(W.std()).round(3)
    D.round(4).to_csv(out / f"receiver_dcb_daily_{y}.csv", index=False)
    if len(NB):
        NB.round(3).to_csv(out / f"neighbours_{y}.csv", index=False)
        W.round(3).to_csv(out / f"neighbours_dcb_wander_{y}.csv")
    summ = {"days": int(D.doy.nunique()), "models": ms, "neighbours": NB.to_dict("records") if len(NB) else []}
    for s_, g in D.groupby("sys"):
        e = {f"{c}_mean_ns": round(float(g[c].mean()), 2) for c in [f"{m}_ns" for m in ms] + ["L26_ns", "CODE_ns"]
             if c in g and g[c].notna().any()}
        e.update({f"{c}_day_sd_ns": round(float(g[c].std()), 2) for c in [f"{m}_ns" for m in ms] + ["L26_ns", "CODE_ns"]
                  if c in g and g[c].notna().sum() > 2})
        summ[s_] = e
        ctx.log(f"{NAMES.get(s_, s_)} receiver DCB over {g.doy.nunique()} days (mean / day-to-day sd, ns): " + ", ".join(
            f"{c[:-3]} {e[c + '_mean_ns']:+.2f} / {e.get(c + '_day_sd_ns', float('nan')):.2f}"
            for c in [f"{m}_ns" for m in ms] + ["L26_ns", "CODE_ns"] if c + "_mean_ns" in e))
    if len(W) and off:
        c = pd.concat([W.mean(axis=1).rename("w"), pd.Series(off, name="o")], axis=1).dropna()
        if len(c) > 4:
            summ["corr_offset_vs_neighbour_wander"] = round(float(c.corr().iloc[0, 1]), 3)
            ctx.log(f"neighbours {', '.join(NB.station)}: correlation of the daily (M4 - GIM) with their mean DCB "
                    f"wander r = {summ['corr_offset_vs_neighbour_wander']:+.2f} ({len(c)} days)")
    (out / f"summary_{y}.json").write_text(json.dumps(summ, indent=1, default=str), encoding="utf-8")
    nfig = 0
    if ctx.wants_figure("F01"):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        systems = [s_ for s_ in ("G", "R") if s_ in set(D.sys)]
        nrow = len(systems) + (1 if len(W) else 0)
        fig, axs = plt.subplots(nrow, 1, figsize=(12, 3.2 * nrow), sharex=True, squeeze=False)
        axs = axs[:, 0]
        sty = {"M3_ns": ("M3 (each day alone, no GIM)", "tab:orange", "o-"), "M4_ns": ("M4 (product)", "k", "s-"),
               "L26_ns": ("L2.6 (levelled code - GIM)", "tab:blue", "^-"), "CODE_ns": ("CODE GIM AUX", "tab:green", "D--")}
        for ax, s_ in zip(axs, systems):
            g = D[D.sys == s_].sort_values("doy")
            for c, (lab, col, mk) in sty.items():
                if c in g and g[c].notna().any():
                    ax.plot(g.doy, g[c], mk, c=col, ms=3, lw=0.9, label=f"{lab}: mean {g[c].mean():+.2f} ns")
            ax.set_ylabel(f"{NAMES[s_]} receiver DCB (ns)" + (
                f"\n{g.gps_l1_code.iloc[0]} - P2" if s_ == "G" and "gps_l1_code" in g and len(g) else ""))
            ax.grid(alpha=0.3)
            ax.legend(fontsize=7, ncol=2)
        if len(W):
            ax = axs[-1]
            for c in W:
                dk = float(NB.set_index("station").dist_km.get(c, np.nan))
                ax.plot(W.index, W[c], ".-", lw=0.7, ms=3, label=f"{c} ({dk:.0f} km)")
            ax.set_ylabel("neighbours: CODE DCB\n- own median (ns)")
            ax.grid(alpha=0.3)
            if off:
                a2 = ax.twinx()
                ss = pd.Series(off).sort_index()
                a2.plot(ss.index, ss.values, "k-", lw=1.4, label=f"{site} daily mean VEq M4 - GIM")
                a2.set_ylabel("M4 - GIM (TECU)")
                a2.legend(fontsize=7, loc="upper right")
            ax.legend(fontsize=7, ncol=4, loc="upper left")
        axs[-1].set_xlabel(f"day of year {y}")
        fig.suptitle(f"F01 - {site} {y}: receiver DCB through the period (four routes) and the neighbouring GIM "
                     "stations", fontsize=11)
        fig.tight_layout()
        fdir = root / "outputs" / "FIGURES"
        fdir.mkdir(parents=True, exist_ok=True)
        figio.save(fig, fdir / f"F01_P3_04_receiver_dcb_{site}_{y}", figio.formats(ctx.recipe), int(ctx.recipe.dpi or 300))
        plt.close(fig)
        nfig = 1
        ctx.log(f"figure F01_P3_04_receiver_dcb_{site}_{y}")
    return {"days": summ["days"], "figures": nfig}
