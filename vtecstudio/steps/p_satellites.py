"""Satellite analyses from the original notebook cells (run unchanged except the lines listed here):

P1_03  epochs, intra-day gaps, satellites per epoch, per-satellite tracked epochs   (P1_03_epochs_gaps Cells 1-3)
P1_04  signal census per satellite and day: observables, L2 share, LLI lock losses, A/S, median S1/S2 SNR
                                                                                   (P1_04_satellites_signals Cells 1-2)
P3_01_C4  arcs, cycle slips (kept arcs starting with a WL cut) and gaps per satellite and day (P3_01_batch Cell 4)

The P1 cells were written with fixed folders (F:\\...) and a loop over all days of 2024; the program replaces exactly
those lines (checked: each must be found once) with the chosen folders and days. Everything else is the original.
"""
from __future__ import annotations

from ..registry import NotAvailable, implements
from .cells import run_cell, station_obs_file


def _rinex2_only(ctx, step):
    """P1_03 / P1_04 run the original cells, which read RINEX 2 Hatanaka files named cote*.d.gz in <data>/observation."""
    f = station_obs_file(ctx)
    if f is None or ctx.recipe.site.upper() != "COTE":
        raise NotAvailable(f"{step} runs the original cell written for COTE's RINEX 2 files (observation\\cote*.d.gz); "
                           "for this station use 'Arcs, slips and gaps per satellite' (P3_01_C4) - a general version "
                           "of this census is on the list")

_PROJECT = (r'^PROJECT\s*=\s*Path\(r".*"\)\s*$', 'PROJECT = Path(_vo2.environ["COTE_PROJECT"])', "results folder")
_DATA = (r'^DATA\s*=\s*Path\(r".*"\)\s*$', 'DATA = Path(_vo2.environ["COTE_DATA"])', "data folder")


def _figs(ctx, step_id):
    from ..registry import load
    st = load().steps[step_id]
    return [f.id for f in st.figures if ctx.wants_figure(f.id)], [f.id for f in st.figures]


@implements("P1_03")
def epochs_gaps(ctx):
    _rinex2_only(ctx, "P1_03")
    want, allf = _figs(ctx, "P1_03")
    return run_cell(ctx, "P1_03_epochs_gaps#0+1+2", want, all_figures=allf, patches=[
        _PROJECT, _DATA,
        (r"^TEST_DOY\s*=\s*1\b.*$", "TEST_DOY = _VDAYS[0]", "validation day = first chosen day"),
        (r"^for doy in range\(1, n_days \+ 1\):\s*$", "for doy in _VDAYS:", "loop over the chosen days")])


@implements("P1_04")
def signals(ctx):
    _rinex2_only(ctx, "P1_04")
    want, allf = _figs(ctx, "P1_04")
    return run_cell(ctx, "P1_04_satellites_signals#0+1", want, all_figures=allf, patches=[
        _PROJECT,
        (r'^OBS_DIR\s*=\s*Path\(r".*"\)\s*$', 'OBS_DIR = Path(_vo2.environ["COTE_DATA"]) / "observation"',
         "observation folder"),
        (r'^NAV_DIR\s*=\s*Path\(r".*"\)\s*$', 'NAV_DIR = Path(_vo2.environ["COTE_DATA"]) / "navigation"',
         "navigation folder"),
        (r"^DOY\s*=\s*1\s*$", "DOY = _VDAYS[0]", "validation day = first chosen day"),
        (r"DOY 001", "the first chosen day", "titles 'DOY 001' (every occurrence)"),
        (r"^RECOMPUTE\s*=\s*False\b.*$", 'RECOMPUTE = _vo2.environ.get("COTE_FORCE") == "1"', "recompute when forced"),
        (r'^files = sorted\(OBS_DIR\.glob\("cote\?\?\?0\.24d\.gz"\)\)\s*$',
         'files = [OBS_DIR / f"cote{_d:03d}0.24d.gz" for _d in _VDAYS if (OBS_DIR / f"cote{_d:03d}0.24d.gz").exists()]',
         "files of the chosen days")])


@implements("P3_01_C4")
def arcs_per_satellite(ctx):
    want, allf = _figs(ctx, "P3_01_C4")
    return run_cell(ctx, "P3_01_batch#3", want, all_figures=allf, patches=[
        (r"^for d in range\(1, ndays \+ 1\):\s*$", "for d in _VDAYS:", "loop over the chosen days"),
        # finer colour levels (deferred request 3): top colour at the 99.5th percentile (at least 6), a tick per level
        (r"np\.nanpercentile\(M\.to_numpy\(\), 99\)\)", "max(6, np.nanpercentile(M.to_numpy(), 99.5)))",
         "FS colour scale to the 99.5th percentile, at least 6 levels"),
        (r"ticks=range\(0, vm \+ 1, max\(1, vm // 8\)\)", "ticks=range(0, vm + 1, max(1, vm // 20))",
         "FS colour bar: a tick per level up to 20 levels")])
