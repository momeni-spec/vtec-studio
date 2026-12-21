"""Layer 3 report: one HTML page per results folder, like the reports of layers 1 and 2.

<results folder>/products_<SITE>_<year>_report.html :
  steps of the last run (status, time, short result), key tables of the product (first rows + the mean over the
  period), every figure with its ID and title, the files of each output folder, and the log of the run.
Written at the end of every layer-3 run; can be rebuilt any time with build(root) (reads files only).
"""
from __future__ import annotations

import html
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import __version__

CSS = ("body{font-family:Segoe UI,Arial,sans-serif;margin:28px;color:#222;max-width:1250px}h1,h2{color:#1e5a8a}"
       "h2{border-bottom:1px solid #ccd;padding-bottom:3px;margin-top:28px}table{border-collapse:collapse;"
       "font-size:12px;margin:6px 0}td,th{border:1px solid #dde;padding:3px 7px;text-align:left}th{background:#eef3f8}"
       ".ok{color:#1f8a70;font-weight:600}.bad{color:#b3261e;font-weight:600}.na{color:#c77700;font-weight:600}"
       "img{max-width:100%;border:1px solid #eee}.sub{color:#666}figure{margin:14px 0}"
       "figcaption{font-size:13px;color:#333;margin:4px 0 2px}code{font-size:12px}")

# (title, pattern under outputs/, what it is) - shown in this order when present
KEY_TABLES = [
    ("Product: one line per day", "FINAL/*_daily_summary.csv", "days, satellites, epochs, levels, flags"),
    ("Level term L of the VEq uncertainty", "FINAL/*_level_terms.csv", "L per model and geometry"),
    ("Quality flags per day", "P3_01/year_qc_flags.csv", "reason of each flag (fit, GPS-vs-GLONASS, gaps ...)"),
    ("Daily processing: what ran per day", "P3_01/batch_status.csv", "status and time per day"),
    ("Comparison with the CODE GIM per day", "P3_02/gim_daily_*.csv", "daily mean / RMS of (product - GIM)"),
    ("M4 bias model per day", "P3_02/m4/m4_status_*.csv", "M4 status per day"),
    ("ROTI per day", "ROTI/roti_daily_*.csv", "median / p90 ROTI, share above the threshold, mean VEq"),
    ("ROTI-H hours per class and day", "ROTI_H/roti_h_classes_*.csv", "hourly ROTI after Kermarrec: hours per class"),
    ("Receiver DCB through the period (P3_04)", "P3_04/receiver_dcb_daily_*.csv", "M3, M4, L2.6, CODE per day"),
    ("Effective shell height per day (P3_05)", "P3_05/height_scan_daily_*.csv", "best shell height per day"),
    ("VEq step at 00 UT between days", "FINAL/SINGLE/*_day_boundary_steps.csv", "step per model at each boundary"),
]
MAX_ROWS = 40


def _esc(x) -> str:
    return html.escape(str(x))


def _table(f: Path, root: Path) -> str:
    try:
        T = pd.read_csv(f)
    except Exception as e:                                   # noqa: BLE001
        return f"<p class='na'>{_esc(f.name)}: not readable ({_esc(e)})</p>"
    num = T.select_dtypes("number")
    from .steps.cells import column_text
    T = T.rename(columns={c: column_text(str(c)) for c in T.columns})       # gim_cote_mean -> gim_station_mean
    num = T.select_dtypes("number")
    head = T.head(MAX_ROWS)
    out = (f"<div class='sub'><code>{_esc(f.relative_to(root))}</code> ({len(T)} rows"
           f"{f', first {MAX_ROWS} shown' if len(T) > MAX_ROWS else ''})</div>")
    out += head.to_html(index=False, float_format=lambda v: f"{v:.3f}", na_rep="", border=0)
    if len(T) > 1 and len(num.columns):
        m = num.mean(numeric_only=True).to_frame("mean over all rows").T
        out += "<div class='sub'>mean over all rows</div>" + m.to_html(index=False, float_format=lambda v: f"{v:.3f}",
                                                                      border=0)
    return out


def _steps(results: dict, log: list[str], cat) -> str:
    rows = []
    for sid, st in results.items():
        title = cat.steps[sid].title if cat is not None and sid in cat.steps else sid
        t = ""
        for ln in log:
            m = re.search(rf"{re.escape(title)}: done in ([0-9.]+) s(.*)$", ln)
            if m:
                t = f"{float(m.group(1)) / 60:.1f} min"
                extra = m.group(2).strip()
                st = st + (f" {extra}" if extra and st == "ok" else "")
        cls = "ok" if str(st).startswith("ok") else ("bad" if str(st).startswith("error") else "na")
        rows.append(f"<tr><td>{_esc(sid)}</td><td>{_esc(title)}</td><td class='{cls}'>{_esc(st)}</td>"
                    f"<td>{_esc(t)}</td></tr>")
    return ("<table><tr><th>Step</th><th>Title</th><th>Status</th><th>Time</th></tr>" + "".join(rows) + "</table>")


def split_notes(log: list[str]) -> tuple[list[str], list[str]]:
    """v0.21.15: the notes of the original study (COTE) leave the main log of the report and go to a closed
    'Background' box - kept, but no COTE text among this station's results (ONSA report, 10 Dec 2026)."""
    from .steps.cells import NOTE_MARK
    mark = NOTE_MARK.strip()
    main, notes = [], []
    for ln in log:
        (notes if mark in ln else main).append(ln)
    return main, notes


def build(root: str | Path, site: str = "", year: int | None = None, results: dict | None = None,
          log: list[str] | None = None, cat=None, summary: dict | None = None) -> Path:
    """Writes <root>/products_<SITE>_<year>_report.html and returns its path."""
    root = Path(root)
    o = root / "outputs"
    m = re.match(r"([A-Za-z0-9]{4})_(\d{4})_", root.name)
    site = (site or (m.group(1) if m else "SITE")).upper()
    year = int(year or (m.group(2) if m else 0))
    days = sorted(o.glob(f"FINAL/{site}_{year}*_veq.csv"))
    doys = [int(f.name[len(site) + 5:len(site) + 8]) for f in days if f.name[len(site) + 5:len(site) + 8].isdigit()]
    parts = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>VTEC products {site} {year}</title>"
             f"<style>{CSS}</style></head><body><h1>4 · VTEC products of {site} {year}</h1>",
             f"<div class='sub'>VTEC Studio v{__version__} &middot; {datetime.now():%Y-%m-%d %H:%M} &middot; results "
             f"<code>{_esc(root)}</code></div>",
             f"<p>Product days: <b>{len(doys)}</b>" + (f" (DOY {_runs_txt(doys)})" if doys else "") +
             ". The product itself is in <code>outputs/FINAL</code> (one file per day; every column explained in "
             f"<code>README_{site}_{year}_VTEC.txt</code>).</p>"]
    box = ""
    if summary:
        from . import runcheck
        box = runcheck.box_html(summary, f"{site} {year}")
        parts.append(box)
    if results:
        parts.append("<h2>Steps of the last run</h2>" + _steps(results, log or [], cat))
    parts.append("<h2>Key tables</h2>")
    shown = 0
    for title, pat, what in KEY_TABLES:
        fs = sorted(o.glob(pat))
        if not fs:
            continue
        shown += 1
        parts.append(f"<h3>{_esc(title)}</h3><div class='sub'>{_esc(what)}</div>" + _table(fs[-1], root))
    rf = sorted(o.glob("ROTI/roti_threshold_*.txt"))
    if rf:
        parts.append(f"<p>ROTI threshold of the station: <b>{_esc(rf[-1].read_text(encoding='utf-8').strip())}</b></p>")
    if not shown:
        parts.append("<p class='na'>No product table yet - the run did not reach the export.</p>")
    figs = sorted(p for p in (o / "FIGURES").glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    parts.append(f"<h2>Figures ({len(figs)})</h2>")
    for f in figs:
        fid = f.name.split("_")[0]
        title = ""
        if cat is not None and fid in getattr(cat, "figures", {}):
            title = cat.figures[fid].title
        note = f.with_name(f.stem + "_data.txt")
        src = ""
        if note.exists():
            lines = note.read_text(encoding="utf-8").splitlines()
            shown_files = [ln.strip() for ln in lines[3:] if ln.startswith("  ")][:3]
            src = "<br>".join(f"<code>{_esc(s)}</code>" for s in shown_files)
        parts.append(f"<figure><figcaption><b>{_esc(fid)}</b> {_esc(title)} &middot; <code>{_esc(f.name)}</code>"
                     + (f"<br><span class='sub'>data: </span>{src}" if src else "") +
                     f"</figcaption><img src='outputs/FIGURES/{_esc(f.name)}'></figure>")
    parts.append("<h2>Files</h2><table><tr><th>Folder</th><th>Files</th><th>Size</th></tr>")
    for d in sorted({p.parent for p in o.rglob("*") if p.is_file()}):
        fs = [p for p in d.iterdir() if p.is_file()]
        size = sum(p.stat().st_size for p in fs)
        parts.append(f"<tr><td><code>{_esc(d.relative_to(root))}</code></td><td>{len(fs)}</td>"
                     f"<td>{size / 1e6:.1f} MB</td></tr>")
    parts.append("</table>")
    if log:
        from .steps.cells import NOTE_MARK, column_text
        main, notes = split_notes(log)
        parts.append("<h2>Log of the run</h2><pre style='font-size:11px;background:#f6f8fa;padding:10px;"
                     "white-space:pre-wrap'>" + _esc(column_text("\n".join(main))) + "</pre>")
        if notes:
            parts.append("<details><summary>Background: notes of the original study (written for COTE, Antarctica - "
                         "they describe that station, not this one)</summary><pre style='font-size:11px;"
                         "background:#fafafa;padding:10px;white-space:pre-wrap'>"
                         + _esc("\n".join(n.replace(NOTE_MARK, "") for n in notes)) + "</pre></details>")
    if box:
        parts.append("<h2>Summary of the run</h2>" + box)
    parts.append("</body></html>")
    out = root / f"products_{site}_{year}_report.html"
    out.write_text("".join(parts), encoding="utf-8")
    return out


def _runs_txt(doys) -> str:
    """v0.22.3: the real day ranges (ONS1 2024: 'DOY 001-073' hid the gap 047-049)."""
    from .runcheck import _runs
    return _runs(doys)
