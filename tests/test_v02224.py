"""v0.22.24 - short periods (HYDE 2026 one-day test, 18 Dec 2026): C notice, F minimum days per figure, D score.
Periods of 31 days or more: no notice, every figure, the same score."""
import numpy as np
import pandas as pd

from vtecstudio import registry, runcheck, runner, shortperiod as sp, problemcodes
from vtecstudio.recipe import Recipe
from vtecstudio.steps import cells


def test_notice_and_figure_minimum():
    assert sp.notice_lines(31) == [] and sp.notice_lines(366) == []
    L = sp.notice_lines(1)
    assert L[0].startswith("SHORT PERIOD: 1 day chosen") and any("Bias model M4" in x for x in L)
    assert any("F02" in x and "F25" in x for x in L) and "+-15 days" in L[-1]
    assert not sp.fig_ok("F02", 1) and sp.fig_ok("F02", 5) and sp.fig_ok("FT1", 1) and sp.fig_ok("F25", 31)
    assert all(sp.fig_ok(f, 31) for f in sp.FIG_MIN_DAYS)                   # a month or more: every figure
    cat = registry.load()
    known = {f.id for st in cat.steps.values() for f in st.figures}
    assert set(sp.FIG_MIN_DAYS) <= known


def _ctx(tmp_path, doys, figs):
    r = Recipe(site="HYDE", years=[2026], doy_ranges=doys, output_root=str(tmp_path), figures=list(figs))
    (tmp_path / "run").mkdir(parents=True, exist_ok=True)
    return runner.Context(recipe=r, profile={}, out_dir=tmp_path, run_dir=tmp_path / "run", plan=[],
                          cat=registry.load())


def test_wants_figure_follows_the_period(tmp_path):
    c = _ctx(tmp_path, "19", ["F02", "FT1", "FR1"])
    assert c.wants_figure("FT1") and not c.wants_figure("F02") and not c.wants_figure("FR1")
    assert not c.wants_figure("F02")
    said = [x for x in c._log if "not drawn" in x]
    assert len(said) == 2 and "F02 not drawn: needs >= 5 days, the period has 1" in said[0]
    y = _ctx(tmp_path / "y", "1-366", ["F02", "FT1", "FR1", "F25"])
    assert all(y.wants_figure(f) for f in ("F02", "FT1", "FR1", "F25")) and not [x for x in y._log if "not drawn" in x]
    assert not y.wants_figure("F14a")                                       # not ticked: as before


def test_readback_checks_only_the_chosen_days():
    c = cells.cell_source("P3_03_export#1")
    for a, b in [cells.READBACK_BAD, cells.READBACK_OK] + cells.READBACK_DAYS:
        assert a in c
        c = c.replace(a, b)
    compile(c, "P3_03_C2", "exec")
    assert 'for d in _RBD:' in c and '("days expected", len(_RBD))' in c
    c1 = cells.cell_source("P3_02_validation#0")
    assert cells.C1_FEW[0] in c1 and '"info")' in cells.C1_FEW[1]


def _period(tmp, days, flagged=True):
    o = tmp / "HYDE_2026_DOY019" / "outputs"
    (o / "P3_01").mkdir(parents=True)
    (o / "P3_02").mkdir()
    pd.DataFrame({"doy": days, "status": "ok", "message": "", "veq_M3_mean_mslm": 28.5}).to_csv(
        o / "P3_01" / "batch_status.csv", index=False)
    pd.DataFrame({"doy": days, "qc_flags": "fit:GPS-vs-GLONASS" if flagged else ""}).to_csv(
        o / "P3_01" / "year_qc_flags.csv", index=False)
    pd.DataFrame({"doy": days, "mean|veq_M4_mslm": -7.16}).to_csv(o / "P3_02" / "validation_daily_2026.csv", index=False)
    return o.parent


def test_short_score_flags_not_applicable(tmp_path):
    per = _period(tmp_path, [19])
    c = runcheck.products(per, {"P3_01_C2": "ok", "P3_01_C3": "ok"}, None, n_days=1)
    parts = {p[0]: p for p in c["parts"]}
    assert parts["flags"][2] == 0 and "not applicable" in parts["flags"][3]
    raw = sum(p[1] for p in c["parts"])
    assert c["score"] == round(raw * 100 / 85)                              # rescaled over 85 points
    assert not any("carry a quality flag" in p for p in c["problems"])
    assert any(n.startswith("SHORT PERIOD (1 day)") for n in c["notes"])
    assert any("flags are not scored" in n for n in c["notes"])
    txt = runcheck.box_text(c)
    assert "NOTE-15" in txt and "NOTE-17" in txt and "flags 0/0 (not applicable" in txt


def test_long_period_score_unchanged(tmp_path):
    days = list(range(1, 41))
    per = _period(tmp_path, days, flagged=False)
    c = runcheck.products(per, {"P3_01_C2": "ok", "P3_01_C3": "ok"}, None, n_days=40)
    parts = {p[0]: p for p in c["parts"]}
    assert parts["flags"][1:3] == (15.0, 15) and not any(n.startswith("SHORT PERIOD") for n in c["notes"])
    assert c["score"] == int(round(sum(p[1] for p in c["parts"])))
    assert problemcodes.code_of("M4 had no bias reference on 1 day(s) (DOY 019) ... - expected: the period has 1 day(s)",
                                "notes") == "NOTE-16"
