# VTEC Studio - master checklist of everything the user asked for

Every analysis, figure and output file the user requested in the project (notebook phases, publication plots
rounds 1 and 2, the deferred list, and the program requests since 2026-11-27), with the layer it belongs to and its
state. **Nothing on this list may be removed.** When a part moves between layers, its row moves; when it is done,
its state changes. Checked at every release (tests/test_requirements.py checks that every figure of the catalogue
is listed here).

States: **done** = runs in the program; **wired** = runs, not yet checked on a full year; **COTE only** = runs only
for COTE's RINEX 2 files, general version planned; **not wired** = notebook cell exists, not yet in the program;
**planned** = not built yet.

## Layer 1 - global (per year, independent of station and receiver)  - v0.10

| Item | Output | State |
|---|---|---|
| L1.1 inventory of the global files | FG1; L1_1_files, L1_1_calendar (.csv) | done |
| L1.2 navigation tables, full screening (P1_05 notebook Cell 4) | nav_clean_gps / nav_clean_glo (.csv.gz), nav_rejected, nav_file_span, nav_policy_phase2.json; FG2 | done |
| L1.3 satellite catalogue: coverage, health, GLONASS channels (P1_05 Cells 1-2, global part) | FG3, FG4; L1_3_satellite_daily, _summary, glonass_k_by_day, _by_slot, _changes | done |
| L1.4 satellite identity PRN -> SVN -> block (deferred item 4 "PRN -> GPS block check") | L1_4_prn_svn_block, prn_changes, glonass_k_check | done |
| L1.5 external satellite biases: CODE monthly DCB, daily OSB | FG5; L1_5_satellite_dcb_monthly, _daily_osb, station_dcb_monthly, station_osb_daily | done |
| L1.6 GIM index: centres, global mean TEC / RMS, AUX-block DCBs (feeds Fig 3b, deferred item 5) | FG6; L1_6_gim_index, gim_aux_dcb, gim_centres.json | done |
| L1.7 report | global_<year>_report.html, manifest.json | done |

## Layer 2 - station (per station and period)

| Item | Output | State |
|---|---|---|
| L2.1 observation inventory and header (complete copy per day, hours covered, gaps, receiver / antenna changes) | FO1; L2_1_days, L2_1_header_changes | done (v0.11) |
| L2.2 tracking vs visibility per satellite and day (layer-1 orbits; only within the hours the file covers) | FO2; L2_2_tracking | done (v0.11.1) |
| L2.3 signals recorded, signals used, L1-only satellites | FO3; L2_3_signals_daily | done (v0.11) |
| L2.4 navigation readiness of the station's epochs, with the satellites tracked while unhealthy | FO4 (2 panels); L2_4_nav_readiness | done (v0.11.1) |
| L2.5 receiver characterisation: SNR (S1, S2) and code multipath MP1 / MP2 against elevation; slip-detector MW noise against C/N0 (station noise model, used by the daily processing); daily SNR and 5-min phase / code TEC noise per satellite | FO5 (median, 10-90 %), FO6, FO7, FO8, FO9; L2_5_elevation_profile, L2_5_mw_noise_vs_s1, L2_5_satellite_daily, L2_5_snr_steps (S1 / S2 steps per satellite with block) | done (v0.12, steps v0.13.3) |
| P1_01 file inventory | run log, table | done |
| P1_02 observation headers (receiver, antenna, changes) | table | done in L2.1 |
| P1_03 epochs, gaps, satellites tracked | HTML report figures, sat_absences | COTE only; general version = L2.1 / L2.2 |
| P1_04 signals: SNR, L2, lock losses | HTML report figures | COTE only; general version = L2.3 + L2.5 (SNR per satellite and elevation) |
| P1_05 navigation readiness of the station's epochs (station part of P1_05 Cells 1-4) | nav_final_readiness | done in L2.4 |
| P2_01 observables and combinations, reference day (L2.8, any station; reference day chosen or the quietest complete day) | F15, F16, F17, F08, F21, F21c, F24a, F24b; L2_8_passes, clock, jumps, control | done (v0.15) |
| P2_02 geometry and pierce points, reference day (L2.8; map centred on the station, any hemisphere; 350 km vs MSLM) | F09, F11, F26a, F26b, F26c; L2_8_coverage, passes_snr, shells | done (v0.16) |
| P2_03 cycle slips, arcs, levelling, reference day (L2.8, layer-2 arc rule) | F12, F13; L2_8_cuts_day, slip_examples, noise_pass | done (v0.16) |
| P2_04 calibration, reference day (L2.8: external biases = CODE satellite DCB + L2.6 receiver DCB with the GLONASS channel fit; 2nd-order term with a centred dipole); the product's M3 / M4 bias model stays in layer 3 | F10, F10b, F18, F27, F27g; L2_8_summary | done (v0.16) |
| P3_01 Cell 1 regression and runtime test (now the program's own test suite: the whole chain on the real reference day at every release; runtime per day in the run log) | tests/test_chain.py, run log | done (v0.19, as tests) |
| P3_01 Cell 2 daily processing (M0 + M3, both geometries) | days/*.csv, batch_status | done |
| P3_01 Cell 3 quality flags | year_qc_flags and tables | done |
| P3_01 Cell 4 arcs, slips, gaps per satellite | FS1, FS2, FS3, FS4; arcs_per_sat_day | done |
| deferred 1: yearly SNR and 5-min noise per satellite (ref 11 / 13 bottom) | FO8, FO9; L2_5_satellite_daily (all days of the year when 'Every day found in the folder' is ticked) | done in L2.5 (v0.12) |
| deferred 3: finer colour levels in the FS heat maps | FS1-FS3 (top colour at the 99.5th percentile, at least 6 levels, a tick per level) | done (v0.12) |
| station noise model (MW per C/N0 bin), level term L per station | frozen_phase3_<SITE>.json (from L2.5 when it ran, else 3 days), level terms | done |
| L2.6 receiver DCB of the station: GIM AUX value vs our estimate (phase-levelled code - GIM slant TEC - satellite DCB of the same GIM) per day and system; per-satellite offsets by block, GPS also with C1W, GLONASS offset against channel k (inter-frequency bias fit) ; cross-check with the layer-3 M3 / M4 satellite biases (no GIM) when layer 3 has run | FO10, FO11, FO12; L2_6_receiver_dcb, L2_6_receiver_dcb_per_satellite, L2_6_satellite_offsets, L2_6_m3_check | done (v0.13; FO12 v0.17) |
| L2.7 daily processing speed: decoded days kept by layer 2 (Parquet, exact) and read by the daily processing; daily TEC file gzip level 1 | _station/<SITE>/decoded | done (v0.14) |

## Layer 3 - products and analysis (per run)

| Item | Output | State |
|---|---|---|
| P3_02 Cell 1 comparison with the CODE GIM | gim_daily, gim_satbias, gim_zenith | done |
| P3_02 Cell 2 M4 bias model | m4/ day files, m4_status | done |
| P3_02 Cell 3 validation figures | F02, F03 (Fig 3b other centres when L1.6 finds them) | done |
| P3_03 Cell 1 final product export + README | FINAL/<SITE>_<year>DDD_vtec.csv.gz, _veq.csv, daily_summary, level_terms | done |
| P3_03 Cell 2 read-back, 10-day windows, seasonal curves, 00 UT step | F14a, F14b, FA | wired |
| P3_03 Cell 4 satellite-mean STEC / VTEC vs VEq | F19, F19b | done |
| P3_03 Cell 5 E4 storm-resolving VEq, difference maps | FE1, FE2, FE3; FINAL/HIGHRATE E4 files | done |
| P3_03 Cell 6 diurnal double maxima | F25, F25b, F25c, F25d | done |
| ROTI of the period (threshold fixed or the station's own: 95th percentile on the quiet complete days, v0.17); ROT saved per 30-s epoch, ROTI window 2.5 / 5 / 10 min, block or sliding, UT / local time / MLT columns (v0.21) | FR1, FR2, FR3, FR4, FR5 (local time), FR6 (ROT); roti_<window>_*, rot_30s_*, roti_threshold | done |
| ROTI after Nguyen et al. 2022 (Remote Sens. 14, 10): FR7 = ROTI of every satellite through a stretch of days (default 14, around the most disturbed day or a typed DOY) with the share of ROTI >= threshold per day (Fig. 8); FR8 = one day, ROT and ROTI of every satellite against local time or UT, count and share >= threshold (Fig. 4, without S4); per-day counts table; figure options do not recompute the ROTI days | FR7, FR8; roti_events_<year>.csv; options fr_day, fr7_days, fr8_time | done (v0.21.16) |
| Receiver DCB with the GPS code C1C (C/A, default, as the product) or C1W (P code, P1-P2 = CODE convention), chosen on the Station check page; both values kept (ours_c1c_ns / ours_c1w_ns); P3_04 gives M3 / M4 / L2.6 in both conventions (M_c1w = M - receiver C1C-C1W of L2.6) with its own option (as the Station check / C1C / C1W); the reference day keeps C1C | Station check "L2.6 GPS receiver DCB: code on L1"; L2_6_receiver_dcb (gps_l1_code), receiver_dcb_daily (M3_c1w_ns, M4_c1w_ns, L26_c1c_ns, L26_c1w_ns, rx_c1c_minus_c1w_ns) | done (v0.21.16) |
| single CSV files: VEq of all models with date columns; per-satellite VTEC (long / wide); E4 30 s; VEq step at every 00 UT (table) and optional continuity columns veq_..._cont (v0.19) | FINAL/SINGLE/*.csv, *_day_boundary_steps.csv | done |
| time series over a chosen display range | FT1, FT2, FT3, FT4 | done |
| storm tab (quiet days: complete, unflagged days only, v0.17; every model compared over the storm, v0.18) | ST1-ST6; model_comparison.csv, storm_5min.csv, storm_30s.csv.gz, quiet_days.csv, roti_top50.csv, summary.txt | done |
| P3_04 receiver bias through the period (general version of the MCM4 cross-check, deferred 2): the station's daily receiver DCB from M3, M4, L2.6 and CODE GIM AUX; CODE DCB wander of the nearest GIM stations vs the daily (M4 - GIM) | F01; P3_04/receiver_dcb_daily, neighbours, neighbours_dcb_wander, summary | done (v0.19) |
| P3_05 effective shell height (original cells, any station: own position, GIM folder found by the data search) | F04 (+F04b), F06, F07; P3_05 tables | done (v0.19) |
| settings report of every run | History_settings/settings_*.html | done |

## Program requests (2026-11-27 ..)
JPG-only figures (any format selectable); plots over a chosen time range; factory reset; settings report next to
Run; red reset icon with hint; panel 1: station by code or globe, data-folder search with counts and durations, then
year and days, minimum data requirements; storms of the period (Kp, NOAA G-scale); generalisation to every station
(POTS 2024 test), every period (G2; periods across a year end run year by year, v0.19) and every satellite system (G3); three layers (global / station / products).

## Interface requests (2026-12-03)
| Request | Where | State |
|---|---|---|
| Continue / Start clean at start; Start clean = settings only, or settings and computed results (ticked parts); the data folder is never touched | start dialog, broom icon | done (v0.20) |
| Mandatory items marked with a lock, collected in order per page (parts, analyses, files, models) | Global data, Station check, VTEC products 4.1 / 4.3 | done (v0.20) |
| A named run button per layer (Run layer 1 / 2 / 3, Run storm analysis) | each page | done (v0.20) |
| Nothing removed; after Start clean nothing optional is ticked | all pages | done (v0.20) |
| Choose by goal in VTEC products (detailed list kept under Advanced) | 4.1 | done (v0.20) |
| Results browser: figures with meaning, tables / CSV with meaning, models and their columns, glossary of every ID | Results | done (v0.20) |
| Start clean / New project leave no trace: no station, no folder search, no year, 0 days; the Kp storms appear only once a year is chosen | Project 1.1 | done (v0.20.1) |
| A way back to the start page from every page (Start page button, logo, left column) | every page | done (v0.20.1) |
| Project 1.1 button "Check and continue to 1.2": says what is missing, or confirms and goes to 1.2 | Project 1.1 | done (v0.20.2) |
| Global data takes the year and the folder from the Project page (another folder only if ticked); other settings under More options | Global data | done (v0.20.2) |
| Global data: every option explained in words; the Run button says it is the only one that computes | Global data | done (v0.20.3) |
| Reference note (PDF) of every screen, box, icon and button in order; extended at each step of the walk-through | docs/reference | edition 2 (Steps 1-3 checked) |
| Bold line per page saying what needs the internet; INTERRUPTED message (log + screen) when a download fails | every page, layers 1-2 | done (v0.20.4) |
| "Still running" log line every 2 min in the long layer-2 parts | Station check | done (v0.20.4) |
| No trace of the former station (COTE) in reports, logs, figures, CSV columns, placeholders | everywhere | done (v0.20.4) |
| Monthly DCB counted in monthly files (12/12); duplicates explained; L1.5 titled (CODE); GLONASS channel episodes named | Global data | done (v0.20.4) |
| While a layer runs: red running signs (header, left column, Start page "Running - busy"), other Run buttons and the running page's Next inactive | every page | done (v0.20.5) |
| Large completion message per layer (COMPLETE / FINISHED WITH PROBLEMS, parts ok, minutes, Open report, Next) | layers 1-3, storm | done (v0.20.5) |
| Project period (station, year, DOY ranges, days) under each page title and in the left column | pages 2-5 | done (v0.20.5) |
| Computer kept awake during runs (Windows); sleep/shutdown behaviour documented | runs | done (v0.20.5) |
| Recipe file box explained (optional, any path, each run saves recipe.json) | 4.6 | done (v0.20.5) |
| L1.1 duplicates classified (packed + unpacked / same file in two folders / different files): L1_1_duplicates | Global data | done (v0.20.5) |
| Reference note: methods ROT / ROTI / S4; running, sleep and interruption | docs/reference | edition 3 |
| Left column: number on every step (green + tick when done), sub-items 4.1-4.7; VTEC products done only when the FINAL product exists | left column | done (v0.20.6) |
| Extract a period: figures (FT1-FT4) and CSV files (VEq all models, E4 30 s, satellites wide/long, daily copies) of any span of a finished run, nothing recomputed; scissors icon + Results tab | Results | done (v0.20.7) |
| Running time per layer for a full year documented | reference note K1 | done (v0.20.7) |
| Layer-3 HTML report (steps, key tables with means, every figure with its data files, files, log) | products_<SITE>_<year>_report.html | done (v0.21) |
| Data source on every figure: "Data: <folder>/<file>" above the title, <figure>_data.txt with every table read / written | every figure | done (v0.21) |
| Extract a period: analyses of the span (per-day tables cut to the span + means, product vs GIM EX1, ROTI FR1-FR6); never overwrites (_2, _3) | Results > Extract | done (v0.21) |
| No COTE text in the cells' output and HTML logs (station code instead) | layer-3 logs | done (v0.21) |
| Plain RINEX 2 observation files (.o, any compression) | all layers | done (v0.21) |
| Still-running log lines in layer 1 | Global data | done (v0.21) |
| Rules documented: GLONASS channel (broadcast, flagged), GPS III OSB vs monthly DCB, year-end periods | reference note M | done (v0.21) |
| Original cells that look for / read observation files use the station's names and RINEX 2/3 (P3_01 Cell 3: full-year POTS stopped, KeyError 'sv') | layer 3 | done (v0.21) |
| COTE 2024 GLONASS episode list used only for COTE 2024, for any period length | layer 3 | done (v0.21) |
| An app update must not invalidate processed days: legacy/src and rinex3.py unchanged unless needed (test pins their hashes) | cache | done (v0.21) |
| ROTI = population standard deviation (1/N), as Pi et al. 1997 | ROTI | done (v0.21) |
| Validation figures (P3_02_C3) run for every station (no excluded GIM days) | layer 3 | done (v0.21.1) |
| Daily optimal shell height (P3_05_C2) runs with numpy >= 2.4 and astropy < 8 (pymap3d) | layer 3 | done (v0.21.1) |
| Seasons named for the station's hemisphere (F14b); only seasons with days; station MLAT of the dipole frame | layer 3 | done (v0.21.1) |
| Notes of the original study (WHY / WHAT / HOW TO READ) keep COTE and are marked - never renamed into false statements about the station | layer 3 logs | done (v0.21.1) |
| Figures added to the program after a choice was saved are ticked (FR5, FR6); unticked ones stay unticked | 4.2 Plots | done (v0.21.1) |
| Legends of many days -> colour by day of year + colour bar; day maps max 15 in wide; data line wrapped above the title | all figures | done (v0.21.1) |
| Effective height (P3_05_C1) on sample days (one per month) for periods > 15 days | layer 3 | done (v0.21.1) |
| A run re-makes only the figures and logs of its own steps (others stay) | FIGURES, logs | done (v0.21.1) |
| Extract a period easy to find: header button with text, Start page, completion message, 2nd Results tab | GUI | done (v0.21.1) |
| ROTI of a full year within memory (compact float32 copy); days done are reused after a stopped run; clear message if RAM runs out | ROTI | done (v0.21.2) |
| Station change: an observation folder of the previous station without files of the new one is dropped (with a message) | Project | done (v0.21.2) |
| No "Next layer" button after a layer finished with problems | GUI | done (v0.21.2) |
| Storm analysis: live log box like the layers, and storm_log.txt in each storm folder | 5 Storm analysis | done (v0.21.3) |

| Start window: 1 New station, 2 Continue with a station already made (list of the projects in the results folder with layer state and storms; opens with its own settings), 3 Start clean; 1 and 2 delete nothing | GUI | done (v0.21.4) |
| Layer 2 always leaves a log: station_log.txt written line by line, a stopping error with its full traceback; a failing figure step or report no longer stops the layer (logged, plain report) | 3 Station check | done (v0.21.5) |
| Works with pandas 3 (copy-on-write): arrays from to_numpy()/.values made writable for the original cells (DDM P3_03_C6 failed); every layer-3 table checked identical to pandas 2.3.3; versions of Python and libraries written at the top of the layer-2 and layer-3 logs | all layers | done (v0.21.6) |
| Library-version safety: one compat module (numpy 2.4 aliases, pandas 3 writable arrays, future-warnings out of the logs) applied at start, in the original modules and in every cell; docs/ENVIRONMENT.md + requirements.txt (essential / optional, tested versions, what happens without each; kept in step by a test); Help > Environment shows this computer; missing essential library announced at start | all layers | done (v0.21.7) |
| One naming in the program: the computing steps are called by their number in the left column (2 · Global data, 3 · Station check, 4 · VTEC products) on buttons, banners, reports and logs - no more "layer 1/2/3"; part codes L1.x / L2.x / P1-P3 explained in Help | GUI | done (v0.21.8) |
| Every run ends with a summary box (log file end, report top, finish message, bold): 1 problems, 2 errors, 3 skipped, and a confidence score 0-100 with its parts explained (runcheck.py); summary.json per run | all steps | done (v0.21.9) |
| "Log" button next to every Run button (2 Global data, 3 Station check, 4 VTEC products, Storm): opens the log of the last run; Global data now also writes global_log.txt | GUI | done (v0.21.9) |
| Daily processing: a physically impossible day (VEq outside -5..250 TECU, GPS-GLONASS > 100 TECU, residual > 50 TECU) is reported at once; 10 such days in a row stop the run (TRO1 2024: 4 h of wrong results) | 4 VTEC products | done (v0.21.9) |
| Observations written as 0.000 (RINEX: missing) are read as missing for phase, code and SNR, after decode and after the cache (TRO1 2024 stream files: 352 impossible days); a stored daily result that is physically impossible is computed again, and the later steps of the period then recompute | 3 Station check, 4 VTEC products | done (v0.21.10) |
| A run works on a frozen copy of the recipe: changing the Project page (e.g. the data folder) during a long run does not reach the running steps (TRO1 2024: P3_05 used the POTS GIM folder, P3_03 Cell 2 lost the station position); the run log names the station and data folder | 4 VTEC products | done (v0.21.11) |
| No COTE traces for another station: product file names and station name in the README and the log (COTE_2024DDD -> <SITE>_2024DDD), README position from the station's own observation file, COTE's GIM-exclusion sentence; a step that cannot find the station position says so as a PROBLEM (score at most 64) instead of silently using COTE's frame | 4 VTEC products | done (v0.21.11) |
| F14a: the automatic quiet 10-day window takes only windows in which every day has a product (TRO1: 176-185 contained the missing DOY 180) | 4 VTEC products | done (v0.21.11) |
| 4.5 Data check: missing files listed per data type with their days, and "What the missing ... change" (steps, analyses and figures with gaps); the summary box lists the missing DOYs; Help page "Missing days" (no model fills a missing day) | GUI, all steps | done (v0.21.11) |
| 4.5 Data check runs in the background with a "please wait a moment" notice; Next waits for it; the notice disappears when the check ends or 4.6 opens | GUI | done (v0.21.11) |
| The harmless pandas/bottleneck version warning is no longer repeated at every cell start | 4 VTEC products | done (v0.21.11) |
| P3_05_E offset from the GIM by elevation (TRO1 2024: M4 - GIM ~+3 TECU in June-July): every ray of the product vs the CODE GIM at the same pierce point, by month and elevation bin, north / south of the station; split d = a + b (M - 1) into a level part (zenith) and a mapping part; verdict for the months with the largest offset | F05; P3_05/gim_offset_by_elevation, gim_offset_mapping_split, gim_offset_elevation_summary, elev/ (per-day cache keyed to the files) | done (v0.21.12) |
| The cells' own caches (P3_03 Cells 4, 5, 6: E4 files, year tables, DDM curves) are rebuilt when the values the program sets (station position, GIM folder, ...) differ from those they were made with; record per step in outputs/_cell_options (TRO1 2024: E4 - VEq RMS 8.9 TECU from E4 files made with COTE's position) | 4 VTEC products | done (v0.21.12) |
| Confidence score checks E4: median daily RMS of (E4 - VEq) > 3 TECU or a 15-min |E4 - VEq| > 30 TECU is a PROBLEM, score at most 74 | 4 VTEC products | done (v0.21.12) |
| Log / README wording for another station: no COTE reason for "no GIM day excluded"; "Level terms measured ... (no expected values)" instead of an empty list; days without observation files reported as expected in the read-back (no WARN) | 4 VTEC products | done (v0.21.12) |
| Figures FA (00 UT step, P3_03 Cell 2) and F04b (VEq - GIM vs height, P3_05 Cell 1) in the figure list (ticked by default; the counter said "31 ticked, 33 saved"); a step no longer lists another step's figure saved in the same second | GUI, 4 VTEC products | done (v0.21.12) |
| Compressed RINEX (.crx, .d, .Z) is read even when Windows Application Control blocks the hatanaka library (ONSA 2024): stand-in module with the bundled crx2rnx program or a Python port of CRX2RNX 4.1.0 (byte-identical output); plain .o encoded without RNX2CRX if needed; noted in the versions line | 3 Station check, 4 VTEC products | done (v0.21.14) |
| Compressed RINEX is read even when Windows blocks the bundled crx2rnx program at run time (SOD3 2024): the first refusal switches to the built-in decoder for the rest of the run | 3 Station check, 4 VTEC products | done (v0.22.17) |
| The same error on 3 consecutive days stops L2.5 with one message and a plain hint (computer vs data); L2.5 / L2.8 failures are errors in the summary box (ONSA: score 50 with "Errors: none") | 3 Station check | done (v0.21.14) |
| Station codes: "Did you mean KIR0?" for O/0 and I/1 mix-ups; the NGL station list (Nevada Geodetic Laboratory) as a second source of positions after the IGS list | 1 Project | done (v0.21.14) |
| P3_05 sample days / daily scan: a day without a zero crossing of mean(VEq - GIM) inside the height grid gets H_cross_note (below / above the grid, or none) and a log note; the number stays empty | P3_05 height_optimal_sample, height_scan_daily | done (v0.21.18) |
| P3_03_C6: cached DDM curves read without DtypeWarning (text column) | 4 VTEC products | done (v0.21.18) |
| Storm analysis: results of the same date with other settings go to <date>_2, _3, ... (settings in storm_options.json); the same settings reuse their folder; folders of older versions never overwritten | 5 Storm analysis | done (v0.21.18) |
| Storm analysis quiet reference: automatic (Kp, ROTI), International Quiet Days Q1-Q5 (GFZ, cached), 27-day median before the window, my list; flagged / incomplete days always left out | 5 Storm analysis | done (v0.21.18) |
| "Prepare these days" asks before changing the project period (now / after / what gets ticked) | 5 Storm analysis, GUI | done (v0.21.18) |
| The "Data:" line of a figure sits just above its title (no empty band; ST1) | all figures | done (v0.21.18) |
| Start clean (delete results): red warning naming the station whose results are deleted; shared Global data not ticked by default | GUI | done (v0.21.18) |
| Station check scan (L2.1-L2.3 presence) counts a 0.000 field as missing, like the processing (plain and compressed RINEX) | 3 Station check | done (v0.21.18) |
| Help > Models: deep mathematical description of each model (how it works, the equations, the approximations), typeset equations without internet | GUI Help | done (v0.22.0) |
| Help > Plots: every figure with a short description, its figure file and the CSV tables it is drawn from (real paths of the current project, patterns otherwise) | GUI Help | done (v0.22.0) |
| Results page lists only the station of the project (other stations behind a switch) | GUI Results | done (v0.22.0) |
| App opens on a start page (welcome + 1 New station, 2 Continue, 3 Start clean as cards) instead of a blocking window; always possible to go back; choices locked while a run is going on | GUI start page | done (v0.22.1) |
| "Extract a period" not in the top bar (kept as a Results tab, start-page card and done banner) | GUI | done (v0.22.1) |
| Downloads work on a fresh Windows without setting SSL_CERT_FILE (Windows store via truststore, then certifi; never unverified); a certificate failure is named CERTIFICATE PROBLEM with the fix | all downloads | done (v0.22.2) |
| 2 · Global data of a year already made: the page and the start page say that a new station of the same year needs no run; two options (1 use it -> 3 · Station check, 2 run again with a warning when the folder differs); Run asks the same | 2 Global data | done (v0.22.2) |
| Out of memory: named in the log with the RAM of the computer; resumable cells (P3_02_C1, P3_02_C2, P3_03_C1) restart in a fresh process up to 3 times keeping finished days; a stopped step continues at the next run (ONS1 2024) | 4 VTEC products | done (v0.22.3) |
| Summary score counts FINAL product days: missing DOY ranges with cause, steps that ran on fewer days, cap 45/74; report header lists the real day ranges | all steps | done (v0.22.3) |
| Storm page: why storm-window days are missing and what to do; ROTI settings of the storm vs the period's P3_03_R in the log | 5 Storm analysis | done (v0.22.3) |
| F14a: quiet window only from days with a product (whole period searched, else the window with most product days, said in the log); storm window without product named | 4 VTEC products | done (v0.22.3) |
| Gaps inside a day: L2.1 every gap with UT (L2_1_gaps_<year>.csv, log); product days with hours not supported by data in the summary box and FINAL/days_with_gaps_inside.csv; storm models empty where in_span = 0; quiet days need 90 % in_span | 3, 4, 5 | done (v0.22.3) |
| Time and RAM estimate (bold) next to every Run button, measured per step on this computer (History_settings/step_stats.json), red when more than the free RAM; RAM and peak memory per step in the run log | 2, 3, 4, 5 | done (v0.22.3) |
| Before every Run: already done and good (Option 1 use it / Option 2 run again; Run asks), incomplete or changed (run advised, with the reason) | 3, 4, 5 (2 since v0.22.2) | done (v0.22.3) |
| Corrupt arcs (impossible level, or a satellite bias far off its 31-day median) removed before M4 / E4 of that day only; M3 unchanged; logged + corrupt_arcs_<year>.csv; borderline reported only; switch in P3_02_C2 options; only the changed days recomputed (WTZZ 2024 DOY 109) | 4 VTEC products | done (v0.22.4) |
| Day-health table: M0 / M3 / M4 / E4 usable per day with fixed limits (VEq range, uncertainty, M4 fit residual, E4 vs M4); FINAL/day_health.csv; in the summary, cap with its reason; storm leaves unusable days out | 4, 5 | done (v0.22.4) |
| The cells' own caches (P3_03 Cells 4-6) rebuilt when the files they are made from change, not only their options; summary compares the Cell 4 year table with the product days (ONS1 2024 F19b with 70 of 366 days) | 4 VTEC products | done (v0.22.5) |
| ROTI-H: hourly ROTI after Kermarrec as an extra method (GPS, el >= 30, 5-min ROTI, hourly median of satellite-interval pairs, hours >= 10 values; classes 0.1/0.3/0.6/1.0/1.5; each hour as a ratio to the station's own quiet reference, running DOY +-15 days, ROTI < 0.3; also for the hourly VEq M4); P3_03_R unchanged | FH1, FH2, FH3; ROTI_H/roti_h_hourly_<year>.csv, roti_h_classes_<year>.csv | done (v0.22.16) |
| No alarming "Connection lost" while a page is built: calm message, page kept 30 s, slow pages logged | GUI | done (v0.22.16) |
| M4 bias reference never silently missing: a satellite without a prior in DOY +-15 takes it from +-30 / +-45 days (unflagged days, same receiver segment); where every prior came from is recorded (bias_m4 ref_half_*, m4_status n_prior_mslm); days without a bias reference (M4 = M3) named in the summary and counted in the score; nothing of the day's data removed | 4 VTEC products | done (v0.22.15) |
| A layer opens with an empty log window (earlier runs stay in their log files); one Run row per layer; the 'earlier result' box is information only and hidden during a run | 2, 3, 4, 5 | done (v0.22.18) |
| Every part that stopped says what is missing if the result is accepted, and whether the VTEC products are complete | summary of every layer | done (v0.22.19) |
| P3_04_C2 works for runs with non-default settings (configuration caches) | 4 VTEC products | done (v0.22.19) |
| Every summary line carries its code from docs/PROBLEM_CODES.md; the codes of the run are listed under the score and in the end-of-run window | summary of every layer | done (v0.22.19) |
| Storm analysis: interactive panel VTEC + ROTI (two left axes, own colours) with Kp bars (right axis) of the same time span; the first interactive panel kept | 5 Storm analysis | done (v0.22.20) |
| Quality flags must not exclude a station's normal days: the levelled-share threshold follows the station when the fixed 95 % flags most days (VARS 2024) | 4 VTEC products | done (v0.22.21) |
| The storm analysis says why no quiet day was found | 5 Storm analysis | done (v0.22.21) |
| One impossible arc must not remove every satellite of the day from M4: the corrupt-satellite rule judges satellites after the day's common shift (VARS DOY 326) | 4 VTEC products | done (v0.22.22) |
| A day rescued by M4 is reported as a note, not as 'every product wrong'; the GIM re-check is robust to one broken day | 4 VTEC products | done (v0.22.22) |
| A one-day period runs without errors (P3_03_C2 seasonal curves, P3_03_H ratio figure); the station check names the only / disturbed / incomplete reference day honestly (HYDE 2026) | 3 Station check, 4 VTEC products | done (v0.22.23) |
| Short periods: the app says beforehand what needs more days; figures of days through the period are drawn only with enough days (reason logged, greyed in 4.2, CSV kept); the score of a short period does not count what cannot be measured (HYDE 2026) | 4 VTEC products | done (v0.22.24) |
| A short period uses the station's already processed neighbouring days (same settings, not flagged) as M4 bias reference; listed in the log and summary; never as products (HYDE 2026) | 4 VTEC products | done (v0.22.25) |
| A short period can get its M4 reference from reference days the app processes around it (+-15 / +-30 days, optional, no product); the log names other caches with the days when settings differ (HYDE / POTS tests) | 4 VTEC products | done (v0.22.26) |
