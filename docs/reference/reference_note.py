"""VTEC Studio - Reference note: what every screen, box, icon and button does, in the order you meet them.

The text lives here (CONTENT) and is extended at each step of the walk-through; run
    python docs/reference/reference_note.py
to rebuild docs/reference/VTEC_Studio_Reference_Note.pdf.

Chapter status:  CHECKED = gone through together on the real POTS run;  DRAFT = described from the program, to be
checked and improved when we reach it.
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).parent
IMG = HERE / "img"
OUT = HERE / "VTEC_Studio_Reference_Note.pdf"
VERSION = "0.21.2"
EDITION = "Edition 4 - 5 December 2026 (full-year POTS run in progress; Steps 4-6 checked when it finishes)"

LOCK = "\U0001F512"  # not drawn by every font; the builder replaces it with the word [locked]

# Each entry: ("h1", title, status) | ("h2", title) | ("p", text) | ("note", text)
#             ("items", [(item, what it is / does, remark), ...]) | ("img", file, caption) | ("break",)
CONTENT = [
    # ------------------------------------------------------------------------------------------------ 0
    ("h1", "0 · How to read this note", ""),
    ("p", "VTEC Studio turns the RINEX observation files of one GNSS station into calibrated slant and vertical TEC, "
          "checks it against the CODE global ionosphere maps (GIM) and analyses it (ROTI, storms, diurnal maxima). "
          "It works for any station and any year. The work is done in three layers, always in this order:"),
    ("items", [
        ("Layer 1 · Global data", "Everything that depends only on the satellites and the date: orbits, satellite "
         "health and identity, GLONASS channels, CODE satellite biases, GIM index. Made once per year, the same for "
         "every station.", "Step 2"),
        ("Layer 2 · Station check", "The station's own observation files before any VTEC: days and gaps, tracking, "
         "signals, receiver noise, receiver DCB, reference-day figures. Made once per station and period.", "Step 3"),
        ("Layer 3 · VTEC products", "The daily processing to STEC / VTEC with the models M0, M3, M4, E4, the "
         "validation against the GIM, the final product files and the analyses.", "Step 4"),
        ("Storm analysis · Results", "A storm of the period studied with every model; then a browser of every "
         "report, figure, table and model.", "Steps 5, 6"),
    ]),
    ("p", "The chapters follow the screens in the order you meet them. In the tables, the first column names the "
          "item exactly as written on the screen."),
    ("items", [
        ("[locked] (lock sign)", "Mandatory: always made, cannot be unticked.", ""),
        ("Empty checkbox", "Optional: made only when you tick it. After Start clean nothing optional is ticked.", ""),
        ("CHECKED / DRAFT", "Chapter status. CHECKED: gone through together on the real POTS run. DRAFT: described "
         "from the program, improved when we reach it.", ""),
    ]),
    ("h2", "Which steps need the internet"),
    ("p", "<b>Only three things are ever downloaded; everything else works offline.</b> Each page shows this in a "
          "bold line with a wifi sign under its title. When a download fails (no connection, server down), the run "
          "goes on without it, the log gets a line INTERNET INTERRUPTED naming what is missing, and a message stays "
          "on the screen until you close it: connect and run again later."),
    ("items", [
        ("Step 1 Project", "<b>Kp (GFZ)</b> for the storm table; place name of the station (OpenStreetMap). Both "
         "kept after the first time.", "<b>needs internet once</b>"),
        ("Step 2 Global data", "<b>Only L1.4</b>: the IGS satellite metadata, the first time (kept in "
         "_global).", "<b>needs internet once</b>"),
        ("Step 3 Station check", "<b>Only L2.8</b>: Kp to find the quietest day, if the Kp of the year is not "
         "stored yet. Without Kp the day is chosen by phase noise and the log says so.", "<b>usually offline</b>"),
        ("Step 4 VTEC products", "Nothing.", "<b>offline</b>"),
        ("Step 5 Storm analysis", "Kp of the year if not stored yet.", "<b>usually offline</b>"),
    ]),
    ("h2", "Every figure says which data it shows"),
    ("p", "Above the title of every saved figure a small grey line reads 'Data: <folder>/<file>' - the table(s) the "
          "figure was drawn from, with the folder relative to the results folder (daily files are folded into one "
          "pattern, e.g. roti_5min_*.csv.gz (366 files)). Next to the figure, <figure>_data.txt lists the full path "
          "of every table the step had read and written up to that figure, so any figure can be redrawn with one's "
          "own scripts."),
    ("note", "Safety rule of the whole app: your data folder (RINEX, navigation, GIM, DCB files) is never changed or "
             "deleted. The app writes only inside the results folder you choose."),

    # ------------------------------------------------------------------------------------------------ A
    ("break",),
    ("h1", "A · Opening the app", "CHECKED"),
    ("h2", "A1 · The start window: Continue or Start clean"),
    ("p", "Shown once when the app opens, if a previous project exists (on the very first run you go straight to "
          "the Welcome page)."),
    ("items", [
        ("Continue (blue card, play icon)", "Keeps every setting and result as you left them. The card shows the "
         "station and the period of the last project.", "Use it to go on with work in progress."),
        ("Start clean (red card, broom icon)", "Opens the Start clean window (A2): empties the settings, and "
         "optionally deletes computed results.", "Use it to begin a project from zero."),
    ]),
    ("img", "a1_start_dialog.png", "A1 · Start window (example with an older project)."),
    ("h2", "A2 · The Start clean window"),
    ("items", [
        ("Green line", "Reminder: the data folder is never changed or deleted.", ""),
        ("Settings only (level 1)", "Station, period, folders and every choice go back to empty; nothing optional "
         "ticked. Computed results stay in the results folder and are reused if you choose the same again.",
         "Fast restart; recommended when results are still valid."),
        ("Settings and computed results (level 2)", "Also deletes what the app made. Four ticks choose what: Global "
         "data (_global), Station check (_station), VTEC products (result folders), daily cache (_cache). The list "
         "of folders and their size is shown.", "Deletes only inside the results folder."),
        ("I understand: the folders listed above are deleted", "Safety tick; level 2 does nothing without it.", ""),
        ("Save a settings report of the current settings first", "Keeps a record of the old settings before "
         "emptying them.", "Ticked by default."),
        ("Cancel / Start clean (red button)", "Close without change / do it. The page then reloads on Welcome.", ""),
    ]),
    ("img", "a2_start_clean.png", "A2 · Start clean window, level 1 chosen."),
    ("note", "Only two things are touched by Start clean: the small settings file of the app "
             "(.vtecstudio_last_recipe.json in your user folder) and, at level 2, the ticked folders inside the "
             "results folder. Deleting those folders by hand (with the app closed) is equally safe."),

    # ------------------------------------------------------------------------------------------------ B
    ("break",),
    ("h1", "B · The window frame (always visible)", "CHECKED"),
    ("h2", "B1 · Header (dark blue band)"),
    ("items", [
        ("Logo + VTEC Studio + tagline", "Name of the app. Click it to go back to the Start page.", ""),
        ("Badges (Any station, any year · M0 · M3 · M4 · E4 · GIM validation · ROTI · storms)", "Information only: "
         "what the app can do. Not buttons.", "On a wide screen two more appear: RINEX 2 / 3, GPS + GLONASS."),
        ("Icon: phone with arrow", "Creates the VTEC Studio icon on your desktop, to start the app with a "
         "double-click.", "Needed once."),
        ("Icon: scissors", "Extract a period: opens Results > Extract a period (chapter I) - figures and CSV files of "
         "any span of a finished run, nothing recomputed.", ""),
        ("Icon: broom", "Start clean (window A2), at any time.", ""),
        ("v0.20.x", "Version of the app. Quote it when you report a problem.", ""),
    ]),
    ("h2", "B2 · Left column: WORKFLOW"),
    ("items", [
        ("1 Project ... 6 Results", "The six steps in order. Click one to open its page.", ""),
        ("Number in a circle", "Every step keeps its number. White circle: not done yet; dark: the page open now; "
         "green with a small tick: done for this project; red pulsing: running. 'VTEC products' is done only "
         "when the final product exists (FINAL daily summary), not when a run was started.", ""),
        ("Subtitle of Project", "The period of the project, e.g. 'POTS · 2024 · DOY 050-075 · 26 days'. Check it "
         "before a run: it decides which days every layer processes.", "important"),
        ("Sub-items 4.1 ... 4.7 under 4 VTEC products", "The seven panels of step 4: 4.1 Analyses, 4.2 Plots, 4.3 "
         "Models, 4.4 Processing parameters, 4.5 Data check, 4.6 Output and recipe, 4.7 Plan and run. The small "
         "circle shows the current panel.",
         "See chapter G."),
        ("Start page", "Back to the Welcome / overview page (chapter C).", ""),
        ("Help", "Short manual, workflow and station notes inside the app.", ""),
    ]),

    # ------------------------------------------------------------------------------------------------ C
    ("break",),
    ("h1", "C · Start page (Welcome)", "CHECKED"),
    ("items", [
        ("Welcome card", "On a new project: what the app does, what you need (a folder with the station's "
         "observation files, navigation, GIM and DCB files), how long a first run takes.", ""),
        ("Start a new project (big button)", "Opens Step 1 Project.", ""),
        ("Project card (after a project exists)", "Station, period, data and results folders. Change: opens "
         "Project. New project: empties station, folder, years and days (results folder and choices stay).", ""),
        ("How it works line", "Explains the left column and the Next buttons.", ""),
        ("Six step cards with Open (and Report)", "Each step in one sentence; Open goes to its page; Report "
         "opens the HTML report of that layer once it exists.", ""),
    ]),
    ("img", "c_start_page.png", "C · Start page of a new project."),

    # ------------------------------------------------------------------------------------------------ D
    ("break",),
    ("h1", "D · Step 1 · Project", "CHECKED"),
    ("p", "Station, data and period - chosen once, used by every later step. Two panels, 1.1 and 1.2."),
    ("items", [
        ("Start page button (top right, house icon)", "Back to the Start page; nothing typed is lost. The same "
         "button is on every page.", ""),
    ]),
    ("h2", "D1 · Panel 1.1 · Station, data and period"),
    ("items", [
        ("Header: N days selected", "Number of days chosen so far (0 on a new project).", ""),
        ("1 · Station - Station code (4 characters)", "Type the code (e.g. POTS). Its information appears: "
         "name, coordinates, receiver/antenna where known, nearest reference places, how it will be processed.",
         "Any station works; unknown ones are placed from the RINEX header."),
        ("Globe", "The 514 IGS stations are grey points; click one to choose it. Whole globe / Zoom on station "
         "change the view. The dotted ring is the reach of the ionospheric pierce points.", ""),
        ("2 · Data folder (box + folder icon)", "Where your files are. The folder is searched with all its "
         "sub-folders, nothing outside it. The folder icon opens a folder chooser.", ""),
        ("Search button", "Searches the folder and lists what it found: observation files of the station per "
         "year, navigation, GIM, DCB / OSB.", "Press it after choosing the folder."),
        ("Observation formats read", "RINEX 3 (.crx Hatanaka or .rnx), RINEX 2 Hatanaka (.d) and plain RINEX 2 (.o), "
         "each also packed (.gz, .Z, .zip). Plain RINEX 2 is compressed to Hatanaka in memory and read by the same "
         "reader (identical result, tested).", "any station"),
        ("3 · Year and days - found line", "e.g. 'Observation files of POTS found for 2024: DOY 001-366'.", ""),
        ("Years", "The year(s) of the project; empty on a new project.", ""),
        ("Use all days found", "Chooses every day that has an observation file.", ""),
        ("Months and days / Day-of-year ranges / From - to", "Three ways to choose the period: month buttons "
         "(+ All / None) and 'Days of the month' (all, or 1-10, 15); DOY ranges (e.g. 50-75); or two dates, also "
         "across the year end.", "POTS run: 2024, DOY 50-75 = 26 days."),
        ("Geomagnetic storms in the chosen period", "Appears once a year is chosen. Kp of the period from GFZ "
         "Potsdam (bar chart, red dashed line = Kp 5-), table of storms with start, end, length, largest Kp, NOAA "
         "scale G1-G5 and DOY, and one chip per storm ('Analyse on the Storm page'). Refresh icon: read Kp again.",
         "Needs internet the first time; offline, give a Kp file in the box shown."),
        ("4 · What VTEC needs, and what your folder has", "Table per kind of file: needed (mandatory / recommended "
         "/ optional / not needed), found for the chosen days (ok n/n, partial, missing), used for. The yellow "
         "line sums up on how many days VTEC and the GIM comparison are possible.", ""),
        ("Check and continue to 1.2", "Checks station, data folder and days. If something is missing a warning "
         "says what; otherwise a green message confirms and the page moves to 1.2.", ""),
    ]),
    ("img", "d1_project_top.png", "D1 · Panel 1.1 of a new project (empty, 0 days)."),
    ("h2", "D2 · Panel 1.2 · Folders"),
    ("items", [
        ("Data folder: ...", "Reminder of the folder chosen in 1.1.", ""),
        ("Results folder (box + folder icon)", "Where everything the app makes is written: _global (layer 1), "
         "_station (layer 2), the product folders (layer 3), _cache.", "Any folder; never inside the data folder."),
        ("Advanced: a different folder for one data item", "Filled in by the search; only to point one kind of "
         "file (e.g. GIM) to another folder.", "Normally leave it."),
        ("Next: 2 · Global data", "Checks 1.1 and 1.2 and opens Step 2.", ""),
    ]),
    ("img", "d2_needs_folders.png", "D2 · End of 1.1 (needs table, Check and continue) and panel 1.2."),

    # ------------------------------------------------------------------------------------------------ E
    ("break",),
    ("h1", "E · Step 2 · Global data (layer 1)", "CHECKED"),
    ("p", "Made once per year from the global files, the same for every station. Written to "
          "<results>/_global/<year>. The other pages find these products by themselves."),
    ("h2", "E1 · Settings and run"),
    ("items", [
        ("Year (from Project)", "The year to build, chosen among the Project years.", ""),
        ("Global files searched in", "The Project data folder (shown, not typed).", ""),
        ("The global files are in another folder", "Tick only if navigation / GIM / bias files are kept elsewhere "
         "(e.g. a common folder for all stations); a folder box then appears.", "Normally unticked."),
        ("Wanted there", "Navigation (RINEX 2 brdc .n / .g or RINEX 3 BRDC _MN), GIM (IONEX), CODE monthly DCB, "
         "daily OSB (.BIA). The IGS satellite metadata is downloaded when missing.", ""),
    ]),
    ("h2", "E2 · More options (the defaults are right for a normal run)"),
    ("items", [
        ("Reuse if made, else build (default) / Reuse only / Build again", "How the navigation tables (part L1.2, "
         "the broadcast orbits of the whole year, screened) are obtained: reuse tables already in the results "
         "folder or build them; never build; always rebuild. On a first run nothing exists yet, so the default "
         "builds them; a later station of the same year reuses them. The tables belong to the year, not to a "
         "station.", "Keep the default. 'Reuse only' fails on a first run."),
        ("Folder with navigation tables made before", "Only for tables made elsewhere (e.g. an older run), to skip "
         "building them.", "Leave empty."),
        ("Download the IGS satellite metadata when missing", "Needed for L1.4; internet only the first time.",
         "Keep ticked."),
        ("Recompute every part", "Ignore what is already made and compute again.", "Normally unticked."),
    ]),
    ("h2", "E3 · Parts of layer 1"),
    ("items", [
        ("[locked] L1.1 Inventory of the global files", "Which navigation, GIM, DCB / OSB files exist for each day. "
         "Makes FG1 calendar; L1_1_files, L1_1_calendar.", "Mandatory"),
        ("[locked] L1.2 Navigation tables", "The broadcast orbits of the year, screened (health, outliers); every "
         "later step computes satellite positions from them. Makes FG2; nav_clean_gps, nav_clean_glo.",
         "Mandatory"),
        ("[locked] L1.7 Report", "One HTML page with every table and figure: global_<year>_report.html.",
         "Mandatory"),
        ("L1.3 Satellite catalogue", "Coverage and health per satellite and day, GLONASS channels. FG3, FG4; "
         "L1_3_satellite_daily, glonass_k_by_day.", "Needed for Station check L2.4, L2.6"),
        ("L1.4 Satellite identity", "PRN -> SVN -> block (GPS IIF, III, ...) from the IGS metadata. "
         "L1_4_prn_svn_block.", "Block labels in L2.5 / L2.6"),
        ("L1.5 Satellite biases (CODE)", "Monthly DCB and daily OSB of every satellite. FG5; L1_5_*.",
         "Needed for L2.6 and VTEC products"),
        ("L1.6 GIM index", "Global mean TEC per day, receiver DCBs of the GIM stations. FG6; L1_6_gim_index, "
         "L1_6_gim_aux_dcb.", "Needed for L2.6 and Receiver bias (P3_04)"),
    ]),
    ("note", "POTS walk-through: tick all four optional parts L1.3-L1.6, then Run layer 1."),
    ("h2", "E4 · Buttons and status"),
    ("items", [
        ("Run layer 1 · Global data", "The only button here that computes: makes the three mandatory parts and the "
         "ticked ones. Parts already made are kept, not redone. A progress bar and a log appear while it runs.", ""),
        ("Stop", "Appears during a run; stops it after the current part.", ""),
        ("Open report / Open folder", "Only show the results (report of the year / the _global/<year> folder).", ""),
        ("Status of <year>", "Table per part: status (done / skipped / failed / not run), when, short summary; "
         "then the figures FG1-FG6. 'Not built yet' before the first run.", ""),
        ("Next: 3 · Station check", "Only changes the page.", ""),
    ]),
    ("img", "e_global.png", "E · Global data with More options open."),
    ("h2", "E5 · What a good result looks like (real run: 2024, all six parts)"),
    ("items", [
        ("Run time", "8-15 min for a year (navigation tables about 4 min).", ""),
        ("L1.1", "Every kind of file 366/366 days; monthly DCB counted as days covered by 12/12 monthly files. "
         "'Found more than once' = packed and unpacked copies; each used once.", "1854 copies: harmless"),
        ("L1.2", "252 of about 608,000 broadcast records rejected (0.04 %); mostly pairs at hh:59:44 / hh:00:00 "
         "with health 63 (maintenance); two corrupted records 5,400 and 26,000 km off.", "screening works"),
        ("L1.3 + L1.4", "G01 never usable in 2024: the PRN moved from SVN63 to the test satellite SVN49 (always "
         "unhealthy) to the new GPS III SVN80. The 324 unhealthy satellite-days add up exactly.", ""),
        ("GLONASS channel check", "R02: broadcast channel -5 on DOY 318-319, IGS metadata -4. Layers 2 and 3 use "
         "the broadcast value of each day; the log names the slot and the days (line CHECK).", "check if you "
         "process those days"),
        ("L1.5", "Daily OSB minus monthly DCB: about -0.3 ns for every GPS block, +1.34 ns for GPS III - a real "
         "difference between CODE's two products for the newest satellites (same signal pair compared). No effect "
         "on VTEC: M3 / M4 estimate the satellite biases from the data.", ""),
        ("L1.6", "366 CODE maps at 450 km; global mean TEC 28-38 TECU in January-February (solar maximum).", ""),
    ]),

    # ------------------------------------------------------------------------------------------------ F
    ("break",),
    ("h1", "F · Step 3 · Station check (layer 2)", "CHECKED"),
    ("p", "The station's own observation files before any VTEC. Uses the station, data folder and days of the "
          "Project page and the orbits of Global data. Written to <results>/_station/<SITE>/<year>; the HTML report "
          "is station_<SITE>_<year>_report.html."),
    ("h2", "F1 · Page items"),
    ("items", [
        ("Internet line (bold, wifi sign)", "Only L2.8 may need the internet (Kp), see chapter 0.", ""),
        ("Information line", "Station, year, data folder, and whether the layer-1 orbits are ready.", "Build "
         "layer 1 first."),
        ("[locked] L2.1 Observation files and header", "File per day, hours covered, largest gap, events; receiver, "
         "antenna, position and their changes. FO1; L2_1_days, L2_1_header_changes.", "Mandatory"),
        ("[locked] L2.2 Tracking vs visibility", "Share of the visible time (elevation >= 10 deg) each satellite "
         "was tracked. FO2; L2_2_tracking.", "Mandatory"),
        ("[locked] L2.3 Signals", "Signals recorded and those used; satellites with L1 only. FO3.", "Mandatory"),
        ("[locked] L2.4 Navigation readiness", "Share of the tracked satellite-epochs that have a healthy orbit; "
         "which satellites, which days. FO4.", "Mandatory"),
        ("[locked] L2.9 Report", "station_<SITE>_<year>_report.html.", "Mandatory"),
        ("L2.5+6 Receiver characterisation and receiver DCB", "SNR and multipath vs elevation; slip-detector noise "
         "model (used by VTEC products: max(built-in reference, station) per C/N0 bin); 5-min noise; S1 / S2 steps; "
         "receiver DCB per day against the GIM; per-satellite offsets (GPS blocks, GLONASS channels). FO5-FO12.",
         "Needs L1.5, L1.6. Recommended."),
        ("L2.7 Keep the decoded days", "Saves the decoded observations (~3 MB per day) so VTEC products skip "
         "decoding.", "Recommended"),
        ("L2.8 Reference-day figures", "20 figures (F15 ... F27g) on one day: observables, geometry and pierce "
         "points, slips and arcs, calibration and the second-order term.", ""),
        ("Reference DOY", "0 = automatic: the complete day with the lowest daily Kp sum (GFZ).", "Leave 0"),
        ("More options: Every day found in the folder", "Checks every day of the year in the folder, not only the "
         "chosen days. Layer 2 is per station and year, so the whole year is useful; it takes longer (about 2 h "
         "for 366 days).", ""),
        ("Run layer 2 · Station check", "Computes; parts already made are reused. During long parts the log writes "
         "a line every 2 minutes: days done, minutes so far and left - still running.", ""),
        ("Stop / Open report / Open folder / Status", "As in layer 1.", ""),
    ]),
    ("h2", "F2 · What a good result looks like (real run: POTS 2024, 366 days)"),
    ("items", [
        ("L2.1", "One receiver all year (JAVAD TRE_3, antenna JAVRINGANT_G5T), one header version. Incomplete days: "
         "DOY 050 (11.9 h), 051 (14.2 h), 137 (23.4 h).", "DOY 50-51 are the first two days of the period"),
        ("L2.2", "Tracked share of the visible time: GPS 100 %, GLONASS 99.8 %.", ""),
        ("L2.3", "Used: GPS C1C / C1W / C2W, L1C / L2W; GLONASS C1C / C1P / C2P, L1C / L2P. L1 only: R06, R10, R23 "
         "(all year), R13 (from DOY 214).", "these get no dual-frequency TEC"),
        ("L2.4", "Orbit available for 97.4 % (GPS) and 100 % (GLONASS) of the tracked bins; the 2.6 % missing are "
         "almost all G01 (see E5) plus short maintenance periods.", ""),
        ("L2.5", "Above 30 deg: S1 48-50 dB-Hz, multipath 0.18-0.24 m. 5-min noise: phase 0.024 / 0.035 TECU, code "
         "3.1 / 3.6 TECU (GPS / GLONASS). MW noise: GPS 1.2 x, GLONASS 3.0 x the built-in reference, so the slip "
         "thresholds are raised (fewer false slips).", ""),
        ("L2.6", "Receiver DCB GPS +10.65 ns (day-to-day sd 0.30 ns) against the GIM +10.60 ns: difference "
         "0.05 +- 0.04 ns, every day. GLONASS +6.08 ns (sd 0.24). GLONASS offsets follow the channel: +0.395 ns "
         "per k (rms about the line 0.34 ns) - the receiver inter-frequency bias.", "excellent agreement"),
        ("L2.8", "DOY 077 (daily Kp sum 0.3). Calibrated VTEC - GIM +0.04 TECU (robust sd 1.83); no negative VTEC; "
         "second-order term <= 0.04 TECU.", ""),
    ]),
    ("note", "L2.6 fits the receiver DCB against the GIM, so its agreement with the GIM's own value is a check of "
             "consistency, not an independent proof; the independent check comes after layer 3 (M3 / M4 biases)."),

    # ------------------------------------------------------------------------------------------------ G
    ("break",),
    ("h1", "G · Step 4 · VTEC products (layer 3)", "DRAFT"),
    ("p", "Seven panels, 4.1 to 4.7, opened in order; each ends with Next, and Back / Change let you return."),
    ("items", [
        ("4.1 Analyses", "Mandatory block (the daily processing and the final product files) and Choose by goal. "
         "The detailed step list is kept under Advanced.", ""),
        ("4.2 Plots", "Figures of the chosen analyses.", ""),
        ("4.3 Models", "[locked] M0, M3 and the geometry mslm are always computed; M4 and E4 optional (some goals "
         "add them).", ""),
        ("4.4 Processing parameters", "Elevation mask, thresholds, etc.; the defaults are the tested ones.", ""),
        ("4.5 Data check", "Checks the chosen days have what is needed; an incomplete period needs a tick to go "
         "on.", ""),
        ("4.6 Output and recipe", "Figure formats (JPG default; PNG, PDF, SVG) and resolution (dpi).", ""),
        ("4.6 Recipe file (optional) + Save / Load", "Every choice of the project in one small JSON file. Not "
         "needed to run: each run writes its own recipe.json into its results folder. Save keeps a copy at any "
         "path you type; Load brings the same choices back (later, or on another computer).", "Optional"),
        ("4.7 Plan and run", "Shows the plan (every step that will run, in order) and the Run layer 3 button.", ""),
    ]),
    ("h2", "G0 · The layer-3 report"),
    ("p", "Every layer-3 run ends with <results folder>/products_<SITE>_<year>_report.html, like the reports of layers "
          "1 and 2: the steps of the run (status, time, short result), the key tables (product per day, level term, "
          "quality flags, comparison with the GIM, M4 status, ROTI per day, receiver DCB, shell height, 00 UT steps) "
          "with their mean over the period, every figure with its ID, title and data files, the files of each "
          "output folder and the log. It opens from the completion message, the Start page (Report) and Results."),
    ("h2", "G1 · Mandatory product files"),
    ("items", [
        ("FINAL/<SITE>_<year><doy>_vtec.csv.gz", "Per satellite and 30-s epoch: slant TEC, VTEC of every chosen "
         "model and geometry, elevation, pierce point.", ""),
        ("FINAL/<SITE>_<year><doy>_veq.csv", "Per 5-min epoch: VEq (station vertical TEC) of every chosen model, "
         "GIM, uncertainty.", ""),
        ("FINAL/README_<SITE>_<year>_VTEC.txt", "Every column explained.", ""),
        ("FINAL/<SITE>_<year>_daily_summary.csv", "One line per day: satellites, epochs, levels, flags.", ""),
        ("P3_01/batch_status, year_qc_flags", "What ran per day; quality flags of the period.", ""),
    ]),
    ("h2", "G2 · Goals (4.1, choose by goal)"),
    ("items", [
        ("Validation against the GIM", "Daily mean / RMS against CODE, satellite mean vs VEq, 10-day windows.",
         "adds M4"),
        ("Storm-resolving VTEC (E4, every 30 s)", "Epoch-wise VEq with gradients - needed for storms.",
         "adds M4, E4"),
        ("Single CSV files of the period", "VEq of every model with dates, VTEC per satellite, E4 every 30 s, 00 UT "
         "steps.", ""),
        ("Time-series plots", "VEq of every model with the GIM, VTEC per satellite, E4, ROTI over a time span.", ""),
        ("ROTI and irregularities", "Day x UT map, keogram, occurrence by magnetic local time.", ""),
        ("Diurnal double maxima", "Days with two VTEC maxima, timing per month and season.", ""),
        ("Arcs, slips and gaps per satellite", "Heat maps of cycle slips, kept arcs and gaps.", ""),
        ("Receiver bias through the period", "Receiver DCB from four routes and the neighbouring GIM stations.",
         "adds M4"),
        ("Effective shell height", "Which shell height fits the GIM best, per day.", "adds M4"),
    ]),

    # ------------------------------------------------------------------------------------------------ H, I
    ("break",),
    ("h1", "H · Step 5 · Storm analysis", "DRAFT"),
    ("items", [
        ("Storms of the period (chips)", "The storms found from Kp; click one to choose it.", ""),
        ("Run storm analysis", "Every model, E4 every 30 s, change against quiet days (dVTEC), ROTI, keograms, "
         "pierce-point maps around the storm. Incomplete quiet days are excluded.", ""),
        ("Model table", "Every model over the storm: peak, mean, difference and RMS to E4 and the GIM "
         "(model_comparison.csv).", ""),
    ]),
    ("h1", "I · Step 6 · Results", "DRAFT (Extract checked)"),
    ("items", [
        ("Reports and folders", "The HTML reports of each layer and the result folders.", ""),
        ("Figures", "Every figure with its title and meaning (thumbnails; click to open).", ""),
        ("Tables and CSV", "Every table and CSV file with the layer it belongs to and what it holds.", ""),
        ("Models", "The models and their columns in the product files.", ""),
        ("Glossary", "Every figure and part ID explained.", ""),
        ("Extract a period", "Choose a finished results folder and a span (start and end, UTC; the end is not "
         "included). Makes the time series FT1-FT4, single CSV files (VEq of every model with date columns, E4 every "
         "30 s, satellites wide / long) and, if ticked, copies of the daily product files - into <results "
         "folder>\\EXTRACTS\\<start>_<end>. Reads the finished product only: nothing is computed again, the "
         "results are not changed. Best used after a long run (a whole year): M4 then has its full 31-day window on "
         "every day. Where: the 'Extract a period' button at the top of every page, the same button on the Start page "
         "(VTEC products card) and in the layer-3 completion message, or Results > second tab. One year per extract. "
         "Analyses of the span (ticked by default): every per-day table of the "
         "results cut to the days of the span with their means (TABLES, span_means.csv), the product against the GIM "
         "epoch by epoch inside the span (gim_span_daily / gim_span_summary, figure EX1), the ROTI figures FR1-FR6 "
         "of the span. A new folder every time: the same span again gets _2, _3 ... - nothing is replaced.",
         "scissors icon"),
    ]),
    ("break",),
    ("h1", "K · While a layer runs", "CHECKED"),
    ("items", [
        ("Red pill in the header: 'Running: Layer n ...'", "Shown on every page while a layer runs.", ""),
        ("Red pulsing dot in the left column", "The step that is running.", ""),
        ("'Running - busy' next to Open (Start page)", "The same, on the step's card.", ""),
        ("Run buttons of the other layers", "Inactive while a layer runs (one run at a time); clicking says which "
         "layer is running.", ""),
        ("Next button of the running page", "Inactive, with the text 'Layer n is running - wait until it is "
         "complete'.", ""),
        ("Log line every 2 minutes (layers 1 and 2)", "Layer 2: days done, minutes so far and left. Layer 1: the "
         "part, its share of the layer, minutes so far - still running.", ""),
        ("Completion message (large)", "Green tick, 'Layer n ... COMPLETE', parts ok and minutes; buttons Open "
         "report, Next step, Close. Amber 'FINISHED WITH PROBLEMS' when a part failed or the run stopped.", ""),
        ("Project line under the title (pages 2-5)", "Station, year, DOY ranges and number of days of the "
         "project, e.g. 'POTS · 2024 · DOY 050-075 · 26 days'; also under 'Project' in the left column.", ""),
    ]),
    ("h2", "K1 · How long a run takes (one station, one whole year, first run)"),
    ("items", [
        ("Layer 1 · Global data", "8-15 min (measured: 522-912 s).", "once per year"),
        ("Layer 2 · Station check", "about 100 min with L2.5+6, L2.7, L2.8 (measured 5994 s: reading 366 files "
         "~54 min, decoding for the receiver model ~45 min). The log says every 2 min how far it is.",
         "once per station and year"),
        ("Layer 3 · VTEC products, all nine goals", "about 10-11 h (catalogue estimate): daily processing ~6 h "
         "(~1 min per day), M4 bias model ~2 h, shell height ~1.2 h, E4 ~40 min, export ~20 min, ROTI ~10 min, "
         "the rest minutes. The daily processing is kept per day in _cache and reused by every later run.",
         "run overnight"),
        ("Storm analysis / Extract a period", "minutes (read the finished product).", ""),
    ]),
    ("h2", "K2 · Sleep, standby, shutdown"),
    ("items", [
        ("Automatic sleep", "Prevented while a run is going (Windows): the computer stays awake; the screen may "
         "turn off.", "nothing to do"),
        ("Sleep / standby / hibernate chosen by you (or the lid)", "The run is frozen and continues by itself on "
         "wake; nothing is lost. Only a download that was in progress at that moment may fail: the log then says "
         "INTERNET INTERRUPTED.", "safe"),
        ("Shutdown, restart, update restart, app closed", "The run stops. Run the same layer again: what was "
         "finished is reused - layer 1 per part, layer 2 per day (L2.1, L2.5), layer 3 per day.", "run again"),
        ("A step stops with an error", "The log names the step and the error; the steps after it that need its "
         "output are skipped. Do not use Start clean afterwards: with 'Settings and computed results' it deletes the "
         "daily processing cache (_cache) and every day is processed again. Update the app if a fix is offered, then "
         "run the same layer again - processed days are reused.", "never Start clean"),
    ]),
    ("break",),
    ("h1", "L · Methods used in the analyses", "CHECKED"),
    ("h2", "L1 · ROT and ROTI"),
    ("p", "<b>Input:</b> the calibrated <b>slant</b> TEC of each satellite at every 30-s epoch (product column "
          "stec_M4_mslm), elevation >= 20 deg, within one continuous arc (no slip, no gap > 30 s). This slant TEC is "
          "the carrier-phase geometry-free combination L1 - L2 (in TECU), levelled to the code. In a difference "
          "between two epochs of the same arc every constant term cancels (receiver and satellite DCB, levelling "
          "offset, ambiguity), so ROT is in effect the time derivative of the carrier-phase TEC: millimetre "
          "precision (about 0.01 TECU). Code TEC (P1 - P2 or C1 - C2) is NOT used: its noise of about 3 TECU per "
          "epoch would hide the fluctuations. VTEC is not used either: slant TEC is the standard (Pi et al. 1997), "
          "and the mapping function would add its own slow changes."),
    ("p", "ROT_k = (STEC_k - STEC_(k-1)) / (t_k - t_(k-1))  [TECU/min], consecutive 30-s epochs of one arc."),
    ("p", "ROTI = √( ⟨ROT²⟩ − ⟨ROT⟩² ), i.e. the standard deviation of ROT in 5-min windows per "
          "satellite, with at least 6 values. Single-epoch steps (an undetected slip or an outlier: one ROT larger "
          "than 2 TECU/min and 4 times both neighbours, or a +/- spike pair) are removed; the raw value is also "
          "kept (roti_raw)."),
    ("p", "<b>Why it matters:</b> ROT and ROTI measure how fast and how irregularly TEC changes along the ray - "
          "small-scale irregularities (plasma bubbles, polar patches, auroral precipitation, storm-time gradients). "
          "These cause phase scintillation and cycle slips, degrade GNSS positioning (RTK / PPP) and are a standard "
          "space-weather index. ROTI > 0.5 TECU/min is the usual literature threshold; the app can also use the "
          "station's own threshold (95th percentile on the 5 quietest complete days)."),
    ("h2", "L1b · Arcs, windows and time axes"),
    ("items", [
        ("Arcs", "An arc = one satellite tracked continuously without a slip or a gap. ROT is taken only between two "
         "consecutive 30-s epochs of the same arc; the first epoch of an arc has no ROT, and the jump of the TEC level "
         "between two arcs is never a ROT. Arcs are cut at cycle slips (Melbourne-Wubbena and geometry-free tests) "
         "and at gaps; elevation >= 20 deg.", "no ROT across a slip"),
        ("Formula", "ROT(k) = (STEC_k - STEC_k-1) / dt [TECU/min], dt = 0.5 min; ROTI = sqrt( (1/N) sum (ROT_j - "
         "mean ROT)^2 ) over the N ROT values of the window - the population standard deviation (1/N), exactly Pi et al. "
         "(1997) and Nguyen et al. (2022, Remote Sens. 14, 10, Eqs. 1-4). Their L_GF phase difference and our "
         "difference of levelled phase STEC are the same number: the levelling offset is constant along the arc. "
         "(Up to v0.21.0 dev the app divided by N-1, 5 % higher; corrected.)", "same as the literature"),
        ("Windows", "ROTI per satellite over 5 min (classical, Pi et al. 1997: 10 ROT values at 30 s, >= 6 needed). "
         "Options: 2.5 min (>= 3 values; faster structures, noisier) or 10 min (>= 12; smoother). 1-min ROTI is not "
         "offered for 30-s data: 2 values give no standard deviation. A window may hold ROT values of two arcs of "
         "the same satellite; each value is still within one arc.", "default 5 min"),
        ("Block or sliding", "Block: fixed windows 00:00-00:05, 00:05-00:10 ... (independent values, the standard). "
         "Sliding: one ROTI every 30 s from the window ending there (smooth time series, values not independent - "
         "do not count them as independent samples in statistics).", "default block"),
        ("ROT itself", "Saved for every satellite and 30-s epoch (rot_30s_<year><doy>.csv.gz, with arc, step flag, "
         "elevation, pierce point, UT, solar local time slt, magnetic latitude, MLT). FR6 shows |ROT| p90 by day "
         "and UT. ROT keeps the sign (TEC increasing or decreasing): fronts and gradients; ROTI keeps the strength "
         "of the fluctuations.", "both kept"),
        ("UT", "Universal time: the same clock for every station - for the timing of a storm (onset, main phase), "
         "comparison between stations and with Kp / SYM-H / IMF.", "FR1, FR2, FR6"),
        ("One ROTI, three time axes", "ROTI is computed once, in GPS time converted to UT (minus 18 leap s). Local "
         "time does not change any ROTI value; it only moves the value along the horizontal axis. Each value is "
         "labelled by the start of its window (block) - a value at 20:00 covers 20:00-20:05.", "no recomputation"),
        ("Solar local time (slt)", "UT + longitude of the pierce point / 15: where the ionosphere is relative to the "
         "Sun - for climatology (day / night, sunrise / sunset, seasons), e.g. post-sunset plasma bubbles at low "
         "latitudes. Mean solar time, not clock time (no time zone, no summer time). For POTS (13.07 deg E) the pierce "
         "points lie at about 3-23 deg E, so slt = UT + 0.2 to 1.6 h: FR5 looks like FR1 shifted by about one hour. "
         "The difference matters for stations far from Greenwich (e.g. Vietnam, UT + 7 h, where the paper's '20-24 LT' "
         "is 13-17 UT).", "FR5"),
        ("Magnetic local time (MLT) and magnetic latitude", "Position relative to the Earth's magnetic field and the "
         "Sun - for high and auroral-boundary latitudes (auroral oval, cusp, polar patches, storm-time "
         "equatorward expansion), where the structures follow the magnetic frame. For a mid-latitude station such "
         "as POTS (about 50 deg magnetic) storm-time irregularities are best ordered by MLT and magnetic latitude.",
         "FR3"),
    ]),
    ("h2", "L2 · S4 (amplitude scintillation)"),
    ("p", "S4 = √( (⟨I²⟩ − ⟨I⟩²) / ⟨I⟩² ), with I the signal intensity, normally over 60 s "
          "of 50 Hz samples from a scintillation receiver. It measures fast fluctuations of the signal power, mostly "
          "from irregularities of a few hundred metres (Fresnel scale), common at low latitudes. <b>It cannot be "
          "computed from 30-s RINEX files</b>: one C/N0 value every 30 s is far too slow. With 1-Hz C/N0 a rough "
          "proxy exists (not in the app). ROTI is the substitute from ordinary geodetic data, sensitive to larger "
          "scales (kilometres) - related, but not the same quantity."),
    ("h1", "M · Rules decided and known limits", ""),
    ("items", [
        ("GLONASS frequency channel", "Layers 2 and 3 use the channel broadcast in the navigation message of each "
         "day (what the satellite announced). When it differs from the IGS metadata, the layer-1 log writes a CHECK "
         "line with the slot, the days and both values (2024: R02, broadcast -5 on DOY 318, metadata -4). Before "
         "processing such days, look at that satellite's offset in L2.6.", "flagged, not changed"),
        ("CODE daily OSB vs monthly DCB", "For GPS III the two CODE products differ by about 1.6 ns (+1.34 ns against "
         "about -0.3 ns for the other blocks; same signal pair compared). No effect on VTEC: M3 / M4 estimate the "
         "satellite biases from the data. It matters only for the comparison of L2.6 with CODE.", "documented"),
        ("Periods across a year end", "Run per year (one results folder per year); the M4 31-day window does not "
         "cross the year end; figures and single CSV files are split per year.", "limit"),
        ("Satellite systems", "GPS and GLONASS. Galileo and BeiDou files are found but not used yet (next block of "
         "work).", "limit"),
        ("Other GIM centres", "Only CODE is compared (the validation figure can show other centres when their IONEX "
         "files are in the data folder).", "limit"),
        ("S4", "Not from 30-s RINEX (chapter L2).", "limit"),
    ]),
    ("h1", "J · Versions of the interface", ""),
    ("items", [
        ("0.20.0", "Continue / Start clean, lock signs, named Run buttons, choose by goal, Results browser.", ""),
        ("0.20.1", "New project leaves no trace; storms only once a year is chosen; Start page button.", ""),
        ("0.20.2", "Check and continue to 1.2; Global data follows the Project year and folder.", ""),
        ("0.20.3", "Global data options and Run button explained on the page.", ""),
        ("0.20.4", "Internet line on every page; INTERRUPTED message when a download fails; 'still running' log "
         "lines in layer 2; no trace of the former station (COTE) in reports, logs or figures; monthly DCB counted "
         "in months; R02 channel episode named in the log.", ""),
        ("0.20.5", "Running signs (header, left column, Start page), other runs and Next inactive while a layer "
         "runs, large completion message, project period under each title, computer kept awake during runs, "
         "recipe box explained, L1.1 duplicates explained (L1_1_duplicates).", ""),
        ("0.20.6", "Left column: numbers on every step (green + tick when done), sub-items numbered 4.1-4.7; "
         "'VTEC products' counted done only when the final product exists.", ""),
        ("0.20.7", "Extract a period (Results tab and scissors icon): figures and CSV files of any span of a "
         "finished run, nothing recomputed; running times per layer in the note.", ""),
        ("0.21.0", "Layer-3 report; data source on every figure (_data.txt); ROT saved every 30 s, ROTI window "
         "2.5 / 5 / 10 min, block or sliding, local time, FR5 / FR6; Extract: analyses of the span and no overwrite; "
         "plain RINEX 2 (.o) read; station code instead of COTE in the cells' texts; layer-1 still-running lines. Fixed: quality flags (P3_01 Cell 3) stopped on a full year of a RINEX 3 station (it looked for COTE-style file names and used COTE's GLONASS episode list); ROTI with 1/N. Processed days of v0.20.7 are reused (fingerprint code unchanged).",
         ""),
        ("0.21.1", "Fixes of the full-year POTS run: validation figures and daily optimal height run; seasons by "
         "hemisphere; notes of the original study marked (not renamed); new figures ticked; many-day legends as a "
         "colour bar; effective height on sample days; a run keeps the figures of other steps; Extract a period "
         "on the header, Start page and completion message.", ""),
        ("0.21.2", "ROTI of a full year in a third of the memory; after a stopped run the ROTI days already done are "
         "reused; clear message when the computer runs out of memory; station change drops the previous station's "
         "observation folder; no 'Next' after a layer with problems.", ""),
    ]),
]


def build(out: Path = OUT) -> Path:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    fd = Path("/usr/share/fonts/truetype/dejavu")
    pdfmetrics.registerFont(TTFont("DV", str(fd / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DVB", str(fd / "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFont(TTFont("DVI", str(fd / "DejaVuSans-Oblique.ttf")))
    pdfmetrics.registerFontFamily("DV", normal="DV", bold="DVB", italic="DVI", boldItalic="DVB")
    navy, blue, grey = colors.HexColor("#14365d"), colors.HexColor("#1f5a8f"), colors.HexColor("#5b6572")
    st = {
        "title": ParagraphStyle("t", fontName="DVB", fontSize=24, leading=29, textColor=navy),
        "sub": ParagraphStyle("s", fontName="DV", fontSize=12, leading=16, textColor=grey),
        "h1": ParagraphStyle("h1", fontName="DVB", fontSize=15, leading=19, textColor=navy, spaceBefore=6,
                             spaceAfter=4),
        "h2": ParagraphStyle("h2", fontName="DVB", fontSize=11.5, leading=15, textColor=blue, spaceBefore=8,
                             spaceAfter=3),
        "p": ParagraphStyle("p", fontName="DV", fontSize=10.5, leading=14.5, spaceAfter=5, alignment=TA_LEFT),
        "cell": ParagraphStyle("c", fontName="DV", fontSize=9.3, leading=12.2),
        "cellb": ParagraphStyle("cb", fontName="DVB", fontSize=9.3, leading=12.2),
        "cap": ParagraphStyle("cap", fontName="DVI", fontSize=8.8, leading=11, textColor=grey, spaceAfter=6),
        "note": ParagraphStyle("n", fontName="DV", fontSize=10, leading=13.5, backColor=colors.HexColor("#eef5ec"),
                               borderColor=colors.HexColor("#9cc59a"), borderWidth=0.6, borderPadding=6,
                               spaceBefore=6, spaceAfter=10),
    }

    def esc(t: str) -> str:
        t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        t = t.replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")             # bold is allowed
        return t.replace("[locked]", '<font color="#b8860b"><b>[locked]</b></font>')

    W = A4[0] - 36 * mm
    story = [Spacer(1, 40 * mm), Paragraph("VTEC Studio", st["title"]), Spacer(1, 4),
             Paragraph("Reference note: every screen, box, icon and button, in the order you meet them", st["sub"]),
             Spacer(1, 10), Paragraph(f"App version {VERSION}  ·  {esc(EDITION)}", st["sub"]), Spacer(1, 18),
             Paragraph("Chapters: 0 How to read · A Opening the app · B Window frame · C Start page · D Step 1 Project "
                       "· E Step 2 Global data · F Step 3 Station check · G Step 4 VTEC products · H Step 5 Storm "
                       "analysis · I Step 6 Results · K Running · L Methods · M Rules and limits · J Versions", st["p"]),
             PageBreak()]
    for e in CONTENT:
        kind = e[0]
        if kind == "break":
            story.append(PageBreak())
        elif kind == "h1":
            badge = ""
            if e[2]:
                col = "#2e7d32" if e[2].startswith("CHECKED") else "#b26a00"
                badge = f'   <font size="9" color="{col}">[{e[2]}]</font>'
            story.append(Paragraph(esc(e[1]) + badge, st["h1"]))
        elif kind == "h2":
            story.append(Paragraph(esc(e[1]), st["h2"]))
        elif kind == "p":
            story.append(Paragraph(esc(e[1]), st["p"]))
        elif kind == "note":
            story.append(Paragraph("<b>Note.</b> " + esc(e[1]), st["note"]))
        elif kind == "items":
            rows = [[Paragraph("Item on the screen", st["cellb"]), Paragraph("What it is / what it does", st["cellb"]),
                     Paragraph("Remark", st["cellb"])]]
            rows += [[Paragraph(esc(a), st["cellb"]), Paragraph(esc(b), st["cell"]), Paragraph(esc(c), st["cell"])]
                     for a, b, c in e[1]]
            t = Table(rows, colWidths=[0.30 * W, 0.50 * W, 0.20 * W], repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde8f3")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f6f8fb")]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c4ccd6")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
            story += [t, Spacer(1, 6)]
        elif kind == "img":
            f = IMG / e[1]
            if f.exists():
                from PIL import Image as PImage
                w, h = PImage.open(f).size
                iw = W
                story.append(KeepTogether([Image(str(f), width=iw, height=iw * h / w),
                                           Paragraph(esc(e[2]), st["cap"])]))

    def deco(c, d):
        c.saveState()
        c.setFont("DV", 8)
        c.setFillColor(grey)
        c.drawString(18 * mm, 10 * mm, f"VTEC Studio {VERSION} · Reference note")
        c.drawRightString(A4[0] - 18 * mm, 10 * mm, f"page {d.page}")
        c.restoreState()

    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=18 * mm, title="VTEC Studio - Reference note", author="VTEC Studio")
    doc.build(story, onFirstPage=deco, onLaterPages=deco)
    return out


if __name__ == "__main__":
    print(build())
