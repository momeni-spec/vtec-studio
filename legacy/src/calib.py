"""calib.py v1.0 (P3_01 Cell 1) - single-station calibration for COTE, moved from P2_04 Cells 2-3 (numerics unchanged).

The estimators of P2_04 Cell 2 (fit, vdesign, solve, acf_factor, veq, cv, sat_mean) and the geometries of Cell 3 (exact
ray-sphere IPP, CODE MSLM, true-radius thin shell, set_geometry) lived in the notebook cells on module-level variables
(D, TS, EL, L, SYS, SATS, ARCS, SI, AI, SIG_A, M, XY, PHI_PYT, R_SHELL_KM). Here the same code is a method of
`Problem`, and those variables are attributes of the problem (one day, rows with el >= mask).

  geometry(kind, rec, el, az, lat_pyt, lon_pyt, h_km)   'pyt350' (PyTECGg calculate_ipp IPP + _mapping_function),
                                                        'mslm' (ray at 6371 + 506.7 km, CODE mapping alpha 0.9782),
                                                        'true' (ray at |receiver| + H, cos z' at the IPP)
  sig_a(arc_sys, el_med, n_code, lev_el, lev_b, n_ref)  levelling-error prior per arc (P2_03 Cell 4 numbers)
  Problem(...)                                          one day; .set_geometry(g); .fit(cfg, ...); .veq(res, ts);
                                                        .sat_mean(res); .cv(cfg); .same_sat(off)
  CFG_M3, CFG_M0                                        frozen configurations (P2_04 Cell 2 CV choice; PyTECGg)

Model (slant, Cell 2): levelled = VTEC(t, X, Y) / m(el) + b_s + e_a + noise; b_s one bias per satellite, e_a ~ N(0,
sigma_a^2); VTEC = cubic B-splines in time x polynomial surface in polar coordinates (1000 km on the geometry's own
shell radius), roughness penalty mu; weights m^2 / (sigma_v^2 F); 2 passes, 6-sigma outliers; covariance on request.
"""
import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.linalg import cho_factor, cho_solve

import geom
import gnss_comb

__version__ = "1.0 (P3_01 Cell 1)"
RE_PYT = 6371e3
H_PYT = 350.0
MSLM_H, MSLM_A = 506.7, 0.9782
OUTLIER, RHO_STOP, KMAX = 6.0, 0.05, 240
DEG_PYT, BATCH = 3, 30
NFOLD, CV_SEED, MIN_EP = 5, 2026, 30
CFG_M3 = dict(time="bspline", dt=60, space="geo", deg=3, bias="sat", mu=1.0)     # P2_04 Cell 2 CV choice (user run)
CFG_M0 = dict(time="batch", dt=BATCH, space="pyt", deg=DEG_PYT, bias="arc", mu=0.0)  # PyTECGg model + free arc biases
rs = gnss_comb.robust_sigma
GEO_LABEL = {"pyt350": "PyTECGg 350 km", "mslm": f"CODE MSLM {MSLM_H} km, alpha {MSLM_A}"}


# ------------------------------------------------------------------ geometry (P2_04 Cell 3)
def _mapping_pyt(el, h_m):
    from pytecgg.tec_calibration.calibration_preprocessing import _mapping_function
    return _mapping_function(np.asarray(el, float), h_m)


def ray(rec, el, az, r_shell_m):
    """IPP (geodetic lat/lon of the ray-sphere intersection, as PyTECGg calculate_ipp) and cos z' at the IPP.
    rec: receiver ECEF (m); el, az in deg (geodetic, from the receiver); r_shell_m: shell radius (geocentric)."""
    from pymap3d import ecef2geodetic
    lat_r, lon_r, _ = ecef2geodetic(*rec)
    la0, lo0 = np.radians(float(lat_r)), np.radians(float(lon_r))
    E_ = np.array([-np.sin(lo0), np.cos(lo0), 0.0])
    N_ = np.array([-np.sin(la0) * np.cos(lo0), -np.sin(la0) * np.sin(lo0), np.cos(la0)])
    U_ = np.array([np.cos(la0) * np.cos(lo0), np.cos(la0) * np.sin(lo0), np.sin(la0)])
    er, ar_ = np.radians(np.asarray(el, float)), np.radians(np.asarray(az, float))
    LOS = (np.cos(er) * np.sin(ar_))[:, None] * E_ + (np.cos(er) * np.cos(ar_))[:, None] * N_ + np.sin(er)[:, None] * U_
    RV = np.array(rec, float)
    RU = LOS @ RV
    s = -RU + np.sqrt(RU ** 2 - RV @ RV + r_shell_m ** 2)
    P = RV + s[:, None] * LOS
    la, lo, _ = ecef2geodetic(P[:, 0], P[:, 1], P[:, 2])
    return np.asarray(la, float), np.asarray(lo, float), (P * LOS).sum(1) / r_shell_m


def geometry(kind, rec, el, az=None, lat_pyt=None, lon_pyt=None, h_km=None):
    """dict(label, kind, H, lat, lon, m, r_km) for the rows given (Cell 3 geometry(), 'cell2' renamed 'pyt350')."""
    el = np.asarray(el, float)
    if kind == "pyt350":
        h = H_PYT if h_km is None else h_km
        return dict(label=GEO_LABEL["pyt350"] if h == H_PYT else f"PyTECGg {h:.0f} km", kind=kind, H=h,
                    lat=np.asarray(lat_pyt, float), lon=np.asarray(lon_pyt, float), m=_mapping_pyt(el, h * 1e3),
                    r_km=RE_PYT / 1e3 + h)
    if kind == "true":
        r = float(np.linalg.norm(rec)) + h_km * 1e3
        la, lo, cz = ray(rec, el, az, r)
        return dict(label=f"true radius {h_km:.0f} km", kind=kind, H=h_km, lat=la, lon=lo, m=cz, r_km=r / 1e3)
    if kind == "mslm":
        h = MSLM_H if h_km is None else h_km
        r = RE_PYT + h * 1e3
        la, lo, _ = ray(rec, el, az, r)
        z = np.radians(90.0 - el)
        m = np.cos(np.arcsin(RE_PYT / r * np.sin(MSLM_A * z)))
        return dict(label=GEO_LABEL["mslm"], kind=kind, H=h, lat=la, lon=lo, m=m, r_km=r / 1e3)
    raise ValueError(kind)


def sig_a(arc_sys, el_med, n_code, lev_el, lev_b, n_ref=240):
    """prior sd of the levelling error per arc (Cell 2): elevation interpolation of the P2_03 Cell 4 numbers at 22.5 /
    52.5 deg x (max(n_code, 30) / n_ref) ** exponent."""
    return np.array([np.interp(e if np.isfinite(e) else 30.0, [22.5, 52.5], lev_el[s]) * (max(n, 30) / n_ref) ** lev_b[s]
                     for s, e, n in zip(arc_sys, el_med, n_code)])


def phi_xy(X, Y, deg):
    return np.column_stack([X ** i * Y ** (d - i) for d in range(deg + 1) for i in range(d, -1, -1)])


def bspl(f):
    return np.column_stack([(1 - f) ** 3, 3 * f ** 3 - 6 * f ** 2 + 4, -3 * f ** 3 + 3 * f ** 2 + 3 * f + 1, f ** 3]) / 6


def sd_(v):
    v = np.asarray(v, float)
    return rs(v) if np.isfinite(v).sum() >= 10 else (float(np.nanstd(v)) if np.isfinite(v).sum() > 2 else np.nan)


# ------------------------------------------------------------------ one day
class Problem:
    """Rows: levelled epochs above the mask (sv, t, arc, el, az, levelled, PyTECGg IPP lat/lon). arc_sig: Series of
    sigma_a by arc id 'Gnn_aaaa'. The row order is (t, sv) as in P2_04 Cells 2-3."""

    def __init__(self, sv, t, arc_id, el, az, lev, lat_pyt, lon_pyt, arc_sig, t_day0, rec, when, year, cdip=None):
        D = pd.DataFrame({"sv": np.asarray(sv), "t": np.asarray(t, np.int64), "arc_id": np.asarray(arc_id),
                          "el": np.asarray(el, float), "az": np.asarray(az, float), "levelled": np.asarray(lev, float),
                          "lat_ipp": np.asarray(lat_pyt, float), "lon_ipp": np.asarray(lon_pyt, float),
                          "row0": np.arange(len(sv))})
        D = D.sort_values(["t", "sv"]).reset_index(drop=True)
        self.D, self.row0 = D, D.row0.to_numpy()
        self.T_DAY0, self.REC, self.YEAR = int(t_day0), tuple(float(x) for x in rec), int(year)
        self.TS = (D.t - self.T_DAY0).to_numpy(float)
        self.EL, self.AZ, self.L = D.el.to_numpy(float), D.az.to_numpy(float), D.levelled.to_numpy(float)
        self.SYS = D.sv.str[0].to_numpy()
        self.SYSTEMS = tuple(s for s in ("G", "R") if (self.SYS == s).any())
        self.SATS = sorted(D.sv.unique())
        self.ARCS = sorted(D.arc_id.unique())
        self.SI = pd.Index(self.SATS).get_indexer(D.sv)
        self.AI = pd.Index(self.ARCS).get_indexer(D.arc_id)
        self.nS, self.nA, self.NR = len(self.SATS), len(self.ARCS), len(D)
        self.arc_sv = np.array([a.split("_")[0] for a in self.ARCS])
        self.arc_sys = np.array([a[0] for a in self.ARCS])
        self.SI_arc = pd.Index(self.SATS).get_indexer(self.arc_sv)
        self.SIG_A = pd.Series(arc_sig).reindex(self.ARCS).to_numpy(float)
        from pymap3d import ecef2geodetic
        la, lo, _ = ecef2geodetic(*self.REC)
        self.LAT_R, self.LON_R = float(la), float(lo)
        self.CDIP, self.cdip_src = (cdip, "given") if cdip is not None else geom.dipole_coeffs(when)
        mr, mlr = geom.dipole(self.LAT_R, self.LON_R, self.CDIP)
        self.mlat_r, self.mlon_r = float(mr), float(mlr)
        from pytecgg.tec_calibration import extract_modip
        self.MODIP_REC = float(extract_modip(coords=self.REC, year=self.YEAR, coord_type="ecef")[0])
        self.ARC_T0 = pd.Series(self.TS, index=D.arc_id).groupby(level=0).min().reindex(self.ARCS).to_numpy()
        self.ARC_N = np.bincount(self.AI, minlength=self.nA)
        self.M = self.XY = self.PHI_PYT = None
        self.R_SHELL_KM, self.geo = RE_PYT / 1e3 + H_PYT, None
        self._CACHE = {}

    # ---------------------------------------------------------- geometry
    def geometry(self, kind, h_km=None):
        return geometry(kind, self.REC, self.EL, self.AZ, self.D.lat_ipp.to_numpy(float), self.D.lon_ipp.to_numpy(float), h_km)

    def polar(self, colat_deg, ang_deg):
        rho = self.R_SHELL_KM * np.radians(colat_deg) / 1e3
        return rho * np.cos(np.radians(ang_deg)), rho * np.sin(np.radians(ang_deg))

    def set_geometry(self, g):
        """make geometry g the current one (mapping, polar frames, PyTECGg polynomial) - Cell 3 set_geometry."""
        from pytecgg.tec_calibration import extract_modip
        from pytecgg.tec_calibration.calibration_preprocessing import _polynomial_expansion
        self.geo = g
        self.R_SHELL_KM = g["r_km"]
        self.M = g["m"]
        mlat, mlon = geom.dipole(g["lat"], g["lon"], self.CDIP)
        _, mlt = geom.local_times(self.D.t.to_numpy(float), g["lon"], mlon, self.CDIP)
        self.XY = {"geo": self.polar(90 + g["lat"], g["lon"]), "mlt": self.polar(90 + mlat, 15 * mlt)}
        mod = extract_modip(coords=(g["lon"], g["lat"]), year=self.YEAR, coord_type="geo")
        self.PHI_PYT = _polynomial_expansion(mod, np.full(self.NR, self.MODIP_REC), g["lon"],
                                             np.full(self.NR, self.LON_R), DEG_PYT)
        self._CACHE.clear()

    def station_xy(self, frame, ts):
        ts = np.asarray(ts, float)
        if frame == "geo":
            x, y = self.polar(90 + self.LAT_R, self.LON_R)
            return np.full(len(ts), x), np.full(len(ts), y)
        _, mr = geom.local_times(ts + self.T_DAY0, self.LON_R, self.mlon_r, self.CDIP)
        return self.polar(90 + self.mlat_r, 15 * mr)

    # ---------------------------------------------------------- estimator (Cell 2 v1.0, unchanged)
    def vdesign(self, cfg):
        key = (cfg["time"], cfg["dt"], cfg["space"], cfg["deg"])
        if key in self._CACHE:
            return self._CACHE[key]
        TS, NR, M = self.TS, self.NR, self.M
        Phi = self.PHI_PYT if cfg["space"] == "pyt" else phi_xy(*self.XY[cfg["space"]], cfg["deg"])
        P = Phi.shape[1]
        dts = cfg["dt"] * 60.0
        if cfg["time"] == "batch":
            t0 = TS.min()
            bi = ((TS - t0) // dts).astype(int)
            nK = int(bi.max()) + 1
            cols = bi[:, None] * P + np.arange(P)
            vals = Phi
            DTD = None
        else:
            u = TS / dts
            i0 = np.floor(u).astype(int)
            W4 = bspl(u - i0)
            nK = int(np.ceil(86400.0 / dts)) + 3
            cols = ((i0[:, None] + np.arange(4))[:, :, None] * P + np.arange(P)).reshape(NR, 4 * P)
            vals = (W4[:, :, None] * Phi[:, None, :]).reshape(NR, 4 * P)
            D2 = np.diff(np.eye(nK), 2, axis=0)
            DTD = np.kron(D2.T @ D2, np.eye(P)) / (dts / 3600.0) ** 3
        q = cols.shape[1]
        A = sp.csr_matrix(((vals / M[:, None]).ravel(), (np.repeat(np.arange(NR), q), cols.ravel())), shape=(NR, nK * P))
        ts_min = TS.min()

        def evaluate(ts):
            """rows of the VTEC model at the station zenith (VEq) for times ts (s of day)."""
            ts = np.asarray(ts, float)
            n = len(ts)
            G_ = np.zeros((n, nK * P))
            if cfg["space"] == "pyt":
                ph = np.zeros((n, P))
                ph[:, 0] = 1.0
            else:
                ph = phi_xy(*self.station_xy(cfg["space"], ts), cfg["deg"])
            if cfg["time"] == "batch":
                b = ((ts - ts_min) // dts).astype(int)
                ok = (b >= 0) & (b < nK)
                for p in range(P):
                    G_[np.flatnonzero(ok), b[ok] * P + p] = ph[ok, p]
            else:
                uu = ts / dts
                ii = np.floor(uu).astype(int)
                ww = bspl(uu - ii)
                for k in range(4):
                    for p in range(P):
                        G_[np.arange(n), (ii + k) * P + p] = ww[:, k] * ph[:, p]
            return G_

        self._CACHE[key] = (A, DTD, evaluate, nK * P)
        return self._CACHE[key]

    def full_design(self, cfg):
        A_v, DTD, ev, nc = self.vdesign(cfg)
        NR, nS, nA = self.NR, self.nS, self.nA
        if cfg["bias"] == "sat":
            Bb = sp.csr_matrix((np.ones(2 * NR), (np.repeat(np.arange(NR), 2),
                                                  np.column_stack([self.SI, nS + self.AI]).ravel())), shape=(NR, nS + nA))
        else:
            Bb = sp.csr_matrix((np.ones(NR), (np.arange(NR), self.AI)), shape=(NR, nA))
        return sp.hstack([A_v, Bb]).tocsr(), DTD, ev, nc

    def acf_factor(self, rv, keep):
        """integrated autocorrelation time (epochs) of the vertical residuals inside arcs: 1 + 2 sum rho_k up to the
        first lag with rho < RHO_STOP (pooled over arcs, k <= KMAX)."""
        G_ = np.full((self.nA, 2880), np.nan)
        jj = (self.TS // 30).astype(int)
        G_[self.AI[keep], jj[keep]] = rv[keep]
        tau, rho = 1.0, []
        for k in range(1, KMAX + 1):
            a, b = G_[:, :-k], G_[:, k:]
            v = np.isfinite(a) & np.isfinite(b)
            if v.sum() < 100:
                break
            r_ = float((a[v] * b[v]).sum() / (0.5 * (a[v] ** 2 + b[v] ** 2).sum()))
            rho.append(r_)
            if r_ < RHO_STOP:
                break
            tau += 2 * r_
        return tau, np.array(rho)

    def solve(self, cfg, A, DTD, nc, w, rows, Lv, prior_scale=1.0):
        """weighted least squares with the roughness penalty and the arc prior. rows: bool mask of the data used."""
        Ar = A[rows]
        wr = w[rows]
        N = (Ar.T @ Ar.multiply(wr[:, None])).toarray()
        rhs = Ar.T @ (wr * Lv[rows])
        if DTD is not None:
            N[:nc, :nc] += cfg["mu"] * DTD
        if cfg["bias"] == "sat" and np.isfinite(prior_scale):
            ia = nc + self.nS + np.arange(self.nA)
            N[ia, ia] += 1.0 / (self.SIG_A * prior_scale) ** 2
        # equilibrate before a tiny ridge that only acts on columns without data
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

    def fit(self, cfg, rows=None, Lv=None, equal_w=False, prior_scale=1.0, sig=None, F=None, cov=False, fixed=False):
        """2 passes (pass 1: sd 2 TECU, F = 1; pass 2: per-constellation sd, F from the residual autocorrelation, 6-sigma
        outliers out). equal_w: PyTECGg weighting (unweighted in the vertical), one pass, no outlier removal.
        fixed: use the given sig, F (and rows) in a single pass (cross-validation)."""
        SYS, M, NR, nS = self.SYS, self.M, self.NR, self.nS
        Lv = self.L if Lv is None else Lv
        rows = np.ones(NR, bool) if rows is None else rows
        A, DTD, ev, nc = self.full_design(cfg)
        sig = dict(sig or {"G": 2.0, "R": 2.0})
        F = 1.0 if F is None else F
        keep = rows.copy()
        passes = 1 if (equal_w or fixed) else 2
        for p in range(passes):
            sv_ = np.array([sig.get(s, 2.0) for s in SYS])
            w = M ** 2 if equal_w else M ** 2 / (sv_ ** 2 * F)
            x, N, cf = self.solve(cfg, A, DTD, nc, w, keep, Lv, prior_scale)
            rv = (Lv - A @ x) * M
            if p == passes - 1:
                break
            sig = {s: rs(rv[keep & (SYS == s)]) for s in self.SYSTEMS if (keep & (SYS == s)).sum() >= 10}
            F, _ = self.acf_factor(rv, keep)
            sv_ = np.array([sig.get(s, 2.0) for s in SYS])
            keep = rows & (np.abs(rv) <= OUTLIER * sv_)
        sig_out = {s: rs(rv[keep & (SYS == s)]) for s in self.SYSTEMS if (keep & (SYS == s)).sum() >= 10}
        F_out, rho = self.acf_factor(rv, keep)
        res = {"cfg": cfg, "x": x, "rv": rv, "keep": keep, "sig": sig, "F": F, "sig_out": sig_out, "F_out": F_out,
               "rho": rho, "nc": nc, "ev": ev, "A": A, "N": N, "cf": cf, "Lv": Lv, "geo": self.geo["label"] if self.geo else ""}
        if cfg["bias"] == "sat":
            res["b_sat"] = pd.Series(x[nc:nc + nS], index=self.SATS)
            res["e_arc"] = pd.Series(x[nc + nS:], index=self.ARCS)
            res["off_arc"] = pd.Series(x[nc + self.SI_arc] + x[nc + nS:], index=self.ARCS)
        else:
            res["off_arc"] = pd.Series(x[nc:], index=self.ARCS)
        res["off_epoch"] = res["off_arc"].to_numpy()[self.AI]
        if cov:
            if res["cf"] is not None:
                dg = res["cf"][1]
                C = cho_solve(res["cf"][0], np.eye(len(x))) / dg[:, None] / dg[None, :]
            else:
                C = np.linalg.pinv(N)
            res["C"] = C
            if cfg["bias"] == "sat":
                SI_arc = self.SI_arc
                res["sb_sat"] = pd.Series(np.sqrt(np.diag(C)[nc:nc + nS]), index=self.SATS)
                ia = nc + nS + np.arange(self.nA)
                cs = C[nc + SI_arc, nc + SI_arc] + C[ia, ia] + 2 * C[nc + SI_arc, ia]
                res["sb_arc"] = pd.Series(np.sqrt(cs), index=self.ARCS)
            else:
                res["sb_arc"] = pd.Series(np.sqrt(np.diag(C)[nc:]), index=self.ARCS)
        return res

    def sat_mean(self, res):
        if res["cfg"]["bias"] == "sat":
            return res["b_sat"]
        n_ = np.bincount(self.AI[res["keep"]], minlength=self.nA).astype(float)
        bs = pd.DataFrame({"sv": self.arc_sv, "b": res["off_arc"].to_numpy(), "n": n_})
        bs = bs[bs.n > 0]
        return pd.Series({s: float(np.average(g.b, weights=g.n)) for s, g in bs.groupby("sv")})

    def veq(self, res, ts):
        G_ = res["ev"](ts)
        v = G_ @ res["x"][:res["nc"]]
        sd = (np.sqrt(np.einsum("ij,jk,ik->i", G_, res["C"][:res["nc"], :res["nc"]], G_)) if "C" in res
              else np.full(len(ts), np.nan))
        return v, sd

    def same_sat(self, off, sig=None):
        """consecutive arcs of the same satellite (>= MIN_EP epochs above the mask): db = b_k+1 - b_k."""
        q = pd.DataFrame({"sv": self.arc_sv, "t0": self.ARC_T0, "n": self.ARC_N, "b": off.reindex(self.ARCS).to_numpy()})
        q = q[(q.n >= MIN_EP) & q.b.notna()].sort_values(["sv", "t0"])
        pr = []
        for sv, g in q.groupby("sv"):
            b = g.b.to_numpy()
            pr += [{"sv": sv, "db": b[k + 1] - b[k]} for k in range(len(b) - 1)]
        return pd.DataFrame(pr, columns=["sv", "db"])

    def cv(self, cfg, nfold=NFOLD, seed=CV_SEED):
        """Cell 2 cross-validation: whole arcs left out (folds from a seeded permutation of the arcs), each held-out
        arc predicted from its satellite's bias and the VTEC model; errors in the vertical with the current mapping."""
        base = self.fit(cfg)
        A, DTD, ev, nc = self.full_design(cfg)
        fold = (np.random.default_rng(seed).permutation(self.nA) % nfold)[self.AI]
        svs = self.D.sv.to_numpy()
        rows_err, arc_err = [], []
        for k in range(nfold):
            te = fold == k
            tr = base["keep"] & ~te
            sv_tr = set(svs[tr])
            r = self.fit(cfg, rows=tr, sig=base["sig"], F=base["F"], fixed=True)
            pred = A @ r["x"]
            ok = te & base["keep"] & np.isin(svs, list(sv_tr))
            e = (self.L - pred) * self.M
            rows_err.append(e[ok])
            arc_err.append(pd.Series((self.L - pred)[ok]).groupby(self.AI[ok]).mean().to_numpy())
        e, ea = np.concatenate(rows_err), np.concatenate(arc_err)
        return {"cv_rms_vert": float(np.sqrt(np.mean(e ** 2))), "cv_robust_sd_vert": rs(e),
                "cv_arc_offset_sd_slant": sd_(ea), "fit_robust_sd_vert": rs(base["rv"][base["keep"]]),
                "F_epochs": base["F"], "n_cv": len(e)}
