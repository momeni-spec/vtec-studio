"""yearqc.py v1.0 (P3_01 Cell 3) - the year after the batch: day flags, satellite-bias stability, flagged-day
diagnostics, GLONASS partial-day episodes with full-day geometry, whole-day satellite outages vs P1.03.

  FLAG_RULES                                  default flag rules (GmR absolute level 5 TECU, user 2026-11-20)
  flag_days(ok, rules, activity)              Cell-2 flag logic as a function -> ok + sig_v_max_mslm + qc_flags
  flag_kinds(flags)                           counts of flag kinds
  read_days(days_dir, kind, doys, year)       concatenated daily files (bias / veq / arcs) with a doy column
  bias_stability(BI, col, min_days)           per-satellite yearly median / robust sd; daily deviations; system means
  gmr_character(row, vq)                      GPS-alone - GLONASS-alone: level share, UT of the largest difference
  elevation(rec, xyz)                         elevation (deg) above the geodetic horizon of rec (WGS84)
  episode_metrics(...)                        one satellite-day: geometry (our orbits, full 2880 grid) vs tracking
  episode_verdict(m, ref)                     plain-language reading of an episode day against its reference days
  nav_daily(nav, year)                        records per satellite-day: n, policy_ok, health counts
  runs(doys)                                  consecutive day runs
  read_p103(path)                             P1.03 sat_absences table -> (sv, doy0, doy1) or None (flexible reader)
"""
import re
from pathlib import Path

import numpy as np
import pandas as pd

__version__ = "1.0 (P3_01 Cell 3)"
NT = 2880
FLAG_RULES = {"mw_exceed_x_median": 3.0, "robust_z": 4.0, "gmr_rms_abs": 5.0, "levelled_min_pct": 95.0}


def robust_sigma(x):
    x = pd.to_numeric(pd.Series(x), errors="coerce").dropna().to_numpy(float)
    return 1.4826 * float(np.median(np.abs(x - np.median(x)))) if len(x) else np.nan


def robust_z(x):
    x = pd.to_numeric(pd.Series(x), errors="coerce").reset_index(drop=True)
    s_ = robust_sigma(x)
    return (x - x.median()) / s_ if np.isfinite(s_) and s_ > 0 else x * 0.0


# ------------------------------------------------------------------ 1. day flags (same logic as Cell 2, rules as options)
def flag_days(ok, rules=None, activity=None):
    R = dict(FLAG_RULES, **(rules or {}))
    act = dict(activity or {})
    ok = ok.copy().reset_index(drop=True)
    ok["sig_v_max_mslm"] = ok[["sig_v_G_mslm", "sig_v_R_mslm"]].max(axis=1)
    med_ex = float(ok.mw_exceed_pct.median())
    z = {k: robust_z(ok[k]) for k in ("n_cuts", "sig_v_max_mslm", "F_mslm", "GmR_veq_rms_mslm")}
    out = []
    for i, r in ok.iterrows():
        f = []
        if isinstance(r.get("nav_flag"), str) and r.nav_flag.strip():
            f.append(f"nav({r.nav_flag.strip()})")
        if r.mw_exceed_pct > R["mw_exceed_x_median"] * med_ex:
            f.append("detector:MW-exceedance")
        if z["n_cuts"].iloc[i] > R["robust_z"]:
            f.append("detector:cuts")
        if r.pct_levelled < R["levelled_min_pct"]:
            f.append("detector:levelled")
        if z["sig_v_max_mslm"].iloc[i] > R["robust_z"]:
            f.append("fit:sigma_v")
        if z["F_mslm"].iloc[i] > R["robust_z"]:
            f.append("fit:F")
        if (r.GmR_veq_rms_mslm > R["gmr_rms_abs"]) or (z["GmR_veq_rms_mslm"].iloc[i] > R["robust_z"]):
            f.append("fit:GPS-vs-GLONASS")
        if int(r.doy) in act:
            f.append(f"activity:{act[int(r.doy)]}")
        out.append("; ".join(f))
    ok["qc_flags"] = out
    ok["n_flag_kinds"] = [0 if not f else len(f.split("; ")) for f in out]
    for k, v in z.items():
        ok[f"rz_{k}"] = v.to_numpy()
    return ok


def flag_kinds(flags):
    k = ["nav" if x.startswith("nav") else "activity" if x.startswith("activity") else x
         for f in flags if f for x in f.split("; ")]
    return pd.Series(k, dtype=object).value_counts()


# ------------------------------------------------------------------ daily files
def read_days(days_dir, kind, doys, year=2024, usecols=None):
    days_dir, frames = Path(days_dir), []
    ext = "csv.gz" if kind == "tec" else "csv"
    for d in doys:
        f = days_dir / f"{kind}_{year}{int(d):03d}.{ext}"
        if f.exists():
            q = pd.read_csv(f, usecols=usecols)
            q.insert(0, "doy", int(d))
            frames.append(q)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


# ------------------------------------------------------------------ 2. satellite-bias stability
def bias_stability(BI, col="b_M3_mslm", min_days=60):
    """BI: concatenated bias files. Per satellite: days, yearly median, robust sd (day-to-day), p05/p95. Daily deviation
    dev = b - yearly median; system means of dev over satellites with >= min_days (constant set -> no set effect).
    Returns (per-sat table, deviations long table, per-day system table)."""
    B = BI[["doy", "sv", col]].dropna()
    g = B.groupby("sv")[col]
    S = pd.DataFrame({"days": g.size(), "median": g.median(), "robust_sd": g.apply(robust_sigma),
                      "p05": g.quantile(0.05), "p95": g.quantile(0.95)}).reset_index()
    S["sys"] = S.sv.str[0]
    keep = set(S.sv[S.days >= min_days])
    D = B[B.sv.isin(keep)].merge(S[["sv", "median", "robust_sd"]], on="sv")
    D["dev"] = D[col] - D["median"]
    D["z"] = D.dev / D.robust_sd.where(D.robust_sd > 0)
    D["sys"] = D.sv.str[0]
    P = D.pivot_table(index="doy", columns="sys", values="dev", aggfunc="mean").add_prefix("dev_mean_")
    P = P.reindex(columns=["dev_mean_G", "dev_mean_R"])
    P["dev_R_minus_G"] = P.dev_mean_R - P.dev_mean_G
    n = D.pivot_table(index="doy", columns="sys", values="dev", aggfunc="size").reindex(columns=["G", "R"])
    P["n_G"], P["n_R"] = n["G"].to_numpy(), n["R"].to_numpy()
    return S, D, P.reset_index()


def sats_off(D, doy, zmax=3.0, absmin=2.0, top=5):
    q = D[(D.doy == doy) & (D.z.abs() > zmax) & (D.dev.abs() > absmin)].copy()
    q = q.reindex(q.dev.abs().sort_values(ascending=False).index).head(top)
    return " ".join(f"{r.sv}{r.dev:+.1f}" for r in q.itertuples())


# ------------------------------------------------------------------ 3. flagged days
def gmr_character(row, vq):
    """level share = mean^2 / rms^2 of GPS-alone - GLONASS-alone (MSLM) on the overlap (status row); UT of the
    largest |difference| where both single-system VEq exist in the day file (no overlap mask is stored there)."""
    m, r = row.get("GmR_veq_mean_mslm", np.nan), row.get("GmR_veq_rms_mslm", np.nan)
    share = float(m * m / (r * r)) if np.isfinite(m) and np.isfinite(r) and r > 0 else np.nan
    ut, dmax = np.nan, np.nan
    if vq is not None and len(vq) and {"veq_M3G_mslm", "veq_M3R_mslm"} <= set(vq.columns):
        d = (vq.veq_M3G_mslm - vq.veq_M3R_mslm)
        if d.notna().any():
            i = d.abs().idxmax()
            ut, dmax = float((vq.t[i] - vq.t.iloc[0]) / 3600.0), float(d[i])
    kind = "" if not np.isfinite(share) else ("level offset (system bias)" if share >= 0.5 else "shape (time structure)")
    return {"GmR_level_share": share, "GmR_kind": kind, "GmR_max_abs_diff": dmax, "GmR_max_UT_h": ut}


# ------------------------------------------------------------------ 4. GLONASS episodes: geometry vs tracking
_A, _E2 = 6378137.0, 6.69437999014e-3


def geodetic(x, y, z):
    lon = np.arctan2(y, x)
    p = np.hypot(x, y)
    lat = np.arctan2(z, p * (1 - _E2))
    for _ in range(6):
        n = _A / np.sqrt(1 - _E2 * np.sin(lat) ** 2)
        h = p / np.cos(lat) - n
        lat = np.arctan2(z, p * (1 - _E2 * n / (n + h)))
    return lat, lon


def elevation(rec, xyz):
    rec = np.asarray(rec, float)
    lat, lon = geodetic(*rec)
    u = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    d = np.asarray(xyz, float) - rec
    return np.degrees(np.arcsin(d @ u / np.linalg.norm(d, axis=1)))


def _runs_h(mask):
    """longest run of True (hours) and its start/end UT (h) on the 30-s grid."""
    best, cur, start, bs = 0, 0, 0, 0
    for i, v in enumerate(np.append(mask, False)):
        if v:
            if cur == 0:
                start = i
            cur += 1
        else:
            if cur > best:
                best, bs = cur, start
            cur = 0
    return best / 120.0, bs / 120.0, (bs + best) / 120.0


def episode_metrics(sv, doy, obs_sv, el, has_pos, nav_rows=None, arcs_sv=None, in_fit=None, el_vis=10.0, el_high=30.0):
    """obs_sv: decoded rows of that satellite (t index 0..2879 as column 'j', L1, L2, S1); el: full-grid elevation (NaN
    where no position); has_pos: bool grid; nav_rows: nav_clean rows of the satellite with record time inside the day."""
    obs = np.zeros(NT, bool)
    dual = np.zeros(NT, bool)
    S1 = np.full(NT, np.nan)
    if obs_sv is not None and len(obs_sv):
        j = obs_sv.j.to_numpy()
        ok = (j >= 0) & (j < NT)
        j = j[ok]
        l1 = obs_sv.L1.to_numpy(float)[ok]
        l2 = obs_sv.L2.to_numpy(float)[ok]
        obs[j[np.isfinite(l1)]] = True
        dual[j[np.isfinite(l1) & np.isfinite(l2)]] = True
        S1[j] = obs_sv.S1.to_numpy(float)[ok]
    vis = np.nan_to_num(el, nan=-90) >= el_vis
    high = np.nan_to_num(el, nan=-90) >= el_high
    gap_h, g0, g1 = _runs_h(vis & ~obs)
    m = {"sv": sv, "doy": int(doy), "nav_pos_pct": 100 * float(has_pos.mean()),
         "vis_h": vis.sum() / 120.0, "high_h": high.sum() / 120.0, "obs_h": obs.sum() / 120.0,
         "obs_vis_h": (obs & vis).sum() / 120.0,
         "cov_vis_pct": 100 * float((obs & vis).sum() / vis.sum()) if vis.any() else np.nan,
         "dual_vis_pct": 100 * float((dual & vis).sum() / vis.sum()) if vis.any() else np.nan,
         "miss_high_h": (high & ~obs).sum() / 120.0,
         "longest_unobs_vis_h": gap_h, "unobs_from_UT": g0 if gap_h else np.nan, "unobs_to_UT": g1 if gap_h else np.nan,
         "S1_high_med": float(np.nanmedian(S1[high & obs])) if (high & obs).any() else np.nan,
         "el_acq_med": np.nan, "obs_below_vis_h": (obs & ~vis).sum() / 120.0}
    st = np.flatnonzero(obs & ~np.r_[False, obs[:-1]])
    if len(st):
        m["el_acq_med"] = float(np.nanmedian(el[st]))
    if nav_rows is not None:
        m["nav_records"] = int(len(nav_rows))
        m["nav_policy_ok"] = int(nav_rows.policy_ok.astype(bool).sum()) if len(nav_rows) else 0
        h = nav_rows.health.value_counts().sort_index() if len(nav_rows) else pd.Series(dtype=int)
        m["nav_health"] = " ".join(f"{int(k)}:{int(v)}" for k, v in h.items())
    if arcs_sv is not None:
        m["valid_arcs"] = int(len(arcs_sv))
    if in_fit is not None:
        m["in_fit"] = bool(in_fit)
    return m, {"obs": obs, "dual": dual, "S1": S1, "vis": vis}


def episode_verdict(m, ref, tol_cov=15.0, tol_s1=3.0):
    """m: metrics of the episode day; ref: DataFrame of the reference days of the same satellite."""
    if ref is None or not len(ref):
        return "no reference day"
    r = ref.median(numeric_only=True)
    if m["nav_pos_pct"] < 90:
        return f"nav: no usable record for {100 - m['nav_pos_pct']:.0f} % of the day"
    if np.isfinite(r.vis_h) and r.vis_h > 0 and m["vis_h"] < 0.5 * r.vis_h:
        return "geometry: short passes above the mask"
    if np.isfinite(m["cov_vis_pct"]) and m["cov_vis_pct"] < r.cov_vis_pct - tol_cov and m["miss_high_h"] > 0.5:
        return (f"NOT TRACKED while high and broadcast-healthy ({m['miss_high_h']:.1f} h above 30 deg missing; "
                f"coverage {m['cov_vis_pct']:.0f} % vs {r.cov_vis_pct:.0f} %) -> receiver / satellite side, not geometry")
    if np.isfinite(m["cov_vis_pct"]) and m["cov_vis_pct"] < r.cov_vis_pct - tol_cov:
        return f"low coverage at low elevation ({m['cov_vis_pct']:.0f} % vs {r.cov_vis_pct:.0f} %)"
    if np.isfinite(m["dual_vis_pct"]) and m["dual_vis_pct"] < r.dual_vis_pct - tol_cov:
        return f"tracked, L2 missing ({m['dual_vis_pct']:.0f} % dual vs {r.dual_vis_pct:.0f} %)"
    if np.isfinite(m["S1_high_med"]) and np.isfinite(r.S1_high_med) and m["S1_high_med"] < r.S1_high_med - tol_s1:
        return f"tracked, weak signal (S1 high-el {m['S1_high_med']:.1f} vs {r.S1_high_med:.1f} dB-Hz)"
    return "normal against the reference days (episode not reproduced)"


# ------------------------------------------------------------------ 5. outages
def nav_daily(nav, T0_year):
    """per satellite-day (record time t): n records, n policy_ok, n healthy-by-policy fraction."""
    q = nav[["sv", "t", "policy_ok", "health"]].copy()
    q["doy"] = ((q.t - T0_year) // 86400).astype(int) + 1
    g = q.groupby(["sv", "doy"])
    return pd.DataFrame({"nav_n": g.size(), "nav_ok": g.policy_ok.sum()}).reset_index()


def runs(doys):
    d = np.sort(np.unique(np.asarray(doys, int)))
    if not len(d):
        return []
    br = np.flatnonzero(np.diff(d) > 1)
    st, en = np.r_[d[0], d[br + 1]], np.r_[d[br], d[-1]]
    return list(zip(st.tolist(), en.tolist()))


def read_p103(path):
    """P1.03 'sat_absences_2024.csv' -> DataFrame sv, doy0, doy1 (one row per whole-day absence run) and a text saying
    how the file was read; (None, reason) if the layout is not recognised."""
    path = Path(path)
    if not path.exists():
        return None, "file not found"
    T = pd.read_csv(path)
    low = {c: c.lower().strip() for c in T.columns}
    svc = next((c for c, l in low.items() if l in ("sv", "sat", "prn", "satellite", "sat_id", "svid")), None)
    if svc is None:
        return None, f"no satellite column in {list(T.columns)}"
    sv = T[svc].astype(str).str.strip()
    c0 = next((c for c, l in low.items() if re.search(r"(start|first|from|begin|doy0|doy_0|doy_min)", l)), None)
    c1 = next((c for c, l in low.items() if re.search(r"(end|last|stop|until|doy1|doy_1|doy_max)", l)), None)
    if c0 and c1 and pd.api.types.is_numeric_dtype(T[c0]) and pd.api.types.is_numeric_dtype(T[c1]):
        return pd.DataFrame({"sv": sv, "doy0": T[c0].astype(int), "doy1": T[c1].astype(int)}), f"columns {svc}, {c0}, {c1}"
    dc = next((c for c, l in low.items() if l in ("doy", "day", "day_of_year")), None)
    if dc and pd.api.types.is_numeric_dtype(T[dc]):
        rows = [(s, a, b) for s, g in pd.DataFrame({"sv": sv, "d": T[dc].astype(int)}).groupby("sv")
                for a, b in runs(g.d)]
        return pd.DataFrame(rows, columns=["sv", "doy0", "doy1"]), f"one row per day ({svc}, {dc}) -> runs"
    for c in T.columns:
        if T[c].dtype == object and c != svc:
            rows = []
            for s, v in zip(sv, T[c].astype(str)):
                for a, b in re.findall(r"(\d{1,3})\s*[-–….]+\s*(\d{1,3})", v):
                    rows.append((s, int(a), int(b)))
                for a in re.findall(r"(?<![\d\-–])(\d{1,3})(?![\d\-–.])", re.sub(r"\d{1,3}\s*[-–….]+\s*\d{1,3}", " ", v)):
                    rows.append((s, int(a), int(a)))
            if rows:
                return pd.DataFrame(rows, columns=["sv", "doy0", "doy1"]), f"ranges parsed from text column {c}"
    return None, f"layout not recognised: columns {list(T.columns)}"
