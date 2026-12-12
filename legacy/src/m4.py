"""m4.py v1.0 (P3_02 Cell 2) - M4 = the frozen M3 estimator with each satellite's bias tied to a running window of the
daily M3 biases (user decision 2026-11-21: running 31-day window; M3 kept as it is).

Why: at one station the common bias level and the VTEC level trade against each other (separated only by the mapping
shape); P3_02 Cell 1 showed the daily M3 common level scatters by ~2.6 slant TECU day to day, mostly estimation noise.
Hardware biases (receiver + satellite DCB) change slowly, so the biases of neighbouring days are a prior for today's.

  PriorProblem(calib.Problem)           calib.Problem + Gaussian prior b_s ~ N(ref_s, sd_s^2) on the satellite biases
                                        (set .bprior = (ref, sd) aligned to .SATS, NaN = free); solve() is calib's
                                        solve with the two prior terms added - nothing else changes
  day_problem(days_dir, doy, year, rec, el_mask, cls)
                                        rebuild the day's calibration problem from the saved P3_01 files (tec + arcs),
                                        exactly the rows batch.run_day gave to calib.Problem
  ref_table(BI, col, doy, half, ok_days, clip, min_n, floor)
                                        running-window reference per satellite: clipped mean, n, robust sd, prior sd
  fit_day(PB, geos, refs, cfg, ts5)     M4 fits (both geometries) -> per-geometry results, VEq (+sd), bias table
"""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.linalg import cho_factor, cho_solve

import calib

__version__ = "1.0 (P3_02 Cell 2)"
TT5 = np.arange(0.0, 86400.0, 300.0)


class PriorProblem(calib.Problem):
    bprior = None                                   # (ref, sd) arrays aligned to self.SATS; NaN = no prior

    def solve(self, cfg, A, DTD, nc, w, rows, Lv, prior_scale=1.0):
        """calib.Problem.solve (v1.0, unchanged lines) + the satellite-bias prior (N_ss += 1/sd^2, rhs_s += ref/sd^2)."""
        Ar = A[rows]
        wr = w[rows]
        N = (Ar.T @ Ar.multiply(wr[:, None])).toarray()
        rhs = Ar.T @ (wr * Lv[rows])
        if DTD is not None:
            N[:nc, :nc] += cfg["mu"] * DTD
        if cfg["bias"] == "sat" and np.isfinite(prior_scale):
            ia = nc + self.nS + np.arange(self.nA)
            N[ia, ia] += 1.0 / (self.SIG_A * prior_scale) ** 2
        if cfg["bias"] == "sat" and self.bprior is not None:
            ref, sd = (np.asarray(v, float) for v in self.bprior)
            ok = np.isfinite(ref) & np.isfinite(sd) & (sd > 0)
            ib = nc + np.flatnonzero(ok)
            N[ib, ib] += 1.0 / sd[ok] ** 2
            rhs = np.asarray(rhs, float).copy()
            rhs[ib] += ref[ok] / sd[ok] ** 2
        dg = np.sqrt(np.clip(np.diag(N), 1e-300, None))
        dg = np.where(np.diag(N) > 1e-12 * np.diag(N).max(), dg, 1.0)
        Ns = N / dg[:, None] / dg[None, :]
        Ns[np.diag_indices_from(Ns)] += 1e-11
        try:
            cf = (cho_factor(Ns), dg)
            x = cho_solve(cf[0], rhs / dg) / dg
        except np.linalg.LinAlgError:
            cf, x = None, np.linalg.lstsq(N, rhs, rcond=None)[0]
        return x, N, cf


TEC_COLS = ("sv", "t", "arc", "el", "az", "levelled", "used", "lat_ipp_p350", "lon_ipp_p350", "m_mslm", "m_p350")


def day_problem(days_dir, doy, year, rec, el_mask=10.0, cls=PriorProblem):
    """-> (problem, tec table of the day, T0). The same rows batch.run_day passed to calib.Problem: every levelled epoch
    of the tec file with el >= el_mask (the tec file holds all levelled epochs of the calibration systems)."""
    days_dir = Path(days_dir)
    tec = pd.read_csv(days_dir / f"tec_{year}{doy:03d}.csv.gz", usecols=lambda c: c in TEC_COLS)
    arcs = pd.read_csv(days_dir / f"arcs_{year}{doy:03d}.csv", usecols=lambda c: c in ("arc", "sigma_a"))
    T0 = int(round((pd.Timestamp(f"{year}-01-01") + pd.Timedelta(days=doy - 1) - pd.Timestamp("1980-01-06")).total_seconds()))
    tec["arc_id"] = tec.sv + "_" + tec.arc.astype(int).map("{:04d}".format)
    use = (tec.el >= el_mask).to_numpy() & tec.levelled.notna().to_numpy()
    q = tec[use]
    sig = pd.Series(arcs.sigma_a.to_numpy(float), index=arcs.arc.astype(str).to_numpy())
    when = str((pd.Timestamp(f"{year}-01-01") + pd.Timedelta(days=doy - 1)).date())
    PB = cls(q.sv.to_numpy(), q.t.to_numpy(), q.arc_id.to_numpy(), q.el.to_numpy(), q.az.to_numpy(),
             q.levelled.to_numpy(), q.lat_ipp_p350.to_numpy(), q.lon_ipp_p350.to_numpy(), sig, T0, rec, when, year)
    return PB, tec, use, T0


def ref_table(BI, col, doy, half=15, ok_days=None, clip=3.0, min_n=10, floor=0.2, include_self=True):
    """BI: long table doy, sv, <col> (daily M3 biases). Window [doy - half, doy + half] (clipped to the year), days in
    ok_days only. Per satellite: clipped mean (clip x robust sd around the median, iterated twice), n, robust sd,
    prior sd = max(floor, robust sd / sqrt(n)); satellites with n < min_n -> NaN (free)."""
    w = BI[(BI.doy >= doy - half) & (BI.doy <= doy + half)]
    if ok_days is not None:
        w = w[w.doy.isin(ok_days)]
    if not include_self:
        w = w[w.doy != doy]
    rows = []
    for sv, g in w.groupby("sv"):
        v = g[col].dropna().to_numpy(float)
        n0 = len(v)
        keep = np.isfinite(v)
        for _ in range(2):
            if keep.sum() < 3:
                break
            med = np.median(v[keep])
            s = 1.4826 * np.median(np.abs(v[keep] - med))
            if not s > 0:
                break
            keep = np.abs(v - med) <= clip * s
        vv = v[keep]
        n = len(vv)
        s_ = 1.4826 * float(np.median(np.abs(vv - np.median(vv)))) if n else np.nan
        ok = n >= min_n
        rows.append({"sv": sv, "ref": float(np.mean(vv)) if ok else np.nan, "n_ref": n, "n_window": n0,
                     "rsd_ref": s_, "sd_ref": max(floor, s_ / np.sqrt(n)) if ok and np.isfinite(s_) else np.nan})
    return pd.DataFrame(rows, columns=["sv", "ref", "n_ref", "n_window", "rsd_ref", "sd_ref"]).set_index("sv")


def fit_day(PB, geos, refs, cfg, ts5=TT5):
    """refs: {geometry key: ref table}. -> (FIT dict, veq DataFrame (5 min), bias DataFrame)."""
    FIT, vq, bias = {}, pd.DataFrame({"t": PB.T_DAY0 + ts5}), pd.DataFrame({"sv": PB.SATS})
    for gk, g in geos.items():
        PB.set_geometry(g)
        R = refs[gk].reindex(PB.SATS)
        PB.bprior = (R.ref.to_numpy(float), R.sd_ref.to_numpy(float))
        r = PB.fit(cfg, cov=True)
        PB.bprior = None
        FIT[gk] = r
        v, s = PB.veq(r, ts5)
        vq[f"veq_M4_{gk}"], vq[f"sd_M4_{gk}"] = v, s
        bias[f"b_ref_{gk}"] = R.ref.to_numpy(float)
        bias[f"sd_ref_{gk}"] = R.sd_ref.to_numpy(float)
        bias[f"n_ref_{gk}"] = R.n_ref.to_numpy(float)
        bias[f"b_M4_{gk}"] = r["b_sat"].reindex(PB.SATS).to_numpy()
        bias[f"sd_b_M4_{gk}"] = r["sb_sat"].reindex(PB.SATS).to_numpy()
    bias.insert(1, "n_epochs", np.bincount(PB.SI, minlength=PB.nS))
    return FIT, vq, bias
