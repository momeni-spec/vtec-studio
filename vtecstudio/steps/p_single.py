"""P3_03_S - one CSV file for the whole period (or the display range), and P3_03_T - time-series figures of the product.

P3_03_S reads the delivered daily files (outputs/FINAL) and writes into outputs/FINAL/SINGLE:
  <SITE>_<year>_DOY<days>[_range]_veq_all_models.csv
        one row per 5-min epoch: date columns (year, month, day, hour, minute, second, doy), every VEq model and
        geometry with its sd / sdtot, the GIM, in_span, n_obs, qc_day; optionally E4 at the same epochs (veq_E4,
        sdtot_E4, n_sat_E4, gE, gN) and the ROTI of the 5-min window starting at the epoch (roti_median, roti_p90,
        roti_n_sat; from the ROTI step)
  <...>_E4_30s.csv            E4 every 30 s (if the E4 step ran)
  <...>_satellites_long.csv[.gz]   one row per satellite and 30-s epoch: date columns + every column of the daily
                                   vtec files (all models, geometries, elevation, azimuth, IPP, flags)
  <...>_satellites_wide_vtecM4.csv one row per 30-s epoch, one column per satellite: VTEC M4 MSLM of the rows kept by
                                   the fit (in_fit = 1 and used_M4 = 1)
  README_SINGLE.txt           the columns
The daily files stay as they are (they are the product); these files are copies in another layout.

P3_03_T figures (the display range of panel 4, else the whole period):
  FT1  VEq of every chosen model and geometry, the GIM, and the 1-sigma band of M4
  FT2  VTEC per satellite (M4 MSLM, 5-min means of the rows kept by the fit) with VEq M4
  FT3  E4 every 30 s with its 1-sigma band and VEq M4 (if the E4 step ran)
  (v0.22.11: FT1-FT3 have the zero line, significantly negative points (neg_flag 2) marked, days whose M4 is not usable
  shaded (day-health rules); option clip_zero draws values below 0 at 0 - display only, default off)
  FT4  ROTI: median and 90th percentile over satellites (5 min) and the number of satellites (if the ROTI step ran)
"""
from __future__ import annotations

import gzip
from pathlib import Path

import numpy as np
import pandas as pd

from .. import figio, storm, workspace as ws
from ..registry import implements

EXCEL_ROWS = 1_048_576
VEQ_MODELS = [("veq_M4_mslm", "M4 MSLM", "#1e5a8a"), ("veq_M3_mslm", "M3 MSLM", "#4f9a3a"),
              ("veq_M4_p350", "M4 350 km", "#7fb0d8"), ("veq_M3_p350", "M3 350 km", "#a6d48f"),
              ("veq_M0_mslm", "M0 MSLM", "#c77700"), ("veq_M0_pyt", "M0 PyTECGg", "#e0a95a")]


# ---------------------------------------------------------------- shared
def period_days(ctx, use_range: bool):
    """(year, days, display range or None, file tag)."""
    y = ctx.years()[0]
    doys = ws.doys_of(ctx.recipe, y)
    rng = figio.display_range(ctx.recipe) if use_range else None
    if rng:
        a, b = figio.range_doys(rng)
        doys = [d for d in doys if a <= d <= b]
    return y, doys, rng, f"{ctx.recipe.site.upper()}_{y}_DOY{ws.compact_days(doys)}{figio.range_tag(rng)}"


def in_range(df: pd.DataFrame, rng, col: str = "t_gps") -> pd.DataFrame:
    if rng is None:
        return df
    a, b = figio.range_tgps(rng)                     # the GPST-UTC offset (18 s since 2017) is not allowed to drop a grid epoch:
    a, b = a - storm.leap_gps(a), b - storm.leap_gps(b)   # 12:00 UTC keeps the 12:00:00 GPST epoch (= 11:59:42 UTC)
    return df[(df[col] >= a) & (df[col] < b)]


def time_columns(df: pd.DataFrame, scale: str) -> pd.DataFrame:
    """Date columns in front (from t_gps): time_<scale>, year, month, day, hour, minute, second, doy."""
    tg = df.t_gps.to_numpy(float)
    shift = storm.leap_gps(tg) if scale == "UTC" else 0           # v0.22.8: GPS - UTC of each epoch's date
    t = pd.to_datetime(storm.GPS0) + pd.to_timedelta(tg - shift, unit="s")
    t = pd.DatetimeIndex(t)
    front = pd.DataFrame({f"time_{scale.lower()}": t.strftime("%Y-%m-%d %H:%M:%S"), "year": t.year, "month": t.month,
                          "day": t.day, "hour": t.hour, "minute": t.minute, "second": t.second, "doy": t.day_of_year},
                         index=df.index)
    rest = df.drop(columns=[c for c in ("time_gpst", "time_utc", "doy") if c in df.columns])
    return pd.concat([front, rest], axis=1)


def read_veq(fin: Path, site: str, y: int, d: int) -> pd.DataFrame | None:
    f = fin / f"{site}_{y}{d:03d}_veq.csv"
    return pd.read_csv(f) if f.exists() else None


def read_e4(fin: Path, site: str, y: int, d: int) -> pd.DataFrame | None:
    f = fin / "HIGHRATE" / f"{site}_{y}{d:03d}_veqE4.csv.gz"
    return pd.read_csv(f) if f.exists() else None


def read_roti(root: Path, y: int, d: int) -> pd.DataFrame | None:
    rd = root / "outputs" / "ROTI"
    f = rd / f"roti_5min_{y}{d:03d}.csv.gz"           # the classical 5-min blocks first, else another window
    if not f.exists():
        other = sorted(rd.glob(f"roti_*min*_{y}{d:03d}.csv.gz")) if rd.exists() else []
        if not other:
            return None
        f = other[0]
    R = pd.read_csv(f, usecols=["t5", "sv", "roti"])
    return R.groupby("t5").roti.agg(roti_median="median", roti_p90=lambda s: s.quantile(.9),
                                    roti_n_sat="count").reset_index().rename(columns={"t5": "t_gps"})


class Writer:
    """Appends day tables to one CSV (gzip if the name ends with .gz)."""

    def __init__(self, path: Path):
        self.path, self.rows, self.fh, self.cols = path, 0, None, None

    def add(self, df: pd.DataFrame, float_format="%.4f"):
        if self.cols is not None and list(df.columns) != self.cols:   # v0.22.11: one header for every day (a day
            df = df.reindex(columns=self.cols)                        # with another column set broke the CSV)
        if self.fh is None:
            self.cols = list(df.columns)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.fh = gzip.open(self.path, "wt", newline="", encoding="utf-8", compresslevel=3) \
                if self.path.suffix == ".gz" else \
                open(self.path, "w", newline="", encoding="utf-8")
            df.to_csv(self.fh, index=False, float_format=float_format)
        else:
            df.to_csv(self.fh, index=False, header=False, float_format=float_format)
        self.rows += len(df)

    def close(self):
        if self.fh is not None:
            self.fh.close()


def kept(V: pd.DataFrame) -> pd.Series:
    """Rows kept by the fit: in_fit = 1 and used_M4 = 1 (columns missing = kept)."""
    m = pd.Series(True, index=V.index)
    for c in ("in_fit", "used_M4"):
        if c in V:
            m &= V[c] == 1
    return m


def size_text(p: Path) -> str:
    n = p.stat().st_size
    return f"{n / 1e6:.1f} MB" if n > 1e6 else f"{n / 1e3:.0f} kB"


# ---------------------------------------------------------------- P3_03_S
@implements("P3_03_S")
def single_csv(ctx):
    o = ctx.options("P3_03_S")
    scale = "UTC" if str(o.get("time_scale", "GPST")).upper() == "UTC" else "GPST"
    y, doys, rng, tag = period_days(ctx, o.get("range", "period") == "display")
    site = ctx.recipe.site.upper()
    root = ctx.year_root(y)
    fin = root / "outputs" / "FINAL"
    out = getattr(ctx, "single_dir", None) or fin / "SINGLE"          # Extract a period: its own folder
    out.mkdir(parents=True, exist_ok=True)
    if not doys:
        raise RuntimeError("no chosen day inside the display range")
    sat = o.get("satellites", "long")
    gz = bool(o.get("compress_satellites", True))
    clip = bool(o.get("clip_zero", False))
    if clip:
        ctx.log("VEq / E4 below 0 clipped to 0 in the single files (display copies; the daily FINAL files and their "
                "neg_flag are unchanged)")
    W = {}
    if o.get("veq", True):
        W["veq"] = Writer(out / f"{tag}_veq_all_models.csv")
    if o.get("e4", True):
        W["e4"] = Writer(out / f"{tag}_E4_30s.csv")
    if sat in ("long", "both"):
        W["long"] = Writer(out / f"{tag}_satellites_long.csv{'.gz' if gz else ''}")
    if sat in ("wide", "both"):
        W["wide"] = Writer(out / f"{tag}_satellites_wide_vtecM4.csv")
    sats_wide: list[str] | None = None
    if "wide" in W:                                   # the same satellite columns on every day
        cols = set()
        for d in doys:
            f = fin / f"{site}_{y}{d:03d}_vtec.csv.gz"
            if f.exists():
                cols |= set(pd.read_csv(f, usecols=["sv"]).sv.unique())
        sats_wide = sorted(cols, key=lambda s: (s[0] != "G", s))
    n_days, has_e4, has_roti = 0, False, False
    # VEq across 00 UT: the step at every boundary between consecutive days (always listed), continuity columns
    from .. import boundary
    VQ = {d: q for d in doys if (q := read_veq(fin, site, y, d)) is not None}
    bcols = [c for c, *_ in VEQ_MODELS if any(c in q for q in VQ.values())]
    BS = boundary.steps(VQ, bcols)
    if len(BS):
        BS.round(3).to_csv(out / f"{tag}_day_boundary_steps.csv", index=False)
        ctx.log("VEq step at 00 UT between consecutive days (median |step| over " + f"{len(BS)} boundaries, TECU): "
                + ", ".join(f"{c} {BS[c + '_step'].abs().median():.2f}" for c in bcols if c + "_step" in BS)
                + f" -> {tag}_day_boundary_steps.csv")
        if o.get("continuity", "none") == "ramp":
            VQ = boundary.continuity(VQ, BS, bcols)
            ctx.log(f"continuity columns veq_..._cont added (step removed by {boundary.RAMP_H:g}-h ramps on each side; "
                    "the original columns are unchanged)")
    try:
        for i, d in enumerate(doys):
            if ctx.cancel.is_set():
                break
            ctx.progress(i / len(doys), f"single files: DOY {d:03d}")
            Q = VQ.get(d)
            if Q is None:
                ctx.log(f"DOY {d:03d}: no product file - skipped")
                continue
            n_days += 1
            E = read_e4(fin, site, y, d) if ("e4" in W or "veq" in W) else None
            has_e4 |= E is not None
            if "veq" in W:
                if E is not None:
                    e = E[["t_gps", "veq_E4"] + [c for c in ("sdtot_E4", "n_sat", "gE", "gN", "neg_flag") if c in E]]
                    Q = Q.merge(e.rename(columns={"n_sat": "n_sat_E4", "neg_flag": "neg_flag_E4"}), on="t_gps",
                                how="left")
                if clip:
                    Q = clip_zero(Q)
                Rr = read_roti(root, y, d) if o.get("roti", True) else None
                if Rr is not None:
                    has_roti = True
                    Q = Q.merge(Rr, on="t_gps", how="left")
                W["veq"].add(time_columns(in_range(Q, rng), scale))
            if "e4" in W and E is not None:
                W["e4"].add(time_columns(in_range(clip_zero(E) if clip else E, rng), scale))
            if "long" in W or "wide" in W:
                V = in_range(pd.read_csv(fin / f"{site}_{y}{d:03d}_vtec.csv.gz"), rng)
                if "long" in W:
                    W["long"].add(time_columns(V, scale))
                if "wide" in W:
                    k = V[kept(V)]
                    P = k.pivot_table(index="t_gps", columns="sv", values="vtec_M4_mslm", aggfunc="first")
                    P = P.reindex(columns=sats_wide).reset_index()
                    W["wide"].add(time_columns(P, scale), float_format="%.3f")
    finally:
        for w in W.values():
            w.close()
    if "e4" in W and not has_e4:
        W.pop("e4").path.unlink(missing_ok=True)
        ctx.log("E4 30-s file not written: no E4 files (tick the E4 model in 4.3 Models)")
    for k, w in W.items():
        if w.path.exists():
            ctx.log(f"{w.path.name}: {w.rows} rows, {size_text(w.path)}" +
                    (f" - more rows than Excel can open ({EXCEL_ROWS}); use Python / pandas or the wide file"
                     if w.rows >= EXCEL_ROWS else ""))
    write_readme(out / "README_SINGLE.txt", site, y, doys, rng, scale, W, has_e4, has_roti, sats_wide, clip)
    ctx.log(f"single files of {n_days} days in {out}" + (f" (display range {figio.range_label(rng)})" if rng else ""))
    ctx.progress(1.0, "done")
    return {"days": n_days, "files": len([w for w in W.values() if w.path.exists()])}


def clip_zero(df: pd.DataFrame) -> pd.DataFrame:
    """v0.22.11: VEq / E4 values below 0 set to 0 (option clip_zero; display copies only - neg_flag keeps the truth)."""
    df = df.copy()
    for c in [c for c in df if c.startswith("veq_")]:
        v = pd.to_numeric(df[c], errors="coerce")
        df[c] = v.where(~(v < 0), 0.0)
    return df


def write_readme(path, site, y, doys, rng, scale, W, has_e4, has_roti, sats_wide, clip=False):
    t = f"time_{scale.lower()}"
    from datetime import date as _d
    from ..timescale import leap_at
    lp = leap_at(_d(int(y), 7, 2))            # GPS - UTC of the year (a leap second can only start on 1 Jan / 1 Jul)
    if leap_at(_d(int(y), 1, 1)) != lp:
        lp = f"{leap_at(_d(int(y), 1, 1))} (to 30 Jun) / {lp}"
    L = [f"{site} {y} - the VTEC product of DOY {ws.compact_days(doys)} in single files"
         + (f", display range {figio.range_label(rng)}" if rng else ""),
         "The daily files in FINAL are the product (README_*.txt there explains every quantity); these are copies.",
         f"Time scale: {scale}" + (f" (UTC = GPST - {lp} s in {y}; t_gps stays GPS seconds)" if scale == "UTC" else
                                   f" (UTC = GPST - {lp} s in {y})") + ". 1 TECU = 1e16 el/m^2. Empty = missing.", "",
         "DATE COLUMNS (first in every file)",
         f"  {t:<14} ISO time   year month day hour minute second   doy (day of year)   t_gps (GPS seconds)", ""]
    for k, w in W.items():
        if not w.path.exists():
            continue
        L.append(f"{w.path.name}  ({w.rows} rows)")
        if k == "veq":
            L += ["  one row per 5-min epoch; columns as in the daily _veq.csv files: veq_<model>_<geometry> (M4 = main",
                  "  product, M3, M0; mslm = CODE MSLM 506.7 km, p350 = 350-km shell), sd_* formal 1-sigma, sdtot_* total",
                  "  1-sigma, gim / gim_rms = CODE GIM above the station, in_span (use only 1), n_obs, qc_day,",
                  "  neg_flag (VEq M4 MSLM: 0 not negative, 1 negative but consistent with zero, 2 significantly negative)"]
            if clip:
                L.append("  CLIPPED: every veq_* value below 0 was set to 0 in this file (option clip_zero); neg_flag "
                         "and the daily FINAL files keep the true values")
            if has_e4:
                L.append("  veq_E4, sdtot_E4, n_sat_E4, gE, gN, neg_flag_E4 = E4 (epoch-wise fit with gradients) AT "
                         "this epoch")
            if has_roti:
                L.append("  roti_median, roti_p90, roti_n_sat = ROTI over satellites in the 5-min window STARTING at "
                         "this epoch (TECU/min)")
        elif k == "e4":
            L.append("  E4 every 30 s: veq_E4, sd_E4, sdtot_E4, gE / gN (TECU per 1000 km east / north), n_sat, "
                     "rms_res, model, neg_flag (0 / 1 / 2 as above, from veq_E4 and sdtot_E4)"
                     + ("; veq_E4 below 0 CLIPPED to 0 in this file" if clip else ""))
        elif k == "long":
            L.append("  one row per satellite and 30-s epoch: the columns of the daily _vtec.csv.gz files (sv, arc, el, "
                     "az, in_fit, IPP lat / lon, mf, stec_* / vtec_* of every model, used_M4 / used_M3)")
        elif k == "wide":
            L.append(f"  one row per 30-s epoch, one column per satellite ({len(sats_wide or [])}): vtec_M4_mslm of the "
                     "rows kept by the M4 fit (in_fit = 1, used_M4 = 1); empty = satellite not in view / not used")
        L.append("")
    Path(path).write_text("\n".join(L), encoding="utf-8")


# ---------------------------------------------------------------- P3_03_T
def _gaps(t, *ys, gap_s: float = 900):
    """Breaks lines across data gaps longer than gap_s (a NaN is inserted in every series)."""
    t = np.asarray(t, float)
    arrs = [np.asarray(y, float) for y in ys]
    cut = np.flatnonzero(np.diff(t) > gap_s) + 1
    if len(cut):
        t = np.insert(t, cut, t[cut - 1] + 1.0)
        arrs = [np.insert(a, cut, np.nan) for a in arrs]
    return (t, *arrs)


@implements("P3_03_T")
def time_series(ctx):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    y, doys, rng, _ = period_days(ctx, True)
    site = ctx.recipe.site.upper()
    root = ctx.year_root(y)
    fin = root / "outputs" / "FINAL"
    fig_dir = getattr(ctx, "fig_dir", None) or root / "outputs" / "FIGURES"   # Extract a period: its own folder
    fmts, dpi = figio.formats(ctx.recipe), int(ctx.recipe.dpi or 300)
    span = figio.range_label(rng) if rng else f"DOY {ws.compact_days(doys)}"
    Q = [q for d in doys if (q := read_veq(fin, site, y, d)) is not None]
    if not Q:
        raise RuntimeError("no product files (FINAL) for the chosen days - run the export first")
    Q = in_range(pd.concat(Q, ignore_index=True), rng).sort_values("t_gps")
    saved = []
    long = len(doys) > 20

    def tx(t):
        return storm.utc(pd.Series(t, dtype=float))

    def axis(ax):
        loc = mdates.AutoDateLocator(minticks=4, maxticks=10)
        ax.xaxis.set_major_locator(loc)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc))
        ax.grid(alpha=0.3)
        ax.set_xlabel("UTC")

    def save(fig, fid, name):
        saved.extend(figio.save(fig, fig_dir / f"{fid}_P3_03_{name}", fmts, dpi))
        plt.close(fig)
        ctx.log(f"figure {fid}_P3_03_{name}.{fmts[0]}")

    tag = f"{y}_DOY{ws.compact_days(doys)}{figio.range_tag(rng)}"
    ok = Q.in_span == 1 if "in_span" in Q else pd.Series(True, index=Q.index)
    # v0.22.11 (COTE 2014): zero line, significantly negative points marked, days with M4 not usable shaded, and the
    # option to clip at 0 for display (default off - the values are drawn as they are)
    from .. import negflag
    clip = bool(ctx.options("P3_03_T").get("clip_zero", False))

    def disp(v):
        v = np.asarray(v, float)
        return np.maximum(v, 0.0) if clip else v
    bad4 = []
    try:
        from .. import dayhealth
        H = dayhealth.table(root, y)
        bad4 = [int(d) for d in dayhealth.bad_days(H, "M4").doy if int(d) in set(doys)]
    except Exception:                                          # noqa: BLE001 - a figure must not stop for this
        pass
    if clip:
        ctx.log("time-series figures: VEq / E4 below 0 drawn at 0 (option clip_zero; the product files are unchanged)")

    def marks(ax, t=None, v=None, sd=None, what="VEq M4"):
        ax.axhline(0, color="k", lw=0.7, zorder=1)
        for i, d in enumerate(bad4):
            t0 = (pd.Timestamp(f"{y}-01-01") + pd.Timedelta(days=d - 1) - pd.Timestamp(storm.GPS0)).total_seconds()
            a, b = tx(pd.Series([t0, t0 + 86400.0]))
            ax.axvspan(a, b, color="0.6", alpha=0.18, lw=0, zorder=0,
                       label="M4 not usable (day_health)" if i == 0 else None)
        if v is not None:
            f = negflag.flags(v, sd)
            k = f == 2
            if k.any():
                ax.scatter(tx(pd.Series(np.asarray(t, float)[k])), disp(np.asarray(v, float)[k]), marker="v", s=16,
                           color="#d7191c", zorder=5, label=f"{what} significantly negative (v + 2 sdtot < 0)")
    if ctx.wants_figure("FT1"):
        fig, ax = plt.subplots(figsize=(12, 4.4))
        if "sdtot_M4_mslm" in Q and Q.veq_M4_mslm.notna().any():
            t, v, s = _gaps(Q.t_gps[ok], Q.veq_M4_mslm[ok], Q.sdtot_M4_mslm[ok])
            ax.fill_between(tx(t), disp(v - s), disp(v + s), color="#1e5a8a", alpha=0.15, lw=0,
                            label="M4 MSLM ± sdtot")
        for col, lab, colr in VEQ_MODELS:
            if col in Q and Q[col].notna().any():
                t, v = _gaps(Q.t_gps[ok], Q[col][ok])
                ax.plot(tx(t), disp(v), lw=1.4 if col == "veq_M4_mslm" else 0.9, color=colr, label=lab,
                        zorder=3 if col == "veq_M4_mslm" else 2)
        if "veq_M4_mslm" in Q:
            marks(ax, Q.t_gps[ok], Q.veq_M4_mslm[ok], Q.sdtot_M4_mslm[ok] if "sdtot_M4_mslm" in Q else None)
        else:
            marks(ax)
        if "gim" in Q and Q.gim.notna().any():
            t, v = _gaps(Q.t_gps, Q.gim)
            ax.plot(tx(t), v, color="k", lw=0.9, ls="--", label="CODE GIM")
        ax.set_ylabel("VTEC (TECU)")
        ax.legend(ncol=4, fontsize=8, loc="upper left")
        axis(ax)
        ax.set_title(f"{site}: vertical equivalent TEC above the station, {span}", fontsize=10)
        save(fig, "FT1", f"veq_models_{tag}")
    if ctx.wants_figure("FT2"):
        S = []
        for d in doys:
            f = fin / f"{site}_{y}{d:03d}_vtec.csv.gz"
            if not f.exists():
                continue
            V = in_range(pd.read_csv(f, usecols=lambda c: c in ("t_gps", "sv", "vtec_M4_mslm", "in_fit", "used_M4")), rng)
            V = V[kept(V)].dropna(subset=["vtec_M4_mslm"])
            S.append(V.assign(t5=(V.t_gps // 300) * 300 + 150).groupby(["sv", "t5"]).vtec_M4_mslm.mean().reset_index())
        if S:
            S = pd.concat(S, ignore_index=True)
            fig, ax = plt.subplots(figsize=(12, 4.6))
            cmapG, cmapR = plt.get_cmap("Blues"), plt.get_cmap("Reds")
            svs = sorted(S.sv.unique())
            nG = max(1, sum(s.startswith("G") for s in svs)); nR = max(1, len(svs) - nG)
            iG = iR = 0
            for sv in svs:
                k = S[S.sv == sv]
                if sv.startswith("G"):
                    c = cmapG(0.4 + 0.55 * iG / nG); iG += 1
                else:
                    c = cmapR(0.4 + 0.55 * iR / nR); iR += 1
                ax.scatter(tx(k.t5), disp(k.vtec_M4_mslm), s=1.0 if long else 2.0, color=c, lw=0, rasterized=True)
            t, v = _gaps(Q.t_gps[ok], Q.veq_M4_mslm[ok])
            ax.plot(tx(t), disp(v), color="k", lw=1.0, label="VEq M4 MSLM")
            marks(ax, Q.t_gps[ok], Q.veq_M4_mslm[ok], Q.sdtot_M4_mslm[ok] if "sdtot_M4_mslm" in Q else None)
            ax.scatter([], [], color=cmapG(0.75), s=12, label="GPS satellites")
            ax.scatter([], [], color=cmapR(0.75), s=12, label="GLONASS satellites")
            ax.legend(fontsize=8, loc="upper left")
            ax.set_ylabel("VTEC M4 MSLM (TECU)")
            axis(ax)
            ax.set_title(f"{site}: VTEC per satellite at the pierce points (5-min means, rows kept by the fit), {span}",
                         fontsize=10)
            save(fig, "FT2", f"vtec_satellites_{tag}")
    if ctx.wants_figure("FT3"):
        E = [e for d in doys if (e := read_e4(fin, site, y, d)) is not None]
        if E:
            E = in_range(pd.concat(E, ignore_index=True), rng).sort_values("t_gps")
            fig, ax = plt.subplots(figsize=(12, 4.2))
            if "sdtot_E4" in E:
                t, v, s = _gaps(E.t_gps, E.veq_E4, E.sdtot_E4, gap_s=120)
                ax.fill_between(tx(t), disp(v - s), disp(v + s), color="#7b3294", alpha=0.15, lw=0,
                                label="E4 ± sdtot")
            t, v = _gaps(E.t_gps, E.veq_E4, gap_s=120)
            ax.plot(tx(t), disp(v), color="#7b3294", lw=0.6, label="E4 (30 s)")
            t, v = _gaps(Q.t_gps[ok], Q.veq_M4_mslm[ok])
            ax.plot(tx(t), disp(v), color="k", lw=1.0, label="VEq M4 MSLM (5 min)")
            marks(ax, E.t_gps, E.veq_E4, E.sdtot_E4 if "sdtot_E4" in E else (E.sd_E4 if "sd_E4" in E else None),
                  "E4")
            ax.legend(fontsize=8, loc="upper left")
            ax.set_ylabel("VTEC (TECU)")
            axis(ax)
            ax.set_title(f"{site}: storm-resolving VEq E4 every 30 s, {span}", fontsize=10)
            save(fig, "FT3", f"e4_30s_{tag}")
        else:
            ctx.log("FT3 not made: no E4 files (tick the E4 model in 4.3 Models)")
    if ctx.wants_figure("FT4"):
        R = [r for d in doys if (r := read_roti(root, y, d)) is not None]
        if R:
            R = in_range(pd.concat(R, ignore_index=True), rng).sort_values("t_gps")
            fig, ax = plt.subplots(figsize=(12, 3.8))
            t, a, b = _gaps(R.t_gps + 150, R.roti_median, R.roti_p90, gap_s=600)
            ax.plot(tx(t), b, color="#c77700", lw=0.9, label="ROTI p90 over satellites")
            ax.plot(tx(t), a, color="k", lw=0.9, label="ROTI median")
            ax.set_ylabel("ROTI (TECU/min)")
            a2 = ax.twinx()
            t, n = _gaps(R.t_gps + 150, R.roti_n_sat, gap_s=600)
            a2.plot(tx(t), n, color="0.6", lw=0.6)
            a2.set_ylabel("satellites with ROTI", color="0.45")
            ax.legend(fontsize=8, loc="upper left")
            axis(ax)
            ax.set_title(f"{site}: ROTI (5 min) over the satellites, {span}", fontsize=10)
            save(fig, "FT4", f"roti_{tag}")
        else:
            ctx.log("FT4 not made: no ROTI files (tick the ROTI goal in 4.1 Analyses)")
    return {"days": len(doys), "figures": len(saved)}
