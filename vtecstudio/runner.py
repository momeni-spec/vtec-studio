"""Runs a plan (ordered step ids) in a background thread and reports progress.

Folders (see workspace.py): <results>/<SITE>_<year>_DOY<days>[_name]/ holds the results of one period
(outputs/FINAL, FIGURES, logs, intermediates; runs/<date_time>/ = recipe, log, plan, executed cells);
<results>/_cache/<SITE>_<year>/ holds the shared daily processing and navigation tables, reused by fingerprint.
"""
from __future__ import annotations

import os
import threading
import json
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import planner, registry, sysres
from . import workspace as ws
from .recipe import Recipe, load_profile
from .registry import Catalog

UNFINISHED = "its last run did not finish"          # steps/cells.py RESUMABLE cells continue instead


@dataclass
class Context:
    """What a step function receives."""
    recipe: Recipe
    profile: dict
    out_dir: Path
    run_dir: Path
    plan: list[str]
    step_id: str = ""
    _log: list = field(default_factory=list)
    _progress: dict = field(default_factory=dict)
    cancel: threading.Event = field(default_factory=threading.Event)
    shared: dict = field(default_factory=dict)          # values handed from one step to the next in a run
    cat: Catalog | None = None
    _ready: set = field(default_factory=set)
    _fig_said: set = field(default_factory=set)

    def options(self, step_id: str) -> dict:
        """Step options chosen on the page (defaults from the catalogue are filled in by the page / recipe)."""
        return dict(self.recipe.step_options.get(step_id, {}))

    def year_root(self, year: int) -> Path:
        """The results folder of the chosen period in this year (<results>/<SITE>_<year>_DOY..). Its outputs/ has
        the same layout as the notebooks' PyTecGg\\outputs; outputs/P3_01/days and outputs/P1_05 are links to the
        cache. The original cells run with COTE_PROJECT = this folder."""
        p = ws.period_root(self.out_dir, self.recipe.site, year, ws.doys_of(self.recipe, year), self.recipe.run_name)
        if p not in self._ready:
            (p / "outputs" / "P3_01").mkdir(parents=True, exist_ok=True)
            for rel in ws.SHARED:
                ws.link_dir(p / "outputs" / rel, self.cache_root(year) / "outputs" / rel)
            self._ready.add(p)
        return p

    def cache_root(self, year: int) -> Path:
        """<results>/_cache/<SITE>_<year>: daily processing and navigation tables, shared by all periods."""
        c = ws.cache_root(self.out_dir, self.recipe.site, year, ws.cache_tag(self.recipe))   # v0.22.14: per configuration
        (c / "outputs" / "P3_01" / "days").mkdir(parents=True, exist_ok=True)
        (c / "outputs" / "P1_05").mkdir(parents=True, exist_ok=True)
        return c

    # ------------------------------------------------------------ fingerprints (workspace.py)
    def daily_fp(self, year: int) -> ws.DailyFingerprint:
        return planner.daily_fingerprint(self.recipe, self.cache_root(year), year)

    def step_fingerprint(self, sid: str):
        """(fp, parts) of a period step, from the same function as the plan preview."""
        if sid == ws.DAILY_STEP:
            y = self.years()[0]
            fp = ws.period_daily_hash(self.cache_root(y), y, ws.doys_of(self.recipe, y), self.daily_fp(y))
            self.shared["daily_hash"] = fp
            return fp, {}
        if sid in ("P1_01", "P1_05"):
            return (ws.h(sid, {**self.cat.steps[sid].option_defaults(), **(self.recipe.step_options.get(sid) or {})}), {})
        return ws.step_fp(self.cat, self.recipe, sid, self.shared.get("daily_hash", ""), self.shared.setdefault("fps", {}),
                          planner.cell_src(self.cat, sid), self.year_root(self.years()[0]))

    def forced(self, sid: str) -> str:
        """'' = no; otherwise the reason why this step recomputes everything for the period."""
        if self.recipe.recompute_all:
            return "you asked to recompute everything"
        if self.shared.get("redone_days"):            # stored daily results that were impossible were computed again
            d = self.shared["redone_days"]
            return (f"{len(d)} day(s) of the daily processing were computed again because their stored result was "
                    f"physically impossible (DOY {', '.join(f'{x:03d}' for x in d[:6])}{' ...' if len(d) > 6 else ''})")
        fp, parts = self.shared["fp_now"][sid]
        rec = ws.step_records(self.year_root(self.years()[0])).get(sid)
        if rec is None or rec["fp"] == fp:
            return ""
        return UNFINISHED if rec["fp"] == "failed" else ws.why_changed(rec, parts)

    def years(self) -> list[int]:
        return sorted({d.year for d in self.recipe.dates()})

    def n_days(self) -> int:
        return len(self.recipe.dates())

    def log(self, msg: str) -> None:
        line = f"{datetime.now():%H:%M:%S}  [{self.step_id or 'run'}]  {msg}"
        self._log.append(line)
        with open(self.run_dir / "run_log.txt", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def progress(self, frac: float, msg: str = "") -> None:
        self._progress.update(step_frac=max(0.0, min(1.0, frac)), step_msg=msg)

    def wants_figure(self, fig_id: str) -> bool:
        """Ticked in 4.2 - and (v0.22.24) the period has the days the figure needs (shortperiod.FIG_MIN_DAYS): a
        figure of days through the period is not drawn for a period shorter than that (said once in the log)."""
        if fig_id not in self.recipe.figures:
            return False
        from . import shortperiod
        try:
            n = self.n_days()
        except ValueError:
            return True
        if shortperiod.fig_ok(fig_id, n):
            return True
        if fig_id not in self._fig_said:
            self._fig_said.add(fig_id)
            self.log(shortperiod.fig_reason(fig_id, n) + " (its table / CSV is still written)")
        return False

    def save_table(self, df, path: Path, **kw) -> Path:
        """Writes a CSV; if Windows refuses because the file is open (e.g. in Excel), writes a time-stamped copy
        next to it instead of failing, and says so in the log."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        kw.setdefault("index", False)
        try:
            df.to_csv(path, **kw)
            return path
        except PermissionError:
            alt = path.with_name(f"{path.stem}_{datetime.now():%H%M%S}{path.suffix}")
            df.to_csv(alt, **kw)
            self.log(f"WARNING: {path.name} is open in another program (Excel?) - written as {alt.name} instead. "
                     "Close the file before the next run.")
            return alt


@dataclass
class RunState:
    running: bool = False
    done: bool = False
    current: str = ""
    index: int = 0
    total: int = 0
    results: dict = field(default_factory=dict)       # step id -> "ok" | "not wired yet" | "error: ..." | "cancelled"
    ctx: Context | None = None

    @property
    def fraction(self) -> float:
        if not self.total:
            return 0.0
        f = (self.ctx._progress.get("step_frac", 0.0) if self.ctx else 0.0)
        return min(1.0, (self.index + (f if self.running else 0)) / self.total)


def _upstream(cat: Catalog, sid: str) -> list[str]:
    seen, stack = [], list(cat.steps[sid].depends_on)
    while stack:
        d = stack.pop()
        if d not in seen:
            seen.append(d)
            stack += cat.steps[d].depends_on
    return seen


def prepare(recipe: Recipe, cat: Catalog, plan: list[str], log_early: list) -> Path:
    """Moves an old layout (once), creates the period folder and its run folder, clears the figures and reports of
    the previous run of this folder (they are re-made by this run). Returns the run folder."""
    out = Path(recipe.output_root or ".").expanduser()
    years = sorted({d.year for d in recipe.dates()})
    for y in years:
        ws.migrate(out, recipe.site, y, log=log_early.append)
    period = ws.period_root(out, recipe.site, years[0], ws.doys_of(recipe, years[0]), recipe.run_name)
    run_dir = period / "runs" / datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    # only the figures and logs of the steps of this run are re-made; those of other steps stay (v0.21.1: a run of a
    # few steps removed every figure of the folder)
    figs = {f.id for sid in plan if sid in cat.steps for f in cat.steps[sid].figures}
    books = {cat.steps[sid].cell.split("#")[0] for sid in plan if sid in cat.steps and getattr(cat.steps[sid], "cell", None)}
    for y in years:
        o = ws.period_root(out, recipe.site, y, ws.doys_of(recipe, y), recipe.run_name) / "outputs"
        old = [f for pat in ("*.png", "*.jpg", "*.jpeg", "*.pdf", "*.svg", "*_data.txt") for f in (o / "FIGURES").glob(pat)
               if f.name.split("_")[0] in figs]
        old += [f for pat in ("*_log.html", "*_log.json") for f in (o / "logs").glob(pat)
                if f.name.rsplit("_log.", 1)[0] in books]
        for f in old:
            try:
                f.unlink()
            except OSError:
                log_early.append(f"could not remove the old {f.name} (open in another program?)")
    return run_dir


def start(recipe: Recipe, cat: Catalog, plan: list[str], state: RunState) -> RunState:
    """Runs the plan in a thread. A period across a year end runs year by year (one results folder per year,
    as the daily cache and the period folders are per year); the log and progress cover all of them."""
    # v0.21.11: the run works on a FROZEN copy of the recipe. Before, a one-year run shared the object of the GUI, so a
    # change in the Project page during a long run (e.g. another data folder) reached the running steps: the TRO1
    # 2024 run took the POTS GIM folder in P3_05 and lost the station position (COTE's in P3_03 Cell 2).
    import copy as _copy
    recipe = _copy.deepcopy(recipe)
    parts = recipe.year_parts()
    if len(parts) == 1:
        return _start_one(parts[0], cat, plan, state)
    state.__init__(running=True, total=len(plan) * len(parts))

    def chain():
        prev_log: list[str] = []
        results: dict = {}
        for k, sub in enumerate(parts):
            one = RunState()
            _start_one(sub, cat, plan, one, log_head=prev_log + [
                f"period across a year end: part {k + 1} of {len(parts)} = {sub.years[0]} "
                f"({len(sub.dates())} days); each year has its own results folder"])
            state.ctx = one.ctx
            while not one.done:
                state.index = k * len(plan) + one.index
                state.current = one.current
                if state.ctx.cancel.is_set():
                    pass
                time.sleep(0.3)
            for sid, v in one.results.items():
                if sid not in results or not str(v).startswith("ok"):
                    results[sid] = v if sid not in results or str(results[sid]).startswith("ok") else results[sid]
            prev_log = list(one.ctx._log)
            if one.ctx.cancel.is_set():
                break
        state.results = results
        state.index = state.total
        state.running, state.done = False, True

    threading.Thread(target=chain, daemon=True).start()
    for _ in range(50):                                  # the GUI reads state.ctx at once
        if state.ctx is not None:
            break
        time.sleep(0.05)
    return state


def _start_one(recipe: Recipe, cat: Catalog, plan: list[str], state: RunState,
               log_head: list[str] | None = None) -> RunState:
    out = Path(recipe.output_root or ".").expanduser()
    for sid in plan:                                     # fill option defaults so the saved recipe is complete
        recipe.step_options[sid] = {**cat.steps[sid].option_defaults(), **recipe.step_options.get(sid, {})}
    early: list[str] = []
    run_dir = prepare(recipe, cat, plan, early)
    recipe.save(run_dir / "recipe.json")
    ctx = Context(recipe=recipe, profile=load_profile(recipe.site), out_dir=out, run_dir=run_dir, plan=plan, cat=cat)
    if log_head:
        ctx._log.extend(log_head)
    state.__init__(running=True, total=len(plan), ctx=ctx)

    def work():
        t0 = time.time()
        ctx.log(f"run started: {len(plan)} steps, {len(recipe.dates())} days, models {recipe.models}")
        try:
            from . import envinfo
            ctx.log(envinfo.line())
        except Exception:                                      # noqa: BLE001
            pass
        ctx.log(f"station {recipe.site.upper()}, data folder {recipe.data_root} (fixed for this run: changes in the "
                "Project page during the run do not reach it)")
        from . import sysres
        ctx.log(sysres.ram_line() + " (v0.22.3: the peak memory of every step is written below and kept for the "
                "estimate next to the Run button)")
        for m in early:
            ctx.log(m)
        try:
            pl = planner.make(recipe, cat, plan)
            (run_dir / "plan.txt").write_text(pl.text(), encoding="utf-8")
            try:
                from . import settings_report
                sp = settings_report.save(recipe, cat, pl.rows, "written when the run started", extra_dir=run_dir)
                ctx.log(f"settings of this run: {sp}")
            except Exception as e:                       # information only
                ctx.log(f"settings report not written: {e}")
            ctx.log(f"results folder {pl.folder}; plan: " + "; ".join(f"{r.sid} {r.action}" for r in pl.rows))
            ctx.shared["plan_actions"] = {r.sid: r.action for r in pl.rows}
            ctx.log("estimate: " + pl.estimate_text())
        except Exception as e:                           # the plan is information only
            ctx.log(f"plan preview not available: {e}")
        ctx.shared["fp_now"] = {}
        from . import params as _params
        ctx.log(f"processing parameters: {_params.describe(recipe)}")
        from . import figio as _figio
        try:
            _rng = _figio.display_range(recipe)
        except ValueError as e:
            _rng = None
            ctx.log(f"display range ignored: {e}")
        ctx.log(f"figures: {', '.join(_figio.formats(recipe))}, {recipe.dpi} dpi; shown for "
                + (_figio.range_label(_rng) if _rng else "the whole period"))
        try:                                         # v0.22.24: what a short period cannot give (said at the start)
            from . import shortperiod as _sp
            for _l in _sp.notice_lines(len(recipe.dates())):
                ctx.log(_l)
        except ValueError:
            pass
        try:
            pf = ctx.year_root(ctx.years()[0]) / "outputs" / "processing_parameters.json"
            pf.write_text(json.dumps({"parameters": _params.effective(recipe), "changed": _params.changed(recipe),
                                      "accepted": _params.DEFAULTS}, indent=1), encoding="utf-8")
        except OSError:
            pass
        for i, sid in enumerate(plan):
            if ctx.cancel.is_set():
                state.results[sid] = "cancelled"
                continue
            state.index, state.current, ctx.step_id = i, sid, sid
            from . import provenance as _prov                # data source on every figure of this step
            os.environ["VTEC_RESULTS_ROOT"] = str(ctx.out_dir)
            _prov.reset()
            ctx._progress.clear()
            step = cat.steps[sid]
            failed = [d for d in _upstream(cat, sid) if str(state.results.get(d, "")).startswith(("error", "skipped"))]
            if failed:
                state.results[sid] = f"skipped: needs {failed[0]}"
                ctx.log(f"{step.title}: skipped - it needs the output of {failed[0]}, which did not finish")
                continue
            if step.run is None:
                state.results[sid] = "not wired yet"
                ctx.log(f"{step.title}: not wired yet in this version - skipped")
                continue
            sampler = sysres.Sampler().start()
            ctx.shared["sampler"] = sampler
            try:
                t1 = time.time()
                if sid != ws.DAILY_STEP:
                    ctx.shared["fp_now"][sid] = ctx.step_fingerprint(sid)
                res = step.run(ctx) or {}
                if sid == ws.DAILY_STEP:                 # its fingerprint = the days' input fingerprints
                    ctx.shared["fp_now"][sid] = ctx.step_fingerprint(sid)
                fp, parts = ctx.shared["fp_now"][sid]
                ctx.shared.setdefault("fps", {})[sid] = fp
                ws.save_step_record(ctx.year_root(ctx.years()[0]), sid, fp, parts, True)
                state.results[sid] = "ok"
                peak = sampler.stop()
                ctx.log(f"{step.title}: done in {time.time() - t1:.1f} s {res if res else ''}"
                        + (f" · peak memory {peak / 1024:.1f} GB" if peak else ""))
                act = ctx.shared.get("plan_actions", {}).get(sid, "compute")
                if act in ("compute", "recompute", "new"):          # measured time per computed day (estimate)
                    nd = int(res.get("processed", 0)) if sid == ws.DAILY_STEP else len(recipe.dates())
                    if nd:
                        sysres.record(out, sid, nd, time.time() - t1, peak, recipe.site.upper())
            except registry.NotAvailable as e:
                state.results[sid] = f"not available: {e}"
                ctx.log(f"{step.title}: not available for these data - {e}")
            except PermissionError as e:
                state.results[sid] = f"error: {e}"
                ctx.log(f"{step.title}: ERROR - Windows refused access to {getattr(e, 'filename', '')}. The file is "
                        "probably open in another program (Excel, a viewer). Close it and run again.")
            except Exception as e:                     # one failing step must not kill the program
                state.results[sid] = f"error: {e}"
                ctx.log(f"{step.title}: ERROR {e}\n{traceback.format_exc()}")
            sampler.stop()
            if str(state.results.get(sid, "")).startswith("error"):
                ctx.log(f"   peak memory of this step: {sampler.peak_mb / 1024:.1f} GB; {sysres.ram_line()}")
            if str(state.results.get(sid, "")).startswith("error") and sid in ctx.shared["fp_now"]:
                fp, parts = ctx.shared["fp_now"][sid]
                try:
                    ws.save_step_record(ctx.year_root(ctx.years()[0]), sid, fp, parts, False)
                except OSError:
                    pass
        state.index, ctx.step_id = len(plan), ""
        try:                                             # where the ticked plots are, and which could not be made
            fig_dir = ctx.year_root(ctx.years()[0]) / "outputs" / "FIGURES"
            from . import figio
            made = figio.figure_ids(fig_dir)
            ticked = [f for f in recipe.figures if f in cat.figures]
            nowire = [f for f in ticked if cat.steps[cat.figures[f].step].run is None or cat.figures[f].step not in plan]
            ctx.log(f"plots: {len(ticked)} ticked, {len(made)} saved ({', '.join(figio.formats(recipe))}) in {fig_dir}"
                    + (f"; not made (their step is not wired yet or not in this run): {', '.join(nowire)}" if nowire else ""))
        except Exception:
            pass
        ctx.log(f"run finished in {(time.time() - t0) / 60:.1f} min. Results: {ctx.year_root(ctx.years()[0])}")
        chk = None
        try:                                             # problems / errors / skipped + confidence score
            from . import runcheck
            yr = ctx.year_root(ctx.years()[0])
            chk = runcheck.products(yr, dict(state.results), cat, n_days=len(recipe.dates()),
                                    extra=ctx.shared.get("problems"))
            ctx.shared["summary"] = chk
            js = json.dumps(chk, indent=1, default=str)
            (run_dir / "summary.json").write_text(js, encoding="utf-8")
            (yr / "last_summary.json").write_text(js, encoding="utf-8")
        except Exception as e:                           # the summary must never spoil a run
            ctx.log(f"summary not made: {type(e).__name__}: {e}")
        try:                                             # the report of 4 · VTEC products
            from . import products_report
            rep = products_report.build(ctx.year_root(ctx.years()[0]), recipe.site, ctx.years()[0],
                                        dict(state.results), list(ctx._log), cat, summary=chk)
            ctx.shared["report"] = str(rep)
            ctx.log(f"report: {rep}")
        except Exception as e:                           # the report must never spoil a run
            ctx.log(f"report not written: {type(e).__name__}: {e}")
        if chk is not None:                              # the box closes the log
            from . import runcheck
            box = runcheck.box_text(chk, f"{recipe.site.upper()} {ctx.years()[0]} (run {run_dir.name})")
            ctx._log.extend(box.splitlines())
            with open(run_dir / "run_log.txt", "a", encoding="utf-8") as fh:
                fh.write(box + "\n")
        state.running, state.done = False, True

    threading.Thread(target=work, daemon=True).start()
    return state
