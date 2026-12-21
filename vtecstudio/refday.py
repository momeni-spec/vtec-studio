"""Layer 2 part L2.8 - reference-day figures for any station (general version of the notebooks P2_01 ... P2_04).

Built from the decoded day (layer 2 cache), the layer-1 orbits and the station's own values; nothing COTE-specific.
This module holds P2_01 "observables and combinations":
  F15   raw pseudorange P2 per satellite over the day
  F16   code TEC (GPS kappa (P2 - C1), GLONASS kappa (P2 - P1)), uncalibrated
  F17   phase TEC kappa (lam1 L1 - lam2 L2), arbitrary offset per arc
  F08   one pass per system: code TEC, phase TEC levelled to the code (arc mean), elevation on the right axis
  F21   codes C1 (GLONASS C1 or P1) and P2 in a short window
  F24a  carrier phases L1 and L2 (cycles) in the same window
  F24b  signal strength S1 and S2 in the same window
  F21c  receiver-clock jump test over the whole day, with a positive control (synthetic 1-ms jumps on a copy)
The satellites shown are the n with most epochs (whole day for F15-F17, window for F21/F24); same colours across
the figures of one system.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

CODE = 1
C_LIGHT = 299792458.0
OPT = {"n_sv": 7, "win_start_h": 12.0, "win_len_h": 2.0, "max_gap_s": 120, "pass_min_el": 35.0, "pass_low_el": 15.0,
       "min_arc": 60, "el_split": (20.0, 40.0), "jump_min_m": 1000.0, "min_sats": 4, "code1_glo": "C1"}
NAMES = {"G": "GPS", "R": "GLONASS"}


def choose_day(I: pd.DataFrame, S: pd.DataFrame | None, kp: dict | None = None, year: int | None = None):
    """automatic reference day among the complete days (>= 98 % of the epochs): the geomagnetically quietest
    (lowest daily Kp sum, GFZ), ties broken by the lowest median 5-min phase noise (L2.5). Without Kp: the lowest
    phase noise - which can pick a negative-storm-phase day (low TEC = low noise), hence Kp first.
    Returns (doy, reason)."""
    full = I[I.complete_pct >= 98].doy.astype(int).tolist() or I.doy.astype(int).tolist()
    noise = {}
    if S is not None and len(S) and "noise5_phase_tecu" in S:
        noise = S[S.doy.isin(full)].groupby("doy").noise5_phase_tecu.median().dropna().to_dict()
    if kp is None and year is not None:
        from . import storm
        kp = storm.daily_kp_sum(year)
    k = {d: kp[d] for d in full if kp and d in kp}
    if k:
        d = min(k, key=lambda x: (k[x], noise.get(x, 9e9)))
        return int(d), _why(I, d, k[d])
    if noise:
        d = min(noise, key=noise.get)
        return int(d), ("complete day with the lowest 5-min phase noise - Kp could not be read (no internet and not "
                        "stored yet?), so this may be a storm-recovery day: run L2.8 again with internet")
    return int(full[0]), "first complete day"


DISTURBED_KP_SUM = 20.0   # v0.22.23: a daily Kp sum from this value on is called disturbed (8 values, mean Kp >= 2.5)


def _why(I: pd.DataFrame, d: int, ksum: float) -> str:
    """reason text of the automatic reference day. v0.22.23 (HYDE 2026, one day = DOY 019, Kp sum 26.7 = G4 storm):
    'quietest complete day' was written for the only day of the period, which was neither quiet nor complete."""
    row = I[I.doy.astype(int) == int(d)]
    pct = float(row.complete_pct.iloc[0]) if len(row) and "complete_pct" in row else 100.0
    only = I.doy.nunique() == 1
    txt = (f"the only day of the period (daily Kp sum {ksum:.1f}, GFZ)" if only else
           f"geomagnetically quietest complete day (daily Kp sum {ksum:.1f}, GFZ)" if pct >= 98 else
           f"geomagnetically quietest day (daily Kp sum {ksum:.1f}, GFZ)")
    if pct < 98:
        txt += f"; not complete ({pct:.1f} % of the epochs)"
    if ksum >= DISTURBED_KP_SUM:
        txt += (" - a DISTURBED day, not quiet: the reference-day figures show storm conditions"
                + (" (no quieter day in the period)" if not only else ""))
    return txt


def _hours(t, T0):
    return (np.asarray(t, float) - T0) / 3600.0


def _gap_nan(x, y, gap_h):
    """break the line at gaps: insert NaN where x jumps by more than gap_h"""
    x, y = np.asarray(x, float), np.asarray(y, float)
    if len(x) < 2:
        return x, y
    cut = np.flatnonzero(np.diff(x) > gap_h)
    return np.insert(x, cut + 1, np.nan), np.insert(y, cut + 1, np.nan)


def load_day(path, d, year, orb, rx, kmap, dc):
    """decoded day (cache) + combinations + elevation/azimuth + wavelengths + continuous arcs."""
    from . import globalprod as gp, legacy, stationchar as sc
    (gc,) = legacy.load("gnss_comb")
    T0 = gp.gps_seconds(date(year, 1, 1) + pd.Timedelta(days=d - 1))
    df, info = dc.decode(path)
    df = df[(df.t >= T0) & (df.t < T0 + 86400) & df.sys.isin(["G", "R"])].reset_index(drop=True)
    df = dc.combos(df, kmap)
    rx = np.asarray(rx, float)
    df["el"], df["az"] = sc._geom_rows(df, orb, rx, T0)
    f1, f2 = gc.freqs(df.sv, kmap)
    df["lam1"], df["lam2"] = C_LIGHT / f1, C_LIGHT / f2
    df["h"] = _hours(df.t, T0)
    q = df[df.gf.notna()]
    df["arc"] = np.nan
    df.loc[q.index, "arc"] = np.cumsum(sc.arc_breaks(q, OPT["max_gap_s"]))
    return df, info, T0


def _pick(df, sys_, n, rows=None):
    q = df[df.sys == sys_] if rows is None else rows[rows.sys == sys_]
    return sorted(q.sv.value_counts().head(n).index)


def _colors(svs):
    import matplotlib.pyplot as plt
    cm = plt.get_cmap("tab10")
    return {sv: cm(i % 10) for i, sv in enumerate(svs)}


def _series_fig(df, col, scale, ylabel, title, fid, name, site, year, d, save, ylim_q=(1, 99)):
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 2, figsize=(13, 4.4), sharey=False)
    for ax, s in zip(axs, ("G", "R")):
        svs = _pick(df, s, OPT["n_sv"])
        col_ = _colors(svs)
        vals = []
        for sv in svs:
            q = df[(df.sv == sv) & df[col].notna()]
            x, y = _gap_nan(q.h, q[col].to_numpy(float) * scale, OPT["max_gap_s"] / 3600)
            ax.plot(x, y, lw=0.9, c=col_[sv], label=sv)
            vals.append(q[col].to_numpy(float) * scale)
        v = np.concatenate(vals) if vals else np.array([])
        v = v[np.isfinite(v)]
        if ylim_q and len(v) > 10:
            lo, hi = np.percentile(v, ylim_q)
            pad = 0.08 * (hi - lo if hi > lo else 1)
            ax.set_ylim(lo - pad, hi + pad)
        ax.set_xlim(0, 24)
        ax.set_xticks(range(0, 25, 3))
        ax.set_xlabel("time (h, GPST)")
        ax.set_title(NAMES[s], fontsize=9)
        ax.grid(alpha=0.3)
        ax.legend(ncol=4, fontsize=7, frameon=False, loc="upper center")
    axs[0].set_ylabel(ylabel)
    fig.suptitle(f"{fid} - {title} - {site}, {year} DOY {d:03d}", fontsize=10)
    save(fig, fid, name)


def _passes(df):
    """one long pass per system: maximum elevation >= pass_min_el, preferably starting or ending low; longest."""
    a = df[df.arc.notna() & df.el.notna()]
    P = a.groupby(["sys", "sv", "arc"]).agg(n=("t", "size"), el_max=("el", "max"), el_min=("el", "min"),
                                            t0=("t", "min"), t1=("t", "max")).reset_index()
    P = P[P.n >= OPT["min_arc"]]
    out = []
    for s, q in P.groupby("sys"):
        q2 = q[q.el_max >= OPT["pass_min_el"]]
        q2 = q2 if len(q2) else q
        q3 = q2[q2.el_min <= OPT["pass_low_el"]]
        q3 = q3 if len(q3) else q2
        out.append(q3.sort_values("n").iloc[-1])
    return pd.DataFrame(out)


def p2_01(df, info, T0, site, year, d, save, log) -> dict:
    """the eight P2_01 figures; returns tables (passes, clock test, jumps, control)."""
    import matplotlib.pyplot as plt
    res = {}
    _series_fig(df, "P2", 1e-7, "P2 pseudorange (10$^7$ m)", "raw pseudorange P2", "F15", "raw_P2", site, year, d, save,
                ylim_q=None)
    _series_fig(df, "gf_code", 1.0, "code TEC (TECU, uncalibrated)", "TEC from pseudoranges", "F16", "code_tec",
                site, year, d, save)
    _series_fig(df, "gf", 1.0, "phase TEC (TECU, uncalibrated)", "TEC from carrier phases", "F17", "phase_tec",
                site, year, d, save)
    # F08 - one pass per system
    P = _passes(df)
    rows = []
    if len(P):
        fig, axs = plt.subplots(1, len(P), figsize=(6.5 * len(P), 4.4), squeeze=False)
        for ax, r in zip(axs[0], P.itertuples()):
            q = df[(df.sv == r.sv) & (df.arc == r.arc)]
            dd = (q.gf_code - q.gf).dropna()
            off = float(dd.mean())
            lev = q.gf + off
            ax.plot(q.h, q.gf_code, ".", ms=2, c="0.55", label="code TEC")
            ax.plot(q.h, lev, "-", c="#c62828", lw=1.3, label="phase TEC levelled to the code (arc mean)")
            ax.set_xlabel("time (h, GPST)")
            ax.set_ylabel("relative TEC (TECU, uncalibrated)")
            ax2 = ax.twinx()
            ax2.plot(q.h, q.el, c="tab:blue", lw=0.8, alpha=0.7)
            ax2.set_ylabel("elevation (deg)", color="tab:blue")
            ax2.set_ylim(0, 90)
            res_ = q.gf_code - lev
            lo, hi = OPT["el_split"]
            rs = lambda v: 1.4826 * float(np.nanmedian(np.abs(v - np.nanmedian(v)))) if np.isfinite(v).sum() > 5 \
                else np.nan
            row = {"sys": r.sys, "sv": r.sv, "epochs": int(r.n), "el_min": round(r.el_min, 1),
                   "el_max": round(r.el_max, 1), "level_tecu": round(off, 2),
                   f"spread_below_{lo:g}deg_tecu": round(rs(res_[q.el < lo].to_numpy(float)), 2),
                   f"spread_above_{hi:g}deg_tecu": round(rs(res_[q.el > hi].to_numpy(float)), 2)}
            rows.append(row)
            ax.set_title(f"{NAMES[r.sys]} pass {r.sv}, elevation {max(r.el_min, 0):.0f}-{r.el_max:.0f} deg; code - "
                         f"phase spread {row[f'spread_below_{lo:g}deg_tecu']} TECU below {lo:g} deg, "
                         f"{row[f'spread_above_{hi:g}deg_tecu']} above {hi:g}", fontsize=8)
            ax.legend(fontsize=7, loc="upper left")
            ax.grid(alpha=0.3)
        fig.suptitle(f"F08 - code and phase TEC along one pass - {site}, {year} DOY {d:03d}", fontsize=10)
        fig.tight_layout()
        save(fig, "F08", "code_phase_pass")
    res["passes"] = pd.DataFrame(rows)
    # F21 / F24a / F24b - short window
    W0, W1 = OPT["win_start_h"], OPT["win_start_h"] + OPT["win_len_h"]
    W = df[(df.h >= W0) & (df.h < W1)].copy()
    W["code1"] = np.where(W.sys == "G", W.C1, W[OPT["code1_glo"]] if OPT["code1_glo"] in W else W.C1).astype(float)
    svs = {s: _pick(W, s, OPT["n_sv"]) for s in ("G", "R")}

    def pair_fig(a, b, scale, ylabel, title, fid, name, labs):
        fig, axs = plt.subplots(1, 2, figsize=(13, 4.4))
        for ax, s in zip(axs, ("G", "R")):
            col_ = _colors(svs[s])
            for sv in svs[s]:
                q = W[W.sv == sv]
                for c_, ls in ((a, "-"), (b, "--")):
                    x, y = _gap_nan(q.h, q[c_].to_numpy(float) * scale, OPT["max_gap_s"] / 3600)
                    ax.plot(x, y, ls, lw=0.9, c=col_[sv], label=sv if ls == "-" else None)
            ax.set_xlim(W0, W1)
            ax.set_xlabel(f"time (h, GPST), {year} DOY {d:03d}")
            ax.set_title(f"{NAMES[s]}: {labs[s][0]} (solid), {labs[s][1]} (dashed)", fontsize=9)
            ax.grid(alpha=0.3)
            ax.legend(ncol=4, fontsize=7, frameon=False)
        axs[0].set_ylabel(ylabel)
        fig.suptitle(f"{fid} - {title} - {site}, {W0:g}-{W1:g} h", fontsize=10)
        save(fig, fid, name)
    g1 = OPT["code1_glo"]
    pair_fig("code1", "P2", 1e-7, "pseudorange (10$^7$ m)", "pseudoranges in a short window", "F21", "codes_window",
             {"G": ("C1", "P2"), "R": (g1, "P2")})
    pair_fig("L1", "L2", 1e-8, "carrier phase (10$^8$ cycles)", "carrier phases in a short window", "F24a",
             "phases_window", {"G": ("L1", "L2"), "R": ("L1", "L2")})
    pair_fig("S1", "S2", 1.0, "signal strength (dB-Hz)", "signal strength in a short window", "F24b", "snr_window",
             {"G": ("S1", "S2"), "R": ("S1", "S2")})
    # F21c - receiver-clock jump test
    E = clock_test(df)
    J = jumps(E, T0)
    ctrl = positive_control(df, E, T0)
    res.update(clock=E.assign(time_h=_hours(E.t, T0)).round(4), jumps=J, control=ctrl)
    fig, axs = plt.subplots(3, 1, figsize=(12, 7.5), sharex=True)
    for ax, (c, ttl) in zip(axs, (("A", "A: d(C1 - lam1 L1) - code step without a phase step"),
                                  ("B", "B: second difference of C1 - any code step"),
                                  ("C", "C: second difference of lam1 L1 - phase step"))):
        ax.semilogy(_hours(E.t, T0), np.abs(E[c]).clip(lower=1e-3), ".", ms=1.5, c="0.3")
        ax.axhline(OPT["jump_min_m"], c="tab:red", ls="--", lw=1, label=f"threshold {OPT['jump_min_m']:g} m")
        ax.axhline(C_LIGHT * 1e-3, c="tab:orange", ls=":", lw=1, label="1 ms (299 792 m)")
        ax.set_ylim(1e-3, 1e6)
        ax.set_ylabel("m")
        ax.set_title(ttl, fontsize=8)
        ax.grid(alpha=0.3, which="both")
        ax.legend(fontsize=7, loc="upper right")
    axs[-1].set_xlim(0, 24)
    axs[-1].set_xticks(range(0, 25, 3))
    axs[-1].set_xlabel(f"time (h, GPST), {year} DOY {d:03d}")
    rec = info.get("receiver", "") if isinstance(info, dict) else ""
    fig.suptitle(f"F21c - receiver-clock jump test (medians over satellites per epoch) - {site} ({rec or '?'}): "
                 f"{len(J)} jump(s)", fontsize=10)
    fig.tight_layout()
    save(fig, "F21c", "clock_test")
    lo, hi = OPT["el_split"]
    log(f"L2.8 P2_01 DOY {d:03d}: F15 F16 F17 F08 F21 F24a F24b F21c; passes " +
        ", ".join(f"{r['sv']} (spread {r[f'spread_below_{lo:g}deg_tecu']} / {r[f'spread_above_{hi:g}deg_tecu']} TECU "
                  f"below {lo:g} / above {hi:g} deg)" for r in rows) +
        f"; receiver-clock jumps: {len(J)}" + (f" ({', '.join(sorted(set(J.test)))})" if len(J) else
                                                " - the clock is steered (no saw-tooth in the codes)") +
        ("; positive control " + ("passed" if ctrl is not None and ctrl.attrs.get("ok") else "FAILED")
         if ctrl is not None else ""))
    return res


def clock_test(D):
    """per-epoch medians over satellites: A = d(C1 - lam1 L1), B = d2 C1, C = d2 (lam1 L1); consecutive 30-s epochs."""
    D = D[D.C1.notna() & D.L1.notna() & D.lam1.notna()].sort_values(["sv", "t"])
    D = D.assign(cp=D.C1 - D.lam1 * D.L1, ph=D.lam1 * D.L1)
    gg = D.groupby("sv")
    ok1 = gg.t.diff().eq(30)
    ok2 = ok1 & ok1.groupby(D.sv).shift(1, fill_value=False)
    D = D.assign(A=gg.cp.diff().where(ok1), d1c=gg.C1.diff().where(ok1), d1p=gg.ph.diff().where(ok1))
    gg = D.groupby("sv")
    D = D.assign(B=gg.d1c.diff().where(ok2), Cc=gg.d1p.diff().where(ok2))
    E = D.groupby("t").agg(nA=("A", "count"), A=("A", "median"), nB=("B", "count"), B=("B", "median"),
                           C=("Cc", "median"))
    for c_, n_ in (("A", "nA"), ("B", "nB"), ("C", "nB")):
        E.loc[E[n_] < OPT["min_sats"], c_] = np.nan
    return E.reset_index()


def jumps(E, T0):
    thr = OPT["jump_min_m"]
    out = []
    for kind, col, desc in (("code only", "A", "d(C1 - lam1 L1)"), ("code (any)", "B", "d2 C1"),
                            ("phase", "C", "d2 lam1 L1")):
        skip = set()
        for r in E[np.abs(E[col]) > thr].itertuples():
            if r.t in skip:
                continue
            if col in ("B", "C"):
                skip.add(r.t + 30)                       # a step gives +J at t and -J at t + 30
            Jm = getattr(r, col)
            out.append(dict(test=kind, statistic=desc, t=r.t, time_h=(r.t - T0) / 3600, size_m=Jm,
                            size_ms=Jm / (C_LIGHT * 1e-3), n_sats=int(r.nA if col == "A" else r.nB)))
    return pd.DataFrame(out, columns=["test", "statistic", "t", "time_h", "size_m", "size_ms", "n_sats"])


def positive_control(D, E, T0):
    """synthetic 1-ms jumps on a copy: code only at 1/3 of the day (expect A and B), code + phase at 2/3 (B and C)."""
    t_all = np.sort(E.t[E.nA >= OPT["min_sats"]].unique())
    if len(t_all) <= 200:
        return None
    tj1, tj2 = int(t_all[len(t_all) // 3]), int(t_all[2 * len(t_all) // 3])
    Wc = D[["sv", "t", "C1", "L1", "lam1"]].copy()
    m1, m2 = Wc.t >= tj1, Wc.t >= tj2
    Wc.loc[m1, "C1"] += C_LIGHT * 1e-3
    Wc.loc[m2, "C1"] += C_LIGHT * 1e-3
    Wc.loc[m2, "L1"] += C_LIGHT * 1e-3 / Wc.loc[m2, "lam1"]
    Jc = jumps(clock_test(Wc), T0)

    def found(tj, test):
        q = Jc[(Jc.t == tj) & (Jc.test == test)]
        return f"yes, {q.size_ms.iloc[0]:.4f} ms" if len(q) else "NO"
    ctrl = pd.DataFrame([
        dict(synthetic="1 ms, code only", time_h=(tj1 - T0) / 3600, A_code_only=found(tj1, "code only"),
             B_code_any=found(tj1, "code (any)"), C_phase=found(tj1, "phase")),
        dict(synthetic="1 ms, code + phase", time_h=(tj2 - T0) / 3600, A_code_only=found(tj2, "code only"),
             B_code_any=found(tj2, "code (any)"), C_phase=found(tj2, "phase"))])
    ctrl.attrs["ok"] = bool(ctrl.iloc[0].A_code_only.startswith("yes") and ctrl.iloc[0].B_code_any.startswith("yes")
                            and ctrl.iloc[0].C_phase == "NO" and ctrl.iloc[1].A_code_only == "NO"
                            and ctrl.iloc[1].B_code_any.startswith("yes") and ctrl.iloc[1].C_phase.startswith("yes"))
    return ctrl


# ====================================================================================== P2_02 geometry
R_E = 6371e3


def ipp(rx, el, az, h):
    """thin-shell pierce point (deg) at height h (m) and the station-to-IPP ground distance (km)."""
    from .stationprod import ecef_to_llh
    la0, lo0, _ = ecef_to_llh(*np.asarray(rx, float))
    z = np.radians(90 - np.asarray(el, float))
    psi = z - np.arcsin(R_E / (R_E + h) * np.sin(z))
    A = np.radians(np.asarray(az, float))
    lat = np.arcsin(np.sin(la0) * np.cos(psi) + np.cos(la0) * np.sin(psi) * np.cos(A))
    lon = lo0 + np.arctan2(np.sin(A) * np.sin(psi) * np.cos(la0), np.cos(psi) - np.sin(la0) * np.sin(lat))
    return np.degrees(lat), (np.degrees(lon) + 180) % 360 - 180, psi * R_E / 1e3


def _gc_km(la1, lo1, la2, lo2):
    la1, lo1, la2, lo2 = map(np.radians, (la1, lo1, la2, lo2))
    a = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 2 * R_E / 1e3 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def _pass_id(df, gap_s=600):
    """geometric pass: same satellite, no gap above gap_s (slips do not split it - for drawing and labelling)."""
    q = df.sort_values(["sv", "t"])
    new = ~q.sv.eq(q.sv.shift()) | (q.t.diff() > gap_s)
    return pd.Series(np.cumsum(new.to_numpy()), index=q.index).reindex(df.index)


def _passes_all(df, min_n=20):
    a = df[df.arc.notna() & df.el.notna()]
    return a.groupby(["sys", "sv", "arc"]).agg(n=("t", "size"), el_max=("el", "max"), t0=("t", "min")) \
        .reset_index().query("n >= @min_n")


def p2_02(df, rx, T0, site, year, d, save, log, weak=None, el_min=10.0) -> dict:
    """F09 IPP tracks in dipole MLAT vs MLT and vs LT; F11 elevation / S1 / S2 along one pass per group; F26a sky
    plot; F26b IPP tracks on a map centred on the station, 350 km vs CODE MSLM 506.7 km; F26c shell separation and
    IPP distance against elevation."""
    import matplotlib.pyplot as plt
    from . import legacy
    from .stationprod import ecef_to_llh
    (geom,) = legacy.load("geom")
    res = {}
    la0, lo0, _ = (np.degrees(v) if i < 2 else v for i, v in enumerate(ecef_to_llh(*np.asarray(rx, float))))
    coeffs, csrc = geom.dipole_coeffs(pd.Timestamp(date(year, 1, 1)) + pd.Timedelta(days=d - 1))
    mlat0, _ = geom.dipole(la0, lo0, coeffs)
    g = df[df.el.notna() & (df.el > 0)].copy()
    for h, tag in ((350e3, "350"), (506.7e3, "mslm")):
        g[f"lat_{tag}"], g[f"lon_{tag}"], g[f"dist_{tag}"] = ipp(rx, g.el, g.az, h)
    g["mlat"], g["mlon"] = geom.dipole(g.lat_350, g.lon_350, coeffs)
    g["pas"] = _pass_id(g)
    from .timescale import leap_gps
    g["lt"], g["mlt"] = geom.local_times(g.t.to_numpy(float), g.lon_350.to_numpy(float), g.mlon.to_numpy(float),
                                         coeffs, leap=leap_gps(g.t.to_numpy(float)))
    # ---- F09
    fig, axs = plt.subplots(1, 2, figsize=(13, 5), sharey=True)
    cols = {"G": "#1e5a8a", "R": "#c62828"}
    for ax, xc, xl in ((axs[0], "mlt", "magnetic local time (h, centred dipole)"),
                       (axs[1], "lt", "mean solar local time (h)")):
        for (s_, sv, arc), q in g.groupby(["sys", "sv", "pas"]):
            x, y = q[xc].to_numpy(float), q.mlat.to_numpy(float)
            brk = np.flatnonzero(np.abs(np.diff(x)) > 12)          # wrap at 24 h
            x, y = np.insert(x, brk + 1, np.nan), np.insert(y, brk + 1, np.nan)
            hi = np.insert(q.el.to_numpy(float) >= el_min, brk + 1, False)
            ax.plot(np.where(hi, x, np.nan), np.where(hi, y, np.nan), lw=0.6, c=cols[s_], alpha=0.7)
            ax.plot(np.where(~hi, x, np.nan), np.where(~hi, y, np.nan), lw=0.4, c="0.75")
        ax.axhline(mlat0, c="k", ls="--", lw=0.8)
        ax.set_xlim(0, 24)
        ax.set_xticks(range(0, 25, 3))
        ax.set_xlabel(xl)
        ax.grid(alpha=0.3)
    axs[0].set_ylabel("magnetic latitude of the IPP (deg, 350 km)")
    axs[0].plot([], [], c=cols["G"], label="GPS")
    axs[0].plot([], [], c=cols["R"], label="GLONASS")
    axs[0].plot([], [], c="0.75", label=f"elevation < {el_min:g} deg")
    axs[0].plot([], [], "k--", lw=0.8, label=f"{site} MLAT {mlat0:.1f}")
    axs[0].legend(fontsize=7)
    fig.suptitle(f"F09 - trajectories of the ionospheric pierce points (350 km) - {site}, {year} DOY {d:03d} "
                 f"(dipole {csrc})", fontsize=10)
    save(fig, "F09", "ipp_mlat_mlt")
    hi = g[g.el >= el_min]
    res["coverage"] = pd.DataFrame([{"sys": s_, "mlat_min": round(q.mlat.min(), 1), "mlat_max": round(q.mlat.max(), 1),
                                     "lat_min": round(q.lat_350.min(), 1), "lat_max": round(q.lat_350.max(), 1),
                                     "mlt_hours_covered": int(np.unique(np.floor(q.mlt)).size)}
                                    for s_, q in hi.groupby("sys")])
    # ---- F11 one pass per group
    P = _passes_all(df, 120)
    P = P[P.el_max.notna()]
    groups = [("GPS", P[P.sys == "G"]), ("GLONASS", P[(P.sys == "R") & ~P.sv.isin(weak or [])])]
    if weak:
        groups.append(("GLONASS weak signal", P[P.sv.isin(weak)]))
    groups = [(n, q.sort_values(["el_max", "n"]).iloc[-1]) for n, q in groups if len(q)]
    rows = []
    if groups:
        fig, axs = plt.subplots(3, len(groups), figsize=(4.6 * len(groups), 7.5), sharex="col", squeeze=False)
        for j, (name, r) in enumerate(groups):
            q = df[(df.sv == r.sv) & (df.arc == r.arc)]
            axs[0, j].plot(q.h, q.el, c="k", lw=1)
            axs[1, j].plot(q.h, q.S1, c="#1e5a8a", lw=0.8)
            axs[2, j].plot(q.h, q.S2, c="#c62828", lw=0.8)
            axs[0, j].set_title(f"{name}: {r.sv}", fontsize=9)
            axs[2, j].set_xlabel("time (h, GPST)")
            top = q[q.el >= min(60, r.el_max - 5)]
            low = q[(q.el >= 10) & (q.el < 20)]
            rows.append({"group": name, "sv": r.sv, "el_max": round(r.el_max, 1),
                         "S1_top": round(float(top.S1.median()), 1), "S2_top": round(float(top.S2.median()), 1),
                         "S1_10_20": round(float(low.S1.median()), 1) if len(low) else None,
                         "S2_10_20": round(float(low.S2.median()), 1) if len(low) else None})
            for ax in axs[:, j]:
                ax.grid(alpha=0.3)
        axs[0, 0].set_ylabel("elevation (deg)")
        axs[1, 0].set_ylabel("S1 (dB-Hz)")
        axs[2, 0].set_ylabel("S2 (dB-Hz)")
        fig.suptitle(f"F11 - signal strength along one pass per satellite group - {site}, {year} DOY {d:03d}",
                     fontsize=10)
        fig.tight_layout()
        save(fig, "F11", "snr_pass")
    res["passes_snr"] = pd.DataFrame(rows)
    # ---- F26a sky plot
    fig, axs = plt.subplots(1, 2, subplot_kw={"projection": "polar"}, figsize=(12, 6.2))
    for ax, s_ in zip(axs, ("G", "R")):
        ax.set_theta_zero_location("N")
        ax.set_theta_direction(-1)
        q = g[g.sys == s_]
        for (sv, arc), p in q.groupby(["sv", "pas"]):
            ax.plot(np.radians(p.az), 90 - p.el, lw=0.7, c=cols[s_], alpha=0.8)
            if len(p) >= 40:
                ax.text(np.radians(p.az.iloc[-1]), 90 - p.el.iloc[-1], sv[1:], fontsize=6)
        ax.plot(np.linspace(0, 2 * np.pi, 200), np.full(200, 90 - el_min), "k--", lw=0.6)
        ax.set_ylim(0, 90)
        ax.set_yticks([0, 30, 60, 90])
        ax.set_yticklabels(["90", "60", "30", "0"], fontsize=7)
        ax.set_title(f"{NAMES[s_]} sky plot", pad=14, fontsize=9)
    fig.suptitle(f"F26a - sky plot, one line per pass, PRN at the end - {site}, {year} DOY {d:03d}; dashed = "
                 f"{el_min:g} deg", fontsize=10)
    save(fig, "F26a", "skyplot")
    # ---- F26b IPP tracks, map centred on the station (works in both hemispheres)
    fig, axs = plt.subplots(2, 2, figsize=(12, 11))
    kx = np.cos(np.radians(la0))
    for i, s_ in enumerate(("G", "R")):
        for j, (tag, lab) in enumerate((("350", "350 km thin shell"), ("mslm", "CODE MSLM 506.7 km"))):
            ax = axs[i, j]
            q = hi[hi.sys == s_]
            for (sv, arc), p in q.groupby(["sv", "pas"]):
                ax.plot((p[f"lon_{tag}"] - lo0) * kx, p[f"lat_{tag}"], lw=0.6, c=cols[s_], alpha=0.8)
                if len(p) >= 40:
                    ax.text((p[f"lon_{tag}"].iloc[-1] - lo0) * kx, p[f"lat_{tag}"].iloc[-1], sv[1:], fontsize=6)
            ax.plot(0, la0, "k*", ms=12)
            ax.set_aspect("equal")
            ax.set_xlabel(f"longitude from {site} x cos(lat) (deg)")
            ax.set_ylabel("latitude (deg)")
            ax.grid(alpha=0.3)
            ax.set_title(f"{NAMES[s_]} - {lab}", fontsize=9)
    fig.suptitle(f"F26b - IPP tracks (elevation >= {el_min:g} deg) around {site} ({la0:.1f}, {lo0:.1f}) - "
                 f"{year} DOY {d:03d}", fontsize=10)
    fig.tight_layout()
    save(fig, "F26b", "ipp_tracks")
    # ---- F26c shell separation and distance from the station vs elevation
    sep = _gc_km(hi.lat_350, hi.lon_350, hi.lat_mslm, hi.lon_mslm)
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.3))
    axs[0].plot(hi.el, sep, ",", c="0.4", alpha=0.4)
    axs[1].plot(hi.el, hi.dist_350, ",", c="#1e5a8a", alpha=0.4)
    axs[1].plot(hi.el, hi.dist_mslm, ",", c="#c62828", alpha=0.4)
    e = np.linspace(el_min, 90, 100)
    zz = np.radians(90 - e)
    th = {h: (zz - np.arcsin(R_E / (R_E + h) * np.sin(zz))) * R_E / 1e3 for h in (350e3, 506.7e3)}
    axs[0].plot(e, th[506.7e3] - th[350e3], "k--", lw=1, label="spherical theory")
    axs[1].plot(e, th[350e3], "--", c="#1e5a8a", lw=1, label="350 km")
    axs[1].plot(e, th[506.7e3], ":", c="#c62828", lw=1.3, label="506.7 km (MSLM)")
    axs[0].set_title("distance between the MSLM and the 350 km IPP of the same ray", fontsize=9)
    axs[1].set_title(f"distance of the IPP from {site}", fontsize=9)
    for ax in axs:
        ax.set_xlabel("elevation (deg)")
        ax.set_ylabel("km")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7)
    fig.suptitle(f"F26c - where the two shells put the same ray - {site}, {year} DOY {d:03d}", fontsize=10)
    fig.tight_layout()
    save(fig, "F26c", "shell_separation")
    s10 = sep[(hi.el >= el_min) & (hi.el < el_min + 5)]
    res["shells"] = pd.DataFrame([{"el_bin": f"{el_min:g}-{el_min + 5:g}", "sep_km_median": round(float(np.median(s10)), 0)
                                   if len(s10) else None,
                                   "dist350_km_max": round(float(hi.dist_350.max()), 0),
                                   "distmslm_km_max": round(float(hi.dist_mslm.max()), 0)}])
    cov = res["coverage"]
    log(f"L2.8 P2_02 DOY {d:03d}: F09 F11 F26a F26b F26c; station dipole MLAT {mlat0:.1f}; IPP (350 km, el >= "
        f"{el_min:g}) MLAT " + ", ".join(f"{NAMES[r.sys]} {r.mlat_min} to {r.mlat_max}" for r in cov.itertuples()) +
        f"; IPP up to {res['shells'].dist350_km_max.iloc[0]:.0f} km (350) / {res['shells'].distmslm_km_max.iloc[0]:.0f}"
        f" km (MSLM) from {site}; shells {res['shells'].sep_km_median.iloc[0]:.0f} km apart at {el_min:g}-"
        f"{el_min + 5:g} deg")
    res["mlat_station"] = round(float(mlat0), 2)
    return res


# ====================================================================================== P2_03 arcs and noise
def _cut_reason(df):
    """why each arc starts (same rule as stationchar.arc_breaks): pass start, gap, loss of lock, MW jump, GF jump."""
    from . import stationchar as sc
    q = df[df.gf.notna()]
    brk = pd.Series(sc.arc_breaks(q, OPT["max_gap_s"]), index=q.index)
    same = q.sv.eq(q.sv.shift())
    gap = q.t.diff() > OPT["max_gap_s"]
    lli = pd.Series(sc._lli(q.get("LLI_L1")) | sc._lli(q.get("LLI_L2")), index=q.index)
    mw = q.mw.diff().abs() > sc.MW_JUMP
    r = np.select([~brk, ~same, gap, lli, mw], ["", "pass start", "gap", "loss of lock", "MW jump"], "GF jump")
    return pd.Series(r, index=q.index)


def p2_03(df, T0, site, year, d, save, log, weak=None) -> dict:
    """F12 raw phase TEC (slips = jumps) and the levelled arcs; F13 5-min noise of phase and code TEC along one pass
    per group. Arcs: the layer-2 rule (gap > 120 s, loss-of-lock flag, |dMW| > 2 WL cycles, |dGF| > 1 TECU); the
    daily processing's detector (layer 3) is stricter and noise-model driven."""
    import matplotlib.pyplot as plt
    res = {}
    df = df.copy()
    df["cut"] = _cut_reason(df)
    df["pas"] = _pass_id(df)
    a = df[df.arc.notna()]
    n_arc = a.groupby("arc").size()
    lev = (a.gf_code - a.gf).groupby(a.arc).median()
    df["lev"] = df.gf + df.arc.map(lev)
    # passes with most arcs (to show slips) per system, plus one clean pass for contrast
    P = df[df.arc.notna()].groupby(["sys", "sv", "pas"]).agg(arcs=("arc", "nunique"), n=("t", "size")).reset_index()
    P = P[P.n >= 240]
    pick = []
    for s_ in ("G", "R"):
        q = P[P.sys == s_].sort_values(["arcs", "n"])
        if len(q):
            pick.append(q.iloc[-1])
            if len(q) > 1:
                pick.append(q.iloc[0])
    if pick:
        fig, axs = plt.subplots(2, len(pick), figsize=(4.4 * len(pick), 6.5), sharex="col", squeeze=False)
        rows = []
        for j, r in enumerate(pick):
            q = df[(df.sv == r.sv) & (df.pas == r.pas)]
            axs[0, j].plot(q.h, q.gf, ".", ms=1.5, c="0.3")
            cmap = plt.get_cmap("tab10")
            for k, (arc, z) in enumerate(q[q.arc.notna()].groupby("arc")):
                axs[1, j].plot(z.h, z.lev, lw=1.1, c=cmap(k % 10))
                c0 = z.cut.iloc[0]
                if c0 and c0 != "pass start":
                    for ax in axs[:, j]:
                        ax.axvline(z.h.iloc[0], ls=":", lw=0.8, c="tab:red" if c0 in ("MW jump", "GF jump",
                                                                                     "loss of lock") else "0.6")
            cuts = q.cut[q.cut != ""].value_counts().to_dict()
            rows.append({"sv": r.sv, "arcs": int(r.arcs), **{f"cuts_{k.replace(' ', '_')}": v for k, v in cuts.items()}})
            axs[0, j].set_title(f"{r.sv}: {int(r.arcs)} arc(s)", fontsize=9)
            axs[1, j].set_xlabel("time (h, GPST)")
            for ax in axs[:, j]:
                ax.grid(alpha=0.3)
        axs[0, 0].set_ylabel("raw phase TEC (TECU, uncalibrated)")
        axs[1, 0].set_ylabel("levelled arcs (TECU)")
        fig.suptitle(f"F12 - cycle slips in phase TEC and the arcs after levelling (layer-2 arc rule: gap, loss of lock, "
                     f"|dMW| > 3 cycles, |2nd difference of phase TEC| > 1 TECU; red dotted: slip "
                     f"or loss of lock, grey: gap) - {site}, {year} DOY {d:03d}", fontsize=10)
        fig.tight_layout()
        save(fig, "F12", "slips_arcs")
        res["slip_examples"] = pd.DataFrame(rows)
    cc = df[df.cut.isin(["gap", "loss of lock", "MW jump", "GF jump"])]
    cc = cc.assign(elevation=np.where(cc.el >= 10, ">= 10 deg", "< 10 deg"))
    res["cuts_day"] = cc.groupby(["sys", "elevation", "cut"]).size().rename("n").reset_index()
    # F13 - 5-min std along one pass per group
    w = df[df.arc.notna() & (df.el >= 10)].copy()
    w["win"] = (w.t - T0) // 300
    st = []
    for c in ("gf", "gf_code"):
        def detr(z):
            if len(z) < 8:
                return np.nan
            x = z.t.to_numpy(float)
            y = z[c].to_numpy(float)
            ok = np.isfinite(y)
            if ok.sum() < 8:
                return np.nan
            p = np.polyfit(x[ok] - x[ok].mean(), y[ok], 1)
            return float(np.std(y[ok] - np.polyval(p, x[ok] - x[ok].mean()), ddof=2))
        st.append(w.groupby(["sv", "arc", "win"]).apply(detr, include_groups=False).rename(c))
    S = pd.concat(st, axis=1).reset_index()
    S = S.merge(w.groupby(["sv", "arc", "win"]).agg(h=("h", "mean"), el=("el", "mean"), pas=("pas", "first"))
                .reset_index(), on=["sv", "arc", "win"])
    Pp = df.groupby(["sys", "sv", "pas"]).agg(n=("t", "size"), el_max=("el", "max"), ngf=("gf", "count")).reset_index()
    Pp = Pp[(Pp.n >= 240) & Pp.el_max.notna() & (Pp.ngf >= 120)]
    groups = [("GPS", Pp[Pp.sys == "G"]), ("GLONASS", Pp[(Pp.sys == "R") & ~Pp.sv.isin(weak or [])])]
    if weak:
        groups.append(("GLONASS weak signal", Pp[Pp.sv.isin(weak)]))
    groups = [(n, q.sort_values(["el_max", "n"]).iloc[-1]) for n, q in groups if len(q)]
    if groups:
        fig, axs = plt.subplots(1, 2, figsize=(13, 4.4))
        cols = ["#1e5a8a", "#c62828", "#e08a00"]
        rows = []
        for (name, r), cc in zip(groups, cols):
            q = S[(S.sv == r.sv) & (S.pas == r.pas)].sort_values("h")
            axs[0].plot(q.h, q.gf, "o-", ms=2.5, lw=0.8, c=cc, label=f"{name} {r.sv}")
            axs[1].plot(q.h, q.gf_code, "o-", ms=2.5, lw=0.8, c=cc, label=f"{name} {r.sv}")
            for ax in axs:
                ax2 = ax.twinx() if ax is axs[1] and name == groups[0][0] else None
                if ax2 is not None:
                    ax2.set_ylim(0, 90)
                    ax2.set_ylabel("elevation (deg)", color="0.5")
                    ax2.plot(q.h, q.el, "--", c="0.6", lw=0.8)
            rows.append({"group": name, "sv": r.sv, "phase_tecu_median": round(float(q.gf.median()), 4),
                         "code_tecu_median": round(float(q.gf_code.median()), 2)})
        axs[0].set_yscale("log")
        axs[0].set_ylabel("5-min std of phase TEC (TECU)")
        axs[1].set_ylabel("5-min std of code TEC (TECU)")
        for ax in axs:
            ax.set_xlabel("time (h, GPST)")
            ax.grid(alpha=0.3, which="both")
            ax.legend(fontsize=7)
        fig.suptitle(f"F13 - 5-min standard deviation of phase TEC and code TEC along one pass (line removed per window)"
                     f" - {site}, {year} DOY {d:03d}", fontsize=10)
        fig.tight_layout()
        save(fig, "F13", "noise_5min_pass")
        res["noise_pass"] = pd.DataFrame(rows)
    cd = res["cuts_day"]
    hi_ = cd[cd.elevation == ">= 10 deg"]
    lo_ = cd[cd.elevation == "< 10 deg"].groupby("sys").n.sum()
    log(f"L2.8 P2_03 DOY {d:03d}: F12 F13; arc starts inside passes above the 10-deg mask: " +
        "; ".join(f"{NAMES[s_]} " + ", ".join(f"{r.cut} {r.n}" for r in g.itertuples())
                  for s_, g in hi_.groupby("sys")) +
        " (below 10 deg: " + ", ".join(f"{NAMES[k]} {v}" for k, v in lo_.items()) + ")" +
        ("; 5-min noise along a pass (phase / code, TECU): " + ", ".join(
            f"{r.sv} {r.phase_tecu_median:.3f} / {r.code_tecu_median:.1f}" for r in res["noise_pass"].itertuples())
         if "noise_pass" in res else ""))
    return res


# ====================================================================================== P2_04 calibration
K2 = 7527.0 * C_LIGHT                    # 2nd-order coefficient: delay = K2 * B_par * STEC / f^3 (SI)


def dipole_field(lat, lon, h, coeffs):
    """centred-dipole field (T) in ECEF at geocentric lat / lon (deg), height h (m)."""
    g10, g11, h11 = coeffs
    m = -np.array([g11, h11, g10], float) * 1e-9 * R_E ** 3        # dipole moment direction / size (B0 R^3)
    la, lo = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float))
    r = R_E + h
    rv = np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)
    md = rv @ m
    return (3 * rv * md[..., None] - m) / r ** 3


def calibrate(df, rx, gim_path, rec_ns, sat_ns, p1c1_ns, kmap, ifb=None):
    """calibrated slant TEC (TECU) = levelled - satellite part - receiver part (L2.6 values); VTEC with the CODE
    MSLM mapping; the GIM value at each IPP. ifb: GLONASS receiver offset = a + b k (L2.6 fit) added per channel."""
    from . import legacy, stationchar as sc
    (gc, dcb, ionex) = legacy.load("gnss_comb", "dcb", "ionex")
    q = df[df.arc.notna() & df.gf_code.notna() & df.el.notna()].copy()
    a = q[q.el >= 10]
    lev = (a.gf_code - a.gf).groupby(a.arc).median()
    lev = lev[a.groupby("arc").size() >= sc.MIN_ARC]
    q = q[q.arc.isin(lev.index) & q.sv.isin(list(sat_ns))].copy()
    q["lev"] = q.gf + q.arc.map(lev)
    f1, f2 = gc.freqs(q.sv, kmap)
    kap = f1 ** 2 * f2 ** 2 / (f1 ** 2 - f2 ** 2) / (gc.ALPHA * 1e16)
    satp = dcb.sat_part_tecu(q.sv.to_numpy(), kap, q.sv.map(sat_ns).to_numpy(float),
                             np.where(q.sys == "G", q.sv.map(p1c1_ns).fillna(0.0).to_numpy(float), 0.0))
    r = q.sys.map(rec_ns).to_numpy(float)
    if ifb:
        kk = q.sv.map(lambda v: kmap.get(v, np.nan)).to_numpy(float)
        r = np.where(q.sys == "R", r + ifb["intercept_ns"] + ifb["slope_ns_per_channel"] * kk, r)
    recp = -kap * gc.C * 1e-9 * r
    q["stec"] = q.lev - satp - recp
    la, lo, m = sc._ipp(np.asarray(rx, float), q.el.to_numpy(float), q.az.to_numpy(float))
    q["ipp_lat"], q["ipp_lon"], q["mf"] = la, lo, m
    q["vtec"] = q.stec / q.mf
    q["vtec_raw"] = q.lev / q.mf
    ix = ionex.read_ionex(gim_path)
    q["gim_vtec"] = ionex.interp(ix, q.t.to_numpy(float), la, lo)
    q["f1"], q["f2"] = f1, f2
    return q, ix


def p2_04(df, rx, T0, site, year, d, save, log, gim_path, rec_ns, sat_ns, p1c1_ns, kmap, ifb=None) -> dict:
    """F18 slant TEC before / after removing the biases; F10 VTEC levelled x mapping vs calibrated vs GIM; F10b
    calibrated VTEC vs IPP local time with the GIM above the station; F27 ionospheric terms along one pass (1st and
    2nd order, az / el, GIM map); F27g the 2nd-order term over the day and the VTEC error left if it is ignored.
    Calibration here = external biases (CODE GIM satellite DCBs + our L2.6 receiver DCB, GLONASS per channel); the
    product's own bias model (M3 / M4) is layer 3."""
    import matplotlib.pyplot as plt
    from . import legacy
    from .stationprod import ecef_to_llh
    (geom, ionex) = legacy.load("geom", "ionex")
    q, ix = calibrate(df, rx, gim_path, rec_ns, sat_ns, p1c1_ns, kmap, ifb)
    la0, lo0 = (np.degrees(v) for v in ecef_to_llh(*np.asarray(rx, float))[:2])
    res = {}
    svs = {s_: sorted(q[q.sys == s_].sv.unique()) for s_ in ("G", "R")}
    cm = plt.get_cmap("tab20")
    col = {sv: cm(i % 20) for s_ in svs for i, sv in enumerate(svs[s_])}
    # F18
    fig, axs = plt.subplots(2, 2, figsize=(13, 7), sharex=True)
    for j, s_ in enumerate(("G", "R")):
        for sv in svs[s_]:
            z = q[q.sv == sv]
            for i, c_ in enumerate(("lev", "stec")):
                x, y = _gap_nan(z.h, z[c_], OPT["max_gap_s"] / 3600)
                axs[i, j].plot(x, y, lw=0.6, c=col[sv])
        axs[0, j].set_title(f"{NAMES[s_]}: levelled (satellite + receiver biases inside)", fontsize=9)
        axs[1, j].set_title(f"{NAMES[s_]}: calibrated slant TEC", fontsize=9)
        axs[1, j].set_xlabel("time (h, GPST)")
        for ax in axs[:, j]:
            ax.grid(alpha=0.3)
    axs[0, 0].set_ylabel("slant TEC (TECU)")
    axs[1, 0].set_ylabel("slant TEC (TECU)")
    fig.suptitle(f"F18 - slant TEC before and after removing the instrumental biases (CODE satellite DCBs, L2.6 "
                 f"receiver DCB{', GLONASS per channel' if ifb else ''}) - {site}, {year} DOY {d:03d}", fontsize=10)
    fig.tight_layout()
    save(fig, "F18", "slant_before_after")
    # F10
    hi = q[q.el >= 10]
    fig, axs = plt.subplots(3, 1, figsize=(12, 9), sharex=True)
    for sv in sorted(hi.sv.unique()):
        z = hi[hi.sv == sv]
        for ax, c_ in zip(axs[:2], ("vtec_raw", "vtec")):
            x, y = _gap_nan(z.h, z[c_], OPT["max_gap_s"] / 3600)
            ax.plot(x, y, lw=0.5, c=col[sv])
    axs[2].plot(hi.h, hi.vtec - hi.gim_vtec, ",", c="0.35", alpha=0.5)
    axs[0].set_title("levelled x mapping factor (no bias removed)", fontsize=9)
    axs[1].set_title("calibrated VTEC per satellite (MSLM mapping); black: GIM above the station", fontsize=9)
    tt = np.arange(T0, T0 + 86400, 300.0)
    axs[1].plot((tt - T0) / 3600, ionex.interp(ix, tt, la0, lo0), "k-", lw=1.4)
    dif = (hi.vtec - hi.gim_vtec).dropna()
    axs[2].axhline(0, c="k", lw=0.6)
    axs[2].set_title(f"calibrated VTEC - GIM at the IPP: median {dif.median():+.2f}, robust sd "
                     f"{1.4826 * (dif - dif.median()).abs().median():.2f} TECU", fontsize=9)
    for ax in axs:
        ax.set_ylabel("TECU")
        ax.grid(alpha=0.3)
    axs[2].set_xlabel("time (h, GPST)")
    axs[2].set_xlim(0, 24)
    fig.suptitle(f"F10 - VTEC of all satellites (el >= 10 deg) before and after the calibration - {site}, {year} "
                 f"DOY {d:03d}", fontsize=10)
    fig.tight_layout()
    save(fig, "F10", "vtec_before_after")
    # F10b
    lt_ipp = ((hi.t - T0) / 3600 + hi.ipp_lon / 15) % 24
    fig, ax = plt.subplots(figsize=(12, 4.6))
    for sv in sorted(hi.sv.unique()):
        m_ = hi.sv == sv
        ax.plot(lt_ipp[m_], hi.vtec[m_], ".", ms=1, c=col[sv])
    lt_st = ((tt - T0) / 3600 + lo0 / 15) % 24
    o_ = np.argsort(lt_st)
    ax.plot(lt_st[o_], ionex.interp(ix, tt, la0, lo0)[o_], "k-", lw=1.4, label=f"GIM above {site} (station LT)")
    ax.set_xlim(0, 24)
    ax.set_xticks(range(0, 25, 3))
    ax.set_xlabel("local time of the IPP (h, mean solar)")
    ax.set_ylabel("VTEC (TECU)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    ax.set_title(f"F10b - calibrated VTEC of every satellite vs local time of the IPP - {site}, {year} DOY {d:03d}",
                 fontsize=10)
    save(fig, "F10b", "vtec_lt")
    # second-order term
    coeffs, _ = geom.dipole_coeffs(pd.Timestamp(date(year, 1, 1)) + pd.Timedelta(days=d - 1))
    la350, lo350, _ = ipp(rx, q.el, q.az, 350e3)
    B = dipole_field(la350, lo350, 350e3, coeffs)
    from .stationprod import elevation as _el
    lat0r, lon0r = np.radians(la0), np.radians(lo0)
    E = np.array([-np.sin(lon0r), np.cos(lon0r), 0.0])
    N = np.array([-np.sin(lat0r) * np.cos(lon0r), -np.sin(lat0r) * np.sin(lon0r), np.cos(lat0r)])
    U = np.array([np.cos(lat0r) * np.cos(lon0r), np.cos(lat0r) * np.sin(lon0r), np.sin(lat0r)])
    elr, azr = np.radians(q.el.to_numpy(float)), np.radians(q.az.to_numpy(float))
    los = (np.cos(elr) * np.sin(azr))[:, None] * E + (np.cos(elr) * np.cos(azr))[:, None] * N + \
        np.sin(elr)[:, None] * U                                        # receiver -> satellite
    bpar = np.abs(np.sum(B * los, axis=1))
    stec_si = q.stec.to_numpy(float).clip(min=0) * 1e16
    f1, f2 = q.f1.to_numpy(float), q.f2.to_numpy(float)
    q["d1_L1_m"] = 40.308 * stec_si / f1 ** 2
    q["d1_L2_m"] = 40.308 * stec_si / f2 ** 2
    q["d2_L1_mm"] = K2 * bpar * stec_si / f1 ** 3 * 1e3
    q["d2_L2_mm"] = K2 * bpar * stec_si / f2 ** 3 * 1e3
    # phase: -d2/2 per frequency; GF phase (lam1 L1 - lam2 L2) gains -(d2_L1 - d2_L2)/2 -> STEC error
    gf_err_m = -(q.d2_L1_mm - q.d2_L2_mm) / 2 / 1e3
    q["stec_err_tecu"] = gf_err_m * f1 ** 2 * f2 ** 2 / (f1 ** 2 - f2 ** 2) / (40.308 * 1e16)
    q["vtec_err_tecu"] = q.stec_err_tecu / q.mf
    q["bpar_uT"] = bpar * 1e6
    # F27 one pass: longest high pass of GPS
    pp = q[q.sys == "G"].groupby("arc").agg(n=("t", "size"), el=("el", "max"))
    arc0 = pp[pp.el >= 40].sort_values("n").index[-1] if (pp.el >= 40).any() else pp.sort_values("n").index[-1]
    Q = q[q.arc == arc0]
    fig = plt.figure(figsize=(13, 8.5))
    gs = fig.add_gridspec(2, 3)
    a1, a2, a3 = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1]), fig.add_subplot(gs[0, 2])
    a1.plot(Q.h, Q.d1_L1_m, label="L1")
    a1.plot(Q.h, Q.d1_L2_m, label="L2")
    a1.set_title("(a) 1st-order delay (m) = 40.3 STEC / f^2", fontsize=9)
    a2.plot(Q.h, Q.d2_L1_mm, label="L1")
    a2.plot(Q.h, Q.d2_L2_mm, label="L2")
    a2.set_title("(b) 2nd-order code delay (mm), phase = -1/2", fontsize=9)
    a3.plot(Q.h, Q.el, label="elevation")
    a3.plot(Q.h, Q.az / 4, ".", ms=1.5, label="azimuth / 4")
    a3.plot(Q.h, Q.bpar_uT, label="B along the ray (uT)")
    a3.set_title("(c) geometry and field at the 350 km IPP", fontsize=9)
    for ax in (a1, a2, a3):
        ax.legend(fontsize=7)
        ax.grid(alpha=0.3)
        ax.set_xlabel("time (h, GPST)")
    a4 = fig.add_subplot(gs[1, :2])
    a4.plot(Q.h, Q.vtec_err_tecu, c="#c62828")
    a4.set_ylabel("TECU")
    a4.grid(alpha=0.3)
    a4.set_title("(d) VTEC error of the geometry-free phase if the 2nd-order term is ignored", fontsize=9)
    a5 = fig.add_subplot(gs[1, 2])
    k = int(np.argmin(np.abs(ix["t"] - Q.t.median())))
    LO, LA = np.meshgrid(ix["lon"], ix["lat"])
    sel = (np.abs(LA - la0) <= 30) & (np.abs(((LO - lo0 + 180) % 360) - 180) <= 45)
    cs = a5.pcolormesh(ix["lon"], ix["lat"], np.where(sel, ix["tec"][k], np.nan), shading="auto", cmap="viridis")
    a5.plot(lo0, la0, "r*", ms=12)
    a5.plot(Q.ipp_lon, Q.ipp_lat, "w-", lw=1)
    a5.set_xlim(lo0 - 45, lo0 + 45)
    a5.set_ylim(la0 - 30, min(90, la0 + 30))
    fig.colorbar(cs, ax=a5, label="TECU")
    a5.set_title(f"(e) GIM {pd.Timestamp(ix['t'][k] - 18 + 315964800, unit='s'):%H:%M} UT, IPP track", fontsize=9)
    fig.suptitle(f"F27 - ionospheric terms along one pass: {Q.sv.iloc[0]} - {site}, {year} DOY {d:03d}", fontsize=10)
    fig.tight_layout()
    save(fig, "F27", "iono_terms")
    # F27g whole day
    hh = q[q.el >= 10]
    fig, axs = plt.subplots(1, 2, figsize=(13, 4.4))
    for s_, cc in (("G", "#1e5a8a"), ("R", "#c62828")):
        z = hh[hh.sys == s_]
        axs[0].plot(z.el, z.d2_L1_mm, ",", c=cc, alpha=0.4)
        axs[1].plot(z.h, z.vtec_err_tecu, ",", c=cc, alpha=0.4)
    axs[0].set_xlabel("elevation (deg)")
    axs[0].set_ylabel("2nd-order L1 code delay (mm)")
    axs[1].set_xlabel("time (h, GPST)")
    axs[1].set_ylabel("VTEC error if ignored (TECU)")
    for ax in axs:
        ax.grid(alpha=0.3)
    e95 = float(np.nanpercentile(np.abs(hh.vtec_err_tecu), 95))
    fig.suptitle(f"F27g - size of the 2nd-order ionospheric term at {site}, {year} DOY {d:03d} (dipole field; "
                 f"|VTEC error| 95 % <= {e95:.3f} TECU)", fontsize=10)
    fig.tight_layout()
    save(fig, "F27g", "second_order_day")
    dif = (hi.vtec - hi.gim_vtec).dropna()
    res["summary"] = pd.DataFrame([{
        "vtec_minus_gim_median": round(float(dif.median()), 2),
        "vtec_minus_gim_rsd": round(float(1.4826 * (dif - dif.median()).abs().median()), 2),
        "negative_vtec_pct": round(float((hi.vtec < 0).mean() * 100), 2),
        "d2_L1_mm_max": round(float(hh.d2_L1_mm.max()), 2),
        "vtec_err_2nd_p95_tecu": round(e95, 3), "pass_sv": Q.sv.iloc[0]}])
    r = res["summary"].iloc[0]
    log(f"L2.8 P2_04 DOY {d:03d}: F18 F10 F10b F27 F27g; calibrated VTEC - GIM {r.vtec_minus_gim_median:+.2f} TECU "
        f"(robust sd {r.vtec_minus_gim_rsd:.2f}); negative VTEC {r.negative_vtec_pct:.2f} %; 2nd-order L1 delay up to "
        f"{r.d2_L1_mm_max:.1f} mm, VTEC error if ignored <= {r.vtec_err_2nd_p95_tecu:.3f} TECU (95 %)")
    return res
