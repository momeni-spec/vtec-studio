"""Runs an ORIGINAL notebook cell unchanged, as a separate process, for steps whose catalogue entry has
`cell: <notebook>#<index>` (index = position among the notebook's non-empty code cells).

The cells were written to be driven by environment variables (COTE_PROJECT, COTE_DATA, COTE_DAYS, COTE_FORCE); the
program sets them to its own folders: COTE_PROJECT = the period folder <results>/<SITE>_<year>_DOY.. (its outputs/
tree has the notebooks' layout), COTE_DATA = the data folder, COTE_DAYS = the chosen days. The cell's printed output
goes to the program's log, its HTML report to outputs/logs, its figures to outputs/FIGURES (only the ticked ones are
kept). If the step's fingerprint changed since the last run of the folder (workspace.py), the cell's own 'recompute'
options are set (workspace.FORCE_OPTS), so no saved result of other settings is reused.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .. import legacy
import pandas as pd
from .. import workspace as ws
from ..registry import ROOT

NB_DIR = ROOT / "legacy" / "notebooks"
CELL_YEAR = 2024                      # the original cells have YEAR = 2024 written in; run_cell sets the chosen year
# literal year-2024 names in the cells' code (not built from YEAR): replaced by the chosen year
YEAR_TOKENS = ("sat_absences_2024", "nav_clean_gps_2024", "nav_clean_glo_2024", "GIM_2024")


def run_year(ctx) -> int:
    """The one year of the chosen days (a cell processes one year; a period across a year end runs year by year)."""
    years = sorted({d.year for d in ctx.recipe.dates()})
    if len(years) != 1:
        raise RuntimeError(f"this step runs an original notebook cell, which handles one year at a time; the chosen "
                           f"days span {years}: choose the days of one year (a run per year)")
    return years[0]


def with_year(code: str, year: int) -> str:
    """The cell's year: 'NOTEBOOK, YEAR = "...", 2024' / 'YEAR = 2024' and the literal 2024 file names -> year."""
    if year == CELL_YEAR:
        return code
    code = re.sub(r'^(\s*NOTEBOOK, YEAR(?:, \w+)* = "[^"]+", )2024\b', lambda m: m.group(1) + str(year), code,
                  flags=re.M)
    code = re.sub(r'^(\s*YEAR\s*=\s*)2024\b', lambda m: m.group(1) + str(year), code, flags=re.M)
    for tok in YEAR_TOKENS:
        code = code.replace(tok, tok.replace("2024", str(year)))
    return code


def year_overrides(ctx, code: str, year: int) -> dict:
    """OPT values written for 2024 in the cells: the geomagnetic pole (IGRF of the period) and the storm window
    (P3_03 Cell 2: DOY 129 = May 2024 storm) when that day is not among the chosen days."""
    ov = {}
    doys = sorted(d.timetuple().tm_yday for d in ctx.recipe.dates() if d.year == year)
    if '"dipole_pole"' in code and year != CELL_YEAR:
        from datetime import date, timedelta
        geom, = legacy.load("geom")
        mid = date(year, 1, 1) + timedelta(days=doys[len(doys) // 2] - 1)
        (g10, g11, h11), _src = geom.dipole_coeffs(mid.isoformat())
        b0 = math.sqrt(g10 ** 2 + g11 ** 2 + h11 ** 2)
        ov["dipole_pole"] = (round(90 - math.degrees(math.acos(-g10 / b0)), 2), round(math.degrees(math.atan2(-h11, -g11)), 2))
    if '"storm_start"' in code and doys and not (year == CELL_YEAR and 129 in doys):
        from ..storm import daily_kp_sum
        kp = {d: v for d, v in daily_kp_sum(year).items() if d in doys}
        peak = max(kp, key=kp.get) if kp else doys[0]
        ov["storm_start"] = max(doys[0], peak - 2)
        ctx.log(f"storm window of the 10-day figures from DOY {ov['storm_start']:03d} (" +
                (f"highest daily Kp sum of the period on DOY {peak:03d}, {kp[peak]:.1f})" if kp else "no Kp: first day)"))
    return ov


def cell_source(spec: str) -> str:
    nb, idx = spec.split("#")
    d = json.loads((NB_DIR / f"{nb}.ipynb").read_text(encoding="utf-8"))
    cells = ["".join(c["source"]) for c in d["cells"] if c["cell_type"] == "code" and "".join(c["source"]).strip()]
    return "\n\n".join(cells[int(k)] for k in idx.split("+"))      # 'nb#0+1+2' = cells run together (%run -i chain)


PRELUDE = """# --- VTEC Studio prelude (display only; the cell below is the original) ---
import os as _vo, warnings as _vw
_vw.filterwarnings("ignore", message="FigureCanvasAgg is non-interactive")
import numpy as _vnp
for _o, _n in (("in1d", "isin"), ("trapz", "trapezoid")):   # numpy >= 2.4 removed them; astropy < 8 (pymap3d) needs them
    if not hasattr(_vnp, _o) and hasattr(_vnp, _n):
        setattr(_vnp, _o, getattr(_vnp, _n))
try:                                                        # library-version adaptations (vtecstudio/compat.py)
    from vtecstudio import compat as _vcompat
    _vcompat.apply()
except Exception as _ve:                                    # noqa: BLE001
    print("compat not applied:", _ve)
import matplotlib as _vm
_vm.use("Agg")
import matplotlib.pyplot as _vp
_vp.show = lambda *a, **k: None
from matplotlib.axes import Axes as _VAx
if not getattr(_VAx, "_vtec_leg", False):
    _vleg0 = _VAx.legend
    def _vlegend(self, *a, **k):
        # A legend of more than 24 days (one line per day, e.g. a whole year of sample days) is unreadable and
        # pushes the axes off the page: the day lines get a colour by day of year and one colour bar instead.
        import re as _vre
        from matplotlib.lines import Line2D as _VL
        if a:
            return _vleg0(self, *a, **k)
        h, l = self.get_legend_handles_labels()
        days = [(hh, int(m.group(1))) for hh, ll in zip(h, l) if (m := _vre.match(r"\\s*DOY\\s*0*(\\d+)\\s*$", ll))]
        if len(l) <= 24 or len(days) < 10:
            return _vleg0(self, *a, **k)
        from matplotlib import cm as _vcm, colors as _vcol
        d0, d1 = min(d for _, d in days), max(d for _, d in days)
        nrm = _vcol.Normalize(d0, max(d1, d0 + 1))
        cmap = _vm.colormaps["viridis"] if hasattr(_vm, "colormaps") else _vcm.get_cmap("viridis")
        for hh, d in days:
            c = cmap(nrm(d))
            for f in ("set_color", "set_markerfacecolor", "set_markeredgecolor"):
                try:
                    getattr(hh, f)(c)
                except Exception:
                    pass
            hh.set_alpha(0.55)
            hh.set_label("_nolegend_")
        sm = _vcm.ScalarMappable(norm=nrm, cmap=cmap)
        sm.set_array([])
        self.figure.colorbar(sm, ax=self, pad=0.01, fraction=0.045).set_label("day of year", fontsize=8)
        rest = [(hh, ll) for hh, ll in zip(h, l) if not _vre.match(r"\\s*DOY\\s*0*(\\d+)\\s*$", ll)]
        hs = [x[0] for x in rest] + [_VL([], [], color=cmap(0.5), lw=1)]
        ls = [x[1] for x in rest] + [f"{len(days)} days, one line each (colour = day of year)"]
        k["ncol"] = 1
        return _vleg0(self, hs, ls, **k)
    _VAx.legend = _vlegend
    _VAx._vtec_leg = True
_vr = _vo.environ.get("VTEC_DOY_RANGE")
if _vr:                                   # zoom year-wide day-of-year / month axes to the processed period
    _d0, _d1 = (int(x) for x in _vr.split(","))
    _m0, _m1 = (int(x) for x in _vo.environ.get("VTEC_MONTH_RANGE", "1,12").split(","))
    from matplotlib.figure import Figure as _VF
    _vsave = _VF.savefig
    def _vzoom(self, *a, **k):
        for _ax in self.axes:
            _lab = (_ax.get_xlabel() or "").lower()
            _lo, _hi = _ax.get_xlim()
            if ("day of year" in _lab or "doy" in _lab) and _lo <= 2 and _hi >= 360:
                _ax.set_xlim(_d0 - 1, _d1 + 1)
            elif "month" in _lab and _lo <= 1.5 and _hi >= 11.5:
                _ax.set_xlim(_m0 - 0.6, _m1 + 0.6)
        return _vsave(self, *a, **k)
    _VF.savefig = _vzoom
# --- end of prelude ---
"""
# v0.22.8: legacy geom.subsolar / local_times have leap=18.0 written in (GPS - UTC since 2017). For cells that use them
# the default becomes GPS - UTC of each epoch's date (2014: 16 s); a value given by the cell is kept. legacy/src unchanged.
LEAP_PRELUDE = """# --- VTEC Studio: GPS - UTC of the date in local times (v0.22.8) ---
try:
    import geom as _vgeom
    from vtecstudio.timescale import leap_gps as _vleap
    if not getattr(_vgeom, "_vtec_leap", False):
        _vss0, _vlt0 = _vgeom.subsolar, _vgeom.local_times
        def _vsubsolar(t_gps, leap=None):
            return _vss0(t_gps, _vleap(t_gps) if leap is None else leap)
        def _vlocal_times(t_gps, lon, mlon, coeffs, leap=None):
            return _vlt0(t_gps, lon, mlon, coeffs, _vleap(t_gps) if leap is None else leap)
        _vgeom.subsolar, _vgeom.local_times, _vgeom._vtec_leap = _vsubsolar, _vlocal_times, True
except Exception as _ve:                                    # noqa: BLE001
    print("leap seconds of the date not applied:", _ve)
"""
EXAMPLE_STEPS = {"P3_03_C4": 2, "P3_03_C5": 3}
SAMPLE_DAY_STEPS = {"P3_05_C1"}                    # "on sample days": not every day of a long period     # their OPTIONS 'days' = example days of the figures


def example_days(ctx, n: int) -> list[int]:
    """First chosen day, the most-flagged day, last chosen day (unique, at most n)."""
    import pandas as pd
    doys = [d.timetuple().tm_yday for d in ctx.recipe.dates()]
    from .. import figio
    try:
        rd = figio.range_doys(figio.display_range(ctx.recipe))
    except ValueError:
        rd = None
    if rd:                                   # display range (panel 4): example days inside it
        doys = [d for d in doys if rd[0] <= d <= rd[1]] or doys
    pick = [doys[0]]
    f = ctx.year_root(ctx.years()[0]) / "outputs" / "P3_01" / "year_qc_flags.csv"
    try:
        F = pd.read_csv(f)
        F = F[F.doy.isin(doys)]
        col = "n_flag_kinds" if "n_flag_kinds" in F else None
        if col and len(F) and F[col].max() > 0:
            pick.append(int(F.sort_values([col, "doy"], ascending=[False, True]).doy.iloc[0]))
    except (OSError, ValueError, KeyError):
        pass
    pick.append(doys[-1])
    out = list(dict.fromkeys(pick))
    return (out + [d for d in doys if d not in out])[:n]


def with_opt_overrides(code: str) -> str:
    """Inserts, right after the cell's OPTIONS block, one line that applies overrides from the environment
    (VTEC_OPT, JSON). Without overrides the cell behaves exactly as the original."""
    i = code.find("\nOPT = {")
    j = code.find("\n}\n", i) if i >= 0 else -1
    if j < 0:
        return code
    inject = "\nimport json as _vj, os as _vo\nOPT.update(_vj.loads(_vo.environ.get('VTEC_OPT', '{}')))  # VTEC Studio\n"
    return code[:j + 2] + inject + code[j + 2:]


def replace_section(code: str, start_marker: str, stub: str) -> str:
    """Replaces one '# ---- N. title' section of a cell (up to the next '# ----' line) by stub code."""
    lines = code.splitlines(keepends=True)
    i = next((k for k, l in enumerate(lines) if l.startswith("# ---") and start_marker in l), None)
    if i is None:
        return code
    j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("# ---")), len(lines))
    return "".join(lines[:i + 1]) + stub.rstrip() + "\n" + "".join(lines[j:])


def short_period_overrides(ctx, keys: list[str]) -> dict:
    """The cells use only satellites seen on >= 60 days for their common bias-level series (a year assumption).
    For a shorter period the threshold becomes 3/4 of the processed days (at least 5)."""
    n = ctx.n_days()
    return {k: max(5, int(round(0.75 * n))) for k in keys} if n < 80 else {}


VDAYS = "import os as _vo2\n_VDAYS = [int(_x) for _x in _vo2.environ['COTE_DAYS'].split(',')]  # VTEC Studio: chosen days\n"


def patch(code: str, pattern: str, repl: str, what: str) -> str:
    """One exact, checked change of a cell line (regex, must match exactly once) - e.g. a hard-coded folder or the
    loop over all days of the year. A cell that no longer has the line stops with a clear message."""
    import re
    new, n = re.subn(pattern, lambda _m: repl, code, flags=re.M)
    if n != 1 and not (what.endswith("(every occurrence)") and n >= 1):
        raise RuntimeError(f"cannot adapt the cell ({what}): expected 1 match of {pattern!r}, found {n}")
    return new


OBS_GLOB = 'sorted((DATA / "observation").glob(f"*0.{YEAR % 100:02d}[dDoO]*")) if (DATA / "observation").exists() else []'
OBS_FROM_ENV = ('([__import__("pathlib").Path(__import__("os").environ["VTEC_OBS_FILE"])] '
                'if __import__("os").environ.get("VTEC_OBS_FILE") else ' + OBS_GLOB + ')')


# Cells that look for and decode observation files themselves (P3_01 Cell 3: GLONASS episodes) use the original
# day_chain.find_obs (RINEX 2 names '*DDD0.YYd*' only) and decode (RINEX 2 only). They are redirected to the same
# finder (station profile, program folders, layer-2 choice) and the same RINEX 2/3 reader with the layer-2 decode cache
# as the daily processing. The calls are replaced in the cell text, because the cell reloads day_chain itself.
OBS_CALLS = (("day_chain.find_obs(DATA, YEAR, d)", "_vtec_find_obs(DATA, YEAR, d)"),
             ("day_chain.decode(f)", "_vtec_decode(f)"))
OBS_PRELUDE = """# --- VTEC Studio: the station's observation files (any name, RINEX 2 or 3), as in the daily processing ---
import json as _vjs, sys as _vsy
from pathlib import Path as _VPa
if _vo.environ.get("VTEC_APP_ROOT") and _vo.environ["VTEC_APP_ROOT"] not in _vsy.path:
    _vsy.path.insert(0, _vo.environ["VTEC_APP_ROOT"])
from vtecstudio import legacy as _vlg
_vdch, = _vlg.load("day_chain")
_vlg.enable_rinex3(_vdch, _vo.environ.get("VTEC_DECODE_CACHE") or None)
_vdec, _vcache = _vdch.decode, getattr(_vdch, "_decode_cache", None)
_vobs = _vjs.loads(_VPa(_vo.environ["VTEC_OBS_MAP"]).read_text(encoding="utf-8"))
def _vtec_find_obs(data, year, doy):
    _p = _vobs.get(f"{int(year)}-{int(doy):03d}")
    return _VPa(_p) if _p else None
def _vtec_decode(path):
    _vdch._decode_cache = _vcache          # the cell reloads day_chain: keep the decode cache of layer 2
    return _vdec(path)
# --- end ---
"""


def obs_env(recipe, profile, year: int, folder: Path) -> dict:
    """Environment for OBS_PRELUDE: every observation file of the year found by the program's finder (JSON map
    'YYYY-DDD' -> path in folder), the layer-2 decode cache and the program folder."""
    from datetime import date
    from .. import legacy
    from ..registry import ROOT
    find = legacy.find_obs_for(recipe, profile)
    n = (date(year, 12, 31) - date(year, 1, 1)).days + 1
    m = {}
    for d in range(1, n + 1):
        f = find(recipe.data_root, year, d)
        if f is not None:
            m[f"{year}-{d:03d}"] = str(f)
    folder.mkdir(parents=True, exist_ok=True)
    fm = folder / f"obs_files_{year}.json"
    fm.write_text(json.dumps(m, indent=0), encoding="utf-8")
    cache = (legacy.decode_cache_dir(recipe.output_root, recipe.site) if getattr(recipe, "output_root", "") else "")
    return {"VTEC_OBS_MAP": str(fm), "VTEC_DECODE_CACHE": str(cache), "VTEC_APP_ROOT": str(ROOT), "_n": len(m)}


POSITION_KEYS = ("station_lat", "station_lon", "rec_lat", "rec_lon", "lon_rec", "rec_h_km")
# further station-dependent OPT keys of the cells (values for COTE): IPP-latitude bands (-90, -62) and magnetic noon (22 UT)
STATION_KEYS = ("lat_range", "mag_noon_ut", "station_mlat_project")
# figure-text lines in which the station name is written as plain text ("COTE 19 Feb 2024", "CODE GIM above COTE")
_TITLE_LINE = re.compile(r"suptitle\(|set_title\(|label=|set_[xy]label\(|log\.fig\(|series_plot\(")
_COTE_WORD = re.compile(r'\bCOTE\b(?!_)')
_COTE_POSS = re.compile(r"\bCOTE's\b")


NOTE_MARK = "[note of the original study, written for COTE (Antarctica); its numbers and physics are COTE's] "
_NOTE_LINE = re.compile(r"^(\s*)(WHY:|WHAT|HOW TO READ:)")
_NOTE_HTML = re.compile(r"(<p>(?:<i>\[note of the original study[^<]*</i> )?(?:WHY:|WHAT|HOW TO READ:).*?</p>)", re.S)


# product file names written as text (README, log lines): COTE_2024DDD_veq.csv, COTE_YYYYDDD_..., README_COTE_2024 -
# the program writes these files under the station's name, so the text must say so too (v0.21.11)
_COTE_FILE = re.compile(r"\bCOTE_(?=\d{4}|YYYY|<year>|\{YEAR\})|(?<=README_)COTE_")


# column names of the original code (GIM_cote, gim_cote_mean, gim_rms_cote_mean): shown as '_station' in what the user
# reads (logs, reports); the CSV files keep their columns, which other cells read (v0.21.15, ONSA report)
_COTE_COL = re.compile(r"(?<=[A-Za-z0-9])_cote(?=_|\b)")


def column_text(text: str) -> str:
    return _COTE_COL.sub("_station", text)


def _rename(text: str, site: str) -> str:
    return column_text(_COTE_WORD.sub(site, _COTE_POSS.sub(f"{site}'s", _COTE_FILE.sub(f"{site}_", text))))


def station_text(text: str, site: str) -> str:
    """The original cells were written for the station COTE: in what they print and in their HTML logs the word
    'COTE' becomes the station processed (file names such as COTE_2024... are not touched - they are renamed by the
    program itself). Text only; the computation is unchanged.
    Exception (v0.21.1): the cells' explanatory notes (WHY / WHAT / HOW TO READ) describe COTE's own physics (polar
    cap, MLAT -80, sun below the horizon in June-July ...). Renamed, they would say false things about the station
    processed, so they keep 'COTE' and are marked as notes of the original study."""
    if not site or site == "COTE":
        return text
    if "<p>" in text:                                            # HTML log
        parts = _NOTE_HTML.split(text)
        return "".join((p_.replace("<p>", "<p><i>" + NOTE_MARK.strip() + "</i> ", 1) if NOTE_MARK.strip() not in p_
                        else p_) if i % 2 else _rename(p_, site) for i, p_ in enumerate(parts))
    out = []
    for ln in text.split("\n"):
        m = _NOTE_LINE.match(ln)
        out.append(ln if ln.lstrip().startswith(NOTE_MARK.strip()) else
                   (m.group(1) + NOTE_MARK + ln[len(m.group(1)):]) if m else _rename(ln, site))
    return "\n".join(out)


def _logs_station_text(logs: Path, site: str, since: float) -> None:
    """The cells' HTML / JSON logs written by this step: the station's code instead of COTE."""
    if not site or site == "COTE" or not logs.exists():
        return
    for f in list(logs.glob("*_log.html")) + list(logs.glob("*_log.json")):
        try:
            if f.stat().st_mtime < since - 1:
                continue
            s = f.read_text(encoding="utf-8")
            parts = re.split(r"(base64,[A-Za-z0-9+/=]+)", s)          # embedded images are left untouched
            new = "".join(p_ if i % 2 else station_text(fix_gim_exclusion(p_), site) for i, p_ in enumerate(parts))
            if new != s:
                f.write_text(new, encoding="utf-8")
        except OSError:
            pass


# README / log (written by legacy/src/final_export.py): "...; GIM days none excluded because the\n   GIM is poorly
# constrained near COTE then). L contains ..." - the reason is COTE's (days 315-332) and false when nothing is excluded.
# v0.21.12: "...; no GIM day excluded).\n   L contains ..." (also repairs the v0.21.11 wording "GIM days no GIM day
# excluded)\n   . L contains").
_GIM_EXC_EMPTY = re.compile(r"GIM days none excluded because the[ \t]*\n([ \t]*)GIM is poorly constrained near \w+ then\)\.[ \t]*")
_GIM_EXC_V2111 = re.compile(r"GIM days no GIM day excluded\)[ \t]*\n([ \t]*)\.[ \t]*")
GIM_EXC_A = "GIM days none excluded because the"
_GIM_EXC_B = re.compile(r"^(\s*)GIM is poorly constrained near \w+ then\)\.\s*")
_GIM_EXC_CUT = re.compile(r"^\s*GIM is poorly constrained near \w+ ?t?h?e?n?$")   # line cut by the README preview


def fix_gim_exclusion(text: str) -> str:
    """The README sentence on excluded GIM days when no day is excluded (see _GIM_EXC_EMPTY)."""
    text = _GIM_EXC_EMPTY.sub(lambda m: "no GIM day excluded).\n" + m.group(1), text)
    return _GIM_EXC_V2111.sub(lambda m: "no GIM day excluded).\n" + m.group(1), text)


class GimExclusionLines:
    """The same repair for the cell's printed output, which arrives line by line."""
    def __init__(self):
        self.prev = False

    def __call__(self, line: str) -> str:
        if self.prev:
            self.prev = False
            m = _GIM_EXC_B.match(line)
            if m:
                return m.group(1) + line[m.end():]
            if _GIM_EXC_CUT.match(line):
                return ""                    # v0.21.13: the cut preview line (TRO1 log: "... near TRO1 th")
        if GIM_EXC_A in line:
            self.prev = True
            return line.replace(GIM_EXC_A, "no GIM day excluded).")
        return line


def fix_readmes(final: Path, site: str, since: float) -> None:
    """README_<SITE>_<year>_VTEC*.txt of the export are written by legacy/src/final_export.py (not changed) with
    COTE's name: file names COTE_2024DDD_..., 'Station: COTE', 'above COTE'. For another station the text is rewritten
    with the station's code (v0.21.11). COTE's GIM-exclusion sentence is reduced when no day is excluded."""
    if not site or site == "COTE" or not final.exists():
        return
    for f in final.glob("README_*.txt"):
        try:                                   # every README of this period (also one written by an earlier run)
            t = f.read_text(encoding="utf-8")
            new = fix_gim_exclusion(t)
            new = _rename(new, site)
            if new != t:
                f.write_text(new, encoding="utf-8")
        except OSError:
            pass


def site_in_titles(code: str, site: str) -> str:
    """Writes the station code instead of 'COTE' in the cells' figure titles, labels and legends (text only;
    the cells' explanatory notes about COTE's physics are left as they are)."""
    out = []
    for ln in code.splitlines(keepends=True):
        if _TITLE_LINE.search(ln) and not ln.lstrip().startswith("#"):
            ln = _COTE_WORD.sub(site, ln.replace('"COTE"', "\0")).replace("\0", '"COTE"')
        out.append(ln)
    return "".join(out)


def station_values(llh) -> dict:
    """Station-dependent OPT values of the cells from the station's position."""
    from .. import stations
    lat, lon = llh[0], llh[1]
    lo = max(-90.0, 2.0 * math.floor((lat - 12.0) / 2.0))      # IPPs at el >= 10 deg, 350 km: within ~ +-11 deg
    hi = min(88.0, 2.0 * math.ceil((lat + 12.0) / 2.0))
    return {"lat_range": [lo, hi], "mag_noon_ut": float(stations.magnetic_noon_ut(lat, lon)),
            "station_mlat_project": round(float(stations.dipole(lat, lon)[0]), 2)}


GAP_S = 900          # VEq further than 15 min from any observation of the day = extrapolated, not measured


def mask_veq_gaps(ctx) -> list:
    """The daily fit (batch.py) evaluates VEq and its sd on the full 24-h grid, also where the day has no data (a
    file that ends at 12 UT): there VEq is an extrapolation of the fit and sd grows without limit. Sets VEq / sd /
    sdtot of the FINAL veq files to empty at epochs further than GAP_S from any observation. Days with full
    coverage are not rewritten. Returns [(doy, masked 5-min epochs)]."""
    import numpy as np
    import pandas as pd
    out = []
    for y in sorted({d.year for d in ctx.recipe.dates()}):
        fin = ctx.year_root(y) / "outputs" / "FINAL"
        for d in sorted(d.timetuple().tm_yday for d in ctx.recipe.dates() if d.year == y):
            fq = fin / f"{ctx.recipe.site.upper()}_{y}{d:03d}_veq.csv"
            fv = fin / f"{ctx.recipe.site.upper()}_{y}{d:03d}_vtec.csv.gz"
            if not (fq.exists() and fv.exists()):
                continue
            try:
                Q = pd.read_csv(fq)
                tv = np.unique(pd.read_csv(fv, usecols=["t_gps"]).t_gps.to_numpy())
            except (OSError, ValueError):
                continue
            if "t_gps" not in Q or not len(tv):
                continue
            k = np.clip(np.searchsorted(tv, Q.t_gps.to_numpy()), 1, len(tv) - 1)
            dist = np.minimum(np.abs(Q.t_gps.to_numpy() - tv[k - 1]), np.abs(tv[k] - Q.t_gps.to_numpy()))
            cols = [c for c in Q if c.startswith(("veq_", "sd_", "sdtot_"))]
            gap = (dist > GAP_S) & Q[cols].notna().any(axis=1).to_numpy()
            if gap.any() and cols:
                Q.loc[gap, cols] = np.nan
                Q.to_csv(fq, index=False, float_format="%.4f")
                out.append((d, int(gap.sum())))
    if out:
        ctx.log("VEq left empty where the day has no observations (no extrapolation of the daily fit): "
                + ", ".join(f"DOY {d:03d} {n * 5 // 60} h {n * 5 % 60:02d} min" for d, n in out))
    from .. import gapfix                     # v0.22.27 (NYAL 2024): offsets / README without the emptied hours
    gapfix.run(ctx)
    return out


def station_llh(ctx):
    """(lat, lon, h_m) of the station from the RINEX header of its observation file (WGS84)."""
    import math
    from .. import rinex3
    f = station_obs_file(ctx)
    if f is None:
        return None
    try:
        xyz = None
        for ln in rinex3.open_text(f, limit=60000).splitlines()[:600]:
            if ln[60:].strip() == "APPROX POSITION XYZ":
                xyz = [float(ln[14 * k: 14 * k + 14]) for k in range(3)]
                break
            if "END OF HEADER" in ln:
                break
        if not xyz or not any(xyz):
            return None
        x, y, z = xyz
        a, e2 = 6378137.0, 6.69437999014e-3
        lon = math.atan2(y, x)
        p = math.hypot(x, y)
        lat = math.atan2(z, p * (1 - e2))
        h = 0.0
        for _ in range(8):
            n = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
            h = p / math.cos(lat) - n
            lat = math.atan2(z, p * (1 - e2 * n / (n + h)))
        return math.degrees(lat), math.degrees(lon), h
    except Exception:
        return None


def no_obs_days(ctx, year: int) -> list[int]:
    """Chosen days of the year without an observation file (the program's finder)."""
    from .. import legacy
    find = legacy.find_obs_for(ctx.recipe, ctx.profile)
    return [d.timetuple().tm_yday for d in ctx.recipe.dates() if d.year == year
            and find(ctx.recipe.data_root, year, d.timetuple().tm_yday) is None]


def station_obs_file(ctx):
    """An observation file of the station in the chosen period (for its header position), via the program's
    folders and patterns (RINEX 2 or RINEX 3 names)."""
    from .. import legacy
    find = legacy.find_obs_for(ctx.recipe, ctx.profile)
    for d in ctx.recipe.dates():
        f = find(ctx.recipe.data_root, d.year, d.timetuple().tm_yday)
        if f is not None:
            return f
    return None


# P3_03 Cell 2 (Fig 14a): the automatic quiet 10-day window allowed ONE day without data (notna().sum() < W - 1), so
# a window with a missing day (TRO1: DOY 176-185 holds the missing DOY 180) was chosen and the figure had a gap.
# v0.21.11: every day of the automatic quiet window must have a product.
QUIET_FULL = ("dev.loc[list(dd)].notna().sum() < W - 1", "dev.loc[list(dd)].notna().sum() < W")
# P3_03 Cell 2 (Fig 14a), v0.22.3: when no complete quiet window was found within +-quiet_search_days of the storm,
# the cell took DOY storm-30 blindly (ONS1 2024: DOY 99-108 with no product file, "mean deviation nan"). Now it
# searches the whole period, then takes the window with the most product days and says so; a storm window without
# product days is named too.
QUIET_FALLBACK = ("    q0 = best[0] if best else max(1, s0 - 30)",
                  "    if best is None:\n"
                  "        for a in range(1, ndays - W + 2):\n"
                  "            dd = range(a, a + W)\n"
                  "            if any(x in range(s0, s0 + W) for x in dd) or fday.loc[list(dd)].any() or "
                  "dev.loc[list(dd)].notna().sum() < W:\n"
                  "                continue\n"
                  "            m = float(dev.loc[list(dd)].mean())\n"
                  "            if best is None or m < best[1]:\n"
                  "                best = (a, m)\n"
                  "        if best is not None:\n"
                  "            log.note(f'No complete quiet {W}-day window within +-{OPT[\"quiet_search_days\"]} d of the "
                  "storm: the quietest complete window of the whole period is used (DOY {best[0]}-{best[0] + W - 1}).', 'warn')\n"
                  "    if best is None:\n"
                  "        _cnt = [(int(dev.loc[list(range(a, a + W))].notna().sum()), a) for a in range(1, ndays - W + 2)\n"
                  "                if not any(x in range(s0, s0 + W) for x in range(a, a + W))]\n"
                  "        _k, _a = max(_cnt) if _cnt else (0, max(1, s0 - 30))\n"
                  "        best = (_a, np.nan)\n"
                  "        log.note(f'No {W}-day window with a product on every day (VTEC Studio v0.22.3): the window with the "
                  "most product days is shown, DOY {_a}-{_a + W - 1} ({_k} of {W} days with a product).', 'warn')\n"
                  "    q0 = best[0]\n"
                  "    _sn = int(dev.loc[[d for d in range(s0, s0 + W) if d in dev.index]].notna().sum())\n"
                  "    if _sn < W:\n"
                  "        log.note(f'The storm window DOY {s0}-{s0 + W - 1} has a product on {_sn} of {W} days: its "
                  "panel has gaps (days without a product are not filled).', 'warn')")
# P3_03 Cell 1 (README): the station position came from DATA/observation/*.24d (COTE's RINEX 2 layout); for any
# other layout it was 'nan'. v0.21.11: the station's own observation file found by the program (VTEC_OBS_FILE).
README_OBS = ('obs = sorted((DATA / "observation").glob(f"*0.{YEAR % 100:02d}[dDoO]*")) if (DATA / "observation").exists() else []',
              'obs = ([Path(os.environ["VTEC_OBS_FILE"])] if os.environ.get("VTEC_OBS_FILE") else []) or '
              '(sorted((DATA / "observation").glob(f"*0.{YEAR % 100:02d}[dDoO]*")) if (DATA / "observation").exists() else [])')
README_XYZ = ("XYZ = gimcmp.rec_xyz(obs[0]) if obs else (np.nan, np.nan, np.nan)",
              "try:\n    XYZ = gimcmp.rec_xyz(obs[0]) if obs else (np.nan, np.nan, np.nan)\n"
              "except (OSError, ValueError):   # VTEC Studio: a header the cell cannot read (e.g. .Z)\n"
              "    XYZ, obs = (np.nan, np.nan, np.nan), []")

# P3_03 Cell 1: "[OK] Level terms reproduce P3_02 Cell 2: ." - with no expected values for this station (only COTE has
# them) the list is empty. v0.21.12: says that the measured level terms are used.
LEVEL_NOTE = ('log.note(f"Level terms reproduce P3_02 Cell 2: {\', \'.join(chk)}. Systematic',
              'log.note((f"Level terms reproduce P3_02 Cell 2: {\', \'.join(chk)}. " if chk else "Level terms measured on '
              'the days of this period (no expected values for this station to compare with). ") + f"Systematic')
# P3_03 Cell 2 (read-back): days without an observation file have no product files - expected, not a failure.
# v0.21.12: they are reported apart (VTEC_NO_OBS_DAYS from the program's file finder); WARN only for real failures.
READBACK_BAD = ('if len(bad):\n    log.table(bad, "Days failing a check", max_rows=40)',
                '_vno = {int(_x) for _x in __import__("os").environ.get("VTEC_NO_OBS_DAYS", "").split(",") if _x}\n'
                'nod = bad[bad.doy.isin(_vno) & ~bad.vtec_file & ~bad.veq_file]\n'
                'bad = bad.drop(nod.index)\n'
                'if len(nod):\n'
                '    log.note(f"{len(nod)} day(s) without an observation file have no product files, as expected "\n'
                '             f"(DOY {\', \'.join(str(int(_d)) for _d in nod.doy)}) - not a read-back failure.", "info")\n'
                'if len(bad):\n    log.table(bad, "Days failing a check", max_rows=40)')
# v0.22.24 (HYDE one-day test): the read-back looped over every day of the year ("days expected 365 ... vtec file
# missing 364 ... [WARN] 364 day(s) fail"). It now checks the chosen days (COTE_DAYS); a year run chooses every day,
# so its table is the same.
READBACK_DAYS = [
    ('for d in range(1, ndays + 1):\n    fv, fq = FIN',
     '_RBD = [int(_x) for _x in __import__("os").environ.get("COTE_DAYS", "").split(",") if _x] or list(range(1, ndays + 1))\n'
     'for d in _RBD:  # VTEC Studio v0.22.24: the chosen days\n    fv, fq = FIN'),
    ('chk = [("days expected", ndays),', 'chk = [("days expected", len(_RBD)),'),
    ('log.note(f"Read-back PASSED for all {ndays - len(nod)} days with data',
     'log.note(f"Read-back PASSED for all {len(_RBD) - len(nod)} days with data')]
# P3_02 Cell 1 with fewer than 5 days: a short period, not bad data (v0.22.24)
C1_FEW = ('log.note("Fewer than 5 days compared - nothing to analyse.", "bad")',
          'log.note(f"Fewer than 5 days compared ({len(D)}) - the multi-day analysis needs >= 5 days; the daily '
          'comparison above is complete (VTEC Studio v0.22.24: a short period, not a data problem).", "info")')

# P3_02 Cell 2 with fewer than 5 M4 days (v0.22.26)
C2_FEW = ('log.note("Fewer than 5 M4 days - nothing to analyse yet.", "warn")',
          'log.note(f"Fewer than 5 M4 days ({len(OK)}) - the multi-day analysis (regression of the levels, GIM re-check) '
          'needs >= 5 days; the M4 days themselves are complete (VTEC Studio v0.22.26: a short period).", "info")')

READBACK_OK = ('log.note(f"Read-back PASSED for all {ndays} days (files, README columns, 5-min grid).", "ok")',
               'log.note(f"Read-back PASSED for all {ndays - len(nod)} days with data (files, README columns, 5-min '
               'grid).", "ok")')

# P3_05 Cells 1 and 2 (v0.21.18, reminder M2): the zero crossing of mean(VEq - GIM) is NaN when the mean keeps one sign
# over the whole height grid (Cell 1: 350-900 km, Cell 2: 300-1200 km) - e.g. TRO1 June (optimum ~340 km), ONSA 4 of 12
# sample days. The number stays NaN (no invented height), a column H_cross_note says on which side of the grid the
# crossing would lie, and the log explains it.
CROSS_NOTE_FN = '''
def _vtec_cross_note(h, y):
    """Where mean(VEq - GIM) crosses 0 when it does not inside the grid: 'below <first> km' / 'above <last> km'."""
    import numpy as _np
    h, y = _np.asarray(h, float), _np.asarray(y, float)
    ok = _np.isfinite(h) & _np.isfinite(y)
    h, y = h[ok], y[ok]
    if len(h) < 2:
        return "too few heights"
    o = _np.argsort(h)
    h, y = h[o], y[o]
    if _np.any(y[:-1] * y[1:] <= 0):
        return "inside the grid"
    side = "+" if y[0] > 0 else "-"
    a = _np.abs(y)
    if a[0] < a[-1] and a[0] <= a.min() + 1e-12:
        return f"below {h[0]:.0f} km (mean {side} at every height, smallest at the low edge)"
    if a[-1] < a[0] and a[-1] <= a.min() + 1e-12:
        return f"above {h[-1]:.0f} km (mean {side} at every height, smallest at the high edge)"
    return f"none (mean {side} at every height, smallest |mean| {a.min():.2f} TECU at {h[int(_np.argmin(a))]:.0f} km)"
'''
CROSS_NOTE = [
    # Cell 1: per sample day
    ('                 "H_cross_mean_km": crossing(g.H_km, g.veq_minus_gim_mean),\n',
     '                 "H_cross_mean_km": crossing(g.H_km, g.veq_minus_gim_mean),\n'
     '                 "H_cross_note": _vtec_cross_note(g.H_km, g.veq_minus_gim_mean),\n'),
    ('OH = pd.DataFrame(OPTH)\n',
     'OH = pd.DataFrame(OPTH)\n'
     '_vnc = OH[OH.H_cross_mean_km.isna()] if "H_cross_mean_km" in OH else OH.iloc[:0]\n'
     'if len(_vnc):\n'
     '    _vside = "; ".join(f"DOY {int(_r.doy)}: {_r.H_cross_note}" for _r in _vnc.itertuples())\n'
     '    log.note(f"{len(_vnc)} of {len(OH)} sample day(s) have no zero crossing of mean(VEq - GIM) between "\n'
     '             f"{min(HS):.0f} and {max(HS):.0f} km (H_cross_mean_km empty): the mean keeps one sign over the whole "\n'
     '             f"grid. Column H_cross_note gives the side - {_vside}. Not a failure; the RMS minimum is still "\n'
     '             "defined.", "info")\n'),
    # Cell 2: every day of the scan + the comparison table with Cell 1
    ('"H_cross_mean_km": crossing(h, mn),\n',
     '"H_cross_mean_km": crossing(h, mn), "H_cross_note": _vtec_cross_note(h, mn),\n'),
    ('pd.read_csv(f1)[["doy", "H_cross_mean_km", "H_min_rms_km", "H_min_sigG_km"]]',
     'pd.read_csv(f1).reindex(columns=["doy", "H_cross_mean_km", "H_cross_note", "H_min_rms_km", "H_min_sigG_km"])'),
    ('OD[["doy", "H_opt_rms_km", "H_cross_mean_km"]]', 'OD[["doy", "H_opt_rms_km", "H_cross_mean_km", "H_cross_note"]]'),
    ('    log.table(CC.round(0), "Cell 1 re-fit vs this scan on the sample days (heights in km)")\n',
     '    log.table(CC.round(0), "Cell 1 re-fit vs this scan on the sample days (heights in km)")\n'
     '    _vnc = int(CC.refit_H_cross_mean_km.isna().sum()), int(CC.scan_H_cross_mean_km.isna().sum())\n'
     '    if any(_vnc):\n'
     '        log.note(f"Empty crossing heights (re-fit {_vnc[0]}, scan {_vnc[1]} of {len(CC)} days): mean(VEq - GIM) "\n'
     '                 "keeps one sign over the height grid of that cell (re-fit 350-900 km, scan 300-1200 km); the "\n'
     '                 "H_cross_note columns tell on which side the crossing lies. Not a failure.", "info")\n'),
]
CROSS_NOTE_STEPS = {"P3_05_C1", "P3_05_C2"}
# P3_03 Cell 6 (v0.21.18, reminder M4): the cached hourly curves have a text column 'flag' that is empty on most rows
# (quiet days) and holds the QC flag text on a few -> pandas guessed its type per chunk (DtypeWarning). Read as text.
DDM_CACHE_DTYPE = ('H = pd.read_csv(f_h) if (OPT["use_cache"] and f_h.exists()) else None',
                   'H = pd.read_csv(f_h, dtype={"flag": str, "src": str}) if (OPT["use_cache"] and f_h.exists()) else None')
# A change of how the program adapts a cell that changes its RESULTS (tables, columns) - part of the step's code
# fingerprint, so the step recomputes once on an existing period (plan reason "code").
# v0.22.8 (WTZZ 2024): P3_02 Cell 1 took the MEAN of the per-satellite deviations as the day's M3 common level, so one
# corrupt arc (R19 DOY 109, b_M3 -176768 TECU) made L_M3 ~ -4000 on that day, Pearson r -0.04 (Spearman -0.84) and the
# verdict MIXED. The satellite-days with corrupt arcs (arccheck, the same rules as before M4) are left out of the level
# test, and when Pearson and Spearman disagree strongly the rank correlation decides (both written in the log).
C1_LEVEL = ('SBd = SBY[SBY.doy.isin(D.doy)] if len(SBY) else pd.DataFrame(columns=["doy", "sv"])\n',
            'SBd = SBY[SBY.doy.isin(D.doy)] if len(SBY) else pd.DataFrame(columns=["doy", "sv"])\n'
            'SBd = _vtec_drop_corrupt(SBd)\n')
C1_RUSE = ('r_use = f1c.r if f1c is not None and np.isfinite(f1c.r) else (f1.r if f1 is not None else np.nan)\n',
           'r_use = f1c.r if f1c is not None and np.isfinite(f1c.r) else (f1.r if f1 is not None else np.nan)\n'
           'r_use = _vtec_r_check(r_use, f1c if (f1c is not None and np.isfinite(f1c.r)) else f1)\n')
C1_PRELUDE = r'''
def _vtec_drop_corrupt(SB):
    """VTEC Studio v0.22.8: satellite-days with corrupt arcs (VTEC_C1_DROP) left out of the common-level test."""
    import json as _j, os as _o
    from pathlib import Path as _P
    f = _o.environ.get("VTEC_C1_DROP", "")
    if not f or not _P(f).exists() or not len(SB):
        return SB
    m = _j.loads(_P(f).read_text(encoding="utf-8"))
    bad = {(int(d), s) for d, svs in m.items() for s in svs}
    k = [(int(d), s) in bad for d, s in zip(SB.doy, SB.sv)]
    if any(k):
        txt = ", ".join(f"DOY {int(d):03d} {s}" for (d, s), b in zip(zip(SB.doy, SB.sv), k) if b)
        log.note(f"VTEC Studio: {sum(k)} satellite-day(s) with a corrupt arc left out of the common-level test "
                 f"(the same rule as before M4; outputs/P3_02/m4/corrupt_arcs_<year>.csv): {txt}", "warn")
    return SB[[not b for b in k]]


def _vtec_r_check(r, f):
    """VTEC Studio v0.22.8: when Pearson r and Spearman rho disagree strongly (|r - rho| > 0.3 - outliers), the rank
    correlation decides; both are reported."""
    import numpy as _n
    try:
        rho = float(f["spearman"])
    except Exception:                                       # noqa: BLE001
        return r
    if _n.isfinite(r) and _n.isfinite(rho) and abs(r - rho) > 0.3:
        log.note(f"VTEC Studio: Pearson r {r:+.2f} and Spearman rho {rho:+.2f} disagree (outlier days) - the verdict "
                 f"uses Spearman rho {rho:+.2f}.", "warn")
        return rho
    return r
'''
# v0.22.10 (COTE 2014, no GLONASS in the observation files): the daily status has no GPS-alone - GLONASS-alone
# columns (batch.py writes them only when both systems are fitted) and P3_01 Cell 3 stopped with KeyError
# 'GmR_veq_rms_mslm' - every later step was skipped. With one system the columns are added empty (no GmR flag).
ONE_SYSTEM = ("S = batch.status_table(C)\n",
              "S = batch.status_table(C)\n"
              "for _vc in ('GmR_veq_mean_mslm', 'GmR_veq_rms_mslm', 'GmR_veq_mean_p350', 'GmR_veq_rms_p350'):\n"
              "    if _vc not in S:\n"
              "        S[_vc] = float('nan')        # VTEC Studio: one satellite system only - no GPS vs GLONASS test\n")
# v0.22.16 (N12, KIR0 2024): the GIM re-check of P3_02 Cell 2 warned "M4 does not remove the level noise" because the
# day-to-day correlation of (M4 - GIM) with the M3 level was +0.41 - but its slope was only 0.10 (a tenth of the M3
# level wander, ~0.3 TECU) and the scatter had dropped from 2.43 to 0.80 TECU, at the GIM's own floor. A correlation
# alone is not the test: the remaining dependence must also be LARGE. Accepted when the scatter drops and either
# |r| < 0.3 or |slope| < 0.15. No result changes (only the verdict text), so the step's fingerprint is not changed.
M4_RECHECK = ("    good = abs(r4) < 0.3 and s4 < s3\n",
              "    _row = fr.loc['M4 - GIM vs M3 level, day-to-day']\n"
              "    _k4 = float(_row['slope_ols']) if 'slope_ols' in fr.columns else float('nan')\n"
              "    _t4 = float(_row['slope_ts']) if 'slope_ts' in fr.columns else _k4   # v0.22.22: robust (Theil-Sen)\n"
              "    _q4 = float(_row['spearman']) if 'spearman' in fr.columns else r4\n"
              "    good = s4 < s3 and (abs(r4) < 0.3 or abs(_k4) < 0.15 or abs(_q4) < 0.3 or abs(_t4) < 0.15)   # VTEC Studio v0.22.16 (N12), v0.22.22\n"
              "    print(f\"[VTEC Studio v0.22.22] GIM re-check rule: the scatter must drop (M3 {s3:.2f} -> M4 {s4:.2f}) and \"\n"
              "          f\"the remaining dependence on the M3 level must be small: |r| < 0.3 or |slope| < 0.15, ordinary or \"\n"
              "          f\"robust (r {r4:+.2f}, Spearman {_q4:+.2f}, slope {_k4:+.3f}, Theil-Sen slope {_t4:+.3f} TECU per TECU; \"\n"
              "          f\"the robust values are not moved by one broken day)\")\n")
ADAPT_REV = {"P3_05_C1": "\n# VTEC Studio adaptation: v0.21.18 crossing note\n",
             "P3_05_C2": "\n# VTEC Studio adaptation: v0.21.18 crossing note\n",
             "P3_03_C2": "\n# VTEC Studio adaptation: v0.22.3 quiet-window fallback\n",
             "P3_02_C1": "\n# VTEC Studio adaptation: v0.22.8 corrupt satellite-days out of the level test; Spearman check\n"}


def cross_note(code: str) -> tuple[str, int]:
    """P3_05 Cells 1/2: adds H_cross_note + the log note (each replaced line must occur at most once)."""
    n = 0
    for a, b in CROSS_NOTE:
        k = code.count(a)
        if k > 1:
            raise RuntimeError(f"cannot adapt the cell (crossing note): {k} matches of {a.strip()[:60]!r}")
        if k == 1:
            code, n = code.replace(a, b), n + 1
    if n:
        code = CROSS_NOTE_FN + code
    return code, n

EMPTY_EXCLUDE = [
    ('("days scanned / used (excluded DOY %d-%d)" % (min(EXC), max(EXC)), ',
     '(("days scanned / used (excluded DOY %d-%d)" % (min(EXC), max(EXC))) if EXC else "days scanned / used", '),
    ("ax.axvspan(min(EXC), max(EXC) + 1, color=", "EXC and ax.axvspan(min(EXC), max(EXC) + 1, color="),
    # P3_02 Cell 3 (validation figures): table and figure titles (v0.21.1 - full POTS year: min() of an empty list)
    ('f"{min(EXC)}-{max(EXC)} excluded (daily mean: level agreement; daily RMS: total agreement)")',
     '+ (f"{min(EXC)}-{max(EXC)} excluded" if EXC else "none excluded") '
     '+ " (daily mean: level agreement; daily RMS: total agreement)")'),
    ('f"(grey: DOY {min(EXC)}-{max(EXC)}, excluded)", y=1.0)',
     '+ (f"(grey: DOY {min(EXC)}-{max(EXC)}, excluded)" if EXC else ""), y=1.0)')]

# Read-back cell (Fig 14b): only the seasons that have days in the period (v0.21.1: a period inside one or two seasons
# stopped with KeyError 0.5), and the axis labels with the station processed.
EMPTY_EXCLUDE += [
    ('use = (V.in_span == 1) & V[SER].notna() & (~V.flag if OPT["exclude_flagged"] else True)\n',
     'use = (V.in_span == 1) & V[SER].notna() & (~V.flag if OPT["exclude_flagged"] else True)\n'
     'SEAS_ALL_ = dict(SEAS)\n'
     'SEAS = {_k: _v for _k, _v in SEAS.items() if (use & (V.season == _k)).any()}  # VTEC Studio: seasons with days\n'
     'if not SEAS and OPT["exclude_flagged"]:  # VTEC Studio v0.22.23 (HYDE, 1 day): every day flagged\n'
     '    use = (V.in_span == 1) & V[SER].notna()\n'
     '    SEAS = {_k: _v for _k, _v in SEAS_ALL_.items() if (use & (V.season == _k)).any()}\n'
     '    OPT["exclude_flagged"] = False\n'
     '    log.note("Fig 14b: every day of the period is flagged - the seasonal curves use the flagged days "\n'
     '             "(otherwise there would be no curve); read them with the flags in mind.", "warn")\n'),
    ('("UT (h)", "mean local time at COTE (h)", "magnetic local time at COTE (h)")',
     '("UT (h)", f"mean local time at {SITE} (h)", f"magnetic local time at {SITE} (h)")')]

# Seasons of the read-back cell (Fig 14b) were written for COTE (southern hemisphere): DJF = summer. For a northern
# station the names follow its hemisphere (v0.21.1).
SEAS_SOUTH = ('SEAS = {"summer (DJF)": (12, 1, 2), "autumn (MAM)": (3, 4, 5), "winter (JJA)": (6, 7, 8), '
              '"spring (SON)": (9, 10, 11)}')
SEAS_NORTH = ('SEAS = {"winter (DJF)": (12, 1, 2), "spring (MAM)": (3, 4, 5), "summer (JJA)": (6, 7, 8), '
              '"autumn (SON)": (9, 10, 11)}')
SC_SOUTH = ('SC = {"summer (DJF)": "tab:red", "autumn (MAM)": "tab:orange", "winter (JJA)": "tab:blue", '
            '"spring (SON)": "tab:green"}')
SC_NORTH = ('SC = {"winter (DJF)": "tab:blue", "spring (MAM)": "tab:green", "summer (JJA)": "tab:red", '
            '"autumn (SON)": "tab:orange"}')


def seasons_for(code: str, lat: float | None) -> str:
    """Season names of the station's hemisphere (the cells name them for COTE, southern hemisphere)."""
    if lat is None or SEAS_SOUTH not in code:
        return code
    if lat >= 0:
        code = code.replace(SEAS_SOUTH, SEAS_NORTH).replace(SC_SOUTH, SC_NORTH)
        code = code.replace("per austral season", "per season (northern hemisphere)")
    else:
        code = code.replace("per austral season", "per season (southern hemisphere)")
    return code


def ecef(lat: float, lon: float, h: float) -> tuple[float, float, float]:
    """WGS84 geodetic (deg, deg, m) -> ECEF (m)."""
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    la, lo = math.radians(lat), math.radians(lon)
    n = a / math.sqrt(1 - e2 * math.sin(la) ** 2)
    return (round((n + h) * math.cos(la) * math.cos(lo), 4), round((n + h) * math.cos(la) * math.sin(lo), 4),
            round((n * (1 - e2) + h) * math.sin(la), 4))


def gim_folder(ctx, year: int):
    """Folder with the CODE IONEX files of the year: the data item 'gim' of the recipe / profile, else the folder that
    Global data (L1.1) found most CODE GIMs in. None when neither exists (the cell's own default stays)."""
    from .. import datacheck, globalprod
    prof = (ctx.profile.get("data_items") or {}).get("gim", {})
    tmpl = (ctx.recipe.folders or {}).get("gim") or prof.get("folder") or "{data_root}/GIM_{yyyy}"
    try:
        from datetime import date
        f = Path(datacheck._fill(tmpl, ctx.recipe.site, date(year, 1, 1), ctx.recipe.data_root))
        if f.exists() and any(f.iterdir()):
            return f
    except (OSError, ValueError, KeyError):
        pass
    t = globalprod.root(ctx.out_dir, year) / "tables" / f"L1_1_files_{year}.csv"
    if t.exists():
        F = pd.read_csv(t)
        F = F[(F.kind == "gim") & (F.centre == "COD")]
        if len(F):
            return Path(F.folder.value_counts().index[0])
    return None


# The step fingerprint (workspace.py) holds the cell source and the options of the screen, not the values the program
# sets itself (station position, GIM folder, ...). A run whose recipe changed half-way (v0.21.10, TRO1) built the E4
# files and the year tables of P3_03 Cell 5 with COTE's position; the next run reused them (cells' own caches:
# use_cache / overwrite). v0.21.12: the final OPTIONS of every cell with such caches are recorded; when they differ
# from the record - or there is no record yet - the cell's caches are rebuilt (workspace.FORCE_OPTS).
OPT_RECORD_IGNORE = {"formats", "dpi"}
CACHE_STEPS = {"P3_03_C4", "P3_03_C5", "P3_03_C6",       # caches that are cheap to rebuild: no record = rebuild once
               "P3_05_C1", "P3_05_C2"}                   # (P3_05: caches made before v0.22.7 may hold COTE's position)


def _opt_record_file(root: Path, step_id: str) -> Path:
    return root / "outputs" / "_cell_options" / f"{step_id}.json"


# v0.22.5 (ONS1 2024): the year table of P3_03 Cell 4 (satmean_daily_*.csv) was made by a run whose M4 stopped after
# 70 days (out of memory). The next run recomputed M4 and the export for all 366 days, but Cell 4 read its year table
# from the old cache (F19b of Jan-Mar only): a cache was rebuilt only when the cell's OPTIONS changed, not when the
# files it reads changed. Now the record also holds a signature of the input files (name, size, time of every
# per-day product file); any change rebuilds the caches. HIGHRATE is an input of Cell 6 only (Cell 5 writes it).
CACHE_INPUTS = {"P3_03_C4": ("FINAL",), "P3_03_C5": ("FINAL",), "P3_03_C6": ("FINAL", "FINAL/HIGHRATE")}
INPUT_KEY = "_input_files"

# v0.22.7 (N3): P3_05 Cells 1-2 keep PER-DAY caches (height fits; GIM scans) whose own check holds neither the station
# position (rec_xyz) nor the input files. A changed position or option now rebuilds them (FORCE_OPTS 'force'); a
# changed input day (e.g. M4 recomputed for WTZZ DOY 109 after the corrupt-arc removal) redoes only THAT day's cache.
# {step: ((input folder, input name regex), (cache folder, cache name regex))}; both regexes catch (year)(doy).
DAY_CACHES = {
    "P3_05_C1": (("P3_01/days", r"^tec_(\d{4})(\d{3})\.csv\.gz$"),
                 ("P3_05", r"^height_(?:bias|veq|fit)_(\d{4})(\d{3})\.(?:csv|json)$")),
    "P3_05_C2": (("FINAL", r"^[A-Za-z0-9]{4}_(\d{4})(\d{3})_vtec\.csv\.gz$"),
                 ("P3_05/scan", r"^scan_(\d{4})(\d{3})\.csv$")),
}
DAY_KEY = "_day_inputs"


def day_input_sigs(root: Path, sid: str) -> dict:
    """{'YYYYDDD': [size, mtime]} of the per-day input files of a step with per-day caches."""
    if sid not in DAY_CACHES:
        return {}
    (sub, pat), _ = DAY_CACHES[sid]
    out = {}
    try:
        for p in (root / "outputs" / Path(sub)).iterdir():
            m = re.match(pat, p.name)
            if m and p.is_file():
                st = p.stat()
                out[m.group(1) + m.group(2)] = [st.st_size, int(st.st_mtime)]
    except OSError:
        pass
    return out


def prune_day_caches(root: Path, sid: str, now_sigs: dict) -> list[str]:
    """Remove the per-day cache files of the days whose input file changed (or is gone, or has no record) since the
    caches were made. Without any record nothing is removed here (the whole step is rebuilt once instead).
    Returns the days ('YYYYDDD') whose caches were removed."""
    if sid not in DAY_CACHES:
        return []
    try:
        rec = json.loads(_opt_record_file(root, sid).read_text(encoding="utf-8")).get(DAY_KEY)
    except (OSError, ValueError, AttributeError):
        rec = None
    if not isinstance(rec, dict):
        return []
    _, (sub, pat) = DAY_CACHES[sid]
    gone = set()
    try:
        files = list((root / "outputs" / Path(sub)).iterdir())
    except OSError:
        return []
    for p in files:
        m = re.match(pat, p.name)
        if not (m and p.is_file()):
            continue
        k = m.group(1) + m.group(2)
        if k not in now_sigs or rec.get(k) != now_sigs[k]:
            try:
                p.unlink()
                gone.add(k)
            except OSError:
                pass
    return sorted(gone)


def input_signature(root: Path, sid: str) -> dict | None:
    """{folder: [number of per-day files, hash of (name, size, mtime)]} of the files the step's caches are made
    from; None for a step without such caches. Only per-day product files count (the summary tables that the end
    check writes into FINAL do not)."""
    if sid not in CACHE_INPUTS:
        return None
    out = {}
    for sub in CACHE_INPUTS[sid]:
        d = root / "outputs" / Path(sub)
        rows = []
        try:
            for p in sorted(d.iterdir()):
                if p.is_file() and re.search(r"_\d{7}_", p.name):
                    st = p.stat()
                    rows.append([p.name, st.st_size, int(st.st_mtime)])
        except OSError:
            pass
        out[sub] = [len(rows), ws.h(rows)]
    return out


def opts_changed(ctx, root: Path, overrides: dict | None) -> str:
    sid = ctx.step_id
    if sid not in ws.FORCE_OPTS:
        return ""
    ign = OPT_RECORD_IGNORE | ({"days"} if sid in EXAMPLE_STEPS or sid in DAY_CACHES else set())
    now = {k: v for k, v in (overrides or {}).items() if k not in ign}
    sig = input_signature(root, sid)
    if sig is not None:
        now[INPUT_KEY] = sig
    day_sigs = day_input_sigs(root, sid) if sid in DAY_CACHES else None
    f = _opt_record_file(root, sid)
    ctx.shared.setdefault("opt_records", {})[sid] = (f, {**now, DAY_KEY: day_sigs} if day_sigs is not None else now)
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "first run with a record of its options: its own caches are rebuilt once" if sid in CACHE_STEPS else ""
    old = {k: v for k, v in old.items() if k != DAY_KEY}      # per-day inputs: handled day by day (prune_day_caches)
    diff = sorted(k for k in set(old) | set(now) if json.dumps(old.get(k), sort_keys=True, default=str)
                  != json.dumps(now.get(k), sort_keys=True, default=str))
    if INPUT_KEY in diff:
        was = old.get(INPUT_KEY) or {}
        parts = [f"{s} {was[s][0] if s in was else '?'} -> {sig[s][0]} day files" for s in sig
                 if json.dumps(was.get(s)) != json.dumps(sig[s])]
        return ("the files its caches are made from changed since they were made (" + "; ".join(parts) + ")"
                if was else "its caches have no record of the files they were made from: they are rebuilt once")
    return ("options set by the program changed since its caches were made: " + ", ".join(diff[:6])) if diff else ""


def save_opt_record(ctx) -> None:
    rec = ctx.shared.get("opt_records", {}).get(ctx.step_id)
    if rec:
        f, now = rec
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(now, indent=1, sort_keys=True, default=str), encoding="utf-8")


def other_steps_figure(name: str, others: set[str]) -> bool:
    """True if the file is a figure of another step (its id prefix, e.g. F01_ of P3_04_C2)."""
    return any(name.startswith(f"{x}_") for x in others)


def c1_corrupt_file(ctx, root: Path, year: int) -> str:
    """P3_02 Cell 1 (v0.22.8): satellite-days with a corrupt arc (arccheck rules; switch reject_corrupt_arcs of
    P3_02_C2) -> outputs/P3_02/corrupt_satdays_C1_<year>.json ('' = none or switched off)."""
    from .. import arccheck
    if not bool(ctx.options("P3_02_C2").get("reject_corrupt_arcs", True)):
        ctx.log("corrupt satellite-days kept in the common-level test (removal switched off in P3_02_C2)")
        return ""
    doys = [d.timetuple().tm_yday for d in ctx.recipe.dates() if d.year == year]
    try:
        from .. import m4fix                                        # v0.22.11: windows bounded by receiver steps
        try:
            S = m4fix.steps_for(root, year, doys, m4fix.options(ctx))
            steps = [int(x) for x in S.doy] if len(S) else []
        except Exception:                                            # noqa: BLE001
            steps = []
        F = arccheck.find(root / "outputs" / "P3_01" / "days", year, doys, steps)
    except Exception as e:                                           # noqa: BLE001 - never stop C1 for the check
        ctx.log(f"corrupt-arc check for the level test not made: {type(e).__name__}: {e}")
        return ""
    m: dict = {}
    for r in F[F.action == "remove"].itertuples():
        m.setdefault(str(int(r.doy)), [])
        if r.sv not in m[str(int(r.doy))]:
            m[str(int(r.doy))].append(r.sv)
    out = root / "outputs" / "P3_02"
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"corrupt_satdays_C1_{year}.json"
    f.write_text(json.dumps(m, indent=1), encoding="utf-8")
    n = sum(len(v) for v in m.values())
    ctx.log(f"corrupt satellite-days left out of the common-level test: {n}" +
            (" (" + ", ".join(f"DOY {int(d):03d} {'/'.join(v)}" for d, v in sorted(m.items(), key=lambda x: int(x[0]))[:12])
             + (" ..." if len(m) > 12 else "") + ")" if n else ""))
    return str(f) if n else ""


def run_cell(ctx, spec: str, figures: list[str], overrides: dict | None = None,
             sections: dict[str, str] | None = None, all_figures: list[str] | None = None,
             patches: list[tuple[str, str, str]] | None = None) -> dict:
    year = run_year(ctx)
    root = ctx.year_root(year)
    if spec.startswith("P3_03_export#") and ctx.step_id != "P3_03_C1":
        mask_veq_gaps(ctx)                    # also when the export step was taken from the cache
        from .. import negflag                # v0.22.11: neg_flag per epoch (never clipped), after the masking
        negflag.apply(ctx, e4=ctx.step_id == "P3_03_C6")
    code = cell_source(spec)
    for pat, repl, what in (patches or []):
        code = patch(code, pat, repl, what)
        ctx.log(f"cell adapted: {what}")
    code = with_year(code, year)
    reject_env = None
    m4fix_env = None
    if ctx.step_id == "P3_02_C2" and arccheck_CALL()[0] in code:      # v0.22.4: corrupt arcs before M4
        from .. import arccheck, m4fix
        on = bool(ctx.options("P3_02_C2").get("reject_corrupt_arcs", True))
        doys_y = [d.timetuple().tm_yday for d in ctx.recipe.dates() if d.year == year]
        steps = []
        try:                                                         # v0.22.11: receiver steps, iterative M4
            m4fix_env = m4fix.prepare(root, year, doys_y, m4fix.options(ctx), ctx.log)
            steps = json.loads(m4fix_env["VTEC_M4_STEPS"])
        except Exception as e:                                       # noqa: BLE001 - never stop M4 for the check
            _o = m4fix.options(ctx)
            m4fix_env = {"VTEC_M4_STEPS": "[]", "VTEC_M4_ITER": "1" if _o["m4_iterate"] else "0",
                         "VTEC_M4_WIDEN": json.dumps(list(m4fix.WIDEN) if _o["m4_ref_widen"] else [])}
            ctx.log(f"receiver-step check not made: {type(e).__name__}: {e}")
        try:
            rf, _ch = arccheck.prepare(root, year, doys_y, on, ctx.log, ctx.recipe.site.upper(), steps)
        except Exception as e:                                       # noqa: BLE001 - never stop M4 for the check
            rf = None
            ctx.log(f"corrupt-arc check not made: {type(e).__name__}: {e}")
        code = m4fix.adapt(code.replace(*arccheck.CALL))
        try:                                                         # v0.22.25 (B1): neighbouring cached days
            _cx = m4fix.apply_context(root, ctx.cache_root(year), year, doys_y,
                                      bool(ctx.options("P3_02_C2").get("m4_context", True)), ctx.log)
            for a, b in m4fix.CONTEXT_PATCH:
                if code.count(a) != 1:
                    raise RuntimeError(f"pattern not found once: {a.strip()[:50]}")
                code = code.replace(a, b)
            m4fix_env["VTEC_M4_CONTEXT"] = json.dumps(_cx)
        except Exception as e:                                       # noqa: BLE001 - never stop M4 for the context
            ctx.log(f"neighbouring cached days not used: {type(e).__name__}: {e}")
        ctx.log("cell adapted: iterative M4 against a prior conflict, 31-day window bounded by receiver-bias steps "
                "(v0.22.11), wider reference window for satellites without a prior (v0.22.15)")
        reject_env = str(rf) if rf else ""
        if M4_RECHECK[0] in code:                                    # v0.22.16 (N12)
            code = code.replace(*M4_RECHECK)
            ctx.log("cell adapted: GIM re-check accepts M4 when the scatter drops and the remaining dependence on the "
                    "M3 level is small (|r| < 0.3 or |slope| < 0.15; v0.22.22 also robust: Spearman, Theil-Sen) - "
                    "v0.22.16")
    c1_env = None
    if ctx.step_id == "P3_02_C1" and C1_LEVEL[0] in code:           # v0.22.8: corrupt satellite-days
        c1_env = c1_corrupt_file(ctx, root, year)
        code = code.replace(*C1_LEVEL).replace(*C1_RUSE)
    if ONE_SYSTEM[0] in code:
        code = code.replace(*ONE_SYSTEM)
    for a, b in EMPTY_EXCLUDE:                 # cells that assume COTE's excluded GIM days exist
        code = code.replace(a, b)
    code = code.replace(*QUIET_FULL).replace(*QUIET_FALLBACK).replace(*README_OBS).replace(*README_XYZ)
    code = code.replace(*LEVEL_NOTE).replace(*READBACK_BAD).replace(*READBACK_OK).replace(*DDM_CACHE_DTYPE)
    for a, b in READBACK_DAYS:                # after READBACK_OK (its text is replaced again here)
        code = code.replace(a, b)
    code = code.replace(*C1_FEW).replace(*C2_FEW)
    if ctx.step_id in CROSS_NOTE_STEPS:
        code, n = cross_note(code)
        ctx.log(f"cell adapted: height grid without a zero crossing explained (H_cross_note; {n} line(s))")
    if SEAS_SOUTH in code and ctx.recipe.site.upper() != "COTE":
        llh = station_llh(ctx)
        code = seasons_for(code, llh[0] if llh is not None else None)
        if llh is not None and llh[0] >= 0:
            ctx.log("cell adapted: season names of the northern hemisphere (DJF winter ... JJA summer)")
    yo = year_overrides(ctx, code, year)
    if yo:
        overrides = {**yo, **(overrides or {})}
    if OBS_GLOB in code:                      # the station's own observation file (any name, RINEX 2 or 3)
        code = code.replace(OBS_GLOB, OBS_FROM_ENV)
    # product file names: COTE_2024DDD_veq.csv -> <SITE>_2024DDD_veq.csv (SITE from the prelude; COTE unchanged)
    code = code.replace('f"README_COTE_', 'f"README_{SITE}_').replace('f"COTE_', 'f"{SITE}_')
    code = code.replace("COTE_{YEAR}DDD", "{SITE}_{YEAR}DDD").replace("COTE_2024DDD", "<SITE>_<year>DDD")
    if patches:
        code = VDAYS + code
    for marker, stub in (sections or {}).items():
        code = replace_section(code, marker, stub)
        ctx.log(f"cell section '{marker}' replaced for this period: {stub.splitlines()[-1].strip()[:120]}")
    obs_redirect = OBS_CALLS[0][0] in code
    if obs_redirect:
        for a, b in OBS_CALLS:
            code = code.replace(a, b)
        ctx.log("cell adapted: observation files found and read as in the daily processing (station names, RINEX 2 "
                "and 3, decode cache of 3 · Station check)")
    if ctx.step_id in SAMPLE_DAY_STEPS and '"days"' in code and len(ctx.recipe.dates()) > 15:
        overrides = {**(overrides or {}), "days": None}      # the cell's own choice: one unflagged day per month
        ctx.log("sample days: one unflagged day per month near the 15th (a period of more than 15 days; v0.21.1 - "
                "a whole year was fitted day by day before, 2 h, and its figures listed 366 days)")
    from .. import params as _params
    po = _params.cell_overrides(ctx.recipe, ctx.step_id)
    if po:
        overrides = {**po, **(overrides or {})}
    from .. import figio as _figio
    from .. import provenance as _prov
    from .. import arccheck as _arc
    code = (PRELUDE + (OBS_PRELUDE if obs_redirect else "") + _params.PRELUDE + _figio.PRELUDE + _prov.SRC
            + (_arc.PRELUDE if reject_env is not None else "")
            + (_m4fix_prelude() if m4fix_env is not None else "")
            + (LEAP_PRELUDE if ("local_times" in code or "subsolar" in code) else "")
            + (C1_PRELUDE if c1_env is not None else "")
            + f"\nSITE = {ctx.recipe.site.upper()!r}\n"
            + with_opt_overrides(code))
    pos_keys = [k for k in POSITION_KEYS if f'"{k}"' in code]
    st_keys = [k for k in STATION_KEYS if f'"{k}"' in code]
    if (pos_keys or st_keys) and ctx.recipe.site.upper() != "COTE":   # the cells carry COTE's position in OPT
        llh = station_llh(ctx)
        if llh is None:                        # v0.21.11: never silently COTE's position (MLAT -79.9, LT, MLT)
            msg = (f"station position of {ctx.recipe.site.upper()} not found (no observation file with an APPROX "
                   f"POSITION XYZ header in the data folder {ctx.recipe.data_root}): this step uses the position "
                   "written in the original cell (COTE, Antarctica) - its local time, magnetic latitude / MLT and "
                   "seasons are wrong")
            ctx.log("!! PROBLEM " + msg)
            ctx.shared.setdefault("problems", []).append(f"{ctx.step_id}: {msg}.")
        if llh is not None:
            val = {"station_lat": llh[0], "rec_lat": llh[0], "station_lon": llh[1], "rec_lon": llh[1],
                   "lon_rec": llh[1], "rec_h_km": llh[2] / 1000.0}
            sv = station_values(llh)
            overrides = {**(overrides or {}), **{k: round(val[k], 8) for k in pos_keys}, **{k: sv[k] for k in st_keys},
                         "station_lat_vs": round(llh[0], 4)}
    if '"gim_dir"' in code:                    # the GIM folder found for this data (any layout)
        gd = gim_folder(ctx, year)
        if gd is not None:
            overrides = {**(overrides or {}), "gim_dir": str(gd)}
    if ctx.recipe.site.upper() != "COTE":
        if '"rec_xyz"' in code:                # receiver position (ECEF) of this station, not COTE's
            llh = station_llh(ctx)
            if llh is not None:
                overrides = {**(overrides or {}), "rec_xyz": list(ecef(*llh))}
        if '"gim_exclude"' in code:            # COTE's GIM-poor days (DOY 315-332) do not apply elsewhere
            overrides = {**(overrides or {}), "gim_exclude": []}
    if '"dcb_site"' in code and ctx.recipe.site.upper() != "COTE":   # receiver DCB followed in the GIM AUX block
        overrides = {**(overrides or {}), "dcb_site": ctx.recipe.site.upper()}  # (COTE's cell follows MCM4)
    if '"extra_gims"' in code:                 # other GIM centres found by layer 1 (folders holding one centre each)
        try:
            from .. import globalprod
            cent = json.loads((globalprod.root(ctx.out_dir, year) / "tables" /
                               f"L1_6_gim_centres_{year}.json").read_text(encoding="utf-8"))
            ex = {c: v["folders_only_this_centre"][0] for c, v in cent.items()
                  if c != "COD" and v.get("folders_only_this_centre")}
            if ex:
                overrides = {**(overrides or {}), "extra_gims": ex}
        except (OSError, ValueError, KeyError):
            pass
    if ctx.recipe.site.upper() != "COTE":
        code = site_in_titles(code, ctx.recipe.site.upper())
        # Fig 25: dashed line at the station's latitude band (the cell has COTE's -78 deg)
        code = code.replace("float(k.split()[1]) <= -78", "float(k.split()[1]) <= OPT.get('station_lat_vs', -78)")
    if ctx.step_id in EXAMPLE_STEPS:
        overrides = {**(overrides or {}), "days": example_days(ctx, EXAMPLE_STEPS[ctx.step_id])}
    if '"formats"' in code:                  # figure formats and dpi of panel 8 (the cells' OPT['formats'] / ['dpi'])
        overrides = {**(overrides or {}), "formats": _figio.formats(ctx.recipe), "dpi": int(ctx.recipe.dpi or 300)}
    why = ctx.forced(ctx.step_id) if ctx.step_id in ctx.shared.get("fp_now", {}) else ""
    if why == UNFINISHED and ctx.step_id in RESUMABLE:
        # v0.22.3: a step that stopped (ONS1 2024: M4 out of memory at DOY 98) was recomputed for EVERY day at the next
        # run. These cells keep a per-day record with the options of each day: they continue with the missing days.
        ctx.log("continues where its last run stopped: the days it finished with the same options are kept")
        why = ""
    why = why or opts_changed(ctx, root, overrides)
    if why:
        overrides = {**(overrides or {}), **ws.FORCE_OPTS.get(ctx.step_id, {})}
        ctx.log(f"recomputes everything for the period ({why})")
    elif ctx.step_id in DAY_CACHES:
        rec = ctx.shared.get("opt_records", {}).get(ctx.step_id)
        redo = prune_day_caches(root, ctx.step_id, (rec[1].get(DAY_KEY) if rec else None) or {})
        if redo:
            ctx.log(f"input files of {len(redo)} day(s) changed since their cached results were made - only these "
                    f"days are redone: DOY " + ", ".join(k[4:] for k in redo[:20]) + (" ..." if len(redo) > 20 else ""))
    sdir = ctx.run_dir / "executed_cells"
    sdir.mkdir(parents=True, exist_ok=True)
    script = sdir / f"{ctx.step_id}.py"
    script.write_text(code, encoding="utf-8")
    env = os.environ.copy()
    env.update(COTE_PROJECT=str(root), COTE_DATA=str(ctx.recipe.data_root),
               COTE_DAYS=",".join(str(d.timetuple().tm_yday) for d in ctx.recipe.dates()),
               COTE_FORCE="1" if (ctx.options(ctx.step_id).get("force") or why) else "0",
               MPLBACKEND="Agg", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", VTEC_OPT=json.dumps(overrides or {}),
               PYTHONPATH=os.pathsep.join([str(legacy.SRC)] + [p for p in [env.get("PYTHONPATH", "")] if p]
                                          + [str(Path(__file__).resolve().parents[2])]),       # vtecstudio.compat
               VTEC_PARAMS=_params.env(ctx.recipe))
    env.pop("VTEC_PLOT_RANGE", None)
    if reject_env is not None:
        env["VTEC_REJECT_ARCS"] = reject_env
    if m4fix_env is not None:
        env.update(m4fix_env)
    if c1_env is not None:
        env["VTEC_C1_DROP"] = c1_env
    # pandas >= 2.2 with an old optional 'bottleneck' prints a 2-line UserWarning at every cell start (harmless: pandas
    # then does not use bottleneck). v0.21.11: not repeated in every step of the log.
    env["PYTHONWARNINGS"] = ",".join([w for w in [env.get("PYTHONWARNINGS", "")] if w] +
                                     ["ignore:Pandas requires version:UserWarning"])
    env.update(_figio.cell_env(ctx.recipe))
    if obs_redirect:
        oe = obs_env(ctx.recipe, ctx.profile, year, sdir)
        ctx.log(f"observation files of {year} for this cell: {oe.pop('_n')} days")
        env.update(oe)
    f_obs = station_obs_file(ctx)
    if f_obs is not None:
        env["VTEC_OBS_FILE"] = str(f_obs)
    if "VTEC_NO_OBS_DAYS" in code:
        env["VTEC_NO_OBS_DAYS"] = ",".join(str(d) for d in no_obs_days(ctx, year))
    dates = ctx.recipe.dates()
    if (dates[-1] - dates[0]).days < 300:
        env["VTEC_DOY_RANGE"] = f"{dates[0].timetuple().tm_yday},{dates[-1].timetuple().tm_yday}"
        env["VTEC_MONTH_RANGE"] = f"{dates[0].month},{dates[-1].month}"
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
        exe = exe.with_name("python.exe")                    # output needs a normal interpreter
    flags = 0x08000000 if sys.platform.startswith("win") else 0  # CREATE_NO_WINDOW: no console pops up
    import time as _t
    t_start = _t.time()
    ctx.log(f"running the original cell {spec} (results {root})" + (f", OPTIONS changed: {overrides}" if overrides else ""))
    site = ctx.recipe.site.upper()
    from .. import sysres as _sr
    sampler = ctx.shared.get("sampler")
    attempt = 0
    while True:
        attempt += 1
        p = subprocess.Popen([str(exe), "-u", str(script)], cwd=str(root), env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                             creationflags=flags)
        if sampler is not None:
            sampler.watch(p.pid)
        tail: list[str] = []
        oom = 0
        gim_exc = GimExclusionLines()
        for line in p.stdout:
            line = gim_exc(line.rstrip())
            if line.strip():
                ctx.log("  " + station_text(line[:400], site))
                tail = (tail + [line])[-5:]
                oom += _sr.out_of_memory(line)
            if ctx.cancel.is_set():
                p.terminate()
                ctx.log("cancelled by the user")
                break
        rc = p.wait()
        if sampler is not None:
            sampler.child_done(p.pid)
        if ctx.cancel.is_set() or not (oom or (rc and _sr.out_of_memory(" ".join(tail)))):
            break
        # v0.22.3: the computer ran out of memory (ONS1 2024: MemoryError for 5-11 MB arrays from DOY 47, crash
        # 3221225477 at DOY 98). A fresh process starts with empty memory; the cell keeps the days it finished.
        what = (f"{oom} line(s) of the cell report no free memory" + (f", and it stopped (code {rc})" if rc else ""))
        if ctx.step_id not in RESUMABLE or attempt > MAX_OOM_RESTARTS:
            msg = (f"OUT OF MEMORY - {what}. {_sr.ram_line()}. Close other programs (browser, JupyterLab, Excel) and "
                   "run again" + ("; the days already finished are kept" if ctx.step_id in RESUMABLE else ""))
            ctx.log("!! " + msg)
            if rc:
                raise RuntimeError(msg)
            ctx.shared.setdefault("problems", []).append(f"{ctx.step_id}: {msg}.")
            break
        ctx.log(f"!! OUT OF MEMORY - {what}. {_sr.ram_line()}. Restarting the step in a fresh process (attempt "
                f"{attempt + 1} of {MAX_OOM_RESTARTS + 1}); the days already finished are kept.")
        env["COTE_FORCE"] = "0"                  # never redo the finished days
        env["VTEC_OPT"] = json.dumps({k: v for k, v in (overrides or {}).items()
                                      if k not in ws.FORCE_OPTS.get(ctx.step_id, {})})
        import time as _tt
        _tt.sleep(3)
    if rc and not ctx.cancel.is_set():
        raise RuntimeError(f"the cell stopped with an error (code {rc}): " + " | ".join(tail[-2:]))
    if not ctx.cancel.is_set() and ctx.step_id == "P3_03_C5":       # v0.22.11: neg_flag of the new E4 files
        from .. import negflag
        negflag.apply(ctx, e4=True)
    if not ctx.cancel.is_set():
        save_opt_record(ctx)                 # only after a complete run: the caches now match these options
    _logs_station_text(root / "outputs" / "logs", site, t_start)
    fix_readmes(root / "outputs" / "FINAL", site, t_start)
    # FIGURES keeps the figures ticked in section 4; figures of this step that were not ticked are removed
    # (every figure is still inside the cell's HTML report in outputs/logs)
    fdir = root / "outputs" / "FIGURES"
    kept, removed = [], 0
    try:                                     # figures of the other steps (v0.21.12: P3_05_C1 listed P3_04's F01, saved
        others = {fg.id for st_ in ctx.cat.steps.values() for fg in st_.figures} - set(all_figures or [])  # same second)
    except AttributeError:
        others = set()
    if fdir.exists():
        for f in sorted(fdir.iterdir()):
            if not f.exists() or f.suffix.lower() not in _figio.IMAGE_EXT or f.stat().st_mtime < t_start - 1:
                continue
            fid = next((x for x in (all_figures or []) if f.name.startswith(f"{x}_")), None)
            if fid is None and other_steps_figure(f.name, others):
                continue
            if fid is None or fid in figures:
                kept.append(f.name) if f.suffix.lower() == "." + _figio.formats(ctx.recipe)[0] else None
            else:
                try:
                    f.unlink()
                    f.with_name(f.stem + "_data.txt").unlink(missing_ok=True)      # its data-source note too
                    removed += 1
                except OSError:
                    pass
    if kept:
        ctx.log(f"figures in {fdir}: " + ", ".join(kept))
    if not ctx.cancel.is_set():                  # v0.22.24 (HYDE: F25c ticked, silently not made)
        made = {x for x in (all_figures or []) for k in kept if k.startswith(f"{x}_")}
        for fid in figures:
            if fid not in made:
                ctx.log(f"{fid} ticked but not drawn: the cell found nothing to draw for it in this period "
                        "(see the cell's own lines above for the reason)")
    return {"figures": len(kept), "unticked_removed": removed}


def _m4fix_prelude() -> str:
    from .. import m4fix
    return m4fix.PRELUDE


def arccheck_CALL():
    from .. import arccheck
    return arccheck.CALL


UNFINISHED = "its last run did not finish"           # runner.Context.forced
# cells that keep a per-day record (status file with the options of each day) and skip the days already done
RESUMABLE = {"P3_02_C1", "P3_02_C2", "P3_03_C1"}
MAX_OOM_RESTARTS = 3

SHORT_KEYS = {"P3_02_C1": ["min_days"]}                  # cells with a 60-day satellite threshold (see above)


def make_runner(step):
    def _run(ctx):
        return run_cell(ctx, step.cell, [f.id for f in step.figures if ctx.wants_figure(f.id)],
                        short_period_overrides(ctx, SHORT_KEYS.get(step.id, [])) or None,
                        all_figures=[f.id for f in step.figures])
    return _run
