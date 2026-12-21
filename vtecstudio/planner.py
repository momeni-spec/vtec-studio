"""The plan shown before Run (last panel) and used by the runner: for every step, will it reuse saved results or
compute, and why. The same functions decide in the runner, so the preview is what happens."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import workspace as ws
from .recipe import Recipe, load_profile
from .registry import Catalog

MIN_PER_DAY_DAILY = 0.7            # measured on the user's PC (DOY 50-75: 37-47 s per day)


@dataclass
class Row:
    sid: str
    title: str
    action: str                     # reuse | compute | recompute | new | skip
    detail: str
    minutes: float = 0.0
    peak_mb: float = 0.0            # v0.22.3: measured peak memory of the step (0 = not measured yet)
    measured: bool = False          # minutes / peak from earlier runs on this computer


@dataclass
class Plan:
    folder: Path
    cache: Path
    new_folder: bool
    rows: list[Row] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def minutes(self) -> float:
        return sum(r.minutes for r in self.rows)

    @property
    def working(self) -> list:
        return [r for r in self.rows if r.action in ("compute", "recompute") and r.minutes > 0.1]

    @property
    def peak_mb(self) -> float:
        """v0.22.3: the largest measured peak memory of the steps that compute (steps run one after another)."""
        return max((r.peak_mb for r in self.rows if r.action in ("compute", "recompute")), default=0.0)

    @property
    def measured_here(self) -> bool:
        return all(r.measured for r in self.working)

    def estimate_text(self) -> str:
        from . import sysres
        return sysres.estimate_line(self.minutes, self.peak_mb or None, self.measured_here)[0]

    OUTPUT_OF = {"P3_03_C1": "the VTEC product (FINAL)", "P3_03_C5": "E4 every 30 s (FINAL\\HIGHRATE)",
                 "P3_02_C2": "M4 bias model files (P3_02\\m4)", "P3_02_C1": "GIM comparison tables (P3_02)",
                 "P3_01_C3": "quality flags (P3_01)", "P3_01_C4": "arcs / slips per satellite (P3_01\\cell4)",
                 "P1_03": "epochs and gaps tables (P1_03)", "P1_04": "signal census (P1_04)"}

    def effects(self) -> tuple[list[str], list[str]]:
        """(replaced, kept): what this run overwrites in the results folder and what stays as it is."""
        if self.new_folder:
            return [], ["nothing to replace: a new results folder is created for these days"]
        rep, keep = ["figures (FIGURES) and HTML reports (logs): replaced by this run's"], []
        for r in self.rows:
            name = self.OUTPUT_OF.get(r.sid)
            if r.sid == "P3_01_C2":
                (rep if r.action == "compute" else keep).append(
                    "daily processing in the shared cache: " + ("the days listed above are processed"
                                                               if r.action == "compute" else "all days reused"))
            elif name and r.action == "recompute":
                rep.append(f"{name} - {r.detail}")
            elif name and r.action == "reuse":
                keep.append(name)
            elif name and r.action == "compute":
                rep.append(f"{name} - missing parts are added")
        keep.append("the records of earlier runs (runs\\) and every other results folder")
        return rep, keep

    def text(self) -> str:
        rep, keep = self.effects()
        out = [f"results folder: {self.folder}" + ("  (new)" if self.new_folder else ""),
               f"shared cache:   {self.cache}"] + [f"note: {n}" for n in self.notes]
        out += [f"  {r.sid:<9} {r.action:<10} {r.detail}" for r in self.rows]
        out += ["this run replaces:"] + [f"  - {x}" for x in rep] + ["this run keeps:"] + [f"  - {x}" for x in keep]
        out.append(f"estimated time: ~{self.minutes:.0f} min")
        out.append("estimate: " + self.estimate_text())
        return "\n".join(out)


def frozen_path(recipe: Recipe, cache: Path | None = None) -> Path:
    from . import legacy, stationcfg
    if cache is not None:
        return stationcfg.frozen_path(recipe, cache)
    f = (recipe.step_options.get("P3_01_C2") or {}).get("frozen_file")
    return Path(f) if f else legacy.OUTPUTS / "frozen_phase3.json"


def nav_files(recipe: Recipe, cache: Path, year: int) -> list[Path]:
    """The navigation tables the run will use (same search order as step P1_05)."""
    o = recipe.step_options.get("P1_05") or {}
    folders = ([Path(o["nav_folder"])] if o.get("nav_folder") else []) + [cache / "outputs" / "P1_05"] + \
        ([Path(o["legacy_project"]) / "outputs" / "P1_05"] if o.get("legacy_project") else [])
    for f in folders:
        g, r = f / f"nav_clean_gps_{year}.csv.gz", f / f"nav_clean_glo_{year}.csv.gz"
        if g.exists() and r.exists():
            return [g, r]
    return []


def systems_of(recipe: Recipe) -> str:
    from . import params
    return params.effective(recipe)["systems"]


def daily_fingerprint(recipe: Recipe, cache: Path, year: int) -> ws.DailyFingerprint:
    from . import params
    phys = {k: v for k, v in params.changed(recipe).items() if k in ("el_mask", "shell_h_km", "mslm_alpha")}
    return ws.DailyFingerprint(recipe, load_profile(recipe.site), cache, systems_of(recipe), frozen_path(recipe, cache),
                               nav_files(recipe, cache, year), phys)


def cell_src(cat: Catalog, sid: str) -> str:
    """Code a step runs: its original cell; for a step written in the program (no cell), its module source - so a
    new program version of such a step recomputes its results."""
    st = cat.steps[sid]
    if not st.cell:
        import inspect
        try:
            return inspect.getsource(inspect.getmodule(st.run)) if st.run is not None else ""
        except (OSError, TypeError):
            return ""
    from .steps.cells import cell_source, ADAPT_REV
    try:
        return cell_source(st.cell) + ADAPT_REV.get(sid, "")
    except (OSError, ValueError, IndexError):
        return ""


RESUMABLE_STATUS = {"P3_02_C2": "outputs/P3_02/m4/m4_status_{y}.csv", "P3_03_C1": "outputs/FINAL/export_status_{y}.csv"}


def done_days(period: Path, sid: str, year: int, doys) -> int:
    """Days a resumable cell finished in an earlier run (its own status file; options are checked by the cell)."""
    f = RESUMABLE_STATUS.get(sid)
    if not f:
        return 0
    try:
        import pandas as pd
        S = pd.read_csv(period / f.format(y=year), usecols=["doy", "status"])
        return int(S[(S.status == "ok") & S.doy.isin(list(doys))].doy.nunique())
    except (OSError, ValueError, KeyError):
        return 0


def make(recipe: Recipe, cat: Catalog, plan: list[str]) -> Plan:
    out = Path(recipe.output_root or ".").expanduser()
    years = sorted({d.year for d in recipe.dates()})
    y0 = years[0]
    period = ws.period_root(out, recipe.site, y0, ws.doys_of(recipe, y0), recipe.run_name)
    cache = ws.cache_root(out, recipe.site, y0, ws.cache_tag(recipe))
    P = Plan(folder=period, cache=cache, new_folder=not (period / "outputs").exists())
    if len(years) > 1:
        P.notes.append("the period crosses a year end: it runs year by year, one results folder per year (" + ", ".join(
            ws.period_root(out, recipe.site, y, ws.doys_of(recipe, y), recipe.run_name).name for y in years) + ")")
    if not cache.exists() and any((out / n / "outputs" / "P3_01" / "batch_status.csv").exists()
                                  for n in (f"{recipe.site.upper()}_{y0}", str(y0))):
        P.notes.append("results of an earlier version are moved into the new layout first (nothing is recomputed)")
    force_all = bool(recipe.recompute_all)
    n = len(recipe.dates())
    recs = ws.step_records(period)
    fps: dict[str, str] = {}
    daily_hash = ""
    from .steps.cells import CACHE_STEPS as cache_steps, _opt_record_file as opt_record   # v0.21.13: shown in 4.7
    from .steps.cells import RESUMABLE
    from . import sysres

    def timing(sid: str, default_min_per_day: float) -> tuple[float, float, bool]:
        """(minutes per day, peak MB, measured here) - v0.22.3: from earlier runs, else the catalogue's value."""
        m = sysres.measured(out, sid)
        if m and m.get("sec_per_day"):
            return m["sec_per_day"] / 60.0, float(m.get("peak_mb") or 0.0), bool(m["here"])
        return default_min_per_day, float((m or {}).get("peak_mb") or 0.0), False

    for sid in plan:
        st = cat.steps[sid]
        if st.run is None:
            P.rows.append(Row(sid, st.title, "skip", "not wired yet in this version"))
            continue
        if sid in ("P1_01", "P1_05"):
            fps[sid] = ws.h(sid, {**st.option_defaults(), **(recipe.step_options.get(sid) or {})})   # as the runner
            P.rows.append(Row(sid, st.title, "compute" if sid == "P1_01" else "reuse",
                              "lists the files (seconds)" if sid == "P1_01" else "reuses the screened navigation tables",
                              0.05))
            continue
        if sid == ws.DAILY_STEP:
            fp = daily_fingerprint(recipe, cache, y0)
            nav = nav_files(recipe, cache, y0)
            force = force_all or bool((recipe.step_options.get(sid) or {}).get("force"))
            parts, mins = [], 0.0
            mpd, pk, here = timing(sid, MIN_PER_DAY_DAILY)
            for y in years:
                dp = ws.daily_plan(ws.cache_root(out, recipe.site, y, ws.cache_tag(recipe)), y, ws.doys_of(recipe, y),
                                   fp, force)
                k = len(dp["new"]) + len(dp["changed"])
                mins += k * mpd
                parts.append(f"{y}: {len(dp['reuse']) + len(dp['adopt'])} reused"
                             + (f" ({len(dp['adopt'])} from an earlier version)" if dp["adopt"] else "")
                             + f", {len(dp['new'])} new" + (f", {len(dp['changed'])} recomputed ("
                             + ("you asked" if force else "inputs or settings changed") + ")" if dp["changed"] else ""))
            if not nav:
                parts.append("navigation tables not found yet (step P1_05 looks for them)")
            daily_hash = ws.period_daily_hash(cache, y0, ws.doys_of(recipe, y0), fp)
            fps[sid] = daily_hash
            P.rows.append(Row(sid, st.title, "compute" if mins else "reuse", "; ".join(parts), mins,
                              pk if mins else 0.0, here))
            continue
        fp, parts = ws.step_fp(cat, recipe, sid, daily_hash, fps, cell_src(cat, sid), period)
        fps[sid] = fp
        rec = recs.get(sid)
        mpd, pk, here = timing(sid, st.minutes_per_day)
        full = mpd * n
        if force_all:
            P.rows.append(Row(sid, st.title, "recompute", "you asked to recompute everything", full, pk, here))
        elif P.new_folder or rec is None:
            P.rows.append(Row(sid, st.title, "compute", "computed for these days", full, pk, here))
        elif rec["fp"] == fp and sid in cache_steps and not opt_record(period, sid).exists():
            P.rows.append(Row(sid, st.title, "recompute", "its own caches (E4 files, year tables) are rebuilt once: "
                                                          "first run with a record of the options they were made with",
                              full, pk, here))
        elif rec["fp"] == fp:
            P.rows.append(Row(sid, st.title, "reuse", "same settings and inputs: reuses its saved results "
                                                      "(tables and figures are redrawn)", 0.02 * n))
        elif rec["fp"] == "failed" and sid in RESUMABLE:      # v0.22.3: continues, keeps the finished days
            k = done_days(period, sid, y0, ws.doys_of(recipe, y0))
            P.rows.append(Row(sid, st.title, "compute", f"its last run did not finish: continues - {k} of {n} days "
                                                        "already done are kept", mpd * max(0, n - k), pk, here))
        elif rec["fp"] == "failed":
            P.rows.append(Row(sid, st.title, "recompute", "its last run did not finish", full, pk, here))
        else:
            P.rows.append(Row(sid, st.title, "recompute", ws.why_changed(rec, parts), full, pk, here))
    return P
