"""Extract a period: finds finished results, knows their span, refuses empty spans; on the sandbox result it writes
figures and CSV files without touching the results."""
from pathlib import Path

import pytest

from vtecstudio import extract as ex
from vtecstudio.recipe import Recipe


def _fake(tmp: Path) -> Path:
    root = tmp / "POTS_2024_DOY050-052"
    fin = root / "outputs" / "FINAL"
    fin.mkdir(parents=True)
    for d in (50, 51, 52):
        (fin / f"POTS_2024{d:03d}_veq.csv").write_text("t_gps\n", encoding="utf-8")
    (fin / "POTS_2024_daily_summary.csv").write_text("doy\n50\n", encoding="utf-8")
    (root / "runs" / "20261205_120000").mkdir(parents=True)
    Recipe(site="POTS", years=[2024], doy_ranges="50-52").save(root / "runs" / "20261205_120000" / "recipe.json")
    return root


def test_finished_runs_and_span(tmp_path):
    root = _fake(tmp_path)
    (tmp_path / "POTS_2024_DOY060").mkdir()                     # started, never finished: not offered
    assert ex.finished_runs(tmp_path, "POTS") == [root]
    s0, s1 = ex.span_of(root)
    assert (s0.timetuple().tm_yday, s1.timetuple().tm_yday) == (50, 53)
    with pytest.raises(ValueError):
        ex.extract(root, "2024-03-01", "2024-03-05")             # outside the product
    with pytest.raises(ValueError):
        ex.extract(root, "2024-02-20", "2024-02-19")             # end before start


SANDBOX = Path("/tmp/fig_chk/res/POTS_2024_DOY077")


@pytest.mark.skipif(not (SANDBOX / "outputs" / "FINAL").exists(), reason="sandbox result not present")
def test_extract_sandbox(tmp_path):
    out = ex.extract(SANDBOX, "2024-03-17 06:00", "2024-03-17 12:00", satellites="wide", log=lambda m: None)
    v = list((out / "CSV").glob("*_veq_all_models.csv"))
    assert v and sum(1 for _ in open(v[0])) - 1 == 72              # 6 h of 5-min epochs
    assert list((out / "FIGURES").glob("FT1_*"))
