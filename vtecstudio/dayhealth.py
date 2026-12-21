"""Day-health table (v0.22.4): for every product day and model (M0, M3, M4, E4) - usable or not, and why.

General checks with FIXED limits (a limit taken relative to the same day lets a day that is bad as a whole call itself
fine - WTZZ 2024 DOY 109: in_span was judged against the day's own median uncertainty, ~250 TECU, so every epoch of a
broken M4 day was 'in span'):
  VEq (5-min, hours supported by data, in_span = 1): within VEQ_OK; median formal sd below SD_MAX;
  M4 fit (m4_status): residual sig_v below SIGV_MAX TECU for GPS and GLONASS;
  E4 (FINAL/HIGHRATE): within VEQ_OK on >= 99 % of its epochs; median |E4 - VEq M4| below E4_DIFF_MAX where M4 is usable.
Corrupt arcs removed before M4 (arccheck.py) are listed with their day.
v0.22.11 (COTE 2014, negative VEq M4): a model with a total uncertainty (sdtot: M4, M3) is not usable when a 5-min
value in span lies below -max(NEG_MIN, NEG_K x sdtot) - a minimum slightly below 0 in polar-night VTEC of 1-4 TECU is
consistent with zero and is only flagged per epoch (neg_flag, negflag.py); M4 is also not usable when the day's data
disagree with the 31-day bias prior (prior_z_rms above PRIOR_Z_MAX after the iterative M4) or when too few satellites
are left (fewer than NSAT_MIN or than NSAT_FRAC of the year's median, e.g. a broken receiver day). Written to FINAL/day_health_<year>.csv and used by
the score, the report and the storm analysis ("M4 not usable on DOY ..." instead of a wrong E4 message).
v0.22.15 (KIR0 2024: M4 silently equal to M3 for 29 days): column M4_ref = where M4's bias priors came from - the
31-day window, a wider window (+-30 / +-45 days, m4fix.py) or none. A day where fewer than REF_MIN_SHARE of the fitted
satellites have a prior has NO bias reference: M4 is then the day's free M3 (the station's own values, nothing
removed), not the level-stabilised product - reported by ref_lines() and counted in the score (runcheck).
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

VEQ_OK = (-5.0, 250.0)
SD_MAX = 5.0           # TECU: median formal sd of a usable VEq (normal 0.1-0.5)
SIGV_MAX = 20.0        # TECU: residual of a usable M4 fit (normal 0.2-0.5; WTZZ DOY 109 911-1230)
E4_DIFF_MAX = 3.0      # TECU: median |E4 - VEq M4| (normal 0.2-0.6)
NEG_MIN, NEG_K = 5.0, 3.0   # v0.22.11: VEq below -max(5, 3 sdtot) in span = significantly negative, day not usable
PRIOR_Z_MAX = 3.0      # v0.22.11: prior_z_rms (MSLM) above this = data in conflict with the 31-day prior (median ~0.8)
NSAT_MIN, NSAT_FRAC = 10, 0.40   # v0.22.11: satellites in the M4 fit (COTE 2014 DOY 101: 6, DOY 110: 7)
REF_MIN_SHARE = 0.25   # v0.22.15: fewer fitted satellites with a bias prior than this share = no bias reference
MODELS = (("M4", "veq_M4_mslm", "sd_M4_mslm"), ("M3", "veq_M3_mslm", "sd_M3_mslm"),
          ("M0", "veq_M0_mslm", None))


def _m4_status_why(M: pd.DataFrame, d: int, nsat_med: float) -> list[str]:
    """v0.22.11: reasons from the M4 status of the day (prior conflict, too few satellites)."""
    out = []
    if d not in M.index:
        return out
    r = M.loc[d]
    z = pd.to_numeric(pd.Series([r.get("prior_z_rms_mslm", np.nan)]), errors="coerce").iloc[0]
    if np.isfinite(z) and z > PRIOR_Z_MAX:
        drp = str(r.get("m4_iter_dropped", "") or "")
        drp = "" if drp == "nan" else drp
        out.append(f"prior conflict: prior_z_rms {z:.1f} (above {PRIOR_Z_MAX:g}; the day's data disagree with the "
                   f"31-day bias prior" + (f", after leaving out {drp}" if drp else "") + ")")
    n = pd.to_numeric(pd.Series([r.get("n_sats", np.nan)]), errors="coerce").iloc[0]
    if np.isfinite(n):
        lim = max(NSAT_MIN, NSAT_FRAC * nsat_med) if np.isfinite(nsat_med) else NSAT_MIN
        if n < lim:
            out.append(f"only {int(n)} satellites in the fit (fewer than {lim:.0f}"
                       + (f"; year median {nsat_med:.0f}" if np.isfinite(nsat_med) else "") + ")")
    return out
VEQ_RE = re.compile(r"_(\d{4})(\d{3})_veq\.csv$")


def _m4_ref(M: pd.DataFrame, d: int) -> tuple[str, float]:
    """v0.22.15: (text, share of the fitted satellites with a bias prior) of the day, from m4_status. Results of
    v0.22.14 and older have only n_free_mslm: the share is known, the window width not."""
    if d not in M.index:
        return "", np.nan
    r = M.loc[d]
    num = lambda k: pd.to_numeric(pd.Series([r.get(k, np.nan)]), errors="coerce").iloc[0]
    n, nf = num("n_sats"), num("n_free_mslm")
    if not (np.isfinite(n) and n > 0 and np.isfinite(nf)):
        return "", np.nan
    npri = num("n_prior_mslm")
    npri = npri if np.isfinite(npri) else n - nf
    share = float(npri / n)
    nw, hmax = num("n_prior_wide_mslm"), num("ref_half_max_mslm")
    if share < REF_MIN_SHARE:
        return (f"no bias reference: {int(npri)} of {int(n)} satellites have a prior (too few unflagged days"
                + (f" even in DOY +-{hmax:.0f}" if np.isfinite(hmax) and hmax > 15 else
                   " in the window" if np.isfinite(nw) else " in DOY +-15") + ") - M4 = the free M3 of the day"), share
    if np.isfinite(nw) and nw > 0:
        return f"wider window: {int(nw)} of {int(n)} satellites took their prior from up to DOY +-{hmax:.0f}", share
    if npri < n:
        return f"31-day window; {int(n - npri)} of {int(n)} satellites free (too few days of their own)", share
    return "31-day window", share


def _verdict(v: pd.Series, sd: pd.Series | None, sdtot: pd.Series | None = None) -> str:
    v = pd.to_numeric(v, errors="coerce")
    if sdtot is not None:                       # v0.22.11: the limit below 0 follows the total uncertainty
        st = pd.to_numeric(sdtot, errors="coerce").reindex(v.index)
        low = -np.maximum(NEG_MIN, NEG_K * st.fillna(0).to_numpy(float))
        ok = v.notna().to_numpy()
        if not ok.any():
            return "no value"
        vv = v.to_numpy(float)
        bad = ok & (vv < low)
        hi = float(np.nanmax(vv))
        if bad.any():
            k = int(np.flatnonzero(bad)[np.argmin(vv[bad])])
            return (f"significantly negative VEq on {int(bad.sum())} epoch(s), lowest {vv[k]:.1f} TECU "
                    f"(below -max({NEG_MIN:g}, {NEG_K:g} sdtot) = {low[k]:.1f})")
        if hi > VEQ_OK[1]:
            return f"VEq up to {hi:.0f} TECU (above {VEQ_OK[1]:g})"
        v = v.dropna()
    else:
        v = v.dropna()
        if not len(v):
            return "no value"
        lo, hi = float(v.min()), float(v.max())
        if lo < VEQ_OK[0] or hi > VEQ_OK[1]:
            return f"VEq {lo:.0f} ... {hi:.0f} TECU (outside {VEQ_OK[0]:g} ... {VEQ_OK[1]:g})"
    if sd is not None:
        s = float(pd.to_numeric(sd, errors="coerce").median())
        if np.isfinite(s) and s > SD_MAX:
            return f"median uncertainty {s:.0f} TECU (above {SD_MAX:g})"
    return ""


def table(root, year: int | None = None) -> pd.DataFrame:
    """root = period folder (or its outputs folder)."""
    o = Path(root)
    o = o / "outputs" if (o / "outputs").exists() else o
    fin = o / "FINAL"
    try:
        M = pd.concat([pd.read_csv(f) for f in sorted(o.glob("P3_02/m4/m4_status_*.csv"))]).drop_duplicates(
            "doy", keep="last").set_index("doy")
    except (ValueError, OSError):
        M = pd.DataFrame()
    try:
        C = pd.concat([pd.read_csv(f) for f in sorted(o.glob("P3_02/m4/corrupt_arcs_*.csv"))])
    except (ValueError, OSError):
        C = pd.DataFrame(columns=["doy", "sv", "arc_id", "action"])
    nsat_med = float(pd.to_numeric(M.n_sats, errors="coerce").median()) if "n_sats" in M else float("nan")
    rows = []
    for f in sorted(fin.glob("*_veq.csv")):
        m = VEQ_RE.search(f.name)
        if not m or (year is not None and int(m.group(1)) != int(year)):
            continue
        d = int(m.group(2))
        try:
            Q = pd.read_csv(f)
        except (OSError, ValueError):
            continue
        sp = Q[pd.to_numeric(Q.get("in_span", 1), errors="coerce").fillna(0) == 1] if "in_span" in Q else Q
        r = {"doy": d, "span_h": round(len(sp) * 5 / 60, 2)}
        for name, col, sdc in MODELS:
            if col not in Q:
                continue
            stc = col.replace("veq_", "sdtot_")
            why = _verdict(sp[col], sp[sdc] if sdc and sdc in sp else None, sp[stc] if stc in sp else None)
            if name == "M4":
                for w in _m4_status_why(M, d, nsat_med):
                    why = (why + "; " if why else "") + w
            if name == "M4":
                r["M4_ref"], r["M4_prior_share"] = _m4_ref(M, d)
            if name == "M4" and d in M.index:
                for s_ in ("sig_v_G_mslm", "sig_v_R_mslm"):
                    x = float(M.loc[d].get(s_, np.nan)) if s_ in M else np.nan
                    if np.isfinite(x) and x > SIGV_MAX:
                        why = (why + "; " if why else "") + f"fit residual {s_[6]} {x:.0f} TECU (above {SIGV_MAX:g})"
            r[f"{name}_ok"], r[f"{name}_why"] = not why, why
        e4f = next(iter(sorted(fin.glob(f"HIGHRATE/*_{m.group(1)}{d:03d}_veqE4.csv.gz"))), None)
        if e4f is not None:
            try:
                E = pd.read_csv(e4f, usecols=lambda c: c in ("t_gps", "veq_E4"))
                e = E.veq_E4.dropna()
                why = ""
                if len(e) and ((e < VEQ_OK[0]) | (e > VEQ_OK[1])).mean() > 0.01:
                    why = f"E4 outside {VEQ_OK[0]:g} ... {VEQ_OK[1]:g} TECU on {100 * ((e < VEQ_OK[0]) | (e > VEQ_OK[1])).mean():.0f} % of epochs"
                if r.get("M4_ok") and "veq_M4_mslm" in sp and len(e):
                    k = ((E.t_gps // 300) * 300).astype(np.int64)
                    j = pd.Series(sp.veq_M4_mslm.to_numpy(float), index=sp.t_gps.astype(np.int64))
                    dd = (E.veq_E4.to_numpy(float) - j.reindex(k.to_numpy()).to_numpy(float))
                    md = float(np.nanmedian(np.abs(dd))) if np.isfinite(dd).any() else np.nan
                    if np.isfinite(md) and md > E4_DIFF_MAX:
                        why = (why + "; " if why else "") + f"median |E4 - VEq M4| {md:.1f} TECU"
                elif not r.get("M4_ok", True):
                    why = (why + "; " if why else "") + "built on an unusable M4"
                r["E4_ok"], r["E4_why"] = not why, why
            except (OSError, ValueError):
                pass
        cd = C[(C.doy == d) & (C.action == "remove")] if len(C) else C
        if len(cd):                                   # v0.22.21: pandas 3 astype(str) keeps NaN (empty arc_id
            aid = cd.arc_id.fillna("").astype(str)    # = the whole satellite) -> "sequence item: float found" (VARS)
            r["corrupt_removed"] = ", ".join(aid.where(aid != "", cd.sv.fillna("?").astype(str) + " (all)").tolist())
        else:
            r["corrupt_removed"] = ""
        rows.append(r)
    cols = (["doy", "span_h"] + [f"{n}_{k}" for n in ("M4", "M3", "M0", "E4") for k in ("ok", "why")]
            + ["corrupt_removed", "M4_ref", "M4_prior_share"])
    T = pd.DataFrame(rows)
    for c in cols:
        if c not in T:
            T[c] = np.nan
    return T[cols].sort_values("doy").reset_index(drop=True) if len(T) else T[cols]


def bad_days(T: pd.DataFrame, model: str) -> pd.DataFrame:
    c = f"{model}_ok"
    return T[T[c].notna() & (T[c] == False)] if c in T and len(T) else T.iloc[0:0]   # noqa: E712


def lines(T: pd.DataFrame) -> list[str]:
    """Plain lines for the summary: one per model with the unusable days and the first reasons."""
    from .runcheck import _runs
    out = []
    for name in ("M4", "M3", "M0", "E4"):
        B = bad_days(T, name)
        if len(B):
            ex = "; ".join(f"DOY {int(r.doy):03d}: {getattr(r, f'{name}_why')}" for r in B.head(3).itertuples())
            out.append(f"{name} not usable on {len(B)} day(s) (DOY {_runs(B.doy.astype(int))}) - {ex}"
                       + (" - use M3 for these days" if name in ("M4", "E4") else " - use M4 for these days"))
    rem = T[T.corrupt_removed.astype(str).str.len() > 0] if len(T) else T
    if len(rem):
        out.append("corrupt arcs removed before M4 (M3 unchanged): " + "; ".join(
            f"DOY {int(r.doy):03d} {r.corrupt_removed}" for r in rem.head(6).itertuples()))
    return out


def no_reference_days(T: pd.DataFrame) -> pd.DataFrame:
    """v0.22.15: days on which M4 had no bias reference (M4 = the free M3 of the day)."""
    if not len(T) or "M4_prior_share" not in T:
        return T.iloc[0:0]
    s = pd.to_numeric(T.M4_prior_share, errors="coerce")
    return T[s.notna() & (s < REF_MIN_SHARE)]


def ref_lines(T: pd.DataFrame) -> tuple[list[str], list[str]]:
    """v0.22.15: (problem lines, note lines) about M4's bias reference."""
    from .runcheck import _runs
    probs, notes = [], []
    N = no_reference_days(T)
    if len(N):
        probs.append(f"M4 had no bias reference on {len(N)} day(s) (DOY {_runs(N.doy.astype(int))}): fewer than "
                     f"{100 * REF_MIN_SHARE:.0f} % of the satellites got a prior (too few unflagged days around them) - "
                     "there M4 is the free M3 of the day (the station's own values, not level-stabilised); compare "
                     "with the GIM before using their absolute level (day_health.csv, column M4_ref)")
    if len(T) and "M4_ref" in T:
        W = T[T.M4_ref.astype(str).str.startswith("wider window")]
        if len(W):
            notes.append(f"M4 bias reference from a wider window (DOY +-30 / +-45, too few unflagged days in +-15) on "
                         f"{len(W)} day(s) (DOY {_runs(W.doy.astype(int))}) - same receiver segment, nothing of the "
                         "day's data removed (day_health.csv, column M4_ref)")
    return probs, notes
