"""v0.21.1: the problems of the full-year POTS 2024 run (6 December 2026) - each one stays fixed."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vtecstudio.steps import cells  # noqa: E402


def _patched(spec, lat=52.38):
    s = cells.cell_source(spec)
    for a, b in cells.EMPTY_EXCLUDE:
        s = s.replace(a, b)
    return cells.seasons_for(s, lat)


def test_validation_figures_without_excluded_days():
    """P3_02 Cell 3 stopped with 'min() iterable argument is empty' when no GIM day is excluded (every station but
    COTE): every min(EXC) / max(EXC) is guarded and the cell compiles."""
    s = _patched("P3_02_validation#2")
    compile(s, "P3_02_C3", "exec")
    bad = [ln for ln in s.splitlines() if "min(EXC)" in ln and "if EXC" not in ln and "EXC and" not in ln]
    assert not bad, bad


def test_numpy_aliases_in_every_cell_prelude():
    """P3_05 Cell 2 imports pymap3d -> astropy < 8, which needs np.in1d / np.trapz (removed in numpy 2.4)."""
    ns = {}
    exec(cells.PRELUDE, ns)
    import numpy as np
    assert hasattr(np, "in1d") and hasattr(np, "trapz")
    try:
        import astropy  # noqa: F401
    except ImportError:
        return
    out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r})\n"
                          "from vtecstudio.steps import cells\nexec(cells.PRELUDE, {})\n"
                          "from pymap3d import ecef2geodetic\nprint(round(float(ecef2geodetic(3800689.6, 882077.4, "
                          "5028791.3)[0]), 3))"], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-800:]
    assert out.stdout.strip() == "52.379"


def test_seasons_follow_the_hemisphere_and_empty_seasons_are_skipped():
    s = _patched("P3_03_export#1", 52.38)
    assert cells.SEAS_NORTH in s and cells.SC_NORTH in s and "austral season" not in s
    assert "seasons with days" in s                      # a period inside one season: no KeyError 0.5
    assert 'f"mean local time at {SITE} (h)"' in s
    compile(s, "P3_03_C2", "exec")
    s = _patched("P3_03_export#1", -77.8)
    assert cells.SEAS_SOUTH in s and "per season (southern hemisphere)" in s


def test_station_mlat_of_the_dipole_frame():
    v = cells.station_values((52.3793, 13.0661, 100.0))
    assert abs(v["station_mlat_project"] - 52.1) < 0.5   # the cell's own dipole value (52.10): no false warning


def test_reference_notes_keep_cote_and_are_marked():
    t = "    WHY: at COTE (MLAT -80, polar cap)\n    Dipole frame: COTE MLAT 52.10 deg"
    o = cells.station_text(t, "POTS")
    assert cells.NOTE_MARK.strip() in o and "at COTE (MLAT -80" in o and "Dipole frame: POTS MLAT" in o
    assert cells.station_text(o, "POTS") == o
    h = "<p>WHY: at COTE</p><p>HOW TO READ: COTE</p><p>saved for COTE</p>"
    h2 = cells.station_text(h, "POTS")
    assert h2.count(cells.NOTE_MARK.strip()) == 2 and "saved for POTS" in h2 and cells.station_text(h2, "POTS") == h2


def test_figures_added_since_the_choice_are_ticked():
    from vtecstudio.recipe import Recipe, add_new_figures
    ids = ["FR1", "FR4", "FR5", "FR6"]
    r = Recipe(figures=["FR1"])                            # saved before FR5 / FR6 existed; FR4 unticked by the user
    assert add_new_figures(r, ids) == ["FR5", "FR6"] and "FR4" not in r.figures
    r.figures.remove("FR5")
    assert add_new_figures(r, ids) == [] and "FR5" not in r.figures   # unticked later: stays unticked


def test_legend_of_many_days_becomes_a_colour_bar(tmp_path):
    exec(cells.PRELUDE, {})
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    for d in range(1, 367):
        ax.plot([0, 1], [d, d], label=f"DOY {d}")
    ax.axhline(0, label="MSLM (product)")
    leg = ax.legend(fontsize=6, ncol=2)
    assert len(leg.get_texts()) == 2 and len(fig.axes) == 2     # product line + one 'N days' entry; colour bar
    fig2, ax2 = plt.subplots()
    for d in range(1, 13):
        ax2.plot([0, 1], [d, d], label=f"DOY {d}")
    assert len(ax2.legend().get_texts()) == 12
    plt.close("all")


def test_day_maps_have_a_readable_width():
    from vtecstudio.steps.p_roti import day_width
    assert day_width(2) == 7.0 and day_width(366) == 15.0


def test_a_run_keeps_the_figures_of_steps_it_does_not_run(tmp_path):
    from vtecstudio import registry, runner, workspace as ws
    from vtecstudio.recipe import Recipe
    cat = registry.load()
    r = Recipe(site="POTS", years=[2024], doy_ranges="77", output_root=str(tmp_path))
    fd = ws.period_root(tmp_path, "POTS", 2024, [77], "") / "outputs" / "FIGURES"
    fd.mkdir(parents=True)
    for n in ("F14b_P3_03_seasonal_diurnal_2024.jpg", "F04b_P3_05_veq_vs_height_2024.jpg", "FR1_ROTI_day_ut_2024.jpg"):
        (fd / n).write_bytes(b"x")
    runner.prepare(r, cat, ["P3_03_R"], [])
    assert sorted(p.name for p in fd.iterdir()) == ["F04b_P3_05_veq_vs_height_2024.jpg",
                                                    "F14b_P3_03_seasonal_diurnal_2024.jpg"]


def test_effective_height_uses_sample_days():
    assert "P3_05_C1" in cells.SAMPLE_DAY_STEPS
    assert '"days"' in cells.cell_source("P3_05_height#0")


@pytest.mark.parametrize("spec", ["P3_02_validation#2", "P3_03_export#1"])
def test_series_plot_labels_renamed(spec):
    s = cells.site_in_titles(cells.cell_source(spec), "POTS")
    assert not [ln for ln in s.splitlines() if "series_plot(" in ln and "COTE" in ln]
