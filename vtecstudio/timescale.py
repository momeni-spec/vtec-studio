"""GPS time and UTC (v0.22.8).

Before v0.22.8 the app used LEAP = 18 s (GPS - UTC since 1 Jan 2017) everywhere. For older data (e.g. 2014: 16 s,
2003: 13 s) the UT of figures, tables, display ranges and gap labels was off by those seconds. All conversions now
take GPS - UTC from the IERS table for the date of each epoch.

  leap_at(date)          GPS - UTC (s) on a date
  leap_gps(t_gps)        GPS - UTC (s) for GPS seconds (scalar or array)
  to_utc_seconds(t_gps)  t_gps - leap (seconds since 1980-01-06 on the UTC scale)
  ut_hour_of_gpst_day(t) hour UT inside the GPST day of a per-day product file, clipped to 0..24
"""
from __future__ import annotations

from datetime import date, datetime

import numpy as np

GPS0 = datetime(1980, 1, 6)
# GPS - UTC (s) from the date on (IERS leap seconds since 1990)
LEAPS = [(date(1990, 1, 1), 6), (date(1991, 1, 1), 7), (date(1992, 7, 1), 8), (date(1993, 7, 1), 9),
         (date(1994, 7, 1), 10), (date(1996, 1, 1), 11), (date(1997, 7, 1), 12), (date(1999, 1, 1), 13),
         (date(2006, 1, 1), 14), (date(2009, 1, 1), 15), (date(2012, 7, 1), 16), (date(2015, 7, 1), 17),
         (date(2017, 1, 1), 18)]
LEAP_NOW = LEAPS[-1][1]
# the same table in GPS seconds (start of each UTC day, already on the GPS scale of the new value)
_T = np.array([(datetime(d.year, d.month, d.day) - GPS0).total_seconds() + s for d, s in LEAPS])
_S = np.array([s for _, s in LEAPS], float)


def leap_at(d: date) -> int:
    """GPS - UTC in seconds on date d."""
    if isinstance(d, datetime):
        d = d.date()
    v = LEAPS[0][1]
    for d0, s in LEAPS:
        if d >= d0:
            v = s
    return v


def leap_gps(t_gps):
    """GPS - UTC (s) for GPS seconds; scalar in -> float out, array in -> array out."""
    t = np.asarray(t_gps, float)
    k = np.searchsorted(_T, t, side="right") - 1
    out = np.where(k >= 0, _S[np.clip(k, 0, len(_S) - 1)], _S[0])
    return float(out) if out.ndim == 0 else out


def to_utc_seconds(t_gps):
    t = np.asarray(t_gps, float)
    return t - leap_gps(t)


def ut_hour_of_gpst_day(t_gps):
    """Hour UT inside the GPST day of a per-day product file (5-min grid 00:00 ... 23:55 GPST).

    The first epoch of a day, 00:00:00 GPST, is 23:59:42 UT of the day BEFORE (2024). Taken modulo 86400 it gave
    23.99 h, so a gap at the start of the day was printed '24:00-11:30 (-750 min)' (WTZZ 2024 DOY 114). Here the
    hour stays inside the day: clip(((t mod 86400) - leap) / 3600, 0, 24)."""
    t = np.asarray(t_gps, float)
    return np.clip(((t % 86400.0) - leap_gps(t)) / 3600.0, 0.0, 24.0)
