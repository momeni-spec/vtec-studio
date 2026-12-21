# VTEC Studio - problem codes (all versions up to v0.22.19, 17 December 2026)

Every error, problem, note, skip reason and score cap that VTEC Studio has shown or that was met in testing, with a
short code. Since v0.22.19 the summary box of every run (end-of-run window, log, HTML report) shows the codes: a line
`CODES: PRO-13 · NOTE-02 · CAP-08` under the score, and the code in front of every line
(`x PRO-13 · P3_04_C2 ... -> If you accept: you miss ...`). Use the code when you report something ("YELL: PRO-13"). Full stories of the numbered cases are in
[`OPERATING_GUIDE.md`](OPERATING_GUIDE.md) section 7 (column **OG**).

**Status:** `fixed vX` = cannot happen any more from that version · `handled` = can happen (data, computer), the program
deals with it and says so · `info` = a message to read, nothing wrong · `open` = known, not solved yet.

**Where it appears in the summary box:** 1 Problems · 2 Errors (parts that stopped) · 3 Skipped · 4 Gaps inside days ·
5 Corrections and notes · "How the score is made" (caps).

| Group | Codes | About |
|---|---|---|
| ENV | 01-08 | Python, libraries, installation |
| WIN | 01-02 | Windows security blocks a file or program |
| NET | 01-03 | internet, certificates |
| DAT | 01-13 | the input data (RINEX, positions, days, systems) |
| MEM | 01-05 | memory and time |
| GUI | 01-14 | the program window |
| STA | 01-10 | 3 · Station check |
| PRO | 01-24 | 4 · VTEC products (problems and errors) |
| NOTE | 01-11 | corrections and notes of 4 · VTEC products |
| SKP | 01-08 | skip reasons |
| CAP | 01-10 | score caps |
| STO | 01-04 | 5 · Storm analysis |
| RES | 01-03 | 6 · Results, files |
| SCR | 01-02 | standalone scripts (not the app) |

## ENV - Python, libraries, installation

| Code | What you see | Cause | Status | What to do | OG |
|---|---|---|---|---|---|
| ENV-01 | Program does not start, `ImportError` / `No module named ...` | a library missing or changed while the program ran | handled (check at start, v0.21.7) | `pip install -r requirements.txt`; Help > Environment | 1 |
| ENV-02 | `assignment destination is read-only` (DDM, P3_03_C6) | pandas 3 copy-on-write | fixed v0.21.6 | update | 2 |
| ENV-03 | numpy errors `in1d` / `trapz` | numpy 2.4 removed them (astropy < 8) | fixed v0.21.1 | update | 3 |
| ENV-04 | `DtypeWarning: Columns (6) have mixed types` (P3_03_C6) | cached DDM curves with an empty text column | fixed v0.21.18 | - | 20 |
| ENV-05 | `cannot import name 'Pandas4Warning'` or odd errors after installing something | a library updated while the program was open | handled | close and start again; never install during a run | - |
| ENV-06 | `python` is not recognised (Windows) | Anaconda Python used from a plain cmd window | handled | open Anaconda Prompt | - |
| ENV-07 | Compressed files (`.crx`, `.yyd`) counted as missing | `hatanaka` not installed | handled | `pip install hatanaka` | 13 |
| ENV-08 | `bottleneck` warning with pandas 3 | old bottleneck (< 1.5) | info | results not affected | - |

## WIN - Windows security

| Code | What you see | Cause | Status | What to do | OG |
|---|---|---|---|---|---|
| WIN-01 | `DLL load failed while importing ncompress_core: An Application Control policy has blocked this file` (ONSA 2024: L2.5 on 366 days, L2.8, score 50) | Windows blocks a compiled file of `hatanaka` at import | fixed v0.21.14 (built-in decoder, identical output) | nothing to change in Windows | 17 |
| WIN-02 | `OSError: [WinError 4551] An Application Control policy has blocked this file`; L2.5 STOPPED after 3 days, L2.8 failed, score 35 (SOD3 2024) | `hatanaka` imports, but Windows refuses to START its `crx2rnx.exe` (only `.crx` RINEX 3 files need it) | fixed v0.22.17 (built-in decoder takes over at the first refusal) | update; do not switch Smart App Control off | 49 |

## NET - internet, certificates

| Code | What you see | Cause | Status | What to do | OG |
|---|---|---|---|---|---|
| NET-01 | `CERTIFICATE PROBLEM` / `SSL: CERTIFICATE_VERIFY_FAILED` (Kp of GFZ, IGS metadata) although the browser works | a fresh Windows has not fetched the root certificates | fixed v0.22.2 (truststore, then certifi; never switched off) | `pip install truststore certifi`, restart | 25 |
| NET-02 | `INTERNET INTERRUPTED - could not download ...` | really offline, or the server is down | handled | only L2.8 (Kp) and the IGS lists need internet; the rest works offline | 25 |
| NET-03 | `International Quiet Days not available (...) - the automatic choice is used instead` (storm) | download failed | handled | nothing; or run again online | - |

## DAT - input data

| Code | What you see | Cause | Status | What to do | OG |
|---|---|---|---|---|---|
| DAT-01 | Hundreds of physically impossible days (TRO1: 352) | receiver stream files write `0.000` when L2 is not tracked | fixed v0.21.10 | update; old days recomputed | 4 |
| DAT-02 | Station check counted `0.000` fields as recorded | presence scan looked for a non-blank field | fixed v0.21.18 | - | 24 |
| DAT-03 | Station position `nan` / not found (PROBLEM, score at most 64) | no APPROX POSITION XYZ in the header and no profile | handled (v0.21.11) | check the header | 12 |
| DAT-04 | A day taken from the wrong station | another station's files in the same folder | handled | one station per data folder | 14 |
| DAT-05 | "Station is not an IGS station" for a code you know | letter O for digit 0 (KIRO / KIR0), or non-IGS station | fixed v0.21.14 ("Did you mean KIR0?", NGL list) | choosing the data folder always works | 18 |
| DAT-06 | `N of M days have no observation file (DOY ...)` | days missing at the source | info (v0.22.9: not counted in the score) | nothing; or add the files | 38 |
| DAT-07 | `L2.1 gaps inside the day` / summary part 4 `not supported by data hh:mm-hh:mm` (SOD3 DOY 109, 110, 309, 310); log `README and level terms: mean (VEq - GIM) without the hours that have no data: ...` | receiver or file outages inside a day | info (v0.22.3); label fix v0.22.8; v0.22.27: the README / level-term / daily-summary offsets no longer include the extrapolated hours (NYAL 2024: +4.22 -> about +1.9) | nothing: VEq left empty there, never extrapolated | 29, 34, 59 |
| DAT-08 | Times of older data off by a few seconds in UT | GPS - UTC was 18 s everywhere | fixed v0.22.8 (leap-second table) | - | 36 |
| DAT-09 | Station without GLONASS: `KeyError: 'GmR_veq_rms_mslm'`, 15 steps skipped (COTE 2014) | GPS-only data | fixed v0.22.10 (note "GPS only") | - | 39 |
| DAT-10 | Satellite systems chosen without knowing what the files hold | no count of the systems in the files | fixed v0.22.13 (tick boxes with a count) | tick what the files hold | 43 |
| DAT-11 | Every day read again (hours) although nothing changed | external data drive with another drive letter: the files count as new | handled | keep the same drive letter | - |
| DAT-12 | `satellites with L1 only: G11, R04, ...` (L2.3); `R06 R10 R23 never in the fit` | satellites without a second frequency in the file | info | nothing: no TEC from one frequency | - |
| DAT-13 | `nav flag: N days had only satellites declared unhealthy ... - not flagged`; `G01 DOY 001-102 ... without a usable ephemeris` (L2.4) | satellites unhealthy or without broadcast records | info | nothing: they are left out | - |

## MEM - memory and time

| Code | What you see | Cause | Status | What to do | OG |
|---|---|---|---|---|---|
| MEM-01 | ROTI step out of memory | full year at once | fixed v0.21.2 | 16 GB RAM recommended | 11 |
| MEM-02 | `MemoryError`, `ParserError ... out of memory`, step ends with code `3221225477`, `!! OUT OF MEMORY ... Restarting the step` (ONS1 2024); a step that finished with out-of-memory lines is listed under ERRORS (at most 84; NYAL 2024 P3_05_C2 was capped at 64 before v0.22.27) | no free RAM (NYAL: 1.7 GB of 15.8 GB free at the start) | handled v0.22.3 (restart up to 3 times, finished days kept); v0.22.27 score | close other programs, restart the app before a long run; run again (only the affected steps run) | 27, 61 |
| MEM-03 | `NOT ENOUGH FREE RAM: close other programs first` next to Run (SOD3: 0.9 GB free of 7.8) | little free RAM at the start | info | close programs before long runs | - |
| MEM-04 | Long silence before a step ends | big inputs (4.5 check of a year, P3_03_S ~20 min, ROTI figures) | info | wait; the log shows progress | 15 |
| MEM-05 | L2.1 reads 366 days in 4 h (SOD3, 30-s RINEX 3) | pure-Python CRINEX scan | open (N2 speed) | wait once; later runs use the cache | - |

## GUI - the program window

| Code | What you see | Cause | Status | What to do | OG |
|---|---|---|---|---|---|
| GUI-01 | Results of another station's position or GIM folder (TRO1: COTE frame) | Project page changed during a run | fixed v0.21.11 (frozen settings per run) | - | 6 |
| GUI-02 | "Prepare these days" changed the period without asking | - | fixed v0.21.18 (dialog) | - | 22 |
| GUI-03 | Unsure whether 2 · Global data must run again for a new station | it depends only on the year | fixed v0.22.2 ("Already made for <year>") | Use it | 26 |
| GUI-04 | Not sure whether a step must run again | - | fixed v0.22.3 (green / amber box, time and RAM estimate) | read the box | 30 |
| GUI-05 | "Go to its steps" opened 6 · Results | - | fixed v0.22.8 | - | 37 |
| GUI-06 | Results figures small and irregular | wrapping rows | fixed v0.22.12 (one per row) | - | 42 |
| GUI-07 | Log of an earlier run after New station / Continue / Start clean | log replayed from memory | fixed v0.22.13 | - | 44 |
| GUI-08 | No Stop button in the storm analysis / extract | not built | fixed v0.22.13 | press Stop | 45 |
| GUI-09 | Second run with other settings mixed or replaced the first | one cache per station-year | fixed v0.22.14 (cache per configuration; keep / replace / cancel) | choose in the dialog | 46 |
| GUI-10 | "Connection lost. Trying to reconnect..." when changing pages | page built slowly | fixed v0.22.16 ("Working - please wait", 30 s) | wait | 48 |
| GUI-11 | A layer's black log shows an earlier run when the layer is opened | pages are kept | fixed v0.22.18 (empty when opened) | earlier logs: Log button | 50a |
| GUI-12 | Two Run buttons; the amber box's button active during a run; unclear whether the box is about the present run | the box had its own buttons | fixed v0.22.18 (box = earlier result, information only) | - | 50b |
| GUI-13 | "N ticked, M saved" differ | figures not in the list | fixed v0.21.12 | - | 10 |
| GUI-14 | A new step (e.g. P3_05_E) did not run in an existing project; log "not made ... F05" | new steps are not ticked in old projects | handled | tick it in 4.1 Analyses | 16 |

## STA - 3 · Station check

| Code | What you see | Cause | Status | What to do | OG |
|---|---|---|---|---|---|
| STA-01 | `L2.5 STOPPED: the same error on DOY 001, 002, 003 - every day would fail the same way` | one cause for every day (usually WIN-01 / WIN-02) | handled v0.21.14 | read the hint after `->` | 17, 49 |
| STA-02 | `L2.5: N day(s) could not be decoded (first DOY ...)` | broken or unusual files on some days | handled | check those files | - |
| STA-03 | `Receiver DCB differs from the GIM's by X ns` (> 2 ns) | receiver change, wrong code choice (C1C / C1W), or a real difference | handled | check L2.1 receiver changes and the L2.6 code choice | - |
| STA-04 | `Reference day: calibrated VTEC - GIM = X TECU` (> 4) | disturbed reference day or position | handled | choose another reference DOY in L2.8 | - |
| STA-05 | `L2.8 reference day: failed - ...` | usually WIN-01 / WIN-02 or no Kp (NET) | handled | read the hint | 17, 49 |
| STA-06 | `internet downloads failed: ...` | NET-01 / NET-02 | handled | see NET | 25 |
| STA-07 | `L2.x: missing days ...` | a part could not read some days | handled | check those days' files | - |
| STA-08 | Receiver DCB 15 / 25: `estimated; station not in the GIM AUX block (no external check)` | the station is not one of the GIM stations | info | nothing | - |
| STA-09 | `full report failed - a plain report was written` | figure or table problem in the report | handled | send the log | - |
| STA-10 | `the same error ...` line cut at 220 characters | the message is long | info | Open log for the whole line | - |

## PRO - 4 · VTEC products: problems and errors

| Code | What you see | Cause | Status | What to do | OG |
|---|---|---|---|---|---|
| PRO-01 | Run stops after 10 impossible days in a row | protection against hours of wrong results | handled v0.21.9 | read the log: format, signals or position | 5 |
| PRO-02 | `N of M processed days have a physically impossible VEq ...` (CAP-01 if > 10 %) | daily processing failed on those days | handled | see DAT-01, DAT-03 | 4 |
| PRO-03 | `The product differs from the CODE GIM by X TECU` (> 5) | wrong position, receiver DCB, or extreme region | handled | check position and STA-03 | - |
| PRO-04 | `N of M days carry a quality flag (P3_01 Cell 3)` (> 50 %) | many disturbed / auroral days | info | read the flag reasons (P3_01_C3) | - |
| PRO-05 | `N day(s) of the daily processing stopped with an error (DOY ...: ...)` | per-day errors | handled | read the messages | - |
| PRO-06 | `N of M processed days have NO final VTEC product (DOY ...)` (CAP-02 / CAP-03) | M4 or the export stopped (e.g. MEM-02) | fixed v0.22.3 (was hidden) | run 4 again: finished days are kept | 28 |
| PRO-07 | `a year table was made from fewer days than the product has` (F19b only some months, CAP-03) | P3_03 C4-C6 caches not rebuilt | fixed v0.22.5 | run 4 again | 32 |
| PRO-08 | `M4 not usable on N day(s) (DOY ...)` (CAP-04 / CAP-02) | M4 VEq outside -5 ... 250 TECU or significantly negative | handled | read day_health.csv; see PRO-10, NOTE-01 | 31, 47 |
| PRO-09 | M3 not usable on more than 10 % of the days (CAP-03) | strongly disturbed period | handled | use M4 | - |
| PRO-10 | `M4 had no bias reference on N day(s) ... M4 = the free M3` (CAP-07 / CAP-03); before v0.22.15 silent (KIR0: 29 days) | fewer than 10 unflagged days per satellite in DOY +-15 | fixed v0.22.15 (wider window, NOTE-02) | - | 47 |
| PRO-11 | `E4 implausible, |E4 - VEq| X TECU` (CAP-05) | stale E4 files (TRO1) or a corrupt arc (WTZZ DOY 109) | fixed v0.21.12 / v0.22.4 | - | 7, 31 |
| PRO-12 | `Station position not found` (CAP-06) | see DAT-03 | handled | - | 12 |
| PRO-13 | `P3_04_C2 ...: no bias file of 4 · VTEC products for these days` (SOD3, YELL 2024 with elevation mask 20; score 84) | P3_04_C2 read only the default daily cache; non-default settings have their own (N10) | fixed v0.22.19 | update, run 4 again (only P3_04_C2 runs) | 51 |
| PRO-14 | `drop_corrupt_m3() missing 2 required positional arguments` (P3_04_C2) | step marker on the wrong function | fixed v0.22.10 | - | 40 |
| PRO-15 | `KeyError: 'GmR_veq_rms_mslm'` (P3_01_C3) | GPS-only station | fixed v0.22.10 | - | 39 |
| PRO-16 | P3_02_C2 `Regression FAILED` (section 1) | M3 re-fit differs from the stored M3 | handled (never seen) | send the log | - |
| PRO-17 | `!! OUT OF MEMORY` in M4 / GIM comparison / export | see MEM-02 | handled v0.22.3 | - | 27 |
| PRO-18 | `[WARN] M4 does not remove the level noise` although M4 works (KIR0: r +0.41, slope 0.10) | rule of the original cell (|r| only) | fixed v0.22.16 (|r| < 0.3 or |slope| < 0.15) | - | - |
| PRO-19 | Height study (P3_05) shows results of an earlier position or recomputed days | caches checked the heights only | fixed v0.22.7 | - | 33 |
| PRO-20 | P3_05: empty `H_cross_mean_km` on some sample days | no zero crossing in the height grid - not a failure | fixed v0.21.18 (`H_cross_note`) | read the note | 19 |
| PRO-21 | P3_02 Cell 1 verdict "MIXED" although M4 works (WTZZ) | a corrupt arc in the mean | fixed v0.22.8 | - | 35 |
| PRO-22 | "COTE" in file names or README of another station | heritage of the original study | fixed v0.21.11-0.21.12 (notes `[note of the original study]` kept on purpose) | - | 8 |
| PRO-23 | Missing day inside the quiet window of F14a | window not checked | fixed v0.21.11 | - | 9 |
| PRO-25 | 358 of 359 days flagged `detector:levelled`; M4 = M3 (1 reference day) (VARS 2024) | fixed 95 % levelled rule of the original station | fixed v0.22.21 (station-relative threshold, NOTE-12) | update, run 4 again | 52 |
| PRO-26 | "day-health table not made: TypeError: sequence item ... float found" | pandas 3 NaN arc id | fixed v0.22.21 | update, run 4 again | 53 |
| PRO-27 | M4 not usable on a day where (almost) every satellite was left out as corrupt (VARS DOY 326: 49 satellites, 3 left) | a day-wide shift of the M3 biases read as satellite faults | fixed v0.22.22 | update, run 4 again | 54 |
| ERR-15 | `P3_03_C2 ... no attribute 'axis'` or `P3_03_H ... not (24, 0)` with a one-day period | every day flagged / no quiet reference | fixed v0.22.23 | update, run 4 again | 55 |
| PRO-99 / ERR-99 | A problem / error line whose text is not in this list yet | new message | open | send the log (the code is then added here) | - |
| PRO-24 | Score 84 because a secondary model (M3) failed on one day (WTZZ DOY 352) | any model counted | fixed v0.22.9 (only M4 / E4 are problems; M3 / M0 a note, NOTE-06) | - | 38 |

## NOTE - corrections and notes (part 5 of the box; nothing wrong, the program did it and says so)

| Code | What you see | Meaning | Since | OG |
|---|---|---|---|---|
| NOTE-01 | `!! CORRUPT ARC DOY d Rnn_xxxx ... removed from M4 / E4 of that day (M3 unchanged)` (WTZZ DOY 109 R19, SOD3 DOY 235 R04) | one broken arc; listed in corrupt_arcs_<year>.csv | v0.22.4 | 31, 35 |
| NOTE-02 | `M4 bias reference from a wider window (DOY +-30 / +-45 ...) on N day(s)` (KIR0 69, SOD3 66, YELL 69) | many flagged days (auroral, NOTE-10); same receiver segment, nothing removed | v0.22.15 | 47 |
| NOTE-03 | `iterative M4 (prior conflict): ... satellite-day(s) left out - DOY d Rnn` (SOD3 DOY 323 R09) | one satellite far from its prior | v0.22.11 | 41 |
| NOTE-04 | `receiver-bias steps: ...` / `rx_steps_<year>.csv` | a step of the receiver bias (e.g. new receiver); the 31-day window stops there | v0.22.11 | 41 |
| NOTE-05 | `negative VEq M4 (never clipped; neg_flag per epoch): N day(s) ... significantly negative` | consistent with zero when not significant; values never clipped | v0.22.11 | 41 |
| NOTE-06 | `M3 not usable on N day(s) (DOY ...) - use M4` / `M0 not usable ...` (SOD3 DOY 304 309 312 332; YELL M0 DOY 320) | a secondary model fails on a disturbed day; M4 is fine | v0.22.9 | 38 |
| NOTE-07 | `VEq left empty where the day has no observations (no extrapolation)` | see DAT-07 | v0.22.3 | 29 |
| NOTE-08 | `GPS only: no GLONASS observation was fitted on any processed day` | see DAT-09 | v0.22.10 | 39 |
| NOTE-09 | `N days are no longer flagged (GmR RMS between 3 and 5 TECU ...)` | the flag limit is 5 TECU | - | - |
| NOTE-10 | Many days flagged `fit:GPS-vs-GLONASS`, level offsets (KIR0 112, SOD3 116, YELL 124 days) | single-station level degeneracy on days with auroral structure (not hardware, not CODE DCBs; N11c) | info | - |
| NOTE-11 | Monthly M4 - GIM about -3 to -4 TECU in Sep-Dec (KIR0, SOD3; YELL only -0.4 to -2.4) | open: CODE GIM at European auroral latitudes in autumn? (N13) | open | - |
| NOTE-12 | "levelled-share flag ADAPTED to the station: ..." | the fixed 95 % would flag more than half of the days | info (v0.22.21) | - |
| NOTE-13 | "the daily processing (M3) of N day(s) was physically impossible ...; M4 was rebuilt without the corrupt arcs and is plausible" | one impossible arc broke the M3 fit; M4 without it is fine | use M4 on these days (v0.22.22) | - | 54 |
| NOTE-14 | "Fig 14b: every day of the period is flagged - the seasonal curves use the flagged days" / "FH2 not drawn: no hour has a quiet reference" | one-day or fully flagged period | info (v0.22.23) | process more days | 55 |
| NOTE-15 | "SHORT PERIOD (N days): the daily product is complete; ... needs >= k days" | the period is shorter than 31 days | info (v0.22.24) | about +-15 days around the days of interest | 56 |
| NOTE-16 | "M4 had no bias reference on N day(s) ... - expected: the period has N day(s), M4 needs >= 10 unflagged days per satellite" | period shorter than 10 days | info (v0.22.24; PRO-10 for longer periods) | more days | 56 |
| NOTE-17 | "N of N days carry a quality flag (P3_01 Cell 3) - with fewer than 10 days the flags are not scored" | period shorter than 10 days | info (v0.22.24; PRO-04 for longer periods) | more days | 56 |
| NOTE-18 | "M4 bias reference included N neighbouring day(s) from the daily cache (...; reference only ...)" | a short period inside days processed earlier (same settings) | info (v0.22.25, option m4_context of P3_02_C2) | - | 57 |

| NOTE-99 | A note whose text is not in this list yet | new message | - | - |

## SKP - skip reasons

| Code | What you see | Meaning | What to do | OG |
|---|---|---|---|---|
| SKP-01 | `skipped: needs <step>` | a step it depends on stopped | fix the first error; run again | - |
| SKP-02 | `not wired yet in this version - skipped` | the step exists in the catalogue but has no code yet | - | - |
| SKP-03 | `not available for these data - ...` | the data cannot give it (e.g. no GLONASS) | - | 39 |
| SKP-04 | `Fig 3b skipped: no other GIM centre found`, `IGS ... folder not found - skipped` | no IONEX files of IGS / JPL / UPC / ESA | optional: put them in `GIM_other\<centre>` | - |
| SKP-05 | `GLONASS episodes: no episode list for this station and period - section skipped` | the list belongs to the original study | nothing | - |
| SKP-06 | A ticked step does not run | not ticked in an old project | see GUI-14 | 16 |
| SKP-07 | `P1.03 table ... not used (file not found)` | optional table of the original study | nothing | - |
| SKP-08 | Station check `L2.x ... skipped` | the part was not ticked or its input is missing | tick it / see the hint | - |
| SKP-99 | A skip reason not in this list yet | new message | send the log | - |

## CAP - score caps ("How the score is made")

| Code | Cap | When | Since |
|---|---|---|---|
| CAP-01 | 20 | more than 10 % of the processed days physically impossible (PRO-02) | v0.21.9 |
| CAP-02 | 45 | more than 10 % of the days without a final product (PRO-06) or M4 not usable on > 10 % (PRO-08) | v0.22.3 / v0.22.4 |
| CAP-03 | 74 | some days without a final product, a stale year table (PRO-07), M3 not usable on > 10 %, or M4 without reference on > 10 % | v0.22.3-v0.22.15 |
| CAP-04 | 84 | M4 not usable on some days (up to 10 %) | v0.22.4 |
| CAP-05 | 74 | E4 itself implausible (PRO-11) | v0.21.12 |
| CAP-06 | 64 | station position not found (PRO-12) | v0.21.11 |
| CAP-07 | 94 | M4 without bias reference on some days (up to 10 %) | v0.22.15 |
| CAP-08 | 84 | **any part stopped with an error** - read "If you accept: you miss ..." after the error (v0.22.19) | v0.21.9 |
| CAP-09 | station check: completion 15 / 30 | finished with errors | v0.21.14 |
| CAP-10 | station check: receiver DCB 0 / 25, reference day 0 / 25 | L2.5 / L2.8 failed | v0.21.14 |

## STO - 5 · Storm analysis

| Code | What you see | Cause | Status | OG |
|---|---|---|---|---|
| STO-01 | A second analysis of the same date replaced the first | one folder per date | fixed v0.21.18 (`<date>_2`, ...) | 21 |
| STO-02 | Storm window day "missing" | no final product that day (PRO-06) | handled v0.22.3 (says why and what to do) | 28 |
| STO-03 | Quiet days or Kp not available | NET-02 / NET-03 | handled | - |
| STO-04 | Smooth models empty in hours without data | DAT-07 | info | 29 |
| STO-05 | "no quiet day available: dVTEC is not computed (...)" | all candidates flagged, incomplete or not processed - the reason is in the line | give quiet days yourself, or fix the flags (52) | info | 52 |
| STO-06 | Every storm window day "missing" with "the export (P3_03_C1) did not write them" (MET3 2023: the 2024 folder stayed selected) | the results folder of another year was selected | fixed v0.22.27 (the folder follows the storm date; "this results folder (...) holds 2024, the storm window is in 2023: choose ...") | 60 |

## RES - 6 · Results and files

| Code | What you see | Cause | Status | OG |
|---|---|---|---|---|
| RES-01 | Empty band between the "Data:" line and the figure title (ST1) | data line at the top | fixed v0.21.18 | 23 |
| RES-02 | `... more rows than Excel can open (1048576); use Python / pandas or the wide file` (E4_30s, satellites_long) | a year of 30-s rows | info | - |
| RES-03 | No `<SITE>_<year>_DOY..` folder after 3 · Station check | normal: made by 4 · VTEC products | info | - |

## SCR - standalone scripts (Project `claude/scripts/`, never part of the app)

| Code | What you see | Cause | Status |
|---|---|---|---|
| SCR-01 | `plot_veq_models.py`: x label "time (UTC)-2024" on a 2023 figure | year written as a fixed text | fixed v2.1 (16 Dec 2026) |
| SCR-02 | `SAVE_FOLDER is inside the app's results folder - choose another folder` | protection: scripts never write into the results | by design |

## Operating guide problem number -> code

| OG | Code | OG | Code | OG | Code | OG | Code |
|---|---|---|---|---|---|---|---|
| 1 | ENV-01 | 14 | DAT-04 | 27 | MEM-02 | 40 | PRO-14 |
| 2 | ENV-02 | 15 | MEM-04 | 28 | PRO-06 | 41 | NOTE-05 |
| 3 | ENV-03 | 16 | GUI-14 | 29 | DAT-07 | 42 | GUI-06 |
| 4 | DAT-01 | 17 | WIN-01 | 30 | GUI-04 | 43 | DAT-10 |
| 5 | PRO-01 | 18 | DAT-05 | 31 | NOTE-01 | 44 | GUI-07 |
| 6 | GUI-01 | 19 | PRO-20 | 32 | PRO-07 | 45 | GUI-08 |
| 7 | PRO-11 | 20 | ENV-04 | 33 | PRO-19 | 46 | GUI-09 |
| 8 | PRO-22 | 21 | STO-01 | 34 | DAT-07 | 47 | PRO-10 |
| 9 | PRO-23 | 22 | GUI-02 | 35 | PRO-21 | 48 | GUI-10 |
| 10 | GUI-13 | 23 | RES-01 | 36 | DAT-08 | 49 | WIN-02 |
| 11 | MEM-01 | 24 | DAT-02 | 37 | GUI-05 | 50 | GUI-11, GUI-12 |
| 12 | DAT-03 | 25 | NET-01 | 38 | PRO-24 | 51 | PRO-13 |
| 13 | ENV-07 | 26 | GUI-03 | 39 | DAT-09 | 52 | PRO-25, STO-05 |
| | | | | | | 53 | PRO-26 |
| | | | | | | 54 | PRO-27, NOTE-13 |
| | | | | | | 55 | ERR-15, NOTE-14 |
| | | | | | | 56 | NOTE-15, NOTE-16, NOTE-17 |
| | | | | | | 57 | NOTE-18 |
| | | | | | | 58 | NOTE-18 |
| | | | | | | 59 | DAT-07 |
| | | | | | | 60 | STO-06 |
| | | | | | | 61 | MEM-02 |

New problems get the next free code of their group; this file, the Operating guide (section 7) and the README
troubleshooting table are updated in the same version.
