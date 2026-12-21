"""Data check: which files the chosen steps need for the chosen dates, and which are found.

Each folder is listed once (fast also for 366 days); file names are matched with the patterns of the station profile.
"""
from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .recipe import Recipe, load_profile
from .registry import Catalog


@dataclass
class ItemStatus:
    id: str
    label: str
    folder: str
    needed: int
    found: int
    missing: list[str] = field(default_factory=list)      # day / month labels
    used_by: list[str] = field(default_factory=list)
    folder_exists: bool = True
    examples: list[str] = field(default_factory=list)
    optional: bool = False                                  # v0.22.26: reference days - never blocks the run

    @property
    def complete(self) -> bool:
        return self.optional or self.needed == self.found


def _fill(text: str, site: str, d: date | None, data_root: str) -> str:
    v = {"data_root": data_root.rstrip("/\\"), "site": site.upper(), "site_lower": site.lower()}
    if d is not None:
        v.update(yyyy=f"{d.year:04d}", yy=f"{d.year % 100:02d}", doy=f"{d.timetuple().tm_yday:03d}", mm=f"{d.month:02d}")
    return text.format(**v)


def _listing(folder: Path, cache: dict) -> list[str]:
    if folder not in cache:
        try:
            cache[folder] = os.listdir(folder)
        except OSError:
            cache[folder] = None
    return cache[folder] or []


def _subfolders(folder: Path, cache: dict, depth: int = 2) -> list[Path]:
    """Sub-folders of a data folder (up to 2 levels), e.g. DCB/DCB_monthly - searched when a file is not found in the
    folder itself, so the user's own sub-folder organisation works without settings."""
    key = ("sub", folder, depth)
    if key not in cache:
        out = []
        for n in _listing(folder, cache):
            q = folder / n
            if q.is_dir():
                out.append(q)
                if depth > 1:
                    out += _subfolders(q, cache, depth - 1)
        cache[key] = out
    return cache[key]


def items_needed(cat: Catalog, plan: list[str]) -> dict[str, list[str]]:
    need: dict[str, list[str]] = {}
    for sid in plan:
        for it in cat.steps[sid].needs_data:
            need.setdefault(it, []).append(sid)
    return need


def check(recipe: Recipe, cat: Catalog, plan: list[str]) -> list[ItemStatus]:
    prof = load_profile(recipe.site)
    items = prof.get("data_items", {})
    dates = recipe.dates()
    cache: dict = {}
    out = []
    for it, used in items_needed(cat, plan).items():
        spec = items.get(it)
        if spec is None:
            out.append(ItemStatus(it, f"{it} (not described in profiles/{recipe.site}.yaml)", "", 0, 0, used_by=used))
            continue
        units = sorted({(d.year, d.month) for d in dates}) if spec.get("per") == "month" else dates
        st = ItemStatus(it, spec["label"], "", len(units), 0, used_by=used)
        seen: list[Path] = []
        for u in units:
            d = date(u[0], u[1], 1) if isinstance(u, tuple) else u
            tmpl = recipe.folders.get(it) or spec["folder"]
            folders = [Path(_fill(tmpl, recipe.site, d, recipe.data_root))]
            folders += [Path(_fill(a, recipe.site, d, recipe.data_root)) for a in spec.get("alt_folders", [])]
            st.folder = st.folder or str(folders[0])
            pats = [_fill(p, recipe.site, d, recipe.data_root) for p in spec["patterns"]]
            hit = None
            folders += [q for q in _subfolders(folders[0], cache) if q not in folders]
            for f in folders:
                names = _listing(f, cache)
                if f not in seen:
                    seen.append(f)
                hit = next((n for p in pats for n in names if fnmatch.fnmatch(n, p)), None)
                if hit:
                    st.folder = str(f) if st.found == 0 else st.folder
                    break
            if hit:
                st.found += 1
                if len(st.examples) < 2:
                    st.examples.append(hit)
            else:
                st.missing.append(f"{d:%Y-%m}" if isinstance(u, tuple) else f"{d:%Y} DOY {d.timetuple().tm_yday:03d}")
        st.folder_exists = any(cache.get(f) is not None for f in seen)
        out.append(st)
    ref = ref_status(recipe)
    if ref is not None:
        out.append(ref)
    return out


def ref_status(recipe) -> "ItemStatus | None":
    """v0.22.26 (B2): the observation files of the reference days (option of P3_01_C2) - an optional row: missing
    reference days are skipped by the run, they never block it."""
    from . import shortperiod, legacy
    R = shortperiod.ref_days(recipe)
    if not R:
        return None
    find = legacy.find_obs_for(recipe, load_profile(recipe.site))
    st = ItemStatus("obs_ref", f"Reference days for the M4 bias reference (+-{shortperiod.ref_half(recipe)} days, "
                    "optional)", "", sum(len(v) for v in R.values()), 0, used_by=["P3_01_C2", "P3_02_C2"], optional=True)
    for y, doys in R.items():
        for d in doys:
            f = find(recipe.data_root, y, d)
            if f is not None:
                st.found += 1
                st.folder = st.folder or str(f.parent)
                if len(st.examples) < 2:
                    st.examples.append(f.name)
            else:
                st.missing.append(f"{y} DOY {d:03d}")
    return st


def compact(labels: list[str], limit: int = 12) -> str:
    """'2024 DOY 001', ... -> '2024: 1-3, 7 (+...)'."""
    by_year: dict[str, list[int]] = {}
    other = []
    for s in labels:
        if " DOY " in s:
            y, d = s.split(" DOY ")
            by_year.setdefault(y, []).append(int(d))
        else:
            other.append(s)
    parts = []
    for y, ds in by_year.items():
        runs, a = [], None
        for x in sorted(ds):
            if a is None:
                a = b = x
            elif x == b + 1:
                b = x
            else:
                runs.append((a, b)); a = b = x
        runs.append((a, b))
        txt = ", ".join(f"{p}" if p == q else f"{p}-{q}" for p, q in runs[:limit])
        parts.append(f"{y} DOY {txt}" + (f" (+{len(runs) - limit} more)" if len(runs) > limit else ""))
    if other:
        parts.append(", ".join(other[:limit]) + (f" (+{len(other) - limit} more)" if len(other) > limit else ""))
    return "; ".join(parts)


# ---------------------------------------------------------------- v0.21.11: what missing files change
# figures drawn over the whole period (a day axis): a day without a product is a gap there
PERIOD_FIGS = ("F01", "F02", "F03", "F14a", "F14b", "F19b", "FE2", "FE3", "F25", "F25b", "F25d", "FR1", "FR2", "FR3",
               "FR4", "FR5", "FR6", "FS1", "FS2", "FS3", "FS4", "F06", "F07", "FT1", "FT2", "FT3", "FT4")
# figures with a CODE GIM line / comparison
GIM_FIGS = ("F02", "F03", "F14a", "F19", "F06", "F07", "FT1", "F10", "F10b", "F18", "F04")
STEP_NAMES = {"P1_01": "file inventory", "P1_05": "navigation screening", "P2_01": "combinations (example day)",
              "P2_04": "calibration (example day)", "P3_01_C1": "daily processing", "P3_01_C2": "daily processing",
              "P3_02_C1": "comparison with the CODE GIM", "P3_02_C3": "validation statistics",
              "P3_03_C1": "final export (level term L)"}


def _figs_of(cat, plan, ids, ticked=None) -> list[str]:
    out = []
    for sid in plan:
        st = cat.steps.get(sid)
        for f in (st.figures if st else []):
            if f.id in ids and (not ticked or f.id in ticked) and f.id not in out:
                out.append(f"{f.id} ({f.title})")
    return out


def impact(item: "ItemStatus", cat, plan: list[str], ticked: list[str] | None = None) -> list[str]:
    """Plain lines: what the missing days / months of one data item change in the run (shown in 4.5).
    No model fills a missing day: the daily processing, M4 and E4 work on the days that have data; a missing day
    stays empty (see Help, 'Missing days')."""
    if not item.missing:
        return []
    days = compact(item.missing, 40)
    used = ", ".join(f"{sid} ({STEP_NAMES[sid]})" if sid in STEP_NAMES else sid for sid in item.used_by)
    L = [f"Missing: {days}.", f"Steps that read this item: {used}."]
    pf = _figs_of(cat, plan, PERIOD_FIGS, ticked)
    if item.id in ("obs", "nav_gps"):
        L += ["These days get NO VTEC: no daily processing, no M0/M3/M4/E4 values, no FINAL files, no ROT/ROTI.",
              "Nothing is interpolated or filled in: the spline (M3/M4) and E4 are fitted inside each day; "
              "a day without data stays empty.",
              "Analyses that use the neighbouring days still run with fewer days: the M4 31-day bias window, the "
              "27-day median reference of F14a, the monthly statistics (F25, FE3) and the quiet-day choice of "
              "the storm analysis (a quiet or storm window that contains a missing day is reported).",
              "The automatic quiet window of F14a takes only 10-day windows in which every day has a product "
              "(v0.21.11)."]
        if pf:
            L.append("Figures over the period with a gap on these days: " + "; ".join(pf) + ".")
    elif item.id == "nav_glo":
        L += ["GLONASS orbits are missing on these days: GLONASS satellites cannot be placed (elevation, pierce "
              "point). The run log of the daily processing says for each such day whether it was processed with "
              "GPS only or stopped."]
        if pf:
            L.append("If such a day stops, these figures over the period have a gap there: " + "; ".join(pf) + ".")
    elif item.id == "gim":
        gf = _figs_of(cat, plan, GIM_FIGS, ticked)
        L += ["The VTEC itself does not use the GIM (M0/M3/M4/E4 are calibrated from the station's own data); "
              "only the comparisons with the CODE GIM lose these days: the GIM statistics of P3_02, the GIM line in "
              "the figures and the level term L of the export (estimated from the other days)."]
        if gf:
            L.append("Figures without the GIM on these days: " + "; ".join(gf) + ".")
    else:
        L += ["Used only by the steps above; their results lack these days / months."]
    return L


def impact_markdown(item: "ItemStatus", cat, plan: list[str], ticked: list[str] | None = None) -> str:
    return "\n".join(f"- {ln}" for ln in impact(item, cat, plan, ticked))
