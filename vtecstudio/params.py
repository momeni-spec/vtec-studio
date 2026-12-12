"""Processing parameters (panel 6): the physical choices of the chain that a user may change.

Defaults = the built-in reference configuration (frozen_phase3.json / batch.py / calib.py). A changed value is applied
EVERYWHERE it acts, so a run never mixes two configurations:
  el_mask       elevation mask of the calibration (M0, M3, M4 fits), the GIM comparison, the export (in_fit), the
                satellite-mean figure, E4 and DDM bands            -> batch.EL_MASK + the cells' el_mask / el_min
  shell_h_km    height of the single layer of the main geometry     -> calib.MSLM_H + E4 shell_km
  mslm_alpha    alpha of the modified single-layer mapping (CODE MSLM 0.9782; 1.0 = standard thin-shell mapping)
                                                                    -> calib.MSLM_A
  systems       GNSS used in the calibration: GR, G or R           -> batch.Context(systems)
  e4_min_sats   minimum satellites per epoch for E4                 -> E4 cell n_min
The cycle-slip detector keeps its own frozen elevation (detector_A.el_min 10 deg): it decides where arcs break, not
which rays calibrate. Every parameter is part of the fingerprints, so a change recomputes exactly what depends on it.
"""
from __future__ import annotations

import json

DEFAULTS = {"el_mask": 10.0, "shell_h_km": 506.7, "mslm_alpha": 0.9782, "systems": "GR", "e4_min_sats": 5}
LABELS = {"el_mask": "elevation mask", "shell_h_km": "shell height", "mslm_alpha": "mapping alpha",
          "systems": "systems", "e4_min_sats": "E4 minimum satellites"}

# parameters that act on single steps only (the others are in the daily fingerprint and reach every later step)
OWN_STEP = {"e4_min_sats": ("P3_03_C5",)}

# which OPTIONS of each original cell follow which parameter (only set when the parameter is changed)
CELL_KEYS = {
    "P3_02_C1": {"el_mask": "el_mask"},
    "P3_02_C2": {"el_mask": "el_mask"},
    "P3_03_C1": {"el_mask": "el_mask"},
    "P3_03_C4": {"el_mask": "el_min"},
    "P3_03_C5": {"el_mask": "el_min", "shell_h_km": "shell_km", "e4_min_sats": "n_min"},
    "P3_03_C6": {"el_mask": "el_min"},
}


def effective(recipe) -> dict:
    p = dict(DEFAULTS)
    old = (getattr(recipe, "step_options", {}).get("P3_01_C2") or {}).get("systems")
    if old:                                            # recipes of v0.5 kept the systems as a step option
        p["systems"] = old
    p.update({k: v for k, v in (getattr(recipe, "params", None) or {}).items() if k in DEFAULTS and v not in (None, "")})
    for k in ("el_mask", "shell_h_km", "mslm_alpha"):
        p[k] = float(p[k])
    p["e4_min_sats"] = int(p["e4_min_sats"])
    p["systems"] = "".join(c for c in "GR" if c in str(p["systems"]).upper()) or "GR"
    return p


def changed(recipe) -> dict:
    p = effective(recipe)
    return {k: v for k, v in p.items() if v != DEFAULTS[k]}


def describe(recipe) -> str:
    c = changed(recipe)
    return "default values" if not c else ", ".join(f"{LABELS[k]} {v}" for k, v in c.items())


def cell_overrides(recipe, step_id: str) -> dict:
    c = changed(recipe)
    return {opt: c[par] for par, opt in CELL_KEYS.get(step_id, {}).items() if par in c}


def apply_modules(recipe) -> None:
    """Set the module constants in THIS process (the daily processing runs inside the program)."""
    p = effective(recipe)
    from . import legacy
    batch, calib = legacy.load("batch", "calib")
    batch.EL_MASK = p["el_mask"]
    calib.MSLM_H, calib.MSLM_A = p["shell_h_km"], p["mslm_alpha"]
    calib.GEO_LABEL["mslm"] = f"CODE MSLM {p['shell_h_km']} km, alpha {p['mslm_alpha']}" if not changed(recipe) else \
        f"single layer {p['shell_h_km']} km, alpha {p['mslm_alpha']} (user parameters)"


def env(recipe) -> str:
    """VTEC_PARAMS for the cell processes (read by the cell prelude)."""
    return json.dumps(changed(recipe))


# executed at the start of every cell process: the same module constants as in the program
PRELUDE = r'''
import json as _vj, os as _vo3
_VP = _vj.loads(_vo3.environ.get("VTEC_PARAMS") or "{}")
if _VP:
    import calib as _vc
    if "shell_h_km" in _VP: _vc.MSLM_H = float(_VP["shell_h_km"])
    if "mslm_alpha" in _VP: _vc.MSLM_A = float(_VP["mslm_alpha"])
    _vc.GEO_LABEL["mslm"] = f"single layer {_vc.MSLM_H} km, alpha {_vc.MSLM_A} (user parameters)"
    if "el_mask" in _VP:
        import batch as _vb
        _vb.EL_MASK = float(_VP["el_mask"])
    print("VTEC Studio processing parameters (changed from the accepted values):", _VP)
'''
