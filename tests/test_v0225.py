"""v0.22.5 - ONS1 2024: the year figure F19b of P3_03 Cell 4 showed only Jan-Mar. Its year table
(satmean_daily_*.csv) was a cache made by a run whose M4 stopped after 70 days; the next run recomputed M4 and the
export for 366 days, but the cache was rebuilt only when the cell's OPTIONS changed, not when its input files did."""
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from vtecstudio.steps import cells
from vtecstudio import runcheck


def _final(root: Path, days, stamp=None):
    fin = root / "outputs" / "FINAL"
    (fin / "HIGHRATE").mkdir(parents=True, exist_ok=True)
    for d in days:
        for name in (f"ONS1_2024{d:03d}_veq.csv", f"ONS1_2024{d:03d}_vtec.csv.gz"):
            p = fin / name
            p.write_text("t_gps,veq\n0,1\n")
            if stamp:
                os.utime(p, (stamp, stamp))
    (fin / "day_health.csv").write_text("doy\n1\n")          # written by the end check: must not count


def _ctx(sid):
    return SimpleNamespace(step_id=sid, shared={})


def test_cache_rebuilt_when_input_files_change(tmp_path):
    old_days = list(range(1, 47)) + list(range(50, 74))   # the 70 days of the stopped ONS1 run
    t0 = time.time() - 86400
    _final(tmp_path, old_days, t0)
    opts = {"use_cache": True, "formats": ["jpg"]}
    ctx = _ctx("P3_03_C4")
    assert cells.opts_changed(ctx, tmp_path, opts)          # first record
    cells.save_opt_record(ctx)
    ctx = _ctx("P3_03_C4")
    assert cells.opts_changed(ctx, tmp_path, opts) == ""     # nothing changed: the cache is used
    (tmp_path / "outputs" / "FINAL" / "day_health.csv").write_text("doy\n2\n")
    assert cells.opts_changed(_ctx("P3_03_C4"), tmp_path, opts) == ""   # summary tables do not count
    _final(tmp_path, range(1, 367))                          # M4 + export recomputed for the whole year
    why = cells.opts_changed(_ctx("P3_03_C4"), tmp_path, opts)
    assert "files its caches are made from changed" in why and "140 -> 732" in why
    # Cell 6 also reads HIGHRATE; Cell 5 writes it (so HIGHRATE is not an input of Cell 5)
    assert "FINAL/HIGHRATE" in cells.CACHE_INPUTS["P3_03_C6"]
    assert "FINAL/HIGHRATE" not in cells.CACHE_INPUTS["P3_03_C5"]
    assert cells.input_signature(tmp_path, "P3_02_C2") is None


def test_old_record_without_input_signature_rebuilds_once(tmp_path):
    _final(tmp_path, range(1, 4))
    f = cells._opt_record_file(tmp_path, "P3_03_C5")
    f.parent.mkdir(parents=True)
    f.write_text('{"use_cache": true}')                       # a record of v0.22.4 (no file signature)
    why = cells.opts_changed(_ctx("P3_03_C5"), tmp_path, {"use_cache": True})
    assert "rebuilt once" in why


def test_summary_reports_short_year_table(tmp_path):
    o = tmp_path / "outputs"
    (o / "P3_03").mkdir(parents=True)
    pd.DataFrame({"doy": list(range(1, 47)) + list(range(50, 74))}).to_csv(
        o / "P3_03" / "satmean_daily_M4_mslm_2024.csv", index=False)
    msg = runcheck.stale_year_tables(o, set(range(1, 367)))
    assert len(msg) == 1 and "70 of 366" in msg[0] and "F19b" in msg[0]
    pd.DataFrame({"doy": range(1, 366)}).to_csv(o / "P3_03" / "satmean_daily_M4_mslm_2024.csv", index=False)
    assert runcheck.stale_year_tables(o, set(range(1, 367))) == []      # one day without a mean: normal
