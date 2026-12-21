"""v0.22.25 (B1) - M4 bias reference from neighbouring days already in the daily cache (HYDE 2026: a one-day period
gave M4 no reference). Only same-signature, ok, unflagged days within +-45 d; reference only; a whole year unchanged."""
import json

import numpy as np
import pandas as pd

from vtecstudio import legacy, m4fix, problemcodes, registry, workspace as ws
from vtecstudio.recipe import Recipe
from vtecstudio.steps import cells
from vtecstudio import arccheck

SATS = [f"G{i:02d}" for i in range(1, 13)]


def _status(days, sig="S1", gmr=None):
    rng = np.random.default_rng(3)
    n = len(days)
    return pd.DataFrame({"doy": days, "status": "ok", "signature": sig, "mw_exceed_pct": 1.0 + rng.normal(0, .05, n),
                         "n_cuts": 80 + rng.normal(0, 2, n), "sig_v_G_mslm": 1.0 + rng.normal(0, .02, n),
                         "sig_v_R_mslm": 1.1 + rng.normal(0, .02, n), "F_mslm": 1.0 + rng.normal(0, .02, n),
                         "GmR_veq_rms_mslm": gmr if gmr is not None else 2.0 + rng.normal(0, .1, n),
                         "pct_levelled": 98.0})


def _setup(tmp, chosen=(19,)):
    rs = Recipe(site="HYDE", years=[2026], doy_ranges=",".join(map(str, chosen)), output_root=str(tmp))
    cache = ws.cache_root(tmp, "HYDE", 2026, ws.cache_tag(rs))
    per = ws.period_root(tmp, "HYDE", 2026, ws.doys_of(rs, 2026))
    dd = cache / "outputs" / "P3_01" / "days"
    dd.mkdir(parents=True)
    (per / "outputs" / "P3_01").mkdir(parents=True)
    days = list(range(1, 51))
    C = _status(days)
    C.loc[C.doy == 25, "GmR_veq_rms_mslm"] = 9.0                       # flagged neighbour
    C.loc[C.doy == 30, "signature"] = "OLD"                           # other settings
    C.to_csv(cache / "outputs" / "P3_01" / "batch_status.csv", index=False)
    for d in days:
        if d != 40:                                                   # DOY 40 has no bias file
            pd.DataFrame({"sv": SATS, "b_M3_mslm": 10.0 + np.arange(12), "b_M3_p350": 9.0}).to_csv(
                dd / f"bias_2026{d:03d}.csv", index=False)
    C[C.doy.isin(chosen)].to_csv(per / "outputs" / "P3_01" / "batch_status.csv", index=False)
    return rs, cache, per


def test_context_days_rules(tmp_path):
    rs, cache, per = _setup(tmp_path)
    cx = m4fix.context_days(per, cache, 2026, [19])
    assert 19 not in cx["days"] and 25 in cx["flagged"] and 25 not in cx["days"]
    assert 30 not in cx["days"] and cx["other_settings"] == 1 and 40 not in cx["days"]
    assert min(cx["days"]) == 1 and max(cx["days"]) == 50 and len(cx["days"]) == 50 - 4   # 19, 25, 30, 40 out
    # the neighbours give M4 a reference for DOY 19 (>= 10 days per satellite in +-15)
    m4, = legacy.load("m4")
    BI = pd.concat([pd.read_csv(cache / "outputs" / "P3_01" / "days" / f"bias_2026{d:03d}.csv").assign(doy=d)
                    for d in [19] + cx["days"]])
    R = m4.ref_table(BI, "b_M3_mslm", 19, 15, sorted(cx["days"]), 3.0, 10, 0.2, True)
    assert len(R) == 12 and np.allclose(R["ref"] if "ref" in R else R.iloc[:, 0], 10.0 + np.arange(12))


def test_year_period_gets_no_neighbours(tmp_path):
    rs, cache, per = _setup(tmp_path, chosen=tuple(range(1, 51)))
    assert m4fix.context_days(per, cache, 2026, range(1, 51))["days"] == []


def test_apply_context_recomputes_only_when_the_set_changes(tmp_path):
    rs, cache, per = _setup(tmp_path)
    m4d = per / "outputs" / "P3_02" / "m4"
    m4d.mkdir(parents=True)
    f = m4d / "veq_m4_2026019.csv"
    f.write_text("x")
    said = []
    days = m4fix.apply_context(per, cache, 2026, [19], True, said.append)
    assert days and not f.exists() and "neighbouring day(s) from the daily cache" in said[0]
    f.write_text("x")
    m4fix.apply_context(per, cache, 2026, [19], True, said.append)
    assert f.exists()                                                 # same set: nothing redone
    assert m4fix.apply_context(per, cache, 2026, [19], False, said.append) == [] and not f.exists()   # switched off
    lines = m4fix.summary_lines(per / "outputs")
    assert not any("neighbouring day" in x for x in lines)
    m4fix.apply_context(per, cache, 2026, [19], True, said.append)
    x = next(x for x in m4fix.summary_lines(per / "outputs") if "neighbouring day" in x)
    assert problemcodes.code_of(x, "notes") == "NOTE-18"


def test_cell_patch_and_fingerprint(tmp_path):
    c = cells.cell_source("P3_02_validation#1").replace(*arccheck.CALL)
    c = m4fix.adapt(c)
    for a, b in m4fix.CONTEXT_PATCH:
        assert c.count(a) == 1
        c = c.replace(a, b)
    compile(c, "P3_02_C2", "exec")
    rs, cache, per = _setup(tmp_path)
    cat = registry.load()
    _, p1 = ws.step_fp(cat, rs, "P3_02_C2", "d", {}, "", per)
    assert "m4_context" in p1
    rs.step_options["P3_02_C2"] = {"m4_context": False}
    _, p2 = ws.step_fp(cat, rs, "P3_02_C2", "d", {}, "", per)
    assert "m4_context" not in p2
    ry, cy, py = _setup(tmp_path / "y", chosen=tuple(range(1, 51)))
    _, p3 = ws.step_fp(cat, ry, "P3_02_C2", "d", {}, "", py)
    assert "m4_context" not in p3                                     # a whole period: fingerprint as before
