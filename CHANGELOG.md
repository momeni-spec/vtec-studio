# Changelog

All notable changes to VTEC Studio. Versions follow 0.MINOR.PATCH until the 1.0 release. Details of each
version (problems found, cause, fix) are in [docs/OPERATING_GUIDE.md](docs/OPERATING_GUIDE.md), section 7 and 10.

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
