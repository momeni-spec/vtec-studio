"""M4 against bad data left in a day and receiver-bias steps (v0.22.11; COTE 2014, user's decision 13 Dec 2026:
"do NOT clip negative values; flag them, catch the causes").

COTE 2014 (GPS only, polar night) had 14 days with a 5-min VEq M4 below -5 TECU. Two causes:
  B1  prior conflict: the day's data disagree with the 31-day bias prior (bad data left in the day, e.g. DOY 199:
      G21 removed, G16 / G27 / G29 only 'borderline' +37 ... +42 TECU). prior_z_rms 1.7-11.7 (year median 0.78).
      The fit dumped the conflict into the spline edge: VEq normal until 20:30 UT, then -90.7 TECU at 23:55, while
      M0 (per arc) and the GIM stayed near 1 TECU - the data were fine, the fit was not;
  B2  too few satellites after the corrupt-arc removal (DOY 101: 6, DOY 110: 7 - a broken receiver day).
and a receiver change during the year (site log: NetR9, Nov 2014; receiver DCB +33 ns, day-to-day sd 15 ns), which a
31-day window that crosses the change mixes into the prior.

1. ITERATIVE M4 (switch m4_iterate of P3_02_C2): after the fit, if prior_z_rms (MSLM) > ITER_Z, the satellite with the
   largest |b_M4 - prior| / sd is left out of that day and the day is fitted again - at most ITER_N times, never below
   ITER_MIN_SATS satellites; a step that does not lower prior_z_rms is undone. Every step is logged and written to
   outputs/P3_02/m4/m4_iter_<year>.csv; m4_status gets m4_iter_on, m4_iter, m4_iter_dropped, prior_z_rms_first_mslm.
2. RECEIVER-BIAS STEPS (switch rx_step_detect, manual dates rx_step_dates): change points of the daily M3 common bias
   level (each satellite's M3 bias minus its median of the year, median over the satellites of the day). The M4
   31-day window and the corrupt-arc check do not cross a step. Written to outputs/P3_02/m4/rx_steps_<year>.csv.
3. WIDER REFERENCE WINDOW (v0.22.15, switch m4_ref_widen; KIR0 2024): a satellite gets a prior only from at least
   ref_min_n (10) UNFLAGGED days in DOY +-15. At an auroral GPS+GLONASS station in a disturbed season nearly every day
   is flagged by P3_01 (KIR0 Oct 2024: GPS-vs-GLONASS level offsets), so every satellite was left free and M4 was
   silently identical to M3 for 29 days (8 Oct - 7 Nov; DOY 304 / 309: VEq -10 / -8 TECU). Now a satellite without a
   prior in +-15 days gets it from +-30, then +-45 days - the same rule otherwise: only unflagged days of the same
   receiver segment (never across a receiver step), the same clipping and prior sd = max(floor, robust sd / sqrt(n)).
   Only the bias REFERENCE comes from more days; nothing of the day's data is removed or changed, M3 is untouched.
   Recorded per satellite (bias_m4 ref_half_*) and per day (m4_status n_prior_mslm, n_prior_wide_mslm,
   ref_half_max_mslm); a day where even +-45 days give too few satellites a prior is reported by the day-health table
   ("M4 = M3: no bias reference") and counted in the score (dayhealth.ref_lines).
Only the days whose result changes are computed again (their M4 / E4 day files are removed, as in arccheck.prepare):
days with prior_z_rms > ITER_Z not yet treated, days within the window of a step that appeared or disappeared, days
with satellites without a prior not yet treated with the wider window, and, with a switch off, the days it changed.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ITER_Z = 2.0             # prior_z_rms above this -> iterate (year median ~0.8; COTE 2014 conflicts 1.7-11.7)
ITER_N = 3
ITER_MIN_SATS = 10
HALF = 15                # the M4 window half-width (P3_02 Cell 2 OPT half_window)
WIDEN = (30, 45)         # v0.22.15: wider half-widths tried in turn for a satellite without a prior in +-HALF days

STEP_MIN_DAYS = 10       # each side of a step: at least this many days (= ref_min_n of M4)
STEP_WIN = 30            # days on each side for the size of a step
STEP_SHORT = 7           # days on each side for its sharpness
STEP_ABS = 5.0           # slant TECU (1 ns of receiver DCB = 2.85 TECU): smaller steps are not looked for
STEP_T = 6.0             # step / its standard error
STEP_SHARP = 0.6         # step over STEP_SHORT days / step over STEP_WIN days: a ramp (seasonal drift) is no step

FILE_STEPS = "rx_steps_{y}.csv"
FILE_APPLIED = "m4fix_applied_{y}.json"
FILE_ITER = "m4_iter_{y}.csv"


# ----------------------------------------------------------------- receiver-bias steps
def bias_table(days_dir: Path, year: int, doys) -> pd.DataFrame:
    rows = []
    for d in sorted(int(x) for x in doys):
        f = Path(days_dir) / f"bias_{year}{d:03d}.csv"
        if f.exists():
            try:
                rows.append(pd.read_csv(f, usecols=lambda c: c in ("sv", "b_M3_mslm")).assign(doy=d))
            except (OSError, ValueError):
                pass
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["sv", "b_M3_mslm", "doy"])


def common_level(B: pd.DataFrame) -> pd.Series:
    """Daily M3 common bias level (slant TECU): each satellite minus its median over the days, median per day."""
    B = B.dropna(subset=["b_M3_mslm"])
    if not len(B):
        return pd.Series(dtype=float)
    dev = B.b_M3_mslm - B.groupby("sv").b_M3_mslm.transform("median")
    return dev.groupby(B.doy).median().sort_index()


def detect_steps(L: pd.Series) -> pd.DataFrame:
    """Change points of a daily level series (index = doy). Binary segmentation; a step is accepted when it is large
    (STEP_ABS), significant (STEP_T) and sharp (STEP_SHARP); each segment keeps STEP_MIN_DAYS days.
    -> doy (first day after the step), step (TECU), t, sharpness."""
    L = pd.to_numeric(L, errors="coerce").dropna().sort_index()
    x, dd = L.to_numpy(float), L.index.to_numpy(int)
    out = []

    def seg(i0, i1):
        n = i1 - i0
        if n < 2 * STEP_MIN_DAYS:
            return
        xs = x[i0:i1]
        df = np.diff(xs)
        s = max(0.3, 1.4826 * float(np.median(np.abs(df - np.median(df)))) / np.sqrt(2))   # day-to-day noise
        best = None
        for k in range(STEP_MIN_DAYS, n - STEP_MIN_DAYS + 1):
            a, b = xs[max(0, k - STEP_WIN):k], xs[k:k + STEP_WIN]
            st = float(np.median(b) - np.median(a))
            t = abs(st) / (1.2533 * s * np.sqrt(1 / len(a) + 1 / len(b)))
            if best is None or t > best[0]:
                best = (t, k, st)
        t, k, st = best
        # the long windows give a plateau of equal t around a step: the step is where the SHORT windows jump most
        sh = {j: float(np.median(xs[j:j + STEP_SHORT]) - np.median(xs[max(0, j - STEP_SHORT):j]))
              for j in range(max(STEP_MIN_DAYS, k - STEP_WIN), min(n - STEP_MIN_DAYS, k + STEP_WIN) + 1)}
        k = max(sh, key=lambda j: sh[j] * np.sign(st))
        a, b = xs[max(0, k - STEP_WIN):k], xs[k:k + STEP_WIN]
        st = float(np.median(b) - np.median(a))
        t = abs(st) / (1.2533 * s * np.sqrt(1 / len(a) + 1 / len(b)))
        sharp = sh[k] / st if st else 0.0
        if t >= STEP_T and abs(st) >= STEP_ABS and sharp >= STEP_SHARP:
            out.append({"doy": int(dd[i0 + k]), "step": round(st, 2), "t": round(t, 1), "sharpness": round(sharp, 2),
                        "source": "detected"})
            seg(i0, i0 + k)
            seg(i0 + k, i1)

    seg(0, len(x))
    return pd.DataFrame(out, columns=["doy", "step", "t", "sharpness", "source"]).sort_values("doy").reset_index(drop=True)


_DATE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_YDOY = re.compile(r"^(\d{4})[-:/ ](\d{1,3})$")


def manual_steps(text: str, year: int) -> list[int]:
    """'2014-11-05, 2014-312, 300' -> day numbers of the year (dates of other years are ignored)."""
    out = []
    for tok in re.split(r"[,;\s]+", str(text or "")):
        tok = tok.strip()
        if not tok:
            continue
        m, m2 = _DATE.match(tok), _YDOY.match(tok)
        try:
            if m:
                dt = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                if dt.year == year:
                    out.append(dt.timetuple().tm_yday)
            elif m2:
                if int(m2.group(1)) == year:
                    out.append(int(m2.group(2)))
            elif tok.isdigit():
                out.append(int(tok))
        except ValueError:
            pass
    return sorted({d for d in out if 1 <= d <= 366})


def segment_of(d: int, steps) -> int:
    return int(sum(int(s) <= int(d) for s in steps))


def steps_for(root, year: int, doys, opts: dict) -> pd.DataFrame:
    """Receiver-bias steps of the year (detected and/or manual) from the P3_01 bias files."""
    rows = []
    if bool(opts.get("rx_step_detect", True)):
        B = bias_table(Path(root) / "outputs" / "P3_01" / "days", year, doys)
        rows.append(detect_steps(common_level(B)))
    man = manual_steps(opts.get("rx_step_dates", ""), year)
    if man:
        rows.append(pd.DataFrame({"doy": man, "step": np.nan, "t": np.nan, "sharpness": np.nan, "source": "manual"}))
    S = pd.concat([r for r in rows if len(r)], ignore_index=True) if any(len(r) for r in rows) else \
        pd.DataFrame(columns=["doy", "step", "t", "sharpness", "source"])
    if len(S):     # a manual date wins over a detected step within 3 days
        S = S.sort_values(["source"], key=lambda c: c.map({"manual": 0, "detected": 1})).reset_index(drop=True)
        keep = []
        for r in S.itertuples():
            if all(abs(r.doy - k.doy) > 3 for k in keep):
                keep.append(r)
        S = pd.DataFrame([k._asdict() for k in keep]).drop(columns="Index").sort_values("doy").reset_index(drop=True)
    return S


# ----------------------------------------------------------------- before the M4 cell
def options(ctx) -> dict:
    o = ctx.options("P3_02_C2")
    return {"m4_iterate": bool(o.get("m4_iterate", True)), "rx_step_detect": bool(o.get("rx_step_detect", True)),
            "rx_step_dates": str(o.get("rx_step_dates", "") or ""),
            "m4_ref_widen": bool(o.get("m4_ref_widen", True))}


def prepare(root, year: int, doys, opts: dict, log=print) -> dict:
    """Before P3_02_C2: receiver steps, and the M4 / E4 day files of the days whose result changes are removed (the
    cell then computes exactly these days). -> env for the cell."""
    root = Path(root)
    m4d = root / "outputs" / "P3_02" / "m4"
    m4d.mkdir(parents=True, exist_ok=True)
    S = steps_for(root, year, doys, opts)
    S.to_csv(m4d / FILE_STEPS.format(y=year), index=False)
    steps = [int(x) for x in S.doy] if len(S) else []
    fa = m4d / FILE_APPLIED.format(y=year)
    try:
        old = json.loads(fa.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    old_steps = [int(x) for x in old.get("steps", [])]
    moved = sorted(set(steps) ^ set(old_steps))
    reach = max((HALF,) + (WIDEN if opts.get("m4_ref_widen", True) else ()))
    redo = {int(d) for d in doys if any(abs(int(d) - s) <= reach for s in moved)}
    why = {}
    for d in redo:
        why[d] = "receiver step changed"
    try:
        M = pd.read_csv(m4d / f"m4_status_{year}.csv")
        M = M[M.status == "ok"] if "status" in M else M.iloc[0:0]
    except (OSError, ValueError):
        M = pd.DataFrame()
    if len(M):
        on_ = pd.to_numeric(M.get("m4_iter_on", pd.Series(np.nan, index=M.index)), errors="coerce")
        z = pd.to_numeric(M.get("prior_z_rms_mslm", pd.Series(np.nan, index=M.index)), errors="coerce")
        drp = M.get("m4_iter_dropped", pd.Series("", index=M.index)).fillna("").astype(str)
        if opts["m4_iterate"]:
            sel = M[(z > ITER_Z) & (on_ != 1)]
            for d in sel.doy.astype(int):
                why.setdefault(d, f"prior conflict (prior_z_rms {float(z[M.doy == d].iloc[0]):.1f}) - iterative M4")
        else:
            sel = M[drp.str.strip().str.len() > 0]
            for d in sel.doy.astype(int):
                why.setdefault(d, "iterative M4 switched off")
        # v0.22.15: satellites without a prior -> the wider window (once); switched off -> undo where it was used
        w_on = pd.to_numeric(M.get("ref_widen_on", pd.Series(np.nan, index=M.index)), errors="coerce")
        nfree = pd.to_numeric(M.get("n_free_mslm", pd.Series(np.nan, index=M.index)), errors="coerce")
        nwide = pd.to_numeric(M.get("n_prior_wide_mslm", pd.Series(np.nan, index=M.index)), errors="coerce")
        if opts.get("m4_ref_widen", True):
            for d, nf in zip(M.doy[(nfree > 0) & (w_on != 1)].astype(int), nfree[(nfree > 0) & (w_on != 1)]):
                why.setdefault(d, f"{int(nf)} satellite(s) without a bias prior - wider reference window")
        else:
            for d in M.doy[(w_on == 1) & (nwide > 0)].astype(int):
                why.setdefault(d, "wider reference window switched off")
    want = {int(d) for d in doys}
    why = {d: w for d, w in why.items() if d in want}
    for d in sorted(why):
        for f in (m4d / f"tec_m4_{year}{d:03d}.csv.gz", m4d / f"veq_m4_{year}{d:03d}.csv",
                  m4d / f"bias_m4_{year}{d:03d}.csv",
                  *(root / "outputs" / "FINAL" / "HIGHRATE").glob(f"*_{year}{d:03d}_veqE4.csv.gz")):
            try:
                f.unlink()
            except OSError:
                pass
    fa.write_text(json.dumps({"steps": steps, **opts}, indent=1), encoding="utf-8")
    if len(S):
        log("receiver-bias steps (M4 window and corrupt-arc check do not cross them): " + "; ".join(
            f"DOY {int(r.doy):03d} " + (f"{r.step:+.1f} TECU (t {r.t:.0f})" if r.source == "detected" else "(manual)")
            for r in S.itertuples()))
    else:
        log("receiver-bias steps: none" + (" found in the daily M3 common level" if opts["rx_step_detect"] else
                                           " (detection switched off, no manual date)"))
    log("iterative M4: " + (f"on (prior_z_rms > {ITER_Z:g}: the satellite most off its prior is left out, refit, at most "
                            f"{ITER_N} times)" if opts["m4_iterate"] else "off"))
    log("M4 bias reference: " + (f"a satellite with fewer than 10 unflagged days in DOY +-{HALF} takes them from "
                                 + " / ".join(f"+-{h}" for h in WIDEN) + " days (same receiver segment; logged per day)"
                                 if opts.get("m4_ref_widen", True) else
                                 f"only DOY +-{HALF} (wider window switched off: such satellites stay free)"))
    if why:
        log(f"M4 / E4 recomputed for {len(why)} day(s): " + "; ".join(
            f"DOY {d:03d} ({w})" for d, w in sorted(why.items())[:12]) + (" ..." if len(why) > 12 else ""))
    return {"VTEC_M4_STEPS": json.dumps(steps), "VTEC_M4_ITER": "1" if opts["m4_iterate"] else "0",
            "VTEC_M4_WIDEN": json.dumps(list(WIDEN) if opts.get("m4_ref_widen", True) else []),
            "VTEC_M4_ITER_Z": str(ITER_Z), "VTEC_M4_ITER_N": str(ITER_N), "VTEC_M4_ITER_MIN": str(ITER_MIN_SATS)}


# ----------------------------------------------------------------- inside the M4 cell (prelude, see steps/cells.py)
PRELUDE = r'''
import json as _vj, os as _vo
_VTEC_STEPS = [int(_x) for _x in _vj.loads(_vo.environ.get("VTEC_M4_STEPS", "[]") or "[]")]
_VTEC_WIDEN = [int(_x) for _x in _vj.loads(_vo.environ.get("VTEC_M4_WIDEN", "[]") or "[]")]


def _vtec_ref_days(ref_days, d):
    """VTEC Studio v0.22.11: the M4 31-day window does not cross a receiver-bias step."""
    if not _VTEC_STEPS or ref_days is None:
        return ref_days
    seg = sum(s <= int(d) for s in _VTEC_STEPS)
    return [x for x in ref_days if sum(s <= int(x) for s in _VTEC_STEPS) == seg]


def _vtec_ref_table(m4, BI, col, d, half, ref_days, clip=3.0, min_n=10, floor=0.2, include_self=True):
    """VTEC Studio v0.22.15 (KIR0 2024): m4.ref_table in DOY +-half; a satellite that gets no prior there (fewer than
    min_n unflagged days) takes it from the wider windows in VTEC_M4_WIDEN (+-30, then +-45 days) - the same days rule
    (unflagged, same receiver segment), clipping and prior sd. Column ref_half = the half-width its prior came from
    (NaN = still free)."""
    import numpy as _np
    days = _vtec_ref_days(ref_days, d)
    R = m4.ref_table(BI, col, d, half, days, clip, min_n, floor, include_self)
    R["ref_half"] = _np.where(_np.isfinite(R.ref.to_numpy(float)), float(half), _np.nan)
    for h in _VTEC_WIDEN:
        if h <= half:
            continue
        R2 = m4.ref_table(BI, col, d, h, days, clip, min_n, floor, include_self)
        have = R.ref.reindex(R2.index)
        need = [s for s in R2.index if not _np.isfinite(have.get(s, _np.nan)) and _np.isfinite(R2.ref.get(s, _np.nan))]
        for s in need:
            R.loc[s, list(R2.columns)] = R2.loc[s, list(R2.columns)].to_numpy()
            R.loc[s, "ref_half"] = float(h)
        # no early stop: a satellite of the day absent from the narrower window is only found in a wider one
    return R


def _vtec_ref_info(refs, sats, bias=None):
    """Per day (MSLM): satellites with a prior, those from a wider window, the widest half-width used; the bias table
    gets the half-width of each satellite's prior (ref_half_<geometry>)."""
    import numpy as _np
    info = {"ref_widen_on": int(bool(_VTEC_WIDEN))}
    for gk, R in (refs or {}).items():
        if not hasattr(R, "columns") or "ref" not in R.columns:
            continue
        hh = (R["ref_half"] if "ref_half" in R.columns else R.ref.where(R.ref.isna(), 15.0)).reindex(list(sats))
        if bias is not None and "sv" in bias:
            bias[f"ref_half_{gk}"] = hh.reindex(bias.sv).to_numpy(float)
        if gk == "mslm":
            h = hh.to_numpy(float)
            ok = _np.isfinite(h)
            info.update(n_prior_mslm=int(ok.sum()), n_prior_wide_mslm=int((h[ok] > 15).sum()),
                        ref_half_max_mslm=float(h[ok].max()) if ok.any() else float("nan"))
    return info


def _vtec_prior_z(bias, gk="mslm"):
    """(prior_z_rms, satellite most off its prior, its z) - the cell's own prior_z_rms definition."""
    import numpy as _np
    z = (bias[f"b_M4_{gk}"] - bias[f"b_ref_{gk}"]) / bias[f"sd_ref_{gk}"]
    ok = z.notna().to_numpy()
    if not ok.any():
        return float("nan"), None, float("nan")
    zz = z[ok]
    i = zz.abs().idxmax()
    return float(_np.sqrt(_np.mean(zz.to_numpy(float) ** 2))), str(bias.sv.loc[i]), float(zz.loc[i])


def _vtec_m4_fit(m4, calib, days_dir, d, year, rec, el_mask, refs, m4d=None, day_problem=None):
    """VTEC Studio v0.22.11: M4 of a day; while prior_z_rms > Z the satellite most off its prior is left out and the
    day is fitted again (at most N times, never below MIN satellites, a step that does not help is undone)."""
    import numpy as _np, pandas as _pd
    from pathlib import Path as _P
    on = _vo.environ.get("VTEC_M4_ITER", "1") == "1"
    zlim = float(_vo.environ.get("VTEC_M4_ITER_Z", "2"))
    nmax = int(_vo.environ.get("VTEC_M4_ITER_N", "3"))
    nmin = int(_vo.environ.get("VTEC_M4_ITER_MIN", "10"))
    dp = day_problem or (lambda drop: _vtec_day_problem(m4, days_dir, d, year, rec, el_mask, drop))

    def fit(drop):
        PB, tec, use, T0 = dp(drop)
        FIT, vq, bias = m4.fit_day(PB, {"mslm": PB.geometry("mslm"), "p350": PB.geometry("pyt350")}, refs,
                                   calib.CFG_M3)
        return PB, tec, use, T0, FIT, vq, bias

    cur = fit([])
    z0, worst, zw = _vtec_prior_z(cur[6])
    z, dropped, steps = z0, [], []
    while (on and len(steps) < nmax and _np.isfinite(z) and z > zlim and worst is not None
           and cur[0].nS - 1 >= nmin):
        try:
            new = fit(dropped + [worst])
        except Exception as e:                                  # noqa: BLE001 - keep the last good fit
            steps.append({"doy": int(d), "step": len(steps) + 1, "sv": worst, "z_sv": round(zw, 2),
                          "z_rms_before": round(z, 3), "z_rms_after": float("nan"), "kept": False,
                          "note": f"refit failed: {type(e).__name__}"})
            break
        zn, wn, zwn = _vtec_prior_z(new[6])
        ok = bool(_np.isfinite(zn) and zn < z)
        steps.append({"doy": int(d), "step": len(steps) + 1, "sv": worst, "z_sv": round(zw, 2),
                      "z_rms_before": round(z, 3), "z_rms_after": round(zn, 3), "kept": ok,
                      "note": "" if ok else "no improvement - undone"})
        print(f"  VTEC Studio: DOY {int(d):03d} iterative M4 step {len(steps)}: {worst} off its prior by {zw:+.1f} sd "
              f"left out -> prior_z_rms {z:.2f} -> {zn:.2f}" + ("" if ok else " (no improvement: undone)"))
        if not ok:
            break
        dropped.append(worst)
        cur, z, worst, zw = new, zn, wn, zwn
    if on and _np.isfinite(z) and z > zlim:
        print(f"  VTEC Studio: DOY {int(d):03d} prior conflict remains (prior_z_rms {z:.2f} > {zlim:g}"
              + (f" after leaving out {' '.join(dropped)}" if dropped else "") + ") - see the day-health table")
    if m4d is not None:
        f = _P(m4d) / f"m4_iter_{year}.csv"
        try:
            old = _pd.read_csv(f)
            old = old[old.doy != int(d)]
        except (OSError, ValueError):
            old = _pd.DataFrame()
        if steps or len(old):
            _pd.concat([old, _pd.DataFrame(steps)], ignore_index=True).sort_values(["doy", "step"]).to_csv(
                f, index=False)
    info = {"m4_iter_on": int(on), "prior_z_rms_first_mslm": z0}
    if any(hasattr(R, "columns") for R in (refs or {}).values()):      # v0.22.15: where the bias priors came from
        info.update(_vtec_ref_info(refs, cur[0].SATS, cur[6]))
    if on:
        info.update(m4_iter=len(dropped), m4_iter_dropped=" ".join(dropped))
    if _VTEC_STEPS:
        info["rx_segment"] = sum(s <= int(d) for s in _VTEC_STEPS)
    return (*cur, info)
'''

# the cell's lines (after arccheck.CALL replaced day_problem) -> the iterative fit
FIT_OLD = ('        PB, tec, use, T0 = _vtec_day_problem(m4, DAYS_DIR, d, YEAR, REC, OPT["el_mask"])\n'
           '        refs = refs_for(d)\n'
           '        geos = {"mslm": PB.geometry("mslm"), "p350": PB.geometry("pyt350")}\n'
           '        FIT, vq, bias = m4.fit_day(PB, geos, refs, calib.CFG_M3)\n')
FIT_NEW = ('        refs = refs_for(d)\n'
           '        PB, tec, use, T0, FIT, vq, bias, _vit = _vtec_m4_fit(m4, calib, DAYS_DIR, d, YEAR, REC, '
           'OPT["el_mask"], refs, M4D)\n')
STATUS_OLD = '        st["n_sats"], st["n_epochs_fit"] = PB.nS, PB.NR\n'
STATUS_NEW = '        st["n_sats"], st["n_epochs_fit"] = PB.nS, PB.NR\n        st.update(_vit)\n'
REF_OLD = 'm4.ref_table(BI, col, d, OPT["half_window"], REF_DAYS, '
REF_NEW = '_vtec_ref_table(m4, BI, col, d, OPT["half_window"], REF_DAYS, '


def adapt(code: str) -> str:
    """The M4 cell with the iterative fit, the step-bounded window and (v0.22.15) the wider reference window for
    satellites without a prior (every pattern must be found)."""
    for a, b in ((FIT_OLD, FIT_NEW), (STATUS_OLD, STATUS_NEW), (REF_OLD, REF_NEW)):
        if code.count(a) != 1:
            raise RuntimeError(f"M4 cell adaptation (v0.22.11) not possible - pattern not found once: {a.strip()[:60]}")
        code = code.replace(a, b)
    return code


def summary_lines(o) -> list[str]:
    """Lines for the run summary (runcheck): receiver steps, iterative M4, neighbouring cached days (v0.22.25)."""
    o = Path(o)
    out = []
    for f in sorted(o.glob("P3_02/m4/m4_context_*.json")):
        try:
            cx = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if cx.get("days"):
            out.append(f"M4 bias reference included {len(cx['days'])} neighbouring day(s) from the daily cache "
                       f"({_runs_txt(cx['days'])}; same settings, not flagged; reference only - no product of those "
                       "days is in this period)")
    try:
        S = pd.concat([pd.read_csv(f) for f in sorted(o.glob("P3_02/m4/rx_steps_*.csv"))])
        if len(S):
            out.append("receiver-bias steps (the M4 window does not cross them): " + "; ".join(
                f"DOY {int(r.doy):03d} " + (f"{r.step:+.1f} TECU" if r.source == "detected" else "(manual)")
                for r in S.itertuples()))
    except (ValueError, OSError):
        pass
    try:
        I = pd.concat([pd.read_csv(f) for f in sorted(o.glob("P3_02/m4/m4_iter_*.csv"))])
        K = I[I.kept.astype(str).str.lower() == "true"]
        if len(I):
            out.append(f"iterative M4 (prior conflict): {I.doy.nunique()} day(s) treated, {len(K)} satellite-day(s) "
                       "left out" + (" - " + "; ".join(f"DOY {int(d):03d} {' '.join(g.sv)}" for d, g in
                                                      list(K.groupby("doy"))[:8]) if len(K) else "")
                       + " (m4_iter_<year>.csv)")
    except (ValueError, OSError, AttributeError):
        pass
    return out


# ===================================================================== v0.22.25 (B1): neighbouring cached days
# A short period (HYDE 2026: one day) gave M4 no bias reference, although the daily cache of the same station, year and
# settings may already hold the days around it (an earlier run of a longer period). Those days are the station's own
# real M3 biases: they may enter the reference of M4 (never the products of the period). Rules:
#   - only days in the cache's batch_status with status ok AND the same batch signature as the period's days (same
#     program version, frozen choices and settings) and a bias file;
#   - within max(WIDEN) = 45 days of a chosen day, the chosen days themselves excluded;
#   - flagged neighbours are left out: the flag rules of P3_01 Cell 3 (yearqc.flag_days, with the period's levelled
#     threshold) applied to the period's days plus the neighbours together.
# A period that already holds every day of its window (a whole year) gets no neighbours: nothing changes there.
FILE_CONTEXT = "m4_context_{y}.json"
CONTEXT_PATCH = [
    ('REF_DAYS = sorted(set(OKD) - (set(FL.doy[FL.flagged].astype(int)) if OPT["ref_exclude_flagged"] else set()))\n',
     'REF_DAYS = sorted(set(OKD) - (set(FL.doy[FL.flagged].astype(int)) if OPT["ref_exclude_flagged"] else set()))\n'
     '_VCTX = [int(_x) for _x in json.loads(__import__("os").environ.get("VTEC_M4_CONTEXT", "[]") or "[]")]  '
     '# VTEC Studio v0.22.25: neighbouring cached days (reference only)\n'
     'REF_DAYS = sorted(set(REF_DAYS) | set(_VCTX))\n'),
    ('for d in OKD:\n    f = DAYS_DIR / f"bias_{YEAR}{d:03d}.csv"\n',
     'for d in sorted(set(OKD) | set(_VCTX)):\n    f = DAYS_DIR / f"bias_{YEAR}{d:03d}.csv"\n')]


def context_days(period, cache, year: int, doys) -> dict:
    """{'days': unflagged neighbours usable as M4 reference, 'flagged': flagged neighbours, 'other_settings': n}."""
    out = {"days": [], "flagged": [], "other_settings": 0}
    want = sorted({int(d) for d in doys})
    if not want:
        return out
    try:
        C = pd.read_csv(Path(cache) / "outputs" / "P3_01" / "batch_status.csv")
        P = pd.read_csv(Path(period) / "outputs" / "P3_01" / "batch_status.csv")
    except (OSError, ValueError):
        return out
    if "signature" not in C or "status" not in C:
        return out
    sigs = set(P.signature[(P.status == "ok") & P.doy.isin(want)].astype(str)) if "signature" in P else set()
    if not sigs:
        return out
    reach = max(WIDEN)
    near = {d for w in want for d in range(w - reach, w + reach + 1)} - set(want)
    days_dir = Path(cache) / "outputs" / "P3_01" / "days"
    N = C[C.doy.isin(near) & (C.status == "ok")].drop_duplicates("doy", keep="last")
    same = N.signature.astype(str).isin(sigs)
    out["other_settings"] = int((~same).sum())
    N = N[same & N.doy.map(lambda d: (days_dir / f"bias_{year}{int(d):03d}.csv").exists())]
    if not len(N):
        return out
    try:                                              # flags with the rules of P3_01 Cell 3, period + neighbours
        from . import legacy
        from .steps.p3_01_flags import FLAG_RULES
        yq, = legacy.load("yearqc")
        rules = dict(FLAG_RULES)
        try:
            fr = json.loads((Path(period) / "outputs" / "P3_01" / "flag_rule.json").read_text(encoding="utf-8"))
            if fr.get("adapted"):
                rules["levelled_min_pct"] = float(fr["threshold"])
        except (OSError, ValueError, KeyError):
            pass
        U = pd.concat([C[C.doy.isin(want) & (C.status == "ok")], N]).drop_duplicates("doy", keep="last")
        F = yq.flag_days(U, rules)
        fl = set(F.doy[F.qc_flags.astype(str).str.len() > 0].astype(int))
    except Exception:                                 # noqa: BLE001 - without flags no neighbour is trusted
        return out
    nd = sorted(int(d) for d in N.doy)
    out["days"] = [d for d in nd if d not in fl]
    out["flagged"] = [d for d in nd if d in fl]
    return out


def apply_context(root, cache, year: int, doys, on: bool, log=print) -> list[int]:
    """Before P3_02_C2: the neighbouring cached days (logged); when the set changed since the last run, the M4 / E4 day
    files of the chosen days are removed so that the cell computes them again. -> the days for VTEC_M4_CONTEXT."""
    root = Path(root)
    m4d = root / "outputs" / "P3_02" / "m4"
    m4d.mkdir(parents=True, exist_ok=True)
    cx = context_days(root, cache, year, doys) if on else {"days": [], "flagged": [], "other_settings": 0}
    f = m4d / FILE_CONTEXT.format(y=year)
    try:
        old = json.loads(f.read_text(encoding="utf-8")).get("days", [])
    except (OSError, ValueError):
        old = []
    if sorted(old) != cx["days"]:
        if old or cx["days"]:
            for d in doys:
                for p in (m4d / f"tec_m4_{year}{int(d):03d}.csv.gz", m4d / f"veq_m4_{year}{int(d):03d}.csv",
                          m4d / f"bias_m4_{year}{int(d):03d}.csv",
                          *(root / "outputs" / "FINAL" / "HIGHRATE").glob(f"*_{year}{int(d):03d}_veqE4.csv.gz")):
                    try:
                        p.unlink()
                    except OSError:
                        pass
    f.write_text(json.dumps(cx, indent=1), encoding="utf-8")
    if cx["days"]:
        log(f"M4 bias reference: {len(cx['days'])} neighbouring day(s) from the daily cache (same settings, not "
            f"flagged; reference only, no product): {_runs_txt(cx['days'])}"
            + (f"; {len(cx['flagged'])} flagged neighbour(s) left out" if cx["flagged"] else "")
            + (f"; {cx['other_settings']} cached day(s) with other settings not used" if cx["other_settings"] else ""))
    elif on:
        log("M4 bias reference: no neighbouring day in the daily cache"
            + (f" ({len(cx['flagged'])} flagged)" if cx["flagged"] else "")
            + (f" ({cx['other_settings']} with other settings)" if cx["other_settings"] else ""))
        for msg in other_caches(cache, year, doys):          # v0.22.26: a cache of other settings has them
            log(msg)
    return cx["days"]


def other_caches(cache, year: int, doys) -> list[str]:
    """v0.22.26 (POTS test: el_mask 20 period, the year run in the el_mask-10 cache): the other daily caches of the same
    station and year that hold ok days within +-45 days - named, so the user can choose the same settings."""
    cache = Path(cache)
    base = cache.name.split("__")[0]
    want = sorted({int(d) for d in doys})
    near = {d for w in want for d in range(w - max(WIDEN), w + max(WIDEN) + 1)} - set(want)
    out = []
    for c in sorted(cache.parent.glob(f"{base}*")):
        if c == cache or not (c / "outputs" / "P3_01" / "batch_status.csv").exists() or \
                not (c.name == base or c.name.startswith(base + "__")):
            continue
        try:
            S = pd.read_csv(c / "outputs" / "P3_01" / "batch_status.csv")
        except (OSError, ValueError):
            continue
        n = int(S[(S.status == "ok") & S.doy.isin(near)].doy.nunique())
        if n:
            tag = c.name[len(base) + 2:] if "__" in c.name else "the accepted settings (e.g. elevation mask 10)"
            out.append(f"  the daily cache {c.name} ({tag.replace('el', 'elevation mask ') if tag.startswith('el') else tag}) "
                       f"holds {n} day(s) around this period - choose the same processing parameters (4.4) to use them "
                       "as M4 reference without new processing")
    return out


def _runs_txt(days) -> str:
    days = sorted(int(d) for d in days)
    out, a = [], None
    for i, d in enumerate(days):
        if a is None:
            a = d
        if i == len(days) - 1 or days[i + 1] != d + 1:
            out.append(f"DOY {a:03d}" + (f"-{d:03d}" if d != a else ""))
            a = None
    return ", ".join(out)
