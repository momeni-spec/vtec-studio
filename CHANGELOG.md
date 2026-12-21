# Changelog

All notable changes to VTEC Studio. Versions follow 0.MINOR.PATCH until the 1.0 release. Details of each
version (problems found, cause, fix) are in [docs/OPERATING_GUIDE.md](docs/OPERATING_GUIDE.md), section 7 and 10.

## v0.22.27 - 2026-12-21

- Product offsets without the hours that have no data (problem 59, NYAL 2024): after the VEq is emptied where a day has no observations, in_span = 0 there and the daily offsets (VEq - GIM), the day statistics of the daily summary and mean_offset / sd / p05 / p95 of the level terms are recomputed from the FINAL files; the README gets the new "mean (VEq - GIM)" values (NYAL M4 MSLM +4.22 -> about +1.9) and a line saying so. The level term L (used in sdtot) is unchanged. Folders made by v0.22.26 are corrected on the next run of 4
- Storm analysis (problem 60, MET3 2023): the Results-folder box follows the storm date (a folder of the storm's year that covers the window); the reason names a folder of another year (STO-06) instead of "the export did not write them"
- Score (problem 61, NYAL 2024): out of memory inside a step that finished is an ERROR with "If you accept: you miss ..." (at most 84), no longer the 64 cap meant for a wrong station frame

## v0.22.26 - 2026-12-18

- Reference days around a short period (plan step B2; problem 58): option `ref_days_around` of P3_01_C2 (off / +-15 / +-30 days; a switch also in the short-period notice of 4.1 and 4.7). The days are processed into the daily cache with the same settings and used for the M4 bias reference only (via B1) - no product, no figure, no flag of the period; 4.5 lists their observation files as an optional row that never blocks the run
- When M4 finds no neighbouring day, the log names other daily caches of the same station and year that hold days around the period (e.g. the elevation-mask-10 cache of a year run) and says to choose the same processing parameters
- P3_02 Cell 2 with fewer than 5 M4 days: INFO instead of WARN
- Periods of 31 days or more and the option off: unchanged

## v0.22.25 - 2026-12-18

- M4 bias reference from neighbouring days already in the daily cache (plan step B1; problem 57): for a short period, the cached days of the same station, year and settings within +-45 days (status ok, same batch signature, not flagged by the P3_01 Cell 3 rules) enter the M4 reference - reference only, nothing processed again, no product of those days. New option of P3_02_C2 `m4_context` (default on); log line with the days; summary NOTE-18; fingerprint part only when neighbours are used (a whole year: unchanged)

## v0.22.24 - 2026-12-18

- Short periods (plan step 2: C + F + D; problem 56): (C) a notice in 4.1, 4.7 and the run log lists the parts that need more days (M4, flags, GIM analyses, ROTI-H reference, storm, level term) and recommends +-15 days; (F) figures that show days through the period have a minimum number of days and are not drawn below it (log line, greyed with the reason in 4.2; tables and CSV still written); a ticked figure that a cell does not make is named in the log; (D) below 10 days the flags part of the score is not applicable (score rescaled), "M4 had no bias reference" is a note, the summary starts with "SHORT PERIOD (N days)" (codes NOTE-15/16/17)
- Read-back check (P3_03 Cell 2) counts the chosen days, not the whole year; P3_02 Cell 1 "Fewer than 5 days compared" is INFO, not BAD
- Periods of 31 days or more: no notice, every figure, the same score

## v0.22.23 - 2026-12-18

- One-day periods (HYDE 2026 DOY 019): P3_03_C2 no longer stops when every day is flagged (Fig 14b uses the flagged days, with a note); P3_03_H (ROTI-H) no longer stops without a quiet reference (FH2 not drawn, log line; CSV and FH1 / FH3 made) (problem 55)
- Station check: the automatic reference day says "the only day of the period", "not complete" and "DISTURBED day" (daily Kp sum >= 20) where true, instead of "geomagnetically quietest complete day"
- Year runs: same code paths and texts

## v0.22.22 - 2026-12-18

- Corrupt-arc check before M4: the satellite-bias rule takes off the day's common shift of each system before judging a satellite. VARS 2024 DOY 326: one impossible G28 arc moved every M3 bias by ~+165 TECU, 49 satellites were left out and M4 kept 3 (VEq -18,885 TECU). Now only the impossible arc goes; the shift is reported as a "day shift" line (problem 54). Days without a common shift: unchanged
- Summary: a day whose daily M3 is impossible but whose M4 (without the corrupt arcs) is plausible is a note (NOTE-13), not "every product built on them is wrong" (VARS DOY 116)
- P3_02_C2 GIM re-check: also accepts the robust Spearman r / Theil-Sen slope, so a single broken day cannot turn the verdict to WARN

## v0.22.21 - 2026-12-18

- P3_01 Cell 3: the flag "less than 95 % of the epochs levelled" follows the station when the fixed 95 % would flag more than half of the days (threshold: median - 4 robust sd of the daily share, never above 95). VARS 2024 levels ~93 % every day: 358 of 359 days were flagged, M4 had 1 reference day (= M3) and the storm analysis found no quiet day (problem 52). Other stations keep the original rule and their fingerprints; for an adapted station P3_01_C3 and the steps after it are recomputed once
- Day-health table: no longer stops on a corrupt arc without arc id under pandas 3 (problem 53)
- 5 · Storm analysis: "no quiet day available" says why (all candidates flagged / incomplete / not processed); new codes NOTE-12, PRO-26, STO-05

## v0.22.20 - 2026-12-17

- 5 · Storm analysis: a second interactive panel under the first one (which is unchanged) - VTEC (M4, the main product) and ROTI p90 on two left y axes, each in its own colour, Kp of the same time span as 3-h bars on the right y axis with the G1 line (Kp 5-); axis titles, tick numbers and legend text in the colour of their curve; large fonts; zoom with the mouse, double-click to reset. The analysis saves the Kp of the window as `kp_3h.csv` in the storm folder (the panel then works offline; older storm folders take Kp from the stored GFZ year file)

## v0.22.19 - 2026-12-17

- P3_04_C2 (receiver DCB through the period) reads the M3 day files of the run's own configuration cache (`_cache/<SITE>_<year>__<tag>`); the Station check page takes the default cache, else the newest configuration cache. SOD3 2024 with elevation mask 20 stopped with "no bias file" although all days were processed (N10, problem 51)
- Summary of every run: each part that stopped is followed by one sentence "If you accept: you miss ..." - what is missing, whether the VTEC product files (FINAL) are complete, what else depended on it, and that a rerun recomputes only that step (core steps: "the VTEC product is incomplete"). Station check: L2.5 / L2.6 / L2.8 the same
- Every summary box (end-of-run window, log, HTML report) shows the codes: `Codes: PRO-13 · NOTE-02 · CAP-08` under the score (and in the short line of the end-of-run window), the code in front of every line, the cap's code after "How the score is made". Lines not in the list yet get PRO-99 / ERR-99 / SKP-99 / NOTE-99 (`vtecstudio/problemcodes.py`)
- New `docs/PROBLEM_CODES.md`: every error, problem, note, skip reason and score cap of all versions with a short code (ENV, WIN, NET, DAT, MEM, GUI, STA, PRO, NOTE, SKP, CAP, STO, RES, SCR) and the map from the Operating guide's problem numbers; linked from the README and the guide

## v0.22.18 - 2026-12-16

- Opening a layer (2 Global data, 3 Station check, 4 VTEC products, 5 Storm analysis) shows an empty log window, progress bar and message - an earlier run's log (also of another station) is not shown again; settings are kept; nothing is cleared while that layer runs (problem 50a)
- The green / amber box "what is already in the results folder" is information only: titled "Earlier result in the results folder: ...", it says it is not about the run you start now and is hidden while the layer runs. Its Run / Run again buttons are gone (there was a second Run button under the page's Run, active during a run); 'Use it' is in the Run row, disabled during a run (problem 50b). The Run button still asks 1 use it / 2 run again when the result is good

## v0.22.17 - 2026-12-16

- Compressed RINEX (`.crx`): when Windows Application Control / Smart App Control refuses to start the `crx2rnx` program of the `hatanaka` package (`OSError: [WinError 4551] ... has blocked this file`), the built-in decoder (byte-identical output) takes over for the rest of the run. Before, only a `hatanaka` that failed to import was replaced (v0.21.14), so 3 · Station check L2.5 / L2.8 stopped and 4 · VTEC products would have failed on every day (SOD3 2024, problem 49). Other errors are not hidden. The error hint names the automatic switch
- README: new section "Troubleshooting: common errors and what to do" and a checklist before the first run (own environment, Anaconda Prompt, certificates, Windows security, external drives, memory); Operating guide sections 2, 4 and 9 extended

## v0.22.16 - 2026-12-16

- New extra ROTI method **ROTI-H, hourly ROTI after Kermarrec** (step P3_03_H; goal "ROTI-H" on page 4.1): computed from the station's own product - GPS carrier-phase ROT at elevation >= 30 deg, ROTI = sqrt(<ROT^2> - <ROT>^2) over 5-min UT blocks (>= 6 values, every ROT value used), hourly median over satellites and intervals (hours with >= 10 values), classes 0.1 / 0.3 / 0.6 / 1.0 / 1.5 TECU/min, and each hour as a ratio to the station's own quiet reference (median at that UT hour over the days within +-15 days with ROTI < 0.3); the same reference for the hourly VEq M4. Outputs `outputs/ROTI_H` (`roti_h_hourly_<year>.csv` with the columns of the Kermarrec file first, `roti_h_classes_<year>.csv`, per-day files), figures FH1-FH3. Every option can be changed (systems, elevation, class bounds, quiet level, window). P3_03_R and all other analyses are unchanged
- Switching pages: NiceGUI's "Connection lost. Trying to reconnect..." (shown while a page is being built) replaced by "Working - please wait a moment..."; the server keeps a page 30 s instead of 3 s while the browser waits; pages that take more than 1 s are written to `~/.vtecstudio_page_times.log` (problem 48)
- P3_02 Cell 2 GIM re-check: M4 accepted when the scatter drops and the remaining dependence on the M3 level is small (|r| < 0.3 or |slope| < 0.15); KIR0 2024 (r +0.41, slope 0.10, scatter 2.43 -> 0.80 TECU) no longer gets a false warning. Only the verdict text changes (N12)

## v0.22.15 - 2026-12-14

- M4 bias reference (KIR0 2024, auroral GPS+GLONASS station, problem 47): a satellite with fewer than 10 unflagged days in DOY +-15 takes its prior from +-30, then +-45 days (same receiver segment, never across a step; same clipping and prior sd). Before, every satellite stayed free when nearly all days of a month were flagged, and M4 was silently the free M3 (KIR0: 29 days, 8 Oct - 7 Nov 2024). Only the bias reference comes from more days: nothing of the day's data is removed or changed; M3 is untouched; quiet days are unchanged
- Where the priors came from is written per satellite (`bias_m4`: `ref_half_mslm`) and per day (`m4_status`: `n_prior_mslm`, `n_prior_wide_mslm`, `ref_half_max_mslm`); day health gets `M4_ref` and `M4_prior_share`; a day where fewer than 25 % of the satellites have a prior is a problem in the summary ("M4 had no bias reference - there M4 = M3") and caps the score at 94 (74 above 10 % of the days); option `m4_ref_widen` of P3_02_C2 (default on)
- Only the days with satellites without a prior are recomputed after the update

## v0.22.14 - 2026-12-14

- Same station and days with other settings: the daily processing of a non-default configuration (systems, elevation mask, shell height, mapping alpha) has its own cache `_cache/<SITE>_<year>__<tag>`, so configurations never overwrite each other's days
- 4 · VTEC products: before a run whose settings differ from the last run of the results folder, a dialog lists the differences and offers keep (new results folder, name suggested) / replace / cancel
- 3 · Station check: its settings are saved in manifest.json; a run with other settings offers keep a copy of the earlier report, tables, figures and log / replace / cancel
- New module `vtecstudio/confchange.py`

## v0.22.13 - 2026-12-14

- 1 Project, part 4: tick boxes with icons for GPS, GLONASS (active), Galileo, BeiDou (shown, later version); each change counts what the observation files hold (days, satellites per system, navigation files) on up to 12 chosen days (or all, on request) and gives a verdict; only the ticked systems are computed; the ticks are locked while a run is going on; 4.4 shows the choice read-only
- The table "What VTEC needs" and its verdict follow the ticked systems
- Log windows: an earlier run's log is no longer shown after New station / Continue / Start clean; the storm analysis starts with an empty window
- Stop button for the storm analysis and Extract a period; "Cancel" of 4 · VTEC products renamed Stop

## v0.22.12 - 2026-12-14

- 6 · Results: figures shown one per row, in order, large (full page width, up to 1400 px), each with its number, ID and caption - in Reports and folders and in the Figures tab (larger 1800-px copies); nothing else on the page changed

## v0.22.11 - 2026-12-13

- Negative VTEC (COTE 2014, polar night): values are never clipped; every 5-min VEq M4 epoch and every 30-s E4 epoch gets `neg_flag` (0 ok, 1 negative but consistent with zero, 2 significantly negative: veq + 2 sdtot < 0), listed in `FINAL/negative_epochs_<year>.csv` and the summary
- Day health: M4 not usable when a VEq in span is below -max(5, 3 sdtot), when the day's data disagree with the 31-day bias prior (prior_z_rms > 3) or when fewer than 10 satellites (or 40 % of the year's median) are left
- Iterative M4 (option, default on): when prior_z_rms > 2 the satellite most off its prior is left out and the day is fitted again (at most 3 times, logged in `m4_iter_<year>.csv`)
- Receiver-bias steps (option, default on, plus manual dates from the site log): change points of the daily M3 common level; the M4 31-day window and the corrupt-arc check do not cross them (`rx_steps_<year>.csv`)
- Figures FT1-FT3: zero line, significantly negative points marked, days with M4 not usable shaded; option "clip at 0 for display" (default off) for the figures and the single files only
- Only the days whose result changes are recomputed after the update

## v0.22.10 - 2026-12-13

- Stations without GLONASS data (COTE 2014, RINEX 2): P3_01 Cell 3 no longer stops, the whole chain runs GPS only and the summary says so; P3_04 Cell 2 (receiver DCB) runs again (broken in v0.22.8-0.22.9)

## v0.22.9 - 2026-12-13

- Summary and score: days without an observation file are listed in a section of their own (missing at the source, never counted in the score); only the main product (M4, E4) not usable on a day caps the score, a secondary model (M3, M0) on a few days is a note (WTZZ 2024: 84 -> 95)

## v0.22.8 - 2026-12-13

- Gap labels at the start of a day fixed ("24:00-11:30 (-750 min)"); GPS - UTC leap seconds taken from the date everywhere (2014: 16 s, not 18 s); P3_02 common-level test and P3_04 M3 receiver DCB leave out satellite-days with corrupt arcs, and the verdict uses Spearman when Pearson is driven by outliers; Start page "Go to its steps" opens 4 · VTEC products when every step is done (WTZZ 2024)

## v0.22.7 - 2026-12-13

- Height study (P3_05 Cells 1-2): per-day caches follow the station position and options, and only days whose input files changed are redone (N3)

## v0.22.6 - 2026-12-12

- Public release files: README, GPL-3.0-or-later licence, citation file, Zenodo metadata, contributing guide, code of conduct, security policy, issue and pull-request templates, test workflow, screenshots; tools/make_public.py builds the clean public copy; personal paths removed from the guide and Help

## v0.22.5 - 2026-12-12

- Cell caches (P3_03 Cells 4-6) rebuilt when their input files change; summary reports a short year table (ONS1 2024 F19b 70 of 366 days)

## v0.22.4 - 2026-12-12

- Corrupt arcs removed before M4, day-health table, E4 check and cap reasons fixed (WTZZ 2024 DOY 109)

## v0.22.3 - 2026-12-12

- Out-of-memory recovery, honest score, storm missing-day reason, F14a window, gaps inside a day, time+RAM estimate, already-done check

## v0.22.2 - 2026-12-12

- Certificate fix for downloads (truststore + certifi, CERTIFICATE PROBLEM message); Global data of a year already made - clear notice with two options

## v0.22.1 - 2026-12-11

- Start page with the three choices instead of the start window; Extract a period out of the top bar

## v0.22.0 - 2026-12-11

- Help models with mathematics, Help plots with figure files and CSV data, Results only current station

## v0.21.18 - 2026-12-11

- Reminders M2, M4-M10

## v0.21.17 - 2026-12-10

- L2.6 vs layer-3 check in the C1C convention when C1W is chosen; other-code log line

## v0.21.16 - 2026-12-10

- FR7 / FR8 ROTI figures after Nguyen et al. 2022 (Fig. 8 / Fig. 4) + roti_events table; ROTI days not recomputed for figure options; receiver DCB with GPS C1C or C1W (Station check and P3_04, both values kept)

## v0.21.15 - 2026-12-10

- No previous-station wording on the pages and in the report

## v0.21.14 - 2026-12-09

- Read .crx when Windows blocks hatanaka; station-check summary shows L2.5/L2.8 failures; KIR0 / NGL

## v0.21.13 - 2026-12-09

- 4.7 shows the one-time cache rebuild; cut README preview line dropped; guide updated

## v0.21.12 - 2026-12-09

- Elevation-bin diagnostic (P3_05_E, F05), stale cell caches rebuilt, E4 in the score, TRO1 log leftovers

## v0.21.11 - 2026-12-09

- README of an earlier run is corrected too

## v0.21.10 - 2026-12-07

- Observations written as 0.000 are missing (TRO1 stream files); impossible stored days are computed again

## v0.21.9 - 2026-12-07

- Run summary box (problems, errors, skipped, confidence score), Log buttons, stop on physically impossible days

## v0.21.8 - 2026-12-07

- One naming - steps by their number in the left column (2 Global data, 3 Station check, 4 VTEC products), no 'layer 1/2/3'

## v0.21.7 - 2026-12-06

- Library-version safety (compat module), docs/ENVIRONMENT.md + requirements.txt, Help > Environment; L2.5 log S1-change fix

## v0.21.6 - 2026-12-06

- Pandas 3 compatibility (writable arrays in the cell prelude); library versions in the logs

## v0.21.5 - 2026-12-06

- Layer 2 always leaves a log (station_log.txt with traceback); figure/report failures no longer stop it

## v0.21.4 - 2026-12-06

- Start window - 1 New station, 2 Continue (list of projects), 3 Start clean

## v0.21.3 - 2026-12-06

- Storm analysis log box and storm_log.txt

## v0.21.2 - 2026-12-06

- ROTI out of memory on a full year; station change; no Next after failure

## v0.21.1 - 2026-12-06

- Fixes from the full-year POTS run

## v0.20.7 - 2026-12-05

- Extract a period (figures and CSV files of any span of a finished run, nothing recomputed)

## v0.20.6 - 2026-12-05

- Numbers on every step of the left column, sub-items 4.1-4.7, VTEC products done only with the final product

## v0.20.5 - 2026-12-05

- Running signs, inactive Next/Run while busy, completion banner, period line, keep awake, duplicates explained, reference note ed. 3

## v0.20.4 - 2026-12-04

- Internet needs shown and failures reported; still-running lines; no COTE trace; L1 wording fixes; reference note ed. 2

## v0.20.3 - 2026-12-04

- Global data options and Run button explained on the page

## v0.20.2 - 2026-12-04

- Working Continue on Project 1.1; Global data follows the Project year and folder

## v0.20.1 - 2026-12-04

- Clean new project without traces, storms only after a year, Start page button on every page

## v0.20.0 - 2026-12-03

- Continue / Start clean, mandatory items locked, named run buttons, goals, Results browser

## v0.19.0 - 2026-12-03

- Remaining analyses wired; year-end periods; 00 UT continuity; new header and welcome

## v0.18.0 - 2026-12-03

- Workflow navigation for any station; storm model comparison

## v0.17.0 - 2026-12-03

- Layer 3 for any year; complete quiet days; station ROTI threshold; L2.6 vs M3/M4 check (FO12)

## v0.16.1 - 2026-12-03

- Start page with the three layers; form pages open by click (no locks)

## v0.16.0 - 2026-12-02

- L2.8 P2_02-P2_04 (geometry, slips, calibration) - layer 2 complete

## v0.15.1 - 2026-12-02

- Reference day by Kp; Results lists layer 1/2 reports; drawer explains the form

## v0.15.0 - 2026-12-02

- L2.8 reference-day figures P2_01 for any station; report figure prefix fix

## v0.14.0 - 2026-12-02

- L2.7 decoded-day cache shared by layer 2 and the daily processing; TEC files gzip level 1

## v0.13.3 - 2026-12-02

- L2.6 GPS C1W variant, GLONASS channel fit; L2.5 SNR steps, FO5 median/percentiles

## v0.13.2 - 2026-12-02

- L2.5 lower memory per day, MemoryError retried after freeing memory

## v0.13.1 - 2026-12-02

- L2.6 GLONASS satellite DCB fallback (CODE monthly), per-step diagnostics, P1-C1 source comparison, block labels in FO11

## v0.13.0 - 2026-12-01

- Layer 2 L2.6 receiver DCB (ours vs GIM AUX, per-satellite offsets), FO10, FO11

## v0.12.0 - 2026-12-01

- Layer 2 L2.5 receiver characterisation (SNR, multipath, noise model, per-satellite SNR / 5-min noise); FS finer colour levels

## v0.11.1 - 2026-12-01

- L2.2 visibility only within the recorded hours; L2.4 names satellites tracked while unhealthy; FO1 gap axis

## v0.11.0 - 2026-12-01

- Layer 2 part A - station data checks; drawer grouped by layer

## v0.10.2 - 2026-12-01

- Layer 1 parts recompute when their code changed

## v0.10.1 - 2026-12-01

- L1.5 on the real CODE formats

## v0.10.0 - 2026-11-30

- Layer 1 - satellites and global products of a year

## v0.9.3 - 2026-11-30

- No VEq extrapolation over data gaps; station values and names in P3_03 figures

## v0.9.2 - 2026-11-30

- Hide crx2rnx console windows, Kp-based quiet days, per-day timing log

## v0.9.1 - 2026-11-30

- POTS run fixes - station position in cells (E4), own MW noise model, L, nav flag, ST4 map

## v0.9.0 - 2026-11-30

- New stations - RINEX 3 observations and navigation, station-generic names, nav tables rebuilt or shared

## v0.8.1 - 2026-11-30

- 'What VTEC needs' card at the end of panel 1

## v0.8.0 - 2026-11-30

- Panel 1 = station, data folder search, year and days; IGS station list; red factory reset

## v0.7.1 - 2026-11-30

- Factory reset and settings report (History_settings)

## v0.7.0 - 2026-11-29

- JPG figures, single CSV files of the period, display time range, spike screening in ROTI

## v0.6.2 - 2026-11-29

- Storms of the period (GFZ Kp, NOAA G-scale), all levelled epochs in storm/ROTI, fresh result images

## v0.6.0 - 2026-11-29

- Processing-parameters panel, ROTI of the period, storm check figure

## v0.5.2 - 2026-11-29

- Storm - flagged days not used as quiet days; ROTI step screening and diagnostics

## v0.5.1 - 2026-11-29

- Data check also searches sub-folders (e.g. DCB/DCB_monthy)

## v0.5.0 - 2026-11-29

- Storm tab, satellite analyses, 'replaces / keeps' in panel 8

## v0.4.1 - 2026-11-28

- P3_02 validation figures after the export; safe migration rollback

## v0.4.0 - 2026-11-28

- Wizard panels, one results folder per period, fingerprinted cache, plan before Run, station globe

## v0.3.2 - 2026-11-28

- One clear results layout; ticked figures only; 60-day thresholds

## v0.3.1 - 2026-11-28

- Figures zoomed to the processed period; original P3_01 Cell 3

## v0.3.0 - 2026-11-28

- Whole chain to the final product (part 2)

## v0.2.1 - 2026-11-28

- Station panel with map

## v0.2.0 - 2026-11-28

- Daily processing wired to the original code (part 1)

## v0.1.2 - 2026-11-28

- Locked result files no longer stop a step; desktop-icon button

## v0.1.1 - 2026-11-28

- Redesigned interface, Help page, correct navigation folders
