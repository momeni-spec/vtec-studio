"""P3_05_E - offset of the product from the CODE GIM by elevation: mapping or level? (v0.21.12)

Asked after the TRO1 2024 run (M4 - GIM about +3 TECU in June-July). A daily mean offset from the GIM can come from
  (a) the LEVEL - the common satellite/receiver bias level of the single-station fit (the same at every elevation), or
  (b) the MAPPING - a single-layer height that does not fit the real ionosphere (the error grows with the slant
      factor M, i.e. at low elevation), or
  (c) horizontal structure - the low rays pierce far from the station (north / south of it), where the GIM and our
      rays see different TEC.
For every ray of the delivered product (FINAL vtec files, used_M4 = 1, every `step_s` seconds) the CODE GIM is
interpolated at the same MSLM pierce point and epoch (rotated maps, as P3_02 Cell 1 / P3_05 Cell 2):
d = vtec_M4_mslm - GIM. Per month: mean d in elevation bins, for the rays north and south of the station, and the
least-squares split d = a + b (M - 1) (a = offset at the zenith = level part; b (M - 1) = part that grows with the
slant factor = mapping part). Nothing is re-fitted: the M4 biases stay as delivered.
Outputs (outputs/P3_05): gim_offset_by_elevation_<year>.csv (month x bin x side), gim_offset_mapping_split_<year>.csv
(month: a, b, terms), elev/elev_<year><doy>.csv (per day, restartable, keyed to the input files); figure F05.
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

from .. import figio, legacy, workspace as ws
from ..registry import implements

R_E, H_MSLM, ALPHA = 6371.0, 506.7, 0.9782             # CODE modified single-layer mapping (as the product)
COLS = ["t_gps", "el", "az", "used_M4", "vtec_M4_mslm", "lat_ipp_mslm", "lon_ipp_mslm"]
SIG_VERSION = "1"


def mslm_factor(el_deg):
    """Slant factor M = STEC / VTEC of the MSLM geometry."""
    z = np.radians(90.0 - np.asarray(el_deg, float))
    s = R_E / (R_E + H_MSLM) * np.sin(ALPHA * z)
    return 1.0 / np.sqrt(1.0 - s ** 2)


def bin_edges(text) -> list[float]:
    e = sorted({float(x) for x in str(text).replace(";", ",").split(",") if x.strip()})
    if len(e) < 2:
        raise ValueError("elevation bins: give at least two edges, e.g. 10,15,20,30,45,60,90")
    return e


def gim_file(folder, year: int, doy: int):
    import re
    if folder is None or not folder.exists():
        return None
    pats = (re.compile(rf"{year}{doy:03d}0000", re.I), re.compile(rf"^cod[eg]{doy:03d}0\.{year % 100:02d}i", re.I))
    return next((p for p in sorted(folder.iterdir()) if any(r.search(p.name) for r in pats)), None)


def day_rows(V: pd.DataFrame, gim: np.ndarray, edges: list[float]) -> pd.DataFrame:
    """Sums per elevation bin and side (N / S of the station) of one day: n, sum d, sum d^2, and the normal-equation
    sums of d = a + b (M - 1)."""
    d = V.vtec_M4_mslm.to_numpy(float) - gim
    el = V.el.to_numpy(float)
    ok = np.isfinite(d) & (el >= edges[0]) & (el <= edges[-1])
    if not ok.any():
        return pd.DataFrame()
    d, el = d[ok], el[ok]
    side = np.where(np.cos(np.radians(V.az.to_numpy(float)[ok])) >= 0, "N", "S")
    x = mslm_factor(el) - 1.0
    k = np.clip(np.searchsorted(edges, el, side="right") - 1, 0, len(edges) - 2)
    T = pd.DataFrame({"bin": k, "side": side, "d": d, "d2": d * d, "x": x, "xx": x * x, "xd": x * d})
    G = T.groupby(["bin", "side"]).agg(n=("d", "size"), sd=("d", "sum"), sd2=("d2", "sum"), sx=("x", "sum"),
                                       sxx=("xx", "sum"), sxd=("xd", "sum")).reset_index()
    G["el_lo"] = [edges[i] for i in G["bin"]]
    G["el_hi"] = [edges[i + 1] for i in G["bin"]]
    return G


def split(g: pd.DataFrame) -> dict:
    """Least squares d = a + b x (x = M - 1) from summed normal equations."""
    n, sx, sxx, sd, sxd = (float(g[c].sum()) for c in ("n", "sx", "sxx", "sd", "sxd"))
    det = n * sxx - sx * sx
    if n < 20 or det <= 1e-9 * max(n * n, 1.0):
        return {"n": int(n), "a": np.nan, "b": np.nan}
    b = (n * sxd - sx * sd) / det
    return {"n": int(n), "a": (sd - b * sx) / n, "b": b, "x_mean": sx / n, "d_mean": sd / n}


@implements("P3_05_E")
def offset_by_elevation(ctx):
    o = ctx.options("P3_05_E")
    edges = bin_edges(o.get("el_bins", "10,15,20,30,45,60,90"))
    step_s = int(o.get("step_s", 300) or 300)
    site, y = ctx.recipe.site.upper(), ctx.years()[0]
    root = ctx.year_root(y)
    fin, out = root / "outputs" / "FINAL", root / "outputs" / "P3_05"
    cache = out / "elev"
    cache.mkdir(parents=True, exist_ok=True)
    from .cells import gim_folder
    gdir = gim_folder(ctx, y)
    if gdir is None:
        raise RuntimeError("no CODE GIM folder found for this data (1 Project: GIM folder, or 2 Global data)")
    ionex, = legacy.load("ionex")
    parts, nnew, miss = [], 0, []
    doys = ws.doys_of(ctx.recipe, y)
    for i, d in enumerate(doys):
        if ctx.cancel.is_set():
            break
        fv, fg = fin / f"{site}_{y}{d:03d}_vtec.csv.gz", gim_file(gdir, y, d)
        if not fv.exists() or fg is None:
            miss.append(d)
            continue
        sig = ws.h(SIG_VERSION, edges, step_s, ws.file_sig(fv), ws.file_sig(fg))   # cache keyed to inputs + options
        fc = cache / f"elev_{y}{d:03d}.csv"
        G = None
        if fc.exists():
            try:
                G = pd.read_csv(fc)
                if "sig" not in G or str(G.sig.iloc[0]) != sig:
                    G = None
            except (OSError, ValueError, IndexError):
                G = None
        if G is None:
            V = pd.read_csv(fv, usecols=lambda c: c in COLS)
            if not set(COLS) <= set(V):
                raise RuntimeError(f"{fv.name}: columns {sorted(set(COLS) - set(V))} missing (export of an old version?)")
            V = V[(V.used_M4 == 1) & V.vtec_M4_mslm.notna() & V.lat_ipp_mslm.notna()
                  & (V.t_gps.round().astype("int64") % step_s == 0)]
            ix = ionex.read_ionex(fg)
            g = ionex.interp(ix, V.t_gps.to_numpy(float), V.lat_ipp_mslm.to_numpy(float),
                             V.lon_ipp_mslm.to_numpy(float), "tec", True)
            G = day_rows(V, g, edges)
            if G.empty:
                miss.append(d)
                continue
            G.insert(0, "doy", d)
            G["sig"] = sig
            G.to_csv(fc, index=False, float_format="%.6g")
            nnew += 1
        parts.append(G)
        if (i + 1) % 60 == 0:
            ctx.progress((i + 1) / len(doys), f"DOY {d:03d}")
    if not parts:
        raise RuntimeError("no day with a product file and a GIM file")
    A = pd.concat(parts, ignore_index=True)
    A["month"] = pd.to_datetime([ws.day_date(y, int(d)) for d in A.doy]).month
    ctx.log(f"{A.doy.nunique()} days ({nnew} computed, {A.doy.nunique() - nnew} from the cache keyed to their files)"
            + (f"; without product or GIM: {len(miss)} days" if miss else ""))
    # month x elevation bin x side
    rows = []
    for (m, b, s), g in A.groupby(["month", "bin", "side"]):
        n = g.n.sum()
        mu = g.sd.sum() / n
        rows.append({"month": m, "el_lo": edges[b], "el_hi": edges[b + 1], "side": s, "n": int(n), "mean": mu,
                     "rms": math.sqrt(g.sd2.sum() / n)})
    for (m, b), g in A.groupby(["month", "bin"]):
        n = g.n.sum()
        rows.append({"month": m, "el_lo": edges[b], "el_hi": edges[b + 1], "side": "all", "n": int(n),
                     "mean": g.sd.sum() / n, "rms": math.sqrt(g.sd2.sum() / n)})
    B = pd.DataFrame(rows).sort_values(["month", "side", "el_lo"])
    B.round(4).to_csv(out / f"gim_offset_by_elevation_{y}.csv", index=False)
    # month: level / mapping split; north - south at low elevation
    x15 = float(mslm_factor(15.0) - 1.0)
    low_hi = min(30.0, edges[-1])
    S = []
    for m, g in A.groupby("month"):
        r = {"month": int(m), "days": int(g.doy.nunique()), **split(g)}
        r["mean_offset"] = r.pop("d_mean", np.nan)
        r["level_a"] = r.pop("a")
        r["mapping_b"] = r.pop("b")
        r["mapping_part_mean"] = r["mapping_b"] * r.get("x_mean", np.nan)
        r["mapping_part_el15"] = r["mapping_b"] * x15
        lo = g[g.el_hi <= low_hi]
        nN, nS = lo[lo.side == "N"].n.sum(), lo[lo.side == "S"].n.sum()
        r["low_el_N"] = lo[lo.side == "N"].sd.sum() / nN if nN else np.nan
        r["low_el_S"] = lo[lo.side == "S"].sd.sum() / nS if nS else np.nan
        r["low_el_N_minus_S"] = r["low_el_N"] - r["low_el_S"]
        r["share_N_low_pct"] = 100.0 * nN / max(1, nN + nS)
        S.append(r)
    M = pd.DataFrame(S)
    tot = split(A)
    M.round(4).to_csv(out / f"gim_offset_mapping_split_{y}.csv", index=False)
    ctx.log(f"d = vtec_M4_mslm - GIM at the same pierce point (every {step_s} s, el {edges[0]:g}-{edges[-1]:g} deg). "
            f"Whole period: mean {tot.get('d_mean', np.nan):+.2f} TECU = level a {tot['a']:+.2f} (zenith) + mapping "
            f"b (M-1) {tot['b'] * tot.get('x_mean', np.nan):+.2f} (b = {tot['b']:+.2f} TECU per unit of M - 1; "
            f"at 15 deg el {tot['b'] * x15:+.2f})")
    for r in M.itertuples():
        ctx.log(f"  month {r.month:2d}: mean {r.mean_offset:+.2f} = level {r.level_a:+.2f} + mapping "
                f"{r.mapping_part_mean:+.2f} (at 15 deg {r.mapping_part_el15:+.2f}); el < {low_hi:g} deg north "
                f"{r.low_el_N:+.2f} / south {r.low_el_S:+.2f} ({r.share_N_low_pct:.0f} % of the low rays north)")
    verdict = {}
    hi = M.sort_values("mean_offset", key=lambda s: s.abs(), ascending=False).head(2)
    for r in hi.itertuples():
        lv, mp, ns = abs(r.level_a), abs(r.mapping_part_mean), abs(r.low_el_N_minus_S)
        kind = ("mostly MAPPING (grows with the slant factor)" if mp > 1.5 * lv else
                "mostly LEVEL (the same at every elevation)" if lv > 1.5 * mp else "level and mapping together")
        if np.isfinite(ns) and ns > max(lv, mp):
            kind += "; the low rays north and south differ more than that: horizontal structure (GIM vs rays) too"
        verdict[int(r.month)] = kind
        ctx.log(f"VERDICT month {r.month}: offset {r.mean_offset:+.2f} TECU - {kind}.")
    (out / f"gim_offset_elevation_summary_{y}.json").write_text(json.dumps(
        {"edges": edges, "step_s": step_s, "period": {k: (None if not np.isfinite(v) else round(float(v), 4))
                                                       for k, v in tot.items()}, "verdict": verdict},
        indent=1), encoding="utf-8")
    nfig = 0
    if ctx.wants_figure("F05"):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.colors import TwoSlopeNorm
        fig, axs = plt.subplots(1, 2, figsize=(13.5, 4.8), gridspec_kw={"width_ratios": [1.15, 1]})
        P = B[B.side == "all"].pivot_table(index="el_lo", columns="month", values="mean").reindex(
            index=edges[:-1], columns=range(1, 13))
        lim = max(1.0, float(np.nanpercentile(np.abs(P.to_numpy(float)), 98))) if P.notna().any().any() else 1.0
        ax = axs[0]
        pc = ax.pcolormesh(np.arange(0.5, 13.5), edges, P.to_numpy(float),
                           cmap="RdBu_r", norm=TwoSlopeNorm(0, -lim, lim), shading="flat")
        fig.colorbar(pc, ax=ax, pad=0.01, label="mean VTEC M4 - GIM (TECU)")
        ax.set_xlabel("month")
        ax.set_ylabel("elevation (deg)")
        ax.set_xticks(range(1, 13))
        ax.set_yticks(edges)
        ax.set_title("(a) mean offset by month and elevation", fontsize=10)
        ax = axs[1]
        ax.plot(M.month, M.mean_offset, "ko-", lw=1.4, label="mean offset")
        ax.plot(M.month, M.level_a, "s-", c="tab:blue", label="level part a (zenith)")
        ax.plot(M.month, M.mapping_part_mean, "^-", c="tab:red", label="mapping part b(M-1), mean ray")
        ax.plot(M.month, M.mapping_part_el15, "^--", c="tab:red", alpha=0.5, label="mapping part at 15 deg")
        ax.plot(M.month, M.low_el_N_minus_S, "d:", c="tab:green", label=f"el < {low_hi:g} deg: north - south")
        ax.axhline(0, c="0.5", lw=0.7)
        ax.set_xticks(range(1, 13))
        ax.set_xlabel("month")
        ax.set_ylabel("TECU")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7)
        ax.set_title("(b) level vs mapping split, d = a + b (M - 1)", fontsize=10)
        fig.suptitle(f"F05 - {site} {y}: offset of the product (M4, MSLM) from the CODE GIM by elevation - "
                     "level or mapping?", fontsize=11)
        fig.tight_layout()
        fdir = root / "outputs" / "FIGURES"
        figio.save(fig, fdir / f"F05_P3_05_gim_offset_elevation_{y}", figio.formats(ctx.recipe),
                   int(ctx.recipe.dpi or 300))
        plt.close(fig)
        nfig = 1
        ctx.log(f"figure F05_P3_05_gim_offset_elevation_{y}")
    return {"days": int(A.doy.nunique()), "figures": nfig}
