# VTEC Studio - Operating guide (requirements, launching, data, known problems)

**Version of this guide: v0.22.26 (18 December 2026).** It is updated with every release: the "Known problems" table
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
- **Windows security (Smart App Control / App Control for Business):** nothing has to be changed. If Windows blocks a
  compiled file or program of a library (problems 17 and 49: `hatanaka`, `numba`), VTEC Studio uses its built-in code
  instead (same results, slower) and writes it in the `versions:` line. Do not switch Smart App Control to Off for
  VTEC Studio (Windows allows it back on only after a reset); "Evaluation" mode blocks nothing. On a computer managed
  by an organisation the Smart App Control page may show only an error code: the policy is set by IT. To see what was
  blocked: Event Viewer > Applications and Services Logs > Microsoft > Windows > CodeIntegrity > Operational.
- **Anaconda:** run every command in **Anaconda Prompt** (in a plain `cmd` window `python` may not be found).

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

**Data on an external drive** is fine (the program only reads it). Keep the **same drive letter** each time: 3 · Station
check and the daily processing reuse a day only when its file is unchanged, and a new path can make every day count as
new (a full year of 30-s RINEX 3 can take about 4 h to scan again). Keep the results folder on the internal disk.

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

The codes of all messages (errors, problems, notes, skip reasons, score caps) and the problem numbers below are
listed in one place in [`PROBLEM_CODES.md`](PROBLEM_CODES.md); since v0.22.19 every line of a summary box starts with its
code.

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
| 33 | The height study (P3_05 Cells 1-2: optimal shell height, GIM height scan) may show results of an earlier station position or of product days that were recomputed since | P3_05 keeps a cached result per day (fits on the sample days; GIM scans of every day). Their own check held the height list, not the station position (`rec_xyz`) nor the input files, so a station-position change or a recomputed FINAL day (e.g. WTZZ DOY 109 after the corrupt-arc removal) reused the old file | v0.22.7: the program-set options of P3_05 Cells 1-2 (station position, GIM folder, ...) are recorded; a change rebuilds the step. The record also holds the size and time of every input day file (P3_01 day files for Cell 1, FINAL vtec files for Cell 2); only the days whose input changed are redone (log: "input files of N day(s) changed ... only these days are redone") | nothing to do: the first run with v0.22.7 rebuilds the P3_05 caches once (Cell 2: a few minutes for a year); later runs redo only changed days |
| 34 | The list of gaps inside a day shows a start-of-day gap as "24:00-11:30 (-750 min)" (WTZZ 2024 DOY 114) | the first product epoch 00:00:00 GPST is 23:59:42 UT of the day before; taken modulo 24 h it became 23.99 h | v0.22.8: the hour stays inside the product day (clipped to 00:00-24:00): "00:00-11:30 (11.5 h)". Label only - values were never affected | nothing to do; the next run of 4 · VTEC products writes the corrected `FINAL/days_with_gaps_inside.csv` |
| 35 | P3_02 Cell 1 verdict "MIXED" although M4 clearly works (WTZZ 2024: Pearson r -0.04, Spearman -0.84); P3_04 GLONASS M3 receiver DCB +11 ns with a day-to-day sd of 211 ns | one corrupt arc (R19 DOY 109, M3 bias -176,768 TECU) entered the MEAN of the per-satellite deviations: M3 common level about -4000 TECU on that day, and that single day decided the Pearson r | v0.22.8: the satellite-days with a corrupt arc (the same rules as before M4, problem 31) are left out of the common-level test and of the daily M3 receiver DCB (logged); when Pearson and Spearman differ by more than 0.3 the verdict uses Spearman (both in the log) | run 4 · VTEC products again: P3_02 Cell 1 and P3_04 Cell 2 recompute once (changed code) |
| 36 | Times of older data are off by a few seconds in UT (e.g. 2014: 2 s; 2003: 5 s) | GPS - UTC was 18 s everywhere (correct only since 2017) | v0.22.8: one table of leap seconds (`vtecstudio/timescale.py`) for figures, storm series, ROTI, single files, display ranges, local times (also in the original cells, without changing them) | nothing to do |
| 37 | "Go to its steps" on the Start page opened 6 · Results when every step was done | it opened the first step not done, else Results | v0.22.8: when all steps are done it opens 4 · VTEC products (each step shows 1 use it / 2 run again) with a short note | - |
| 38 | Score 84 "MEDIUM" although the product is fine (WTZZ 2024 rerun, v0.22.7); the 4 days without an observation file were listed under "1. Problems" and looked like the cause | the days without data were never counted in the score (completion = days with data), but they were shown as a problem. The 84 came from a cap: M3 (a secondary model) had a VEq of -9 TECU on one disturbed day (DOY 352) and any model not usable on any day held the score at 84, although M4 (the product) was fine that day | v0.22.9: days without an observation file are listed in a new section "0. Data not available (missing at the source; not counted in the score)" - in 3 · Station check too. Only the main product (M4, E4) not usable on a day is a problem with the cap at 84; M3 / M0 on a few days is a note ("use M4 for these days"); M3 not usable on more than 10 % of the days caps at 74. WTZZ 2024 with v0.22.9: 95 (25 + 35 + 25 + 10) | nothing; the next run shows the new summary |
| 39 | 4 · VTEC products of a station without GLONASS data (COTE 2014): P3_01_C3 stops with "KeyError: 'GmR_veq_rms_mslm'", the 15 later steps are skipped, score 37 | the daily processing writes the GPS-alone - GLONASS-alone comparison only when both systems are fitted; the original Cell 3 expects it | v0.22.10: with one system the comparison columns are added empty (no GPS-vs-GLONASS flag); the summary says "GPS only: no GLONASS observation was fitted on any processed day". Tested end to end with GPS only (tests/test_chain.py) | run 4 · VTEC products again: the 365 processed days are reused, the run continues from P3_01_C3 |
| 40 | v0.22.8 / v0.22.9: P3_04_C2 (receiver DCB through the period) stops with "drop_corrupt_m3() missing 2 required positional arguments" | the step's marker was placed on the new helper function instead of the step | v0.22.10: fixed; a test checks that every step function takes only the run context | update to v0.22.10 |
| 41 | Negative VEq M4 at a polar station in winter (COTE 2014, GPS only: 49 of 365 days with a 5-min minimum below 0, 14 below -5 TECU, 4 below -20; DOY 199 VEq normal until 20:30 UT, then -90.7 TECU at 23:55 while M0 and the GIM stayed near 1 TECU) | (A) VTEC of 1-4 TECU in polar night with a total sd of ~1.2 TECU: a minimum slightly below 0 is consistent with zero. (B1) the day's data disagree with the 31-day bias prior (bad data left in the day, prior_z_rms up to 11.7, year median 0.78): the fit put the conflict into the spline edge. (B2) too few satellites after the corrupt-arc removal (DOY 101: 6, DOY 110: 7 - a broken receiver day). A receiver change in the year (NetR9, Nov 2014) let the 31-day window mix two receiver biases | v0.22.11 (user: do not clip, flag and catch the causes): `neg_flag` per epoch in the FINAL veq files (VEq M4 MSLM) and the E4 files: 0 not negative, 1 negative but consistent with zero (veq + 2 sdtot >= 0), 2 significantly negative; values never changed; days listed in `FINAL/negative_epochs_<year>.csv`. Day health: M4 not usable below -max(5, 3 sdtot), with prior_z_rms > 3, or with fewer than 10 satellites / 40 % of the year's median (score cap as before; storm and figures leave the day out / shade it). Iterative M4 (option of P3_02_C2): prior_z_rms > 2 -> the satellite most off its prior is left out, refit, at most 3 times (`P3_02/m4/m4_iter_<year>.csv`). Receiver-bias steps found in the daily M3 common level (or typed from the site log, option "Receiver-bias steps you know") bound the M4 window and the corrupt-arc check (`P3_02/m4/rx_steps_<year>.csv`). FT1-FT3: zero line, red triangles for significantly negative points, grey days = M4 not usable; "clip at 0 for display" only in figures / single files (default off) | run 4 · VTEC products again: only the days with a prior conflict or near a receiver step are recomputed (M4, E4, export); the FINAL files get the new column once, so P3_03 Cells 4-6 rebuild their caches once. Read the summary lines "iterative M4", "receiver-bias steps" and "negative VEq M4" |
| 42 | 6 · Results: the figures were small and irregular - two or more in some rows, one in others - and hard to read (Reports and folders: a row of small previews per results folder; Figures tab: a grid of 260-px thumbnails) | the figures were laid out in a wrapping row / an automatic grid, so the number per row depended on the window width and the figure shapes | v0.22.12: both places show ONE figure per row, in the same order as before, large (full width of the page, up to 1400 px; the Figures tab uses 1800-px copies, kept in ~/.vtecstudio_thumbs), each with its number (Figure 1, 2, ...), its ID and its caption (the figure's title from the glossary); everything else (Open / Folder buttons, path, filters) unchanged. Figures further down load when you scroll to them | nothing to do; click a figure to open the full-resolution file |
| 43 | The satellite systems were chosen in 4.4 (a toggle among the processing parameters) without knowing what the files hold; COTE 2014 was GPS only, which was found only from the site log and a failed run | the choice was hidden in the parameters and nothing counted the systems in the observation files | v0.22.13: 1 Project, 1.1 part 4 has tick boxes with icons for GPS, GLONASS, Galileo and BeiDou (Galileo and BeiDou shown but not active yet). Each change reads the observation files of up to 12 chosen days spread over the period ('Check every chosen day' reads all) and shows per system: days observed, satellites (min-max, median), navigation files for the chosen days and a verdict (ready / part of the days / not in the files / no navigation). Only the ticked systems are used in every step; the table 'What VTEC needs' and its verdict follow the ticks. The ticks are locked while any run is going on (stop it or let it finish); 4.4 shows the choice read-only | none: tick the systems before running; a change after products exist recomputes 4 · VTEC products (shown in 4.7) |
| 44 | The black log window of 4 · VTEC products showed the log of an earlier run (also of another station) after New station, Continue or Start clean; the storm log kept every earlier storm analysis | the window replayed the last run kept in memory; the storm window was never cleared | v0.22.13: after New station / Continue / Start clean the window starts empty (the earlier log stays in its run_log.txt - Log button); every new run of 2, 3, 4, the storm analysis and Extract a period starts with an empty window | nothing |
| 45 | The storm analysis and Extract a period had no Stop button; 4 · VTEC products had 'Cancel' while 2 and 3 had 'Stop' | not built | v0.22.13: a red Stop button appears during the storm analysis and the extract (stops at the next progress message; nothing half-made is shown as finished); 4 · VTEC products: 'Cancel' renamed Stop. Every layer now has Stop while it runs | press Stop |
| 46 | The same station and days run again with other settings (e.g. GPS + GLONASS, then GPS only; another elevation mask; other options of a step or of the station check) mixed or silently replaced the earlier results. Worse, every results folder of a station and year shares one daily processing cache (`_cache\<SITE>_<year>`): a run with other systems or physical parameters overwrote the days that the earlier results folder links to | one cache per station and year, and no check of the settings before a run | v0.22.14: (1) the daily processing of a non-default configuration (systems, elevation mask, shell height, mapping alpha) is kept in a cache of its own, `_cache\<SITE>_<year>__<tag>` (e.g. `COTE_2014__G`, `COTE_2014__G_el15`), so two configurations never overwrite each other's days; (2) before 4 · VTEC products runs, the settings are compared with the last run of the results folder (`runs\*\recipe.json`): if the satellite systems, a processing parameter or an option of a step differ, a dialog lists the differences and offers: keep the earlier results - this run goes to a new results folder `<folder>_<name>` (a name is suggested, e.g. GPS, el15) - replace them, or cancel; (3) before 3 · Station check runs, its settings (days, reference day, GPS code, observation folder, L2.5, L2.8; now saved in manifest.json) are compared the same way: keep a copy of the earlier report, tables, figures and log in `<year>_kept_<date_time>` - replace - cancel | answer the dialog; a run with non-default systems or parameters computes its daily processing once into its own cache (also when the same settings were used before v0.22.14) |
| 47 | KIR0 2024 (Kiruna, auroral zone, GPS + GLONASS), score 84: M4 not usable on DOY 304 and 309 (VEq -10 / -8 TECU). The real problem was larger and invisible: for 29 days (DOY 282-312, 8 Oct - 7 Nov) M4 was exactly M3 - the log shows `M4 - M3 bias level +-0.00` on every one of them - so M4 - GIM was -4.8 +- 4.8 TECU in October against +-0.4-1.2 in the other months | M4 gives a satellite a bias prior only from at least 10 UNFLAGGED days in DOY +-15. P3_01 flagged 112 days at KIR0, almost every day from 30 Sep to 7 Nov (`fit:GPS-vs-GLONASS` level offsets of 5-20 TECU in the storm autumn), so every satellite stayed free and M4 fell back to the free daily M3 without any message; nothing read the number of free satellites (`n_free_mslm`) | v0.22.15: (1) a satellite without a prior in +-15 days takes it from +-30, then +-45 days - same rule otherwise (only unflagged days, same receiver segment, never across a receiver step, same clipping and prior sd); only the bias REFERENCE comes from more days: nothing of the day's data is removed or changed, M3 is untouched, quiet days are identical to before; (2) recorded per satellite (`bias_m4` column `ref_half_mslm`) and per day (`m4_status`: `n_prior_mslm`, `n_prior_wide_mslm`, `ref_half_max_mslm`); (3) day health column `M4_ref` (31-day window / wider window / no bias reference) and `M4_prior_share`; a day where fewer than 25 % of the satellites have a prior is listed as a problem ("M4 had no bias reference ... there M4 is the free M3") and caps the score at 94 (more than 10 % of the days: 74); the wider window is a note. Switch: P3_02_C2 option `m4_ref_widen` (default on) | rerun 4 · VTEC products: only the days with satellites without a prior are recomputed (KIR0 2024: about 30 days), then the steps after M4; a day still without a reference is named in the summary - compare it with the GIM before using its absolute level |
| 48 | Clicking from one page to another in the left column: "Connection lost. Trying to reconnect..." appears for a few seconds, then the page opens normally - looks like a failure | The window talks to the Python part over a websocket; while a page is being built (6 · Results reads many files) Python answers late and NiceGUI shows its standard message; after 3 s (its default) it could even drop the page | v0.22.16: the message reads "Working - please wait a moment..."; the page is kept 30 s while the browser waits; pages that take more than 1 s are written to `.vtecstudio_page_times.log` in your home folder (send it if a page is often slow) | nothing - wait a moment; do not close the app |
| 49 | 3 · Station check: L2.1 reads all days, then `L2.5 DOY 001: OSError: [WinError 4551] An Application Control policy has blocked this file` on 3 days in a row, L2.5 STOPPED, L2.8 failed, score 35 (SOD3 2024, 16 Dec 2026); 4 · VTEC products would fail the same way on every `.crx` day | The `hatanaka` package imports, but Windows (Application Control / Smart App Control) refuses to START its `crx2rnx.exe` program, which unpacks `.crx` files. L2.1 has its own reader and is not affected. The v0.21.14 fix (problem 17) only covered a `hatanaka` that could not be imported. Not the data, not the external drive | v0.22.17: the first refusal switches to the built-in decoder (same text, byte by byte) for the rest of the run; the log's `versions:` line says so; any other error is still shown | update and run 3 · Station check again (L2.1 takes its days from the cache); or ask IT to allow `crx2rnx.exe` in the Python `site-packages\hatanaka\bin` folder |
| 50 | (a) A layer's black log window still showed an earlier run (also of another station) when the layer was opened again - confusing. (b) Two Run buttons on 3 · Station check (and on 2, 4.7, 5): one in the Run row, one in the green / amber box under it; the box's button stayed active while the layer ran, and it was not clear whether the box ("run advised", errors) was about the present run (SOD3 2024, 16 Dec 2026) | (a) the pages are built once and kept; the log kept its lines. (b) the box (v0.22.3, problem 30) describes the results an EARLIER run left in the folder and had its own buttons | v0.22.18: (a) opening a layer clears its log window, progress bar and message (not the settings), except while that layer runs; the earlier log stays in its file (Log button). (b) the box is information only, titled "Earlier result in the results folder: ...", and hidden while the layer runs; 'Use it' is in the Run row; every button of the row is disabled during a run | nothing; the log of the run you start appears in the window |
| 51 | 4 · VTEC products: score 84, the only error `P3_04_C2 Receiver DCB through the period ...: no bias file of 4 · VTEC products for these days` although all 366 days were processed (SOD3 2024, elevation mask 20 deg, 17 Dec 2026) | a run with settings other than the defaults (here el_mask 20 instead of 10) keeps its daily processing in its own cache `_cache\<SITE>_<year>__el20` (v0.22.14); P3_04_C2 read the M3 day files only from the default cache (known gap N10). Only this check was missing; the VTEC products were complete | v0.22.19: the step reads the cache of the run's own settings (the Station check page: the default cache, else the newest configuration cache). Every part that stopped now says in one sentence what you miss if you accept the result | update, run 4 again: only P3_04_C2 is recomputed |
| 52 | 5 · Storm analysis: score 66, "no quiet day available"; 4 · VTEC products: 358 of 359 days carry a quality flag, the GIM re-check says M4 changes nothing (sd M3 2.60 -> M4 2.61 TECU) (VARS 2024, elevation mask 20 deg, 18 Dec 2026) | P3_01 Cell 3 flags a day when less than 95 % of its epochs are levelled - a fixed number of the original station. VARS levels about 93 % on every day, so 357 days were flagged `detector:levelled`: M4 found only 1 unflagged day for its bias reference (M4 = M3) and the storm found no unflagged quiet day | v0.22.21: when the fixed 95 % would flag more than half of the days, the threshold becomes the station's own (median - 4 robust sd of the daily share, never above 95); the run log and the summary say so (NOTE-12). Stations where 95 % flags at most half the days keep the original rule. The storm log now says why there is no quiet day (STO-05) | update, run 4 again (P3_01_C3 and the steps after it are recomputed; the daily processing is reused), then 5 |
| 53 | 4 · VTEC products: note "day-health table not made: TypeError: sequence item 2: expected str instance, float found" (VARS 2024) | pandas 3 reads an empty arc id (= a whole satellite removed as corrupt) as NaN, the list of removed arcs could not be joined; the table that reports "M4 not usable" on days was missing, so the score was too high | v0.22.21: fixed (PRO-26) | update, run 4 again |
| 54 | 4 · VTEC products: score 84, `PRO-08 M4 not usable on DOY 326 ... lowest -18885.5 TECU ... only 3 satellites in the fit`; corrupt arcs "G02 (all) ... R24 (all)" (49 satellites); GIM re-check [WARN] with r -0.93, slope -13.4; "Systematic M4 MSLM - GIM -7.16"; November M4 - GIM -89.95 (VARS 2024 with v0.22.21, 18 Dec 2026) | one impossible G28 arc (median levelled slant TEC 10,818 TECU = a code error of ~1.1 km in the L1-L2 combination) broke the M3 fit of the day: every satellite bias moved by ~+165 TECU. The corrupt-satellite rule compared each satellite with its own 31-day median and left 49 satellites out of M4; M4 then had 3 satellites. That one day pulled the ordinary means and regressions of the year (the robust values were fine: day-to-day sd M3 2.60 -> M4 0.73, Theil-Sen slope +0.07). DOY 116 had the same G28 fault with a small shift: M4 worked, but the summary still said "every product built on them is wrong" | v0.22.22: (a) the bias rule takes off the day's common shift of each system first; a satellite is corrupt only when it stands out from the others of its system (more than max(50 TECU, 5 x their spread)); the shift is reported once ("day shift"). Days without a common shift are judged exactly as before. (b) A day whose M3 is impossible but whose M4 is plausible is a note (NOTE-13), not a problem. (c) The GIM re-check also accepts the robust Spearman / Theil-Sen values, so one broken day cannot decide it | update, run 4 again: only DOY 326 of M4 / E4 and the steps after them are recomputed |
| 55 | One-day period (HYDE 2026 DOY 019, 18 Dec 2026): `P3_03_C2 ... AttributeError: 'DataFrame' object has no attribute 'axis'`; `P3_03_H ... For X (0) and Y (25) with flat shading ... not (24, 0)`; station check "reference day DOY 019 (geomagnetically quietest complete day (daily Kp sum 26.7 ...))" | the only day was flagged, so Fig 14b (seasonal curves) had no season with a day; ROTI-H has no quiet reference with one day (it needs >= 3 quiet days within +-15 d), so the ratio figure FH2 got an empty table; the reference-day text was written for a year | v0.22.23: Fig 14b uses the flagged days when every day is flagged (a note says so); FH2 is not drawn without a quiet reference (log line; the CSV ratio columns stay empty, FH1 and FH3 are drawn); the reference-day text says "the only day of the period", "not complete (x %)" and "DISTURBED day" (daily Kp sum >= 20) where true. Year runs: unchanged | update; run 4 again for the one-day period (only P3_03_C2 and P3_03_H are redone); station check again for the new text |
| 56 | Short period (HYDE 2026, 1 day, v0.22.23): score 69 with "1 of 1 days carry a quality flag", "M4 had no bias reference", read-back "days expected 365 ... 364 day(s) fail", "[BAD] Fewer than 5 days compared", figures with one point / row / column, F25c ticked but not made | every multi-day part was built for a year; with N days it has nothing to compare, and the score counted that as a fault | v0.22.24: (C) 4.1, 4.7 and the run log list what needs more days, with the recommendation +-15 days; (F) figures of days through the period have a minimum number of days (shortperiod.FIG_MIN_DAYS) - below it they are not drawn (log line, greyed in 4.2; tables / CSV still written), and a ticked figure a cell does not make is named; (D) below 10 days the flags are not scored (score rescaled over the other parts), "no bias reference" is a note, the summary starts with SHORT PERIOD; the read-back checks the chosen days; P3_02 Cell 1 says INFO. Periods of 31 days or more: unchanged | update; nothing to rerun for year periods |
| 57 | Short period inside days processed earlier: "M4 had no bias reference ... M4 = the free M3", although the daily cache of the same station, year and settings holds the days around it (HYDE 2026 one-day test; any month after a year run) | M4 read the biases of the chosen days only | v0.22.25 (option "Bias reference also from neighbouring days already processed", P3_02_C2, default on): neighbouring cached days within +-45 days (status ok, same batch signature, bias file, not flagged by the P3_01 Cell 3 rules applied to the period plus the neighbours) enter the M4 bias reference only - no product of those days, nothing processed again. The log lists them, the summary has NOTE-18. When the set changes, only the M4 / E4 days of the period are redone. A period that already holds every day of its window (a whole year) gets no neighbours and keeps its fingerprints | update; run 4 for the short period (only P3_02_C2 and the steps after it) |
| 58 | Short period with no processed days around it (HYDE 2026 DOY 019), or a period run with other settings than the year (POTS 2024 DOY 132 with elevation mask 20, the year in the mask-10 cache: "M4 bias reference: no neighbouring day in the daily cache") | M4 needs the station's own days around the period, processed with the same settings | v0.22.26: (B2) option "reference days" of P3_01_C2 (off / +-15 / +-30 days; also a switch in the short-period notice of 4.1 and 4.7): the days around a short period are processed into the daily cache with the same settings and used for the M4 bias reference only (no product, no figure, no flag of the period); 4.5 shows them as an optional row (missing ones are skipped, never block). When no neighbour is found, the log names other daily caches of the station and year that hold days around the period and their settings. P3_02 Cell 2 with fewer than 5 M4 days says INFO. The storm analysis still needs the quiet days inside the period | choose +-15 days in the notice, or the same processing parameters as the cache that holds the days |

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
- [ ] External data drive connected with its usual drive letter.
- [ ] Enough disk space (10 GB per station-year) and the computer will not sleep (the program keeps it awake while
      running).

## 10. Changes of this guide

- v0.21.12 (9 Dec 2026): first version - requirements, launch, data folder (mixed formats), order of work, start
  window and icons, known problems 1-15, score, checklist.
- v0.21.13 (9 Dec 2026): TRO1 rerun confirmed the E4 fix (E4 - VEq 0.49 TECU, DDM E4 25 %); problem 16; mixed formats confirmed fine when all observation files are in one folder.
- v0.21.14 (9 Dec 2026): problems 17 (Windows blocks the hatanaka library) and 18 (O/0 in station codes, NGL list).
- v0.22.14 (14 Dec 2026): problem 46 - one daily cache per configuration; before 3 and 4 run with other settings than the results already there: keep (new results folder / copy) - replace - cancel.
- v0.22.26 (18 Dec 2026): problem 58 - reference days around a short period (B2), other-cache hint, P3_02 C2 INFO.
- v0.22.25 (18 Dec 2026): problem 57 - M4 reference from neighbouring cached days (B1).
- v0.22.24 (18 Dec 2026): problem 56 - short periods: notice, minimum days per figure, short-period score.
- v0.22.23 (18 Dec 2026): problem 55 - one-day periods: no crash in P3_03_C2 / P3_03_H, honest reference-day text.
- v0.22.22 (18 Dec 2026): problem 54 - a day whose M3 level broke (one impossible arc) no longer loses every satellite in M4; M4-rescued days are notes; robust GIM re-check.
- v0.22.21 (18 Dec 2026): problems 52 (levelled-share flag adapted to the station when 95 % flags most days; storm says why no quiet day) and 53 (day-health table, pandas 3).
- v0.22.20 (17 Dec 2026): 5 · Storm analysis - second interactive panel: VTEC and ROTI (two left axes) with Kp bars (right axis); kp_3h.csv in the storm folder.
- v0.22.19 (17 Dec 2026): codes in every summary line (PROBLEM_CODES.md); problem 51 - P3_04_C2 reads the daily cache of the run's own settings (N10); 'If you accept: you miss ...' after every error of the summary.
- v0.22.18 (16 Dec 2026): problem 50 - empty log window when a layer opens; one Run row; the 'earlier result' box is information only.
- v0.22.17 (16 Dec 2026): Windows security, Anaconda and external-drive advice (sections 2 and 4), checklist; README troubleshooting table; problem 49 - compressed RINEX (.crx) is read with the built-in decoder when Windows blocks hatanaka's crx2rnx program at run time (SOD3 2024).
- v0.22.16 (16 Dec 2026): problem 48 (calm message while a page is built); new extra ROTI method ROTI-H (hourly ROTI after Kermarrec, step P3_03_H, figures FH1-FH3); GIM re-check of M4 also accepts a small remaining slope (N12).
- v0.22.15 (14 Dec 2026): problem 47 - M4 bias reference from a wider window (+-30 / +-45 days) when too few unflagged days are in +-15; where the priors came from is written per day and satellite; days without a bias reference (M4 = M3) reported and counted in the score.
- v0.22.13 (14 Dec 2026): problems 43-45 - satellite systems ticked on the Project page with counts from the observation files (locked during a run); log windows start empty for a new run / station; Stop for the storm analysis and the extract.
- v0.22.12 (14 Dec 2026): problem 42 - Results figures one per row, large, numbered, with ID and caption (Reports and folders and the Figures tab).
- v0.22.11 (13 Dec 2026): problem 41 - negative VEq flagged per epoch (never clipped), stricter M4 day health (prior conflict, few satellites, limit from sdtot), iterative M4, receiver-bias steps bound the M4 window, figures with zero line / marks / optional display clip.
- v0.22.10 (13 Dec 2026): problems 39-40 - stations without GLONASS data (COTE 2014) run through all steps; P3_04_C2 step marker fixed.
- v0.22.9 (13 Dec 2026): problem 38 - the summary lists days without data in a section of their own (never counted in the score); only the main product (M4, E4) caps the score.
- v0.22.8 (13 Dec 2026): problems 34-37 (from the WTZZ 2024 run): gap label at the start of a day; corrupt satellite-days out of the P3_02 common-level test and the P3_04 M3 receiver DCB, Spearman when Pearson is outlier-driven; leap seconds of the date (older years); Start page opens 4 · VTEC products when all is done.
- v0.22.7 (13 Dec 2026): problem 33 - the per-day caches of P3_05 Cells 1-2 (height study) follow the station position and options (rebuild on change) and their input day files (only changed days are redone).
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
