"""VEq continuity at 00 UT between days that are processed independently.

Each day is calibrated on its own (M3) or with a running bias prior (M4), so the VEq of day d+1 at 00:00 need not
continue that of day d at 23:55. The step is measured, per boundary and VEq column, as the difference of the two
sides extrapolated to the boundary with a straight line through the last / first hour (robust to the natural change
over 5 min):  step = right(t_b) - left(t_b).

Optional continuity columns (veq_<...>_cont): the original values plus a linear ramp that removes the step, half on
each side, over RAMP_H hours before and after the boundary. The original columns are never changed; the ramp is a
presentation aid for time series across days, not a re-calibration (the step itself is the information: a large
step means the daily biases of the two days disagree).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

FIT_S = 3600.0          # one hour on each side for the extrapolation
RAMP_H = 3.0            # continuity ramp length on each side (h)


def _edge(t: np.ndarray, v: np.ndarray, tb: float, side: str) -> float:
    ok = np.isfinite(v) & ((t >= tb - FIT_S) & (t < tb) if side == "left" else (t > tb) & (t <= tb + FIT_S))
    if ok.sum() < 4:
        return np.nan
    a, b = np.polyfit(t[ok] - tb, v[ok], 1)
    return float(b)


def steps(days: dict[int, pd.DataFrame], cols: list[str]) -> pd.DataFrame:
    """days: doy -> the day's VEq table (t_gps + columns), consecutive days in the same year."""
    rows = []
    ds = sorted(days)
    for d0, d1 in zip(ds[:-1], ds[1:]):
        if d1 != d0 + 1:
            continue
        A, B = days[d0], days[d1]
        if A.empty or B.empty:
            continue
        tb = 0.5 * (float(A.t_gps.max()) + float(B.t_gps.min()))
        r = {"doy_before": d0, "doy_after": d1, "t_boundary_gps": tb}
        for c in cols:
            if c in A and c in B:
                lft = _edge(A.t_gps.to_numpy(float), A[c].to_numpy(float), tb, "left")
                rgt = _edge(B.t_gps.to_numpy(float), B[c].to_numpy(float), tb, "right")
                r[f"{c}_step"] = rgt - lft
                last, first = A[c].dropna(), B[c].dropna()
                r[f"{c}_raw_step"] = (float(first.iloc[0]) - float(last.iloc[-1])) if len(last) and len(first) else np.nan
        rows.append(r)
    return pd.DataFrame(rows)


def continuity(days: dict[int, pd.DataFrame], S: pd.DataFrame, cols: list[str]) -> dict[int, pd.DataFrame]:
    """Adds <c>_cont to every day: the original plus ramps that cancel the measured steps (half on each side)."""
    ramp = RAMP_H * 3600.0
    out = {}
    for d, Q in days.items():
        Q = Q.copy()
        t = Q.t_gps.to_numpy(float)
        for c in cols:
            if c not in Q:
                continue
            corr = np.zeros(len(Q))
            for r in S.itertuples():
                st = getattr(r, f"{c}_step", np.nan)
                if not np.isfinite(st):
                    continue
                if r.doy_before == d:                          # end of this day: rise to +step/2 at the boundary
                    w = np.clip(1 - (r.t_boundary_gps - t) / ramp, 0, 1)
                    corr += 0.5 * st * w
                elif r.doy_after == d:                         # start of this day: -step/2 at the boundary, to 0
                    w = np.clip(1 - (t - r.t_boundary_gps) / ramp, 0, 1)
                    corr -= 0.5 * st * w
            Q[f"{c}_cont"] = Q[c] + corr
        out[d] = Q
    return out
