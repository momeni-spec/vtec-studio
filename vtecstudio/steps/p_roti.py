"""P3_03_R - ROTI of the period: irregularities on every chosen day (not only around a storm).

Reads the delivered product (outputs/FINAL: calibrated M4 MSLM slant TEC per satellite and 30-s epoch) and uses the
same ROT / ROTI definition as the Storm page (storm.rot_roti):
    ROT_k  = (STEC_k - STEC_k-1) / (t_k - t_k-1)              TECU/min, consecutive 30-s epochs of one arc
    ROTI   = sqrt(<ROT^2> - <ROT>^2) over 5 min (>= 6 values) per satellite; single-epoch steps removed
Outputs (outputs/ROTI): roti_<window>_YYYYDDD.csv.gz (per satellite and 5 min: ROTI, IPP lat/lon, magnetic latitude and
MLT, elevation), roti_daily_YYYY.csv (per day: median / p90 ROTI, share of ROTI above the threshold, mean VEq).
Figures (only the ticked ones are saved):
    FR1  day x UT map of the 90th percentile of ROTI over satellites (5 min)
    FR2  keogram of the period: median ROTI by pierce-point latitude (1 deg) and time (30 min)
    FR3  occurrence of ROTI > threshold by magnetic local time and magnetic latitude (polar dial)
    FR4  daily median / p90 ROTI and daily mean VEq M4 through the period
    FR5  as FR1 against the solar local time of the pierce point (UT + IPP longitude / 15)
    FR6  rate of TEC itself: 90th percentile of |ROT| (30 s) over satellites in 5-min bins, by day and UT
    FR7  ROTI of every satellite through a stretch of days (default 14) with the share of ROTI >= threshold per day
         and in total, after Nguyen et al. (2022, Remote Sens. 14, 10) Fig. 8
    FR8  one day: ROT (top) and ROTI (bottom) of every satellite against local time (or UT), number and share of
         ROTI >= threshold, after Nguyen et al. (2022) Fig. 4 (their S4 panel needs 50-Hz data: not made)
    roti_events_YYYY.csv: per day the number of ROTI windows, of ROTI >= threshold and their share (FR7 / FR8 numbers)
Options: window_min (ROTI window, 5 = the classical value; 2.5 / 10 possible), sliding (one ROTI every 30 s from the
window ending there, instead of fixed blocks), save_rot (rot_30s_YYYYDDD.csv.gz: ROT of every satellite and epoch
with arc, step flag, elevation, IPP, UT, solar local time slt, magnetic latitude and MLT).
Magnetic coordinates: centred dipole (stationinfo.DIPOLE_POLE); MLT of a pierce point = 12 h + (UT - magnetic noon of
the station, profile 'magnetic_noon_ut') + (magnetic longitude of the IPP - that of the station) / 15.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .. import figio, storm, workspace as ws
from ..registry import implements
from ..stationinfo import DIPOLE_POLE


def dipole(lat, lon):
    """Geomagnetic (centred dipole) latitude and longitude, deg."""
    pl, po = map(math.radians, DIPOLE_POLE)
    la, lo = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float))
    x = np.cos(la) * np.cos(lo - po)
    y = np.cos(la) * np.sin(lo - po)
    z = np.sin(la)
    xm = x * np.sin(pl) - z * np.cos(pl)
    zm = x * np.cos(pl) + z * np.sin(pl)
    return np.degrees(np.arcsin(np.clip(zm, -1, 1))), np.degrees(np.arctan2(y, xm))


KEEP = ["t5", "sv", "roti", "el", "lat", "lon", "mlat", "mlt", "slt", "doy"]   # what the figures and threshold use


def _lean(R: pd.DataFrame) -> pd.DataFrame:
    """The columns of a day's ROTI that the period needs, in float32 (about a third of the memory; a year of 5-min
    ROTI is ~1.7 million rows)."""
    R = R[[c for c in KEEP if c in R]].copy()
    for c in R.columns:
        if c == "sv":
            R[c] = R[c].astype("category")
        elif c == "t5":
            R[c] = R[c].astype("int64")
        elif c == "doy":
            R[c] = R[c].astype("int16")
        else:
            R[c] = R[c].astype("float32")
    return R


def _read_day_lean(root, site, y, d, el_min):
    """The day's product rows ROT needs, read with small numeric types. If the computer runs out of memory, the
    memory is released once and the day read again; if it fails again the step stops with a clear message (the days
    already done are kept and reused by the next run)."""
    import gc
    for attempt in (1, 2):
        try:
            V, _, _ = storm.read_day(root, site, y, d, el_min)
            return V
        except (MemoryError, pd.errors.ParserError) as e:
            if "memory" not in str(e).lower() and not isinstance(e, MemoryError):
                raise
            gc.collect()
            if attempt == 2:
                raise MemoryError(f"not enough free memory (RAM) to read DOY {d:03d} - close other programs (web "
                                  f"browser, other Python sessions) and run 4 · VTEC products again: the days already done are "
                                  f"kept and reused") from e


@implements("P3_03_R")
def roti_period(ctx):
    o = ctx.options("P3_03_R")
    el_min = float(o.get("el_min", 20.0))
    thr = float(o.get("threshold", 0.5))
    win_s = float(o.get("window_min", 5.0)) * 60.0
    sliding = bool(o.get("sliding", False))
    save_rot = bool(o.get("save_rot", True))
    wtag = f"{win_s / 60:g}min".replace(".", "p") + ("_sliding" if sliding else "")
    site, prof = ctx.recipe.site.upper(), ctx.profile
    y = ctx.years()[0]
    root = ctx.year_root(y)
    out = root / "outputs" / "ROTI"
    out.mkdir(parents=True, exist_ok=True)
    forced = bool(ctx.forced("P3_03_R")) if "P3_03_R" in ctx.shared.get("fp_now", {}) else False
    s_lat, s_lon = float(prof.get("latitude_deg", -77.806)), float(prof.get("longitude_deg", 161.998))
    _, s_mlon = dipole(s_lat, s_lon)
    noon = float(prof.get("magnetic_noon_ut", 22.0))
    doys = ws.doys_of(ctx.recipe, y)
    rows, allR = [], []
    # days already written with the same settings and code are reused, also after a run that stopped half way
    # (v0.21.2: a failed run made the next run recompute all 366 days)
    fp_now = (ctx.shared.get("fp_now", {}).get("P3_03_R") or ("",))[0]
    meta = out / f"roti_{wtag}_{y}_settings.txt"
    same = bool(fp_now) and meta.exists() and meta.read_text(encoding="utf-8").strip() == fp_now
    if fp_now and not same:
        meta.write_text(fp_now, encoding="utf-8")
    # v0.21.16: the per-day files depend only on how ROT / ROTI are computed - a figure option (FR7 / FR8 day, time
    # axis) or a new figure must not recompute every day. Written when all days are done.
    dsig = days_signature(el_min, win_s, sliding, save_rot)
    dmeta = out / f"roti_{wtag}_{y}_days_signature.txt"
    same_days = dmeta.exists() and dmeta.read_text(encoding="utf-8").strip() == dsig
    for i, d in enumerate(doys):
        if ctx.cancel.is_set():
            break
        ctx.progress(i / len(doys), f"ROTI DOY {d:03d}")
        f = out / f"roti_{wtag}_{y}{d:03d}.csv.gz"
        frot = out / f"rot_30s_{y}{d:03d}.csv.gz"
        fin_f = root / "outputs" / "FINAL" / f"{site}_{y}{d:03d}_vtec.csv.gz"
        fresh = (f.exists() and (same or same_days or not forced) and fin_f.exists() and f.stat().st_mtime > fin_f.stat().st_mtime
                 and (frot.exists() or not save_rot) and "slt" in pd.read_csv(f, nrows=1).columns)
        if fresh:
            R = pd.read_csv(f)
        else:
            try:
                V = _read_day_lean(root, site, y, d, el_min)
            except FileNotFoundError:
                ctx.log(f"DOY {d:03d}: no product file - skipped")
                continue
            S = storm.rot_series(V)
            R = storm.roti_from_rot(S, win_s, sliding)
            for T, tcol in ((R, "t5"), (S, "t_gps")):
                if len(T):
                    mlat, mlon = dipole(T.lat, T.lon)
                    ut = (storm.to_utc_seconds(T[tcol]) % 86400) / 3600.0
                    T["ut"] = ut
                    T["slt"] = (ut + T.lon / 15.0) % 24          # solar local time at the pierce point
                    T["mlat"] = mlat
                    T["mlt"] = (12.0 + ut - noon + (mlon - s_mlon) / 15.0) % 24
                    T["doy"] = d
            R.to_csv(f, index=False, float_format="%.4f")
            if save_rot and len(S):
                S.assign(utc=storm.utc(S.t_gps).dt.strftime("%Y-%m-%d %H:%M:%S")).to_csv(
                    frot, index=False, float_format="%.4f")
        if not len(R):
            continue
        q = pd.read_csv(root / "outputs" / "FINAL" / f"{site}_{y}{d:03d}_veq.csv", usecols=["veq_M4_mslm"])
        rows.append({"doy": d, "date": storm.day_date(y, d).isoformat(), "roti_median": R.roti.median(),
                     "roti_p90": R.roti.quantile(0.9), "share_above_thr_pct": 100 * (R.roti > thr).mean(),
                     "steps_removed": int(R.n_steps.sum()), "veq_mean": q.veq_M4_mslm.mean()})
        allR.append(_lean(R))
    if not allR:
        raise RuntimeError("no product files (FINAL) for the chosen days - run the export first")
    if not ctx.cancel.is_set():
        dmeta.write_text(dsig, encoding="utf-8")
    D = pd.DataFrame(rows)
    R = pd.concat(allR, ignore_index=True)
    if o.get("threshold_mode", "fixed") == "station":
        thr, why = station_threshold(R, D, root, site, y, thr)
        D["share_above_thr_pct"] = D.doy.map(R.groupby("doy").roti.apply(lambda v: 100 * (v > thr).mean()))
        ctx.log(f"ROTI threshold of the station: {thr:.2f} TECU/min ({why})")
        (out / f"roti_threshold_{y}.txt").write_text(f"{thr:.3f} TECU/min: {why}\n", encoding="utf-8")
    D.to_csv(out / f"roti_daily_{y}.csv", index=False, float_format="%.3f")
    ctx.log(f"ROT every 30 s along each arc; ROTI over {win_s / 60:g}-min {'sliding' if sliding else 'block'} windows "
            f"(>= {storm.min_values(win_s)} ROT values) -> roti_{wtag}_<year><doy>.csv.gz" +
            (", ROT per epoch -> rot_30s_<year><doy>.csv.gz" if save_rot else ""))
    ctx.log(f"ROTI (elevation >= {el_min:g} deg, {win_s / 60:g} min, steps removed): {len(D)} days; daily median ROTI "
            f"{D.roti_median.median():.2f} TECU/min (range {D.roti_median.min():.2f}-{D.roti_median.max():.2f}); "
            f"highest daily p90 {D.roti_p90.max():.2f} on DOY {int(D.doy[D.roti_p90.idxmax()])}; ROTI > {thr:g} on "
            f"{D.share_above_thr_pct.median():.0f} % of satellite-windows (median day)")
    E = events_table(R, thr)
    E.to_csv(out / f"roti_events_{y}.csv", index=False, float_format="%.3f")
    ctx.log(f"ROTI >= {thr:g} TECU/min: {int(E.n_ge_thr.sum())} of {int(E.n_windows.sum())} satellite-windows "
            f"({100 * E.n_ge_thr.sum() / max(1, E.n_windows.sum()):.2f} %) -> roti_events_{y}.csv")
    figs = _figures(ctx, R, D, y, site, thr, el_min, root / "outputs" / "FIGURES", out, doys, f"{win_s / 60:g} min",
                    nguyen=dict(day=str(o.get("fr_day", "") or "").strip(), days=int(float(o.get("fr7_days", 14) or 14)),
                                time=str(o.get("fr8_time", "lt")), lon=s_lon, el_min=el_min))
    ctx.progress(1.0, "done")
    return {"days": len(D), "figures": len(figs)}


STATION_Q = 0.95          # station threshold: this quantile of ROTI on the quiet complete days ...
STATION_MIN = 0.1         # ... but not below this (TECU/min)


def station_threshold(R, D, root, site, y, fallback):
    """The station's own threshold: the 95th percentile of ROTI on the 5 quietest complete, unflagged days of the
    period (lowest daily Kp sum, else lowest median ROTI) - the ROTI level of quiet conditions at this station and
    receiver, at least 0.1 TECU/min. Occurrence above it = irregularities above the station's own quiet level."""
    days = [int(d) for d in D.doy if storm.day_coverage(root, site, y, int(d)) >= storm.MIN_QUIET_COVERAGE]
    days = [d for d in days if d not in storm.flagged_days(root, site, y, days)]
    if len(days) < 3:
        return fallback, f"fewer than 3 complete unflagged days: the fixed value {fallback:g} is used"
    kp = storm.daily_kp_sum(y)
    dd = D[D.doy.isin(days)].assign(kp=lambda x: x.doy.map(kp))
    if dd.kp.notna().sum() >= 3:
        q, rule = dd.sort_values(["kp", "roti_median"]).doy.head(5).tolist(), "lowest daily Kp sum"
    else:
        q, rule = dd.sort_values("roti_median").doy.head(5).tolist(), "lowest median ROTI (no Kp)"
    v = float(R[R.doy.isin(q)].roti.quantile(STATION_Q))
    return max(STATION_MIN, v), (f"{int(STATION_Q * 100)}th percentile of ROTI on the quiet complete days "
                                 f"{', '.join(f'{d:03d}' for d in sorted(q))} ({rule}) = {v:.3f}, at least {STATION_MIN}")


def days_signature(el_min, win_s, sliding, save_rot) -> str:
    """Signature of the per-day ROT / ROTI files: the settings that change them and the code that makes them."""
    import inspect
    src = [inspect.getsource(fn) for fn in (storm.read_day, storm.rot_series, storm.roti_from_rot, _read_day_lean)]
    return ws.h("P3_03_R days", float(el_min), float(win_s), bool(sliding), bool(save_rot), src)


def events_table(R: pd.DataFrame, thr: float) -> pd.DataFrame:
    """Per day: satellite-windows with a ROTI, those with ROTI >= thr and their share (%) - the numbers of FR7 / FR8
    (Nguyen et al. 2022 count ROTI >= 0.5 TECU/min as an irregularity)."""
    g = R.groupby("doy").roti
    E = pd.DataFrame({"n_windows": g.size(), "n_ge_thr": g.apply(lambda v: int((v >= thr).sum()))}).reset_index()
    E["pct_ge_thr"] = 100.0 * E.n_ge_thr / E.n_windows.clip(lower=1)
    E["threshold"] = thr
    return E


def pick_day(D: pd.DataFrame, want: str = "") -> int:
    """The day of FR7 / FR8: the DOY typed in the option, else the day with the highest daily ROTI p90 (the most
    disturbed day of the period)."""
    if want:
        try:
            d = int(float(want))
            if d in set(D.doy.astype(int)):
                return d
        except ValueError:
            pass
    return int(D.doy[D.roti_p90.idxmax()]) if len(D) else 0


def day_width(n: int) -> float:
    """Width (in) of a day-of-year map: grows with the days up to a readable page width (v0.21.1: a year was 94 in)."""
    return float(min(15.0, max(7.0, 0.25 * n + 3)))


def _figures(ctx, R, D, y, site, thr, el_min, fig_dir: Path, out: Path | None = None, doys=(),
             wlab: str = "5 min", nguyen: dict | None = None) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig_dir.mkdir(parents=True, exist_ok=True)
    saved = []

    fmts = figio.formats(ctx.recipe)
    rng = figio.display_range(ctx.recipe)
    note = f" - shown {figio.range_label(rng)}" if rng else ""

    def save(fig, fid, name):
        saved.extend(figio.save(fig, fig_dir / f"{fid}_{name}", fmts, int(ctx.recipe.dpi or 300)))
        plt.close(fig)
        ctx.log(f"figure {fid}_{name}.{fmts[0]}")

    if rng:                                  # display range (panel 4): figures only; the tables keep the whole period
        a, b = figio.range_tgps(rng)
        R = R[(R.t5 >= a - storm.leap_gps(a)) & (R.t5 < b - storm.leap_gps(b))]
        da, db = figio.range_doys(rng)
        D = D[(D.doy >= da) & (D.doy <= db)]
        ctx.log(f"figures limited to the display range {figio.range_label(rng)} ({len(D)} days)")
        if not len(R):
            ctx.log("no ROTI inside the display range - no figure")
            return saved
    R = R.assign(ut=(storm.to_utc_seconds(R.t5) % 86400) / 3600.0)
    if "slt" not in R:
        R = R.assign(slt=(R.ut + R.lon / 15.0) % 24)
    if ctx.wants_figure("FR1"):
        M = R.groupby(["doy", "t5"]).roti.quantile(0.9).reset_index()
        M["ut"] = (storm.to_utc_seconds(M.t5) % 86400) / 3600.0
        P = M.pivot_table(index="ut", columns="doy", values="roti")
        fig, ax = plt.subplots(figsize=(day_width(len(P.columns)), 4.2))
        im = ax.pcolormesh(P.columns, P.index, P.values, shading="nearest", cmap="magma_r", vmin=0,
                           vmax=max(1.0, float(np.nanpercentile(P.values, 99))))
        fig.colorbar(im, ax=ax, pad=0.01).set_label("ROTI p90 over satellites (TECU/min)")
        ax.set_xlabel("day of year"); ax.set_ylabel("UT (h)"); ax.set_yticks(range(0, 25, 3))
        ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
        ax.set_title(f"{site} {y}: ROTI ({wlab}, elevation >= {el_min:g} deg) by day and UT{note}", fontsize=10)
        save(fig, "FR1", f"ROTI_day_ut_{y}")
    if ctx.wants_figure("FR2"):
        K = R.assign(tb=(R.t5 // 1800) * 1800, lb=np.floor(R.lat)).groupby(["lb", "tb"]).roti.median().unstack("tb")
        fig, ax = plt.subplots(figsize=(12, 4.2))
        im = ax.pcolormesh(storm.utc(pd.Series(K.columns.values)), K.index.values, K.values, shading="nearest",
                           cmap="magma_r", vmin=0, vmax=max(1.0, float(np.nanpercentile(K.values, 98))))
        fig.colorbar(im, ax=ax, pad=0.01).set_label("median ROTI (TECU/min)")
        ax.set_ylabel("IPP latitude (deg)"); ax.set_xlabel("UTC")
        ax.set_title(f"{site}: ROTI keogram (30 min, 1 deg){note}", fontsize=10)
        save(fig, "FR2", f"ROTI_keogram_{y}")
    if ctx.wants_figure("FR3"):
        hemi = -1 if R.mlat.median() < 0 else 1
        G = R.assign(mb=np.floor(R.mlt * 2) / 2, cb=np.floor(90 - hemi * R.mlat))
        O = G.groupby(["cb", "mb"]).roti.agg(lambda s: 100 * (s > thr).mean()).unstack("mb")
        N = G.groupby(["cb", "mb"]).roti.size().unstack("mb")
        O = O.where(N >= 10)
        fig, ax = plt.subplots(figsize=(6.4, 6.0), subplot_kw={"projection": "polar"})
        th = np.radians(O.columns.values * 15)                          # 00 MLT at the bottom, 12 at the top, 06 right
        im = ax.pcolormesh(th + np.radians(3.75), O.index.values + 0.5, O.values, shading="nearest", cmap="viridis", vmin=0,
                           vmax=max(5, float(np.nanpercentile(O.values, 98))))
        ax.set_theta_zero_location("S")
        ax.set_xlim(0, 2 * np.pi)
        ax.set_xticks(np.radians(np.arange(0, 24, 3) * 15)); ax.set_xticklabels([f"{h:02d} MLT" for h in range(0, 24, 3)])
        ax.set_rlim(0, max(30, float(O.index.max()) + 2))
        ax.set_rlabel_position(22.5)
        fig.colorbar(im, ax=ax, pad=0.08, shrink=0.8).set_label(f"occurrence of ROTI > {thr:g} TECU/min (%)")
        ax.set_title(f"{site}: irregularity occurrence by MLT (angle) and magnetic colatitude (radius)", fontsize=10)
        save(fig, "FR3", f"ROTI_mlt_occurrence_{y}")
    if ctx.wants_figure("FR4"):
        fig, ax = plt.subplots(figsize=(10, 3.8))
        ax.plot(D.doy, D.roti_p90, "o-", color="#c77700", ms=3, label="daily ROTI p90")
        ax.plot(D.doy, D.roti_median, "o-", color="k", ms=3, label="daily ROTI median")
        ax.set_xlabel("day of year"); ax.set_ylabel("ROTI (TECU/min)"); ax.grid(alpha=0.3)
        a2 = ax.twinx(); a2.plot(D.doy, D.veq_mean, color="#1e5a8a", lw=1.2, label="daily mean VEq M4")
        a2.set_ylabel("VEq M4 (TECU)", color="#1e5a8a")
        ax.legend(loc="upper left", fontsize=8)
        ax.set_title(f"{site}: daily ROTI and VTEC level{note}", fontsize=10)
        save(fig, "FR4", f"ROTI_daily_{y}")
    if ctx.wants_figure("FR5"):                      # the same as FR1 against the solar local time of the IPP
        M = R.assign(lb=np.floor(R["slt"] * 2) / 2).groupby(["doy", "lb"]).roti.quantile(0.9).reset_index()
        P = M.pivot_table(index="lb", columns="doy", values="roti")
        fig, ax = plt.subplots(figsize=(day_width(len(P.columns)), 4.2))
        im = ax.pcolormesh(P.columns, P.index + 0.25, P.values, shading="nearest", cmap="magma_r", vmin=0,
                           vmax=max(1.0, float(np.nanpercentile(P.values, 99))))
        fig.colorbar(im, ax=ax, pad=0.01).set_label("ROTI p90 over satellites (TECU/min)")
        ax.set_xlabel("day of year"); ax.set_ylabel("local time at the pierce point (h)"); ax.set_yticks(range(0, 25, 3))
        ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
        ax.set_title(f"{site} {y}: ROTI ({wlab}) by day and local time of the pierce point (30 min){note}", fontsize=10)
        save(fig, "FR5", f"ROTI_day_localtime_{y}")
    if ctx.wants_figure("FR6") and out is not None:  # ROT itself: 90th percentile of |ROT| over satellites, 5 min
        rows = []
        for d in doys:
            f = out / f"rot_30s_{y}{d:03d}.csv.gz"
            if f.exists():
                S = pd.read_csv(f, usecols=["t_gps", "rot", "step"])
                S = S[~S.step.astype(bool)]
                rows.append(S.assign(doy=d, ub=(storm.to_utc_seconds(S.t_gps) % 86400) // 300 * 300 / 3600.0)
                            .groupby(["doy", "ub"]).rot.apply(lambda v: v.abs().quantile(0.9)).reset_index())
        if rows:
            M = pd.concat(rows)
            if rng:
                M = M[(M.doy >= da) & (M.doy <= db)]
            P = M.pivot_table(index="ub", columns="doy", values="rot")
            fig, ax = plt.subplots(figsize=(day_width(len(P.columns)), 4.2))
            im = ax.pcolormesh(P.columns, P.index, P.values, shading="nearest", cmap="cividis", vmin=0,
                               vmax=max(0.5, float(np.nanpercentile(P.values, 99))))
            fig.colorbar(im, ax=ax, pad=0.01).set_label("|ROT| p90 over satellites (TECU/min)")
            ax.set_xlabel("day of year"); ax.set_ylabel("UT (h)"); ax.set_yticks(range(0, 25, 3))
            ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
            ax.set_title(f"{site} {y}: rate of TEC (30-s ROT, 5-min bins) by day and UT{note}", fontsize=10)
            save(fig, "FR6", f"ROT_day_ut_{y}")
        else:
            ctx.log("FR6 not made: no ROT files (option save_rot)")
    ng = nguyen or {}
    if ctx.wants_figure("FR7") and len(D):
        fr7(ctx, R, D, y, site, thr, wlab, save, plt, ng, bool(rng))
    if ctx.wants_figure("FR8") and len(D):
        fr8(ctx, R, D, y, site, thr, wlab, save, plt, ng, out)
    return saved


def _sat_colours(svs, plt):
    """One colour per satellite (Nguyen et al. 2022 colour every satellite)."""
    cm = plt.get_cmap("tab20")
    return {sv: cm(i % 20) for i, sv in enumerate(sorted(set(svs)))}


def fr7(ctx, R, D, y, site, thr, wlab, save, plt, ng, in_range: bool):
    """FR7 (Nguyen et al. 2022, Fig. 8): ROTI of every satellite through a stretch of days; the share of ROTI >= the
    threshold per day (top) and over the stretch (title)."""
    n = max(1, int(ng.get("days", 14)))
    days = sorted(int(x) for x in D.doy)
    if in_range:
        sel = days                                     # the display range of panel 4 decides
    else:
        c = pick_day(D, ng.get("day", ""))
        i = days.index(c)
        a = max(0, min(i - (n - 1) // 2, len(days) - n))
        sel = days[a:a + n]
    Q = R[R.doy.isin(sel)]
    if not len(Q):
        ctx.log("FR7 not made: no ROTI in the chosen days")
        return
    t = storm.utc(Q.t5 + 150.0)                       # middle of the 5-min window, UTC
    col = _sat_colours(Q.sv, plt)
    fig, ax = plt.subplots(figsize=(max(10.0, min(16.0, 0.75 * len(sel) + 5)), 4.6))
    ax.scatter(t, Q.roti, s=2.5, c=[col[v] for v in Q.sv], lw=0, alpha=0.8)
    ax.axhline(thr, color="k", ls="--", lw=0.9)
    ax.set_ylim(0, max(1.5 * thr, float(np.nanpercentile(Q.roti, 99.9)) * 1.1))
    ax.set_ylabel(f"ROTI ({wlab}, TECU/min)")
    ax.set_xlabel("UTC")
    ax.grid(alpha=0.3)
    E = events_table(Q, thr).set_index("doy")
    for d in sel:
        if d in E.index:
            x = pd.Timestamp(storm.day_date(y, d)) + pd.Timedelta(hours=12)
            ax.text(x, 1.01, f"{E.pct_ge_thr[d]:.1f} %", transform=ax.get_xaxis_transform(), ha="center",
                    va="bottom", fontsize=7, color="#b00020" if E.pct_ge_thr[d] >= 5 else "0.25")
    for d in sel[1:]:
        ax.axvline(pd.Timestamp(storm.day_date(y, d)), color="0.75", lw=0.6)
    tot_n, tot_k = int(E.n_windows.sum()), int(E.n_ge_thr.sum())
    ax.set_title(f"{site}: ROTI of every satellite (colour), DOY {sel[0]:03d}-{sel[-1]:03d} {y}, elevation >= "
                 f"{ng.get('el_min', 20):g} deg; ROTI >= {thr:g}: {tot_k} of {tot_n} ({100 * tot_k / max(1, tot_n):.2f} %)"
                 f"\nper day above the panel (red: >= 5 %) - after Nguyen et al. 2022, Fig. 8", fontsize=9, pad=16)
    fig.autofmt_xdate()
    fig.tight_layout()
    save(fig, "FR7", f"ROTI_satellites_days_{y}_DOY{sel[0]:03d}-{sel[-1]:03d}")
    ctx.log(f"FR7: DOY {sel[0]:03d}-{sel[-1]:03d}, ROTI >= {thr:g} on {tot_k} of {tot_n} satellite-windows "
            f"({100 * tot_k / max(1, tot_n):.2f} %); highest day {int(E.pct_ge_thr.idxmax()):03d} "
            f"({E.pct_ge_thr.max():.1f} %)")


def fr8(ctx, R, D, y, site, thr, wlab, save, plt, ng, out):
    """FR8 (Nguyen et al. 2022, Fig. 4): one day, ROT (top) and ROTI (bottom) of every satellite against local time
    (UT + station longitude / 15) or UT, with the number and share of ROTI >= the threshold."""
    d = pick_day(D, ng.get("day", ""))
    Q = R[R.doy == d]
    S = None
    f = (out / f"rot_30s_{y}{d:03d}.csv.gz") if out is not None else None
    if f is not None and f.exists():
        S = pd.read_csv(f, usecols=lambda c: c in ("t_gps", "sv", "rot", "step", "el"))
    else:
        try:
            S = storm.rot_series(_read_day_lean(ctx.year_root(y), ctx.recipe.site.upper(), y, d, ng.get("el_min", 20)))
        except Exception as ex:                                        # noqa: BLE001 - ROTI panel still made
            ctx.log(f"FR8: ROT of DOY {d:03d} not available ({ex}) - ROTI only")
    lt = str(ng.get("time", "lt")).lower() == "lt"
    lon = float(ng.get("lon", 0.0))

    def hours(tg):
        h = (storm.to_utc_seconds(tg) % 86400) / 3600.0
        return (h + lon / 15.0) % 24 if lt else h
    col = _sat_colours(list(Q.sv) + (list(S.sv) if S is not None else []), plt)
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 6.6), sharex=True)
    if S is not None and len(S):
        S = S[~S.step.astype(bool)] if "step" in S else S
        a1.scatter(hours(S.t_gps), S.rot, s=1.5, c=[col.get(v, "0.5") for v in S.sv], lw=0)
        lim = float(np.nanpercentile(np.abs(S.rot), 99.9)) * 1.1 if len(S) else 1.0
        a1.set_ylim(-max(lim, 0.5), max(lim, 0.5))
    else:
        a1.text(0.5, 0.5, "no ROT file of this day (option 'Save ROT itself')", transform=a1.transAxes, ha="center")
    a1.set_ylabel("ROT (TECU/min)")
    a1.grid(alpha=0.3)
    a2.scatter(hours(Q.t5 + 150.0), Q.roti, s=5, c=[col[v] for v in Q.sv], lw=0)
    a2.axhline(thr, color="k", ls="--", lw=0.9)
    a2.set_ylabel(f"ROTI ({wlab}, TECU/min)")
    a2.set_xlim(0, 24)
    a2.set_xticks(range(0, 25, 2))
    a2.set_xlabel("local time at the station (UT + longitude / 15, h)" if lt else "UT (h)")
    a2.grid(alpha=0.3)
    k, n = int((Q.roti >= thr).sum()), int(len(Q))
    a2.text(0.99, 0.95, f"E = {ng.get('el_min', 20):g} deg\nROTI >= {thr:g}: {k} of {n} ({100 * k / max(1, n):.2f} %)",
            transform=a2.transAxes, ha="right", va="top", fontsize=8,
            bbox=dict(boxstyle="round", fc="white", ec="0.6"))
    day = storm.day_date(y, d)
    fig.suptitle(f"{site} {day.isoformat()} (DOY {d:03d}): ROT and ROTI of every satellite (colour) - after Nguyen "
                 f"et al. 2022, Fig. 4 (S4 needs 50-Hz data: not shown)", fontsize=10)
    fig.tight_layout()
    save(fig, "FR8", f"ROT_ROTI_day_{y}{d:03d}")
    ctx.log(f"FR8: DOY {d:03d} ({'typed' if ng.get('day') else 'highest daily ROTI p90'}); ROTI >= {thr:g} on {k} of "
            f"{n} satellite-windows ({100 * k / max(1, n):.2f} %)")
