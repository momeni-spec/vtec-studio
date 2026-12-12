"""gnss_comb.py — shared helpers for Phase 2 (COTE 2024, RINEX 2.11 obs L1 L2 C1 P2 P1 S1 S2).

v1.2 (P2_02 Cell 1: numba_fallback; v1.1 P2_01 Cell 4; v1.0 Cell 2). Functions:
  np_compat()                  numpy >= 2.4 aliases needed by astropy < 8 (pymap3d inside pytecgg.satellites)
  numba_fallback()             if numba cannot be imported (e.g. DLL blocked by Windows Application Control),
                               install a pure-Python stand-in so pytecgg.satellites imports  [v1.2]
  load_k(policy_path)          GLONASS k table from nav_policy_phase2.json (searched by shape) + check vs Phase 1
  crx_to_wide(res)             normalise crx2_data.read_crx_obs output -> epoch, sv, L1..S2
  freqs(sv, k_map)             f1, f2 (Hz) per record
  combos(L1, L2, c1, c2, f1, f2)   GF phase (TECU), GF code (TECU), MW (m), MW (wide-lane cycles)
  multipath(code, L1, L2, f1, f2, band)   MP combination (m): code - ionosphere-free-geometry-free phase
  noise_d1 / noise_d2          robust white-noise sigma from 1st / 2nd differences at 30 s
  segments(...)                pass / slip segmentation from gaps and GF-phase 2nd-difference jumps
  rayleigh(x, q_grid)          periodicity test: |mean exp(2 pi i x / q)|, 1 = all values on a lattice of step q
  epoch_diffs(df, cols)        30-s differences of several columns per satellite (all present at both epochs)  [v1.1]
  fit_origin(y, x)             robust slope through the origin: slope, sigma, n used, residual sigma          [v1.1]
"""
import re
import json
import numpy as np
import pandas as pd

C = 299792458.0
ALPHA = 40.308                     # PyTECGg constant (TECU conversion)
F_GPS = (1575.42e6, 1227.60e6)
OBS_TYPES = ["L1", "L2", "C1", "P2", "P1", "S1", "S2"]
K_PHASE1 = {"R01": 1, "R02": -4, "R03": 5, "R04": 6, "R05": 1, "R06": -4, "R07": 5, "R08": 6,
            "R09": -2, "R10": -7, "R11": 0, "R12": -1, "R13": -2, "R14": -7, "R15": 0, "R16": -1,
            "R17": 4, "R18": -3, "R19": 3, "R20": 2, "R21": 4, "R22": -3, "R23": 3, "R24": 2}


def np_compat():
    """Set np.in1d / np.trapz if missing (numpy >= 2.4) so astropy < 8 imports. Returns names set."""
    done = []
    for old, new in (("in1d", "isin"), ("trapz", "trapezoid")):
        if not hasattr(np, old) and hasattr(np, new):
            setattr(np, old, getattr(np, new))
            done.append(old)
    return done


def numba_fallback():
    """PyTECGg 1.5.0 uses numba only as @numba.njit(cache=True) on the GLONASS orbit derivative
    (pytecgg/satellites/state_vector/orbits.py). If numba cannot be imported, put a stand-in module in
    sys.modules whose njit/jit return the function unchanged (same results, slower GLONASS propagation).
    Returns 'numba <version>' or 'stand-in (<reason>)'."""
    import sys, types
    try:
        import numba
        return f"numba {numba.__version__}"
    except Exception as e:                       # ImportError, OSError (blocked DLL), ...
        reason = str(e).splitlines()[-1][:160] if str(e) else type(e).__name__
        for k in [k for k in sys.modules if k == "numba" or k.startswith("numba.")]:
            del sys.modules[k]

        def njit(*args, **kw):
            if len(args) == 1 and callable(args[0]) and not kw:
                return args[0]
            return lambda f: f
        stub = types.ModuleType("numba")
        stub.njit = stub.jit = njit
        stub.__version__ = "stand-in"
        sys.modules["numba"] = stub
        return f"stand-in ({reason})"


def f_glo(k):
    k = np.asarray(k, float)
    return (1602.0 + 0.5625 * k) * 1e6, (1246.0 + 0.4375 * k) * 1e6


# ---------------------------------------------------------------- k table
def _k_int(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return int(x) if x == int(x) and -7 <= x <= 6 else None


def _slot(key):
    m = re.fullmatch(r"\s*R?\s*0*(\d{1,2})\s*", str(key))
    return f"R{int(m.group(1)):02d}" if m else None


def _find_k(obj, path="$"):
    if isinstance(obj, dict):
        cand = {_slot(k): _k_int(v) for k, v in obj.items()}
        cand = {s: k for s, k in cand.items() if s and k is not None}
        if len(cand) >= 20 and len(cand) >= 0.8 * len(obj):
            return path, cand
        for k, v in obj.items():
            r = _find_k(v, f"{path}.{k}")
            if r:
                return r
    elif isinstance(obj, list):
        if obj and all(isinstance(x, dict) for x in obj):
            sk = next((c for c in ("sv", "slot", "sat", "prn", "k_slot") if c in obj[0]), None)
            kk = next((c for c in ("k", "channel", "k_broadcast") if c in obj[0]), None)
            if sk and kk:
                cand = {_slot(x[sk]): _k_int(x[kk]) for x in obj}
                cand = {s: k for s, k in cand.items() if s and k is not None}
                if len(cand) >= 20:
                    return path, cand
        for i, v in enumerate(obj):
            r = _find_k(v, f"{path}[{i}]")
            if r:
                return r
    return None


def load_k(policy_path):
    """Return (k_map, where, n_diff_vs_phase1). Falls back to the Phase-1 table if not found."""
    pol = json.loads(open(policy_path, encoding="utf-8").read())
    r = _find_k(pol)
    if not r:
        return dict(K_PHASE1), "Phase-1 table (no k table found in policy file)", 0
    where, k = r
    nd = sum(1 for s in set(k) | set(K_PHASE1) if k.get(s) != K_PHASE1.get(s))
    return k, where, nd


# ---------------------------------------------------------------- observations
def crx_to_wide(res):
    """crx2_data.read_crx_obs output (DataFrame or tuple) -> DataFrame epoch, sv, L1..S2, sorted by sv, epoch."""
    if isinstance(res, pd.DataFrame):
        df, info = res, {}
    else:
        df = next(x for x in res if isinstance(x, pd.DataFrame))
        info = next((x for x in res if isinstance(x, dict)), {})
    low = {str(c).lower(): c for c in df.columns}
    tcol = next((low[c] for c in ("epoch", "time", "t", "datetime") if c in low), None)
    if tcol is None:
        tcol = next(c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c]))
    scol = next((low[c] for c in ("sv", "sat", "prn", "satellite") if c in low), None)
    if scol is None:
        scol = next(c for c in df.columns if df[c].dtype == object
                    and df[c].astype(str).str.fullmatch(r"[GRECJS][ 0-9]\d").all())
    t = pd.to_datetime(df[tcol])
    if getattr(t.dt, "tz", None) is not None:
        t = t.dt.tz_localize(None)
    out = pd.DataFrame({"epoch": t.astype("datetime64[ns]").to_numpy(),
                        "sv": df[scol].astype(str).str.replace(" ", "0").to_numpy()})
    for o in OBS_TYPES:
        out[o] = pd.to_numeric(df[o], errors="coerce").to_numpy(float) if o in df.columns else np.nan
    out = out.sort_values(["sv", "epoch"]).reset_index(drop=True)
    out["sys"] = out.sv.str[0]
    return out, info, (tcol, scol)


def freqs(sv, k_map):
    sv = pd.Series(sv)
    sys_ = sv.str[0].to_numpy()
    k = sv.map(k_map).astype(float).to_numpy()
    g1, g2 = f_glo(k)
    f1 = np.where(sys_ == "G", F_GPS[0], np.where(sys_ == "R", g1, np.nan))
    f2 = np.where(sys_ == "G", F_GPS[1], np.where(sys_ == "R", g2, np.nan))
    return f1, f2


# ---------------------------------------------------------------- combinations
def combos(L1, L2, c1, c2, f1, f2):
    lam1, lam2 = C / f1, C / f2
    kappa = f1 ** 2 * f2 ** 2 / (f1 ** 2 - f2 ** 2) / (ALPHA * 1e16)     # TECU per metre
    gfp = (L1 * lam1 - L2 * lam2) * kappa
    gfc = (c2 - c1) * kappa
    mw = C * (L1 - L2) / (f1 - f2) - (f1 * c1 + f2 * c2) / (f1 + f2)
    return gfp, gfc, mw, mw / (C / (f1 - f2))


def multipath(code, L1, L2, f1, f2, band):
    """MP (m) = code - phase combination with the same geometry and ionosphere (teqc MP1/MP2).
    Contains multipath + noise of the code + a constant per arc (ambiguities, biases)."""
    a = (f1 / f2) ** 2
    ph1, ph2 = L1 * C / f1, L2 * C / f2
    if band == 1:
        return code - (1 + 2 / (a - 1)) * ph1 + (2 / (a - 1)) * ph2
    return code - (2 * a / (a - 1)) * ph1 + (2 * a / (a - 1) - 1) * ph2


# ---------------------------------------------------------------- noise and segments
def _diffs(x, sv, ep, order):
    d = pd.DataFrame({"x": np.asarray(x, float), "sv": np.asarray(sv), "t": pd.to_datetime(ep)})
    g = d.groupby("sv", sort=False)
    dt = g.t.diff().dt.total_seconds()
    dx = g.x.diff()
    if order == 1:
        ok = (dt == 30)
        return dx[ok & dx.notna()].to_numpy()
    dt_prev = dt.groupby(d.sv, sort=False).shift(1)
    d2 = dx.groupby(d.sv, sort=False).diff()
    ok = (dt == 30) & (dt_prev == 30)
    return d2[ok & d2.notna()].to_numpy()


def robust_sigma(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if len(v) < 10:
        return np.nan
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


def noise_d1(x, sv, ep):
    """White-noise sigma from 1st differences: robust_sigma(dx)/sqrt(2). Includes the signal rate."""
    s = robust_sigma(_diffs(x, sv, ep, 1))
    return s / np.sqrt(2) if s == s else np.nan


def noise_d2(x, sv, ep):
    """White-noise sigma from 2nd differences: robust_sigma(d2x)/sqrt(6). Removes constant rates."""
    s = robust_sigma(_diffs(x, sv, ep, 2))
    return s / np.sqrt(6) if s == s else np.nan


def segments(df, gfp_col="gf_phase", gap_s=300.0, jump_tecu=0.3):
    """Segment id per record (NaN where GF phase is missing). New segment after a gap > gap_s
    or where |2nd difference of GF phase| > jump_tecu (one-cycle L1 or L2 slip >= 1.3 TECU;
    a simultaneous N1=N2 slip ~0.5 TECU; quiet-day ionosphere << 0.1 TECU per 30 s^2)."""
    seg = np.full(len(df), np.nan)
    nid = 0
    for sv, idx in df.groupby("sv", sort=False).groups.items():
        g = df.loc[idx]
        ok = g[gfp_col].notna().to_numpy()
        ii = np.asarray(idx)[ok]
        if len(ii) == 0:
            continue
        t = df.loc[ii, "epoch"].to_numpy().astype("datetime64[s]").astype(float)
        x = df.loc[ii, gfp_col].to_numpy()
        new = np.zeros(len(ii), bool)
        new[0] = True
        dt = np.diff(t)
        new[1:] |= dt > gap_s
        dx = np.diff(x)
        d2 = np.full(len(ii), 0.0)
        d2[2:] = np.diff(dx)
        # the jump appears at index i in dx[i-1]; flag i where |d2| large and steps are 30 s
        cont = np.zeros(len(ii), bool)
        cont[2:] = (dt[1:] <= 30) & (dt[:-1] <= 30)
        new |= cont & (np.abs(d2) > jump_tecu) & (np.abs(np.r_[0, dx]) > jump_tecu / 2)
        seg[ii] = nid + np.cumsum(new) - 1
        nid += int(new.sum())
    return seg


def rayleigh(x, q_grid):
    """R(q) = |mean exp(2 pi i x/q)| for each q in q_grid (same units as x)."""
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) > 20000:
        x = np.random.default_rng(0).choice(x, 20000, replace=False)
    q = np.asarray(q_grid, float)
    out = np.empty(len(q))
    for i in range(0, len(q), 40):                         # chunks keep memory < ~15 MB
        ph = 2 * np.pi * x[None, :] / q[i:i + 40, None]
        out[i:i + 40] = np.hypot(np.cos(ph).mean(axis=1), np.sin(ph).mean(axis=1))
    return out


# ---------------------------------------------------------------- v1.1
def epoch_diffs(df, cols, max_dt=30.0):
    """Differences between consecutive epochs (<= max_dt s) of all `cols` per satellite; rows where every
    column is present at both epochs. Returns DataFrame sv, epoch, d<col>..."""
    ok = df[cols].notna().all(axis=1)
    d = df.loc[ok, ["epoch", "sv"] + list(cols)].sort_values(["sv", "epoch"])
    g = d.groupby("sv", sort=False)
    out = pd.DataFrame({"sv": d.sv, "epoch": d.epoch, "dt": g.epoch.diff().dt.total_seconds()})
    for c in cols:
        out["d" + c] = g[c].diff()
    return out[(out.dt > 0) & (out.dt <= max_dt)].dropna()


def fit_origin(y, x, clip=5.0, iters=4):
    """Robust least-squares slope of y = b*x (no intercept), iterated 5-sigma clipping.
    Returns (b, sigma_b, n_used, residual robust sigma)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    m = np.isfinite(x) & np.isfinite(y)
    x, y = x[m], y[m]
    if len(x) < 1 or not np.any(x):
        return np.nan, np.nan, 0, np.nan
    w = np.ones(len(x), bool)
    b = np.sum(x * y) / np.sum(x * x)
    for _ in range(iters if len(x) >= 5 else 0):
        r = y - b * x
        s = robust_sigma(r[w]) if w.sum() >= 10 else np.std(r[w])
        if not s or not np.isfinite(s):
            break
        w = np.abs(r) < clip * s
        if w.sum() < 2:
            break
        b = np.sum(x[w] * y[w]) / np.sum(x[w] ** 2)
    r = y[w] - b * x[w]
    s = robust_sigma(r) if w.sum() >= 10 else (np.std(r) if w.sum() > 2 else np.nan)
    return b, (s / np.sqrt(np.sum(x[w] ** 2)) if s == s else np.nan), int(w.sum()), s
