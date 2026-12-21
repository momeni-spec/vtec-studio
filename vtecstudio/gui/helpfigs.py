"""Help > Plots: every figure of the program with a short description, where its file is and which CSV tables it is
drawn from (v0.22.0).

FIG_DATA = the tables each figure is drawn from (from the code of each step). They are resolved against the folders
of the current project, so the page shows the real paths in the user's folder (a per-day table: first file + count);
not yet made -> the pattern. The figure's own <figure>_data.txt (provenance.py: tables written or read before it was
drawn) is shown as a record; for the reference-day figures (no table, a decoded RINEX day) it is the data source.
"""
from __future__ import annotations

import html
from pathlib import Path

# where: global | station | period | storm ; tables relative to the table root of that place (see ROOTS)
FIG_DATA: dict[str, tuple[str, list[str]]] = {
    # 2 · Global data  (root <results>/_global/<year>/)
    "FG1": ("global", ["tables/L1_1_files_<year>.csv", "tables/L1_1_calendar_<year>.csv", "tables/L1_1_duplicates_<year>.csv"]),
    "FG2": ("global", ["nav/nav_clean_gps_<year>.csv.gz", "nav/nav_clean_glo_<year>.csv.gz", "nav/nav_rejected_<year>.csv",
                       "nav/nav_file_span_<year>.csv"]),
    "FG3": ("global", ["tables/L1_3_satellite_daily_<year>.csv", "tables/L1_3_satellite_summary_<year>.csv"]),
    "FG4": ("global", ["tables/L1_3_glonass_k_by_slot_<year>.csv", "tables/L1_3_glonass_k_by_day_<year>.csv",
                       "tables/L1_3_glonass_k_changes_<year>.csv"]),
    "FG5": ("global", ["tables/L1_5_satellite_dcb_monthly_<year>.csv", "tables/L1_5_satellite_dcb_daily_osb_<year>.csv",
                       "tables/L1_5_dcb_compare_<year>.csv"]),
    "FG6": ("global", ["tables/L1_6_gim_index_<year>.csv"]),
    # 3 · Station check  (root <results>/_station/<SITE>/<year>/)
    "FO1": ("station", ["tables/L2_1_days_<year>.csv", "tables/L2_1_header_changes_<year>.csv"]),
    "FO2": ("station", ["tables/L2_2_tracking_<year>.csv"]),
    "FO3": ("station", ["tables/L2_3_signals_daily_<year>.csv"]),
    "FO4": ("station", ["tables/L2_4_nav_readiness_<year>.csv"]),
    "FO5": ("station", ["tables/L2_5_elevation_profile_<year>.csv"]),
    "FO6": ("station", ["tables/L2_5_elevation_profile_<year>.csv"]),
    "FO7": ("station", ["tables/L2_5_mw_noise_vs_s1_<year>.csv"]),
    "FO8": ("station", ["tables/L2_5_satellite_daily_<year>.csv"]),
    "FO9": ("station", ["tables/L2_5_satellite_daily_<year>.csv"]),
    "FO10": ("station", ["tables/L2_6_receiver_dcb_<year>.csv"]),
    "FO11": ("station", ["tables/L2_6_receiver_dcb_per_satellite_<year>.csv", "tables/L2_6_satellite_offsets_<year>.csv"]),
    "FO12": ("station", ["tables/L2_6_m3_check_<year>.csv"]),
    # 4 · VTEC products  (root <results>/<SITE>_<year>_DOY<first>-<last>/outputs/)
    "FS1": ("period", ["P3_01/cell4/arcs_per_sat_day_<year>.csv", "P3_01/batch_status.csv"]),
    "FS2": ("period", ["P3_01/cell4/arcs_per_sat_day_<year>.csv", "P3_01/batch_status.csv"]),
    "FS3": ("period", ["P3_01/cell4/arcs_per_sat_day_<year>.csv", "P3_01/batch_status.csv"]),
    "FS4": ("period", ["P3_01/cell4/arcs_per_sat_year_<year>.csv"]),
    "F02": ("period", ["P3_02/validation_daily_<year>.csv", "FINAL/<SITE>_<year><doy>_veq.csv"]),
    "F03": ("period", ["P3_02/validation_daily_<year>.csv", "FINAL/<SITE>_<year><doy>_veq.csv"]),
    "F14a": ("period", ["P3_03/windows_<year>.csv", "FINAL/<SITE>_<year><doy>_vtec.csv.gz"]),
    "F14b": ("period", ["P3_03/seasonal_diurnal_<year>.csv"]),
    "FA": ("period", ["P3_03/day_boundary_<year>.csv"]),
    "F19": ("period", ["FINAL/<SITE>_<year><doy>_vtec.csv.gz", "FINAL/<SITE>_<year><doy>_veq.csv"]),
    "F19b": ("period", ["P3_03/satmean_daily_M4_mslm_<year>.csv"]),
    "FE1": ("period", ["FINAL/HIGHRATE/<SITE>_<year><doy>_veqE4.csv.gz", "FINAL/<SITE>_<year><doy>_veq.csv"]),
    "FE2": ("period", ["P3_03/diff_15min_M4_mslm_<year>.csv"]),
    "FE3": ("period", ["P3_03/diff_15min_M4_mslm_<year>.csv"]),
    "F25": ("period", ["P3_03/ddm_days_M4_mslm_<year>.csv", "P3_03/ddm_hourly_M4_mslm_<year>.csv"]),
    "F25b": ("period", ["P3_03/ddm_days_M4_mslm_<year>.csv"]),
    "F25c": ("period", ["P3_03/ddm_hourly_M4_mslm_<year>.csv", "FINAL/HIGHRATE/<SITE>_<year><doy>_veqE4.csv.gz"]),
    "F25d": ("period", ["P3_03/ddm_sensitivity_M4_mslm_<year>.csv"]),
    "FR1": ("period", ["ROTI/roti_daily_<year>.csv", "ROTI/roti_<window>_<year><doy>.csv.gz"]),
    "FR2": ("period", ["ROTI/roti_<window>_<year><doy>.csv.gz"]),
    "FR3": ("period", ["ROTI/roti_<window>_<year><doy>.csv.gz"]),
    "FR4": ("period", ["ROTI/roti_daily_<year>.csv"]),
    "FR5": ("period", ["ROTI/roti_<window>_<year><doy>.csv.gz"]),
    "FR6": ("period", ["ROTI/rot_30s_<year><doy>.csv.gz"]),
    "FR7": ("period", ["ROTI/roti_<window>_<year><doy>.csv.gz", "ROTI/roti_events_<year>.csv"]),
    "FR8": ("period", ["ROTI/rot_30s_<year><doy>.csv.gz", "ROTI/roti_<window>_<year><doy>.csv.gz",
                       "ROTI/roti_events_<year>.csv"]),
    "FH1": ("period", ["ROTI_H/roti_h_hourly_<year>.csv", "ROTI_H/rotih_5min_<year><doy>.csv.gz"]),
    "FH2": ("period", ["ROTI_H/roti_h_hourly_<year>.csv"]),
    "FH3": ("period", ["ROTI_H/roti_h_hourly_<year>.csv", "ROTI_H/roti_h_classes_<year>.csv"]),
    "FT1": ("period", ["FINAL/SINGLE/<tag>_veq_all_models.csv"]),
    "FT2": ("period", ["FINAL/SINGLE/<tag>_satellites_wide_vtecM4.csv", "FINAL/SINGLE/<tag>_veq_all_models.csv"]),
    "FT3": ("period", ["FINAL/SINGLE/<tag>_E4_30s.csv"]),
    "FT4": ("period", ["FINAL/SINGLE/<tag>_veq_all_models.csv"]),
    "F01": ("period", ["P3_04/receiver_dcb_daily_<year>.csv", "P3_04/neighbours_dcb_wander_<year>.csv"]),
    "F04": ("period", ["P3_05/height_dcb_per_sat_<year>.csv", "P3_05/height_criteria_<year>.csv"]),
    "F04b": ("period", ["P3_05/height_criteria_<year>.csv", "P3_05/height_optimal_sample_<year>.csv"]),
    "F06": ("period", ["P3_05/height_scan_daily_<year>.csv", "P3_05/scan/scan_<year><doy>.csv"]),
    "F07": ("period", ["P3_05/height_scan_daily_<year>.csv"]),
    "F05": ("period", ["P3_05/gim_offset_by_elevation_<year>.csv", "P3_05/gim_offset_mapping_split_<year>.csv"]),
    # 5 · Storm analysis  (root <period>/outputs/STORM/<date>/)
    "ST1": ("storm", ["storm_5min.csv", "storm_30s.csv.gz", "quiet_days.csv"]),
    "ST2": ("storm", ["storm_30s.csv.gz"]),
    "ST3": ("storm", ["storm_30s.csv.gz"]),
    "ST4": ("storm", ["storm_30s.csv.gz"]),
    "ST5": ("storm", ["roti_top50.csv", "storm_30s.csv.gz"]),
    "ST6": ("storm", ["model_comparison.csv", "storm_5min.csv"]),
}
# reference day (3 · Station check L2.8): drawn from the decoded observation file of that day, not from a table
REFDAY = {"F15", "F16", "F17", "F08", "F21", "F21c", "F24a", "F24b", "F09", "F11", "F26a", "F26b", "F26c", "F12",
          "F13", "F10", "F10b", "F18", "F27", "F27g"}
REFDAY_DATA = ("the decoded RINEX observation file of the reference day (3 · Station check, L2.8) with the screened "
               "navigation tables (_global/<year>/nav/nav_clean_*); F10, F10b, F18, F27: also the CODE GIM file of that day")
ROOTS = {"global": r"<results>\_global\<year>", "station": r"<results>\_station\<SITE>\<year>",
         "period": r"<results>\<SITE>_<year>_DOY<first>-<last>\outputs", "storm": r"<period>\outputs\STORM\<date>"}
FIG_DIRS = {"global": r"<results>\_global\<year>\FIGURES", "station": r"<results>\_station\<SITE>\<year>\FIGURES",
            "period": r"<results>\<SITE>_<year>_DOY<first>-<last>\outputs\FIGURES",
            "storm": r"<results>\<SITE>_<year>_DOY<first>-<last>\outputs\STORM\<date>"}
GROUPS = (("global", "2 · Global data"), ("station", "3 · Station check (reference day included)"),
          ("period", "4 · VTEC products"), ("storm", "5 · Storm analysis"))


def all_figures(cat) -> list[tuple[str, str, str]]:
    """(id, where, description) for every figure of the program, in the order of the left column."""
    from .. import globalprod as gp
    from .. import stationprod as sp
    from .guide import STORM_FIGS
    rows = [(f, "global", t) for f, t in gp.FIGS.items()]
    rows += [(f, "station", t) for f, t in sp.FIGS.items()]
    seen = {r[0] for r in rows}
    for st in cat.ordered():
        for f in st.figures:
            if f.id not in seen:
                rows.append((f.id, "period", f"{f.title} (step {st.id} {st.title})"))
                seen.add(f.id)
    rows += [(f, "storm", t[:1].upper() + t[1:]) for f, t in STORM_FIGS.items()]
    return rows


def data_lines(fig: Path) -> list[str]:
    """The tables listed in <figure>_data.txt under 'shown on the figure'."""
    f = fig.with_name(fig.stem + "_data.txt")
    try:
        txt = f.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out, on = [], False
    for ln in txt:
        if ln.startswith("shown on the figure"):
            on = True
            continue
        if on:
            if not ln.strip():
                break
            out.append(ln.strip())
    return out


def _period_folder(recipe) -> Path | None:
    from .. import workspace as ws
    out = Path(recipe.output_root or ".")
    try:
        dd = recipe.dates()
    except ValueError:
        dd = []
    if not dd or not recipe.site:
        return None
    y0 = dd[0].year
    per = ws.period_root(out, recipe.site.upper(), y0, ws.doys_of(recipe, y0), recipe.run_name)
    return per if per.is_dir() else None


def found_figures(recipe) -> dict[str, list[Path]]:
    """id -> image files of the current project (station, year, period)."""
    from . import guide
    if recipe is None or not recipe.output_root or not recipe.site:
        return {}
    try:
        y = recipe.dates()[0].year
    except (ValueError, IndexError):
        y = int(recipe.years[0]) if recipe.years else None
    if y is None:
        return {}
    out, site = Path(recipe.output_root), recipe.site.upper()
    files = [f for f in guide.figure_files(out, site, y)]
    per = _period_folder(recipe)
    if per is not None:                       # only the period of the project (not every period of the station)
        files = [f for f in files if "_global" in f.parts or "_station" in f.parts or per in f.parents]
    got: dict[str, list[Path]] = {}
    for f in files:
        got.setdefault(f.name.split("_")[0], []).append(f)
    return got


def _code(p: str) -> str:
    return f"<code>{html.escape(p)}</code>"


def _roots(recipe, fig: Path | None) -> dict[str, Path]:
    """Real folders of the current project for the table roots (storm: the folder of the figure)."""
    if recipe is None or not recipe.output_root or not recipe.site:
        return {}
    out, site = Path(recipe.output_root), recipe.site.upper()
    try:
        y = recipe.dates()[0].year
    except (ValueError, IndexError):
        return {}
    r = {"global": out / "_global" / str(y), "station": out / "_station" / site / str(y)}
    per = _period_folder(recipe)
    if per is not None:
        r["period"] = per / "outputs"
    if fig is not None and "STORM" in fig.parts:
        r["storm"] = fig.parent
    return r


def _resolve(fid: str, recipe, fig: Path | None) -> list[str]:
    """The tables of FIG_DATA as real paths when they exist (one file per day: first file + count), else patterns."""
    where, tabs = FIG_DATA.get(fid, ("period", []))
    roots = _roots(recipe, fig)
    site = (getattr(recipe, "site", "") or "").upper()
    try:
        y = str(recipe.dates()[0].year) if recipe is not None else ""
    except (ValueError, IndexError):
        y = ""
    sep, out = "\\", []
    for t in tabs:
        pat = t.replace("<year>", y or "<year>").replace("<SITE>", site or "<SITE>")
        root = roots.get(where)
        hits = []
        if root is not None and root.is_dir() and y and site:
            hits = sorted(root.glob(pat.replace("<doy>", "[0-9][0-9][0-9]").replace("<window>", "*")
                                    .replace("<tag>", "*")))
        if len(hits) == 1:
            out.append(_code(str(hits[0])))
        elif hits:
            out.append(_code(str(hits[0])) + f" ... ({len(hits)} files: {html.escape(pat.split('/')[-1])})")
        else:
            out.append(_code(ROOTS[where] + sep + t.replace("/", sep)) + (" <i>(not made yet)</i>" if roots else ""))
    return out


def markdown_figures(cat, recipe=None) -> str:
    got = found_figures(recipe)
    site = (getattr(recipe, "site", "") or "").upper()
    head = ["### Plots: what each shows, where the file is, which CSV it is drawn from",
            "For every figure: a short description, the figure file and the tables (CSV) it is drawn from. For the "
            "**current project**" + (f" ({site}" + (f", {recipe.dates()[0].year}" if _has_dates(recipe) else "") + ")"
                                     if site else "")
            + " the paths are the real files in your folder (**bold** ID = the figure exists; a table written once "
            "per day is shown as its first file and the number of files). For a figure or table not made yet the "
            "page shows where it will be (`<...>` = filled in by the program: `<results>` your results folder, "
            "`<doy>` day of year, `<window>` the ROTI window such as 5min, `<tag>` the period of the single files). "
            "Every saved figure also has a record next to it, `<figure name>_data.txt`, with the tables the step "
            "had written or read when the figure was drawn, and its top line \"Data: ...\" names the first of them. "
            "Press **Refresh** after a run.\n"]
    out = head
    for where, title in GROUPS:
        rows = [r for r in all_figures(cat) if r[1] == where]
        out.append(f"#### {title}")
        out.append(f"Figures in {_code(FIG_DIRS[where])} · tables under {_code(ROOTS[where])}\n")
        out.append("| ID | What it shows | Figure file | Data (CSV) |\n|---|---|---|---|")
        for fid, _, desc in rows:
            files = sorted(got.get(fid, []), key=lambda p: (p.suffix.lower() not in (".jpg", ".png"), str(p)))
            fig = files[0] if files else None
            if files:
                figtxt = "<br>".join(_code(str(p)) for p in files[:3]) + (f"<br>+ {len(files) - 3} more"
                                                                         if len(files) > 3 else "")
                idc = f"**{fid}**"
            else:
                figtxt, idc = _code(f"{FIG_DIRS[where]}\\{fid}_*"), fid
            if fid in REFDAY:
                dl = data_lines(fig) if fig is not None else []
                data = "<br>".join(_code(x) for x in dl[:6]) if dl else html.escape(REFDAY_DATA)
            else:
                data = "<br>".join(_resolve(fid, recipe, fig)) or "-"
            rec = fig.with_name(fig.stem + "_data.txt") if fig is not None else None
            if rec is not None and rec.exists():
                data += f"<br>record: {_code(str(rec))}"
            out.append(f"| {idc} | {html.escape(desc)} | {figtxt} | {data} |")
        out.append("")
    out.append("The same IDs are listed in Results > Glossary, and the figures themselves in Results > Figures "
               "(current station only).")
    return "\n".join(out)


def _has_dates(recipe) -> bool:
    try:
        return bool(recipe.dates())
    except ValueError:
        return False


