"""pubfig.py - publication-figure helpers shared by the figure cells (PUBLICATION_FIGURES_PLAN.md). COTE 2024.

v1.0 (P2_01 Cell 5, 2026-11-21). matplotlib only.
  style()                         compact journal style (serif-free, 9 pt, inward ticks, light grid)
  save(fig, name, fig_dir, dpi=300, formats=("png", "pdf"))
                                  writes <fig_dir>/<name>.<fmt>; returns the list of paths
  sv_colors(svs)                  stable colour per satellite (tab20 cycle, GPS and GLONASS separately)
  gap_nan(t, y, max_gap)          insert NaN where consecutive t differ by > max_gap (lines break at gaps)
  hours(t_gps, t0)                GPS seconds -> hours since t0
  lt_axis(ax, lon_deg)            secondary top axis with mean local time (h) = UT + lon/15 (mod 24)
  stats_box(ax, text, loc)        small text box with statistics inside the panel
"""
from pathlib import Path

import numpy as np

__version__ = "1.0 (P2_01 Cell 5)"


def style():
    import matplotlib as mpl
    mpl.rcParams.update({
        "font.size": 9, "axes.titlesize": 9.5, "axes.labelsize": 9, "legend.fontsize": 7.5,
        "xtick.direction": "in", "ytick.direction": "in", "xtick.top": False, "ytick.right": True,
        "axes.grid": True, "grid.alpha": 0.3, "grid.linestyle": ":", "savefig.bbox": "tight",
        "figure.dpi": 100, "lines.linewidth": 1.0})


def save(fig, name, fig_dir, dpi=300, formats=("png", "pdf")):
    d = Path(fig_dir)
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for f in formats:
        p = d / f"{name}.{f}"
        fig.savefig(p, dpi=dpi, bbox_inches="tight")
        out.append(p)
    return out


def sv_colors(svs):
    import matplotlib.pyplot as plt
    cmap = plt.get_cmap("tab20")
    out = {}
    for s in ("G", "R", "E", "C"):
        lst = sorted(v for v in set(svs) if str(v).startswith(s))
        for i, v in enumerate(lst):
            out[v] = cmap(i % 20)
    return out


def gap_nan(t, y, max_gap):
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    if len(t) < 2:
        return t, y
    br = np.where(np.diff(t) > max_gap)[0]
    return np.insert(t, br + 1, np.nan), np.insert(y, br + 1, np.nan)


def hours(t_gps, t0):
    return (np.asarray(t_gps, float) - float(t0)) / 3600.0


def lt_axis(ax, lon_deg, label="mean local time (h)"):
    """Top axis showing local time for an x axis in UT hours (0-24)."""
    off = float(lon_deg) / 15.0
    top = ax.secondary_xaxis("top", functions=(lambda x: x + off, lambda x: x - off))
    top.set_xlabel(label)
    lo, hi = ax.get_xlim()
    ticks = [h for h in range(0, 49, 3) if lo + off <= h <= hi + off]
    top.set_xticks(ticks)
    top.set_xticklabels([f"{h % 24:d}" for h in ticks])
    return top


def stats_box(ax, text, loc="upper right"):
    import matplotlib.offsetbox as ob
    pos = {"upper right": (0.98, 0.97, "right", "top"), "upper left": (0.02, 0.97, "left", "top"),
           "lower right": (0.98, 0.03, "right", "bottom"), "lower left": (0.02, 0.03, "left", "bottom")}[loc]
    ax.text(pos[0], pos[1], text, transform=ax.transAxes, ha=pos[2], va=pos[3], fontsize=7.5,
            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="0.6", alpha=0.85))
