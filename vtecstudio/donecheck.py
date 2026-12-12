"""Before every Run (v0.22.3, user 12 Dec 2026: "before each run, check whether it was run already, or whether results
with a high score are there and need no new run - be careful"): what is already there, in plain words.

Every function only READS files and returns
    {"verdict": "none" | "good" | "incomplete" | "changed", "title": str, "lines": [str], "score": int | None}
    none        nothing made yet (or not comparable): run normally
    good        made, score >= GOOD, no error, nothing left to compute -> the page offers 1 use it / 2 run again
    incomplete  made, but an error, missing days or a low score -> a run is advised (it continues; finished work kept)
    changed     made, but settings or inputs changed since -> a run is advised (it says what is recomputed)
2 · Global data has its own check (globalprod.reuse_check, v0.22.2).
"""
from __future__ import annotations

import json
from pathlib import Path

GOOD = 85


def _read(p: Path) -> dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _score_line(c: dict) -> str:
    return f"score {c.get('score')} / 100 ({str(c.get('grade', '')).split(' - ')[0]})" if c else "no score"


# ===================================================================== 3 · Station check
def station(results, site: str, year: int, days: list[int], force: bool = False) -> dict:
    from . import stationprod as sp
    out = sp.root(results, site, year)
    mf = sp.status(results, site, year)
    if not mf:
        return {"verdict": "none", "title": "", "lines": [], "score": None}
    c = _read(out / "summary.json")
    have = {int(f.stem) for f in (out / "days").glob("*.json") if f.stem.isdigit()}
    want = set(int(d) for d in days) if days else have
    todo = sorted(want - have)
    made = f"made {mf.get('time', '?')} ({mf.get('made_by', '')}), {mf.get('days', len(have))} days"
    lines = [made + "; " + _score_line(c)]
    probs = list(c.get("errors") or []) + list(c.get("problems") or [])
    from .runcheck import _runs
    if force:
        return {"verdict": "changed", "title": "'Scan every day again' is ticked: every day is read again",
                "lines": lines, "score": c.get("score"), "todo": sorted(want)}
    if todo:
        lines.append(f"{len(todo)} of {len(want)} chosen days are not scanned yet (DOY {_runs(todo)}): only these are "
                     "read; the others are kept")
        return {"verdict": "incomplete", "title": f"Checked before, but {len(todo)} chosen days are new",
                "lines": lines + probs[:4], "score": c.get("score"), "todo": todo}
    if c.get("errors") or (c.get("score") is not None and int(c["score"]) < GOOD):
        return {"verdict": "incomplete", "title": f"Checked before, but the last run had "
                                                  f"{'errors' if c.get('errors') else 'a low score'} - a run is advised",
                "lines": lines + probs[:4], "score": c.get("score"), "todo": []}
    lines.append("every chosen day is already scanned (a run re-reads only days whose file or orbits changed, and "
                 "redraws the tables and figures)")
    return {"verdict": "good", "title": f"Already done - {_score_line(c)} - nothing new to compute",
            "lines": lines, "score": c.get("score"), "todo": []}


# ===================================================================== 4 · VTEC products
def products(P, period: Path | None = None) -> dict:
    """P = planner.make(...) for the chosen settings (the same decision the runner makes)."""
    period = Path(period or P.folder)
    if P.new_folder or not (period / "outputs").exists():
        return {"verdict": "none", "title": "", "lines": [], "score": None}
    c = _read(period / "last_summary.json")
    work = P.working
    lines = [_score_line(c) + f" (last run, {period.name})"]
    probs = list(c.get("errors") or []) + [p for p in (c.get("problems") or []) if "NO final" in p or "OUT OF" in p]
    if work:
        changed = [r for r in work if r.action == "recompute"]
        cont = [r for r in work if r.action == "compute"]
        lines += [f"{r.sid}: {r.detail}" for r in (changed + cont)[:8]]
        if probs:
            return {"verdict": "incomplete", "title": "Last run did not finish everything - run again to complete it "
                                                      "(finished days are kept)",
                    "lines": lines + probs[:3], "score": c.get("score")}
        return {"verdict": "changed", "title": "Settings or inputs changed since the last run - "
                                               f"{len(work)} step(s) compute again",
                "lines": lines, "score": c.get("score")}
    if probs or (c.get("score") is not None and int(c["score"]) < GOOD):
        return {"verdict": "incomplete", "title": "Nothing new to compute, but the last run had problems - check them "
                                                  "before using the results", "lines": lines + probs[:4],
                "score": c.get("score")}
    if not c:
        return {"verdict": "none", "title": "", "lines": [], "score": None}
    lines.append("every step reuses its saved results with the same settings and inputs")
    return {"verdict": "good", "title": f"Already done - {_score_line(c)} - nothing new to compute",
            "lines": lines, "score": c.get("score")}


# ===================================================================== Storm analysis
def storm(folder, opt) -> dict:
    from . import storm as stm
    p, how = stm.storm_dir(Path(folder), opt)
    if "same settings" not in how:
        return {"verdict": "none", "title": "", "lines": [how] if how else [], "score": None}
    c = _read(p / "summary_check.json")
    lines = [f"{p.name}: {_score_line(c)}; made {_mtime(p / 'summary.txt')}"]
    if c.get("errors") or (c.get("score") is not None and int(c["score"]) < GOOD) or not c:
        return {"verdict": "incomplete", "title": "Analysed before with these settings, but "
                                                  + ("it had errors" if c.get("errors") else "the score is low"
                                                     if c else "without a summary") + " - a run is advised",
                "lines": lines + list(c.get("problems") or [])[:3], "score": c.get("score")}
    try:                                              # the product changed after the storm analysis?
        newer = max((f.stat().st_mtime for f in (Path(folder) / "outputs" / "FINAL").glob("*_veq.csv")), default=0)
        if newer > (p / "summary.txt").stat().st_mtime:
            return {"verdict": "changed", "title": "Analysed before, but the VTEC product is newer - run again",
                    "lines": lines, "score": c.get("score")}
    except OSError:
        pass
    return {"verdict": "good", "title": f"Already analysed with these settings - {_score_line(c)}",
            "lines": lines + ["a new run replaces these results (same folder)"], "score": c.get("score")}


def _mtime(f: Path) -> str:
    import time
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(Path(f).stat().st_mtime))
    except OSError:
        return "?"
