import numpy as np
import pandas as pd

from vtecstudio.steps import cells


def test_station_values_pots():
    v = cells.station_values((52.38, 13.07, 144.0))
    assert v["lat_range"] == [40.0, 66.0]
    assert 0 <= v["mag_noon_ut"] < 24


def test_titles_only():
    src = ('ax.set_title(f"COTE {date}")\nlog.note("At COTE (77.8 S)")\nctx = X(receiver_name="COTE")\n'
           'f = FIN / f"COTE_{YEAR}"\n')
    out = cells.site_in_titles(src, "POTS")
    assert 'set_title(f"POTS {date}")' in out and "At COTE" in out and '"COTE"' in out and 'f"COTE_' in out


class _R:
    site = "POTS"

    def dates(self):
        from datetime import date
        return [date(2024, 2, 19)]


class _Ctx:
    def __init__(self, root):
        self.recipe, self.root, self.logs = _R(), root, []

    def year_root(self, y):
        return self.root

    def log(self, s):
        self.logs.append(s)


def test_mask_veq_gaps(tmp_path):
    fin = tmp_path / "outputs" / "FINAL"
    fin.mkdir(parents=True)
    t0 = 1_392_336_018
    t = t0 + 300 * np.arange(288)
    pd.DataFrame({"t_gps": t, "veq_M4_mslm": 10.0, "sdtot_M4_mslm": 0.5, "gim": 9.0}).to_csv(fin / "POTS_2024050_veq.csv",
                                                                                         index=False)
    obs = t0 + 30 * np.arange(1440)                                 # data 00-12 UT only
    pd.DataFrame({"t_gps": obs}).to_csv(fin / "POTS_2024050_vtec.csv.gz", index=False)
    ctx = _Ctx(tmp_path)
    out = cells.mask_veq_gaps(ctx)
    Q = pd.read_csv(fin / "POTS_2024050_veq.csv")
    assert out and out[0][0] == 50
    assert Q.veq_M4_mslm.iloc[:144].notna().all() and Q.veq_M4_mslm.iloc[150:].isna().all()
    assert Q.gim.notna().all()
    assert cells.mask_veq_gaps(ctx) == []                           # second call: nothing more to do


def test_cells_any_year():
    """the layer-3 cells run for the chosen year: no YEAR = 2024 or 2024 file name is left, the code compiles, and
    2024 itself is unchanged."""
    import re
    from vtecstudio import registry
    from vtecstudio.steps.cells import cell_source, with_year, YEAR_TOKENS
    specs = sorted({s.cell for s in registry.load().steps.values() if s.cell and s.cell.startswith("P3_")})
    assert len(specs) >= 10
    for spec in specs:
        src = cell_source(spec)
        assert with_year(src, 2024) == src
        new = with_year(src, 2023)
        compile(new, spec, "exec")
        code = [l for l in new.splitlines() if not l.strip().startswith("#")]
        assert not [l for l in code if re.search(r'YEAR(?:, \w+)* = "[^"]+", 2024|^\s*YEAR\s*=\s*2024', l)], spec
        assert not any(t in new for t in YEAR_TOKENS), spec
        if "NOTEBOOK, YEAR" in src:
            assert '", 2023' in new, spec


def test_igrf_fallback_matches_2024():
    from vtecstudio import legacy
    geom, = legacy.load("geom")
    assert max(abs(a - b) for a, b in zip(geom._dipole_fallback("2024-03-17"), (-29358.48, -1416.82, 4562.62))) < 0.5


def test_glonass_episodes_only_for_cote_2024_for_any_period_length():
    """v0.21: a full year of POTS got the cell's own COTE episode list (60 days to decode -> KeyError 'sv')."""
    import datetime as dt
    from vtecstudio.steps import p3_01_flags as F
    got = {}

    class R:
        def __init__(self, site):
            self.site = site

        def dates(self):
            return [dt.date(2024, 1, 1) + dt.timedelta(d) for d in range(366)]

    class C:
        def __init__(self, site):
            self.recipe = R(site)

        def wants_figure(self, i):
            return False

        def n_days(self):
            return 366

        def log(self, m):
            pass

    old = (F.run_cell, F.run_year)
    F.run_cell = lambda ctx, spec, figs, ov, sections, all_figures=None: got.update(ov=ov, sec=sections) or {}
    F.run_year = lambda ctx: 2024
    try:
        F.run(C("POTS"))
        assert got["ov"]["episodes"] == {} and "4. GLONASS episodes" in got["sec"]
        F.run(C("COTE"))
        assert got["ov"]["episodes"] == F.EPISODES and not got["sec"]
    finally:
        F.run_cell, F.run_year = old
