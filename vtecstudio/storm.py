"""Storm analysis from the delivered product (outputs/FINAL of a results folder), no smoothing added.

What is shown (all from the calibrated M4 MSLM product of the station):
  1. E4 every 30 s (storm-resolving VEq above the station) with the smooth VEq M4, the CODE GIM and the QUIET-DAY
     reference (median diurnal curve of the quietest days around the storm, by UT, 15-min bins, with its IQR).
  2. dVTEC = E4 - quiet reference, in TECU and in % of the reference: the storm effect (positive / negative phase).
  3. ROT / ROTI: ROT = d(sTEC)/dt between consecutive 30-s epochs of the same satellite arc (TECU/min, elevation >=
     el_min); ROTI = standard deviation of ROT in 5-min windows (>= 6 values), per satellite; the station series is the
     median and the 90th percentile over satellites. ROTI marks small-scale irregularities (any latitude).
  4. The raw (unsmoothed) VTEC of every satellite at its pierce point, coloured by IPP latitude.
  5. Keograms: VTEC and ROTI by IPP latitude (1 deg) and time (10 min).
  6. Pierce-point maps (polar view around the pole for |lat| >= 60 deg, otherwise a map around the station) at the times of the largest ROTI and of the largest
     positive / negative dVTEC.
Quiet days: no Kp / SYM-H in this version (user decision) - the quiet days are chosen automatically as the days within
+-search days of the storm (outside the storm window) with the lowest daily median ROTI, or given by the user.
Outputs: <results folder>/outputs/STORM/<YYYY-MM-DD>/ figures (PNG + PDF), storm_5min.csv, storm_30s.csv,
quiet_days.csv, summary.txt.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import json
import numpy as np
import pandas as pd

GPS0 = datetime(1980, 1, 6)
from .timescale import LEAP_NOW as LEAP, leap_gps, to_utc_seconds  # noqa: F401 (v0.22.8: per date)


@dataclass
class StormOptions:
    storm_date: date
    days_before: int = 1
    days_after: int = 2
    quiet_mode: str = "auto"                # auto | manual | iqd | median27 (v0.21.18)
    quiet_days: list = field(default_factory=list)     # DOYs, when manual
    n_quiet: int = 5
    search_days: int = 15
    el_min: float = 20.0                    # elevation mask for ROT / ROTI / keograms / maps
    formats: tuple = ("jpg",)
    dpi: int = 200


def utc(t_gps) -> pd.Series:
    return pd.Series(pd.to_datetime(GPS0) + pd.to_timedelta(to_utc_seconds(t_gps), unit="s"),
                     index=getattr(t_gps, "index", None))


def doy_of(d: date) -> int:
    return d.timetuple().tm_yday


def day_date(year: int, doy: int) -> date:
    return date(year, 1, 1) + timedelta(days=doy - 1)


# ===================================================================== reading the product
def product_days(folder: Path, site: str, year: int) -> list[int]:
    fin = Path(folder) / "outputs" / "FINAL"
    return sorted(int(p.name[len(site) + 5:len(site) + 8]) for p in fin.glob(f"{site}_{year}???_veq.csv"))


def kp_window(t0, t1, online: bool = True) -> pd.DataFrame | None:
    """v0.22.20: the 3-h Kp values (GFZ, cached) from the interval containing t0 to t1 (UTC):
    columns time_utc (start of the 3-h interval), kp, kp_text, g, status. None when Kp is not available."""
    from . import kpindex
    a, b = pd.Timestamp(t0), pd.Timestamp(t1)
    rows = []
    for y in range(a.year, b.year + 1):
        try:
            rows += kpindex.fetch_year(y, online)
        except Exception:
            continue
    rows = [(pd.Timestamp(t), float(v), st) for t, v, st in rows if v is not None and v == v
            and a - pd.Timedelta(hours=3) < pd.Timestamp(t) <= b]
    if not rows:
        return None
    return pd.DataFrame({"time_utc": [t.strftime("%Y-%m-%d %H:%M") for t, _, _ in rows], "kp": [v for _, v, _ in rows],
                         "kp_text": [kpindex.kp_text(v) for _, v, _ in rows],
                         "g": [kpindex.g_level(v) for _, v, _ in rows], "status": [st for _, _, st in rows]})


VRK_COLORS = {"vtec": "#0d47a1", "roti": "#d84315", "kp": "#6a1b9a"}


def vtec_roti_kp_figure(S: pd.DataFrame, K: pd.DataFrame | None, font: int = 16) -> dict:
    """v0.22.20 (user, 17 Dec 2026): interactive panel - VTEC (M4) and ROTI p90 on two LEFT y axes, each in its own
    colour, Kp of the same time span as bars on the RIGHT y axis; axis titles, tick numbers and legend in the colour
    of their curve; large fonts. Plotly figure dict (data + layout). The first interactive panel is kept unchanged."""
    c = VRK_COLORS
    col = lambda k, txt: f"<span style='color:{c[k]}'><b>{txt}</b></span>"      # legend text in the curve's colour
    data = []
    if K is not None and len(K):
        data.append({"type": "bar", "x": [pd.Timestamp(t).strftime("%Y-%m-%d %H:%M") for t in K.time_utc],
                     "y": K.kp.tolist(), "name": col("kp", "Kp (3 h, GFZ)"), "marker": {"color": c["kp"], "opacity": 0.35},
                     "offset": 0, "width": 3 * 3600 * 1000, "yaxis": "y",
                     "hovertemplate": "Kp %{y:.2f}<br>%{x} + 3 h<extra></extra>"})
    vt = "veq_M4" if "veq_M4" in S and S.veq_M4.notna().any() else "e4"
    if vt in S:
        data.append({"type": "scatter", "mode": "lines", "x": S.time_utc.tolist(), "y": S[vt].tolist(),
                     "name": col("vtec", "VTEC M4 (TECU)" if vt == "veq_M4" else "VTEC E4 (TECU)"), "yaxis": "y2",
                     "line": {"color": c["vtec"], "width": 2.6}})
    if "roti_p90" in S and S.roti_p90.notna().any():
        data.append({"type": "scatter", "mode": "lines", "x": S.time_utc.tolist(), "y": S.roti_p90.tolist(),
                     "name": col("roti", "ROTI p90 (TECU/min)"), "yaxis": "y3", "line": {"color": c["roti"], "width": 2.0}})
    t = {"size": font}
    ax = lambda col, title, **k: {"title": {"text": title, "font": {"size": font + 2, "color": col}},
                                  "tickfont": {"size": font, "color": col}, "linecolor": col, "linewidth": 2,
                                  "showline": True, "zeroline": False, **k}
    layout = {
        "height": 520, "margin": {"l": 70, "r": 80, "t": 20, "b": 60}, "bargap": 0, "hovermode": "x unified",
        "font": t, "legend": {"orientation": "h", "y": 1.08, "x": 0, "font": {"size": font}},
        "xaxis": {"title": {"text": "UTC", "font": {"size": font + 2}}, "tickfont": t, "domain": [0.08, 0.94],
                  "showgrid": True, "gridcolor": "#e5e7eb"},
        "yaxis": ax(c["kp"], "Kp", side="right", range=[0, 9], dtick=1, showgrid=False),
        "yaxis2": ax(c["vtec"], "VTEC (TECU)", side="left", overlaying="y", anchor="x", showgrid=True,
                     gridcolor="#e5e7eb", tickmode="auto", nticks=8, rangemode="tozero"),
        "yaxis3": ax(c["roti"], "ROTI (TECU/min)", side="left", overlaying="y", anchor="free", position=0.0,
                     showgrid=False, tickmode="auto", nticks=8, rangemode="tozero"),
        "shapes": [{"type": "line", "xref": "paper", "x0": 0.08, "x1": 0.94, "yref": "y", "y0": 4.667, "y1": 4.667,
                    "line": {"dash": "dash", "color": c["kp"], "width": 1.5}}] if K is not None and len(K) else [],
        "annotations": [{"xref": "paper", "x": 0.94, "yref": "y", "y": 4.667, "text": "G1 (Kp 5-)",
                         "showarrow": False, "xanchor": "right", "yanchor": "bottom",
                         "font": {"size": font - 2, "color": c["kp"]}}] if K is not None and len(K) else [],
    }
    return {"data": data, "layout": layout, "config": {"displaylogo": False}}


def daily_kp_sum(year: int) -> dict:
    """DOY -> sum of the eight 3-h Kp values of the day (GFZ; cached / online), {} when not available."""
    try:
        from . import kpindex
        kp = kpindex.fetch_year(year)
    except Exception:
        return {}
    s: dict = {}
    for t, v, _ in kp:
        if t.year == year and v is not None and v == v:
            d = t.timetuple().tm_yday
            s[d] = s.get(d, 0.0) + float(v)
    return {d: round(v, 2) for d, v in s.items()}


def has_e4(folder: Path, site: str, year: int, doy: int) -> bool:
    return (Path(folder) / "outputs" / "FINAL" / "HIGHRATE" / f"{site}_{year}{doy:03d}_veqE4.csv.gz").exists()


MEDIAN_DAYS = 27
QUIET_MODES = {"auto": "automatic (lowest Kp sum, then ROTI)", "iqd": "International Quiet Days (GFZ)",
               "median27": "27-day median before the storm", "manual": "my list"}


def coverage(folder: Path, site: str, opt: StormOptions) -> dict:
    """Which storm-window and quiet-search days the folder has (product and E4)."""
    y = opt.storm_date.year
    d0 = doy_of(opt.storm_date)
    win = list(range(d0 - opt.days_before, d0 + opt.days_after + 1))
    have = set(product_days(folder, site, y))
    e4 = {d for d in have if has_e4(folder, site, y, d)}
    if opt.quiet_mode == "median27":        # the 27 days (one solar rotation) before the storm window
        search = list(range(max(1, d0 - opt.days_before - MEDIAN_DAYS), d0 - opt.days_before))
    else:
        search = [d for d in range(d0 - opt.search_days - opt.days_before, d0 + opt.search_days + opt.days_after + 1)
                  if d not in win]
    unusable = health_bad(folder)                      # v0.22.4: day-health table (M4 / E4 not usable)
    cand = [d for d in search if d in e4 and d not in unusable]
    fl = flagged_days(folder, site, y, cand)
    inc = {d for d in cand if d not in fl and day_coverage(folder, site, y, d) < MIN_QUIET_COVERAGE}
    return {"window": win, "missing": [d for d in win if d not in have], "no_e4": [d for d in win if d in have and d not in e4],
            "quiet_candidates": [d for d in cand if d not in fl and d not in inc], "flagged_excluded": sorted(fl),
            "incomplete_excluded": sorted(inc)}


MIN_QUIET_COVERAGE = 0.9    # a quiet reference day needs VEq in at least 90 % of its 5-min epochs (a full day)


def day_coverage(folder: Path, site: str, year: int, doy: int) -> float:
    """Share of the day's 288 five-minute epochs SUPPORTED BY DATA (in_span = 1). v0.22.3: before, the share with a VEq
    value - always ~100 %, because the smooth daily fit is defined in a data gap too, so a day with hours missing
    could be chosen as a quiet reference day. Files without in_span: share with a VEq value (as before)."""
    f = Path(folder) / "outputs" / "FINAL" / f"{site}_{year}{doy:03d}_veq.csv"
    try:
        Q = pd.read_csv(f)
    except (OSError, ValueError):
        return 0.0
    if "in_span" in Q:
        return float((pd.to_numeric(Q.in_span, errors="coerce") == 1).sum()) / 288.0
    cols = [c for c in ("veq_M4_mslm",) if c in Q] or [c for c in Q if c.startswith("veq_")]
    if not cols:
        return 0.0
    return float(Q[cols].notna().any(axis=1).sum()) / 288.0


def read_day(folder: Path, site: str, year: int, doy: int, el_min: float):
    fin = Path(folder) / "outputs" / "FINAL"
    cols = ["t_gps", "sv", "arc", "el", "lat_ipp_mslm", "lon_ipp_mslm", "stec_M4_mslm", "vtec_M4_mslm", "used_M4"]
    V = pd.read_csv(fin / f"{site}_{year}{doy:03d}_vtec.csv.gz", usecols=lambda c: c in cols)
    # every LEVELLED epoch has a calibrated slant TEC (levelled carrier minus the arc offset), whether or not the M4 fit
    # kept it: the fit's outlier rule rejects precisely the steepest storm gradients, so ROT / ROTI / maps use all
    # levelled rows above the mask (used_M4 is kept as a column: 0 = rejected by the fit)
    V = V[V.el >= el_min].dropna(subset=["stec_M4_mslm"])
    Q = pd.read_csv(fin / f"{site}_{year}{doy:03d}_veq.csv")
    f4 = fin / "HIGHRATE" / f"{site}_{year}{doy:03d}_veqE4.csv.gz"
    E = pd.read_csv(f4) if f4.exists() else pd.DataFrame(columns=["t_gps", "veq_E4", "sdtot_E4", "n_sat"])
    return V, Q, E


# ===================================================================== ROT / ROTI
STEP_MIN = 2.0          # TECU/min: a single ROT value this large ...
STEP_RATIO = 4.0        # ... and this many times larger than both neighbours is a STEP (undetected slip / levelling
                        # jump), not ionospheric variability: real irregularities make ROT fluctuate on several epochs


def rot_series(V: pd.DataFrame) -> pd.DataFrame:
    """ROT of every satellite and epoch (TECU/min): (STEC_k - STEC_k-1) / (t_k - t_k-1) between CONSECUTIVE epochs
    (dt <= 31 s) of the SAME satellite and the SAME continuous arc - never across a slip or a gap, so every constant
    of the arc (receiver / satellite DCB, levelling offset, ambiguity) cancels. The first epoch of an arc has no ROT.
    step = single-epoch jump (undetected slip or outlier: |ROT| > STEP_MIN and > STEP_RATIO x both neighbours, or a
    +/- spike pair); such ROT values are not used in ROTI.
    Columns: t_gps, sv, arc, rot, step, el, lat, lon (pierce point, MSLM)."""
    cols = ["t_gps", "sv", "arc", "rot", "step", "el", "lat", "lon"]
    if V.empty:
        return pd.DataFrame(columns=cols)
    V = V.sort_values(["sv", "arc", "t_gps"])
    g = V.groupby(["sv", "arc"])
    dt = g.t_gps.diff()
    rot = np.where((dt > 0) & (dt <= 31), g.stec_M4_mslm.diff() / (dt / 60.0), np.nan)
    V = V.assign(rot=rot)
    a = V.rot.abs()
    g2 = V.groupby(["sv", "arc"]).rot
    prev, nxt = g2.shift(1).abs().fillna(0), g2.shift(-1).abs().fillna(0)
    V["step"] = (a > STEP_MIN) & (a > STEP_RATIO * np.maximum(prev, nxt))
    # a SPIKE (one bad epoch: an outlier phase value, or a slip that is undone at the next epoch) gives two large
    # ROT values of opposite sign and similar size, both much larger than the ROT before and after them
    n1 = g2.shift(-1)
    n2 = g2.shift(-2).abs().fillna(0)
    b = n1.abs()
    first = ((a > STEP_MIN) & (b > STEP_MIN) & (np.sign(V.rot) == -np.sign(n1)) & (b < 2 * a) & (a < 2 * b)
             & (a > STEP_RATIO * prev) & (b > STEP_RATIO * n2)).fillna(False)
    second = first.groupby([V.sv, V.arc]).shift(1, fill_value=False).astype(bool)
    V["step"] = V.step | first | second
    V = V.dropna(subset=["rot"])
    return V.rename(columns={"lat_ipp_mslm": "lat", "lon_ipp_mslm": "lon"})[cols].reset_index(drop=True)


def min_values(window_s: float) -> int:
    """ROT values needed in a window: 60 % of the 30-s epochs it can hold, at least 3 (5 min -> 6)."""
    return max(3, int(np.ceil(0.6 * window_s / 30.0)))


def roti_from_rot(S: pd.DataFrame, window_s: float = 300.0, sliding: bool = False) -> pd.DataFrame:
    """ROTI = sqrt(<ROT^2> - <ROT>^2) of one satellite over a window of window_s seconds (step-free ROT values;
    roti_raw with every ROT). Block windows (default): t5 = window start on a fixed grid (00:00, 00:05, ...).
    Sliding: one value every 30 s from the window that ENDS at that epoch, labelled by its start t5 (time
    resolution 30 s, values not independent). A window may hold ROT values of two arcs of the same satellite (each
    value is still within one arc). Columns: t5, sv, roti, roti_raw, n, n_steps, rot_max, el, lat, lon."""
    cols = ["t5", "sv", "roti", "roti_raw", "n", "n_steps", "rot_max", "el", "lat", "lon"]
    if S.empty:
        return pd.DataFrame(columns=cols)
    # ROTI with 1/N (population standard deviation), exactly Pi et al. (1997) and Nguyen et al. (2022) Eq. 3:
    # sqrt(<ROT^2> - <ROT>^2); pandas .std() would divide by N-1 (5 % higher with 10 values).
    S = S.assign(rot_ok=S.rot.where(~S.step), absrot=S.rot.abs())
    S = S.assign(rot_ok2=S.rot_ok ** 2, rot2=S.rot ** 2)
    need = min_values(window_s)
    if not sliding:
        S = S.assign(t5=(S.t_gps // window_s) * window_s)
        R = S.groupby(["t5", "sv"]).agg(m=("rot_ok", "mean"), m2=("rot_ok2", "mean"), mr=("rot", "mean"),
                                        mr2=("rot2", "mean"), n=("rot_ok", "count"),
                                        n_steps=("step", "sum"), rot_max=("absrot", "max"),
                                        el=("el", "mean"), lat=("lat", "mean"), lon=("lon", "mean"))
        R["roti"] = np.sqrt(np.clip(R.m2 - R.m ** 2, 0, None))
        R["roti_raw"] = np.sqrt(np.clip(R.mr2 - R.mr ** 2, 0, None))
        return R[R.n >= need].reset_index()[cols]
    out = []
    for sv, g in S.sort_values("t_gps").groupby("sv"):
        g = g.set_index(pd.to_datetime(g.t_gps, unit="s"))
        w = f"{int(window_s)}s"
        r = pd.DataFrame({"roti": g.rot_ok.rolling(w).std(ddof=0), "roti_raw": g.rot.rolling(w).std(ddof=0),
                          "n": g.rot_ok.rolling(w).count(), "n_steps": g.step.astype(float).rolling(w).sum(),
                          "rot_max": g.absrot.rolling(w).max(), "el": g.el.rolling(w).mean(),
                          "lat": g.lat.rolling(w).mean(), "lon": g.lon.rolling(w).mean()})
        r["t5"] = g.t_gps.values - window_s + 30.0
        r["sv"] = sv
        out.append(r[r.n >= need])
    R = pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=cols)
    return R[cols]


def rot_roti(V: pd.DataFrame, window_s: float = 300.0, sliding: bool = False) -> pd.DataFrame:
    """ROTI per satellite and window from the calibrated slant TEC (see rot_series, roti_from_rot). Default = the
    classical definition: 30-s ROT, 5-min block windows, >= 6 values."""
    return roti_from_rot(rot_series(V), window_s, sliding)


def flagged_days(folder: Path, site: str, year: int, doys) -> set:
    """Days flagged by P3_01 (qc_day column of the VEq files) - not used as quiet days."""
    out = set()
    for d in doys:
        f = Path(folder) / "outputs" / "FINAL" / f"{site}_{year}{d:03d}_veq.csv"
        try:
            q = pd.read_csv(f, usecols=["qc_day"]).qc_day
            if q.notna().any() and q.astype(str).str.strip().replace("nan", "").ne("").any():
                out.add(d)
        except (OSError, ValueError):
            pass
    return out


# ===================================================================== where the results go
OPTIONS_FILE = "storm_options.json"


def options_record(opt: StormOptions) -> dict:
    """The settings that change the storm RESULTS (figure formats and dpi left out)."""
    return {"storm_date": opt.storm_date.isoformat(), "days_before": int(opt.days_before),
            "days_after": int(opt.days_after), "quiet_mode": opt.quiet_mode,
            "quiet_days": sorted(int(d) for d in (opt.quiet_days or [])) if opt.quiet_mode == "manual" else [],
            "n_quiet": int(opt.n_quiet) if opt.quiet_mode in ("auto", "iqd") else None,
            "search_days": int(opt.search_days),
            "el_min": float(opt.el_min)}


def storm_dir(folder: Path, opt: StormOptions) -> tuple[Path, str]:
    """v0.21.18 (reminder M5): outputs/STORM/<date>; a second analysis of the same date with OTHER settings goes to
    <date>_2, <date>_3, ... instead of overwriting the first. The same settings again reuse their folder. A folder of an
    older version (no storm_options.json) is never overwritten. Returns (folder, message for the log)."""
    base = Path(folder) / "outputs" / "STORM" / opt.storm_date.isoformat()
    rec = options_record(opt)
    k = 1
    while True:
        p = base if k == 1 else base.with_name(f"{base.name}_{k}")
        if not p.exists() or not any(p.iterdir()):
            return p, (f"storm results go to a new folder {p.name} (the date has results with other settings in "
                       f"{base.name}{'' if k == 2 else ' ... ' + base.name + '_' + str(k - 1)})" if k > 1 else "")
        try:
            old = json.loads((p / OPTIONS_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = None
        if old == rec:
            return p, f"same settings as the earlier analysis in {p.name}: its results are replaced"
        k += 1


# ===================================================================== the analysis
def analyse(folder: Path, site: str, opt: StormOptions, out_dir: Path | None = None, say=print,
            station: tuple[float, float] | None = None) -> dict:
    folder = Path(folder)
    import os
    from . import provenance
    os.environ["VTEC_RESULTS_ROOT"] = str(folder.parent)
    provenance.reset()
    y = opt.storm_date.year
    cov = coverage(folder, site, opt)
    win = [d for d in cov["window"] if d not in cov["missing"]]
    if not win:
        raise RuntimeError("none of the storm-window days is in this results folder's product - "
                           + missing_reason(folder, site, opt, cov["missing"]))
    out, how = (Path(out_dir), "") if out_dir else storm_dir(folder, opt)
    out.mkdir(parents=True, exist_ok=True)
    (out / OPTIONS_FILE).write_text(json.dumps(options_record(opt), indent=1), encoding="utf-8")
    # every message also goes to <storm folder>/storm_log.txt, written line by line (kept if the analysis stops)
    _say, flog = say, out / "storm_log.txt"
    flog.write_text(f"{datetime.now():%Y-%m-%d %H:%M:%S}  storm analysis {site} {opt.storm_date} - results {folder}; "
                    f"window {opt.days_before} day(s) before, {opt.days_after} after; quiet "
                    f"{opt.quiet_mode} ({opt.quiet_days if opt.quiet_mode == 'manual' else opt.n_quiet if opt.quiet_mode != 'median27' else MEDIAN_DAYS}); elevation >= "
                    f"{opt.el_min:g} deg\n", encoding="utf-8")

    def say(m):
        with open(flog, "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%H:%M:%S}  {m}\n")
        _say(m)
    if how:
        say(how)
    say(f"storm window DOY {win[0]:03d}-{win[-1]:03d}" + (f"; days missing in the product: {cov['missing']} - "
                                                            + missing_reason(folder, site, opt, cov["missing"])
                                                            if cov["missing"] else ""))
    say(roti_settings_note(folder, opt))

    # ---- storm window
    Vs, Qs, Es, Rs, Ra = [], [], [], [], []
    for d in win:
        V, Q, E = read_day(folder, site, y, d, opt.el_min)
        Vs.append(V.assign(doy=d)); Qs.append(Q.assign(doy=d)); Es.append(E.assign(doy=d))
        Rs.append(rot_roti(V).assign(doy=d))
        Ra.append(rot_roti(V[V.used_M4 == 1]).assign(doy=d) if "used_M4" in V else Rs[-1])
        say(f"read DOY {d:03d}: {len(V)} satellite-epochs (el >= {opt.el_min:g}), E4 {'yes' if len(E) else 'no'}")
    V, Q, E, R = (pd.concat(x, ignore_index=True) for x in (Vs, Qs, Es, Rs))
    Q = mask_unsupported(Q, say)               # v0.22.3: the smooth models are not shown where no data supports them
    bad = {d: w for d, w in health_bad(folder).items() if d in win}
    for d, w in bad.items():                    # v0.22.4 (option a): marked, and their M4 / E4 not used here
        say(f"DOY {d:03d}: {w} - its M4 and E4 are NOT used in this storm analysis (M3 is shown)")
        if len(E):
            E = E[E.doy != d]
        for c in [c for c in Q if c.startswith(("veq_M4", "sd_M4", "sdtot_M4"))]:
            Q.loc[Q.doy == d, c] = np.nan

    # ---- quiet reference
    summ_quiet_rule = "given by the user"
    if opt.quiet_mode == "manual" and opt.quiet_days:
        quiet = [int(d) for d in opt.quiet_days if has_e4(folder, site, y, int(d))]
        qscore = pd.DataFrame({"doy": quiet, "roti_median": np.nan})
    else:
        rows = []
        for d in cov["quiet_candidates"]:
            Vq, _, _ = read_day(folder, site, y, d, opt.el_min)
            Rq = rot_roti(Vq)
            if len(Rq):
                rows.append({"doy": d, "roti_median": float(Rq.roti.median()), "e4_rms": np.nan})
        qscore = pd.DataFrame(rows, columns=["doy", "roti_median", "e4_rms"])
        kp = daily_kp_sum(y)                    # geomagnetic activity: the standard quiet-day criterion (GFZ Kp)
        if kp:
            qscore["kp_sum"] = qscore.doy.map(kp)
        quiet = None
        if opt.quiet_mode == "median27":        # every usable day of the 27 days before the window
            quiet = [int(d) for d in qscore.doy]
            summ_quiet_rule = (f"all usable days of the {MEDIAN_DAYS} days before the storm window (27-day median; "
                               "disturbed days are not removed)")
        elif opt.quiet_mode == "iqd":
            try:
                from . import kpindex
                rank = kpindex.iqd_doys(y, 5)
                qscore["iqd_rank"] = qscore.doy.map(rank)
                q_ = qscore[qscore.iqd_rank.notna()].assign(dist=lambda q: (q.doy - doy_of(opt.storm_date)).abs())
                if len(q_):
                    quiet = [int(d) for d in q_.sort_values(["iqd_rank", "dist"]).doy.head(opt.n_quiet)]
                    summ_quiet_rule = ("International Quiet Days Q1-Q5 of the month (GFZ, from Kp; quietest rank "
                                       "first, then the nearest to the storm)")
                else:
                    say("no International Quiet Day (Q1-Q5) among the usable days of the search range - the "
                        "automatic choice is used instead")
            except Exception as e:                       # noqa: BLE001
                say(f"International Quiet Days not available ({e}) - the automatic choice is used instead")
        if quiet is None:
            if kp and qscore.kp_sum.notna().sum() >= opt.n_quiet:
                qscore = qscore.sort_values(["kp_sum", "roti_median"])
                summ_quiet_rule = "lowest daily Kp sum (GFZ), then lowest median ROTI"
            else:
                qscore = qscore.sort_values("roti_median")
                summ_quiet_rule = "lowest daily median ROTI (no Kp available)"
            quiet = [int(d) for d in qscore.doy.head(opt.n_quiet)]
    qscore = qscore.assign(selected=qscore.doy.isin(quiet))
    qscore.to_csv(out / "quiet_days.csv", index=False)
    ref = None
    if quiet:
        QE = []
        for d in quiet:
            f4 = folder / "outputs" / "FINAL" / "HIGHRATE" / f"{site}_{y}{d:03d}_veqE4.csv.gz"
            e = pd.read_csv(f4, usecols=["t_gps", "veq_E4"])
            QE.append(e.assign(ut=(to_utc_seconds(e.t_gps) % 86400) // 900))
        QE = pd.concat(QE)
        ref = QE.groupby("ut").veq_E4.agg(q_med="median", q25=lambda s: s.quantile(.25), q75=lambda s: s.quantile(.75))
        say(f"quiet reference: {len(quiet)} days {quiet} (" + ("given" if opt.quiet_mode == "manual" else
                                                                f"{summ_quiet_rule} within the search range; "
                                                                f"P3_01-flagged days left out: {cov['flagged_excluded']}; "
                                                                f"incomplete days left out: {cov['incomplete_excluded']}")
            + ")")
    else:
        cv = coverage(folder, site, opt)                # v0.22.21: say WHY (VARS: every day was flagged)
        nfl, ninc = len(cv["flagged_excluded"]), len(cv["incomplete_excluded"])
        why = (f"all {nfl} candidate days within +-{opt.search_days} days are flagged by P3_01 (Cell 3) - see the "
               "flag reasons in the products run (P3_01_C3); a flag rule the station cannot meet flags every day"
               if nfl and not cv["quiet_candidates"] and nfl >= ninc else
               f"{ninc} candidate days have hours without data, {nfl} are flagged" if (nfl or ninc) else
               "no processed day with E4 within the search range - process more days around the storm")
        say(f"no quiet day available: dVTEC is not computed ({why}); you can give quiet days yourself "
            "(Quiet days: my list)")

    # ---- 30-s and 5-min series
    E = E.dropna(subset=["veq_E4"]).copy()
    E["time"] = utc(E.t_gps)
    E["ut"] = (to_utc_seconds(E.t_gps) % 86400) // 900
    if ref is not None:
        E = E.join(ref, on="ut")
        E["dvtec"] = E.veq_E4 - E.q_med
        E["dvtec_pct"] = 100 * E.dvtec / E.q_med.where(E.q_med > 1)
    Q = Q.copy()
    Q["time"] = utc(Q.t_gps)
    E["t5"] = (E.t_gps // 300) * 300
    S = E.groupby("t5").agg(e4=("veq_E4", "mean"), n_sat=("n_sat", "mean"),
                            **({"quiet": ("q_med", "mean"), "dvtec": ("dvtec", "mean"), "dvtec_pct": ("dvtec_pct", "mean")}
                               if ref is not None else {}))
    if len(R):
        S = S.join(R.groupby("t5").roti.agg(roti_med="median", roti_p90=lambda s: s.quantile(.9)), how="outer")
    mcols = model_columns(Q)
    S = S.join(Q.set_index("t_gps")[mcols + [c for c in ("gim",) if c in Q]].rename(columns={"veq_M4_mslm": "veq_M4"}),
               how="left")
    S.index.name = "t_gps"
    S = S.reset_index()
    S.insert(0, "time_utc", utc(S.t_gps).dt.strftime("%Y-%m-%d %H:%M"))
    S.to_csv(out / "storm_5min.csv", index=False, float_format="%.3f")
    E.drop(columns=["ut", "t5"], errors="ignore").to_csv(out / "storm_30s.csv.gz", index=False, float_format="%.3f")
    try:                                               # v0.22.20: Kp of the window for the VTEC / ROTI / Kp panel
        K = kp_window(S.time_utc.iloc[0], S.time_utc.iloc[-1]) if len(S) else None
        if K is not None and len(K):
            K.to_csv(out / "kp_3h.csv", index=False, float_format="%.3f")
            say(f"Kp of the window: {len(K)} 3-h values (max {K.kp.max():.2f}) -> kp_3h.csv")
        else:
            say("Kp of the window not available (offline and not stored) - the VTEC / ROTI / Kp panel shows no Kp")
    except Exception as e:                             # noqa: BLE001 - never stops the analysis
        say(f"Kp of the window not stored: {type(e).__name__}: {e}")

    # ---- key numbers
    summ = {"storm_date": opt.storm_date.isoformat(), "window_doys": win, "quiet_doys": quiet,
            "quiet_rule": summ_quiet_rule,
            "el_min": opt.el_min, "folder": str(folder),
            "station_lat": station[0] if station else None, "station_lon": station[1] if station else None}
    st = S.dropna(subset=["e4"])
    if len(st):
        k = st.e4.idxmax()
        summ.update(e4_max=float(st.e4.max()), e4_max_time=st.time_utc[k])
    if ref is not None and S.dvtec.notna().any():
        kp, kn = S.dvtec.idxmax(), S.dvtec.idxmin()
        summ.update(dvtec_max=float(S.dvtec[kp]), dvtec_max_time=S.time_utc[kp], dvtec_max_pct=float(S.dvtec_pct[kp]),
                    dvtec_min=float(S.dvtec[kn]), dvtec_min_time=S.time_utc[kn], dvtec_min_pct=float(S.dvtec_pct[kn]))
    if "roti_p90" in S and S.roti_p90.notna().any():
        kr = S.roti_p90.idxmax()
        summ.update(roti_p90_max=float(S.roti_p90[kr]), roti_max_time=S.time_utc[kr],
                    roti_quiet_median=float(qscore[qscore.selected].roti_median.median()) if len(qscore) else np.nan)
        top = R[R.t5 == S.t_gps[kr]].sort_values("roti", ascending=False).head(5)
        summ["roti_max_sats"] = ", ".join(f"{r.sv} {r.roti:.1f} (el {r.el:.0f})" for r in top.itertuples())
        summ["steps_removed"] = int(R.n_steps.sum())
        summ["rot_values"] = int(R.n.sum())
        raw = R.groupby("t5").roti_raw.quantile(.9)
        summ["roti_raw_p90_max"] = float(raw.max())
        Racc = pd.concat(Ra, ignore_index=True)
        if len(Racc):
            acc = Racc.groupby("t5").roti.quantile(.9)
            summ["roti_acc_p90_max"] = float(acc.max())
            summ["roti_acc_max_time"] = utc(pd.Series([acc.idxmax()])).dt.strftime("%Y-%m-%d %H:%M")[0]
        summ["n_sats_at_max"] = int((R.t5 == S.t_gps[kr]).sum())
        R.sort_values("roti", ascending=False).head(50).assign(time_utc=lambda d: utc(d.t5).dt.strftime(
            "%Y-%m-%d %H:%M")).to_csv(out / "roti_top50.csv", index=False, float_format="%.3f")
    if len(V):
        summ["rejected_pct"] = float(100 * (V.used_M4 != 1).mean())
    MC = compare_models(S)
    if len(MC):
        MC.to_csv(out / "model_comparison.csv", index=False, float_format="%.3f")
        summ["model_comparison"] = MC.to_dict("records")
    say("drawing the figures ...")
    figs = figures(V, R, E, Q, S, summ, opt, out, site)
    summ["figures"] = [p.name for p in figs]
    write_summary(summ, out / "summary.txt", site)
    summ["out_dir"] = str(out)
    say(f"saved in {out}: {len(figs)} figure files, storm_5min.csv, storm_30s.csv.gz, quiet_days.csv, summary.txt, "
        f"storm_log.txt")
    try:                                               # problems / errors + score (the period's product score in it)
        import json as _json
        from . import runcheck
        ps = None
        try:
            ps = int(_json.loads((folder / "last_summary.json").read_text(encoding="utf-8"))["score"])
        except (OSError, ValueError, KeyError):
            pass
        chk = runcheck.storm(flog.read_text(encoding="utf-8").splitlines(), ps, len(summ.get("quiet_doys") or []))
        summ["check"] = chk
        (out / "summary_check.json").write_text(_json.dumps(chk, indent=1, default=str), encoding="utf-8")
        box = runcheck.box_text(chk, f"{site} {opt.storm_date}")
        with open(flog, "a", encoding="utf-8") as fh:
            fh.write(box + "\n")
        for ln in box.splitlines():
            _say(ln)
    except Exception as e:                             # noqa: BLE001 - never spoil the analysis
        say(f"summary not made: {type(e).__name__}: {e}")
    return summ


def health_bad(folder: Path) -> dict:
    """{doy: reason} of the days whose M4 or E4 is not usable (FINAL/day_health.csv, written with the summary)."""
    try:
        H = pd.read_csv(Path(folder) / "outputs" / "FINAL" / "day_health.csv")
    except (OSError, ValueError):
        return {}
    out = {}
    for r in H.itertuples():
        w = [f"{m} not usable ({getattr(r, f'{m}_why')})" for m in ("M4", "E4")
             if hasattr(r, f"{m}_ok") and str(getattr(r, f"{m}_ok")) == "False"]
        if w:
            out[int(r.doy)] = "; ".join(w)
    return out


def mask_unsupported(Q: pd.DataFrame, say=print) -> pd.DataFrame:
    """v0.22.3: VEq of every model set to empty where in_span = 0 (5-min epochs not supported by data). The daily
    fit is smooth and defined over a data gap too; the products' time-series figures (FT1-FT4) and Extract already
    used only in_span = 1, the storm figures and model_comparison.csv did not. Each day with gaps is logged."""
    if "in_span" not in Q or not len(Q):
        return Q
    from . import gaps as _g
    Q = Q.copy()
    bad = pd.to_numeric(Q.in_span, errors="coerce").fillna(0) == 0
    cols = [c for c in Q if c.startswith("veq_") or c.startswith("sd_") or c.startswith("sdtot_")]
    if bad.any():
        for d, g in Q.groupby("doy"):
            gl = _g.span_gaps(g)
            if gl:
                say(f"DOY {int(d):03d}: {float((g.in_span == 1).sum()) * 5 / 60:.1f} h supported by data; no data "
                    f"{_g.fmt_gaps(gl)} - the smooth VEq models (M0/M3/M4) are left empty there (E4 is measured only "
                    "where satellites are)")
        Q.loc[bad, cols] = np.nan
    return Q


def last_recipe(folder: Path) -> dict:
    """The recipe of the period's last run (runs/<date_time>/recipe.json), {} if none."""
    try:
        fs = sorted(Path(folder).glob("runs/*/recipe.json"))
        return json.loads(fs[-1].read_text(encoding="utf-8")) if fs else {}
    except (OSError, ValueError):
        return {}


def roti_settings_note(folder: Path, opt: StormOptions) -> str:
    """v0.22.3: the storm ROTI is always 5-min blocks; the period's ROTI step (P3_03_R) may have used other settings -
    then the two ROTI series differ (the VTEC files are the same)."""
    mine = f"ROT / ROTI here: 5-min block windows, elevation >= {opt.el_min:g} deg"
    o = (last_recipe(folder).get("step_options") or {}).get("P3_03_R") or {}
    if not o:
        return mine + " (the period's ROTI step P3_03_R has no record to compare with)"
    w, sl, el = float(o.get("window_min", 5)), bool(o.get("sliding", False)), float(o.get("el_min", 20))
    same = abs(w - 5) < 1e-6 and not sl and abs(el - opt.el_min) < 1e-6
    theirs = f"{w:g}-min {'sliding' if sl else 'block'} windows, elevation >= {el:g} deg"
    return (mine + f"; the same as the period's ROTI step P3_03_R ({theirs}): the ROTI numbers agree" if same else
            mine + f"; NOTE: the period's ROTI step P3_03_R used {theirs} - its ROTI values (FR1-FR8, roti_*.csv) differ "
            "from these; the VTEC values are the same files")


def folder_period(folder: Path):
    """(year, first doy, last doy) from a period folder name <SITE>_<year>_DOY<a>-<b>[_name]; None if not such a name."""
    import re as _re
    m = _re.search(r"_(\d{4})_DOY(\d{3})-(\d{3})", Path(folder).name)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def same_year_folders(root: Path, site: str, year: int) -> list:
    """Period folders of this station and year that hold a final product."""
    try:
        return sorted(p for p in Path(root).glob(f"{site.upper()}_{year}_DOY*") if (p / "outputs" / "FINAL").is_dir())
    except OSError:
        return []


def folder_holds(folder: Path, opt: StormOptions) -> bool:
    """v0.22.27: does the folder's period (name) contain the storm date? Folders without a period name: True."""
    fp = folder_period(folder)
    if fp is None:
        return True
    return fp[0] == opt.storm_date.year and fp[1] <= doy_of(opt.storm_date) <= fp[2]


def missing_reason(folder: Path, site: str, opt: StormOptions, missing) -> str:
    """v0.22.3 (ONS1 2024: every storm said 'missing' and nothing more): why storm-window days have no product here,
    and what to do."""
    from . import runcheck
    folder = Path(folder)
    missing = sorted(int(d) for d in missing)
    if not missing:
        return ""
    y = opt.storm_date.year                          # v0.22.27 (MET3 2023): a folder of another year
    fy = folder_period(folder)
    if fy and fy[0] != y:
        return (f"this results folder ({folder.name}) holds {fy[0]}, the storm window is in {y}: choose a results "
                f"folder of {y} above" + (f" ({', '.join(f.name for f in same_year_folders(folder.parent, site, y))})"
                                          if same_year_folders(folder.parent, site, y) else
                                          f", or run 4 · VTEC products for {y} first"))
    import re as _re
    m = _re.search(r"_DOY(\d{3})-(\d{3})", folder.name)
    if m and any(d < int(m.group(1)) or d > int(m.group(2)) for d in missing):
        out = [d for d in missing if d < int(m.group(1)) or d > int(m.group(2))]
        return (f"DOY {runcheck._runs(out)} are outside this results folder's period (DOY {m.group(1)}-{m.group(2)}): "
                "press 'Prepare these days' and run 4 · VTEC products for them")
    res = {}
    try:
        js = json.loads((folder / "last_summary.json").read_text(encoding="utf-8"))
        for e in js.get("errors", []):
            res[str(e).split()[0]] = "error: " + str(e).split(":", 1)[-1]
    except (OSError, ValueError, KeyError):
        pass
    return (runcheck.missing_cause(folder / "outputs", res, missing) +
            ". Run 4 · VTEC products again for this period (finished days are kept), then come back here")


def write_summary(s: dict, path: Path, site: str) -> None:
    L = [f"{site} storm analysis, storm date {s['storm_date']} (product M4 MSLM; E4 every 30 s)",
         f"window: DOY {s['window_doys'][0]}-{s['window_doys'][-1]}; quiet reference days: {s['quiet_doys'] or 'none'}; "
         f"ROT/ROTI elevation >= {s['el_min']:g} deg"]
    if "e4_max" in s:
        L.append(f"largest 5-min E4: {s['e4_max']:.1f} TECU at {s['e4_max_time']} UTC")
    if "dvtec_max" in s:
        L.append(f"largest increase over the quiet reference: {s['dvtec_max']:+.1f} TECU ({s['dvtec_max_pct']:+.0f} %) "
                 f"at {s['dvtec_max_time']} UTC")
        L.append(f"largest decrease: {s['dvtec_min']:+.1f} TECU ({s['dvtec_min_pct']:+.0f} %) at {s['dvtec_min_time']} UTC")
    if "roti_p90_max" in s:
        L.append(f"largest ROTI (90th percentile over satellites, 5 min): {s['roti_p90_max']:.2f} TECU/min at "
                 f"{s['roti_max_time']} UTC (quiet days: median ROTI {s['roti_quiet_median']:.2f})")
        L.append(f"  satellites with the highest ROTI then: {s['roti_max_sats']}")
        if "n_sats_at_max" in s:
            L.append(f"  {s['n_sats_at_max']} satellites had a ROTI in that window: the 90th percentile is set by the "
                     f"{max(1, round(0.1 * s['n_sats_at_max']))} highest")
        L.append(f"  ROT values removed before ROTI (single-epoch steps and one-epoch spikes): {s['steps_removed']} of "
                 f"{s['rot_values']} (without removal the largest ROTI p90 would be {s['roti_raw_p90_max']:.2f}); "
                 "table roti_top50.csv")
        if "roti_acc_p90_max" in s:
            L.append(f"  with only the epochs accepted by the M4 fit: largest ROTI p90 {s['roti_acc_p90_max']:.2f} "
                     f"TECU/min at {s['roti_acc_max_time']} UTC")
    if "rejected_pct" in s:
        L.append(f"levelled satellite epochs (elevation >= {s['el_min']:g}) rejected as outliers by the M4 fit in the "
                 f"window: {s['rejected_pct']:.1f} % - they are used for ROT / ROTI / maps here, but not by VEq and E4")
    L.append(f"Quiet days: {s.get('quiet_rule', 'lowest median ROTI')} near the storm (P3_01-flagged days left out).")
    Path(path).write_text("\n".join(L) + "\n", encoding="utf-8")


# ===================================================================== figures
MODEL_NAMES = {"veq_M0": "M0 (PyTECGg baseline)", "veq_M3_mslm": "M3 MSLM", "veq_M3_p350": "M3 350 km",
               "veq_M4": "M4 MSLM", "veq_M4_p350": "M4 350 km", "e4": "E4 (30 s, 5-min mean)", "gim": "CODE GIM"}


def model_columns(Q: pd.DataFrame) -> list[str]:
    """The VEq columns of the product (every chosen model and geometry), M4 MSLM first."""
    order = ["veq_M4_mslm", "veq_M4_p350", "veq_M3_mslm", "veq_M3_p350", "veq_M0", "veq_M0_mslm", "veq_M0_p350"]
    return [c for c in order if c in Q] + [c for c in Q if c.startswith("veq_") and c not in order]


def compare_models(S: pd.DataFrame) -> pd.DataFrame:
    """Every model over the storm window: peak (value, time), mean, and against E4 (the storm-resolving reference:
    epoch-wise, no time smoothing) mean difference, RMS difference and correlation; and the RMS against the GIM."""
    cols = [c for c in S if c.startswith("veq_")] + [c for c in ("e4", "gim") if c in S]
    rows = []
    for c in cols:
        v = S[c]
        if not v.notna().any():
            continue
        k = v.idxmax()
        r = {"model": MODEL_NAMES.get(c, c), "column": c, "n_epochs": int(v.notna().sum()),
             "mean_tecu": float(v.mean()), "max_tecu": float(v.max()), "max_time_utc": S.time_utc[k]}
        for ref in ("e4", "gim"):
            if ref in S and c != ref:
                d = (v - S[ref]).dropna()
                if len(d) > 2:
                    r[f"mean_minus_{ref}"] = float(d.mean())
                    r[f"rms_minus_{ref}"] = float(np.sqrt((d ** 2).mean()))
                    if ref == "e4":
                        r["corr_with_e4"] = float(pd.concat([v, S[ref]], axis=1).dropna().corr().iloc[0, 1])
        rows.append(r)
    return pd.DataFrame(rows)


def figures(V, R, E, Q, S, summ, opt, out: Path, site: str) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    saved = []
    tag = opt.storm_date.strftime("%Y%m%d")
    t0 = pd.Timestamp(opt.storm_date)

    def save(fig, name):
        from . import figio
        saved.extend(figio.save(fig, out / name, opt.formats, opt.dpi))
        plt.close(fig)

    def timeaxis(ax):
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b\n%H UT"))
        ax.axvline(t0, color="0.4", lw=0.8, ls="--")
        ax.grid(alpha=0.3)

    St = S.assign(time=pd.to_datetime(S.time_utc))
    # ---- ST1 time series
    n = 4 if "dvtec" in S else 3
    fig, axs = plt.subplots(n, 1, figsize=(12, 2.4 * n + 0.6), sharex=True)
    ax = axs[0]
    if "q_med" in E:
        Eq = E.sort_values("time")
        qq = sorted(summ.get("quiet_doys", []))
        qd = (", ".join(f"{day_date(opt.storm_date.year, d):%d %b}" for d in qq) if len(qq) <= 8 else
              f"{len(qq)} days {day_date(opt.storm_date.year, qq[0]):%d %b}-{day_date(opt.storm_date.year, qq[-1]):%d %b}")
        ax.fill_between(Eq.time, Eq.q25, Eq.q75, color="0.8", lw=0, label="spread of the quiet days (25-75 %)")
        ax.plot(Eq.time, Eq.q_med, color="0.35", lw=1, label="quiet-day reference")
        ax.text(0.995, 0.03, f"quiet-day reference = median of the same UT on {qd} ({site}), repeated on each day",
                transform=ax.transAxes, ha="right", fontsize=7.5, color="0.3")
    ax.plot(E.time, E.veq_E4, color="#c62828", lw=0.6, label="E4 (30 s)")
    ax.plot(Q.time, Q.veq_M4_mslm, color="#1e5a8a", lw=1.3, label="VEq M4 (smooth)")
    if "gim" in Q:
        ax.plot(Q.time, Q.gim, color="#2e7d32", lw=1.0, ls="--", label="CODE GIM")
    ax.set_ylabel("VTEC (TECU)"); ax.legend(ncol=5, fontsize=8, loc="upper left"); timeaxis(ax)
    ax.set_title(f"{site}: storm of {opt.storm_date:%d %b %Y} - VTEC above the station", fontsize=11)
    k = 1
    if "dvtec" in S:
        ax = axs[k]; k += 1
        ax.fill_between(St.time, 0, St.dvtec, where=St.dvtec >= 0, color="#c62828", alpha=0.6, lw=0)
        ax.fill_between(St.time, 0, St.dvtec, where=St.dvtec < 0, color="#1e5a8a", alpha=0.6, lw=0)
        ax.set_ylabel("dVTEC (TECU)\nE4 - quiet"); timeaxis(ax)
        a2 = ax.twinx(); a2.plot(St.time, St.dvtec_pct, color="k", lw=0.6); a2.set_ylabel("%")
    ax = axs[k]; k += 1
    if "roti_med" in S:
        ax.plot(St.time, St.roti_p90, color="#c77700", lw=0.9, label="ROTI 90th percentile")
        ax.plot(St.time, St.roti_med, color="k", lw=0.9, label="ROTI median")
        ax.legend(fontsize=8, loc="upper left")
    ax.set_ylabel("ROTI (TECU/min)"); timeaxis(ax)
    ax = axs[k]
    ax.plot(St.time, St.n_sat, color="0.3", lw=0.8); ax.set_ylabel("satellites"); timeaxis(ax)
    ax.set_xlabel("UTC")
    save(fig, f"ST1_{site}_storm_timeseries_{tag}")

    # ---- ST2 raw VTEC of every satellite
    if len(V):
        fig, ax = plt.subplots(figsize=(12, 4.2))
        tv = utc(V.t_gps)
        sc = ax.scatter(tv, V.vtec_M4_mslm, c=V.lat_ipp_mslm, s=0.6, cmap="viridis", rasterized=True)
        if len(E):
            ax.plot(E.time, E.veq_E4, color="#c62828", lw=0.5, label="E4")
            ax.legend(fontsize=8, loc="upper left")
        cb = fig.colorbar(sc, ax=ax, pad=0.01); cb.set_label("IPP latitude (deg)")
        ax.set_ylabel("VTEC at the pierce point (TECU)"); timeaxis(ax); ax.set_xlabel("UTC")
        ax.set_title(f"Unsmoothed VTEC of every satellite (M4 MSLM, all levelled epochs, elevation >= {opt.el_min:g} deg)",
                     fontsize=11)
        save(fig, f"ST2_{site}_storm_satellites_{tag}")

    # ---- ST3 keograms
    if len(V):
        Vk = V.assign(tb=(V.t_gps // 600) * 600, lb=np.floor(V.lat_ipp_mslm))
        K = Vk.groupby(["lb", "tb"]).vtec_M4_mslm.median().unstack("tb")
        fig, axs = plt.subplots(2, 1, figsize=(12, 6.5), sharex=True)
        tt = utc(K.columns.values)
        im = axs[0].pcolormesh(tt, K.index.values, K.values, shading="nearest", cmap="turbo")
        fig.colorbar(im, ax=axs[0], pad=0.01).set_label("VTEC (TECU)")
        axs[0].set_ylabel("IPP latitude (deg)"); timeaxis(axs[0])
        axs[0].set_title("Keograms: VTEC and ROTI by pierce-point latitude (10 min, 1 deg)", fontsize=11)
        if len(R):
            Rk = R.assign(tb=(R.t5 // 600) * 600, lb=np.floor(R.lat))
            KR = Rk.groupby(["lb", "tb"]).roti.median().unstack("tb")
            im = axs[1].pcolormesh(utc(KR.columns.values), KR.index.values, KR.values, shading="nearest",
                                   cmap="magma_r", vmin=0, vmax=max(0.5, float(np.nanpercentile(KR.values, 98))))
            fig.colorbar(im, ax=axs[1], pad=0.01).set_label("ROTI (TECU/min)")
        axs[1].set_ylabel("IPP latitude (deg)"); timeaxis(axs[1]); axs[1].set_xlabel("UTC")
        save(fig, f"ST3_{site}_storm_keograms_{tag}")

    # ---- ST4 pierce-point maps at the key times
    keys = []
    for name, col, ok in (("largest ROTI", "roti_max_time", True),
                          ("largest increase", "dvtec_max_time", summ.get("dvtec_max", 0) > 1.0),
                          ("largest decrease", "dvtec_min_time", summ.get("dvtec_min", 0) < -1.0),
                          ("largest E4", "e4_max_time", True)):
        if ok and col in summ and summ[col] not in [k[1] for k in keys]:
            keys.append((name, summ[col]))
    st_lat, st_lon = summ.get("station_lat"), summ.get("station_lon")
    if len(V) and keys:
        Vt = V.assign(time=utc(V.t_gps))
        vmin, vmax = np.nanpercentile(V.vtec_M4_mslm, [2, 98])
        polar = st_lat is None or abs(float(st_lat)) >= 60.0      # high latitude: view around the pole
        fig, axs = plt.subplots(1, len(keys), figsize=(4.8 * len(keys), 4.8),
                                subplot_kw={"projection": "polar"} if polar else {}, gridspec_kw={"wspace": 0.45})
        axs = np.atleast_1d(axs)
        for ax, (name, ts) in zip(axs, keys):
            tc = pd.Timestamp(ts)
            W = Vt[(Vt.time >= tc - pd.Timedelta(minutes=10)) & (Vt.time <= tc + pd.Timedelta(minutes=10))]
            if polar:
                r = 90 - np.abs(W.lat_ipp_mslm)                 # colatitude from the pole of the station's hemisphere
                sc = ax.scatter(np.radians(W.lon_ipp_mslm), r, c=W.vtec_M4_mslm, s=3, cmap="turbo", vmin=vmin, vmax=vmax)
                ax.set_rlim(0, max(30, float(r.max()) + 2) if len(r) else 30)
                ax.set_theta_zero_location("N")
                ax.set_theta_direction(-1 if float(V.lat_ipp_mslm.median()) < 0 else 1)   # view from above the pole
                if st_lat is not None:
                    ax.plot(np.radians(st_lon), 90 - abs(st_lat), marker="*", color="k", ms=11, ls="none")
            else:                                               # mid / low latitude: map around the station
                sc = ax.scatter(W.lon_ipp_mslm, W.lat_ipp_mslm, c=W.vtec_M4_mslm, s=4, cmap="turbo", vmin=vmin, vmax=vmax)
                ax.plot(st_lon, st_lat, marker="*", color="k", ms=12, ls="none")
                dlat = max(8.0, float(np.nanmax(np.abs(V.lat_ipp_mslm - st_lat))) + 1) if len(V) else 12.0
                dlon = dlat / max(0.2, np.cos(np.radians(st_lat)))
                ax.set_xlim(st_lon - dlon, st_lon + dlon)
                ax.set_ylim(st_lat - dlat, st_lat + dlat)
                ax.set_aspect(1.0 / max(0.2, np.cos(np.radians(st_lat))))
                ax.set_xlabel("IPP longitude (deg)", fontsize=8)
                ax.set_ylabel("IPP latitude (deg)", fontsize=8)
                ax.grid(alpha=0.3)
            ax.set_title(f"{name}\n{ts} UTC (+-10 min)", fontsize=9, pad=14 if polar else 6)
            ax.tick_params(labelsize=7)
        fig.colorbar(sc, ax=list(axs), pad=0.04, shrink=0.8).set_label("VTEC (TECU)")
        fig.suptitle("Pierce points around the geographic pole (radius = colatitude, angle = longitude)" if polar else
                     f"Pierce points around {site} (star) on the 506.7-km shell", fontsize=10)
        save(fig, f"ST4_{site}_storm_ipp_maps_{tag}")

    # ---- ST5 check of the satellites behind the largest ROTI: slant TEC and ROT, +-1 h
    if len(R) and "roti_max_time" in summ:
        tc = pd.Timestamp(summ["roti_max_time"])
        t5 = R.loc[(utc(R.t5) - tc).abs().idxmin(), "t5"]
        top = list(R[R.t5 == t5].sort_values("roti", ascending=False).sv.head(3))
        W = V[V.sv.isin(top)].copy()
        W["time"] = utc(W.t_gps)
        W = W[(W.time >= tc - pd.Timedelta(hours=1)) & (W.time <= tc + pd.Timedelta(hours=1))].sort_values(
            ["sv", "arc", "t_gps"])
        if len(W):
            fig, axs = plt.subplots(len(top), 1, figsize=(11, 2.6 * len(top)), sharex=True, squeeze=False)
            for ax, sv in zip(axs[:, 0], top):
                w = W[W.sv == sv]
                g = w.groupby("arc")
                dt = g.t_gps.diff()
                rot = np.where((dt > 0) & (dt <= 31), g.stec_M4_mslm.diff() / (dt / 60.0), np.nan)
                for a_, wa in w.groupby("arc"):
                    ax.plot(wa.time, wa.stec_M4_mslm, lw=1.0, label=f"arc {a_}")
                rj = w[w.used_M4 != 1]
                if len(rj):
                    ax.plot(rj.time, rj.stec_M4_mslm, "x", color="k", ms=3, label="rejected by the M4 fit")
                ax.set_ylabel(f"{sv}\nslant TEC (TECU)")
                a2 = ax.twinx()
                a2.plot(w.time, rot, color="#c77700", lw=0.6)
                a2.set_ylabel("ROT (TECU/min)", color="#c77700")
                el = w.el.median()
                ax.set_title(f"{sv}: elevation {w.el.min():.0f}-{w.el.max():.0f} deg (median {el:.0f}); "
                             f"IPP latitude {w.lat_ipp_mslm.min():.1f} to {w.lat_ipp_mslm.max():.1f}", fontsize=9)
                ax.axvline(tc, color="0.4", lw=0.8, ls="--")
                ax.grid(alpha=0.3)
                if w.arc.nunique() > 1 or len(rj):
                    ax.legend(fontsize=7, loc="upper left")
            axs[-1, 0].xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
            axs[-1, 0].set_xlabel("UTC")
            fig.suptitle(f"Check of the largest ROTI ({summ['roti_max_time']} UTC): calibrated slant TEC (left axis, one "
                         "colour per arc; x = epochs rejected by the M4 fit) and ROT (right axis)", fontsize=10)
            save(fig, f"ST5_{site}_storm_roti_check_{tag}")
    # ---- ST6 the models compared over the storm
    mc = [c for c in S if c.startswith("veq_")] + [c for c in ("e4", "gim") if c in S]
    if len([c for c in mc if S[c].notna().any()]) >= 2:
        colr = {"veq_M4": "#1e5a8a", "veq_M4_p350": "#4f8fc0", "veq_M3_mslm": "#7b4fa0", "veq_M3_p350": "#b39ddb",
                "veq_M0": "#9e9e9e", "e4": "#c62828", "gim": "#2e7d32"}
        fig, axs = plt.subplots(2, 1, figsize=(12, 7.2), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
        for c in mc:
            if S[c].notna().any():
                axs[0].plot(St.time, St[c], lw=1.6 if c in ("veq_M4", "e4") else 1.0, color=colr.get(c),
                            ls="--" if c == "gim" else "-", label=MODEL_NAMES.get(c, c))
        axs[0].set_ylabel("VTEC (TECU)"); axs[0].legend(ncol=4, fontsize=8, loc="upper left"); timeaxis(axs[0])
        axs[0].set_title(f"{site}: the models over the storm of {opt.storm_date:%d %b %Y} (5-min values)", fontsize=11)
        if "e4" in S:
            for c in mc:
                if c != "e4" and S[c].notna().any():
                    axs[1].plot(St.time, St[c] - St.e4, lw=1.0, color=colr.get(c), ls="--" if c == "gim" else "-",
                                label=MODEL_NAMES.get(c, c))
            axs[1].axhline(0, color="k", lw=0.6)
            axs[1].set_ylabel("model - E4 (TECU)"); timeaxis(axs[1])
            axs[1].set_title("difference to E4 (epoch-wise, no time smoothing): what each smooth model misses in the "
                             "storm", fontsize=9)
        axs[1].set_xlabel("UTC")
        fig.tight_layout()
        save(fig, f"ST6_{site}_storm_models_{tag}")

    return saved
