# VTEC Studio - Operating guide (requirements, launching, data, known problems)

**Version of this guide: v0.22.6 (12 December 2026).** It is updated with every release: the "Known problems" table
gets a row for every problem found in a test, and section 10 lists what changed.

This guide answers: what the computer needs, how to install and launch, how to prepare the data folder, in which order
to run the steps, what went wrong in the past and how to avoid it, and how to read the result. The library details
are in [ENVIRONMENT.md](ENVIRONMENT.md); everything the program must do is in [REQUIREMENTS.md](REQUIREMENTS.md).

---

## 1. The computer

| Item | Needed | Tested |
|---|---|---|
| Operating system | Windows 10 or 11 (64-bit). Linux works for the code and tests; the desktop icon is Windows only. | Windows (user), Linux (tests) |
| Python | 3.13 (3.12 should work, not tested) | 3.13.9 |
| Memory (RAM) | 8 GB minimum; 16 GB recommended for a full year (ROTI, single CSV files) | - |
| Disk | Results of one station-year: several GB (TRO1 2024: the long satellite file alone is 916 MB, E4 30-s file 113 MB, plus the daily cache). Keep 10 GB free per station-year. | - |
| Internet | Only for: IGS satellite metadata (2 · Global data), the place name of a station position (OpenStreetMap), the Kp index and the International Quiet Days of the storm analysis (GFZ). Without internet these parts are skipped or use what is already saved; the computations work offline. | - |
| Screen | 1600 x 900 or larger (the wizard pages are wide) | - |

## 2. Python and libraries

Essential: numpy, pandas, matplotlib, scipy, pyyaml, nicegui, pytecgg, polars, hatanaka, pymap3d, astropy, pillow.
Recommended: pyarrow (decoded days are cached: much faster reruns), numba (faster GLONASS orbits), ppigrf.
Optional: pywebview (own window instead of the browser), pywin32 (desktop icon).

Tested versions (user's computer, 9 Dec 2026): Python 3.13.9, numpy 2.4.2, pandas 3.1.2, matplotlib 3.10.7,
scipy 1.16.3, astropy 7.1.1, nicegui 4.0.0, pytecgg 1.5.0, polars 2.1.0, numba 0.68.1. pandas 2.3.3 gives identical
results. Full table, and what happens without each library: [ENVIRONMENT.md](ENVIRONMENT.md).

**Check what your computer has:** Help > Environment in the program, or the `versions:` line at the top of every
`station_log.txt` and `run_log.txt`.

Rules:
- **Best:** give VTEC Studio its own environment so that no other program changes its libraries:
  `conda create -n vtec python=3.13`, `conda activate vtec`, `pip install -r requirements.txt`.
- **Never install or update libraries while VTEC Studio is running** (6 Dec 2026: pandas 2 -> 3 during a run gave
  `cannot import name 'Pandas4Warning'`). Close the program, install, start again.
- Without `hatanaka`, compressed RINEX (`.crx`, `.YYd`) cannot be read: those days count as missing.
- An old `bottleneck` (< 1.5 with pandas 3) only prints a warning; results are not affected.

## 3. Install, update, launch

Install (once): download the ZIP from GitHub (Code > Download ZIP) or `git clone` the repository into a folder, e.g. `D:\VTEC_Studio`,
then install the libraries (section 2).

Update to a new version: `git pull` in the program folder (or replace the folder with the new download), then
**close and start the program again**. The version is shown at the top right of the window (e.g. `v0.21.12`) and in
every log. Results already computed are kept; the program recomputes only what the new version changes and says why
in 4.7 Plan and run.

Launch - any of:
```bat
cd /d D:\VTEC_Studio
python -m vtecstudio              :: desktop window (pywebview) or the browser
python -m vtecstudio --browser    :: always in the web browser
```
- Double-click `VTEC_Studio.pyw` (no console window), or
- the desktop icon: create it once with the phone icon at the top right ("Create the VTEC Studio icon on the
  desktop") or `python make_desktop_shortcut.py`.

Keep only **one** VTEC Studio window open at a time.

## 4. Preparing the data folder (the most frequent source of problems)

One **data folder per station** (e.g. `...\group_D_161_E\TR01`, `...\POTS_2024`). The program **only reads** it, never
writes or deletes in it ("Start clean" included). Standard layout (each folder can be changed in 1 Project > Folders):

| Data | Folder (default) | File names recognised | Per |
|---|---|---|---|
| Observations | `<data>\observation` | RINEX 2: `sssdddf.yyo`, `.yyd` (Hatanaka), also `.gz` / `.Z`; RINEX 3/4: `SSSS00CCC_S_yyyyddd0000_01D_30S_MO.rnx` / `.crx` (+ `.gz`) | day |
| GPS navigation | `<data>\navigation_brdc_gps` | `brdcddd0.yyn`, `*_yyyyddd0000_01D_MN.*` / `_GN.*` | day |
| GLONASS navigation | `<data>\navigation_glonass` | `brdcddd0.yyg`, `*_MN.*` / `_RN.*` | day |
| CODE GIM | `<data>\GIM_<year>` | `COD0OPSFIN_yyyyddd0000_01D_01H_GIM.INX(.gz)`, old `codgddd0.yyi(.Z)` | day |
| DCB (CODE) | `<data>\DCB` | `P1P2yymm.DCB`, `P1P2yymm_ALL.DCB`, `P1C1yymm.DCB` | month |

**Mixed formats for the same data type are fine** (e.g. some days `.o`, other days `.crx`): the program looks for
the file of each day separately and takes whatever format exists. Conditions:
1. All observation files of the station are in **the same folder** (one folder is searched per data type; days whose
   file is in another folder count as missing).
2. If a day has **two copies** (e.g. `.o` and `.crx`), 3 · Station check compares them and uses the one with the most
   content; it notes "copies differ in size" in its report. Before 3 has run, the RINEX 2 name is taken first.
3. **Only files of this station** in the folder: the second pattern (`*ddd0.yyo`) accepts any station name, so a
   file of another station for the same day could be taken.
4. `hatanaka` must be installed for `.crx` / `.yyd`.
5. RINEX 2 and RINEX 3 name the signals differently (`P2` vs `C2W`, GLONASS `P1` vs `C1C/C1P`). The program reads
   both; check in 3 · Station check (signals per day) that the same signal pair is used on all days, because a
   change of code pair from one day to the next changes the receiver bias of those days.

Missing days are allowed: 4.5 Data check lists them per data type and what they change; tick "Continue with the days
that have data". **No model fills a missing day** (nothing is interpolated); figures over the period show a gap.

## 5. Order of work (the left column)

| Step | What it needs | Typical time (one year, TRO1/POTS 2024) |
|---|---|---|
| 1 Project | station code (or globe), year(s) and days, data folder, results folder | - |
| 2 Global data | navigation, GIM, DCB of the year (download or your folder) | minutes (once per year, shared by all stations) |
| 3 Station check | observation files | tens of minutes |
| 4 VTEC products (4.1-4.7) | 2 and 3 done | first full year ~4-5 h (TRO1 285 min), rerun with reuse ~50 min |
| 5 Storm analysis | 4 done for the storm days and quiet days | minutes |
| 6 Results | anything finished; Extract a period | - |

Inside 4: 4.1 Analyses (steps to run), 4.2 Plots, 4.3 Models, 4.4 Processing parameters, 4.5 Data check (wait for
"please wait" to end), 4.6 Output and recipe, 4.7 Plan and run (shows reuse / compute / recompute and why).

Good practice:
- Read 4.7 before Run. **Do not tick "Recompute everything"** unless you want hours of recomputation: the program
  already recomputes exactly what changed.
- One results folder for all stations is fine: each station-period gets its own folder `<SITE>_<year>_DOY...`.
- A new year for the same station: choose the year in 1 Project - no Start clean needed.
- To test the program from zero **without losing results**: choose a **new, empty results folder** in 1 Project.
- After each run: read the summary box (problems, errors, skipped, confidence score) and press **Log** for the
  details; send the `run_log.txt` when something looks wrong.

## 6. The start page and the icons

The app opens on the **start page** (v0.22.1; it replaced the start window). Three cards:
- **1 New station** - another station, year or period. Your results folder and choices stay; nothing is deleted
  (the project open before stays in 2 Continue).
- **2 Continue** - the list of the projects found in the results folder opens on the page (station, days, which
  steps are done, last-run score, storms; **Back** returns to the cards); one click opens a project with its own
  settings and shows its first step not done.
- **3 Start clean** - opens the Start clean dialog (below).
Below the cards: the project open now ("Go on" opens its next step) and its six steps. Nothing is locked: the steps
in the left column can be opened at any time, and the start page is reached again from the left column, the top bar
("Start page") or the logo. While a run is going on the three cards and Start clean are locked ("Go to the running
step" opens it).

Top bar, left to right: logo (start page), **Start page**, running sign (spinner while a step runs), **desktop
icon** (creates the shortcut), **Start clean** (broom, red tooltip), version number. **Extract a period** is a tab of
6 · Results (also on the start-page cards of a finished run and in the done banner).

Start clean dialog - your data folder is never touched:
- **Settings only**: station, period, folders and every choice back to empty. Computed results stay and are reused
  if you choose the same station and period again.
- **Settings and computed results**: also deletes, for the station currently open, the folders you tick:
  `_global` (2 · Global data of every year - shared by all stations!), `_station\<SITE>` (3), the results
  folders `<SITE>_<year>_...` (4) and the daily cache `_cache\<SITE>_*`. The list and sizes are shown; tick
  "I understand" to delete. A settings report is saved first (if ticked).

## 7. Known problems and how to avoid them

| # | Symptom | Cause | Fixed in | What you do |
|---|---|---|---|---|
| 1 | Program does not start, `ImportError` | a library missing or changed while the program ran | v0.21.7 (check at start) | install the essential libraries; restart after any install |
| 2 | `assignment destination is read-only` (DDM, P3_03_C6) | pandas 3 copy-on-write | v0.21.6 | update the program |
| 3 | numpy errors `in1d` / `trapz` | numpy 2.4 removed them (astropy < 8 uses them) | v0.21.1 | update the program |
| 4 | Hundreds of physically impossible days (TRO1: 352) | receiver stream files write `0.000` when L2 is not tracked | v0.21.10 | update; old impossible days are recomputed automatically |
| 5 | Run stops after 10 impossible days in a row | protection against hours of wrong results | v0.21.9 | read the log: usually data (format, signals) or wrong station position |
| 6 | Results of another station's position or GIM folder (TRO1: COTE frame, POTS GIM) | Project page changed while a run was going | v0.21.11 (frozen settings per run) | you may change the page during a run; the run keeps its own copy |
| 7 | E4 nonsense (E4 - VEq RMS ~9 TECU, d2 -125 TECU), 86 % double maxima | cached E4 files made with a wrong position were reused | v0.21.12 (caches rebuilt when the program's settings change; E4 checked in the score) | first run on v0.21.12 rebuilds E4 once |
| 8 | "COTE" in file names or README of another station | heritage of the original study | v0.21.11-0.21.12 | update; notes marked `[note of the original study]` are kept on purpose |
| 9 | Missing day inside the quiet window of F14a | automatic window not checked for missing days | v0.21.11 | update |
| 10 | "N ticked, M saved" differ | figures made but not in the figure list | v0.21.12 | update |
| 11 | ROTI step out of memory | full year at once | v0.21.2 | update; 16 GB RAM recommended |
| 12 | Station position "nan" / not found | no station position in the observation header or profile | v0.21.11 (reported as PROBLEM, score <= 64) | check the RINEX header (APPROX POSITION XYZ) |
| 13 | Compressed files counted as missing | `hatanaka` not installed | - | `pip install hatanaka` (when allowed) |
| 14 | A day taken from the wrong station | another station's files in the same observation folder | - | one station per data folder |
| 16 | P3_05_E (offset by elevation) or another new step did not run; log says "not made ... F05" | a new step is not ticked in existing projects | - | tick it in 4.1 Analyses |
| 17 | Every day fails with `DLL load failed while importing ncompress_core: An Application Control policy has blocked this file` (ONSA 2024: L2.5 on 366 days, L2.8; score 50 with "Errors: none") | Windows Application Control / Smart App Control blocks a compiled file of the `hatanaka` library (it unpacks `.crx`) - the computer, not the data | v0.21.14: built-in decoder (same output, byte by byte) takes over; the `versions:` line of the log says so; same error on 3 days in a row stops the part with one clear message; the summary lists it as an error | update; if you want the library itself back, ask IT to allow `ncompress` (Python site-packages) |
| 18 | "Station is not an IGS station" for a code you know | letter O typed for the digit 0 (KIRO vs KIR0), or a station outside the IGS network | v0.21.14: "Did you mean KIR0?"; the NGL list (~20 000 stations) is searched too (downloaded once) | check the code; choosing the data folder always works (position from the RINEX header) |
| 15 | Long silence before a step | 4.5 check of a full year, single CSV files (P3_03_S ~20 min), ROTI figures | - | wait; the running sign and the log show progress |
| 19 | P3_05 tables: empty `H_cross_mean_km` / `refit_H_cross_mean_km` on some sample days (TRO1 8 of 12, ONSA 4 of 12) | mean(VEq - GIM) keeps one sign over the whole height grid (350-900 km in Cell 1, 300-1200 km in Cell 2), e.g. TRO1 June with an optimum near 340 km - not a failure | v0.21.18: column `H_cross_note` says "below 350 km" / "above 900 km" / "none"; the log explains it; the number stays empty (no invented height) | read the note; the RMS minimum is still defined |
| 20 | `DtypeWarning: Columns (6) have mixed types` in P3_03_C6 | the cached DDM curves have a text column (QC flag) empty on most days | v0.21.18: read as text | - |
| 21 | A second storm analysis of the same date replaced the first | one folder per date | v0.21.18: other settings -> `<date>_2`, `_3`, ...; the same settings reuse their folder; a folder of an older version is never overwritten | - |
| 22 | "Prepare these days" changed the project period without asking | - | v0.21.18: a dialog shows the period now and after, and changes it only on "Change the period" | - |
| 23 | Empty band between the "Data:" line and the title of figures (ST1) | the data line was put at the top of the page, above the figure margin | v0.21.18: just above the title | - |
| 24 | Station check counted 0.000 fields (stream files: L2 not tracked) as recorded, unlike the processing | presence scan looked only for a non-blank field | v0.21.18: 0.000 = missing in the scan (plain and compressed RINEX); stored days of 3 · Station check are scanned again once | - |
| 25 | "INTERNET INTERRUPTED" for Kp (GFZ) and the IGS metadata although the internet works (browser fine); log shows `SSL: CERTIFICATE_VERIFY_FAILED` | a fresh Windows (python.org Python) has not yet fetched the root certificates of these servers | v0.22.2: downloads check the certificate with the Windows store (`truststore`) and then the `certifi` bundle (verification is never switched off); a failure says **CERTIFICATE PROBLEM** with the fix | `pip install truststore certifi` and restart; if it still fails: `setx SSL_CERT_FILE "<venv>\Lib\site-packages\certifi\cacert.pem"`, open a new window, start again |
| 26 | Unsure whether 2 · Global data must run again for a new station of the same year | Global data depends only on the year | v0.22.2: the page (and the start page) says "Already made for <year> - no need to run it again for <SITE>", with Option 1 Use it (Next: 3 · Station check) and Option 2 Run again; Run asks the same | use Option 1; Option 2 only if the global files changed (a run from another folder replaces the inventory, L1.5 and L1.6 of the year for every station - the page warns) |
| 27 | 4 · VTEC products: `MemoryError: Unable to allocate 10 MiB`, `ParserError ... out of memory`, then the step stops with code 3221225477 (ONS1 2024: M4 at DOY 47-98) | the computer has no free RAM left (other programs open, or a PC with little RAM) | v0.22.3: the log names it OUT OF MEMORY with the RAM of the computer; M4 (P3_02_C2), the GIM comparison (P3_02_C1) and the export (P3_03_C1) restart by themselves in a fresh process (up to 3 times) and keep the days already finished; a run after a stop continues instead of redoing every day | close other programs and press Run again: finished days are kept. Watch the bold RAM estimate next to Run (red = not enough free RAM) |
| 28 | The summary said "366 of 366 days processed - problems: none" (score 84) but the product existed for 70 days; every storm then said "missing" | the score counted the daily processing, not the final product days | v0.22.3: the score counts the days with a FINAL product, lists the missing DOY ranges with the cause (e.g. M4 stopped, out of memory), names the steps that ran on fewer days, caps the score (45 if more than 10 % are missing); the storm page says WHY a window day is missing and what to do | run 4 · VTEC products again for the period |
| 29 | A day misses minutes or hours inside it | receiver / file gaps | v0.22.3: 3 · Station check lists every gap with UT (`L2_1_gaps_<year>.csv`, station_log); 4 · VTEC products lists the product days with hours not supported by data (box part 4, `FINAL/days_with_gaps_inside.csv`); the storm figures and model_comparison.csv leave the smooth models empty there, and a quiet day must have 90 % of its epochs supported by data | nothing to do; read the lists. Days read before v0.22.3 show the gaps at the start / end of the day and the largest gap inside (tick 'Scan every day again' for exact times) |
| 30 | Not sure whether a step must run again | - | v0.22.3: every page (Global data, Station check, VTEC products 4.7, Storm) shows before Run what is already there: green 'Already done - score … - nothing new to compute' (Option 1 use it / Option 2 run again; Run asks the same), amber 'run advised' with the reason (missing days, errors, low score, settings changed). Next to every Run button: **time ≈ … · RAM ≈ … (this computer: … GB, … GB free)**, measured on this computer after its first run (`History_settings/step_stats.json`) | use the green option when offered |
| 31 | One day has M4 / E4 values of +-1000 TECU; the summary said "E4 implausible, |E4 - VEq| 1184 TECU" and "capped at 20" (WTZZ 2024 DOY 109) | one corrupt observation arc (R19: M3 bias -176,768 TECU) passed the daily processing; M3 hid it in its free daily bias, M4 (bias held near its 31-day reference) could not, so the whole day's M4 / E4 broke | v0.22.4: before M4, clear corrupt arcs are found (level beyond +-1500 TECU, or a satellite bias off its 31-day median by > 50 TECU and > 10 robust sd) and removed from M4 / E4 of that day only (M3 unchanged), listed in the log and `P3_02/m4/corrupt_arcs_<year>.csv`; borderline cases (10-50 TECU) are reported only; a day-health table (`FINAL/day_health.csv`) judges M0 / M3 / M4 / E4 per day with fixed limits; days not usable are named in the summary ("M4 not usable on DOY … - use M3"), left out of the storm analysis, and the cap says its real reason | nothing to do; to keep every arc, untick 'Remove corrupt arcs before M4' in the options of step P3_02_C2 (the day is then only marked) |
| 32 | The year figure F19b (satellite-mean VTEC vs VEq) shows only some months, although the product has every day (ONS1 2024: Jan-Mar, 70 of 366 days) | P3_03 Cells 4, 5 and 6 keep their own year tables (caches). They were rebuilt only when the cell's options changed. A run whose M4 stopped early (out of memory) left a 70-day table; the next run completed M4 and the export for 366 days but reused the short table | v0.22.5: the record of each cache also holds a signature of the per-day files it is made from (FINAL, and HIGHRATE for Cell 6); any change rebuilds the cache (log: "the files its caches are made from changed"). The summary also compares the year table of Cell 4 with the product days and reports a short table (score at most 74) | nothing to do: run 4 · VTEC products again once with v0.22.5; only Cells 4-6 are rebuilt (a few minutes) |

## 8. Reading the result

Summary box after each run (also at the end of the log and the top of the HTML report):
1 Problems (results that look wrong), 2 Errors (parts that stopped), 3 Skipped (not run because a part before
failed), and a **confidence score** 0-100 = completion 25 + physical plausibility 35 + agreement with the GIM 25 +
flagged days 15. Caps: an error -> at most 84; a problem reported by a step -> at most 64; implausible E4 -> at most
74; more than 10 % impossible days -> at most 20. HIGH (>= 85) = results can be used.

## 9. Checklist before a run

- [ ] Program version is the latest (top right), and the program was restarted after updating.
- [ ] No library installed or updated since the program was started.
- [ ] Data folder: one station, standard sub-folders, all observation files in one folder.
- [ ] 2 · Global data done for the year (or the GIM / navigation folders filled).
- [ ] 3 · Station check done; its report read (missing days, copies, signals, receiver bias).
- [ ] 4.5 Data check finished ("please wait" gone); missing days accepted knowingly.
- [ ] 4.7 plan read; "Recompute everything" NOT ticked unless intended.
- [ ] Enough disk space (10 GB per station-year) and the computer will not sleep (the program keeps it awake while
      running).

## 10. Changes of this guide

- v0.21.12 (9 Dec 2026): first version - requirements, launch, data folder (mixed formats), order of work, start
  window and icons, known problems 1-15, score, checklist.
- v0.21.13 (9 Dec 2026): TRO1 rerun confirmed the E4 fix (E4 - VEq 0.49 TECU, DDM E4 25 %); problem 16; mixed formats confirmed fine when all observation files are in one folder.
- v0.21.14 (9 Dec 2026): problems 17 (Windows blocks the hatanaka library) and 18 (O/0 in station codes, NGL list).
- v0.22.6 (12 Dec 2026): install from the public GitHub repository (Download ZIP or git clone); example paths made general. No change of results.
- v0.22.5 (12 Dec 2026): problem 32 - the caches of P3_03 Cells 4-6 are rebuilt when their input files change (not only their options); the summary reports a year table made from fewer days than the product.
- v0.22.4 (12 Dec 2026): problem 31 - corrupt arcs removed before M4 (switchable, logged, M3 unchanged), day-health table with fixed limits for every model and day, E4 check no longer blames E4 for a broken M4 day, every score cap states its real reason, storm analysis leaves out days whose M4 / E4 are not usable.
- v0.22.3 (12 Dec 2026): problems 27-30: out-of-memory recovery and resume of M4 / GIM comparison / export; honest score (product days, cause, partial steps, real DOY ranges in the report); storm page explains missing days; F14a quiet window only from product days; gaps inside a day in every log; time + RAM estimate next to every Run; 'already done' check before every Run.
- v0.22.2 (12 Dec 2026): problems 25 (certificate problem on a fresh Windows: truststore + certifi, CERTIFICATE PROBLEM message) and 26 (Global data of a year already made: the page says so, two options, Run asks). `truststore` added to the recommended libraries.
- v0.22.1 (11 Dec 2026): the app opens on the **start page** (no "Welcome back" window any more): welcome + three cards 1 · New station, 2 · Continue (the list of the projects opens on the page, with Back; last-run score shown), 3 · Start clean. Nothing is locked behind it; the start page is always reachable (left column, top bar "Start page", logo) to correct a wrong choice. After a choice the first step not done opens. While a run is going on, the three choices (and the top-bar Start clean) are locked, with a "Go to the running step" button. "Extract a period" removed from the top bar (still a Results tab, on the start-page cards and in the done banner).
- v0.22.0 (11 Dec 2026): Help > Models = the full mathematical description of every model (observables, levelling, geometry and mapping, M0, M3, M4, E4, ROT / ROTI / dVTEC, the GIM interpolation, uncertainties, a table of the approximations), equations typeset offline. New Help page "Plots: files and data": every figure with a short description, its file and the CSV tables it is drawn from - real paths of the current project (Refresh after a run), patterns for figures not made yet. Results > Reports and folders shows only the station of 1 Project; a switch shows the other stations.
- v0.21.18 (11 Dec 2026): reminders M2, M4-M10 - problems 19-24. Storm page: quiet reference "International Quiet Days" (official Q1-Q5 days of the month, GFZ; internet once, stored in ~/.vtecstudio_kp) and "27-day median" (every usable day of the 27 days before the window; "Prepare these days" then takes 27 days before); storm results of the same date with other settings in `<date>_2`. Start clean: red warning naming the station whose results are deleted; "Global data" (shared by all stations) no longer ticked by default. One-time recomputations after the update: P3_05_C1 and P3_05_C2 (crossing note), 3 · Station check day scan L2.1 (0.000 rule, about 2 s per day, ~12 min for a year; the decoded L2.5 days are kept).
- v0.21.17 (10 Dec 2026): with C1W chosen, the Station check comparison 'L2.6 vs layer-3' now compares in the C1C convention of the product (it showed a receiver level of +2.0 ns that was only the C1C - C1W difference); the line about the other code names C1C when C1W is the main value.
- v0.21.16 (10 Dec 2026): ROTI figures FR7 (ROTI of every satellite through a stretch of days, share >= threshold per day; Nguyen et al. 2022 Fig. 8) and FR8 (one day, ROT and ROTI of every satellite; Fig. 4) with options "FR7 / FR8 day", "FR7 number of days", "FR8 time axis"; table roti_events_<year>.csv. Changing a figure option no longer recomputes the ROTI days. Receiver DCB: GPS code C1C or C1W selectable on the Station check page (only the summary is redone) and in P3_04 (both conventions in the table).
- v0.21.15 (10 Dec 2026): no station-specific wording on the pages (storm page header general); report and page console show original-study notes only in a closed 'Background' box; column names `_cote` shown as `_station`. ONSA 2024 tested from a clean start: station check 97, VTEC products 98, storm 99.
