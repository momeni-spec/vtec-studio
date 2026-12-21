"""P3_03_H - ROTI-H: hourly ROT / ROTI after Kermarrec (an EXTRA ROTI method; P3_03_R and its files are not changed).

Computed by the app from the station's own data (the delivered product, outputs/FINAL), with the rules of the hourly
ROTI used by G. Kermarrec (IMUK, Leibniz Universitaet Hannover):
    satellites   GPS only (option: GPS + GLONASS), elevation >= 30 deg (keeps multipath and long slant paths out)
    ROT          rate of change of the geometry-free carrier-phase slant TEC between consecutive 30-s epochs of one
                 continuous arc, TECU/min (the levelled slant TEC of the product differs from the geometry-free phase
                 only by a constant per arc, which cancels in the difference)
    ROTI         sqrt(<ROT^2> - <ROT>^2) of one satellite over a 5-min block (Pi et al., 1997), blocks on the UT grid;
                 at least 6 ROT values; every ROT value is used (no step removal - that is the P3_03_R method)
    hourly ROTI  median over all satellite-interval pairs whose block starts in the UT hour; hours with fewer than
                 10 pairs are left out; n_values = number of pairs
    classes      hours sorted into classes bounded at 0.1, 0.3, 0.6, 1.0 and 1.5 TECU/min (below 0.1 the index is set by
                 the receiver's phase noise)
    reference    each antenna is its own reference: for each day and UT hour, the median over the days of a running
                 window (DOY +-15 by default, only days of the chosen period) on which ROTI stayed below 0.3 TECU/min at
                 that hour; results as ratios to this reference (removes the diurnal cycle, the site climate and the
                 noise level of the installation). The same quiet-hour reference is given for the hourly VEq M4 (ratio
                 VEq / quiet VEq), so other hourly parameters can be compared the same way.
Values hold for 30-s data and 5-min intervals (ROTI depends on the sampling rate and the interval, Jacobsen 2014; IGS
ROTI maps use the same convention, Cherniak et al. 2018); thresholds from 1-Hz receivers are on another scale.

Outputs (outputs/ROTI_H): rotih_5min_<year><doy>.csv.gz (per satellite and 5-min block: t5_utc, sv, roti, n, el, lat,
lon), rotih_hourly_<year><doy>.csv (per day and UT hour), roti_h_hourly_<year>.csv (the period; first columns as the
Kermarrec file: station, date, doy, hour_ut, roti_tecu_per_min, n_values; then class, reference, ratios),
roti_h_classes_<year>.csv (hours per class and day). Figures FH1 (class map day x UT), FH2 (ratio to the quiet
reference, day x UT), FH3 (hourly ROTI through the period with the class bounds and the hours per class).
"""
from __future__ import annotations

import inspect
from pathlib import Path

import numpy as np
import pandas as pd

from .. import figio, storm, workspace as ws
from ..registry import implements
from ..timescale import to_utc_seconds

BOUNDS = (0.1, 0.3, 0.6, 1.0, 1.5)


def parse_bounds(txt) -> tuple:
    try:
        b = tuple(sorted(float(x) for x in str(txt).replace(";", ",").split(",") if str(x).strip()))
    except ValueError:
        b = ()
    return b if b and all(v > 0 for v in b) else BOUNDS


def class_labels(bounds) -> list[str]:
    edges = [f"{v:g}" for v in bounds]
    return [f"<{edges[0]}"] + [f"{a}-{b}" for a, b in zip(edges[:-1], edges[1:])] + [f">={edges[-1]}"]


def classify(v, bounds) -> pd.Series:
    v = pd.Series(v, dtype=float)
    idx = np.searchsorted(np.asarray(bounds, float), v.to_numpy(float), side="right")
    lab = np.array(class_labels(bounds), dtype=object)[np.clip(idx, 0, len(bounds))]
    return pd.Series(np.where(v.isna(), None, lab), index=v.index, dtype=object)


def rot_raw(V: pd.DataFrame) -> pd.DataFrame:
    """ROT (TECU/min) between consecutive epochs (0 < dt <= 31 s) of the same satellite and continuous arc; the first
    epoch of an arc has none. Every value is kept (no step removal). Columns t_gps, sv, rot, el, lat, lon."""
    cols = ["t_gps", "sv", "rot", "el", "lat", "lon"]
    if V.empty:
        return pd.DataFrame(columns=cols)
    V = V.sort_values(["sv", "arc", "t_gps"])
    g = V.groupby(["sv", "arc"])
    dt = g.t_gps.diff()
    rot = np.where((dt > 0) & (dt <= 31), g.stec_M4_mslm.diff() / (dt / 60.0), np.nan)
    V = V.assign(rot=rot).dropna(subset=["rot"])
    return V.rename(columns={"lat_ipp_mslm": "lat", "lon_ipp_mslm": "lon"})[cols].reset_index(drop=True)


def roti_blocks(S: pd.DataFrame, min_rot: int = 6, block_s: float = 300.0) -> pd.DataFrame:
    """ROTI = population standard deviation of ROT per satellite in 5-min blocks of the UT grid (t5_utc = block start,
    UTC seconds since 1980-01-06). Blocks with fewer than min_rot ROT values are left out."""
    cols = ["t5_utc", "sv", "roti", "n", "el", "lat", "lon"]
    if S.empty:
        return pd.DataFrame(columns=cols)
    tu = np.asarray(to_utc_seconds(S.t_gps.to_numpy(float)), float)
    S = S.assign(t5_utc=(tu // block_s) * block_s, rot2=S.rot ** 2)
    R = S.groupby(["t5_utc", "sv"]).agg(m=("rot", "mean"), m2=("rot2", "mean"), n=("rot", "count"),
                                        el=("el", "mean"), lat=("lat", "mean"), lon=("lon", "mean"))
    R["roti"] = np.sqrt(np.clip(R.m2 - R.m ** 2, 0, None))
    return R[R.n >= int(min_rot)].reset_index()[cols]


def hourly(R: pd.DataFrame, y: int, d: int, min_values: int = 10) -> pd.DataFrame:
    """Hourly ROTI of one day: median over satellite-interval pairs of each UT hour of that date (hours with fewer
    than min_values pairs left out)."""
    cols = ["doy", "hour_ut", "roti", "n_values", "n_sat"]
    if R.empty:
        return pd.DataFrame(columns=cols)
    day0 = (pd.Timestamp(storm.day_date(y, d)) - pd.Timestamp(storm.GPS0)).total_seconds()
    q = R[(R.t5_utc >= day0) & (R.t5_utc < day0 + 86400)]
    h = ((q.t5_utc - day0) // 3600).astype(int)
    H = q.groupby(h).agg(roti=("roti", "median"), n_values=("roti", "count"), n_sat=("sv", "nunique"))
    H = H[H.n_values >= int(min_values)].rename_axis("hour_ut").reset_index()
    H.insert(0, "doy", int(d))
    return H[cols]


def veq_hourly(fin: Path, site: str, y: int, d: int) -> pd.Series:
    """Hourly mean of the 5-min VEq M4 MSLM (in-span epochs) by UT hour of the date."""
    f = fin / f"{site}_{y}{d:03d}_veq.csv"
    if not f.exists():
        return pd.Series(dtype=float)
    Q = pd.read_csv(f, usecols=lambda c: c in ("t_gps", "veq_M4_mslm", "in_span"))
    if "veq_M4_mslm" not in Q:
        return pd.Series(dtype=float)
    if "in_span" in Q:
        Q = Q[Q.in_span == 1]
    day0 = (pd.Timestamp(storm.day_date(y, d)) - pd.Timestamp(storm.GPS0)).total_seconds()
    tu = np.asarray(to_utc_seconds(Q.t_gps.to_numpy(float)), float)
    k = (tu >= day0) & (tu < day0 + 86400)
    return Q.veq_M4_mslm[k].groupby(((tu[k] - day0) // 3600).astype(int)).mean()


def quiet_reference(H: pd.DataFrame, col: str, half: int, quiet_max: float, min_days: int) -> tuple:
    """Per day and UT hour: the median of `col` at that hour over the days within +-half days (days of the period)
    on which hourly ROTI < quiet_max at that hour; NaN with fewer than min_days such days. Returns (ref, n_days)."""
    ref = np.full(len(H), np.nan)
    nref = np.zeros(len(H), int)
    for hr, g in H.groupby("hour_ut"):
        q = g[g.roti < quiet_max]
        qd, qv = q.doy.to_numpy(int), q[col].to_numpy(float)
        for i, d in zip(g.index, g.doy.to_numpy(int)):
            k = (np.abs(qd - d) <= half) & np.isfinite(qv)
            nref[i] = int(k.sum())
            if k.sum() >= min_days:
                ref[i] = float(np.median(qv[k]))
    return ref, nref


def days_signature(el_min, systems, min_rot) -> str:
    src = [inspect.getsource(fn) for fn in (storm.read_day, rot_raw, roti_blocks, hourly)]
    return ws.h("P3_03_H days", float(el_min), str(systems), int(min_rot), src)


@implements("P3_03_H")
def roti_hourly_step(ctx):
    o = ctx.options("P3_03_H")
    el_min = float(o.get("el_min", 30.0))
    systems = str(o.get("systems", "G") or "G").upper()
    min_rot = int(float(o.get("min_rot", 6)))
    min_hour = int(float(o.get("min_hour_values", 10)))
    quiet = float(o.get("quiet_max", 0.3))
    half = int(float(o.get("ref_half_days", 15)))
    min_ref = int(float(o.get("min_ref_days", 3)))
    bounds = parse_bounds(o.get("class_bounds", "0.1, 0.3, 0.6, 1.0, 1.5"))
    site = ctx.recipe.site.upper()
    y = ctx.years()[0]
    root = ctx.year_root(y)
    fin = root / "outputs" / "FINAL"
    out = root / "outputs" / "ROTI_H"
    out.mkdir(parents=True, exist_ok=True)
    doys = ws.doys_of(ctx.recipe, y)
    dsig = days_signature(el_min, systems, min_rot)
    dmeta = out / f"rotih_{y}_days_signature.txt"
    same_days = dmeta.exists() and dmeta.read_text(encoding="utf-8").strip() == dsig
    parts, new, reused = [], 0, 0
    for i, d in enumerate(doys):
        if ctx.cancel.is_set():
            break
        ctx.progress(0.9 * i / max(1, len(doys)), f"ROTI-H DOY {d:03d}")
        fv = fin / f"{site}_{y}{d:03d}_vtec.csv.gz"
        fh = out / f"rotih_hourly_{y}{d:03d}.csv"
        f5 = out / f"rotih_5min_{y}{d:03d}.csv.gz"
        if not fv.exists():
            ctx.log(f"DOY {d:03d}: no product file - skipped")
            continue
        if same_days and fh.exists() and f5.exists() and fh.stat().st_mtime > fv.stat().st_mtime:
            H = pd.read_csv(fh)
            reused += 1
        else:
            V = storm.read_day(root, site, y, d, el_min)[0]
            V = V[V.sv.astype(str).str[0].isin(list(systems))]
            R = roti_blocks(rot_raw(V), min_rot)
            R.to_csv(f5, index=False, float_format="%.4f")
            H = hourly(R, y, d, min_hour)
            H.to_csv(fh, index=False, float_format="%.4f")
            new += 1
        vq = veq_hourly(fin, site, y, d)
        H = H.assign(veq_M4_hourly=H.hour_ut.map(vq))
        parts.append(H)
    if not parts:
        raise RuntimeError("no product files (FINAL) for the chosen days - run the export first")
    if not ctx.cancel.is_set():
        dmeta.write_text(dsig, encoding="utf-8")
    H = pd.concat(parts, ignore_index=True).sort_values(["doy", "hour_ut"]).reset_index(drop=True)
    H["class"] = classify(H.roti, bounds)
    H["quiet_hour"] = (H.roti < quiet).astype(int)
    H["ref_roti"], H["n_ref_days"] = quiet_reference(H, "roti", half, quiet, min_ref)
    H["ratio_roti"] = H.roti / H.ref_roti.where(H.ref_roti > 0)
    H["ref_veq"], _ = quiet_reference(H, "veq_M4_hourly", half, quiet, min_ref)
    H["ratio_veq"] = H.veq_M4_hourly / H.ref_veq.where(H.ref_veq > 0)
    dates = {int(d): storm.day_date(y, int(d)).isoformat() for d in H.doy.unique()}
    T = pd.DataFrame({"station": site, "date": H.doy.map(dates), "doy": H.doy, "hour_ut": H.hour_ut,
                      "roti_tecu_per_min": H.roti, "n_values": H.n_values})
    T = pd.concat([T, H[["n_sat", "class", "quiet_hour", "ref_roti", "n_ref_days", "ratio_roti", "veq_M4_hourly",
                         "ref_veq", "ratio_veq"]]], axis=1)
    with open(out / f"roti_h_hourly_{y}.csv", "w", encoding="utf-8", newline="") as fh_:
        fh_.write(f"# ROTI-H (hourly ROTI after Kermarrec), VTEC Studio - station {site}\n"
                  f"# {'GPS' if systems == 'G' else 'GPS + GLONASS'} carrier-phase ROT, 30 s, elevation >= {el_min:g} deg\n"
                  f"# ROTI = standard deviation of ROT over 5 min (>= {min_rot} values, TECU/min); hourly value = median "
                  f"over satellites and intervals\n"
                  f"# n_values = satellite-interval pairs in the hour; hours with fewer than {min_hour} are omitted; time "
                  f"is UT, hour = start of the hour\n"
                  f"# ref_* = median over the days within +-{half} d with ROTI < {quiet:g} at that hour "
                  f"(>= {min_ref} days); ratio_* = value / ref\n")
        T.to_csv(fh_, index=False, float_format="%.4f")
    labs = class_labels(bounds)
    C = H.pivot_table(index="doy", columns="class", values="roti", aggfunc="count").reindex(columns=labs).fillna(0)
    C = C.astype(int)
    C["hours"] = C.sum(axis=1)
    C.insert(0, "date", C.index.map(dates))
    C.reset_index().to_csv(out / f"roti_h_classes_{y}.csv", index=False)
    tot = C[labs].sum()
    share = " · ".join(f"{k} {100 * v / max(1, tot.sum()):.1f} %" for k, v in tot.items())
    ctx.log(f"ROTI-H ({'GPS' if systems == 'G' else 'GPS+GLONASS'}, elevation >= {el_min:g} deg, 5-min ROTI >= "
            f"{min_rot} values, hourly median, hours >= {min_hour} values): {H.doy.nunique()} days, {len(H)} hours "
            f"({new} days computed, {reused} reused); hourly ROTI median {H.roti.median():.3f} TECU/min")
    ctx.log(f"ROTI-H classes (TECU/min): {share}")
    ok = H.ratio_roti.notna()
    ctx.log(f"ROTI-H quiet reference: running DOY +-{half} d, hours with ROTI < {quiet:g}, >= {min_ref} days -> "
            f"{int(ok.sum())} of {len(H)} hours have a reference; median ratio {H.ratio_roti[ok].median():.2f}"
            if ok.any() else f"ROTI-H quiet reference: no hour has {min_ref} quiet days within +-{half} d")
    figs = _figures(ctx, H, y, site, el_min, systems, bounds, quiet, half, root / "outputs" / "FIGURES")
    ctx.progress(1.0, "done")
    return {"days": int(H.doy.nunique()), "hours": int(len(H)), "figures": len(figs)}


CLASS_COLOURS = ["#e0f2f1", "#80cbc4", "#ffd54f", "#fb8c00", "#e53935", "#6a1b9a"]


def _figures(ctx, H, y, site, el_min, systems, bounds, quiet, half, fig_dir: Path) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import BoundaryNorm, ListedColormap, LogNorm
    from .p_roti import day_width
    fig_dir.mkdir(parents=True, exist_ok=True)
    saved, fmts = [], figio.formats(ctx.recipe)
    rng = figio.display_range(ctx.recipe)
    note = f" - shown {figio.range_label(rng)}" if rng else ""
    if rng:
        da, db = figio.range_doys(rng)
        H = H[(H.doy >= da) & (H.doy <= db)]
        if not len(H):
            ctx.log("no ROTI-H hour inside the display range - no figure")
            return saved
    lab = f"{'GPS' if systems == 'G' else 'GPS+GLONASS'}, el >= {el_min:g} deg"

    def save(fig, fid, name):
        saved.extend(figio.save(fig, fig_dir / f"{fid}_{name}", fmts, int(ctx.recipe.dpi or 300)))
        plt.close(fig)
        ctx.log(f"figure {fid}_{name}.{fmts[0]}")

    ncls = len(bounds) + 1
    cmap = ListedColormap((CLASS_COLOURS * 2)[:ncls])
    edges = [0.0] + list(bounds) + [max(float(bounds[-1]) * 2, float(np.nanmax(H.roti)) + 0.01)]
    if ctx.wants_figure("FH1"):
        P = H.pivot_table(index="hour_ut", columns="doy", values="roti").reindex(range(24))
        fig, ax = plt.subplots(figsize=(day_width(len(P.columns)), 4.2))
        im = ax.pcolormesh(P.columns, P.index, P.values, shading="nearest", cmap=cmap, norm=BoundaryNorm(edges, ncls))
        cb = fig.colorbar(im, ax=ax, pad=0.01, ticks=list(bounds))
        cb.set_label("hourly ROTI (TECU/min), classes")
        ax.set_xlabel("day of year"); ax.set_ylabel("UT (h)"); ax.set_yticks(range(0, 25, 3))
        ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
        ax.set_title(f"{site} {y}: ROTI-H hourly ROTI after Kermarrec ({lab}) by day and UT{note}", fontsize=10)
        save(fig, "FH1", f"ROTI_H_classes_day_ut_{y}")
    if ctx.wants_figure("FH2") and not H.ratio_roti.notna().any():   # v0.22.23 (HYDE, 1 day): nothing to draw
        ctx.log("FH2 not drawn: no hour has a quiet reference (it needs >= 3 quiet days within +-"
                f"{half} d - process more days around the period); the ratio columns of the CSV stay empty")
    elif ctx.wants_figure("FH2"):
        P = H.pivot_table(index="hour_ut", columns="doy", values="ratio_roti").reindex(range(24))
        fig, ax = plt.subplots(figsize=(day_width(len(P.columns)), 4.2))
        v = P.values[np.isfinite(P.values) & (P.values > 0)]
        hi = max(2.0, float(np.nanpercentile(v, 99))) if v.size else 10.0
        im = ax.pcolormesh(P.columns, P.index, np.where(P.values > 0, P.values, np.nan), shading="nearest",
                           cmap="RdBu_r", norm=LogNorm(vmin=1 / hi, vmax=hi))
        fig.colorbar(im, ax=ax, pad=0.01).set_label("ROTI / quiet reference of that hour")
        ax.set_xlabel("day of year"); ax.set_ylabel("UT (h)"); ax.set_yticks(range(0, 25, 3))
        ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
        ax.set_title(f"{site} {y}: ROTI-H ratio to the station's quiet reference (running +-{half} d, ROTI < "
                     f"{quiet:g}){note}", fontsize=10)
        save(fig, "FH2", f"ROTI_H_ratio_day_ut_{y}")
    if ctx.wants_figure("FH3"):
        t = pd.to_datetime([storm.day_date(y, int(d)) for d in H.doy]) + pd.to_timedelta(H.hour_ut, unit="h")
        fig, (a1, a2) = plt.subplots(2, 1, figsize=(12, 6.5), sharex=False, gridspec_kw={"height_ratios": [3, 2]})
        S = pd.Series(H.roti.to_numpy(float), index=t)
        full = pd.date_range(t.min().floor("D"), t.max().floor("D") + pd.Timedelta(hours=23), freq="h")
        S = S[~S.index.duplicated()].reindex(full)
        a1.step(S.index, S.values, where="post", color="#00897b", lw=0.9, label="hourly ROTI (ROTI-H)")
        for b, c in zip(bounds, CLASS_COLOURS[1:]):
            a1.axhline(b, color=c, lw=0.9, ls="--")
        a1.set_ylabel("hourly ROTI (TECU/min)"); a1.set_ylim(bottom=0); a1.grid(alpha=0.3)
        a1.legend(loc="upper left", fontsize=8)
        a1.set_title(f"{site} {y}: ROTI-H ({lab}); dashed = class bounds {', '.join(f'{b:g}' for b in bounds)}{note}",
                     fontsize=10)
        labs = class_labels(bounds)
        C = H.pivot_table(index="doy", columns="class", values="roti", aggfunc="count").reindex(columns=labs).fillna(0)
        bottom = np.zeros(len(C))
        for k, c in zip(labs, (CLASS_COLOURS * 2)[:ncls]):
            a2.bar(C.index, C[k].to_numpy(), bottom=bottom, color=c, width=0.9, label=k, edgecolor="none")
            bottom += C[k].to_numpy()
        a2.set_xlabel("day of year"); a2.set_ylabel("hours per class"); a2.set_ylim(0, 24)
        a2.legend(ncol=ncls, fontsize=7, loc="upper left", title="TECU/min", title_fontsize=7)
        fig.tight_layout()
        save(fig, "FH3", f"ROTI_H_series_classes_{y}")
    return saved
