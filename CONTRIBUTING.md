# Contributing to VTEC Studio

Thank you for your interest. Reports from real stations and data formats are the most valuable contribution: every
problem found so far has become an automatic check and a regression test.

## Reporting a problem

Open an [issue](https://github.com/momeni-spec/vtec-studio/issues/new/choose) and choose **Bug report** or **Data
format report**. Please include:

1. The version (top right of the window, or the `versions:` line at the top of every log).
2. The station, year and days.
3. The summary box of the step (problems, errors, skipped, confidence score).
4. The log of the run: `runs/<date_time>/run_log.txt` (4 · VTEC products), `station_log.txt` (3 · Station check),
   `storm_log.txt` (5 · Storm analysis) or `global_log.txt` (2 · Global data).
5. For a data-format problem: the name of one affected file, and if possible one day of that file (public IGS data
   only - never send data you are not allowed to share).

Please read [section 7 of the operating guide](docs/OPERATING_GUIDE.md) first - many problems have a known cause.

## Suggesting a feature

Open an issue with **Feature request**: what you want to compute or see, why (the scientific question), and a
reference if the method is published.

## Contributing code

1. Fork the repository and create a branch from `main`.
2. Set up the environment: `python -m pip install -r requirements.txt pytest`.
3. Make the change, and add a test in `tests/` that fails without it.
4. Run the tests: `VTEC_OFFLINE=1 python -m pytest -q tests` (Windows: `set VTEC_OFFLINE=1` first).
5. Update `docs/OPERATING_GUIDE.md` if the behaviour of the program changes.
6. Open a pull request and describe what changed and how it was tested.

### Rules of the code base

- **Nothing is removed**: no analysis, model, figure or CSV file may be dropped (`docs/REQUIREMENTS.md`,
  `tests/test_requirements.py`).
- **The reference implementation stays unchanged**: `legacy/src` and `vtecstudio/rinex3.py` are pinned by hash in the
  tests. Adapt the original cells through `vtecstudio/steps/cells.py`.
- **The data folder is only read**: no step, including "Start clean", may write or delete there.
- Every new check of a result goes into the end summary (`vtecstudio/runcheck.py`) with a regression test.
- Keep `docs/ENVIRONMENT.md`, `requirements.txt` and `vtecstudio/compat.py` in step when a library is added.

By contributing you agree that your contribution is licensed under the GPL-3.0-or-later, like the rest of the
project.
