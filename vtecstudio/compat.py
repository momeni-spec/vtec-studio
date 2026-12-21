"""Library-version safety of VTEC Studio: one place for every adaptation to a library version, and the list of the
libraries the program needs (docs/ENVIRONMENT.md is the readable version of PACKAGES; a test keeps them in step).

apply() is called by the program at start and by the prelude of every original cell, so the original code (written
for pandas 2 / numpy 1.x-2.x) runs unchanged on newer libraries:
  - numpy >= 2.4 removed in1d / trapz: aliases to isin / trapezoid (astropy < 8, used by pymap3d, still calls them)
  - pandas >= 3 (copy-on-write): to_numpy() / .values may be read-only views; a read-only result is copied, because
    the original cells write into such arrays (checked: every layer-3 table identical to pandas 2.3.3)
  - deprecation warnings of pandas / numpy about future versions are kept out of the logs (they are not errors)
Nothing here changes a number: each adaptation only restores the behaviour the code was written for."""
from __future__ import annotations

import importlib
import warnings

# name, import name, role, essential?, tested versions, what happens without it
PACKAGES = [
    ("Python", None, "language", True, "3.13", "-"),
    ("numpy", "numpy", "arrays, all computations", True, "2.4.2", "the program does not start"),
    ("pandas", "pandas", "tables, all steps", True, "2.3.3, 3.1.2", "the program does not start"),
    ("matplotlib", "matplotlib", "every figure", True, "3.10.7", "the program does not start"),
    ("scipy", "scipy", "M4 / E4 models, fits", True, "1.16.3", "4 · VTEC products stops at the models"),
    ("PyYAML", "yaml", "step catalogue, recipes", True, "6.0.3", "the program does not start"),
    ("nicegui", "nicegui", "the program window (GUI)", True, "4.0.0", "the program does not start"),
    ("pytecgg", "pytecgg", "M0 calibration, IPP, modip", True, "1.5.0", "4 · VTEC products stops (daily processing)"),
    ("polars", "polars", "needed by pytecgg (IPP)", True, "2.1.0", "4 · VTEC products stops (daily processing)"),
    ("hatanaka", "hatanaka", "reading compressed RINEX (.crx, .d)", True, "2.8.1",
     "compressed observation files cannot be read"),
    ("pymap3d", "pymap3d", "geodetic conversions (4 · VTEC products)", True, "3.2.0", "4 · VTEC products stops"),
    ("astropy", "astropy", "needed by pymap3d", True, "6.1.7", "4 · VTEC products stops"),
    ("pyarrow", "pyarrow", "cache of decoded days (parquet)", False, "26.0.1",
     "decoded days are not kept: every run decodes the RINEX again (slower)"),
    ("pillow", "PIL", "figure thumbnails in Results", True, "12.3.0", "Results page without thumbnails"),
    ("numba", "numba", "speed of GLONASS orbit propagation", False, "0.68.1", "same results, slower"),
    ("ppigrf", "ppigrf", "IGRF for magnetic latitude", False, "2.1.0", "built-in IGRF dipole terms (within 0.5 nT)"),
    ("pywebview", "webview", "desktop window", False, "6.2", "the program opens in the web browser instead"),
    ("pywin32", "win32com", "desktop shortcut (Windows)", False, "-", "no desktop icon button"),
    ("truststore", "truststore", "downloads: server certificates checked with the Windows store (v0.22.2)", False,
     "0.10.5", "a fresh Windows may report CERTIFICATE PROBLEM for Kp / IGS metadata (certifi is tried next)"),
    ("certifi", "certifi", "downloads: root certificates bundle (comes with nicegui)", False, "2026.11.20",
     "only Python's own certificate store is used"),
    ("bottleneck", "bottleneck", "speed of pandas (pandas 3 needs >= 1.5)", False, "-",
     "none; an old version only prints a warning"),
]


def _numpy() -> None:
    import numpy as np
    for old, new in (("in1d", "isin"), ("trapz", "trapezoid")):
        if old not in np.__dict__ and hasattr(np, new):
            setattr(np, old, getattr(np, new))


def _pandas() -> None:
    import numpy as np
    import pandas as pd
    if int(pd.__version__.split(".")[0]) < 3 or getattr(pd, "_vtec_rw", False):
        return

    def rw(f):
        def g(*a, **k):
            r = f(*a, **k)
            if isinstance(r, np.ndarray) and not r.flags.writeable:
                r = r.copy()
            return r
        g.__wrapped__ = f
        return g
    for c in (pd.Series, pd.Index, pd.DataFrame):
        c.to_numpy = rw(c.to_numpy)
    for c in (pd.Series, pd.DataFrame):
        c.values = property(rw(c.values.fget))
    pd._vtec_rw = True


def _quiet() -> None:
    warnings.filterwarnings("ignore", category=FutureWarning, module=r"(pandas|numpy)(\.|$)")
    warnings.filterwarnings("ignore", category=DeprecationWarning, module=r"(pandas|numpy)(\.|$)")
    try:
        import pandas as pd
        for n in ("Pandas4Warning", "Pandas5Warning", "PandasChangeWarning"):
            c = getattr(pd.errors, n, None)
            if c is not None:
                warnings.filterwarnings("ignore", category=c)
    except Exception:                                                  # noqa: BLE001
        pass
    warnings.filterwarnings("ignore", message=r"Pandas requires version .* of 'bottleneck'")


def _hatanaka() -> None:
    """hatanaka imports its compiled helper ncompress (for .Z) at import. A Windows Application Control / Smart App
    Control policy can block that DLL (ONSA 2024, 9 Dec 2026: 'DLL load failed while importing ncompress_core: An
    Application Control policy has blocked this file') - then every .crx day failed. v0.21.14: a stand-in module with
    the same functions (vtecstudio/crinex.py: the bundled crx2rnx program, else a Python port of CRX2RNX 4.1.0 with
    byte-identical output) takes its place. Nothing changes where the real package loads."""
    import sys
    if "hatanaka" in sys.modules:
        _guard(sys.modules["hatanaka"])
        return
    try:
        import hatanaka  # noqa: F401
    except Exception as e:                                             # noqa: BLE001
        _use_stand_in(e)
        return
    _guard(hatanaka)


def _use_stand_in(e: BaseException):
    import sys
    from . import crinex
    for k in [k for k in sys.modules if k == "hatanaka" or k.startswith("hatanaka.")]:
        sys.modules.pop(k, None)
    m = crinex.stand_in(f"{type(e).__name__}: {e}")
    sys.modules["hatanaka"] = m
    return m


def is_blocked(e: BaseException) -> bool:
    """True for a Windows policy refusing to run / load a program file (Application Control, Smart App Control,
    group policy, antivirus), not for an ordinary input/output error."""
    if getattr(e, "winerror", None) in (4551, 1260, 225, 4556):
        return True
    m = str(e).lower()
    return any(s in m for s in ("application control", "blocked this file", "smart app control",
                                "blocked by group policy", "contains a virus"))


def _guard(mod) -> None:
    """v0.22.17 (SOD3 2024, 16 Dec 2026): the hatanaka package imported, but Windows refused to START its crx2rnx
    program ('OSError: [WinError 4551] An Application Control policy has blocked this file') - L2.5 and L2.8 stopped;
    the v0.21.14 stand-in only covered a failed import. Now the first such refusal switches to the built-in decoder
    (same text, byte by byte) for the rest of the run; any other error is raised as before."""
    if getattr(mod, "VTEC_STAND_IN", "") or getattr(mod, "_vtec_guard", False):
        return
    import sys
    for name in ("decompress", "crx2rnx", "rnx2crx"):
        orig = getattr(mod, name, None)
        if orig is None:
            continue

        def wrapped(*a, _orig=orig, _name=name, **k):
            try:
                return _orig(*a, **k)
            except OSError as e:
                if not is_blocked(e):
                    raise
                cur = sys.modules.get("hatanaka")
                stand = cur if getattr(cur, "VTEC_STAND_IN", "") else _use_stand_in(e)
                return getattr(stand, _name)(*a, **k)
        setattr(mod, name, wrapped)
    mod._vtec_guard = True


def notices() -> list[str]:
    """Adaptations in use that the user should know about (shown in the logs and Help > Environment)."""
    import sys
    m = sys.modules.get("hatanaka")
    why = getattr(m, "VTEC_STAND_IN", "")
    if why:
        return [f"hatanaka could not be loaded ({why[:160]}) - compressed RINEX is read with the built-in decoder "
                "(same results, slower)"]
    return []


def apply() -> None:
    """All adaptations; safe to call more than once."""
    for f in (_quiet, _numpy, _pandas, _hatanaka):
        try:
            f()
        except Exception:                                              # noqa: BLE001  never stop the program here
            pass


_CHECKED: list = []


def check() -> list[dict]:
    """Installed version of every library of PACKAGES: [{name, version, essential, ok, role, tested, without}]
    (looked up once per program run)."""
    if _CHECKED:
        return _CHECKED
    import platform
    from importlib import metadata
    apply()                                    # e.g. pymap3d imports only with the numpy aliases
    out = []
    for name, mod, role, ess, tested, without in PACKAGES:
        if mod is None:
            v, ok = platform.python_version(), True
        else:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    m = importlib.import_module(mod)
                v = str(getattr(m, "__version__", "") or "")
                if not v:
                    try:
                        v = metadata.version(name)
                    except Exception:                                  # noqa: BLE001
                        v = "installed"
                ok = True
            except Exception as e:                                     # noqa: BLE001
                v, ok = f"missing ({type(e).__name__})", False
        out.append(dict(name=name, version=v, essential=ess, ok=ok, role=role, tested=tested, without=without))
    _CHECKED[:] = out
    return out


def problems() -> list[str]:
    """Essential libraries that are missing (for a message at start)."""
    return [f"{p['name']} ({p['role']}): {p['version']} - {p['without']}" for p in check() if p["essential"] and not p["ok"]]
