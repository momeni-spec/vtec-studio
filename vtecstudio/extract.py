"""Extract a period from finished results - figures and CSV files for any time span, nothing recomputed.

Run a long period once (e.g. a whole year); afterwards choose any span inside it (a storm, a week, some hours) and get
  - the time series FT1-FT4 (VEq of every model with the GIM, VTEC per satellite, E4 every 30 s, ROTI),
  - single CSV files (VEq of every model with date columns, E4 every 30 s, per-satellite VTEC long / wide),
  - copies of the daily product files of the days touched (FINAL/<SITE>_<year><doy>_vtec.csv.gz, _veq.csv),
  - analyses of the span (option): every per-day table of the results cut to the days of the span (TABLES/, same
    sub-folders; daily summary, quality flags, GIM comparison, M4 status, ROTI per day, receiver DCB, shell height,
    arcs / slips per satellite, diurnal double maxima ...) with their means over the span (span_means.csv); the
    product against the GIM epoch by epoch inside the span (gim_span_daily.csv, figure EX1); the ROTI figures FR1-FR6
    of the span from the saved ROT / ROTI files.
They are written to <results folder>/EXTRACTS/<start>_<end>/ (a second extract of the same span gets _2, _3 ...);
the results themselves are not changed.
Reads only what the layer-3 run delivered (outputs/FINAL, the ROTI files): nothing is computed again.
"""
from __future__ import annotations

import json
import shutil
import threading
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import figio
from .recipe import Recipe


def finished_runs(results: str | Path, site: str = "") -> list[Path]:
    """Result folders <SITE>_<year>_DOY... that hold a final product (newest first)."""
    out = Path(results or ".")
    if not out.exists():
        return []
    runs = [p for p in out.glob(f"{site.upper()}_*_DOY*" if site else "*_*_DOY*") if p.is_dir()
            and list((p / "outputs" / "FINAL").glob("*_daily_summary.csv"))]
    return sorted(runs, key=lambda p: p.stat().st_mtime, reverse=True)


def run_recipe(root: Path) -> Recipe:
    """The recipe of the newest run that wrote into this results folder."""
    recs = sorted((root / "runs").glob("*/recipe.json"))
    if not recs:
        raise FileNotFoundError(f"no recipe.json under {root / 'runs'}")
    return Recipe.load(recs[-1])


def span_of(root: Path) -> tuple[datetime, datetime]:
    """First and last day (UTC) with a product file in this results folder."""
    r = run_recipe(root)
    site = r.site.upper()
    days = []
    for f in (root / "outputs" / "FINAL").glob(f"{site}_*_veq.csv"):
        s = f.name[len(site) + 1:len(site) + 8]
        if s.isdigit():
            days.append(datetime.strptime(s, "%Y%j"))
    if not days:
        raise FileNotFoundError("no daily product files in FINAL")
    return min(days), max(days) + timedelta(days=1)


class _Ctx:
    """The few things the single-file and time-series steps need from a run context."""

    def __init__(self, recipe: Recipe, root: Path, out: Path, opts: dict, log, prog, cancel):
        self.recipe, self.root, self._opts = recipe, root, opts
        self.single_dir, self.fig_dir = out / "CSV", out / "FIGURES"
        self._log, self._prog = log, prog
        self.cancel = cancel or threading.Event()

    def years(self):
        return [self.recipe.dates()[0].year]

    def year_root(self, y):
        return self.root

    def options(self, sid):
        return self._opts.get(sid, {})

    def wants_figure(self, fid):
        return True

    def log(self, msg):
        self._log(msg)

    def progress(self, f, m=""):
        self._prog(f, m)


SKIP_DIRS = {"days", "decoded", "SINGLE", "HIGHRATE", "m4", "scan", "logs", "FIGURES", "EXTRACTS", "STORM", "ROTI"}


def _span_tables(root: Path, out: Path, doys: list[int], log) -> int:
    """Every per-day table (a 'doy' column) of the results, cut to the days of the span; their means."""
    o = root / "outputs"
    means, n = [], 0
    for f in sorted(o.rglob("*.csv")) + sorted(o.rglob("*.csv.gz")):
        rel = f.relative_to(o)
        if SKIP_DIRS & set(rel.parts[:-1]) or f.name.endswith(("_vtec.csv.gz", "_veq.csv")):
            continue
        try:
            head = pd.read_csv(f, nrows=2)
        except Exception:                                    # noqa: BLE001
            continue
        if "doy" not in head.columns:
            continue
        T = pd.read_csv(f)
        S = T[pd.to_numeric(T.doy, errors="coerce").isin(doys)]
        if not len(S):
            continue
        dst = out / "TABLES" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        S.to_csv(dst, index=False)
        n += 1
        num = S.drop(columns=["doy"]).select_dtypes("number")
        if len(num.columns):
            m = num.mean().to_frame("mean").T
            means.append(m.assign(table=str(rel), rows=len(S)))
    if means:
        M = pd.concat(means, ignore_index=True)
        M = M[["table", "rows"] + [c for c in M.columns if c not in ("table", "rows")]]
        M.to_csv(out / "TABLES" / "span_means.csv", index=False, float_format="%.4f")
    log(f"{n} per-day tables cut to the {len(doys)} days of the span -> TABLES (means: TABLES/span_means.csv)")
    return n


def _span_gim(root: Path, out: Path, site: str, y: int, doys: list[int], a, b, log) -> None:
    """Product - GIM inside the span (5-min epochs): per day mean / RMS per model, and figure EX1."""
    from .steps import p_single
    rows = []
    for d in doys:
        Q = p_single.read_veq(root / "outputs" / "FINAL", site, y, d)
        if Q is None or "gim" not in Q:
            continue
        Q = p_single.in_range(Q, (a, b))
        if "in_span" in Q:
            Q = Q[Q.in_span.astype(bool)]
        for c in [c for c in Q.columns if c.startswith("veq_") and not c.endswith("_cont")]:
            dd = (Q[c] - Q.gim).dropna()
            if len(dd):
                rows.append({"doy": d, "model": c[4:], "n": len(dd), "mean_minus_gim": dd.mean(),
                             "rms_minus_gim": float(np.sqrt((dd ** 2).mean())), "veq_mean": Q[c].mean(),
                             "gim_mean": Q.gim.mean()})
    if not rows:
        log("no GIM comparison: the product files have no GIM column")
        return
    G = pd.DataFrame(rows)
    (out / "TABLES").mkdir(parents=True, exist_ok=True)
    G.to_csv(out / "TABLES" / "gim_span_daily.csv", index=False, float_format="%.4f")
    S = G.groupby("model").apply(lambda g: pd.Series({"days": g.doy.nunique(), "epochs": g.n.sum(),
                                                       "mean_minus_gim": np.average(g.mean_minus_gim, weights=g.n),
                                                       "rms_minus_gim": float(np.sqrt(np.average(
                                                           g.rms_minus_gim ** 2, weights=g.n)))}),
                                 include_groups=False).reset_index()
    S.to_csv(out / "TABLES" / "gim_span_summary.csv", index=False, float_format="%.4f")
    log("product - GIM inside the span: " + ", ".join(f"{r.model} {r.mean_minus_gim:+.2f} / RMS {r.rms_minus_gim:.2f}"
                                                      for r in S.itertuples()) + " TECU")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    for m, g in G.groupby("model"):
        ax[0].plot(g.doy, g.mean_minus_gim, "o-", ms=3, label=m)
        ax[1].plot(g.doy, g.rms_minus_gim, "o-", ms=3, label=m)
    ax[0].axhline(0, color="k", lw=0.6)
    ax[0].set_ylabel("mean (product - GIM), TECU"); ax[1].set_ylabel("RMS (product - GIM), TECU")
    ax[1].set_xlabel("day of year"); ax[0].legend(fontsize=7, ncol=3); [x.grid(alpha=0.3) for x in ax]
    ax[0].set_title(f"{site}: product against the CODE GIM, {a:%Y-%m-%d %H:%M} - {b:%Y-%m-%d %H:%M} UTC", fontsize=10)
    (out / "FIGURES").mkdir(parents=True, exist_ok=True)
    figio.save(fig, out / "FIGURES" / f"EX1_gim_span_{a:%Y%m%dT%H%M}-{b:%Y%m%dT%H%M}", ["jpg"], 200)
    plt.close(fig)


def _span_roti(ctx, root: Path, out: Path, y: int, doys: list[int], log) -> None:
    """ROTI figures FR1-FR6 of the span from the saved ROTI / ROT files (nothing recomputed)."""
    from .steps import p_roti
    rd = root / "outputs" / "ROTI"
    if not rd.exists():
        log("no ROTI files in these results (the ROTI goal did not run) - no ROTI figures")
        return
    R = []
    for d in doys:
        fs = sorted(rd.glob(f"roti_5min_{y}{d:03d}.csv.gz")) or sorted(rd.glob(f"roti_*min*_{y}{d:03d}.csv.gz"))
        if fs:
            R.append(pd.read_csv(fs[0]).assign(doy=d))
    if not R:
        log("no ROTI files for these days")
        return
    R = pd.concat(R, ignore_index=True)
    D = R.groupby("doy").roti.agg(roti_median="median", roti_p90=lambda v: v.quantile(0.9)).reset_index()
    thr = 0.5
    tf = sorted(rd.glob(f"roti_threshold_{y}.txt"))
    if tf:
        try:
            thr = float(tf[0].read_text(encoding="utf-8").split()[0])
        except ValueError:
            pass
    veq = []
    for d in D.doy:
        f = root / "outputs" / "FINAL" / f"{ctx.recipe.site.upper()}_{y}{d:03d}_veq.csv"
        veq.append(pd.read_csv(f, usecols=["veq_M4_mslm"]).veq_M4_mslm.mean() if f.exists() else np.nan)
    D["veq_mean"] = veq
    D["share_above_thr_pct"] = D.doy.map(R.groupby("doy").roti.apply(lambda v: 100 * (v > thr).mean()))
    (out / "TABLES").mkdir(parents=True, exist_ok=True)
    D.to_csv(out / "TABLES" / "roti_span_daily.csv", index=False, float_format="%.4f")
    p_roti._figures(ctx, R, D, y, ctx.recipe.site.upper(), thr, 20.0, out / "FIGURES", rd, doys)


def unique_dir(base: Path) -> Path:
    """base, or base_2, base_3 ... - an extract never replaces an earlier one."""
    if not base.exists():
        return base
    k = 2
    while base.with_name(f"{base.name}_{k}").exists():
        k += 1
    return base.with_name(f"{base.name}_{k}")


def extract(root: str | Path, start: str, end: str, figures: bool = True, csv: bool = True,
            satellites: str = "wide", daily_copies: bool = False, time_scale: str = "UTC",
            log=print, prog=lambda f, m="": None, cancel=None, analyses: bool = True) -> Path:
    """Figures and CSV files of [start, end) (UTC, 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM') from a finished results
    folder, into <root>/EXTRACTS/<start>_<end>. Returns that folder."""
    from .steps import p_single
    root = Path(root)
    import os
    from . import provenance
    os.environ["VTEC_RESULTS_ROOT"] = str(root.parent)
    provenance.reset()
    r0 = run_recipe(root)
    a, b = figio.parse_time(start), figio.parse_time(end)
    if a is None or b is None or b <= a:
        raise ValueError("give a start and an end (UTC), the end after the start")
    s0, s1 = span_of(root)
    a, b = max(a, s0), min(b, s1)
    if b <= a:
        raise ValueError(f"the span is outside the results ({s0:%Y-%m-%d} - {s1 - timedelta(days=1):%Y-%m-%d})")
    if a.year != (b - timedelta(seconds=1)).year:
        raise ValueError("the span crosses a year end: extract each year separately (one results folder per year)")
    days = sorted({(a + timedelta(days=i)).date() for i in range((b - a).days + 1) if a + timedelta(days=i) < b})
    rec = replace(r0, plot_from=f"{a:%Y-%m-%d %H:%M}", plot_to=f"{b:%Y-%m-%d %H:%M}", years=[a.year],
                  doy_ranges=f"{days[0].timetuple().tm_yday}-{days[-1].timetuple().tm_yday}", date_from="",
                  date_to="", months=list(range(1, 13)), days="all")
    out = unique_dir(root / "EXTRACTS" / f"{a:%Y%m%dT%H%M}_{b:%Y%m%dT%H%M}")
    out.mkdir(parents=True, exist_ok=True)
    opts = {"P3_03_S": {"range": "display", "veq": True, "e4": True, "roti": True, "satellites": satellites,
                        "time_scale": time_scale, "compress_satellites": True}}
    ctx = _Ctx(rec, root, out, opts, log, prog, cancel)
    log(f"Extract {a:%Y-%m-%d %H:%M} - {b:%Y-%m-%d %H:%M} UTC from {root.name} -> {out}")
    if csv:
        prog(0.05, "single CSV files")
        p_single.single_csv(ctx)
    if figures:
        prog(0.6, "time series figures")
        p_single.time_series(ctx)
    if analyses:
        doys = [d.timetuple().tm_yday for d in days]
        prog(0.75, "analyses of the span")
        _span_tables(root, out, doys, log)
        _span_gim(root, out, r0.site.upper(), a.year, doys, a, b, log)
        _span_roti(ctx, root, out, a.year, doys, log)
    if daily_copies:
        dst = out / "DAILY"
        dst.mkdir(exist_ok=True)
        site = r0.site.upper()
        n = 0
        for d in days:
            for f in (root / "outputs" / "FINAL").glob(f"{site}_{d:%Y}{d.timetuple().tm_yday:03d}_*"):
                shutil.copy2(f, dst / f.name)
                n += 1
        log(f"{n} daily product files copied to {dst}")
    (out / "extract.json").write_text(json.dumps({"results": str(root), "start": f"{a:%Y-%m-%d %H:%M}",
                                                  "end": f"{b:%Y-%m-%d %H:%M}", "figures": figures, "csv": csv,
                                                  "satellites": satellites, "daily_copies": daily_copies, "analyses": analyses,
                                                  "time_scale": time_scale}, indent=1), encoding="utf-8")
    prog(1.0, "done")
    log(f"Extract done: {out}")
    return out
