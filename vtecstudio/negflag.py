"""Negative VTEC flagged per epoch, never clipped (v0.22.11; COTE 2014, user's decision 13 Dec 2026).

In polar-night VTEC of 1-4 TECU a VEq minimum slightly below 0 is consistent with zero (total sd ~1.2 TECU); a value
far below 0 is a fit problem (dayhealth.py lists those days). Every 5-min epoch of the FINAL veq files gets
  neg_flag = 0  not negative (or no value)
             1  negative but consistent with zero: veq < 0 and veq + 2 sdtot >= 0
             2  significantly negative: veq + 2 sdtot < 0
for the main product veq_M4_mslm (sdtot_M4_mslm; sd_M4_mslm if no sdtot), and every 30-s epoch of the E4 files
(FINAL/HIGHRATE) the same from veq_E4 / sdtot_E4. The values themselves are not changed. The README gets the column.
FINAL/negative_epochs_<year>.csv lists the days with flagged epochs in span.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

K = 2.0
README_LINE = ("  neg_flag        0/1/2 negative VEq M4 MSLM: 0 = not negative, 1 = negative but consistent with zero "
               "(veq + 2 sdtot >= 0), 2 = significantly negative (veq + 2 sdtot < 0); values are never clipped")
FILE_SUMMARY = "negative_epochs_{y}.csv"


def flags(v, sd) -> np.ndarray:
    v = pd.to_numeric(pd.Series(v), errors="coerce").to_numpy(float)
    s = pd.to_numeric(pd.Series(sd), errors="coerce").to_numpy(float) if sd is not None else np.zeros_like(v)
    s = np.where(np.isfinite(s), s, 0.0)
    f = np.zeros(len(v), dtype=np.int64)
    neg = np.isfinite(v) & (v < 0)
    f[neg] = 1
    f[neg & (v + K * s < 0)] = 2
    return f


def _readme(fin: Path) -> None:
    """The neg_flag line at the end of the veq column block of every README (once)."""
    for f in fin.glob("README_*VTEC*.txt"):
        try:
            L = f.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        if any(ln.startswith("  neg_flag ") for ln in L):
            continue
        on, at = False, None
        for i, ln in enumerate(L):
            if ln.startswith("COLUMNS - ") and "veq" in ln:
                on = True
                continue
            if on and not ln.strip():
                at = i
                break
        if on and at is None:
            at = len(L)
        if at is not None:
            L.insert(at, README_LINE)
            f.write_text("\n".join(L) + "\n", encoding="utf-8")


def apply_veq(fin: Path, site: str, year: int, doys, log=print) -> pd.DataFrame:
    """Adds / updates neg_flag in the FINAL veq files (rewritten only when the flags change). -> summary table."""
    fin = Path(fin)
    rows, wrote, has = [], 0, False
    for d in sorted(int(x) for x in doys):
        f = fin / f"{site}_{year}{d:03d}_veq.csv"
        if not f.exists():
            continue
        try:
            Q = pd.read_csv(f)
        except (OSError, ValueError):
            continue
        if "veq_M4_mslm" not in Q:
            continue
        has = True
        sd = Q["sdtot_M4_mslm"] if "sdtot_M4_mslm" in Q else (Q["sd_M4_mslm"] if "sd_M4_mslm" in Q else None)
        new = flags(Q.veq_M4_mslm, sd)
        cols = [c for c in Q if c != "neg_flag"]
        if "neg_flag" not in Q or list(Q.columns) != cols + ["neg_flag"] or \
                not np.array_equal(pd.to_numeric(Q.neg_flag, errors="coerce").fillna(-1).to_numpy(), new):
            Q = Q[cols].assign(neg_flag=new)
            Q.to_csv(f, index=False, float_format="%.4f")
            wrote += 1
        sp = Q[pd.to_numeric(Q.in_span, errors="coerce").fillna(0) == 1] if "in_span" in Q else Q
        n1, n2 = int((sp.neg_flag == 1).sum()), int((sp.neg_flag == 2).sum())
        if n1 or n2:
            rows.append({"doy": d, "epochs_consistent_with_zero": n1, "epochs_significantly_negative": n2,
                         "min_veq_M4_mslm": round(float(sp.veq_M4_mslm.min()), 3)})
    if has:                         # also when the export wrote a new README over an older one
        _readme(fin)
    S = pd.DataFrame(rows, columns=["doy", "epochs_consistent_with_zero", "epochs_significantly_negative",
                                    "min_veq_M4_mslm"])
    try:
        S.to_csv(fin / FILE_SUMMARY.format(y=year), index=False)
    except OSError:
        pass
    if wrote:
        log(f"neg_flag written in {wrote} FINAL veq file(s) (values never clipped)")
    if len(S):
        sig = S[S.epochs_significantly_negative > 0]
        log(f"negative VEq M4 (in span): {len(S)} day(s) with negative epochs, {len(sig)} of them significantly "
            f"negative (veq + 2 sdtot < 0)" + (": DOY " + ", ".join(f"{int(x):03d}" for x in sig.doy[:15])
                                               + (" ..." if len(sig) > 15 else "") if len(sig) else "")
            + f" -> {FILE_SUMMARY.format(y=year)}")
    return S


def apply_e4(fin: Path, site: str, year: int, doys, log=print) -> int:
    """neg_flag in the E4 files (FINAL/HIGHRATE). -> number of days with significantly negative E4 epochs."""
    hr = Path(fin) / "HIGHRATE"
    wrote, sig_days = 0, []
    for d in sorted(int(x) for x in doys):
        f = hr / f"{site}_{year}{d:03d}_veqE4.csv.gz"
        if not f.exists():
            continue
        try:
            E = pd.read_csv(f)
        except (OSError, ValueError, EOFError):
            continue
        if "veq_E4" not in E:
            continue
        sd = E["sdtot_E4"] if "sdtot_E4" in E else (E["sd_E4"] if "sd_E4" in E else None)
        new = flags(E.veq_E4, sd)
        cols = [c for c in E if c != "neg_flag"]
        if "neg_flag" not in E or list(E.columns) != cols + ["neg_flag"] or \
                not np.array_equal(pd.to_numeric(E.neg_flag, errors="coerce").fillna(-1).to_numpy(), new):
            E[cols].assign(neg_flag=new).to_csv(f, index=False, float_format="%.4f", compression="gzip")
            wrote += 1
        if (new == 2).any():
            sig_days.append(d)
    if wrote:
        log(f"neg_flag written in {wrote} E4 file(s) (FINAL/HIGHRATE; values never clipped)")
    if sig_days:
        log(f"E4 significantly negative (veq_E4 + 2 sdtot_E4 < 0) on {len(sig_days)} day(s): DOY "
            + ", ".join(f"{x:03d}" for x in sig_days[:15]) + (" ..." if len(sig_days) > 15 else ""))
    return len(sig_days)


def apply(ctx, e4: bool = False) -> None:
    """For the chosen days of every year of the period."""
    site = ctx.recipe.site.upper()
    for y in sorted({d.year for d in ctx.recipe.dates()}):
        fin = ctx.year_root(y) / "outputs" / "FINAL"
        doys = [d.timetuple().tm_yday for d in ctx.recipe.dates() if d.year == y]
        try:
            apply_veq(fin, site, y, doys, ctx.log)
            if e4:
                apply_e4(fin, site, y, doys, ctx.log)
        except Exception as e:                                        # noqa: BLE001 - never stop a step for the flag
            ctx.log(f"neg_flag not written: {type(e).__name__}: {e}")


def summary_line(o: Path) -> str:
    """One line for the run summary (runcheck)."""
    try:
        S = pd.concat([pd.read_csv(f) for f in sorted((Path(o) / "FINAL").glob("negative_epochs_*.csv"))])
    except (ValueError, OSError):
        return ""
    if not len(S):
        return ""
    sig = S[S.epochs_significantly_negative > 0]
    return (f"negative VEq M4 (never clipped; neg_flag per epoch): {len(S)} day(s) with negative epochs in span, "
            f"{len(sig)} significantly negative" + (" (DOY " + ", ".join(f"{int(x):03d}" for x in sig.doy[:10])
                                                   + (" ..." if len(sig) > 10 else "") + ")" if len(sig) else "")
            + "; the rest is consistent with zero (veq + 2 sdtot >= 0)")
