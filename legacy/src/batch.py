"""batch.py v1.0 (P3_01 Cell 1) - one day of the frozen chain -> daily files + one status row; restartable loop.

  build_frozen(p203, policy, lev_file, extra)   frozen_phase3.json content from the user's P2_03 tables (+ SHA-256)
  Context(project, data, frozen)                paths, frozen numbers, k table, validity, the year's nav_clean tables
  run_day(doy, C, keep=False)                   full chain of one day -> outputs\\P3_01\\days\\*_2024DDD.* ; status dict
                                                (+ the in-memory day if keep: problem, fits, tables - for Cell 1 checks)
  run_days(days, C, force=False, say=print)     loop with restart (days with status 'ok' and their files are skipped)
  status_table(C)                               batch_status.csv as a DataFrame

A failing day is caught: status 'error' + message, and the loop goes on.
v1.1 (Cell 2): Context.cfg_m3 / cfg_label (the M3 configuration is an OPTION; default = frozen, user decision (i)
2026-11-20); GPS-alone - GLONASS-alone VEq only where both systems have data (+-30 min); nav flag (> 5 % of a
system's epochs without position); per-system epoch counts; restart re-runs a day whose status row was made with
another frozen hash, batch version or M3 configuration.
"""
import hashlib
import json
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

import calib
import day_chain
import gnss_comb

__version__ = "1.1 (P3_01 Cell 2)"
TT5 = np.arange(0.0, 86400.0, 300.0)           # 5-min VEq grid (s of day)
EL_MASK = 10.0


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# ------------------------------------------------------------------ frozen choices
LEV_EL = {"G": [0.93, 0.55], "R": [0.60, 0.30]}       # P2_03 Cell 4 (user run), arcs at 15-30 / > 45 deg
LEV_B_FALLBACK = {"G": -0.09, "R": -0.16}


def build_frozen(p203, policy, doy_ref=77):
    """frozen_phase3.json from P2_03 Cell 1 step_thresholds, Cell 2 mw_noise_model + mw_noise_vs_s1, Cell 4
    lev_err_vs_length (optional), the nav policy. Returns (dict, list of missing required files)."""
    p203, policy = Path(p203), Path(policy)
    f = {"step_thresholds": p203 / f"step_thresholds_doy{doy_ref:03d}.csv",
         "mw_noise_model": p203 / f"mw_noise_model_doy{doy_ref:03d}.csv",
         "mw_noise_vs_s1": p203 / f"mw_noise_vs_s1_doy{doy_ref:03d}.csv",
         "lev_err_vs_length": p203 / f"lev_err_vs_length_doy{doy_ref:03d}.csv", "policy": policy}
    missing = [k for k, p in f.items() if not p.exists() and k != "lev_err_vs_length"]
    if missing:
        return None, missing
    th = pd.read_csv(f["step_thresholds"]).set_index("sys")
    nm = pd.read_csv(f["mw_noise_model"])
    s1 = pd.read_csv(f["mw_noise_vs_s1"])
    lb, lb_src = dict(LEV_B_FALLBACK), "fallback (P2_03 Cell 4 user-run fit)"
    if f["lev_err_vs_length"].exists():
        lt = pd.read_csv(f["lev_err_vs_length"])
        if "power_law_exponent" in lt:
            for s_ in ("G", "R"):
                q = lt[lt.sys == s_]
                if len(q) and np.isfinite(q.power_law_exponent.iloc[0]):
                    lb[s_] = float(q.power_law_exponent.iloc[0])
            lb_src = "lev_err_vs_length file"
    pol = json.loads(f["policy"].read_text(encoding="utf-8"))
    k_map, k_where, _ = gnss_comb.load_k(f["policy"])
    import slips
    fr = {"created": time.strftime("%Y-%m-%d %H:%M"), "reference_day": doy_ref,
          "code_pins": {"G": ["L1", "L2", "C1", "P2"], "R": ["L1", "L2", "P1", "P2"]},
          "glonass_k": {k: int(v) for k, v in sorted(k_map.items())},
          "groups": {"GLONASS weak signal": ["R06", "R13", "R19", "R20"], "GLONASS L1-only": ["R10", "R23"],
                     "note": "R13 L1-only from DOY 220"},
          "validity_s": pol["validity_s"]["nominal"], "health_policy": pol.get("health_policy", {}),
          "detector_A": {"opts": day_chain.DET_A, "slips_DEFAULTS": slips.DEFAULTS, "slips_overrides": {},
                         "lli_prior_k": slips.DEFAULTS["k_lli"],
                         "mw_step_sigma_WLcyc": {s: float(th.loc[s, "MW_step_sigma_WLcyc"]) for s in th.index},
                         "gf_step_sigma_TECU": {s: float(th.loc[s, "GF_step_sigma_TECU"]) for s in th.index},
                         "mw_noise_model": nm[["sys", "S1_bin", "acq_bin", "n", "sigma_WLcyc"]].to_dict("records"),
                         "mw_noise_vs_s1": s1[["sys", "S1_bin", "n", "sigma"]].to_dict("records")},
          "levelling_prior": {"LEV_EL_at_22.5_52.5": LEV_EL, "LEV_B": lb, "LEV_B_source": lb_src, "N_REF": 240},
          "calibration": {"EL_MASK": EL_MASK, "CFG_M3": calib.CFG_M3, "CFG_M0": calib.CFG_M0, "OUTLIER": calib.OUTLIER,
                          "RHO_STOP": calib.RHO_STOP, "KMAX": calib.KMAX, "M0": "PyTECGg calculate_tec defaults (350 km, "
                          "30-min batches, degree 3, one bias per arc)"},
          "geometries": {"pyt350": {"RE_km": calib.RE_PYT / 1e3, "H_km": calib.H_PYT},
                         "mslm": {"R_km": calib.RE_PYT / 1e3, "H_km": calib.MSLM_H, "alpha": calib.MSLM_A}},
          "sources": {k: {"file": str(p), "sha256": sha256(p) if p.exists() else None} for k, p in f.items()}}
    return json.loads(json.dumps(fr, default=float)), []


def frozen_hash(fr):
    core = {k: v for k, v in fr.items() if k not in ("created", "sources")}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ context
class Context:
    def __init__(self, project, data, frozen, year=2024, nav_g=None, nav_r=None, systems=("G", "R")):
        self.project, self.data, self.year = Path(project), Path(data), year
        self.systems = tuple(systems)          # calibration systems (Claude's tests: "G"); the user runs G + R
        self.frozen, self.fhash = frozen, frozen_hash(frozen)
        self.out = self.project / "outputs" / "P3_01"
        self.days = self.out / "days"
        self.days.mkdir(parents=True, exist_ok=True)
        self.status_file = self.out / "batch_status.csv"
        self.k_map = {k: int(v) for k, v in frozen["glonass_k"].items()}
        self.val = {s: float(v) for s, v in frozen["validity_s"].items()}
        self.lev_el = {s: tuple(v) for s, v in frozen["levelling_prior"]["LEV_EL_at_22.5_52.5"].items()}
        self.lev_b = dict(frozen["levelling_prior"]["LEV_B"])
        self.n_ref = frozen["levelling_prior"]["N_REF"]
        p105 = self.project / "outputs" / "P1_05"
        self.nav_g = nav_g if nav_g is not None else pd.read_csv(p105 / "nav_clean_gps_2024.csv.gz")
        self.nav_r = nav_r if nav_r is not None else pd.read_csv(p105 / "nav_clean_glo_2024.csv.gz")
        self.force_error = set()                # days that raise on purpose (Claude's restart test)
        self.cfg_m3 = dict(calib.CFG_M3)        # OPTION: M3 configuration (default = frozen, P2_04 Cell 2 CV choice)
        self.cfg_label = "frozen"
        self.nav_flag_pct = 5.0                 # OPTION: nav flag when more than this % of a system's epochs lack a position

    def signature(self):
        """what a status row must match to be skipped on restart."""
        return f"{self.fhash}|{__version__.split()[0]}|{self.cfg_label}:{json.dumps(self.cfg_m3, sort_keys=True)}"

    def files(self, doy):
        y = f"{self.year}{doy:03d}"
        return {k: self.days / f"{k}_{y}.{e}" for k, e in (("tec", "csv.gz"), ("veq", "csv"), ("bias", "csv"),
                                                             ("arcs", "csv"))}


# ------------------------------------------------------------------ one day
def run_day(doy, C, keep=False):
    T = {}
    t0 = time.time()
    st = {"doy": doy, "signature": C.signature(), "m3_cfg": C.cfg_label, "date": str((pd.Timestamp(f"{C.year}-01-01") + pd.Timedelta(days=doy - 1)).date()),
          "status": "running", "message": "", "frozen": C.fhash,
          "versions": f"calib {calib.__version__.split()[0]}, day_chain {day_chain.__version__.split()[0]}, "
                      f"batch {__version__.split()[0]}"}
    f_obs = day_chain.find_obs(C.data, C.year, doy)
    if f_obs is None:
        st.update(status="missing obs", message=f"no observation file for DOY {doy:03d}")
        return st, None
    T0 = day_chain.t_day0(C.year, doy)
    if doy in C.force_error:
        raise RuntimeError(f"forced error for the restart test (DOY {doy:03d})")
    # 1. observations
    df, info = day_chain.decode(f_obs)
    rec = tuple(info["approx_xyz"])
    inday = ((df.t >= T0) & (df.t < T0 + 86400)).mean() if len(df) else 0.0
    if inday < 0.5:
        raise ValueError(f"{f_obs.name}: only {100 * inday:.1f} % of the epochs fall in DOY {doy:03d} (wrong file / day?)")
    df = day_chain.combos(df, C.k_map)
    T["decode_s"] = time.time() - t0
    t1 = time.time()
    # 2. navigation -> our positions -> PyTECGg calculate_ipp
    cg, cr = day_chain.nav_day(C.nav_g, C.nav_r, T0)
    X, _ = day_chain.positions(df[["sv", "t"]], cg, cr, C.val)
    ip, ctx = day_chain.ipp350(X, rec)
    T["nav_ipp_s"] = time.time() - t1
    nopos = ~np.isfinite(X).all(1)
    for s_ in ("G", "R"):
        m = (df.sys == s_).to_numpy()
        st[f"nav_nopos_pct_{s_}"] = 100 * float(nopos[m].mean()) if m.any() else np.nan
    st["nav_sv_without_record"] = " ".join(sorted(set(df.sv[nopos]) - set(df.sv[~nopos])))
    st["nav_flag"] = " ".join(s_ for s_ in ("G", "R") if st.get(f"nav_nopos_pct_{s_}", 0) > C.nav_flag_pct)
    # 3-4. combinations on the grid, detector A, levelling
    t1 = time.time()
    det = day_chain.detector_A(df, C.frozen, C.k_map, T0)
    svs, A = det["svs"], det["A"]
    G = {}
    for c in ("lat_ipp", "lon_ipp", "ele", "azi"):
        g_ = np.full((len(svs), day_chain.NT), np.nan)
        ok = det["inday"]
        g_[det["isv"][ok], det["it"][ok]] = ip[c][ok]
        G[c] = g_
    LAT, LON, ELE, AZI = G["lat_ipp"], G["lon_ipp"], G["ele"], G["azi"]
    AB = day_chain.arc_table(det, ELE)
    qc = day_chain.mw_qc(det)
    T["detector_s"] = time.time() - t1
    st.update(n_sat_epochs=int(len(df)), n_sats=int(df.sv.nunique()), n_dual=det["n_dual"], n_cuts=det["n_cut"],
              n_repairs=det["n_repair"], n_arcs=int(A["n_arcs"]), n_valid_arcs=int(A["n_valid"]),
              pct_levelled=det["pct_levelled"], **qc,
              start_WL=int((AB.start_type == "WL cut").sum()), start_gap=int((AB.start_type == "gap").sum()),
              start_acq=int((AB.start_type == "acquisition").sum()))
    # 5. PyTECGg baseline M0 (350 km, el >= mask) as a user calls it
    t1 = time.time()
    B0, V0 = day_chain.pyt_m0(det, (LAT, LON, ELE, AZI), ctx, T0, el_mask=EL_MASK, systems=C.systems)
    T["m0_pytecgg_s"] = time.time() - t1
    # 6. the calibration problem (el >= mask), geometries, fits
    t1 = time.time()
    lev = A["lev"]
    r_all, j_all = np.nonzero(np.isfinite(lev) & np.isfinite(ELE) & np.isin(det["sys_row"], C.systems)[:, None])
    arc_all = np.array([f"{svs[a]}_{b:04d}" for a, b in zip(r_all, A["arc"][r_all, j_all])], dtype=object)
    use = ELE[r_all, j_all] >= EL_MASK
    sig = pd.Series(calib.sig_a(AB.sv.str[0].to_numpy(), AB.el_med.to_numpy(float), AB.n_code.to_numpy(float),
                                C.lev_el, C.lev_b, C.n_ref), index=AB.arc.to_numpy())
    AB["sigma_a"] = sig.to_numpy()
    rr, jj = r_all[use], j_all[use]
    when = str((pd.Timestamp(f"{C.year}-01-01") + pd.Timedelta(days=doy - 1)).date())
    PB = calib.Problem(np.array(svs)[rr], T0 + 30 * jj, arc_all[use], ELE[rr, jj], AZI[rr, jj], lev[rr, jj],
                       LAT[rr, jj], LON[rr, jj], sig, T0, rec, when, C.year)
    geos = {"mslm": PB.geometry("mslm"), "p350": PB.geometry("pyt350")}
    T["geometry_s"] = time.time() - t1
    t1 = time.time()
    FIT = {}
    for gk in ("p350", "mslm"):
        PB.set_geometry(geos[gk])
        FIT[("M3", gk)] = PB.fit(C.cfg_m3, cov=True)
        FIT[("M0", gk)] = PB.fit(calib.CFG_M0, equal_w=True)
        for s_ in PB.SYSTEMS:
            if len(PB.SYSTEMS) > 1:
                FIT[("M3" + s_, gk)] = PB.fit(C.cfg_m3, rows=(PB.SYS == s_))
    T["fits_s"] = time.time() - t1
    t1 = time.time()
    # M0 re-solved by our code vs PyTECGg (same model, same data, 350 km) -> must agree to <= 1e-2
    d0 = (FIT[("M0", "p350")]["off_arc"] - B0.reindex(PB.ARCS)).abs()
    st["M0_resolve_max_abs_diff"] = float(d0.max())
    # 7. products
    off = {gk: FIT[("M3", gk)]["off_arc"] for gk in ("mslm", "p350")}
    tec = pd.DataFrame({"sv": np.array(svs)[r_all], "t": T0 + 30 * j_all, "arc": A["arc"][r_all, j_all],
                        "el": ELE[r_all, j_all], "az": AZI[r_all, j_all], "levelled": lev[r_all, j_all]})
    used = np.zeros(len(tec), bool)
    resv = np.full(len(tec), np.nan)
    iu = np.flatnonzero(use)[PB.row0]                       # problem rows -> tec rows
    used[iu] = FIT[("M3", "mslm")]["keep"]
    resv[iu] = FIT[("M3", "mslm")]["rv"]
    tec["used"] = used
    g_all = {"mslm": calib.geometry("mslm", rec, tec.el.to_numpy(), tec.az.to_numpy()),
             "p350": calib.geometry("pyt350", rec, tec.el.to_numpy(), lat_pyt=LAT[r_all, j_all], lon_pyt=LON[r_all, j_all])}
    for gk in ("mslm", "p350"):
        g = g_all[gk]
        o = off[gk].reindex(arc_all).to_numpy()
        tec[f"lat_ipp_{gk}"], tec[f"lon_ipp_{gk}"], tec[f"m_{gk}"] = g["lat"], g["lon"], g["m"]
        tec[f"stec_M3_{gk}"] = tec.levelled - o
        tec[f"vtec_M3_{gk}"] = tec[f"stec_M3_{gk}"] * g["m"]
    tec["b_sat"] = FIT[("M3", "mslm")]["b_sat"].reindex(tec.sv).to_numpy()
    tec["e_arc"] = FIT[("M3", "mslm")]["e_arc"].reindex(arc_all).to_numpy()
    tec["stec_M0"] = tec.levelled - B0.reindex(arc_all).to_numpy()
    tec["vtec_M0"] = tec.stec_M0 * tec.m_p350
    tec["res_vert"] = resv
    # VEq (5 min)
    # (the zenith evaluator reads the CURRENT geometry's shell radius -> set the geometry before every veq call)
    vq = pd.DataFrame({"t": T0 + TT5})
    for gk in ("p350", "mslm"):
        PB.set_geometry(geos[gk])
        v, s = PB.veq(FIT[("M3", gk)], TT5)
        vq[f"veq_M3_{gk}"], vq[f"sd_M3_{gk}"] = v, s
    for s_ in ("G", "R"):
        vq[f"veq_M3{s_}_mslm"] = PB.veq(FIT[("M3" + s_, "mslm")], TT5)[0] if ("M3" + s_, "mslm") in FIT else np.nan
    vq["veq_M0_mslm"] = PB.veq(FIT[("M0", "mslm")], TT5)[0]
    vq["veq_M0_pyt"] = V0.reindex(vq.t.to_numpy()).to_numpy()            # PyTECGg batch value at the epoch (step)
    # GPS-alone - GLONASS-alone (both geometries), on the 5-min grid inside the data span
    span = (TT5 >= PB.TS.min()) & (TT5 <= PB.TS.max())
    both = span.copy()                     # 5-min epochs with data of BOTH systems within +-30 min (v1.1)
    for s_ in ("G", "R"):
        ts_ = PB.TS[PB.SYS == s_]
        st[f"n_epochs_fit_{s_}"] = int(len(ts_))
        have = np.zeros(len(TT5), bool)
        if len(ts_):
            have[np.unique(np.clip((ts_ // 300).astype(int), 0, len(TT5) - 1))] = True
        both &= pd.Series(have).rolling(13, center=True, min_periods=1).max().to_numpy() > 0
    st["GmR_overlap_h"] = float(both.sum() * 300 / 3600)
    for gk in ("mslm", "p350"):
        PB.set_geometry(geos[gk])
        if ("M3G", gk) in FIT and ("M3R", gk) in FIT:
            dd = (PB.veq(FIT[("M3G", gk)], TT5)[0] - PB.veq(FIT[("M3R", gk)], TT5)[0])[both]
            if len(dd):
                st[f"GmR_veq_mean_{gk}"], st[f"GmR_veq_rms_{gk}"] = float(np.mean(dd)), float(np.sqrt(np.mean(dd ** 2)))
        r3 = FIT[("M3", gk)]
        st[f"sig_v_G_{gk}"], st[f"sig_v_R_{gk}"] = r3["sig_out"].get("G", np.nan), r3["sig_out"].get("R", np.nan)
        st[f"F_{gk}"] = r3["F_out"]
        st[f"sigma_b_median_{gk}"] = float(r3["sb_sat"].median())
        v = vq.loc[span, f"veq_M3_{gk}"]
        st[f"veq_M3_mean_{gk}"], st[f"veq_M3_min_{gk}"], st[f"veq_M3_max_{gk}"] = float(v.mean()), float(v.min()), float(v.max())
    v0 = V0.dropna()
    st["veq_M0_mean_pyt"], st["veq_M0_min_pyt"], st["veq_M0_max_pyt"] = float(v0.mean()), float(v0.min()), float(v0.max())
    # satellite biases
    b0m = (pd.DataFrame({"sv": [a.split("_")[0] for a in PB.ARCS], "b": B0.reindex(PB.ARCS).to_numpy(),
                         "n": np.bincount(PB.AI, minlength=PB.nA)}).dropna())
    b0m = pd.Series({s: float(np.average(g.b, weights=g.n)) for s, g in b0m.groupby("sv")})
    bias = pd.DataFrame({"sv": PB.SATS, "group": day_chain.group_of(PB.SATS),
                         "arcs": pd.Series(PB.arc_sv).value_counts().reindex(PB.SATS).to_numpy(),
                         "n_epochs": np.bincount(PB.SI, minlength=PB.nS)})
    for gk in ("mslm", "p350"):
        bias[f"b_M3_{gk}"] = FIT[("M3", gk)]["b_sat"].reindex(PB.SATS).to_numpy()
        bias[f"sd_b_M3_{gk}"] = FIT[("M3", gk)]["sb_sat"].reindex(PB.SATS).to_numpy()
    bias["b_M0"] = b0m.reindex(PB.SATS).to_numpy()
    bias["b_M0_mslm"] = PB.sat_mean(FIT[("M0", "mslm")]).reindex(PB.SATS).to_numpy()
    dl = (bias.b_M3_p350 - bias.b_M0).dropna()
    st["mean_b_M3_minus_M0_p350"] = float(dl.mean()) if len(dl) else np.nan
    # arcs
    AB["t_start"], AB["t_end"] = T0 + 30 * AB.j0, T0 + 30 * AB.j1
    AB["e_a_M3_mslm"] = FIT[("M3", "mslm")]["e_arc"].reindex(AB.arc).to_numpy()
    AB["offset_M3_mslm"] = off["mslm"].reindex(AB.arc).to_numpy()
    AB["offset_M3_p350"] = off["p350"].reindex(AB.arc).to_numpy()
    AB["offset_M0"] = B0.reindex(AB.arc).to_numpy()
    st["n_epochs_fit"], st["n_arcs_fit"], st["n_sats_fit"] = PB.NR, PB.nA, PB.nS
    st["sTEC_M3_mslm_neg_pct"] = 100 * float((tec.loc[use, "stec_M3_mslm"] < 0).mean()) if use.any() else np.nan
    # 8. write
    fo = C.files(doy)
    tec.to_csv(fo["tec"], index=False, float_format="%.4f",          # gzip level 1: same content, ~3x faster
               compression={"method": "gzip", "compresslevel": 1})
    vq.to_csv(fo["veq"], index=False, float_format="%.4f")
    bias.to_csv(fo["bias"], index=False, float_format="%.4f")
    AB.drop(columns=["row"]).to_csv(fo["arcs"], index=False, float_format="%.4f")
    T["write_s"] = time.time() - t1
    T["total_s"] = time.time() - t0
    st.update({k: round(v, 2) for k, v in T.items()})
    st["status"] = "ok"
    day = None
    if keep:
        day = dict(PB=PB, FIT=FIT, geos=geos, B0=B0, V0=V0, AB=AB, tec=tec, vq=vq, bias=bias, det=det, T0=T0, rec=rec)
    return st, day


# ------------------------------------------------------------------ the loop
def status_table(C):
    return pd.read_csv(C.status_file) if C.status_file.exists() else pd.DataFrame(columns=["doy", "status"])


def _save_status(C, row):
    S = status_table(C)
    S = S[S.doy != row["doy"]] if len(S) else S
    S = pd.concat([S, pd.DataFrame([row])], ignore_index=True) if len(S) else pd.DataFrame([row])
    S.sort_values("doy").to_csv(C.status_file, index=False, float_format="%.5g")


def run_days(days, C, force=False, keep=(), say=print):
    """runs the days in order; skips days already 'ok' whose four files exist (unless force). Returns (status rows of
    this call, dict of kept days)."""
    S = status_table(C)
    sig_ = C.signature()
    done = set(S.doy[(S.status == "ok") & (S.signature == sig_)]) if len(S) and "signature" in S else set()
    rows, kept = [], {}
    for i, doy in enumerate(days, 1):
        if doy in done and not force and doy not in keep and all(p.exists() for p in C.files(doy).values()):
            r = S[S.doy == doy].iloc[0].to_dict()
            r["skipped"] = True
            rows.append(r)
            say(f"  [{i}/{len(days)}] DOY {doy:03d}: already ok - skipped (force=True re-runs it)")
            continue
        t0 = time.time()
        try:
            r, day = run_day(doy, C, keep=doy in keep)
            if day is not None:
                kept[doy] = day
        except Exception as e:                                         # noqa: BLE001
            r = {"doy": doy, "status": "error", "message": f"{type(e).__name__}: {e}"[:300],
                 "traceback": traceback.format_exc(limit=3)[-600:], "total_s": round(time.time() - t0, 2)}
        r["skipped"] = False
        _save_status(C, {k: v for k, v in r.items() if k != "skipped"})
        rows.append(r)
        msg = (f"{r.get('n_valid_arcs', '')} arcs, {r.get('pct_levelled', np.nan):.2f} % levelled, VEq M3 MSLM mean "
               f"{r.get('veq_M3_mean_mslm', np.nan):.2f} TECU" if r["status"] == "ok" else r.get("message", ""))
        say(f"  [{i}/{len(days)}] DOY {doy:03d}: {r['status']} ({r.get('total_s', np.nan):.1f} s) {msg}")
    return pd.DataFrame(rows), kept
