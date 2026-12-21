"""v0.22.26 - B2 reference days around a short period (processed for the M4 reference only), the hint about other
daily caches (POTS test: el_mask 20 period, year in the el_mask 10 cache), P3_02 Cell 2 INFO for < 5 M4 days."""
from datetime import date
from pathlib import Path

import pandas as pd

from vtecstudio import datacheck, legacy, m4fix, registry, shortperiod as sp, workspace as ws
from vtecstudio.recipe import Recipe
from vtecstudio.steps import cells, p3_01_daily


def _r(doys="132", ref="15", tmp="/tmp"):
    r = Recipe(site="POTS", years=[2024], doy_ranges=doys, output_root=str(tmp), data_root=str(tmp))
    r.step_options["P3_01_C2"] = {"ref_days_around": ref}
    return r


def test_reference_days_only_for_short_periods():
    assert sp.ref_days(_r(ref="0")) == {}
    R = sp.ref_days(_r())
    assert R[2024] == [d for d in range(117, 148) if d != 132]
    assert sp.ref_days(_r(doys="1-40")) == {}                              # 40 days: not short, option ignored
    assert sp.ref_days(_r(doys="2", ref="15"))[2024] == list(range(1, 2)) + list(range(3, 18))   # inside the year
    assert sp.ref_half(_r(ref="30")) == 30


def test_ref_processed_runs_the_daily_processing_for_the_reference_days(tmp_path, monkeypatch):
    r = _r(doys="132", tmp=tmp_path)
    have = {d for d in range(117, 148) if d not in (120, 121)}            # two days without a file
    monkeypatch.setattr(legacy, "find_obs_for", lambda rec, prof: (lambda data, y, d: Path(f"x{d}") if d in have else None))
    ran = []

    class B:
        @staticmethod
        def run_days(doys, C, force=False, say=None):
            ran.append(doys[0])
            return pd.DataFrame([{"doy": doys[0], "status": "ok", "skipped": doys[0] == 140}]), None

    class Ctx:
        recipe, profile = r, {}
        cancel = type("E", (), {"is_set": staticmethod(lambda: False)})()
        logs = []

        def log(self, m):
            self.logs.append(m)

        def progress(self, *a):
            pass

        def cache_root(self, y):
            return tmp_path / "cache"

    (tmp_path / "cache").mkdir()
    monkeypatch.setattr(ws, "daily_plan", lambda *a, **k: {"changed": [], "reuse": [], "new": [], "adopt": []})
    stores = {2024: {"days": {}}}
    c = Ctx()
    res = p3_01_daily.ref_processed(c, B, {2024: object()}, {2024: lambda y, d: f"fp{d}"}, stores)
    assert 132 not in ran and 120 not in ran and len(ran) == 28
    assert res == {"ref_processed": 27, "ref_reused": 1, "ref_no_file": 2, "ref_not_ok": 0}
    assert stores[2024]["days"]["133"] == "fp133" and "reference days: 27 processed" in c.logs[-1]


def test_data_check_row_is_optional(tmp_path, monkeypatch):
    r = _r(doys="132", tmp=tmp_path)
    monkeypatch.setattr(legacy, "find_obs_for", lambda rec, prof: (lambda data, y, d: Path(f"/d/x{d}") if d < 140 else None))
    st = datacheck.ref_status(r)
    assert st.optional and st.complete and st.needed == 30 and st.found == 22 and st.missing[0] == "2024 DOY 140"
    assert datacheck.ref_status(_r(ref="0")) is None


def test_other_caches_named(tmp_path):
    base = tmp_path / "_cache"
    for name, days in (("POTS_2024", range(1, 367)), ("POTS_2024__el20", [132]), ("POTSX_2024", range(1, 10))):
        (base / name / "outputs" / "P3_01").mkdir(parents=True)
        pd.DataFrame({"doy": list(days), "status": "ok"}).to_csv(base / name / "outputs" / "P3_01" / "batch_status.csv",
                                                                 index=False)
    msgs = m4fix.other_caches(base / "POTS_2024__el20", 2024, [132])
    assert len(msgs) == 1 and "POTS_2024 (the accepted settings" in msgs[0] and "holds 90 day(s)" in msgs[0]
    m2 = m4fix.other_caches(base / "POTS_2024", 2024, [5])
    assert m2 == []                                                       # el20 cache holds no day near DOY 5


def test_cells_info_and_notice():
    c = cells.cell_source("P3_02_validation#1")
    assert cells.C2_FEW[0] in c and '"info")' in cells.C2_FEW[1]
    assert "reference days" in sp.notice_lines(1)[-1]
    cat = registry.load()
    opt = {o["name"]: o for o in cat.steps["P3_01_C2"].options}
    assert str(opt["ref_days_around"]["default"]) == "0"
