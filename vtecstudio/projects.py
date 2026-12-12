"""Projects already made in a results folder, for the start window ('Continue with an existing station').

A project = one station + one period (+ optional run name). Its settings are found in
  <results>/History_settings/projects/<SITE>_<year>_DOY<days>[_name].json   (written by the app since v0.21.4,
                                                                               as soon as station, days and
                                                                               results folder are chosen)
  <results>/<SITE>_<year>_DOY...[_name]/runs/<date_time>/recipe.json          (every layer-3 run, all versions)
Only reads; nothing here deletes or changes results."""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import workspace as ws
from .recipe import Recipe

PROJECTS_DIR = ("History_settings", "projects")


def _first_year_doys(r: Recipe) -> tuple[int, list[int]]:
    d = r.dates()
    y = d[0].year
    return y, ws.doys_of(r, y)


def project_file(r: Recipe) -> Path | None:
    """Where the settings of this project are kept (None when station, days or results folder are missing)."""
    if not (r.site and r.output_root):
        return None
    try:
        y, doys = _first_year_doys(r)
    except (ValueError, IndexError):
        return None
    n = ws.safe_name(r.run_name)
    return Path(r.output_root).expanduser().joinpath(*PROJECTS_DIR) / (
        f"{r.site.upper()}_{y}_{ws.period_key(doys)}" + (f"_{n}" if n else "") + ".json")


def remember(r: Recipe) -> Path | None:
    """Saves the settings of the current project inside the results folder (only if that folder exists)."""
    p = project_file(r)
    if p is None or not Path(r.output_root).expanduser().is_dir():
        return None
    try:
        return r.save(p)
    except OSError:
        return None


def _status(out: Path, r: Recipe) -> dict:
    site = r.site.upper()
    y, doys = _first_year_doys(r)
    per = ws.period_root(out, site, y, doys, r.run_name)
    years = sorted({d.year for d in r.dates()})
    storms = sorted(p.name for p in (per / "outputs" / "STORM").glob("*") if p.is_dir()) if per.is_dir() else []
    score = None                                       # v0.22.1: confidence score of the last VTEC-products run
    if per.is_dir():
        for f in [per / "last_summary.json"] + sorted((per / "runs").glob("*/summary.json"), reverse=True)[:1]:
            try:
                score = int(round(float(json.loads(f.read_text(encoding="utf-8"))["score"])))
                break
            except (OSError, ValueError, KeyError, TypeError):
                continue
    return {"score": score, "global": all((out / "_global" / str(yy)).is_dir() for yy in years),
            "station": all((out / "_station" / site / str(yy)).is_dir() for yy in years),
            "products": per.is_dir() and any((per / "outputs" / "FINAL").glob("*_daily_summary.csv")),
            "storms": storms, "folder": per}


def label(r: Recipe) -> str:
    """'POTS · 2024 · DOY 001-366 · 366 days'"""
    try:
        d = r.dates()
    except ValueError:
        return f"{r.site.upper()} · days not valid"
    parts = []
    for y in sorted({x.year for x in d}):
        parts.append(f"{y} · DOY {ws.compact_days(ws.doys_of(r, y)).replace('+', ', ')}")
    nm = f" · {r.run_name}" if r.run_name else ""
    return f"{r.site.upper()} · " + " / ".join(parts) + f" · {len(d)} day{'s' if len(d) != 1 else ''}" + nm


def find(results: str | Path) -> list[dict]:
    """Every project found in the results folder, newest first:
    {"recipe", "file", "label", "site", "when", "global", "station", "products", "storms", "folder"}."""
    out = Path(results or "").expanduser()
    if not results or not out.is_dir():
        return []
    cand: list[tuple[float, Path]] = []
    for f in out.joinpath(*PROJECTS_DIR).glob("*.json"):
        cand.append((f.stat().st_mtime, f))
    for per in out.glob("*_[0-9][0-9][0-9][0-9]_DOY*"):
        if per.is_dir():
            recs = sorted((per / "runs").glob("*/recipe.json"))
            if recs:
                cand.append((recs[-1].stat().st_mtime, recs[-1]))
    best: dict[str, dict] = {}
    for when, f in cand:
        try:
            r = Recipe.load(f)
            key = str(project_file_for(r, out))
        except Exception:
            continue
        if not r.site or key in best and best[key]["when"] >= when:
            continue
        r.output_root = str(results)                  # the folder may have been moved or renamed since
        r.recompute_all = False
        try:
            st = _status(out, r)
        except Exception:
            continue
        best[key] = {"recipe": r, "file": f, "label": label(r), "site": r.site.upper(), "when": when,
                     "when_text": time.strftime("%d %b %Y %H:%M", time.localtime(when)), **st}
    return sorted(best.values(), key=lambda e: e["when"], reverse=True)


def project_file_for(r: Recipe, out: Path) -> Path:
    y, doys = _first_year_doys(r)
    n = ws.safe_name(r.run_name)
    return out / (f"{r.site.upper()}_{y}_{ws.period_key(doys)}" + (f"_{n}" if n else ""))
