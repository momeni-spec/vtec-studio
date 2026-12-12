"""Settings report: one HTML page with every choice of a run - station and period, folders, analyses with their
options, plots, models, processing parameters, output - saved in <results folder>/History_settings/.

Name: settings_<SITE>_<year>_DOY<days>[_name]_<YYYYMMDD_HHMMSS>.html. Written by the button next to Run and
automatically when a run starts (then the run folder also gets a copy). The recipe JSON is embedded at the end, so the
same settings can be loaded again (panel 8 -> Load, after saving the JSON part as a .json file).
"""
from __future__ import annotations

import html
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from . import __version__, datacheck, figio, params, registry, workspace as ws

HISTORY_DIR = "History_settings"


def _e(x) -> str:
    return html.escape(str(x))


def _table(head, rows) -> str:
    h = "".join(f"<th>{_e(c)}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{h}</tr>{b}</table>"


def history_dir(recipe) -> Path:
    return Path(recipe.output_root or ".").expanduser() / HISTORY_DIR


def file_name(recipe, when: datetime | None = None) -> str:
    when = when or datetime.now()
    try:
        y = recipe.dates()[0].year
        days = f"{y}_DOY{ws.compact_days(ws.doys_of(recipe, y))}"
    except (ValueError, IndexError):
        days = "no_days"
    name = f"_{ws.safe_name(recipe.run_name)}" if recipe.run_name else ""
    return f"settings_{recipe.site.upper()}_{days}{name}_{when:%Y%m%d_%H%M%S}.html"


def build(recipe, cat=None, plan_rows=None, title_note: str = "") -> str:
    cat = cat or registry.load()
    now = datetime.now()
    plan = registry.resolve(cat, recipe.steps, recipe.models)
    try:
        dates = recipe.dates()
    except ValueError:
        dates = []
    S = []
    # ---- 1 station and period
    if dates:
        y = dates[0].year
        doys = ws.doys_of(recipe, y)
        per = [("First day", f"{dates[0]:%Y-%m-%d} (DOY {dates[0].timetuple().tm_yday:03d})"),
               ("Last day", f"{dates[-1]:%Y-%m-%d} (DOY {dates[-1].timetuple().tm_yday:03d})"),
               ("Number of days", len(dates)), ("Days of year", ws.compact_days(doys))]
    else:
        per = [("Days", "none chosen")]
    sel = f"day of year {recipe.doy_ranges}" if recipe.doy_ranges.strip() else \
        f"months {recipe.months}, days of month {recipe.days}"
    S.append(("1. Station and period", _table(["Setting", "Value"], [(_e(a), _e(b)) for a, b in
                                                                       [("Station", recipe.site.upper()),
                                                                        ("Years", recipe.years), ("Selection", sel)] + per])))
    # ---- 2 folders
    rows = [("Data folder", recipe.data_root or "(not set)"), ("Results folder", recipe.output_root or "(not set)")]
    if dates and recipe.output_root:
        rows.append(("Results of this run", ws.period_root(Path(recipe.output_root), recipe.site, dates[0].year,
                                                           ws.doys_of(recipe, dates[0].year), recipe.run_name)))
    rows += [(f"Folder of '{k}' (changed)", v) for k, v in sorted(recipe.folders.items())]
    try:
        st = datacheck.check(recipe, cat, plan) if recipe.data_root and dates else []
        rows += [(f"Data: {x.label}", f"{x.folder}  -  {x.found} of {x.needed} found" +
                  (f"; missing {datacheck.compact(x.missing)}" if x.missing else "")) for x in st]
    except Exception:
        pass
    S.append(("2. Folders and data", _table(["Item", "Path / status"], [(_e(a), f"<code>{_e(b)}</code>") for a, b in rows])))
    # ---- 3 analyses
    rows = []
    for sid in plan:
        stp = cat.steps[sid]
        how = "required (core)" if stp.required else ("ticked" if sid in recipe.steps else "added (needed by another)")
        dflt = stp.option_defaults()
        opts = {**dflt, **{k: v for k, v in recipe.step_options.get(sid, {}).items() if k in dflt}}
        o = "<br>".join(f"{_e(next((x['label'] for x in stp.options if x['name'] == k), k))}: <b>{_e(v)}</b>"
                        for k, v in opts.items()) or "-"
        state = "" if stp.run is not None else " <i>(not wired yet - skipped)</i>"
        rows.append((_e(sid), _e(stp.title) + state, _e(how), o))
    S.append((f"3. Analyses ({len(plan)} steps, in run order)", _table(["Step", "Title", "Why it runs", "Options"], rows)))
    # ---- 4 plots
    rows = []
    for fid in recipe.figures:
        f = cat.figures.get(fid)
        if f is None:
            continue
        ok = f.step in plan and cat.steps[f.step].run is not None
        rows.append((_e(fid), _e(f.title), _e(f.step), "will be made" if ok else "<i>not made (step not in this run "
                                                                               "or not wired)</i>"))
    rng = None
    try:
        rng = figio.display_range(recipe)
    except ValueError as e:
        rng_txt = f"invalid: {e}"
    else:
        rng_txt = figio.range_label(rng) if rng else "the whole chosen period"
    S.append((f"4. Plots ({len(rows)} ticked)", _table(["Plot", "Title", "Step", "Status"], rows)
              + f"<p>Time span shown in the figures: <b>{_e(rng_txt)}</b></p>"))
    # ---- 5 models
    S.append(("5. Models and geometries", _table(["Setting", "Value"], [
        ("Models", _e(", ".join(recipe.models))), ("Geometries", _e(", ".join(recipe.geometries))),
        ("References", _e(", ".join(recipe.references)))])))
    # ---- 6 processing parameters
    eff, chg = params.effective(recipe), params.changed(recipe)
    S.append(("6. Processing parameters", _table(["Parameter", "Value", "Accepted value"], [
        (_e(params.LABELS.get(k, k)), f"<b>{_e(v)}</b>" + (" (changed)" if k in chg else ""),
         _e(params.DEFAULTS.get(k, ""))) for k, v in eff.items()])))
    # ---- 8 output
    S.append(("8. Output", _table(["Setting", "Value"], [
        ("Figure formats", _e(", ".join(figio.formats(recipe)))), ("Resolution", f"{recipe.dpi} dpi"),
        ("Run name", _e(recipe.run_name or "(none: the folder of these days)")),
        ("Recompute everything", "yes" if recipe.recompute_all else "no"),
        ("Continue with incomplete data", "yes" if recipe.run_incomplete else "no")])))
    if plan_rows:
        S.append(("9. Plan", _table(["Step", "Action", "Why"], [(_e(r.sid), _e(r.action), _e(r.detail))
                                                                for r in plan_rows])))
    S.append(("Recipe (JSON - save as a .json file to load these settings again)",
              f"<pre>{html.escape(json.dumps(asdict(recipe), indent=1), quote=False)}</pre>"))
    body = "".join(f"<h2>{_e(t)}</h2>{c}" for t, c in S)
    css = ("body{font-family:Segoe UI,Arial,sans-serif;margin:28px;color:#222;max-width:1200px}"
           "h1{color:#1e5a8a;margin-bottom:2px}h2{color:#1e5a8a;border-bottom:1px solid #ccd;padding-bottom:3px;"
           "margin-top:26px}table{border-collapse:collapse;width:100%;font-size:13px}td,th{border:1px solid #dde;"
           "padding:4px 8px;text-align:left;vertical-align:top}th{background:#eef3f8}code{font-size:12px}"
           "pre{background:#f6f8fa;padding:10px;font-size:11px;overflow:auto}.sub{color:#666}")
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>VTEC Studio settings</title><style>{css}"
            f"</style></head><body><h1>VTEC Studio - settings of a run</h1><div class='sub'>{now:%Y-%m-%d %H:%M:%S}"
            f" · VTEC Studio v{__version__}{(' · ' + _e(title_note)) if title_note else ''}</div>{body}</body></html>")


def save(recipe, cat=None, plan_rows=None, note: str = "", extra_dir: Path | None = None) -> Path:
    """Writes the report in <results>/History_settings (and a copy in extra_dir). Returns the path."""
    page = build(recipe, cat, plan_rows, note)
    d = history_dir(recipe)
    d.mkdir(parents=True, exist_ok=True)
    p = d / file_name(recipe)
    p.write_text(page, encoding="utf-8")
    if extra_dir is not None:
        try:
            (Path(extra_dir) / "settings.html").write_text(page, encoding="utf-8")
        except OSError:
            pass
    return p
