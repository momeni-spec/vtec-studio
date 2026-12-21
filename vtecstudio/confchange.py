"""Same station and days, other settings: what changed since the results already there (v0.22.14).

Before 3 · Station check or 4 · VTEC products runs, the page compares the settings of this run with those of the
results already in the folder. If something that changes the values differs (satellite systems, processing
parameters, step options; for the station check: days, reference day, GPS code, observation folder), the user is
asked: keep the earlier results (4: this run goes to a results folder of its own; 3: a copy of the earlier report,
tables and figures is kept) - replace them - or cancel. Nothing here deletes or changes results.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from . import params

SYS_TEXT = {"GR": "GPS + GLONASS", "G": "GPS only", "R": "GLONASS only"}
# step options that only say HOW to (re)compute, not WHAT: never a change of the results
NOT_RESULT = {"force", "use_cache", "overwrite", "reuse", "recompute", "formats", "dpi"}


# ------------------------------------------------------------------ 4 · VTEC products
def product_settings(recipe) -> dict:
    """The settings of a recipe that change the values of the VTEC products."""
    so = {}
    for sid, o in sorted((getattr(recipe, "step_options", None) or {}).items()):
        if sid.startswith("_") or not isinstance(o, dict):
            continue                                   # page settings of 2 / 3 (_global, _station), not products
        o = {k: v for k, v in o.items() if k not in NOT_RESULT and not (sid == "P3_01_C2" and k == "systems")}
        if o:
            so[sid] = o
    return {"params": params.effective(recipe), "step_options": so}


def last_run_recipe(period: Path):
    """The recipe of the newest run of a results folder (runs/<date_time>/recipe.json), or None."""
    from .recipe import Recipe
    runs = sorted(Path(period).glob("runs/*/recipe.json"))
    for f in reversed(runs):
        try:
            return Recipe.load(str(f))
        except Exception:                              # noqa: BLE001
            continue
    return None


def _fmt(k: str, v) -> str:
    if k == "systems":
        return SYS_TEXT.get(v, v)
    return f"{v:g}" if isinstance(v, float) else str(v)


def product_changes(old: dict, new: dict) -> list[str]:
    """Readable lines: what differs between two product_settings."""
    out = []
    for k in params.DEFAULTS:
        a, b = old["params"].get(k), new["params"].get(k)
        if a != b:
            out.append(f"{params.LABELS[k]}: {_fmt(k, a)} -> {_fmt(k, b)}")
    so_a, so_b = old["step_options"], new["step_options"]
    for sid in sorted(set(so_a) | set(so_b)):
        a, b = so_a.get(sid, {}), so_b.get(sid, {})
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                out.append(f"option '{k}' of step {sid}: {a.get(k, 'default')} -> {b.get(k, 'default')}")
    return out


def suggest_name(recipe, out: Path, base_folder: Path) -> str:
    """A short run name from what is not default (e.g. 'GPS', 'el15'), not used yet for these days."""
    p, d = params.effective(recipe), params.DEFAULTS
    parts = []
    if p["systems"] != d["systems"]:
        parts.append({"G": "GPS", "R": "GLONASS"}.get(p["systems"], p["systems"]))
    for k, lab in (("el_mask", "el"), ("shell_h_km", "h"), ("mslm_alpha", "a"), ("e4_min_sats", "e4min")):
        if p[k] != d[k]:
            parts.append(f"{lab}{p[k]:g}")
    base = "_".join(parts) or "run2"
    name, k = base, 2
    while (Path(f"{base_folder}_{name}")).exists():
        name, k = f"{base}{k}", k + 1
    return name


def products_conflict(recipe, period: Path) -> list[str]:
    """[] when the folder has no results yet or they were made with the same settings; else what differs."""
    if not (Path(period) / "outputs" / "FINAL").is_dir():
        return []
    old = last_run_recipe(period)
    if old is None:
        return []
    return product_changes(product_settings(old), product_settings(recipe))


# ------------------------------------------------------------------ 3 · Station check
def station_settings(o) -> dict:
    """The options of a station check that change its results (SOptions)."""
    from .workspace import compact_days
    return {"days": compact_days(sorted(o.days)) if o.days else "every day found",
            "reference day": int(o.ref_doy) or "automatic (quietest complete day)",
            "GPS code of the receiver DCB": o.gps_l1_code,
            "observation folder": o.obs_folder or "the whole data folder",
            "receiver characterisation (L2.5)": bool(o.characterise),
            "reference-day figures (L2.8)": bool(o.reference)}


def station_conflict(o, root: Path) -> list[str]:
    """What differs from the settings saved in the manifest of the earlier station check ([] if none / same)."""
    f = Path(root) / "manifest.json"
    if not f.exists():
        return []
    try:
        old = json.loads(f.read_text(encoding="utf-8")).get("settings")
    except Exception:                                  # noqa: BLE001
        return []
    if not old:
        return []                                      # made before v0.22.14: settings not recorded
    new = json.loads(json.dumps(station_settings(o), default=str))
    return [f"{k}: {old.get(k, '-')} -> {new[k]}" for k in new if old.get(k) != new[k]]


def keep_station_copy(root: Path) -> Path:
    """Copies the report, tables, figures, logs and manifest of a station check to <year>_kept_<date_time> (the
    per-day caches 'days' and 'char' are not copied: they do not depend on the settings and stay shared)."""
    root = Path(root)
    dest = root.parent / f"{root.name}_kept_{datetime.now():%Y%m%d_%H%M%S}"
    dest.mkdir(parents=True)
    for p in root.iterdir():
        if p.is_dir():
            if p.name in ("days", "char"):
                continue
            shutil.copytree(p, dest / p.name)
        else:
            shutil.copy2(p, dest / p.name)
    return dest
