"""Day-health table (v0.22.4): for every product day and model (M0, M3, M4, E4) - usable or not, and why.

General checks with FIXED limits (a limit taken relative to the same day lets a day that is bad as a whole call itself
fine - WTZZ 2024 DOY 109: in_span was judged against the day's own median uncertainty, ~250 TECU, so every epoch of a
broken M4 day was 'in span'):
  VEq (5-min, hours supported by data, in_span = 1): within VEQ_OK; median formal sd below SD_MAX;
  M4 fit (m4_status): residual sig_v below SIGV_MAX TECU for GPS and GLONASS;
  E4 (FINAL/HIGHRATE): within VEQ_OK on >= 99 % of its epochs; median |E4 - VEq M4| below E4_DIFF_MAX where M4 is usable.
Corrupt arcs removed before M4 (arccheck.py) are listed with their day. Written to FINAL/day_health_<year>.csv and used by
the score, the report and the storm analysis ("M4 not usable on DOY ..." instead of a wrong E4 message).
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
MODELS = (("M4", "veq_M4_mslm", "sd_M4_mslm"), ("M3", "veq_M3_mslm", "sd_M3_mslm"),
          ("M0", "veq_M0_mslm", None))
VEQ_RE = re.compile(r"_(\d{4})(\d{3})_veq\.csv$")


def _verdict(v: pd.Series, sd: pd.Series | None) -> str:
    v = pd.to_numeric(v, errors="coerce").dropna()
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
            why = _verdict(sp[col], sp[sdc] if sdc and sdc in sp else None)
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
        r["corrupt_removed"] = ", ".join((cd.arc_id.where(cd.arc_id.astype(str) != "", cd.sv + " (all)")).astype(str)) \
            if len(cd) else ""
        rows.append(r)
    cols = ["doy", "span_h"] + [f"{n}_{k}" for n in ("M4", "M3", "M0", "E4") for k in ("ok", "why")] + ["corrupt_removed"]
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
                       + (" - use M3 for these days" if name in ("M4", "E4") else ""))
    rem = T[T.corrupt_removed.astype(str).str.len() > 0] if len(T) else T
    if len(rem):
        out.append("corrupt arcs removed before M4 (M3 unchanged): " + "; ".join(
            f"DOY {int(r.doy):03d} {r.corrupt_removed}" for r in rem.head(6).itertuples()))
    return out
