"""v0.22.23 - one-day periods (HYDE 2026 DOY 019, 18 Dec 2026): P3_03_C2 stopped ('DataFrame' object has no attribute
'axis': the only day was flagged, so no season had a day for Fig 14b), P3_03_H stopped in FH2 (no quiet reference
with one day), and the station check called the only day - a G4 storm day, Kp sum 26.7, 95.8 % complete - the
'geomagnetically quietest complete day'. Year runs: same code paths, same text."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from test_storm import make_product  # noqa: E402
from test_v02216 import _ctx  # noqa: E402

from vtecstudio import refday, registry  # noqa: E402
from vtecstudio.steps import cells  # noqa: E402


def test_rotih_one_day_no_crash(tmp_path):
    r, ctx = _ctx(tmp_path, el_min=30)
    r.doy_ranges = "75"
    per = ctx.year_root(2024)
    make_product(per, [75], storm_doy=75)
    said = []
    ctx.log = lambda m, *a, **k: said.append(str(m))
    res = registry.load().steps["P3_03_H"].run(ctx)
    o = per / "outputs" / "ROTI_H"
    assert res["days"] == 1 and (o / "roti_h_hourly_2024.csv").exists() and (o / "roti_h_classes_2024.csv").exists()
    figs = sorted(p.name[:3] for p in (per / "outputs" / "FIGURES").glob("FH*.jpg"))
    assert figs == ["FH3"] and any("FH2 not drawn" in s for s in said)   # v0.22.24: FH1 needs >= 7 days


def _adapted():
    code = cells.cell_source("P3_03_export#1")
    for a, b in cells.EMPTY_EXCLUDE:
        code = code.replace(a, b)
    return cells.seasons_for(code, 17.4)


def test_readback_seasons_fallback_when_every_day_flagged():
    code = _adapted()
    assert "SEAS_ALL_ = dict(SEAS)" in code and "every day of the period is flagged" in code
    compile(code, "P3_03_C2", "exec")
    s = code.splitlines()
    i0 = next(i for i, l in enumerate(s) if l.startswith("month = (pd.Timestamp"))
    i1 = next(i for i, l in enumerate(s) if l.startswith("SC = {"))
    blk = "\n".join(s[i0:i1])
    notes = []

    class L:
        def note(self, m, *a):
            notes.append(m)

    def run(flag):
        V = pd.DataFrame({"doy": 19, "in_span": 1, "veq_M4_mslm": np.arange(288.0), "flag": flag})
        g = dict(np=np, pd=pd, V=V, YEAR=2026, SER="veq_M4_mslm", OPT={"exclude_flagged": True}, log=L())
        exec(blk, g)
        return list(g["SEAS"]), g["OPT"]["exclude_flagged"]

    assert run(True) == (["winter (DJF)"], False) and len(notes) == 1          # the flagged day is used, said so
    assert run(False) == (["winter (DJF)"], True) and len(notes) == 1          # an unflagged day: as before


def test_reference_day_wording():
    one = pd.DataFrame({"doy": [19], "complete_pct": [95.8]})
    d, why = refday.choose_day(one, None, kp={19: 26.7})
    assert d == 19 and why.startswith("the only day of the period (daily Kp sum 26.7") and "not complete (95.8 %" in why
    assert "DISTURBED" in why
    year = pd.DataFrame({"doy": [76, 77, 78], "complete_pct": [100.0, 99.5, 100.0]})
    d, why = refday.choose_day(year, None, kp={76: 9.0, 77: 0.3, 78: 4.0})
    assert d == 77 and why == "geomagnetically quietest complete day (daily Kp sum 0.3, GFZ)"   # unchanged
    d, why = refday.choose_day(year, None, kp={76: 30.0, 77: 22.0, 78: 25.0})
    assert d == 77 and "DISTURBED" in why and "no quieter day in the period" in why
