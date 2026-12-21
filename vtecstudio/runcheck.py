"""The summary at the end of every run: problems, errors and skipped parts, in that order, and a confidence score.

Written at the end of the log file (a framed text box), on top of the report (a coloured box) and on the page of the
step (bold). The score (0-100) only uses numbers the run itself wrote; each part of it is listed with its reason.

4 · VTEC products (period folder):
  completion  25  steps that finished / steps of the plan; days processed / days with data
  physical    35  days whose VEq (M3, MSLM) is physically possible: daily mean -5 ... 250 TECU, GPS - GLONASS
                  level within 100 TECU, fit residual (sig_v) below 50 TECU
  GIM         25  median over the days of |product - CODE GIM| (M4, else M3): <= 2 TECU full marks, >= 10 TECU none
  flags       15  days without a quality flag (P3_01 Cell 3)
  If more than 10 % of the processed days are physically impossible the score is capped at 20 (NOT USABLE).
  If a step reports a problem of its own (e.g. the station position was not found, so a cell kept COTE's frame), the
  score is capped at 64 (LOW) (v0.21.11).
  An implausible E4 (median daily RMS of E4 - VEq > 3 TECU or a 15-min |E4 - VEq| > 30 TECU) is a problem and caps
  the score at 74 (MEDIUM) (v0.21.12).
3 · Station check: completion 30, data 20 (days found, tracking), receiver DCB vs GIM AUX 25, reference day VTEC -
  GIM 25.
2 · Global data: completion of the parts (100) - its inputs are external products, checked file by file.
Storm analysis: completion 40, quiet reference days found 30, the period's product score 30.

Grades: >= 85 high (usable), 65-84 medium (usable, read the problems), 40-64 low (use with care), < 40 not usable."""
from __future__ import annotations

import html
import re
from pathlib import Path

import numpy as np
import pandas as pd

VEQ_OK = (-5.0, 250.0)          # TECU: a daily mean VEq outside this range is not the ionosphere
GMR_OK = 100.0                  # TECU: GPS-alone - GLONASS-alone daily level (normal: a few TECU)
SIGV_OK = 50.0                  # TECU: residual sd of the day's fit (normal: below 3)


def grade(score: int) -> str:
    if score >= 85:
        return "HIGH - the results can be used"
    if score >= 65:
        return "MEDIUM - usable; read the problems listed"
    if score >= 40:
        return "LOW - use with care; check the problems before using the results"
    return "NOT USABLE - fix the problems first"


def _runs(dd) -> str:
    """[1, 2, 3, 7] -> '1-3, 7'."""
    out, a, b = [], None, None
    for x in sorted(set(dd)):
        if a is None:
            a = b = x
        elif x == b + 1:
            b = x
        else:
            out.append((a, b)); a = b = x
    if a is not None:
        out.append((a, b))
    return ", ".join(f"{p:03d}" if p == q else f"{p:03d}-{q:03d}" for p, q in out)


def _lin(x, good, bad):
    """1 at x <= good, 0 at x >= bad, linear between."""
    if x is None or not np.isfinite(x):
        return 0.0
    return float(np.clip((bad - x) / (bad - good), 0.0, 1.0))


def m4_rescued(o, doy: int) -> bool:
    """v0.22.22: a day whose daily M3 is impossible but whose M4 (built without the corrupt arcs) is plausible:
    daily mean of veq_M4_mslm in span inside VEQ_OK and its 1 % quantile above -10 TECU."""
    for f in (Path(o) / "FINAL").glob(f"*_*{doy:03d}_veq.csv"):
        if not re.search(rf"_\d{{4}}{doy:03d}_veq\.csv$", f.name):
            continue
        try:
            V = pd.read_csv(f, usecols=lambda c: c in ("veq_M4_mslm", "in_span"))
        except (OSError, ValueError):
            return False
        if "veq_M4_mslm" not in V:
            return False
        if "in_span" in V:
            V = V[pd.to_numeric(V.in_span, errors="coerce") == 1]
        v = pd.to_numeric(V.veq_M4_mslm, errors="coerce").dropna()
        return bool(len(v) > 100 and VEQ_OK[0] <= v.mean() <= VEQ_OK[1] and v.quantile(0.01) > -10)
    return False


def plausible(row) -> bool:
    """One day of batch_status: is the VEq physically possible?"""
    v = row.get("veq_M3_mean_mslm", np.nan)
    if not np.isfinite(v) or not (VEQ_OK[0] <= v <= VEQ_OK[1]):
        return False
    g = row.get("GmR_veq_mean_mslm", np.nan)
    if np.isfinite(g) and abs(g) > GMR_OK:
        return False
    for c in ("sig_v_G_mslm", "sig_v_R_mslm"):
        s = row.get(c, np.nan)
        if np.isfinite(s) and s > SIGV_OK:
            return False
    return True


# v0.22.19 (user, SOD3 2024): for every part that stopped, one sentence "if you accept this result, you miss ...",
# so the user can decide whether to run again. CORE = the steps the VTEC product files are made from.
CORE = {"P1_01": "the file inventory", "P1_05": "the navigation tables",
        "P3_01_C2": "the daily processing (M0, M3)", "P3_02_C2": "the bias model M4 (the main product)",
        "P3_03_C1": "the final product files (FINAL)"}
MISS = {
    "P3_01_C3": "the quality flags of the year (flagged days are then not marked; M4 takes its reference from all days)",
    "P3_01_C4": "the figures of arcs, slips and gaps per satellite (FS1-FS4)",
    "P3_02_C1": "the comparison of M3 with the CODE GIM per day",
    "P3_02_C3": "the validation figures against the GIM (F02, F03)",
    "P3_03_C2": "the read-back check of the product and the seasonal / 10-day figures",
    "P3_03_C4": "the satellite-mean STEC / VTEC figures (F19, F19b)",
    "P3_03_C5": "E4, the storm-resolving 30-s VEq (FINAL/HIGHRATE) and its difference maps - 5 · Storm analysis needs it",
    "P3_03_C6": "the diurnal double-maximum (DDM) analysis",
    "P3_03_R": "ROTI / ROT (irregularities) - 5 · Storm analysis and ROTI-H need it",
    "P3_03_H": "ROTI-H, the hourly ROTI after Kermarrec",
    "P3_03_S": "the single CSV files of the period (FINAL/SINGLE)",
    "P3_03_T": "the time-series figures of the product (FT1-FT4)",
    "P3_04_C2": "the receiver DCB through the period from M3 / M4 compared with CODE and the neighbouring GIM stations "
                "(table and figure F01) - a check of the receiver hardware, not used by any product",
    "P3_05_C1": "the effective shell-height test", "P3_05_C2": "the shell-height figures",
}
STATION_MISS = {
    "L2.5": "the station's own noise model (4 · VTEC products then sets its slip-detector thresholds from another "
            "source and says so in its log) and the receiver DCB (L2.6), which P3_04_C2 of 4 · VTEC products needs",
    "L2.6": "the receiver DCB, which P3_04_C2 of 4 · VTEC products needs",
    "L2.8": "the reference-day figures only (nothing else uses them)",
}


def _dependents(s: str, results: dict, cat) -> list[str]:
    if cat is None or not hasattr(cat, "steps"):
        return []
    out = []
    for t in results:
        seen, stack = set(), [t]
        while stack:
            u = stack.pop()
            for d in getattr(cat.steps.get(u), "depends_on", []) or []:
                if d not in seen:
                    seen.add(d)
                    stack.append(d)
        if s in seen:
            out.append(t)
    return out


def if_accepted(s: str, results: dict | None = None, cat=None) -> str:
    """One sentence: what is missing if the user accepts a result in which step s stopped."""
    if s in CORE:
        return (f"If you accept: {CORE[s]} is missing, so the VTEC product is incomplete - fix the cause and run "
                "again (finished days are reused).")
    dep = [d for d in _dependents(s, results or {}, cat) if d != s]
    return (f"If you accept: you miss {MISS.get(s, 'the tables and figures of this step')}"
            + (f", and what {', '.join(dep)} would have made from it" if dep else "")
            + "; the VTEC product files (FINAL) and the other steps are complete. Run 4 again to add it (only this "
              "step is recomputed).")


def if_accepted_station(e: str) -> str:
    k = e[:4]
    if k in STATION_MISS:
        return f"If you accept: you miss {STATION_MISS[k]}."
    return ""


def _step_lists(results: dict, cat=None):
    title = (lambda s: cat.steps[s].title if cat is not None and s in getattr(cat, "steps", {}) else s)
    errs = [f"{s} {title(s)}: {str(v)[7:].strip()[:220]} -> {if_accepted(s, results, cat)}"
            for s, v in results.items() if str(v).startswith("error")]
    skip = [f"{s} {title(s)}: {str(v)[9:].strip()}" for s, v in results.items() if str(v).startswith("skipped")]
    na = [f"{s} {title(s)}: {str(v)}" for s, v in results.items() if str(v).startswith(("not available", "not wired"))]
    return errs, skip, na


E4_RMS_MAX = 3.0        # TECU: median daily RMS of (E4 - VEq); POTS and COTE ~0.9, TRO1 with stale E4 files 8.9
E4_BIN_MAX = 30.0       # TECU: a 15-min mean of (E4 - VEq) beyond this is not ionospheric structure
E4_CAP = 74             # a broken E4 leaves the other products usable: at most MEDIUM


def e4_check(o: Path, skip_days=()) -> str:
    """Problem text if the E4 series of P3_03 Cell 5 is implausible, else ''."""
    fs = sorted(Path(o).glob("P3_03/diff_*min_M4_mslm_*.csv"))
    if not fs:
        return ""
    try:
        Y = pd.read_csv(fs[-1], usecols=lambda c: c in ("doy", "d2", "veq"))
    except (OSError, ValueError):
        return ""
    # v0.22.4: E4 - VEq on a day whose M4 is unusable, or where the VEq itself is impossible, says nothing about E4
    # (WTZZ DOY 109: '|E4 - VEq| 1184 TECU' was a broken M4 VEq of -1167 TECU; E4 was 15-43 TECU)
    Y = Y[~Y.doy.isin(list(skip_days))]
    if "veq" in Y:
        Y = Y[(pd.to_numeric(Y.veq, errors="coerce") >= VEQ_OK[0]) & (pd.to_numeric(Y.veq, errors="coerce") <= VEQ_OK[1])]
    if "d2" not in Y or Y.d2.notna().sum() < 10:
        return ""
    D = Y.groupby("doy").d2.apply(lambda v: float(np.sqrt(np.nanmean(v.to_numpy(float) ** 2))))
    med, mx = float(D.median()), float(Y.d2.abs().max())
    if med <= E4_RMS_MAX and mx <= E4_BIN_MAX:
        return ""
    return (f"E4 (storm-resolving VEq, P3_03 Cell 5) is implausible: median daily RMS of E4 - VEq {med:.2f} TECU "
            f"(expected below {E4_RMS_MAX:g}), largest 15-min |E4 - VEq| {mx:.0f} TECU. E4, its files (FINAL/HIGHRATE, "
            "single E4 file) and the DDM figures built on it should not be used; recompute P3_03 Cell 5.")


# v0.22.5 (ONS1 2024): F19b showed Jan-Mar only - the year table of P3_03 Cell 4 came from a cache of a run whose M4
# stopped after 70 days. The year tables that hold one row per product day are compared with the product days.
YEAR_TABLES = {"satmean_daily_*.csv": "F19b (P3_03 Cell 4, satellite-mean VTEC vs VEq)"}


def stale_year_tables(o: Path, prod: set) -> list[str]:
    out = []
    if not prod:
        return out
    for pat, what in YEAR_TABLES.items():
        for f in sorted((o / "P3_03").glob(pat)):
            try:
                have = set(int(x) for x in pd.read_csv(f, usecols=["doy"]).doy.dropna())
            except (OSError, ValueError, KeyError):
                continue
            miss = sorted(prod - have)
            if len(miss) > max(2, 0.02 * len(prod)):     # a few days without a satellite mean are normal
                out.append(f"the year table {f.name} of {what} holds {len(have & prod)} of {len(prod)} product days "
                           f"(missing DOY {_runs(miss)}): it was made by an earlier, shorter run. Run 4 · VTEC "
                           "products again (v0.22.5 rebuilds it by itself).")
    return out


def one_system_note(S) -> str:
    """v0.22.10 (COTE 2014): no GLONASS epoch in the fit on any processed day -> say so (the GPS vs GLONASS checks and
    every GLONASS figure / column are empty for this period - that is the data, not a failure)."""
    try:
        Q = S[S.status == "ok"]
        if len(Q) and "n_epochs_fit_R" in Q and float(pd.to_numeric(Q.n_epochs_fit_R, errors="coerce").fillna(0).sum()) == 0:
            return ("GPS only: no GLONASS observation was fitted on any processed day (the observation files have no "
                    "usable GLONASS data, or GLONASS is switched off) - the GPS vs GLONASS checks and the GLONASS columns "
                    "and figures are empty for this period")
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    return ""


def products(root, results: dict, cat=None, n_days: int | None = None, extra: list[str] | None = None) -> dict:
    """Checks of a run of 4 · VTEC products (root = the period folder)."""
    o = Path(root) / "outputs"
    errs, skip, na = _step_lists(results or {}, cat)
    probs, parts, notes0 = [], [], []
    n_plan = max(1, len(results or {}))
    n_ok = sum(str(v).startswith("ok") for v in (results or {}).values())
    S = None
    try:
        S = pd.read_csv(o / "P3_01" / "batch_status.csv")
    except (OSError, ValueError):
        pass
    days_ok = int((S.status == "ok").sum()) if S is not None and "status" in S else 0
    days_all = int(n_days or (len(S) if S is not None else 0))
    from . import shortperiod as _sp                 # v0.22.24 (HYDE one-day test): short periods
    short = 0 < days_all < _sp.SHORT_SCORE
    if 0 < days_all < _sp.FULL:
        notes0.append(f"SHORT PERIOD ({days_all} day{'s' if days_all != 1 else ''}): the daily product is complete; "
                      + "; ".join(f"{n} needs >= {k} days" for n, k, _ in _sp.needs(days_all))
                      + (" - the flags are not scored, the score covers the daily product" if short else "")
                      + "; about +-15 days around the days of interest are recommended")
    days_data = int((S.message.astype(str).str.contains("no observation file") == False).sum()) \
        if S is not None and "message" in S else days_all                                   # noqa: E712
    f_days = days_ok / max(1, days_data) if days_all else 0.0
    c = 25 * (0.6 * n_ok / n_plan + 0.4 * f_days)
    parts.append(("completion", c, 25, f"{n_ok} of {n_plan} steps finished; {days_ok} of {days_data} days with data "
                                       "processed"))
    # physical plausibility
    cap = None
    if S is not None and days_ok:
        Q = S[S.status == "ok"]
        good = Q.apply(lambda r: plausible(r.to_dict()), axis=1)
        resc = [int(d) for d in Q.doy[~good] if m4_rescued(o, int(d))]   # v0.22.22 (VARS DOY 116)
        if resc:
            good = good | Q.doy.astype(int).isin(resc)
            notes0.append(f"the daily processing (M3) of {len(resc)} day(s) was physically impossible (DOY "
                         + ", ".join(f"{d:03d}" for d in resc) + "); M4 was rebuilt without the corrupt arcs and is "
                         "plausible on these days: use M4 (M3 / M0 of these days are not usable)")
        nb = int((~good).sum())
        frac = float(good.mean())
        parts.append(("physical", 35 * frac, 35, f"{int(good.sum())} of {len(Q)} days with a possible VEq "
                                                 f"({VEQ_OK[0]:g} ... {VEQ_OK[1]:g} TECU)"))
        if nb:
            bad = Q[~good]
            v = bad.veq_M3_mean_mslm.abs() if "veq_M3_mean_mslm" in bad else pd.Series(dtype=float)
            ex = ", ".join(f"{int(d):03d}" for d in bad.doy.head(8))
            probs.append(f"{nb} of {len(Q)} processed days have a physically impossible VEq (daily mean up to "
                         f"{v.max():.3g} TECU; days {ex}{' ...' if nb > 8 else ''}). The daily processing did not "
                         "work for these days: every product built on them is wrong.")
            if nb > 0.10 * len(Q):
                cap = 20
                capwhy = "capped at 20 because more than 10 % of the processed days are physically impossible"
    else:
        parts.append(("physical", 0.0, 35, "no processed day"))
    # GIM
    vd = sorted(o.glob("P3_02/validation_daily_*.csv"))
    gd = sorted(o.glob("P3_02/gim_daily_*.csv"))
    off, label = None, ""
    try:
        if vd:
            V = pd.read_csv(vd[-1])
            col = "mean|veq_M4_mslm" if "mean|veq_M4_mslm" in V and V["mean|veq_M4_mslm"].notna().any() \
                else "mean|veq_M3_mslm"
            off, label = float(V[col].abs().median()), col.split("|")[1]
        elif gd:
            G = pd.read_csv(gd[-1])
            if "off_veq_M3_mslm_mean" in G:
                off, label = float(G.off_veq_M3_mslm_mean.abs().median()), "veq_M3_mslm"
    except (OSError, ValueError, KeyError):
        pass
    if off is None:
        parts.append(("GIM", 0.0, 25, "no comparison with the GIM in this run"))
    else:
        parts.append(("GIM", 25 * _lin(off, 2.0, 10.0), 25, f"median |{label} - GIM| = {off:.3g} TECU"))
        if off > 5:
            probs.append(f"The product differs from the CODE GIM by {off:.3g} TECU (median of the daily means; "
                         "a good day is within 1-3 TECU).")
    # flags
    try:
        F = pd.read_csv(o / "P3_01" / "year_qc_flags.csv")
        nf = int(F.qc_flags.notna().sum() if "qc_flags" in F else 0)
        nd = max(1, len(F))
        if short:                                    # v0.22.24: the flags compare the days with each other
            parts.append(("flags", 0.0, 0, f"not applicable: {days_all} day(s), the flags need >= "
                                           f"{_sp.SHORT_SCORE} days to compare; {nf} of {len(F)} flagged"))
            if nf:
                notes0.append(f"{nf} of {len(F)} days carry a quality flag (P3_01 Cell 3) - with fewer than "
                              f"{_sp.SHORT_SCORE} days the flags are not scored")
        else:
            parts.append(("flags", 15 * (1 - nf / nd), 15, f"{nf} of {len(F)} days flagged"))
        if nf > 0.5 * nd and not short:
            probs.append(f"{nf} of {len(F)} days carry a quality flag (P3_01 Cell 3).")
    except (OSError, ValueError):
        parts.append(("flags", 0.0, 15, "no flag table"))
    if S is not None and "status" in S:
        E = S[(S.status != "ok") & ~S.message.astype(str).str.contains("no observation file")] \
            if "message" in S else S[S.status != "ok"]
        if len(E):
            ex = "; ".join(f"DOY {int(r.doy):03d}: {str(r.message)[:90]}" for r in E.head(4).itertuples())
            probs.append(f"{len(E)} day(s) of the daily processing stopped with an error ({ex}"
                         f"{' ...' if len(E) > 4 else ''}).")
    nodata = []                     # v0.22.8: data missing at the source - reported, never counted in the score
    one_sys = one_system_note(S)
    if days_all and days_data < days_all:
        miss = []
        if S is not None and "message" in S:
            miss = sorted(int(d) for d in S.doy[S.message.astype(str).str.contains("no observation file")])
        nodata.append(f"{days_all - days_data} of {days_all} days have no observation file"
                      + (f" (DOY {_runs(miss)})" if miss else "") + ": no VTEC on these days (nothing is filled in); "
                      "figures over the period have a gap there")
    # v0.22.3: days with a FINAL product. ONS1 2024: M4 stopped (out of memory), the export wrote 70 of 366 days and the
    # summary still said "366 of 366 days processed - problems: none" (score 84, MEDIUM - usable).
    gap_lines, notes = [], list(notes0)
    if "P3_03_C1" in (results or {}) or (o / "FINAL").exists():
        from . import gaps as _gaps
        want = set(int(d) for d in S.doy[S.status == "ok"]) if S is not None and "status" in S else set()
        prod = _gaps.product_days(o / "FINAL")
        if want:
            missing = sorted(want - prod)
            if missing:
                cause = missing_cause(o, results or {}, missing)
                probs.append(f"{len(missing)} of {len(want)} processed days have NO final VTEC product (DOY "
                                f"{_runs(missing)}): {cause}. Run 4 · VTEC products again for this period (finished days "
                                "are kept).")
                part = [s for s, v in (results or {}).items() if str(v).startswith("ok") and cat is not None
                        and s in getattr(cat, "steps", {}) and "P3_03_C1" in _upstream_ids(cat, s)]
                if part:
                    probs.append(f"these steps ran on only {len(want & prod)} of {len(want)} days (the days with a "
                                    "product): " + ", ".join(part))
                parts[0] = ("completion", 25 * (0.6 * n_ok / n_plan + 0.4 * len(want & prod) / max(1, days_data)), 25,
                            f"{n_ok} of {n_plan} steps finished; {len(want & prod)} of {days_data} days with data have "
                            "a final product")
                _c = 45 if len(missing) > 0.10 * len(want) else 74
                if _c < (cap or 101):
                    cap, capwhy = _c, f"at most {_c} because {len(missing)} of {len(want)} days have no final product"
        stale = stale_year_tables(o, prod)           # v0.22.5: year tables of the cells made from fewer days
        if stale:
            probs += stale
            if 74 < (cap or 101):
                cap, capwhy = 74, "at most 74 because a year table was made from fewer days than the product has"
        try:                                         # gaps inside the product days (in_span = 0)
            G = _gaps.product_gaps(o / "FINAL", sorted(prod))
            if len(G):
                gap_lines = _gaps.lines(G)
                G.to_csv(o / "FINAL" / "days_with_gaps_inside.csv", index=False)
        except OSError:
            pass
    # v0.22.4: day-health table - every model judged per day with fixed limits (dayhealth.py)
    bad4 = set()
    try:
        from . import dayhealth as _dh
        H = _dh.table(o)
        if len(H):
            H.to_csv(o / "FINAL" / "day_health.csv", index=False)
            bad4 = set(int(x) for x in _dh.bad_days(H, "M4").doy)
            for ln in _dh.lines(H):
                # v0.22.8 (WTZZ 2024: M3 -9 TECU on DOY 352 held the score at 84 although M4, the product, was fine):
                # only the main product (M4, E4) is a problem; a secondary model (M3, M0) on a few days is a note
                main = ln.startswith(("M4 ", "E4 "))
                (probs if ("not usable" in ln and main) else notes).append(ln)
            if len(bad4):
                _c = 45 if len(bad4) > 0.10 * len(H) else 84
                if _c < (cap or 101):
                    cap, capwhy = _c, (f"at most {_c} because a model is not usable on {len(bad4)} of {len(H)} "
                                       "product days (M4, the main product; day_health.csv)")
            n3 = len(_dh.bad_days(H, "M3"))
            if n3 > 0.10 * len(H) and 74 < (cap or 101):
                cap, capwhy = 74, f"at most 74 because M3 is not usable on {n3} of {len(H)} product days (day_health.csv)"
            # v0.22.15 (KIR0 2024): days where M4 had no bias reference are M3 in disguise - said and counted
            rp, rn = _dh.ref_lines(H)
            if short and rp:                         # v0.22.24: M4 cannot have a reference with < 10 days
                rn = [f"{x} - expected: the period has {days_all} day(s), M4 needs >= 10 unflagged days per "
                      "satellite" for x in rp] + rn
                rp = []
            probs += rp
            notes += rn
            nr = len(_dh.no_reference_days(H)) if not short else 0
            if nr:
                _c = 74 if nr > 0.10 * len(H) else 94
                if _c < (cap or 101):
                    cap, capwhy = _c, (f"at most {_c} because M4 had no bias reference on {nr} of {len(H)} product "
                                       "days (there M4 = M3; day_health.csv, column M4_ref)")
    except Exception as e:                           # noqa: BLE001 - the check must never stop the summary
        notes.append(f"day-health table not made: {type(e).__name__}: {e}")
    try:                                             # v0.22.21: levelled-share flag adapted to the station (VARS)
        import json as _json
        _fr = _json.loads((o / "P3_01" / "flag_rule.json").read_text(encoding="utf-8"))
        if _fr.get("adapted"):
            notes.append(_fr["text"])
    except (OSError, ValueError, KeyError):
        pass
    try:                                             # v0.22.11: negative VEq flagged, receiver steps, iterative M4
        from . import m4fix as _m4f, negflag as _nf
        notes += _m4f.summary_lines(o)
        _ln = _nf.summary_line(o)
        if _ln:
            notes.append(_ln)
    except Exception as e:                           # noqa: BLE001
        notes.append(f"negative-VEq / M4 notes not made: {type(e).__name__}: {e}")
    e4 = e4_check(o, bad4)                           # v0.21.12: the storm-resolving E4 (P3_03 Cell 5) is checked too
    if e4:
        probs.append(e4)
        if E4_CAP < (cap or 101):
            cap, capwhy = E4_CAP, f"at most {E4_CAP} because E4 itself is implausible"
    from . import sysres as _sr                      # v0.22.27 (NYAL 2024): out of memory inside a step that finished
    oom = [x for x in (extra or []) if _sr.out_of_memory(x)]  # = a part not computed (error, at most 84), not a
    for x in oom:                                    # wrong result (the 64 cap is for a wrong station frame)
        sid = str(x).split(":", 1)[0].strip()
        errs.append(f"{str(x).rstrip('.')} - the step finished without these parts -> {if_accepted(sid, results, cat)}")
    frame = [x for x in (extra or []) if x not in oom]
    probs += frame                                   # problems reported by the steps (e.g. station position not found)
    if frame:
        if 64 < (cap or 101):                        # results with a wrong station frame: at most LOW
            cap, capwhy = 64, "at most 64 because a step reported a problem of its own"
    probs += [f"not run: {x}" for x in na]
    c = _finish("4 · VTEC products", parts, probs, errs, skip, cap)
    c["gaps"] = gap_lines
    c["notes"] = ([one_sys] if one_sys else []) + notes
    c["nodata"] = nodata
    if c.get("capped") and "capwhy" in locals():
        c["cap_reason"] = capwhy
    return c


def _upstream_ids(cat, sid: str) -> set:
    seen, stack = set(), list(cat.steps[sid].depends_on)
    while stack:
        d = stack.pop()
        if d not in seen and d in cat.steps:
            seen.add(d)
            stack += cat.steps[d].depends_on
    return seen


def missing_cause(o: Path, results: dict, missing: list[int]) -> str:
    """Why these days have no final product, from the step results and the per-day status files."""
    o = Path(o)
    why = []
    r2 = str(results.get("P3_02_C2", ""))
    if r2.startswith("error"):
        why.append("the bias model M4 (P3_02_C2) stopped - " + r2[6:].strip()[:160])
    try:
        S = pd.read_csv(o / "P3_01" / "batch_status.csv", usecols=["doy", "status"])
        no_daily = sorted(set(missing) - set(int(d) for d in S.doy[S.status == "ok"]))
        if no_daily:
            why.append(f"no daily processing result for DOY {_runs(no_daily)}")
    except (OSError, ValueError):
        pass
    try:
        M = pd.concat([pd.read_csv(f) for f in sorted(o.glob("P3_02/m4/m4_status_*.csv"))])
        ok4 = set(int(d) for d in M.doy[M.status == "ok"])
        no4 = sorted(set(missing) - ok4)
        if no4:
            msg = M[M.doy.isin(no4) & (M.status != "ok")].message.astype(str)
            oom = msg.str.contains("MemoryError|out of memory", case=False).sum()
            why.append(f"no M4 result for DOY {_runs(no4)}" + (f" ({oom} of them out of memory)" if oom else ""))
    except (OSError, ValueError, AttributeError):
        if not r2.startswith("error"):
            why.append("no M4 result (P3_02_C2 did not run)")
    return "; ".join(why) or "the export (P3_03_C1) did not write them - see its lines in the log"


def station(lines: list[str], mf: dict | None = None) -> dict:
    """Checks of 3 · Station check from its own log lines."""
    txt = "\n".join(lines)
    probs, errs, skip, parts = [], [], [], []
    stopped = re.search(r"STOPPED: (.*)", txt)
    if stopped:
        errs.append(stopped.group(1)[:220])
    for m in re.finditer(r"(L2[^:]*figures[^:]*): failed - (.*)", txt):
        errs.append(f"{m.group(1)}: {m.group(2)[:200]}")
    if "the full report failed" in txt:
        errs.append("full report failed - a plain report was written")
    # v0.21.14 (ONSA 2024): L2.5 failed on all 366 days and L2.8 failed, but the box said "Errors: none"
    for m in re.finditer(r"(L2\.\d) STOPPED: ([^\n]*)", txt):
        errs.append(f"{m.group(1)}: {m.group(2)[:260]}")
    for m in re.finditer(r"(L2\.\d) [^\n:]*: failed - ([^\n]*)", txt):
        e_ = f"{m.group(1)}: {m.group(2)[:260]}"
        if e_ not in errs and "figures" not in m.group(0):
            errs.append(e_)
    day_err = re.findall(r"L2\.5 DOY (\d{3}): ([A-Za-z]*Error[^\n]*)", txt)
    if day_err and not any(e.startswith("L2.5") for e in errs):
        probs.append(f"L2.5: {len(day_err)} day(s) could not be decoded (first DOY {day_err[0][0]}: "
                     f"{day_err[0][1][:160]})")
    for m in re.finditer(r"(L2\.\d)[^\n]*(skipped)[^\n]*", txt):
        skip.append(m.group(0)[:200])
    done = "Station check done" in txt
    parts.append(("completion", 30.0 * (1.0 if done and not errs else 0.5 if done else 0.0), 30,
                  "finished" + (f" with {len(errs)} error(s)" if errs else "") if done else "did not finish"))
    m = re.search(r"L2\.1 files: (\d+) days with observation files \(of (\d+) asked\)", txt)
    tr = [float(x) for x in re.findall(r"(?:GPS|GLONASS) (\d+\.\d) %, ", txt.split("L2.2 tracking")[-1][:200])] \
        if "L2.2 tracking" in txt else []
    fd = 1.0 if m and int(m.group(1)) > 0 else 0.0   # v0.22.8: days without a file are not counted (missing at source)
    ft = (np.mean(tr) / 100.0) if tr else fd
    parts.append(("data", 20 * (0.5 * fd + 0.5 * min(1.0, ft / 0.95)), 20,
                  (f"{m.group(1)} of {m.group(2)} days" if m else "days unknown")
                  + (f"; tracked {', '.join(f'{x:.1f} %' for x in tr)}" if tr else "")))
    nodata = []
    if m and int(m.group(1)) < int(m.group(2)):
        nodata.append(f"{int(m.group(2)) - int(m.group(1))} of {m.group(2)} days have no observation file")
    d = re.search(r"receiver DCB GPS: ours ([-+0-9.]+) ns.*?ours - GIM ([-+0-9.]+)", txt)
    if d:
        x = abs(float(d.group(2)))
        parts.append(("receiver DCB", 25 * _lin(x, 1.0, 5.0), 25, f"GPS receiver DCB - GIM AUX = {d.group(2)} ns"))
        if x > 2:
            probs.append(f"Receiver DCB differs from the GIM's by {d.group(2)} ns.")
    elif "receiver DCB GPS" in txt:
        parts.append(("receiver DCB", 15.0, 25, "estimated; station not in the GIM AUX block (no external check)"))
    else:
        why = "not estimated: L2.5 failed" if any(e.startswith("L2.5") for e in errs) else "not estimated in this run"
        parts.append(("receiver DCB", 0.0, 25, why))
    r = re.search(r"calibrated VTEC - GIM ([-+0-9.]+) TECU", txt)
    if r:
        x = abs(float(r.group(1)))
        parts.append(("reference day", 25 * _lin(x, 2.0, 8.0), 25, f"calibrated VTEC - GIM = {r.group(1)} TECU"))
        if x > 4:
            probs.append(f"Reference day: calibrated VTEC - GIM = {r.group(1)} TECU.")
    else:
        parts.append(("reference day", 0.0, 25, "reference day (L2.8) failed" if any(e.startswith("L2.8") for e in errs)
                      else "reference day (L2.8) not run"))
    errs = [e + (f" -> {if_accepted_station(e)}" if if_accepted_station(e) else "") for e in errs]
    c = _finish("3 · Station check", parts, probs, errs, skip, None)
    c["nodata"] = nodata
    return c


def global_(mf: dict) -> dict:
    """Checks of 2 · Global data from its manifest."""
    P = (mf or {}).get("parts", {})
    errs = [f"{k}: {v.get('why', 'failed')}" for k, v in P.items() if str(v.get("status")) == "failed"]
    ok = [k for k, v in P.items() if str(v.get("status")) == "ok"]
    probs = []
    if (mf or {}).get("internet_failed"):
        probs.append(f"internet downloads failed: {mf['internet_failed']}")
    for k, v in P.items():
        for key in ("days_missing", "missing_days"):
            if v.get(key):
                probs.append(f"{k}: missing days {v[key]}")
    n = max(1, len(P))
    parts = [("completion", 100.0 * len(ok) / n, 100, f"{len(ok)} of {len(P)} parts ok")]
    return _finish("2 · Global data", parts, probs, errs, [], None)


def storm(lines: list[str], period_score: int | None = None, n_quiet: int | None = None) -> dict:
    txt = "\n".join(lines)
    errs = [m.group(0)[:220] for m in re.finditer(r"(?:failed|ERROR|Error)[^\n]*", txt)]
    probs = [m.group(0)[:220] for m in re.finditer(r"(?:WARNING|only \d+ quiet)[^\n]*", txt)]
    parts = [("completion", 40.0 if not errs else 10.0, 40, "finished" if not errs else "stopped")]
    nq = n_quiet if n_quiet is not None else len(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", txt.split("quiet")[-1][:300]))
    parts.append(("quiet days", 30 * min(1.0, (nq or 0) / 5), 30, f"{nq} quiet reference days"))
    parts.append(("product", 30 * (period_score or 0) / 100, 30,
                  f"score of the period's VTEC products {period_score}" if period_score is not None else
                  "score of the period's VTEC products unknown"))
    m = re.search(r"no quiet day available[^\n]*", txt)     # v0.22.21: say why (VARS 2024: every day flagged)
    if m:
        probs.append(m.group(0)[:400])
    if period_score is not None and period_score < 40:
        probs.insert(0, f"the VTEC products of this period scored {period_score}/100 (NOT USABLE) - the storm "
                        "analysis is built on them")
    return _finish("Storm analysis", parts, probs, errs, [], 20 if period_score is not None and period_score < 40
                   else None)


def _finish(what, parts, probs, errs, skip, cap) -> dict:
    tot = sum(p[2] for p in parts)                   # v0.22.24: a part 'not applicable' (max 0) is left out and the
    score = int(round(sum(p[1] for p in parts) * (100.0 / tot if 0 < tot < 100 else 1.0)))   # rest scaled to 100
    capped = cap is not None and score > cap
    if capped:
        score = cap
    probs = list(probs)
    if errs and score > 84:
        score = 84
    return {"what": what, "score": score, "grade": grade(score), "parts": parts, "problems": probs, "errors": errs,
            "skipped": skip, "capped": capped}


def codes_line(c: dict) -> str:
    """v0.22.19: 'CODES: PRO-13 · NOTE-02 · CAP-08 (look them up in docs/PROBLEM_CODES.md)' or ''."""
    cc = c.get("codes") or []
    return (f"CODES: {' · '.join(cc)} (look them up in docs/PROBLEM_CODES.md)" if cc else "")


def box_text(c: dict, title: str = "") -> str:
    from . import problemcodes
    c = problemcodes.label(c)
    w = 100
    L = ["=" * w, f"  SUMMARY  {c['what']}{(' - ' + title) if title else ''}",
         f"  CONFIDENCE SCORE: {c['score']} / 100  ->  {c['grade']}"]
    if codes_line(c):
        L.append("  " + codes_line(c))
    L.append("-" * w)
    if c.get("nodata"):
        L.append("  0. DATA NOT AVAILABLE (missing at the source; not counted in the score): " + str(len(c["nodata"])))
        L += [f"    o {x}" for x in c["nodata"]]
    for head, key, mark in (("1. PROBLEMS (results that look wrong)", "problems", "!"),
                            ("2. ERRORS (parts that stopped)", "errors", "x"),
                            ("3. SKIPPED (not run because a part before failed)", "skipped", "-")):
        items = c[key]
        L.append(f"  {head}: {len(items) if items else 'none'}")
        L += [f"    {mark} {x}" for x in items]
    if c.get("gaps"):
        L.append(f"  4. DAYS WITH GAPS INSIDE THE DAY (hours without data; VEq there is the smooth fit, not measured): "
                 f"{len(c['gaps'])}")
        L += [f"    ~ {x}" for x in c["gaps"]]
    if c.get("notes"):
        L.append(f"  5. CORRECTIONS AND NOTES: {len(c['notes'])}")
        L += [f"    + {x}" for x in c["notes"]]
    L.append("-" * w)
    L.append("  HOW THE SCORE IS MADE: " + "; ".join(f"{n} {v:.0f}/{m} ({why})" for n, v, m, why in c["parts"])
             + (f"; {c['cap_reason']}" if c.get("cap_reason") else
                f"; capped at {c['score']}" if c.get("capped") else "")
             + ("; at most 84 when a part stopped with an error" if c["errors"] else "")
             + (f" [{problemcodes.cap_code(c)}]" if problemcodes.cap_code(c) else ""))
    L.append("=" * w)
    return "\n".join(L)


def box_html(c: dict, title: str = "") -> str:
    from . import problemcodes
    c = problemcodes.label(c)
    col = "#1f8a70" if c["score"] >= 85 else "#c77700" if c["score"] >= 40 else "#c0392b"
    e = html.escape
    rows = []
    if c.get("nodata"):
        rows.append("<div style='margin-top:6px'><b>0. Data not available (missing at the source; not counted in the "
                    f"score): {len(c['nodata'])}</b><ul style='margin:2px 0 0 18px'>"
                    + "".join(f"<li>{e(x)}</li>" for x in c["nodata"]) + "</ul></div>")
    for head, key in (("1. Problems (results that look wrong)", "problems"), ("2. Errors (parts that stopped)", "errors"),
                      ("3. Skipped (not run because a part before failed)", "skipped")):
        items = c[key]
        rows.append(f"<div style='margin-top:6px'><b>{e(head)}: {len(items) if items else 'none'}</b>"
                    + ("<ul style='margin:2px 0 0 18px'>" + "".join(f"<li><b>{e(x)}</b></li>" for x in items)
                       + "</ul>" if items else "") + "</div>")
    if c.get("gaps"):
        rows.append("<div style='margin-top:6px'><b>4. Days with gaps inside the day (VEq there is the smooth fit, not "
                    f"measured): {len(c['gaps'])}</b><ul style='margin:2px 0 0 18px'>"
                    + "".join(f"<li>{e(x)}</li>" for x in c["gaps"]) + "</ul></div>")
    if c.get("notes"):
        rows.append(f"<div style='margin-top:6px'><b>5. Corrections and notes: {len(c['notes'])}</b>"
                    "<ul style='margin:2px 0 0 18px'>" + "".join(f"<li>{e(x)}</li>" for x in c["notes"]) + "</ul></div>")
    how = "; ".join(f"{e(n)} {v:.0f}/{m} ({e(why)})" for n, v, m, why in c["parts"])
    if c.get("cap_reason"):
        how += "; " + e(c["cap_reason"])
    elif c.get("capped"):
        how += f"; capped at {c['score']}"
    if c["errors"]:
        how += "; at most 84 when a part stopped with an error"
    if problemcodes.cap_code(c):
        how += f" [{problemcodes.cap_code(c)}]"
    codes = (f"<div style='margin-top:4px;font-size:14px'><b>Codes:</b> {e(' · '.join(c['codes']))} "
             "<span style='color:#666;font-size:12px'>(look them up in docs/PROBLEM_CODES.md)</span></div>"
             if c.get("codes") else "")
    return (f"<div style='border:3px solid {col};border-radius:8px;padding:10px 14px;margin:10px 0;"
            f"background:#fff'><div style='font-size:17px'><b>Summary - {e(c['what'])}"
            f"{(' · ' + e(title)) if title else ''}</b></div>"
            f"<div style='font-size:20px;color:{col};margin-top:4px'><b>Confidence score: {c['score']} / 100 - "
            f"{e(c['grade'])}</b></div>{codes}{''.join(rows)}"
            f"<div style='margin-top:6px;font-size:12px;color:#555'>How the score is made: {how}</div></div>")
