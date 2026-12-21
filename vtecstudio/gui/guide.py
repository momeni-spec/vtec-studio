"""Plain-language guide data of the interface: what each layer makes (mandatory / optional), the goals of the VTEC
products, what every output file is, and the glossary of every figure / part ID. Used by the guided pages and the
Results browser. Nothing here changes a computation."""
from __future__ import annotations

import fnmatch
from pathlib import Path

# ----------------------------------------------------------------------------------------------------------- layers
# (id, title, what, makes)  - makes = figures and tables in plain words
L1_MAND = [
    ("L1.1", "Inventory of the global files", "which navigation, GIM, DCB / OSB files exist for each day",
     "FG1 calendar; L1_1_files, L1_1_calendar"),
    ("L1.2", "Navigation tables", "the broadcast orbits of the year, screened (health, outliers); every later step "
                                  "computes satellite positions from them", "FG2; nav_clean_gps / nav_clean_glo"),
    ("L1.7", "Report", "one HTML page with every table and figure", "global_<year>_report.html"),
]
L1_OPT = [
    ("L1.3", "Satellite catalogue", "coverage and health per satellite and day, GLONASS channels",
     "FG3, FG4; L1_3_satellite_daily, glonass_k_by_day", "Station check L2.4, L2.6"),
    ("L1.4", "Satellite identity", "PRN -> SVN -> block (GPS IIF, III, ...) from the IGS metadata",
     "L1_4_prn_svn_block", "Station check L2.5 / L2.6 block labels"),
    ("L1.5", "Satellite biases (CODE)", "monthly DCB and daily OSB of every satellite", "FG5; L1_5_*",
     "Station check L2.6, VTEC products"),
    ("L1.6", "GIM index", "global mean TEC per day, receiver DCBs of the GIM stations", "FG6; L1_6_gim_index, "
     "L1_6_gim_aux_dcb", "Station check L2.6, Receiver bias (P3_04)"),
]
L2_MAND = [
    ("L2.1", "Observation files and header", "file per day, hours covered, gaps; receiver, antenna and their changes",
     "FO1; L2_1_days, L2_1_header_changes"),
    ("L2.2", "Tracking vs visibility", "share of the visible time each satellite was tracked", "FO2; L2_2_tracking"),
    ("L2.3", "Signals", "which signals are recorded and used, L1-only satellites", "FO3; L2_3_signals_daily"),
    ("L2.4", "Navigation readiness", "share of tracked satellite-epochs with a healthy orbit", "FO4; L2_4_nav_readiness"),
    ("L2.9", "Report", "one HTML page with every table and figure", "station_<SITE>_<year>_report.html"),
]
L2_OPT = [
    ("L2.5+6", "Receiver characterisation and receiver DCB",
     "SNR and multipath vs elevation, slip-detector noise model (used by VTEC products), receiver DCB against the GIM",
     "FO5-FO12; L2_5_*, L2_6_*", "the noise model of VTEC products; needs Global data L1.5, L1.6"),
    ("L2.7", "Keep the decoded days", "saves the decoded observations (about 3 MB per day) so VTEC products "
                                      "skip decoding", "_station/<SITE>/decoded", "faster VTEC products"),
    ("L2.8", "Reference-day figures", "observables, geometry and pierce points, slips and arcs, calibration on one "
                                      "quiet day", "F15 F16 F17 F08 F21 F21c F24a F24b F09 F11 F26a-c F12 F13 F18 F10 "
                                                   "F10b F27 F27g; L2_8_*", "-"),
]

# ------------------------------------------------------------------------------------------- layer 3: mandatory, goals
L3_MAND_FILES = [
    ("FINAL/<SITE>_<year><doy>_vtec.csv.gz", "per satellite and 30-s epoch: slant TEC, VTEC of every chosen model "
                                              "and geometry, elevation, pierce point"),
    ("FINAL/<SITE>_<year><doy>_veq.csv", "per 5-min epoch: VEq (station vertical TEC) of every chosen model, GIM, "
                                          "uncertainty"),
    ("FINAL/README_<SITE>_<year>_VTEC.txt", "every column explained"),
    ("FINAL/<SITE>_<year>_daily_summary.csv", "one line per day: satellites, epochs, levels, flags"),
    ("P3_01/batch_status, year_qc_flags", "what ran per day, quality flags of the period"),
]
# goal -> (title, one line, steps, models it needs)
GOALS = [
    ("validation", "Validation against the GIM", "how the product compares with the CODE global maps: daily mean / RMS, "
     "satellite mean vs VEq, 10-day windows", ["P3_02_C3", "P3_03_C4", "P3_03_C2"], ["M4"]),
    ("e4", "Storm-resolving VTEC (E4, every 30 s)", "epoch-wise VEq with gradients - needed for storms",
     ["P3_03_C5"], ["M4", "E4"]),
    ("single", "Single CSV files of the period", "VEq of every model with dates, VTEC per satellite (long / wide), "
     "E4 every 30 s, 00 UT steps - for a chosen time span", ["P3_03_S"], []),
    ("series", "Time-series plots", "VEq of every model with the GIM, VTEC per satellite, E4, ROTI over a time span",
     ["P3_03_T"], []),
    ("roti", "ROT and ROTI (irregularities)", "rate of TEC every 30 s and its index: day x UT and day x local-time maps, keogram, occurrence by magnetic local time, ROT files",
     ["P3_03_R"], []),
    ("rotih", "ROTI-H: hourly ROTI after Kermarrec", "an extra ROTI method: GPS, elevation >= 30 deg, hourly median, "
     "classes 0.1-1.5 TECU/min, ratio to the station's quiet reference of each hour (running +-15 days)",
     ["P3_03_H"], []),
    ("ddm", "Diurnal double maxima", "days with two VTEC maxima, their timing per month and season", ["P3_03_C6"], []),
    ("arcs", "Arcs, slips and gaps per satellite", "heat maps of cycle slips, kept arcs and data gaps", ["P3_01_C4"], []),
    ("receiver", "Receiver bias through the period", "the station's receiver DCB from four routes and the "
     "neighbouring GIM stations", ["P3_04_C2"], ["M4"]),
    ("height", "Effective shell height", "which ionospheric shell height fits the GIM best, per day", ["P3_05_C1",
                                                                                                      "P3_05_C2", "P3_05_E"],
     ["M4"]),
]
LOCKED_MODELS = {"models": ["M0", "M3"], "geometries": ["mslm"]}      # always computed by the daily processing

# ------------------------------------------------------------------------------------------------ output descriptions
OUTPUTS = [
    # layer 1
    ("L1_1_files*", "Global data", "every global file found: kind, day, centre, folder"),
    ("L1_1_calendar*", "Global data", "days found per kind of global file"),
    ("nav_clean_gps*", "Global data", "screened GPS broadcast orbits of the year (used by every step)"),
    ("nav_clean_glo*", "Global data", "screened GLONASS broadcast orbits of the year"),
    ("nav_rejected*", "Global data", "broadcast records rejected by the screening and why"),
    ("L1_3_*", "Global data", "satellite coverage, health and GLONASS channels per day"),
    ("L1_4_*", "Global data", "satellite identity: PRN, SVN, block"),
    ("L1_5_*", "Global data", "CODE satellite / station DCBs (monthly) and daily OSB"),
    ("L1_6_gim_index*", "Global data", "GIM per centre and day: global mean TEC, RMS"),
    ("L1_6_gim_aux*", "Global data", "receiver and satellite DCBs from the GIM headers"),
    # layer 2
    ("L2_1_*", "Station check", "files per day, hours covered, gaps, receiver / antenna changes"),
    ("L2_2_*", "Station check", "tracked share of the visible time per satellite and day"),
    ("L2_3_*", "Station check", "signals recorded and used per day"),
    ("L2_4_*", "Station check", "navigation readiness per day"),
    ("L2_5_elevation*", "Station check", "SNR and multipath against elevation"),
    ("L2_5_mw_noise*", "Station check", "slip-detector noise model per C/N0 bin (used by VTEC products)"),
    ("L2_5_satellite*", "Station check", "SNR and 5-min noise per satellite and day"),
    ("L2_5_snr_steps*", "Station check", "S1 / S2 steps per satellite (e.g. GPS Flex Power)"),
    ("L2_6_receiver_dcb_per*", "Station check", "receiver DCB estimated from each satellite"),
    ("L2_6_receiver_dcb*", "Station check", "receiver DCB per day: ours vs the GIM value"),
    ("L2_6_satellite_offsets*", "Station check", "per-satellite offsets (GPS blocks, GLONASS channels)"),
    ("L2_6_m3_check*", "Station check", "per-satellite pattern: L2.6 vs the layer-3 M3 / M4 biases"),
    ("L2_8_*", "Station check", "reference day: passes, clock jumps, coverage, cuts, calibration summary"),
    # layer 3
    ("*_vtec.csv.gz", "VTEC products", "THE PRODUCT per satellite and 30-s epoch (slant TEC, VTEC per model)"),
    ("*_veq.csv", "VTEC products", "THE PRODUCT per 5-min epoch: VEq of every model, GIM, uncertainty"),
    ("README_*", "VTEC products", "explanation of every column of the product"),
    ("*daily_summary*", "VTEC products", "one line per day of the product"),
    ("*level_terms*", "VTEC products", "level term L of the VEq uncertainty"),
    ("batch_status*", "VTEC products", "what ran per day (daily processing)"),
    ("year_qc_flags*", "VTEC products", "quality flags per day"),
    ("arcs_per_sat*", "VTEC products", "kept arcs, slips and gaps per satellite and day"),
    ("gim_daily*", "VTEC products", "daily mean / RMS of (product - GIM) per model"),
    ("gim_satbias*", "VTEC products", "satellite biases compared with the GIM's"),
    ("gim_zenith*", "VTEC products", "product and GIM at the zenith, per epoch"),
    ("bias_m4*", "VTEC products", "M4 satellite biases per day"),
    ("bias_20*", "VTEC products", "M3 / M0 satellite biases per day"),
    ("*day_boundary_steps*", "VTEC products", "VEq step at every 00 UT between consecutive days"),
    ("*veq_all_models*", "VTEC products", "single file: VEq of every model with date columns"),
    ("*satellites_long*", "VTEC products", "single file: VTEC per satellite, one row per satellite and epoch"),
    ("*satellites_wide*", "VTEC products", "single file: VTEC M4 per satellite, one column per satellite"),
    ("*E4_30s*", "VTEC products", "single file: E4 every 30 s"),
    ("roti_*", "VTEC products", "ROTI per satellite and window / per day / threshold"),
    ("rot_30s_*", "VTEC products", "ROT of every satellite and 30-s epoch (arc, UT, local time, MLT)"),
    ("products_*_report*", "VTEC products", "layer-3 report: steps, key tables, every figure, log"),
    ("receiver_dcb_daily*", "VTEC products", "receiver DCB per day from M3, M4, L2.6, CODE (P3_04)"),
    ("neighbours*", "VTEC products", "nearest GIM stations and their DCB wander (P3_04)"),
    ("storm_5min*", "Storm", "5-min series around the storm: every model, E4, dVTEC, ROTI"),
    ("storm_30s*", "Storm", "30-s E4 around the storm"),
    ("quiet_days*", "Storm", "quiet reference days used for dVTEC"),
    ("model_comparison*", "Storm", "every model over the storm: peak, mean, difference and RMS to E4 and GIM"),
    ("roti_top50*", "Storm", "the 50 largest ROTI values with satellite and time"),
]


def describe(name: str) -> tuple[str, str]:
    """(layer, description) of an output file name; ('', '') when unknown."""
    for pat, layer, what in OUTPUTS:
        if fnmatch.fnmatch(name, pat):
            return layer, what
    return "", ""


def glossary(cat) -> list[dict]:
    """Every ID with its meaning: layer parts, figures of every layer, layer-3 steps, models."""
    from .. import globalprod as gp
    from .. import stationprod as sp
    rows = []
    for pid, t, w, *_ in L1_MAND + L1_OPT:
        rows.append({"id": pid, "layer": "2 Global data", "meaning": f"{t}: {w}"})
    for fid, t in gp.FIGS.items():
        rows.append({"id": fid, "layer": "2 Global data", "meaning": t})
    for pid, t, w, *_ in L2_MAND + L2_OPT:
        rows.append({"id": pid, "layer": "3 Station check", "meaning": f"{t}: {w}"})
    for fid, t in sp.FIGS.items():
        rows.append({"id": fid, "layer": "3 Station check", "meaning": t})
    for st in cat.ordered():
        if st.moved:
            continue
        rows.append({"id": st.id, "layer": "4 VTEC products", "meaning": f"{st.title}: {st.what}"})
        for f in st.figures:
            rows.append({"id": f.id, "layer": "4 VTEC products", "meaning": f"{f.title} (step {st.id})"})
    from .. import storm
    for fid, t in STORM_FIGS.items():
        rows.append({"id": fid, "layer": "5 Storm analysis", "meaning": t})
    for m in cat.models.get("vtec_models", []) + cat.models.get("geometries", []):
        rows.append({"id": m["id"], "layer": "Models", "meaning": f"{m['title']}: {m.get('what', '')}"})
    _ = storm
    seen, out = set(), []
    for r in rows:
        k = (r["id"], r["layer"])
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


STORM_FIGS = {"ST1": "the storm in one view: E4, VEq, GIM, dVTEC against quiet days, ROTI",
              "ST2": "VTEC of every satellite through the storm",
              "ST3": "keograms: VTEC and ROTI against pierce-point latitude and time",
              "ST4": "pierce-point maps of VTEC / ROTI at chosen times",
              "ST5": "check of the largest ROTI: slant TEC and ROT of the satellites behind it",
              "ST6": "the models compared over the storm, and each minus E4"}


def fig_title(name: str, cat) -> tuple[str, str]:
    """(ID, title) of a figure file name such as 'FO5_snr_elevation_POTS_2024.jpg'."""
    fid = name.split("_")[0]
    for r in glossary(cat):
        if r["id"] == fid:
            return fid, r["meaning"]
    return fid, name


def figure_files(out: Path, site: str, year: int) -> list[Path]:
    """Every figure of this project: Global data, Station check, VTEC product folders, storm folders."""
    site = (site or "").upper()
    dirs = [out / "_global" / str(year) / "FIGURES", out / "_station" / site / str(year) / "FIGURES"]
    dirs += sorted(out.glob(f"{site}_{year}_*/outputs/FIGURES"))
    dirs += sorted(out.glob(f"{site}_{year}_*/outputs/STORM/*"))
    files = []
    for d in dirs:
        if d.is_dir():
            files += sorted(p for p in d.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    return files


def table_files(out: Path, site: str, year: int) -> list[Path]:
    site = (site or "").upper()
    roots = [out / "_global" / str(year), out / "_station" / site / str(year)] + sorted(out.glob(f"{site}_{year}_*"))
    files = []
    for r in roots:
        if r.is_dir():
            for p in r.rglob("*"):
                if p.is_file() and (p.name.endswith((".csv", ".csv.gz", ".txt")) and "logs" not in p.parts
                                    and "days" not in p.parts and "decoded" not in p.parts):
                    files.append(p)
    return files
