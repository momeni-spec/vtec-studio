"""Help pages. The lists of analyses, plots, models and data are generated from the catalogue, so they stay current."""
from __future__ import annotations

from ..recipe import list_profiles, load_profile
from ..registry import Catalog

QUICK = """
### Quick start
The left side lists the **workflow**: six steps, done from top to bottom. A green tick = done for the station and
period shown in the bar at the top. The **Overview** page says which step is next.

1. **Project** – choose the station (type its 4-character code or click it on the globe), the **data folder** (it
   is searched with all its sub-folders for the station's observation, navigation, GIM and bias files), the **year
   and days** among those found, and the **results folder** (1.2). Everything else uses these choices; the bar at
   the top shows them on every page (*Change* returns here).
2. **Global data** – the satellites and products of the year, the same for every station: screened broadcast
   orbits, satellite health and identity (block), GLONASS channels, CODE satellite biases, GIM maps. Press
   **Run 2 · Global data**; tick the optional parts you want (L1.5 and L1.6 are needed by the receiver DCB in step 3). Made once per year.
3. **Station check** – the station's own data before any VTEC: days and gaps, tracking, signals, receiver SNR,
   multipath and noise model, receiver DCB, and the reference-day figures (observables, geometry, slips,
   calibration). Tick the optional parts and press **Run 3 · Station check**; the report opens with every table and figure.
4. **VTEC products** – the daily processing to calibrated STEC / VTEC with the bias models, validation against
   the GIM, the final files and the analyses. In 4.1 the lock marks what is always computed and written; below it you
   **choose by goal** (validation, E4, single CSV files, ROTI, ...) and the app ticks the analyses and plots each
   goal needs. 4.7 shows what will be computed and reused; press **Run 4 · VTEC products**.
5. **Storm analysis** – click a storm of the period (or type a date), choose the results folder and press
   *Analyse the storm*: how VTEC and the irregularities (ROT / ROTI) above the station changed against quiet days.
6. **Results** – every report, figure and CSV file.

The app opens on the start page with three cards (always reachable again from the left column or the top bar, locked while a run is going on): **1 New station** (another station, year or period - the results folder and your choices stay, nothing is deleted), **2 Continue** (a list of the projects already in the results folder - station, days, which layers are done, storms - one click opens it with its own settings; nothing is deleted) or **3 Start clean**.
Start clean empties every setting (nothing ticked) and can also delete what the app computed for this project
(Global data, Station check, VTEC products, cache - you tick which). Your **data folder is never changed**. The
broom icon at the top right opens Start clean at any time; the icon next to it creates a desktop shortcut.
**Results** has five tabs: reports and folders, every figure with its meaning, every table / CSV file with its
meaning, the models and where their columns are, and a glossary of every ID (F01, FO5, L2.6, P3_04, ...).
"""

WORKFLOW = """
### How the processing is organised
| Step | What happens | How often |
|---|---|---|
| **2 Global data** (part codes L1.x) | orbits, satellite catalogue and identity, satellite biases, GIM index | once per year |
| **3 Station check** (part codes L2.x) | the station's files and receiver; reference-day figures; the slip-detector noise model used by step 4 | once per station and period |
| **4 VTEC products** (steps P1-P3) | daily processing (M0 + M3), quality flags, GIM comparison, M4, export, E4, analyses | per run |
| **5 Storm analysis** | reads the product of step 4 | any time |

Inside step 4 the panels are numbered 4.1-4.7. Core steps (lock icon) always run; the others are optional and only
read saved results. A step is not repeated when its settings and inputs are unchanged (fingerprints); 4.7 shows this
before you run.
"""

RESULTS = """
### Where the results go
```
<results folder>\\
   <SITE>_2024_DOY050-075\\        ONE FOLDER PER STATION, YEAR AND PERIOD (+ _name if you gave a run name)
      outputs\\FINAL\\              THE PRODUCT for these days: <SITE>_2024DDD_vtec.csv.gz, <SITE>_2024DDD_veq.csv, README,
                                  daily summary, level terms; FINAL\\HIGHRATE\\ = E4 every 30 s;
                                  FINAL\\SINGLE\\ = the whole period in single CSV files (step 'Single CSV files')
      outputs\\FIGURES\\            the figures ticked in the last run (only those)
      outputs\\logs\\               the HTML reports of the last run (text, tables, every figure)
      outputs\\P1_01, P3_01 ...      intermediate tables of THIS period (flags, GIM comparison, M4 ...)
      outputs\\P3_01\\days, P1_05     links to the shared cache below (not copies)
      runs\\<date_time>\\           every run of this folder: recipe.json (all settings), run_log.txt,
                                  plan.txt (what was reused / computed and why), executed_cells\\
   _cache\\<SITE>_2024\\            shared daily processing (M0 + M3, one set of files per day) and the
                                  navigation tables - the slow part (~40 s per day), used by every period
```
**Why this layout.** The results of a period depend only on its days and the settings: the flags, the M4 window and
all yearly statistics see the chosen days only. A results folder always holds the result of its **last** run, made
completely with that run's settings (a step whose settings or inputs changed recomputes everything for the period);
`runs\\` keeps the settings and log of every run. To keep two variants side by side, give a **run name** (4.6 Output and recipe).

**What is reused.** A processed day in the cache is reused only if its *fingerprint* is the same: observation file
(name, size, time), navigation tables, satellite systems, frozen choices and program code. Each later step has a
fingerprint too (its code, options, models, the days and their daily fingerprints, the steps it reads). The plan in
4.7 Plan and run shows the decision for every step before you run.

**What you can delete.** A results folder (button on the Results page, or in Explorer): only that period is gone;
the cache is kept, so running the days again takes minutes. The cache: everything still works, the days are just
processed again. Folders of earlier versions are listed on the Results page as safe to delete.
"""

RECIPES = """
### Recipes
A recipe is a small text file with every choice of the panels. Save one in 4.6 (e.g. `storm_may2024.json`) and
load it later to repeat or adapt the run. Every run also stores its own recipe in `runs\\<date_time>\\recipe.json`.
"""

STORM = """
### Storm analysis (Storm page)
1. Type the **storm date**, the days before and after (the *storm window*), the elevation mask for ROTI and the maps.
   The storms of the chosen period (Kp, NOAA G-scale) are listed as buttons: a click sets the date.
2. Choose a **results folder** that holds the window days with E4 (the page says which folders cover them). If none
   does, press **Prepare these days (VTEC products)**: it sets the days to the window +-15 days (for the quiet
   days and the M4 window; 27 days before with the 27-day median) with E4 ticked - it shows the period now and
   after and asks first; Run there and come back.
3. **Quiet reference** (dVTEC = E4 - quiet): *automatic* = lowest daily Kp sum (GFZ), then lowest ROTI, within 15 days;
   *International Quiet Days* = the official Q1-Q5 days of the month (GFZ, derived from Kp; downloaded once, then
   stored), quietest first; *27-day median* = every usable day of the 27 days (one solar rotation) before the window,
   disturbed days included; *my list*. Flagged and incomplete days are always left out.
4. **Analyse the storm.** Figures, tables and a summary go to `<results folder>\\outputs\\STORM\\<date>\\`; a second
   analysis of the same date with other settings goes to `<date>_2` (the settings are in storm_options.json).

| Figure | What it shows |
|---|---|
| ST1 | E4 every 30 s with VEq M4, the CODE GIM and the **quiet-day reference** (median and IQR by UT); **dVTEC** = E4 - quiet (TECU and %); **ROTI** median and 90th percentile; satellites |
| ST2 | the **unsmoothed VTEC of every satellite** at its pierce point, coloured by IPP latitude |
| ST3 | **keograms**: VTEC and ROTI by pierce-point latitude and time |
| ST4 | **pierce-point maps** around the pole at the times of the largest ROTI, increase, decrease and E4 |
| ST5 | **check of the largest ROTI**: calibrated slant TEC and ROT of the satellites behind it, +-1 h |
| ST6 | **the models compared**: VEq of every model and geometry of the product (M0, M3, M4; MSLM, 350 km), E4 and the GIM, and each one minus E4; table `model_comparison.csv` (peak, mean, difference and RMS to E4 and to the GIM, correlation with E4) |

**The quiet-day reference** (grey line and band in ST1) is the SAME station's VTEC on quiet days, not a model: for
every 15-min slot of UT, the median of E4 over the chosen quiet days (their dates are written on the figure) and the
25-75 % spread of those days. One such typical day is drawn again under every day of the storm window, at the same
UT - that is why it follows the daily cycle and looks "synchronised": dVTEC compares each moment of the storm with
what this station normally shows at that time of day.

**Which epochs:** every levelled epoch above the elevation mask, including the epochs that the M4 fit rejected as
outliers (`used_M4 = 0`): they still have a calibrated slant TEC, and the outlier rule removes exactly the steepest
storm gradients. VEq and E4 use only the kept epochs; the summary gives the share that was rejected.

**Storms of a period (Project 1.1 and the Storm page):** the program reads the official Kp index from GFZ Potsdam (kp.gfz.de, CC BY 4.0;
kept in `~/.vtecstudio_kp`) and lists every storm (3-h Kp >= 5-, gaps up to 6 h merged) with its NOAA G-scale
category: G1 Kp 5, G2 Kp 6, G3 Kp 7, G4 Kp 8 to 9-, G5 Kp 9. A button opens the Storm page at that date. Offline,
give a Kp file downloaded from kp.gfz.de.

**ROT / ROTI:** ROT = change of the calibrated slant TEC between consecutive 30-s epochs of one satellite arc
(TECU/min); ROTI = its standard deviation in 5-min windows. A single ROT value > 2 TECU/min that is > 4 times both
neighbours is a *step* (an undetected cycle slip or levelling jump, not ionospheric variability) and is removed
before ROTI. A *spike* - one bad epoch, which gives two large ROT values of opposite sign and similar size between
much smaller ones - is removed too (both values). The summary gives how many ROT values were removed, the ROTI
without removal, and the ROTI from only the epochs the M4 fit accepted; `roti_top50.csv` lists the largest values
with satellite and elevation. **Quiet days:** automatically the days within 15 days of the storm with
the lowest daily Kp sum (then the lowest median ROTI), leaving out flagged and incomplete days, or your own list.
"""

SATS = """
### Satellite analyses (VTEC products)
- **Arcs, slips and gaps per satellite** (P3_01 Cell 4): from the daily processing, the kept arcs per satellite and
  day and how they start (rise, data gap, cycle slip = WL cut); heat maps FS1-FS3, totals FS4.
- **ROTI of the period** (P3_03_R): ROT / ROTI on every chosen day (same definition as the Storm page): FR1 ROTI by
  day and UT, FR2 keogram, FR3 occurrence of ROTI above a threshold by magnetic local time and magnetic latitude,
  FR4 daily ROTI and VTEC level; tables in `outputs\\ROTI`.
- **ROTI-H, hourly ROTI after Kermarrec** (P3_03_H, an extra method; P3_03_R is unchanged): GPS satellites above 30 deg,
  ROT from the carrier phase every 30 s, ROTI = sqrt(<ROT^2> - <ROT>^2) over 5-min blocks (at least 6 values, no step
  removal), hourly value = median over satellites and intervals (hours with at least 10 values). Hours are sorted into
  classes bounded at 0.1, 0.3, 0.6, 1.0 and 1.5 TECU/min (below 0.1 the receiver's phase noise sets the index). Each
  antenna is its own reference: for every day and UT hour, the median over the days within +-15 days on which ROTI
  stayed below 0.3 at that hour; results are ratios to it (ROTI and the hourly VEq M4). FH1 classes by day and UT,
  FH2 ratio to the quiet reference, FH3 hourly series and hours per class; tables in `outputs\\ROTI_H`
  (`roti_h_hourly_<year>.csv` has the columns of the Kermarrec file first). Values hold for 30-s data and 5-min
  intervals; thresholds from 1-Hz receivers are on another scale.

ROT_k = (STEC_k - STEC_k-1) / (t_k - t_k-1) [TECU/min] between consecutive 30-s epochs of one arc; ROTI = the
standard deviation of ROT in 5 min (Pi et al., 1997). The satellite and receiver biases are constant along an arc,
so they cancel: ROTI depends only on the carrier phase.

Per-satellite SNR, noise, tracking and signals are on the Station check (L2.2, L2.3, L2.5).
"""

STATIONS = """
### Any station, any year
- **Observation files**: RINEX 2.11 (`.o`, Hatanaka `.d`) and **RINEX 3** (`.rnx`, `.crx`, plain or `.gz` / `.Z`).
  RINEX 3 signals are mapped once per file: GPS L1 = L1C, L2 = L2W (L2X, L2L), C1 = C1C, P2 = C2W (C2X, C2L);
  GLONASS L1 = L1C, L2 = L2P (L2C), P1 = C1P (C1C), P2 = C2P (C2C). The Station check names the codes used.
- **Navigation**: RINEX 2 `.n` / `.g` and RINEX 3 `_MN` / `_GN` / `_RN`; the tables of a year are made once in
  Global data and used by every station.
- **Measured on the station itself**: the slip-detector noise model (Station check L2.5), the receiver DCB (L2.6),
  the station position (RINEX header), the level term L of the VEq uncertainty (from 20 days on).
- **Any year and any period**: the analyses that run the original notebook cells take the chosen year (geomagnetic
  pole from IGRF, storm window from Kp). A period across a year end (Project 1.1, *From - to*) runs year by year:
  one results folder per year (the daily cache and the M4 31-day window are per year).
- **VEq at 00 UT**: every day is calibrated on its own, so VEq can step at midnight. The single CSV files list the
  step at every boundary (`*_day_boundary_steps.csv`); optionally they add continuity columns `veq_..._cont` (the
  step removed by 3-h ramps, half on each side; the original columns are unchanged).
- **Built-in defaults** (Processing parameters, 4.4): elevation mask, shell height and mapping, levelling prior,
  E4 minimum satellites.
- **Systems**: GPS and GLONASS. Galileo and BeiDou are read but not used yet.
"""

PLUGINS = """
### Adding your own analysis or plot
Put two small files in the `plugins` folder of the program (example in `plugins/README.md`): a YAML file that
describes the step (title, phase, dependencies, figures) and a Python file with the function that does the work.
After a restart the new step appears in *Analyses* and its figures in *Plots*. Nothing else needs to be edited.
"""

FAQ = """
### Troubleshooting
- **"Python was not found"** – use the desktop icon, the *Anaconda Prompt*, or the full path
  `C:\\Users\\<you>\\anaconda3\\python.exe -m vtecstudio`.
- **A data row says "folder not found"** – the folder name differs from the profile. Open *Folders → Folder of each
  data item* and enter the real folder; or change it permanently in `profiles/<station>.yaml`.
- **A panel opens instead of the one you clicked** – it is incomplete; the red text next to its button says why
  (no days, a folder missing, data incomplete: complete the files or tick *Continue with the days that have data*
  in 4.5).
- **"could not move ... into the new layout"** – a file inside the old results folder was open (Explorer window,
  Excel, an image viewer). Close it and run again; until then the run starts a new cache (slower, still correct).
- **"Permission denied" / a file "is open in another program"** – a result file is open in Excel or a viewer, and
  Windows locks it. Close it and run again (the program now writes a time-stamped copy instead of stopping).
- **"nav_clean_gps_YYYY.csv.gz not found"** – run Global data (step 2) for that year.
- **A day has status "missing obs" or "error"** – see `batch_status.csv` (column *message*); the other days go on.
- **A step says "planned"** – it is listed but not in this version yet; it cannot be ticked.
- **The folder button does nothing** – it works in the desktop window; in a browser, paste the path from the
  address bar of Windows Explorer.
"""


LAYERS = """
### The computing steps 2, 3 and 4

The left column numbers the six steps 1-6. Steps 2, 3 and 4 compute; their parts carry short codes that appear in
the logs, reports and file names: **L1.x = parts of 2 · Global data**, **L2.x = parts of 3 · Station check**,
**P1-P3 = steps of 4 · VTEC products** (older text may still call them layer 1, 2, 3).

| Step | What | Made | Where |
|---|---|---|---|
| **2 · Global data** (L1.x) | broadcast orbits and their screening, satellite list and health, GLONASS channels, satellite identity (block / type), external satellite biases (CODE DCB, OSB), GIM index | once per year, for every station | `<results>/_global/<year>` |
| **3 · Station check** (L2.x) | observation files, signals, data quality per satellite, receiver SNR / multipath / noise, receiver DCB, reference-day figures | once per station and year | `<results>/_station/<SITE>/<year>` |
| **4 · VTEC products** (P1-P3) | VTEC (M0 / M3 / M4 / E4), validation against GIM, ROTI, figures, single CSV files | per run | `<results>/<SITE>_<year>_DOY...` |

### Parts of 2 · Global data (L1.x)

- **L1.1 Inventory** – every global file of the year (navigation, GIM per centre, monthly DCB, daily OSB, satellite metadata): days found, missing days, unreadable files. Figure FG1, `tables/L1_1_files_<year>.csv`, `L1_1_calendar_<year>.csv`.
- **L1.2 Navigation tables** – *reuse* existing tables or *rebuild* them with the full screening of the P1_05 notebook: slots R01-R24, foreign GLONASS channels, duplicates, invalid states, **orbit continuity** of consecutive records (100 m GPS / 500 m GLONASS), health policy (GPS = 0, GLONASS < 4). `nav/nav_clean_gps_<year>.csv.gz`, `nav_clean_glo_<year>.csv.gz`, `nav_rejected_<year>.csv`, `nav_policy_phase2.json`; figure FG2. The station pipeline (P1_05) uses these tables automatically.
- **L1.3 Satellite catalogue** – per satellite and day: broadcast records, usable records, hours covered by a usable ephemeris, unhealthy days; GLONASS channel per slot and day and its changes. FG3, FG4.
- **L1.4 Satellite identity** – PRN → SVN → block / type from the IGS satellite metadata (`igs_satellite_metadata.snx`, downloaded when missing), PRNs that change satellite during the year, GLONASS channels metadata vs broadcast.
- **L1.5 Satellite biases** – CODE monthly P1-P2 / P1-C1 DCB (satellites and stations), daily OSB → daily satellite DCB (and the station OSBs in the file). FG5.
- **L1.6 GIM index** – per centre and day: maps, interval, global mean TEC and RMS, the DCBs of the IONEX AUX block. FG6. Other centres in their own folders are given to the validation figures (Fig 3b) automatically.
- **L1.7 Report** – `global_<year>_report.html` with all of it.

Every part keeps its result and is skipped next time unless its input files changed (*Recompute every part* forces it).
"""


def markdown_steps(cat: Catalog) -> str:
    out = ["### All analyses and their plots",
           "Kinds: **core** = always runs · **characterisation** = per station · **analysis / validation / science** "
           "= optional.\n"]
    for ph, title in cat.phases.items():
        steps = [s for s in cat.ordered() if s.phase == ph and not s.moved]
        if not steps:
            continue
        out.append(f"#### {title}")
        out.append("| Step | Kind | What it does | Plots | Needs |\n|---|---|---|---|---|")
        for s in steps:
            figs = "<br>".join(f"{f.id} – {f.title}" for f in s.figures) or "–"
            needs = ", ".join(s.depends_on + ([f"model {' or '.join(s.needs_model)}"] if s.needs_model else [])) or "–"
            status = "" if s.run else " *(planned)*"
            out.append(f"| **{s.id}** {s.title}{status} | {s.kind} | {s.what} | {figs} | {needs} |")
        out.append("")
    return "\n".join(out)


def markdown_models(cat: Catalog) -> str:
    """v0.22.0: the full mathematical description (helpmath.MODELS_MATH, equations typeset) + the list of choices."""
    from .helpmath import MODELS_MATH, math_html
    return math_html(MODELS_MATH) + "\n\n---\n\n" + markdown_model_list(cat)


def markdown_model_list(cat: Catalog) -> str:
    out = ["#### The models and geometries you can choose (4.2)", "| Model | Description |\n|---|---|"]
    for key in ("vtec_models", "geometries", "references"):
        for m in cat.models.get(key, []):
            out.append(f"| **{m['title']}** | {m.get('what', '')} |")
    out.append("\nEvery model and geometry you choose becomes columns in the saved product, so they can be compared "
               "on the same days. **M4** is the recommended main product; **E4** resolves storms (no time smoothing).")
    return "\n".join(out)


def markdown_data() -> str:
    """The data items any station needs (folders and names of the built-in template; the data search finds the
    files in any sub-folder of the data folder, so the folder names are only a default)."""
    from ..recipe import TEMPLATE
    p = load_profile(TEMPLATE)
    out = ["### Data the program needs",
           "The data search (Project 1.1) looks in the data folder and all its sub-folders, so any layout works. "
           "Default folder names and the file names it recognises:\n",
           "| Data | Default folder | File names | One per |\n|---|---|---|---|"]
    for k, it in p.get("data_items", {}).items():
        pats = "<br>".join(f"`{x}`" for x in it["patterns"]).replace("cote", "{site}").replace("COTE", "{SITE}")
        folders = "<br>".join(f"`{x}`" for x in [it["folder"]] + it.get("alt_folders", [])).replace(
            "cote", "{site}").replace("COTE", "{SITE}")
        out.append(f"| {it['label'].replace('COTE', 'station')} | {folders} | {pats} | {it.get('per', 'day')} |")
    out.append("\n`{site}` = 4-character station code, `{doy}` = day of year (001-366), `{yy}` = 2-digit year, "
               "`{mm}` = month. RINEX 3 long names (`<SITE>00<CCC>_R_<yyyy><doy>0000_01D_30S_MO.crx`) are found too. "
               "Which items are needed depends on the analyses you tick; the Data check (4.5) lists exactly those.")
    return "\n".join(out)


MISSING = """### Missing days: what happens, and why nothing is filled in

A day **without an observation file** (or without the GPS navigation file) gets **no VTEC** at all. No model fills it:

- **M3 / M4** fit a smooth curve (a cubic B-spline in time, 60-min knots, with a roughness penalty) *inside one day*,
  to the satellite observations of that day only. The spline smooths between the epochs of a day that has data; it is
  not stretched across days and has no observations to fit on a missing day.
- **M4** ties the satellite biases to a running 31-day window of the daily biases: a missing day just leaves one
  day fewer in the window of its neighbours. It does not create values for the missing day.
- **E4** fits a level and two gradients at every 30-s epoch: no epoch, no value.

So a missing day stays an **empty day** (a gap) on purpose. Filling it (interpolation between neighbouring days, a
climatology, or a GIM) would put numbers in the product that were never observed at the station, and an error bar
could not be given. If you need a gap-free series for a model or a figure, fill it in your own analysis and mark the
filled days; the product keeps them empty. Effects of the missing days on the analyses and figures of your run are
listed in **4.5 Data check** (open *What the ... missing files change*) and in the summary box at the end of the run log.
"""


def markdown_environment() -> str:
    """This computer: Python and every library VTEC Studio uses, with the tested versions (docs/ENVIRONMENT.md)."""
    from .. import compat
    rows = ["| Library | On this computer | Needed for | Essential | Tested | Without it |", "|---|---|---|---|---|---|"]
    for r in compat.check():
        st = r["version"] if r["ok"] else f"**{r['version']}**"
        rows.append(f"| {r['name']} | {st} | {r['role']} | {'yes' if r['essential'] else 'optional'} | {r['tested']} | "
                    f"{r['without']} |")
    bad = compat.problems()
    head = ("**Missing essential libraries:** " + "; ".join(bad) + "\n\n") if bad else \
        "All essential libraries are installed.\n\n"
    return ("### Python and libraries on this computer\n\n" + head + "\n".join(rows) +
            "\n\nThe program adapts itself to newer numpy / pandas (vtecstudio/compat.py; e.g. pandas 3). If another "
            "program updates a library **while VTEC Studio is open**, close VTEC Studio and start it again. Every "
            "log of 3 · Station check and 4 · VTEC products starts with a `versions:` line. Details: docs/ENVIRONMENT.md.")


def pages(cat: Catalog, recipe=None) -> dict[str, str]:
    from .helpfigs import markdown_figures
    return {"Quick start": QUICK, "Workflow": WORKFLOW, "Steps 2-4 (global, station, products)": LAYERS, "Data": markdown_data(), "Analyses and plots": markdown_steps(cat),
            "Plots: files and data": markdown_figures(cat, recipe),
            "Models": markdown_models(cat), "Satellites and storms": SATS + STORM, "Missing days": MISSING, "Any station, any year": STATIONS, "Results and recipes": RESULTS + RECIPES, "Add your own": PLUGINS,
            "Troubleshooting": FAQ, "Environment": markdown_environment()}
