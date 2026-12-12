# VTEC Studio - environment (Python and libraries)

This file lists what VTEC Studio needs on the computer. It is kept in step with `vtecstudio/compat.py` (`PACKAGES`)
by a test (`tests/test_environment.py`): a library added to the code without a line here makes the test fail.

**Where to see what your computer has:** every log of 3 · Station check (`station_log.txt`) and of 4 · VTEC products (`run_log.txt`) starts
with a `versions:` line (VTEC Studio, Python, numpy, pandas, matplotlib, scipy, astropy, nicegui, pytecgg, polars).

## Libraries

| Library | pip name | Needed for | Essential | Tested versions | Without it |
|---|---|---|---|---|---|
| Python | - | language | yes | 3.13 | - |
| numpy | numpy | arrays, all computations | yes | 2.4.2 | the program does not start |
| pandas | pandas | tables, all steps | yes | 2.3.3, 3.1.2 | the program does not start |
| matplotlib | matplotlib | every figure | yes | 3.10.7 | the program does not start |
| scipy | scipy | M4 / E4 models, fits | yes | 1.16.3 | 4 · VTEC products stops at the models |
| PyYAML | pyyaml | step catalogue, recipes | yes | 6.0.3 | the program does not start |
| nicegui | nicegui | the program window (GUI) | yes | 4.0.0 | the program does not start |
| pytecgg | pytecgg | M0 calibration, IPP, modip | yes | 1.5.0 | 4 · VTEC products stops (daily processing) |
| polars | polars | needed by pytecgg (IPP) | yes | 2.1.0 | 4 · VTEC products stops (daily processing) |
| hatanaka | hatanaka | reading compressed RINEX (.crx, .d) | yes | 2.8.1 | compressed observation files cannot be read |
| pymap3d | pymap3d | geodetic conversions (4 · VTEC products) | yes | 3.2.0 | 4 · VTEC products stops |
| astropy | astropy | needed by pymap3d | yes | 6.1.7 | 4 · VTEC products stops |
| pyarrow | pyarrow | cache of decoded days (parquet) | no (optional) | 26.0.1 | decoded days are not kept: every run decodes the RINEX again (slower) |
| pillow | pillow | figure thumbnails in Results | yes | 12.3.0 | Results page without thumbnails |
| numba | numba | speed of GLONASS orbit propagation | no (optional) | 0.68.1 | same results, slower |
| ppigrf | ppigrf | IGRF for magnetic latitude | no (optional) | 2.1.0 | built-in IGRF dipole terms (within 0.5 nT) |
| pywebview | pywebview | desktop window | no (optional) | 6.2 | the program opens in the web browser instead |
| pywin32 | pywin32 | desktop shortcut (Windows) | no (optional) | - | no desktop icon button |
| truststore | truststore | downloads: server certificates checked with the Windows store (v0.22.2) | no (optional, recommended) | 0.10.5 | a fresh Windows may report CERTIFICATE PROBLEM for Kp / IGS metadata (certifi is tried next) |
| certifi | certifi | downloads: root certificates bundle (comes with nicegui) | no (optional) | 2026.11.20 | only Python's own certificate store is used |
| bottleneck | bottleneck | speed of pandas (pandas 3 needs >= 1.5) | no (optional) | - | none; an old version only prints a warning |

Essential = the program, or one of its steps, cannot work without it. Optional = the program works without it, as described
in the last column.

Not needed by the program (only by the original download notebooks in `legacy/notebooks`): requests, urllib3,
unlzw3, earthscope-sdk, IPython.

## Independent of library versions - how

- **One place for every version adaptation:** `vtecstudio/compat.py`, applied when the program starts, when the
  original modules are loaded, and at the top of every original cell. Today it covers:
  - numpy >= 2.4 removed `in1d` and `trapz` (astropy < 8, used by pymap3d, still calls them): aliases.
  - pandas >= 3 (copy-on-write): `to_numpy()` / `.values` can be read-only; the original cells write into them
    (DDM, P3_03_C6, stopped with "assignment destination is read-only"): a read-only result is copied.
  - pandas / numpy warnings about *future* versions are kept out of the logs (they are not errors).
  None of these changes a number. Checked: all 60 tables of 4 · VTEC products of POTS (DOY 063+077) are identical with pandas
  2.3.3 and pandas 3.1.2 (DDM included); the 104 automatic tests pass with both.
- **Nothing of the program is tied to one version:** the cache fingerprints contain the program code, not the
  library versions, so a library update does not make VTEC Studio recompute your results.
- **A library changed while the program is running** (another program installed something) can mix two versions in
  memory, e.g. `ImportError: cannot import name 'Pandas4Warning'` (6 Dec 2026, pandas 2 -> 3.1.2 during a run):
  close VTEC Studio and start it again.
- **Best protection:** give VTEC Studio its own Python environment, so other programs cannot change its libraries:
  `conda create -n vtec python=3.13` then `conda activate vtec` and `pip install -r requirements.txt` (only if you
  are allowed to install; otherwise the adaptations above keep the program working in the shared Anaconda).

## Tested combinations

| Date | Python | numpy | pandas | matplotlib | scipy | astropy | nicegui | Result |
|---|---|---|---|---|---|---|---|---|
| 2026-12-06 | 3.13 | 2.4.2 | 2.3.3 | 3.10.7 | 1.16.3 | 6.1.7 | 4.0.0 | all tests, full 4 · VTEC products (POTS) |
| 2026-12-06 | 3.13 | 2.4.2 | 3.1.2 | 3.10.7 | 1.16.3 | 6.1.7 | 4.0.0 | all tests, full 4 · VTEC products identical to pandas 2.3.3 |
| 2026-12-06 | 3.13.9 | 2.4.2 | 3.1.2 | 3.10.7 | 1.16.3 | 7.1.1 | - | user's computer: 3 · Station check TRO1 2024 (v0.21.6), identical to the run with pandas 2 |

Add a row each time a new combination is tested (the user's computer: the `versions:` line of a log).
