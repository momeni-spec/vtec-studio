"""P1_05 - screened navigation tables (nav_clean_gps / nav_clean_glo per year).

Mode 'reuse' (default, user decision 2026-11-28): use the tables already made by the P1_05 notebook, searched in
  1. the folder given in the step option 'nav_folder',  2. the shared cache <results>/_cache/<SITE>_<year>/outputs/P1_05,
  3. the legacy project's outputs/P1_05 (step option 'legacy_project', e.g. D:\\...\\PyTecGg).
A copy is kept in the cache (the original cells read outputs/P1_05; the period folders link to it).
  4. the cache of ANY other station for the same year (<results>/_cache/*_<year>/outputs/P1_05): broadcast orbits are
     global, the tables of COTE 2024 serve POTS 2024 unchanged.
Mode 'rebuild': build them from the broadcast files in the data folder (RINEX 2 .n / .g and RINEX 3 _GN / _RN / _MN,
  any compression; the whole year plus the neighbouring days that are present). Screening: GPS health = 0;
  GLONASS slots R01-R24 with health = 0; one record per satellite and time (the record with the most recent
  transmission). The P1_05 notebook's orbit-continuity check (records whose position jumps > 100 m GPS / 500 m GLONASS
  against both neighbours) is not part of the rebuild yet - noted in the log.
Mode 'auto' (default): reuse when tables exist, otherwise rebuild.

Since v0.10 (layer 1): the tables of the global products <results>/_global/<year>/nav are searched right after the
'nav_folder' option, and 'rebuild' runs layer 1 part L1.2 (the full screening of the P1_05 notebook: slots, foreign
GLONASS channels, duplicates, invalid states, orbit continuity, health policy GPS = 0 / GLONASS < 4), so a rebuilt
table is the same whether it was made from the Global panel or from a pipeline run.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from ..registry import implements


def candidates(ctx, year: int) -> list[Path]:
    o = ctx.options("P1_05")
    from .. import globalprod
    folders = [globalprod.nav_dir(ctx.out_dir, year)]               # layer 1 (Global data of the year) first
    if o.get("nav_folder"):
        folders.append(Path(o["nav_folder"]))
    folders.append(ctx.cache_root(year) / "outputs" / "P1_05")
    if o.get("legacy_project"):
        folders.append(Path(o["legacy_project"]) / "outputs" / "P1_05")
    cache = ctx.cache_root(year).parent                     # <results>/_cache: other stations of the same year
    if cache.exists():
        folders += sorted(p / "outputs" / "P1_05" for p in list(cache.glob(f"*_{year}")) + list(cache.glob(f"*_{year}__*"))
                          if p != ctx.cache_root(year))           # v0.22.14: caches of other configurations too
    return folders


def find_tables(ctx, year: int):
    for f in candidates(ctx, year):
        g, r = f / f"nav_clean_gps_{year}.csv.gz", f / f"nav_clean_glo_{year}.csv.gz"
        if g.exists() and r.exists():
            return g, r
    return None


def rebuild(ctx, year: int, dest: Path):
    """Navigation tables of a year from the broadcast files of the data folder = layer 1 part L1.2 (full screening)."""
    from .. import globalprod as gp
    o = gp.GOptions(year=year, data_root=str(ctx.recipe.data_root), results=str(ctx.out_dir), nav_mode="rebuild",
                    parts=["L1.2"], formats=["jpg"], dpi=int(ctx.recipe.dpi or 300))
    job = gp.Job(o, ctx.log, lambda f, s: ctx.progress(f, s), ctx.cancel)
    F = gp.inventory(job)
    gp.nav_tables(job, F)
    for p in job.nav.iterdir():
        if p.is_file():
            shutil.copy2(p, dest / p.name)
    ctx.log(f"navigation tables {year}: made by 2 · Global data (L1.2) in {job.nav}; copy in {dest}")
    return dest / f"nav_clean_gps_{year}.csv.gz", dest / f"nav_clean_glo_{year}.csv.gz"


@implements("P1_05")
def run(ctx):
    mode = ctx.options("P1_05").get("nav_mode", "auto")
    found = {}
    for year in sorted({d.year for d in ctx.recipe.dates()}):
        dest = ctx.cache_root(year) / "outputs" / "P1_05"
        dest.mkdir(parents=True, exist_ok=True)
        hit = find_tables(ctx, year) if mode != "rebuild" else None
        if hit is None and mode in ("rebuild", "auto"):
            found[year] = rebuild(ctx, year, dest)
            continue
        if hit is None:
            raise FileNotFoundError(
                f"nav_clean_gps_{year}.csv.gz / nav_clean_glo_{year}.csv.gz not found in "
                + ", ".join(str(f) for f in candidates(ctx, year))
                + ". Set the step option 'Folder with the navigation tables' (e.g. ...\\PyTecGg\\outputs\\P1_05).")
        g, r = hit
        if g.parent.resolve() != dest.resolve():                 # keep a copy with the results (self-contained run)
            for p in (g, r):
                if not (dest / p.name).exists() or (dest / p.name).stat().st_size != p.stat().st_size:
                    shutil.copy2(p, dest / p.name)
            pol = g.parent / "nav_policy_phase2.json"
            if pol.exists() and not (dest / pol.name).exists():
                shutil.copy2(pol, dest / pol.name)
        found[year] = (dest / g.name, dest / r.name)
        ctx.log(f"navigation tables {year}: {g.parent} ({g.stat().st_size / 1e6:.1f} + {r.stat().st_size / 1e6:.1f} MB)")
    ctx.shared["nav_tables"] = found
    return {"years": list(found)}
