"""Gaps inside a day, in plain words (v0.22.3, user 12 Dec 2026: "a day may miss some minutes or hours - is it
evaluated, and is it in each log?").

Two sources:
  - the observation file (3 · Station check L2.1): epochs of the day -> every gap longer than 2 epochs, with UT;
  - the product (outputs/FINAL/<SITE>_<year>DDD_veq.csv): in_span = 0 marks 5-min epochs NOT supported by data (the
    smooth VEq fit is still defined there, so values exist; they must not be read as measured).
Helpers: epoch_gaps(), span_gaps(), product_gaps(), product_days(), fmt_gaps().
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from .timescale import LEAP_NOW as LEAP, ut_hour_of_gpst_day  # noqa: F401  (LEAP kept for old callers)
MIN_GAP_EPOCHS = 2              # a gap = more than this many missing epochs in a row
SPAN_FULL_H = 23.5              # a product day with fewer hours in span is listed as a day with gaps


def _hm(h: float) -> str:
    h = max(0.0, min(24.0, float(h)))
    m = int(round(h * 60))
    return f"{m // 60:02d}:{m % 60:02d}"


def fmt_gaps(gaps, limit: int = 4) -> str:
    """[(3.17, 5.92), ...] -> '03:10-05:55 UT (2.8 h), ...'"""
    if not gaps:
        return ""
    s = [f"{_hm(a)}-{_hm(b)} ({b - a:.1f} h)" if b - a >= 1 else f"{_hm(a)}-{_hm(b)} ({(b - a) * 60:.0f} min)"
         for a, b in gaps[:limit]]
    return ", ".join(s) + (f" and {len(gaps) - limit} more" if len(gaps) > limit else "") + " UT"


def epoch_gaps(epochs, day0, interval_s: float) -> list[tuple[float, float]]:
    """Gaps (start h, end h, UT of the file's time scale) of one day from its observation epochs: before the first
    epoch, between epochs (> MIN_GAP_EPOCHS missing) and after the last."""
    iv = float(interval_s) if interval_s and np.isfinite(interval_s) else 30.0
    if len(epochs) == 0:
        return [(0.0, 24.0)]
    t = np.sort((np.asarray(epochs).astype("datetime64[ms]") - np.datetime64(day0, "ms")).astype(np.int64) / 3.6e6)
    out = []
    lim = (MIN_GAP_EPOCHS + 1) * iv / 3600.0
    if t[0] > lim:
        out.append((0.0, float(t[0])))
    d = np.diff(t)
    for k in np.flatnonzero(d > lim):
        out.append((float(t[k] + iv / 3600.0), float(t[k + 1])))
    if 24.0 - t[-1] > lim:
        out.append((float(t[-1] + iv / 3600.0), 24.0))
    return out


def span_gaps(Q: pd.DataFrame) -> list[tuple[float, float]]:
    """Runs of in_span = 0 in one day's VEq table (5-min grid) -> [(start h UT, end h UT)]."""
    if Q is None or not len(Q) or "in_span" not in Q:
        return []
    t = pd.to_numeric(Q["t_gps"], errors="coerce").to_numpy(float)
    h = ut_hour_of_gpst_day(t)                  # v0.22.8: 00:00 GPST stays 00:00 (not 23:59:42 = '24:00')
    bad = pd.to_numeric(Q["in_span"], errors="coerce").fillna(0).to_numpy() == 0
    out, k = [], 0
    n = len(bad)
    while k < n:
        if bad[k]:
            j = k
            while j + 1 < n and bad[j + 1]:
                j += 1
            out.append((float(h[k]), float(min(24.0, h[j] + 5 / 60))))
            k = j + 1
        else:
            k += 1
    return out


VEQ_RE = re.compile(r"_(\d{4})(\d{3})_veq\.csv$")


def product_days(final_dir, year: int | None = None) -> set[int]:
    """DOYs with a product file in outputs/FINAL (any station prefix)."""
    out = set()
    for f in Path(final_dir).glob("*_veq.csv"):
        m = VEQ_RE.search(f.name)
        if m and (year is None or int(m.group(1)) == int(year)):
            out.add(int(m.group(2)))
    return out


def product_gaps(final_dir, doys=None, year: int | None = None) -> pd.DataFrame:
    """One row per product day with less than SPAN_FULL_H hours in span: doy, span_h, gaps (text), n_gaps."""
    rows = []
    for f in sorted(Path(final_dir).glob("*_veq.csv")):
        m = VEQ_RE.search(f.name)
        if not m or (year is not None and int(m.group(1)) != int(year)):
            continue
        d = int(m.group(2))
        if doys is not None and d not in set(doys):
            continue
        try:
            Q = pd.read_csv(f, usecols=lambda c: c in ("t_gps", "in_span"))
        except (OSError, ValueError):
            continue
        if "in_span" not in Q:
            continue
        span = float((Q.in_span == 1).sum() * 5 / 60)
        if span < SPAN_FULL_H:
            g = span_gaps(Q)
            rows.append({"doy": d, "span_h": round(span, 2), "n_gaps": len(g), "gaps_ut": fmt_gaps(g, 8)})
    return pd.DataFrame(rows, columns=["doy", "span_h", "n_gaps", "gaps_ut"])


def lines(G: pd.DataFrame, limit: int = 30) -> list[str]:
    return [f"DOY {int(r.doy):03d}: {r.span_h:.1f} h with data - not supported by data {r.gaps_ut}"
            for r in G.head(limit).itertuples()] + ([f"... and {len(G) - limit} more days (see the table)"]
                                                    if len(G) > limit else [])
