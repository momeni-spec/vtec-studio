"""v0.22.27 (NYAL 2024): the mean offsets (VEq - GIM) of the delivered product without the hours that have no data.

The export (P3_03 Cell 1) measures the level terms, writes the daily summary and the README BEFORE the hours without
observations are emptied (steps/cells.mask_veq_gaps). Its epoch rule (in_span: sd <= 3 x the day's median sd) fails
on a day with only a few hours of data: the median sd itself lies in the extrapolated hours. NYAL DOY 065 (5.6 h of
data) had a daily mean VEq M4 of 874.89 TECU there, and the README said 'M4 MSLM - GIM +4.22 TECU' for the year
(without these hours: about +1.9).

After the masking this module
  1. sets in_span = 0 at the emptied epochs of the FINAL veq files (also for files emptied by an earlier version),
  2. recomputes, from the FINAL veq files, the daily offsets <series>_minus_GIM and the day's VEq statistics in
     <SITE>_<year>_daily_summary.csv,
  3. recomputes mean_offset / sd / robust_sd / p05 / p95 in <SITE>_<year>_level_terms.csv with the export's own
     functions (legacy final_export.level_terms, gimcmp.detrend / robust_sigma); the level term L itself
     (robust_sd_day_to_day, L_used) is kept: it is robust, and sdtot in the files was computed with it,
  4. writes the new 'mean (VEq - GIM)' values into the README and adds one line saying so.
Nothing is changed when no epoch was emptied. Step 3 runs only when the FINAL files reproduce the stored daily
offsets on the days without emptied epochs (otherwise the level terms were measured on other days, e.g. a year
statistic for a short period, and they are left as they are, with a log line)."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

TOL = 0.01          # TECU: FINAL files (4 decimals) must reproduce the stored daily offsets on unchanged days
SUMMARY_COLS = ("span_h", "veq_M4_mean", "veq_M4_min", "veq_M4_max", "sd_M4_median", "sdtot_M4_median",
                "veq_M3_mean", "sd_M3_median")
NOTE = ("  Mean offsets (VEq - GIM): hours without observations (VEq left empty in the veq files) are not counted "
        "(v0.22.27).")


def _day_stats(Q: pd.DataFrame) -> dict:
    sp = Q.in_span.to_numpy() == 1 if "in_span" in Q else np.ones(len(Q), bool)
    f = lambda c, fn: (float(getattr(Q.loc[sp, c].dropna(), fn)()) if c in Q and Q.loc[sp, c].notna().any()
                       else np.nan)
    return {"span_h": float(sp.sum() * 300 / 3600), "veq_M4_mean": f("veq_M4_mslm", "mean"),
            "veq_M4_min": f("veq_M4_mslm", "min"), "veq_M4_max": f("veq_M4_mslm", "max"),
            "sd_M4_median": f("sd_M4_mslm", "median"), "sdtot_M4_median": f("sdtot_M4_mslm", "median"),
            "veq_M3_mean": f("veq_M3_mslm", "mean"), "sd_M3_median": f("sd_M3_mslm", "median")}


def _offsets(Q: pd.DataFrame, series) -> dict:
    """Daily mean (series - gim) over in-span epochs with a GIM value (as final_export.daily_offsets)."""
    if "gim" not in Q:
        return {s: np.nan for s in series}
    mk = (Q.in_span.to_numpy() == 1 if "in_span" in Q else np.ones(len(Q), bool)) & np.isfinite(Q.gim.to_numpy(float))
    out = {}
    for s in series:
        x = Q[s].to_numpy(float)[mk] - Q.gim.to_numpy(float)[mk] if s in Q else np.array([])
        out[s] = float(np.nanmean(x)) if np.isfinite(x).any() else np.nan
    return out


def apply(fin: Path, site: str, year: int, detrend_days: int = 31, log=print) -> dict:
    """fin = outputs/FINAL of a period. Returns {'days': [...], 'old': {series: x}, 'new': {series: x}, 'lt': bool}."""
    fin = Path(fin)
    site = site.upper()
    res = {"days": [], "old": {}, "new": {}, "lt": False}
    files = sorted(fin.glob(f"{site}_{year}[0-9][0-9][0-9]_veq.csv"))
    if not files:
        return res
    f_lt, f_sum = fin / f"{site}_{year}_level_terms.csv", fin / f"{site}_{year}_daily_summary.csv"
    try:
        LT = pd.read_csv(f_lt)
    except (OSError, ValueError):
        LT = None
    series = [s for s in (list(LT.series) if LT is not None and "series" in LT else [])]
    rows, masked, touched = [], [], []
    for f in files:
        try:
            Q = pd.read_csv(f)
        except (OSError, ValueError):
            continue
        d = int(f.name[len(site) + 5: len(site) + 8])
        vc = [c for c in Q if c.startswith("veq_")]
        empty = Q[vc].isna().all(axis=1).to_numpy() if vc else np.zeros(len(Q), bool)
        if empty.any():                       # an emptied day (mask_veq_gaps; also by an earlier version)
            masked.append(d)
            if "in_span" in Q and (Q.in_span.to_numpy()[empty] == 1).any():
                Q.loc[empty, "in_span"] = 0
                Q.to_csv(f, index=False, float_format="%.4f")
                touched.append(d)
        rows.append({"doy": d, **{f"off_{s}": v for s, v in _offsets(Q, series).items()},
                     **({"_stats": _day_stats(Q)} if d in masked else {})})
    if not masked:
        return res
    DO = pd.DataFrame([{k: v for k, v in r.items() if k != "_stats"} for r in rows]).sort_values("doy")
    try:
        S = pd.read_csv(f_sum)
    except (OSError, ValueError):
        S = None
    same = S is not None and "doy" in S
    if same:
        S0 = S.copy()
        st = {r["doy"]: r["_stats"] for r in rows if "_stats" in r}
        for d, v in st.items():
            for c, x in v.items():
                if c in S:
                    S.loc[S.doy == d, c] = x
        for s in series:
            col = f"{s.replace('veq_', '')}_minus_GIM"
            if col not in S:
                continue
            new = S.doy.map(DO.set_index("doy")[f"off_{s}"])
            keep = ~S.doy.isin(masked)
            a, b = S.loc[keep, col].to_numpy(float), new[keep].to_numpy(float)
            both = np.isfinite(a) & np.isfinite(b)
            if (np.isfinite(a) != np.isfinite(b)).any() or (both.any() and np.nanmax(np.abs(a[both] - b[both])) > TOL):
                same = False
            S.loc[S.doy.isin(masked), col] = new[S.doy.isin(masked)]
        num = [c for c in S if S[c].dtype.kind == "f"]
        if not np.allclose(S[num].to_numpy(float), S0[num].to_numpy(float), atol=1e-4, equal_nan=True):
            S.to_csv(f_sum, index=False, float_format="%.4f")
            touched += [d for d in masked if d not in touched]
    res["days"] = sorted(set(touched))
    if LT is None or not series:
        return res
    if not same or len(S) != len(DO):
        log("mean offsets (VEq - GIM) in the README / level terms kept: they were measured on other days than the "
            "FINAL files of this folder (" + ", ".join(f"DOY {d:03d}" for d in masked[:8]) +
            " have emptied hours; see the daily summary)")
        return res
    from . import legacy
    fx, gimcmp = legacy.load("final_export", "gimcmp")
    gim_ok = S.set_index("doy").reindex(DO.doy)["gim_ok"].fillna(True).astype(bool).to_numpy() \
        if "gim_ok" in S else np.ones(len(DO), bool)
    NEW = fx.level_terms(DO, series, gim_ok, gimcmp.detrend, gimcmp.robust_sigma, detrend_days).set_index("series")
    LT0 = LT.copy()
    for c in ("days", "mean_offset", "sd", "robust_sd", "p05", "p95"):
        if c in LT:
            LT[c] = LT.series.map(NEW[c])
    res["old"] = dict(zip(LT0.series, LT0.mean_offset))
    res["new"] = dict(zip(LT.series, LT.mean_offset))
    LT["offsets_note"] = "hours without observations not counted (v0.22.27)"
    if "offsets_note" not in LT0 or not np.allclose(LT.mean_offset.to_numpy(float), LT0.mean_offset.to_numpy(float),
                                                    atol=1e-4, equal_nan=True):
        LT.to_csv(f_lt, index=False, float_format="%.4f")
        res["lt"] = True
    for f in fin.glob("README_*.txt"):
        try:
            t = f.read_text(encoding="utf-8")
        except OSError:
            continue
        new = t
        for s, x in res["new"].items():
            new = re.sub(rf"(^\s+{re.escape(s)}\s+L = \s*[-\d.na]+\s+mean \(VEq - GIM\) )\s*[-+]?[\d.na]+",
                         lambda m: m.group(1) + f"{x:+6.2f}".strip().rjust(6), new, flags=re.M)
        if NOTE not in new:
            new = re.sub(r"(  Level terms used[^\n]*\n(?:    [^\n]*\n)*)", lambda m: m.group(1) + NOTE + "\n", new,
                         count=1)
        if new != t:
            f.write_text(new, encoding="utf-8")
            res["lt"] = True
    if not res["lt"]:
        res["old"], res["new"] = {}, {}
    return res


def run(ctx) -> None:
    """After mask_veq_gaps: every year of the run; one log line when something was recomputed."""
    for y in sorted({d.year for d in ctx.recipe.dates()}):
        try:
            dd = int(ctx.options("P3_03_C1").get("detrend_days", 31) or 31)
        except Exception:                                # noqa: BLE001
            dd = 31
        try:
            r = apply(ctx.year_root(y) / "outputs" / "FINAL", ctx.recipe.site, y, dd, log=ctx.log)
        except Exception as e:                           # noqa: BLE001 - never stop the export for this
            ctx.log(f"mean offsets after emptying the hours without data not recomputed: {type(e).__name__}: {e}")
            continue
        if r["days"]:
            ctx.log(f"in_span = 0 and the day statistics recomputed where the VEq was emptied ({len(r['days'])} "
                    f"day(s): {', '.join(f'DOY {d:03d}' for d in r['days'][:10])})")
        if r["lt"]:
            ctx.log("README and level terms: mean (VEq - GIM) without the hours that have no data: " +
                    "; ".join(f"{s} {r['old'].get(s, float('nan')):+.2f} -> {x:+.2f}" for s, x in r["new"].items()))
