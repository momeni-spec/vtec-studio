"""slips.py — adaptive cycle-slip detection for COTE (P2_03 Cell 3, NOVELTY #3) and slip injection.

v1.0 (2026-11-18). Works on the 30-s day grid (rows = satellites, columns = 2880 epochs, NaN = no data).

Method (from P2_03 Cells 1-2):
  * segments: runs of epochs with MW and GF phase, short gaps (<= gap_bridge missing epochs) bridged; the step
    statistics never look across a segment edge (segments packed in one row, PAD NaN epochs apart).
  * MW step  = median(10 epochs from t) - median(10 epochs before t)       [wide-lane cycles]
    GF step  = line fit (6 epochs from t) - line fit (6 before), both at t - 1/2 epoch   [TECU, TEC rate removed]
    persistence = the same MW step from outer windows 10-30 epochs away.
  * MW test: z = |MW step| / sigma_MW(S1, minutes since the MW record started) (Cell 2 noise model).
  * GF test: z = |GF step| / sigma_act, sigma_act = 1.4826 x running median of |GF step| over +-30 epochs of the
    same segment (local ionospheric activity, floor gf_floor); 'fixed' mode = one sigma per constellation.
  * LLI bit 0 at t or t+-1 lowers both thresholds from k_sig to k_lli (prior only, never a cut by itself).
  * a run of epochs above threshold = one step, placed on the plateau of the step statistic (>= 70 % of its run
    maximum) at the largest 5-vs-5 mean difference (MW) / rate-removed 1st difference (GF).
  * runs of above-threshold epochs <= run_gap (4) epochs apart are merged into one step.
  * iterative: the segments are split at the slips found and tested again (up to 3 passes), so a second slip a few
    epochs from a large one is not hidden in the same window. Segments are packed end to end in one row with PAD
    NaN epochs between them (cost independent of the number of segments).
  * WL slip  = MW test passed and either |step| >= mw_big (2 cycles: a large step is cut whatever its shape) or the
    step is within ftol of a non-zero integer and persistent (or >= 2 cycles if the outer windows cannot be formed).  GF slip = GF test passed and not a WL slip; optional partner veto: if a ray whose
    IPP is closer than d_veto km shows |z_act| >= z_nb within +-1 epoch, the GF step is ionospheric (kept).
  * a slip is repaired if dN2 = (dGF/kappa - lambda1 dNw)/(lambda1 - lambda2) is resolvable (sigma <= 0.15 cycle,
    fraction <= 0.25), otherwise the arc is cut there. Arcs with >= min_arc epochs of GF code are valid;
    levelling = GF phase - mean(GF phase - GF code) over the arc (as PyTECGg, plain mean).
"""
import warnings
import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view as _swv

__version__ = "1.0 (P2_03 Cell 3)"
C = 299792458.0
ALPHA = 40.308

DEFAULTS = dict(n_mw=10, n_gf=6, nmin=4, k_sig=5.0, k_lli=3.5, frac_int=0.25, frac_max=0.4, persist=0.4,
                w_act=61, minp_act=20, gf_floor=0.10, gap_bridge=4, min_arc=30, d_veto=300.0, z_nb=2.5,
                rep_sig=0.15, rep_frac=0.25, el_min=10.0, r_shell_km=6371.0 + 350.0, mw_big=2.0, n_loc=5, plateau=0.7, n_pass=3, run_gap=4)


# ------------------------------------------------------------------ grid helpers
def runs(row):
    e = np.diff(np.r_[0, np.asarray(row, np.int8), 0])
    return np.flatnonzero(e == 1), np.flatnonzero(e == -1)


def segments(valid, gap_bridge):
    """valid: bool (n_sv, NT). Returns list of (row, j0, j1) with gaps of <= gap_bridge missing epochs bridged."""
    segs = []
    for r in range(valid.shape[0]):
        s, e = runs(valid[r])
        if not len(s):
            continue
        cs, ce = s[0], e[0]
        for a, b in zip(s[1:], e[1:]):
            if a - ce <= gap_bridge:
                ce = b
            else:
                segs.append((r, cs, ce))
                cs, ce = a, b
        segs.append((r, cs, ce))
    return segs


PAD = 31          # NaN epochs between packed segments: wider than every window (MW outer 30, half of w_act 30)


class Packed:
    """All segments laid end to end in ONE row, PAD NaN epochs apart, so no window crosses a segment edge and the
    cost does not grow with the number of segments (v1.0 used one full-day row per segment)."""
    def __init__(self, segs, shape):
        n = sum(b - a for _, a, b in segs) + PAD * (len(segs) + 1)
        self.prow = np.full(n, -1, np.int64)
        self.pj = np.full(n, -1, np.int64)
        self.pseg = np.full(n, -1, np.int64)
        p = PAD
        for i, (r, a, b) in enumerate(segs):
            self.prow[p:p + b - a], self.pj[p:p + b - a], self.pseg[p:p + b - a] = r, np.arange(a, b), i
            p += b - a + PAD
        self.m = self.prow >= 0
        self.shape, self.n = shape, n

    def stack(self, G):
        S = np.full((1, self.n), np.nan)
        S[0, self.m] = G[self.prow[self.m], self.pj[self.m]]
        return S

    def unstack(self, S):
        G = np.full(self.shape, np.nan)
        G[self.prow[self.m], self.pj[self.m]] = S[0, self.m]
        return G


def stack(G, segs):
    return Packed(segs, G.shape).stack(G)


def unstack(S, segs, shape):
    return Packed(segs, shape).unstack(S)


def _pad(G, n):
    P = np.full((G.shape[0], G.shape[1] + 2 * n), np.nan)
    P[:, n:-n] = G
    return P


def win_median(G, off, n, nmin):
    NT = G.shape[1]
    p = abs(off) + n
    W = _swv(_pad(G, p), n, axis=1)[:, p + off: p + off + NT]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        med = np.nanmedian(W, axis=2)
    med[np.isfinite(W).sum(axis=2) < nmin] = np.nan
    return med


def win_mean(G, off, n, nmin):
    NT = G.shape[1]
    p = abs(off) + n
    W = _swv(_pad(G, p), n, axis=1)[:, p + off: p + off + NT]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        m = np.nanmean(W, axis=2)
    m[np.isfinite(W).sum(axis=2) < nmin] = np.nan
    return m


def step_mw(G, n, nmin):
    return win_median(G, 0, n, nmin) - win_median(G, -n, n, nmin)


def outer_mw(G, n, nmin):
    return win_median(G, n, 2 * n, 2 * nmin) - win_median(G, -3 * n, 2 * n, 2 * nmin)


def _fit_at(W, x, x0, nmin):
    M = np.isfinite(W)
    Y = np.where(M, W, 0.0)
    S0, Sx, Sxx = M.sum(2), (M * x).sum(2), (M * x * x).sum(2)
    Sy, Sxy = Y.sum(2), (Y * x).sum(2)
    with np.errstate(invalid="ignore", divide="ignore"):
        den = S0 * Sxx - Sx ** 2
        b = (S0 * Sxy - Sx * Sy) / den
        v = (Sy - b * Sx) / S0 + b * x0
    v[(S0 < nmin) | ~(den > 0)] = np.nan
    return v


def step_gf(G, n, nmin):
    NT = G.shape[1]
    W = _swv(_pad(G, n), n, axis=1)
    return (_fit_at(W[:, n:n + NT], np.arange(0.0, n), -0.5, nmin)
            - _fit_at(W[:, 0:NT], np.arange(-n, 0.0), -0.5, nmin))


def diff_last(G):
    prev = pd.DataFrame(G).ffill(axis=1).shift(1, axis=1).to_numpy()
    return G - prev


def rate_removed(D, nbr=5):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return D - np.nanmedian(_swv(_pad(D, nbr), 2 * nbr + 1, axis=1)[:, :D.shape[1]], axis=2)


def t_acq_minutes(G_mw):
    """minutes since the current MW record started (new record after any missing MW epoch) - Cell 2 definition."""
    T = np.full(G_mw.shape, np.nan)
    for r in range(G_mw.shape[0]):
        s, e = runs(np.isfinite(G_mw[r]))
        for a, b in zip(s, e):
            T[r, a:b] = 0.5 * np.arange(b - a)
    return T


# ------------------------------------------------------------------ MW noise model (Cell 2 outputs)
S1_BINS = [0, 33, 36, 39, 42, 45, 48, 60]
ACQ_BINS = [0, 5, 10, 20, 1e9]
ACQ_LAB = ["0-5", "5-10", "10-20", ">=20"]


def mw_sigma(sys_, s1, tacq, nm, s1only, glob):
    """sigma of the MW step (WL cycles) per epoch: (sys, S1 bin, acq bin) cell with >= 30 epochs, else
    (sys, S1 bin), else the constellation's single sigma (Cell 1)."""
    key3 = {(r.sys, r.S1_bin, r.acq_bin): r.sigma_WLcyc for r in nm.itertuples() if r.n >= 30}
    key2 = {(r.sys, r.S1_bin): r.sigma for r in s1only.itertuples() if r.n >= 30}
    b1 = pd.cut(pd.Series(s1), S1_BINS).astype(str).to_numpy()
    b2 = pd.cut(pd.Series(tacq), ACQ_BINS, right=False, labels=ACQ_LAB).astype(str).to_numpy()
    out = np.array([key3.get((a, b, c), key2.get((a, b), np.nan)) for a, b, c in zip(sys_, b1, b2)], float)
    g = np.array([glob.get(a, np.nan) for a in sys_], float)
    return np.where(np.isfinite(out), out, g)


# ------------------------------------------------------------------ detector
def _classify(E, P, opts, G, Zsv, shape, meta):
    nw = np.round(E.mw_step)
    frac = np.abs(E.mw_step - nw)
    ftol = np.clip(2 * E.sig_mw.fillna(0.2), P["frac_int"], P["frac_max"])
    wl_int = (E.zmw_run >= 1) & (np.abs(nw) >= 1) & ((frac < ftol) | (np.abs(E.mw_step) > 5))
    dp = np.abs(E.mw_outer - E.mw_step)
    pers = np.select([E.mw_outer.isna(), dp <= np.maximum(P["persist"], 0.1 * np.abs(E.mw_step))], ["unknown", "yes"], "no")
    big = (E.zmw_run >= 1) & (np.abs(E.mw_step) >= P["mw_big"])            # large MW step: slip whatever its shape
    wl = (wl_int & ((pers == "yes") | ((pers == "unknown") & (np.abs(E.mw_step) >= 2)))) | big
    gfh = (E.zgf_run >= 1) & ~wl
    E["persist"], E["wl_int"], E["wl"], E["gf_hit"] = pers, wl_int, wl, gfh
    E["n_close"], E["partner_react"] = 0, False
    if gfh.any() and "lat" in G:                      # partner information always; veto only if opts["veto"]
        la, lo, el = np.radians(G["lat"]), np.radians(G["lon"]), G["el"]
        Zp = np.nan_to_num(Zsv, nan=0.0)
        Z3 = np.fmax(Zp, np.fmax(np.c_[Zp[:, 1:], np.zeros(shape[0])], np.c_[np.zeros(shape[0]), Zp[:, :-1]]))
        for k in np.flatnonzero(gfh.to_numpy()):
            r, j = int(E.row.iat[k]), int(E.j.iat[k])
            if not np.isfinite(la[r, j]):
                continue
            ok = np.isfinite(la[:, j]) & (el[:, j] >= P["el_min"])
            ok[r] = False
            if not ok.any():
                continue
            c = (np.sin(la[r, j]) * np.sin(la[ok, j]) + np.cos(la[r, j]) * np.cos(la[ok, j]) * np.cos(lo[ok, j] - lo[r, j]))
            d = P["r_shell_km"] * np.arccos(np.clip(c, -1, 1))
            close = d < P["d_veto"]
            E.iat[k, E.columns.get_loc("n_close")] = int(close.sum())
            E.iat[k, E.columns.get_loc("partner_react")] = bool((Z3[ok, j][close] >= P["z_nb"]).any())
    veto = gfh & E.partner_react & bool(opts.get("veto", False))
    E["slip"] = wl | (gfh & ~veto)
    E["kind"] = np.select([wl, gfh & ~veto, veto, E.is_mw], ["WL slip (MW)", "GF slip", "GF step, partner reacts (kept)",
                                                          "MW step, not integer/persistent (kept)"], "GF step below threshold")
    lam1, lam2, kap = (meta[x][E.row.to_numpy(int)] for x in ("lam1", "lam2", "kap"))
    nwu = np.where(wl | ((E.zmw_run >= 1) & (np.abs(nw) >= 1)), nw, 0.0)
    dn2 = (E.gf_step / kap - lam1 * nwu) / (lam1 - lam2)
    sn2 = E.sig_gf / (np.abs(lam1 - lam2) * kap)
    E["dNw"], E["dN2_float"], E["sig_N2"] = nwu, dn2, sn2
    rep = E.slip & (sn2 <= P["rep_sig"]) & (np.abs(dn2 - np.round(dn2)) <= P["rep_frac"])
    E["decision"] = np.select([rep, E.slip], ["repair", "cut"], "keep")
    E["dN2"] = np.where(rep, np.round(dn2), np.nan)
    E["dN1"] = E.dN2 + E.dNw
    E["rep_TECU"] = np.where(rep, (lam1 * E.dN1 - lam2 * E.dN2) * kap, 0.0)
    return E


_ECOLS = ["seg", "row", "j", "run", "is_mw", "mw_step", "mw_outer", "gf_step", "zmw_run", "zgf_run", "sig_mw", "sig_gf",
          "K", "lli", "pass"]


def _one_pass(segs, mw, gf, G, meta, opts, P, shape, it_):
    PK = Packed(segs, shape)
    srow = np.where(PK.m, meta["sys_row"][np.clip(PK.prow, 0, None)], "")
    Smw, Sgf = PK.stack(mw), PK.stack(gf)
    st_mw, st_gf = step_mw(Smw, P["n_mw"], P["nmin"]), step_gf(Sgf, P["n_gf"], P["nmin"])
    st_out = outer_mw(Smw, P["n_mw"], P["nmin"])
    # localisation: 5-vs-5 mean difference (MW) and rate-removed 1st difference (GF), searched only on the plateau
    # where the step statistic is >= plateau x its run maximum
    D_mw = win_mean(Smw, 0, P["n_loc"], 3) - win_mean(Smw, -P["n_loc"], P["n_loc"], 3)
    R_gf = rate_removed(diff_last(Sgf))
    sig_mw = PK.stack(G["sig_mw"])
    sig_q = np.array([meta["gf_sig_q"].get(s, np.nan) for s in srow], float)[None, :]
    if opts.get("gf_mode", "adaptive") == "adaptive":
        A = (pd.DataFrame(np.abs(st_gf).T).rolling(P["w_act"], center=True, min_periods=P["minp_act"])
             .median().to_numpy().T) * 1.4826
        sig_gf = np.fmax(np.where(np.isfinite(A), A, sig_q), P["gf_floor"])
    else:
        sig_gf = sig_q.copy()
    L = np.nan_to_num(PK.stack(np.where(G["lli"], 1.0, 0.0)), nan=0.0)
    Ln = np.maximum(L, np.maximum(np.c_[L[:, 1:], np.zeros(len(L))], np.c_[np.zeros(len(L)), L[:, :-1]])) > 0
    K = np.where(Ln & opts.get("use_lli", True), P["k_lli"], P["k_sig"])
    with np.errstate(invalid="ignore", divide="ignore"):
        z_mw = np.abs(st_mw) / sig_mw
        z_gf = np.abs(st_gf) / sig_gf
    fin = np.isfinite(Smw)
    Zm = np.where(fin, np.nan_to_num(z_mw / K, nan=0.0), 0.0)
    Zg = np.where(fin, np.nan_to_num(z_gf / K, nan=0.0), 0.0) if opts.get("use_gf", True) else np.zeros_like(Zm)
    SC = np.fmax(Zm, Zg)
    ev = []
    for i in range(1):
        a = SC[i] >= 1
        if not a.any():
            continue
        s, e = runs(a)
        if len(s) > 1:                          # runs <= run_gap epochs apart = the same step (one injected slip could
            keep = np.r_[True, (s[1:] - e[:-1]) > P["run_gap"]]       # otherwise give two cuts a few epochs apart)
            s, e = s[keep], np.r_[e[np.flatnonzero(keep)[1:] - 1], e[-1]]
        for j0, j1 in zip(s, e):
            is_mw = bool(Zm[i, j0:j1].max() >= 1)
            Ld = np.abs(D_mw[i]) if is_mw else np.abs(R_gf[i])
            St = np.abs(st_mw[i]) if is_mw else np.abs(st_gf[i])
            nxt = np.flatnonzero(fin[i, j1:j1 + 20])
            jj = j1 + nxt[0] + 1 if len(nxt) else j1
            pl_ = np.nan_to_num(St[j0:jj], nan=0.0)
            loc = np.where(pl_ >= P["plateau"] * pl_.max(), np.nan_to_num(Ld[j0:jj], nan=0.0) + 1e-9, -1.0)
            j = j0 + int(np.argmax(loc)) if loc.max() > 0 else j0 + int(np.argmax(SC[i, j0:j1]))

            def _v(X):
                if np.isfinite(X[i, j]):
                    return X[i, j]
                w = X[i, j0:j1]
                return w[np.nanargmax(np.nan_to_num(np.abs(w), nan=-1))] if np.isfinite(w).any() else np.nan
            ev.append(dict(seg=int(PK.pseg[j]), row=int(PK.prow[j]), j=int(PK.pj[j]), p=j, run=j1 - j0, is_mw=is_mw, mw_step=_v(st_mw), mw_outer=st_out[i, j],
                           gf_step=_v(st_gf), zmw_run=float(Zm[i, j0:j1].max()), zgf_run=float(Zg[i, j0:j1].max()),
                           sig_mw=sig_mw[i, j], sig_gf=sig_gf[i, j], K=K[i, j],
                           lli=bool(Ln[i, max(0, j0 - 1):j1 + 1].any()), **{"pass": it_}))
    E = pd.DataFrame(ev, columns=_ECOLS[:3] + ["p"] + _ECOLS[3:])
    E = E[E.row >= 0].drop(columns="p")
    return E, PK.unstack(z_gf), PK.unstack(np.broadcast_to(sig_gf, Sgf.shape)), PK.unstack(st_gf)


def detect(G, meta, opts, P=None):
    """G: dict of sv grids (n_sv, NT): mw (WL cycles), gf (TECU), gfc (GF code, TECU), sig_mw (WL cycles),
    lli (bool, LLI bit 0 on L1 or L2), and for the partner veto lat, lon (IPP, deg) and el (deg).
    meta: dict sys_row (array 'G'/'R' per sv row), gf_sig_q {sys: Cell-1 GF step sigma}, lam1, lam2, kap
    (per sv row: wavelengths in m, TECU per metre).
    opts: dict use_gf (bool), gf_mode ('adaptive'|'fixed'), veto (bool), use_lli (bool).
    Iterative: after each pass the segments are split at the slips found and tested again (up to P['n_pass']),
    so that a second slip a few epochs from a large one is not hidden in the same window.
    Returns dict: events (DataFrame), segs, arc (sv grid of arc ids, -1 = none), valid (bool sv grid),
    lev (levelled GF, sv grid), gf_fix (repaired GF phase, sv grid), z_gf, sig_gf (sigma_act), gf_step (sv grids,
    last pass)."""
    P = dict(DEFAULTS, **(P or {}))
    shape = G["mw"].shape
    valid = np.isfinite(G["mw"]) & np.isfinite(G["gf"])
    segs0 = segments(valid, P["gap_bridge"])
    mw = np.where(valid, G["mw"], np.nan)
    gf = np.where(valid, G["gf"], np.nan)
    acts = []                                   # accepted slip events of all passes
    segs = segs0
    for it_ in range(P["n_pass"]):
        E, Zsv, SGsv, STgf = _one_pass(segs, mw, gf, G, meta, opts, P, shape, it_)
        if len(E):
            E = _classify(E, P, opts, G, Zsv, shape, meta)
        else:
            E = E.reindex(columns=_ECOLS + ["persist", "wl_int", "wl", "gf_hit", "n_close", "partner_react", "slip", "kind",
                                            "dNw", "dN2_float", "sig_N2", "decision", "dN2", "dN1", "rep_TECU"])
        new = E[E.decision != "keep"]
        if it_ > 0 and len(new) and len(acts):
            done = pd.concat(acts)
            key = set(zip(done.row, done.j))
            new = new[[not any((r, j + d) in key for d in (-1, 0, 1)) for r, j in zip(new.row, new.j)]]
        keep_ev = E[E.decision == "keep"]
        if len(new):
            acts.append(new)
        if not len(new) or it_ == P["n_pass"] - 1:
            break
        # split the segments at every accepted slip and test again
        cuts = {}
        for r_, j_ in zip(pd.concat(acts).row, pd.concat(acts).j):
            cuts.setdefault(int(r_), set()).add(int(j_))
        segs = []
        for (r, a, b) in segs0:
            cs = sorted(j for j in cuts.get(r, ()) if a < j < b)
            edges = [a] + cs + [b]
            segs += [(r, x, y) for x, y in zip(edges[:-1], edges[1:]) if y > x]
    E = pd.concat(acts + [keep_ev], ignore_index=True) if acts else keep_ev.reset_index(drop=True)
    E = E.sort_values(["row", "j"]).reset_index(drop=True)
    # arcs after cuts, repairs, levelling (on the original segments)
    RP = np.zeros(shape)
    for r_ in E[E.decision == "repair"].itertuples():
        RP[r_.row, r_.j] += r_.rep_TECU
    gf_fix = np.full(shape, np.nan)
    arc_sv = np.full(shape, -1, np.int64)
    cutm = np.zeros(shape, bool)
    for r_ in E[E.decision == "cut"].itertuples():
        cutm[r_.row, r_.j] = True
    nid = 0
    for (r, a, b) in segs0:
        gf_fix[r, a:b] = gf[r, a:b] - np.cumsum(RP[r, a:b])
        loc = np.cumsum(cutm[r, a:b])
        arc_sv[r, a:b] = nid + loc
        nid += int(loc[-1]) + 1
    arc_sv[~valid] = -1
    lev, valid_arc, n_arcs, n_valid = level(gf_fix, np.where(valid, G["gfc"], np.nan), arc_sv, P["min_arc"])
    return dict(events=E, segs=segs0, arc=arc_sv, valid=valid_arc, lev=lev, gf_fix=gf_fix, z_gf=Zsv, sig_gf=SGsv, gf_step=STgf,
                n_arcs=n_arcs, n_valid=n_valid, n_passes=it_ + 1)


def level(gf, gfc, arc, min_arc):
    """Phase-to-code levelling as PyTECGg (plain mean): lev = gf - mean(gf - gfc) over each arc with >= min_arc
    epochs of GF code. arc: int grid (-1 = no arc). Returns (lev grid, valid bool grid, n_arcs, n_valid)."""
    m = (arc >= 0) & np.isfinite(gf)
    a = arc[m]
    pc = (gf - gfc)[m]
    c = np.isfinite(pc)
    u, inv = np.unique(a, return_inverse=True)
    n_code = np.bincount(inv, weights=c, minlength=len(u))
    s_pc = np.bincount(inv, weights=np.where(c, pc, 0.0), minlength=len(u))
    with np.errstate(invalid="ignore", divide="ignore"):
        off = np.where(n_code >= min_arc, s_pc / n_code, np.nan)
    lev = np.full(gf.shape, np.nan)
    lev[m] = gf[m] - off[inv]
    return lev, np.isfinite(lev), int(len(u)), int((n_code >= min_arc).sum())


# ------------------------------------------------------------------ injection
def inject_offsets(shape, sites, lam1, lam2, kap):
    """sites: DataFrame row, j, j_end (exclusive), dN1, dN2. Returns (dGF TECU grid, dMW WL-cycle grid,
    dL1, dL2 cycle grids) - offsets that persist from j to j_end on the satellite row."""
    dGF, dMW = np.zeros(shape), np.zeros(shape)
    d1, d2 = np.zeros(shape), np.zeros(shape)
    for s in sites.itertuples():
        d1[s.row, s.j:s.j_end] += s.dN1
        d2[s.row, s.j:s.j_end] += s.dN2
    dGF = (lam1[:, None] * d1 - lam2[:, None] * d2) * kap[:, None]
    dMW = d1 - d2
    return dGF, dMW, d1, d2
