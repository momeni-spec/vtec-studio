<div align="center">

# VTEC Studio

**Calibrated ionospheric TEC from any GNSS station - step by step, with no black boxes.**

[![Licence: GPL v3](https://img.shields.io/badge/licence-GPL--3.0--or--later-blue.svg)](LICENSE)
![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB.svg)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-lightgrey.svg)
![Version](https://img.shields.io/badge/version-0.22.27-green.svg)
![GNSS](https://img.shields.io/badge/GNSS-GPS%20%2B%20GLONASS-orange.svg)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25488941.svg)](https://doi.org/10.5281/zenodo.25488941)
[![Tests](https://github.com/momeni-spec/vtec-studio/actions/workflows/tests.yml/badge.svg)](https://github.com/momeni-spec/vtec-studio/actions/workflows/tests.yml)

<img src="docs/images/start_page.png" alt="VTEC Studio start page" width="820">

</div>

VTEC Studio is a desktop application that turns the RINEX observation files of a single GNSS station into
**calibrated slant and vertical total electron content (STEC / VTEC)**, validates the result against the CODE
global ionosphere maps (GIM), and analyses it: irregularities (ROT / ROTI), geomagnetic storms against quiet
reference days, and diurnal maxima. It works for **any station and any year**, and every intermediate quantity - arcs,
cycle slips, levelling, satellite and receiver biases, mapping, uncertainties - is written to disk, plotted and
explained.

It grew out of a full-year single-station study and keeps that study's validated code unchanged: the original
processing modules and notebook cells run inside the application, so results stay reproducible against the
reference implementation.

---

## Contents
- [Highlights](#highlights)
- [Scientific methods](#scientific-methods)
- [Workflow](#workflow)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Input data](#input-data)
- [Outputs](#outputs)
- [Quality control and confidence score](#quality-control-and-confidence-score)
- [Troubleshooting: common errors and what to do](#troubleshooting-common-errors-and-what-to-do)
- [Validation status](#validation-status)
- [Limitations](#limitations)
- [Documentation](#documentation)
- [Citing VTEC Studio](#citing-vtec-studio)
- [Contributing](#contributing)
- [Licence](#licence)
- [Author and contact](#author-and-contact)
- [Acknowledgements](#acknowledgements)

## Highlights

- **Any station, any year** - choose a station by its 4-character code or on a globe of 514 IGS stations; the
  position, receiver and signals are read from the RINEX headers.
- **RINEX 2, 3 and 4** - plain, Hatanaka-compressed (`.crx`, `.yyd`, built-in decoder) and gzip / Unix-compressed;
  mixed formats in one folder; GPS and GLONASS (FDMA channels from the navigation data).
- **Four VTEC models, side by side** - M0 (PyTECGg calibration), M3 (daily spline surface + satellite biases),
  M4 (M3 with each satellite bias tied to a running 31-day reference) and E4 (epoch-wise 30-s VTEC for storms); two
  mapping geometries (modified single-layer MSLM and a 350-km thin shell).
- **Validation against the CODE GIM** - daily offsets, RMS, level-noise diagnosis, effective shell-height scan.
- **Station characterisation** - tracking, signals, SNR, multipath, a station noise model, receiver DCB (checked
  against the GIM AUX block when available) and reference-day figures, before any VTEC is computed.
- **Space-weather analyses** - ROT / ROTI of the period (with event tables), storm analysis against quiet days
  (Kp-based, International Quiet Days or a 27-day median), double-maximum (DDM) occurrence.
- **Honest results** - every run ends with problems / errors / skipped parts and a confidence score whose caps always
  state their reason; days that a model cannot represent are named, not hidden.
- **Reuse instead of recompute** - fingerprinted caches; the plan page shows what will be reused, computed or
  recomputed, and why; time and memory are estimated before each run.
- **Fully documented in the app** - Help pages with the complete mathematics of every model, every figure with the
  CSV files it is drawn from, and a glossary.

<p align="center"><img src="docs/images/help_models.png" alt="Help: models and mathematics" width="760"></p>

## Scientific methods

All models start from the same levelled slant TEC and differ in how instrumental biases are separated from the
ionosphere and how VTEC is represented in space and time.

| Step / model | What it does |
|---|---|
| Observables | Geometry-free carrier phase and code combinations, scaled to TECU; GLONASS frequencies from the channel number of each slot. |
| Arcs and cycle slips | Adaptive detector: Melbourne-Wübbena wide-lane step tested against a station noise model, geometry-free step tested against the local ionospheric activity; repair when resolvable, otherwise a new arc. |
| Levelling | Carrier-to-code levelling per arc; satellite and receiver code biases from CODE products. |
| **M0** | Calibration with PyTECGg (reference implementation). |
| **M3** | Daily least-squares fit: spline surface of the equivalent vertical TEC (VEq) in time and IPP position, one bias per satellite, arc levelling errors, outlier rule. |
| **M4** | M3 plus a Gaussian prior on every satellite bias: the clipped mean of its daily M3 biases over DOY-15 ... DOY+15. Removes the day-to-day wander of the common (receiver) level. Clear corrupt arcs are removed before the fit. |
| **E4** | Epoch-wise VEq every 30 s with the M4 biases fixed - resolves storm-time structures that the smooth daily fit and the GIM average out. |
| Mapping | MSLM (modified single-layer model) and 350-km thin shell; effective shell height scanned against the GIM. |
| ROT / ROTI | Rate of TEC and its 5-min standard deviation from the carrier phase, with step and spike screening. |
| Reference | CODE final GIM interpolated to the station; daily offsets, RMS and level statistics. |

The full derivations, assumptions and a table of approximations are in **Help > Models** and in
[`docs/reference/VTEC_Studio_Reference_Note.pdf`](docs/reference/VTEC_Studio_Reference_Note.pdf).

## Workflow

```mermaid
flowchart LR
    A["1 · Project<br/>station, data folder,<br/>year and days"] --> B["2 · Global data<br/>orbits, satellite health,<br/>GLONASS channels, DCB, GIM<br/>(once per year)"]
    B --> C["3 · Station check<br/>gaps, tracking, signals,<br/>SNR, multipath, noise model,<br/>receiver DCB, reference day"]
    C --> D["4 · VTEC products<br/>M0 · M3 · M4 · E4<br/>GIM validation, final files,<br/>ROTI, figures"]
    D --> E["5 · Storm analysis<br/>storm vs quiet days,<br/>models, E4, ROTI"]
    D --> F["6 · Results<br/>reports, figures,<br/>CSV files, extract a period"]
    E --> F
```

## Installation

**Requirements:** Python 3.13 (tested), Windows 10/11 or Linux, 8 GB RAM (16 GB recommended for full years), a few GB
of disk per station-year.

```bash
git clone https://github.com/momeni-spec/vtec-studio.git
cd vtec-studio
python -m pip install -r requirements.txt
```

Without git: **Code > Download ZIP**, unzip, and run the `pip` line inside the folder. A virtual environment is
recommended but not required. Every library, its role, the tested versions and what happens without it are listed
in [`docs/ENVIRONMENT.md`](docs/ENVIRONMENT.md); in the program, **Help > Environment** shows what your computer has.

**Before the first run - a short checklist** (each point comes from a real problem met in testing):

- **Give VTEC Studio its own Python environment** (`python -m venv vtec_env` or `conda create -n vtec python=3.13`), so that
  no other program changes its libraries. **Never install or update a library while VTEC Studio is running** - close
  it, install, start it again.
- **Anaconda users:** run every command in **Anaconda Prompt**; in a plain `cmd` window `python` may not be found.
- **Fresh Windows / company network:** `pip install truststore certifi` once, so that downloads (Kp, IGS metadata)
  can check the server certificates.
- **Windows security (Smart App Control / App Control):** nothing to change. If Windows blocks a compiled helper of
  a library, VTEC Studio switches to its built-in code (same results, slower) and says so in the log. Do **not**
  switch Smart App Control to Off for VTEC Studio - Windows allows it back on only after a reset.
- **Data on an external drive** is fine (the program only reads the data folder); keep the **same drive letter**
  every time, or the program treats the files as new and reads them again (a full year of 30-s data can take hours).
  Keep the results folder on the internal disk.
- **Memory and disk:** 16 GB RAM for a full year; close other large programs during a run; about 10 GB free disk
  per station-year.

## Quick start

```bash
python -m vtecstudio              # desktop window (or the web browser)
python -m vtecstudio --browser    # always in the web browser
python make_desktop_shortcut.py   # once, Windows: a desktop icon
```

1. **Start page > New station** - type the station code (e.g. `POTS`) or click it on the globe.
2. **1 · Project** - choose the data folder (searched with all its sub-folders), the year and days, and a results
   folder.
3. **2 · Global data** - run once per year (shared by all stations of that year).
4. **3 · Station check** - read its report; it tells you whether the data are fit for VTEC.
5. **4 · VTEC products** - choose analyses, plots and models; **4.7 Plan and run** shows what will be computed; press
   Run.
6. **5 · Storm analysis** - click a storm of the period (two interactive panels: every model with ROTI, and VTEC +
   ROTI with the Kp bars of the same hours); **6 · Results** - every report, figure and CSV file.

<p align="center"><img src="docs/images/project_page.png" alt="Project page with the station globe" width="760"></p>

## Input data

One data folder per station; the program only reads it.

| Data | File names recognised | Per |
|---|---|---|
| Observations | RINEX 2 `sssdddf.yyo` / `.yyd`; RINEX 3/4 long names `.rnx` / `.crx` (+ `.gz`, `.Z`) | day |
| GPS navigation | `brdcddd0.yyn`, `*_MN.*`, `*_GN.*` | day |
| GLONASS navigation | `brdcddd0.yyg`, `*_MN.*`, `*_RN.*` | day |
| CODE GIM | `COD0OPSFIN_yyyyddd0000_01D_01H_GIM.INX(.gz)`, `codgddd0.yyi(.Z)` | day |
| CODE DCB / OSB | `P1P2yymm.DCB`, `P1C1yymm.DCB`, `*_OSB.BIA` | month / day |

Missing days are allowed and reported; no model fills a missing day. Details and common pitfalls:
[`docs/OPERATING_GUIDE.md`](docs/OPERATING_GUIDE.md) (sections 4 and 7).

## Outputs

For each station and period, `<SITE>_<year>_DOY<a>-<b>/outputs/`:

- `FINAL/` - one file per day: per-satellite STEC / VTEC with IPP, elevation and uncertainties
  (`<SITE>_<YYYYDDD>_vtec.csv.gz`) and the 5-min VEq of every model (`<SITE>_<YYYYDDD>_veq.csv`); `HIGHRATE/` - E4
  every 30 s; a README explains every column; `day_health.csv` judges every model on every day.
- `FINAL/SINGLE/` - single CSV files for the whole period (all models, E4, satellites).
- `FIGURES/` - every selected figure (JPG / PNG / PDF, chosen dpi), each labelled with its data source.
- `ROTI/`, `STORM/<date>/`, and the intermediate tables of every step.
- `runs/<date_time>/` - the frozen settings, the plan, the full log and the summary of each run; an HTML report.

## Quality control and confidence score

Each step ends with a summary: **problems** (results that look wrong), **errors** (parts that stopped), **skipped**
parts, and a **confidence score** (completion, physical plausibility, agreement with the GIM, quality flags). Caps
always state their reason - for example days without a final product, a model that is not usable on some days, or a
year table made from fewer days than the product. Every problem found in testing has become an automatic check and a
regression test (`tests/`).

## Troubleshooting: common errors and what to do

Every step ends with a summary box and writes a log (`station_log.txt`, `run_log.txt`). The first line of each log
(`versions: ...`) shows the program and library versions - include it when you report a problem. The complete list of
problems met in testing, their cause and the version that fixed them is in
[`docs/OPERATING_GUIDE.md`](docs/OPERATING_GUIDE.md), section 7.
Every message has a short code (e.g. `WIN-02`, `PRO-13`) in
[`docs/PROBLEM_CODES.md`](docs/PROBLEM_CODES.md) - all errors, problems, notes, skip reasons and score caps of all
versions on one page. Since v0.22.19 the end-of-run window, the log and the report show these codes for every line
(`x PRO-13 · P3_04_C2 ... -> If you accept: you miss ...`); quote the code when you report a problem.

| What you see | Cause | What to do |
|---|---|---|
| The program does not start: `ImportError`, `No module named ...` | a library is missing, or was changed while the program ran | `pip install -r requirements.txt` in the program's environment, then start again; **Help > Environment** lists what is missing |
| `cannot import name 'Pandas4Warning'` or other errors right after installing something | a library was updated while VTEC Studio was open | close the program and start it again |
| `python` is not recognised (Windows) | Python of Anaconda used from a plain `cmd` window | open **Anaconda Prompt** (or activate your environment) and run the command there |
| `DLL load failed ... An Application Control policy has blocked this file` or `OSError: [WinError 4551]` (3 · Station check: L2.5 / L2.8 stopped, low score) | Windows Smart App Control / App Control refuses a compiled file or the `crx2rnx` program of the `hatanaka` library (used for `.crx` files) - the computer, not the data | update to **v0.22.17 or later**: the built-in decoder takes over automatically (identical output); run the step again. Nothing to change in Windows |
| `SSL: CERTIFICATE_VERIFY_FAILED`, "INTERNET INTERRUPTED" although the browser works | the computer lacks the servers' root certificates | `pip install truststore certifi`, restart the program; the computations themselves work offline |
| Compressed files (`.crx`, `.yyd`) counted as missing days | `hatanaka` not installed | `pip install hatanaka` |
| Days missing or taken from the wrong station | observation files in several folders, or files of another station in the same folder | one station per data folder, all observation files in one folder (Operating guide, section 4) |
| Station position `nan` / not found | no `APPROX POSITION XYZ` in the RINEX header and no station profile | check the header, or choose a known IGS station code |
| "Station is not an IGS station" for a code you know | letter O typed for the digit 0 (KIRO vs KIR0), or a non-IGS station | check the code; choosing the data folder always works (position from the RINEX header) |
| `MemoryError`, `out of memory`, or the step ends with code `3221225477` | not enough free RAM | close other programs and run again - finished days are kept; 16 GB recommended for a full year |
| A long silence before a step ends (minutes to hours) | large inputs: a full year of 30-s data (3 · Station check), single CSV files, ROTI | wait - the log prints progress every few minutes; days already done are reused next time |
| "Connection lost" / "Working - please wait a moment..." when changing pages | the page is still being built | wait a moment; do not close the window. Keep only one VTEC Studio window open |
| An error in the summary of 4 · VTEC products, but the products look complete | some steps are checks or figures that no product uses | read the line `If you accept: you miss ...` after the error: it says what is missing and whether the VTEC product files (FINAL) are complete; decide whether to run again (only the failed step is recomputed) |
| `P3_04_C2 ... no bias file of 4 · VTEC products for these days` after a run with other settings (e.g. elevation mask 20) | versions before v0.22.19 read the default daily cache only | update to v0.22.19 and run 4 again |
| 5 · Storm analysis: "no quiet day available", low score; 4 · VTEC products: almost every day carries a quality flag (`detector:levelled`) | the station levels fewer than 95 % of its epochs on a normal day (VARS 2024: ~93 %), and the original rule flagged every day | update to **v0.22.21 or later** (the threshold follows the station), run 4 · VTEC products again, then 5 |
| "day-health table not made: TypeError: sequence item ... float found" in the summary | pandas 3 and a satellite removed as corrupt without arc id | update to **v0.22.21 or later**, run 4 again |
| `M4 not usable on 1 day ... only 3 satellites in the fit` and a list of corrupt arcs with almost every satellite `(all)` on one day | one impossible arc moved every satellite bias of that day; the check read it as all satellites corrupt | update to **v0.22.22 or later**, run 4 again (only that day is recomputed) |
| One-day period: `P3_03_C2 ... no attribute 'axis'` or `P3_03_H ... not (24, 0)` | the only day is flagged / no quiet reference with one day | update to **v0.22.23 or later**, run 4 again; for M4, flags and storm analysis use about +-15 days |
| Short period: "SHORT PERIOD (N days)" in the summary, some figures "not drawn: needs >= N days" | the period is too short for multi-day methods and day-through-period figures (by design, v0.22.24) | choose about +-15 days around the days of interest |
| Short period: "M4 had no bias reference" although the days around it were processed before | before v0.22.25 M4 read only the chosen days | update to **v0.22.25 or later** (neighbouring cached days are used as reference; needs the same settings, e.g. the same elevation mask) |
| Short period: "M4 bias reference: no neighbouring day in the daily cache" | no processed days around the period with the same settings | v0.22.26: switch "Reference days for M4" to +-15 days in the notice of 4.1, or use the processing parameters named in the log line below it |
| Storm analysis: every window day "missing", "quiet-day candidates: 0" | the Results-folder box holds another year (e.g. the 2024 folder for a 2023 storm) | v0.22.27 chooses the right folder and says so; otherwise pick the folder of the storm's year in the box |
| Score 64 or 84 with "OUT OF MEMORY" | too little free RAM (other programs, or the app after a long Station check) | close other programs, restart the app, run 4 again (only the affected steps run) |
| Low confidence score | the summary box says why: problems, errors, skipped parts, and the reason of every cap | read the box and the log, fix what is named, run the step again (only what changed is recomputed) |
| Results of a second run with other settings replace the first | same station and days with other systems or options | v0.22.14 or later asks keep / replace / cancel before the run |
| A green or amber box under the Run button ("Already done", "a run is advised", errors) | it describes the results an **earlier** run left in the results folder, not the run you start now | read why; press Run (or 'Use it' when it is green). The box is hidden while a run goes; the log window shows only the present run |
| The log window shows an old run | versions before v0.22.18 kept a layer's last log | update; the earlier logs stay in `station_log.txt`, `run_log.txt` ... (Log button) |
| No `<SITE>_<year>_DOY<a>-<b>` results folder after 3 · Station check | normal: that folder is made by **4 · VTEC products**; 3 writes to `_station\<SITE>\<year>` | run 4 · VTEC products |

## Validation status

Tested end to end on full years of real data (2024, RINEX 3, 30 s, GPS + GLONASS) at mid- and high-latitude stations
(magnetic latitudes about 48-68°) and one Antarctic station. Typical agreement of the M4 product with the CODE GIM:
median |VEq - GIM| about 1 TECU, with the day-to-day scatter of the GIM offset reduced by a factor of 2-3 from M3 to
M4. Problems met in these tests, and how the program now handles them, are listed in
[`docs/OPERATING_GUIDE.md`](docs/OPERATING_GUIDE.md) (section 7).

## Limitations

- GPS and GLONASS only (Galileo and BeiDou are planned).
- Single-station products: the absolute level relies on satellite biases from CODE products and on the M4 prior.
- RINEX 2 files and years before 2022 (older product names) are supported by the code but less tested with real data
  - reports are welcome.
- Developed and tested mainly on Windows; Linux runs the test suite.

## Documentation

| Document | Contents |
|---|---|
| [Operating guide](docs/OPERATING_GUIDE.md) | requirements, launch, data folder, order of work, **known problems and how to avoid them**, checklist |
| [Environment](docs/ENVIRONMENT.md) | every library, tested versions, what happens without it |
| [Requirements](docs/REQUIREMENTS.md) | every feature the program must keep, and its status |
| [Reference note (PDF)](docs/reference/VTEC_Studio_Reference_Note.pdf) | user manual with methods and figures |
| [Changelog](CHANGELOG.md) | what changed in each version |
| In the program: **Help** | quick start, workflow, data, analyses and plots, files and data of every plot, models (mathematics), glossary |

The `legacy/` folder holds the original study code (`legacy/src`) and notebooks (`legacy/notebooks`, outputs
cleared); the application runs them unchanged.

## Citing VTEC Studio

If you use VTEC Studio in your research, please cite it. GitHub shows a **"Cite this repository"** button built from
[`CITATION.cff`](CITATION.cff). Each release has its own DOI on Zenodo; v0.22.27 (latest):
**[10.5281/zenodo.25488941](https://doi.org/10.5281/zenodo.25488941)**; v0.22.6 (first public release):
[10.5281/zenodo.25136542](https://doi.org/10.5281/zenodo.25136542). The Zenodo record also gives a DOI for
*all versions*.

```bibtex
@software{momeni_vtec_studio,
  author  = {Momeni, Mahdi},
  title   = {{VTEC Studio}: calibrated ionospheric TEC from any GNSS station},
  year    = {2026},
  version = {0.22.27},
  doi     = {10.5281/zenodo.25488941},
  url     = {https://github.com/momeni-spec/vtec-studio},
  license = {GPL-3.0-or-later}
}
```

Please also cite the products and tools VTEC Studio relies on (CODE GIM and biases, IGS data, PyTECGg).

## Contributing

Bug reports, data-format reports and suggestions are welcome - see [`CONTRIBUTING.md`](CONTRIBUTING.md). For a bug,
please attach the `run_log.txt` (or `station_log.txt`) of the run and the summary box.

## Licence

VTEC Studio is free software: you can redistribute it and/or modify it under the terms of the **GNU General Public
License version 3 or (at your option) any later version** - see [`LICENSE`](LICENSE). Modified versions that are
distributed must remain under the same licence and keep the copyright notice.

Copyright © 2026 Mahdi Momeni.

## Author and contact

**Mahdi Momeni**
Shahrood University of Technology, Shahrood, Iran
ORCID: [0000-0001-9681-8939](https://orcid.org/0000-0001-9681-8939) · e-mail: momeny8902@gmail.com

Questions and bug reports: please open an [issue](https://github.com/momeni-spec/vtec-studio/issues).

## Acknowledgements

- **CODE** (Center for Orbit Determination in Europe, AIUB) for the global ionosphere maps and the satellite biases.
- **IGS** and its data centres for the observation and navigation data.
- **GFZ Potsdam** for the Kp index and the International Quiet Days.
- The authors of **PyTECGg**, **hatanaka**, **NiceGUI**, NumPy, pandas, SciPy, Matplotlib, Astropy and pymap3d.
