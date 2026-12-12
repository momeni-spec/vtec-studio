"""Corrupt arcs before the bias model M4 (v0.22.4, user's decision 12 Dec 2026: "remove it").

Found on WTZZ 2024 DOY 109: one GLONASS arc (R19) carried a jump of about -176,800 TECU (tens of km - a broken
observation, not ionosphere). M3 hid it in R19's free daily bias (its VEq looked normal); M4 holds R19's bias near its
31-day reference, so the error went into the VEq surface: fit residual 911-1230 TECU (normal 0.3), VEq +-1000 TECU all
day, E4 of that day unusable. Removing that one arc costs ~1-2 % of the day's data and gives the day back.

Rules (only CLEAR cases are removed; M3, the daily processing and the original cells are not changed):
  1. arc rule      an arc whose median levelled slant TEC is beyond +-LEVEL_MAX TECU is physically impossible
                   (slant TEC + satellite and receiver bias stay far below it) -> removed;
  2. bias rule     a satellite-day whose M3 bias is off its own 31-day median by more than BIAS_ABS TECU AND more
                   than BIAS_Z robust sd (floor RSD_FLOOR) is corrupt. Inside it, the arcs whose median levelled
                   value stands out from the satellite's other arcs of that day by more than BIAS_ABS are removed;
                   if no single arc stands out, the satellite is left out of M4 for that day;
  3. borderline    a bias off by BORDER_ABS ... BIAS_ABS TECU is only reported (never removed).
Everything is written to outputs/P3_02/m4/corrupt_arcs_<year>.csv and the run log. M4 and E4 of a changed day are
recomputed (their day files are removed so the cells redo exactly those days).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

LEVEL_MAX = 1500.0      # TECU: |median levelled slant TEC| of an arc above this is impossible
BIAS_ABS = 50.0         # TECU: M3 bias off its 31-day median by more than this ...
BIAS_Z = 10.0           # ... and by more than this many robust sd -> corrupt satellite-day
BORDER_ABS = 10.0       # TECU: 10-50 off -> reported only
RSD_FLOOR = 0.2
HALF = 15
FILE = "corrupt_arcs_{y}.csv"
APPLIED = "corrupt_arcs_applied_{y}.json"


def _bias_table(days_dir: Path, year: int, doys) -> pd.DataFrame:
    rows = []
    for d in doys:
        f = days_dir / f"bias_{year}{d:03d}.csv"
        if f.exists():
            try:
                q = pd.read_csv(f, usecols=lambda c: c in ("sv", "b_M3_mslm"))
                rows.append(q.assign(doy=int(d)))
            except (OSError, ValueError):
                pass
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["sv", "b_M3_mslm", "doy"])


def _arc_levels(days_dir: Path, year: int, doy: int) -> pd.DataFrame:
    """Median levelled slant TEC per arc of a day (sv, arc_id, n, level)."""
    f = days_dir / f"tec_{year}{doy:03d}.csv.gz"
    try:
        T = pd.read_csv(f, usecols=lambda c: c in ("sv", "arc", "levelled"))
    except (OSError, ValueError):
        return pd.DataFrame(columns=["sv", "arc_id", "n", "level"])
    T = T.dropna(subset=["levelled"])
    T["arc_id"] = T.sv + "_" + T.arc.astype(int).map("{:04d}".format)
    return T.groupby(["sv", "arc_id"]).levelled.agg(n="size", level="median").reset_index()


def find(days_dir, year: int, doys) -> pd.DataFrame:
    """One row per finding: doy, sv, arc_id ('' = whole satellite), action (remove | report), rule, detail."""
    days_dir = Path(days_dir)
    doys = sorted(int(d) for d in doys)
    out = []
    B = _bias_table(days_dir, year, doys)
    for d in doys:
        L = _arc_levels(days_dir, year, d)
        bad = L[L.level.abs() > LEVEL_MAX]
        for r in bad.itertuples():
            out.append({"doy": d, "sv": r.sv, "arc_id": r.arc_id, "action": "remove", "rule": "arc",
                        "detail": f"median levelled slant TEC {r.level:.0f} TECU over {int(r.n)} epochs "
                                  f"(physically impossible beyond +-{LEVEL_MAX:g})"})
        if not len(B):
            continue
        today = B[B.doy == d]
        win = B[(B.doy >= d - HALF) & (B.doy <= d + HALF) & (B.doy != d)]
        for r in today.itertuples():
            v = win[win.sv == r.sv].b_M3_mslm.dropna().to_numpy(float)
            if len(v) < 5 or not np.isfinite(r.b_M3_mslm):
                continue
            med = float(np.median(v))
            rsd = max(RSD_FLOOR, 1.4826 * float(np.median(np.abs(v - med))))
            dev = float(r.b_M3_mslm) - med
            z = abs(dev) / rsd
            if abs(dev) > BIAS_ABS and z > BIAS_Z:
                done = {x["arc_id"] for x in out if x["doy"] == d and x["sv"] == r.sv}
                arcs = L[(L.sv == r.sv) & ~L.arc_id.isin(done)]       # what the arc rule left
                if len(arcs) >= 3:                                     # one arc against the median of the others
                    lv = arcs.level.to_numpy(float)
                    others = np.array([np.median(np.delete(lv, k)) for k in range(len(lv))])
                    stand = arcs[np.abs(lv - others) > BIAS_ABS]
                else:                                                  # 1-2 arcs: which one is wrong cannot be told
                    stand = arcs.iloc[0:0]
                txt = f"M3 bias {r.b_M3_mslm:+.1f} TECU vs its 31-day median {med:+.1f} (off {dev:+.1f}, {z:.0f} robust sd)"
                if len(stand):
                    for a in stand.itertuples():
                        if a.arc_id not in done:
                            out.append({"doy": d, "sv": r.sv, "arc_id": a.arc_id, "action": "remove", "rule": "bias",
                                        "detail": txt + f"; this arc stands out (median {a.level:.0f} TECU)"})
                elif not done:
                    out.append({"doy": d, "sv": r.sv, "arc_id": "", "action": "remove", "rule": "bias",
                                "detail": txt + "; no single arc stands out: the satellite is left out of M4 that day"})
            elif abs(dev) > BORDER_ABS and z > BIAS_Z:
                out.append({"doy": d, "sv": r.sv, "arc_id": "", "action": "report", "rule": "borderline",
                            "detail": f"M3 bias off its 31-day median by {dev:+.1f} TECU ({z:.0f} robust sd) - "
                                      "reported only (not removed)"})
    return pd.DataFrame(out, columns=["doy", "sv", "arc_id", "action", "rule", "detail"])


def removal_map(F: pd.DataFrame) -> dict:
    """{doy: {'arcs': [...], 'sats': [...]}} of the removals."""
    m: dict = {}
    for r in F[F.action == "remove"].itertuples():
        e = m.setdefault(int(r.doy), {"arcs": [], "sats": []})
        (e["arcs"] if r.arc_id else e["sats"]).append(r.arc_id or r.sv)
    return m


def prepare(root: Path, year: int, doys, enabled: bool, log=print, site: str = "") -> tuple[Path | None, list[int]]:
    """Before P3_02_C2: finds the corrupt arcs, writes the table, and removes the M4 / E4 day files of the days whose
    removals changed since the last run (so exactly those days are recomputed). Returns (file for the cell or None,
    changed days)."""
    root = Path(root)
    days_dir = root / "outputs" / "P3_01" / "days"
    m4d = root / "outputs" / "P3_02" / "m4"
    m4d.mkdir(parents=True, exist_ok=True)
    F = find(days_dir, year, doys)
    F.to_csv(m4d / FILE.format(y=year), index=False)
    new = removal_map(F) if enabled else {}
    fa = m4d / APPLIED.format(y=year)
    try:
        old = {int(k): v for k, v in json.loads(fa.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError):
        old = {}
    changed = sorted(d for d in set(new) | set(old) if new.get(d) != old.get(d))
    for d in changed:                    # M4 and E4 of these days are made again
        for f in (m4d / f"tec_m4_{year}{d:03d}.csv.gz", m4d / f"veq_m4_{year}{d:03d}.csv",
                  m4d / f"bias_m4_{year}{d:03d}.csv",
                  *(root / "outputs" / "FINAL" / "HIGHRATE").glob(f"*_{year}{d:03d}_veqE4.csv.gz")):
            try:
                f.unlink()
            except OSError:
                pass
    fa.write_text(json.dumps({str(k): v for k, v in new.items()}, indent=1), encoding="utf-8")
    rem, rep = F[F.action == "remove"], F[F.action == "report"]
    if not len(F):
        log("corrupt arcs: none found (checked: arcs beyond +-1500 TECU, satellite biases far off their 31-day median)")
    for r in rem.itertuples():
        log(("!! CORRUPT ARC " if enabled else "!! CORRUPT ARC (removal switched off - kept, day marked) ")
            + f"DOY {r.doy:03d} {r.arc_id or r.sv + ' (whole satellite)'}: {r.detail}"
            + (" -> removed from M4 / E4 of that day (M3 unchanged)" if enabled else ""))
    for r in rep.itertuples():
        log(f"   borderline DOY {r.doy:03d} {r.sv}: {r.detail}")
    if changed:
        log(f"M4 / E4 recomputed for DOY {', '.join(f'{d:03d}' for d in changed)} (their corrupt-arc removals changed)")
    if not enabled or not new:
        return None, changed
    rf = m4d / f"corrupt_arcs_removed_{year}.json"
    rf.write_text(json.dumps({str(k): v for k, v in new.items()}), encoding="utf-8")
    return rf, changed


# ----------------------------------------------------------------- inside the M4 cell (prelude, see steps/cells.py)
PRELUDE = r'''
def _vtec_day_problem(m4, days_dir, doy, year, rec, el_mask=10.0):
    """VTEC Studio v0.22.4: m4.day_problem without the corrupt arcs / satellites listed in VTEC_REJECT_ARCS
    (identical to m4.day_problem when the day has none)."""
    import json as _j, os as _o
    from pathlib import Path as _P
    import numpy as _np, pandas as _pd
    f = _o.environ.get("VTEC_REJECT_ARCS", "")
    rej = _j.loads(_P(f).read_text(encoding="utf-8")).get(str(int(doy))) if f and _P(f).exists() else None
    if not rej:
        return m4.day_problem(days_dir, doy, year, rec, el_mask)
    days_dir = _P(days_dir)
    tec = _pd.read_csv(days_dir / f"tec_{year}{doy:03d}.csv.gz", usecols=lambda c: c in m4.TEC_COLS)
    arcs = _pd.read_csv(days_dir / f"arcs_{year}{doy:03d}.csv", usecols=lambda c: c in ("arc", "sigma_a"))
    T0 = int(round((_pd.Timestamp(f"{year}-01-01") + _pd.Timedelta(days=doy - 1) - _pd.Timestamp("1980-01-06")).total_seconds()))
    tec["arc_id"] = tec.sv + "_" + tec.arc.astype(int).map("{:04d}".format)
    drop = tec.arc_id.isin(rej.get("arcs", [])).to_numpy() | tec.sv.isin(rej.get("sats", [])).to_numpy()
    use = (tec.el >= el_mask).to_numpy() & tec.levelled.notna().to_numpy() & ~drop
    q = tec[use]
    sig = _pd.Series(arcs.sigma_a.to_numpy(float), index=arcs.arc.astype(str).to_numpy())
    when = str((_pd.Timestamp(f"{year}-01-01") + _pd.Timedelta(days=doy - 1)).date())
    PB = m4.PriorProblem(q.sv.to_numpy(), q.t.to_numpy(), q.arc_id.to_numpy(), q.el.to_numpy(), q.az.to_numpy(),
                         q.levelled.to_numpy(), q.lat_ipp_p350.to_numpy(), q.lon_ipp_p350.to_numpy(), sig, T0, rec,
                         when, year)
    print(f"  VTEC Studio: DOY {doy:03d}: {int(drop.sum())} epoch rows of corrupt arcs left out of M4 "
          f"({', '.join(rej.get('arcs', []) + [s + ' (all)' for s in rej.get('sats', [])])})")
    return PB, tec, use, T0
'''
CALL = ('        PB, tec, use, T0 = m4.day_problem(DAYS_DIR, d, YEAR, REC, OPT["el_mask"])',
        '        PB, tec, use, T0 = _vtec_day_problem(m4, DAYS_DIR, d, YEAR, REC, OPT["el_mask"])')
