"""VTEC Studio - NiceGUI interface.

Layout: header (name and characteristics); left navigation = the six workflow steps
(1 Project, 2 Global data, 3 Station check, 4 VTEC products with its panels 4.1-4.7, 5 Storm analysis, 6 Results),
Overview and Help. The Project page holds panels 1.1-1.2 (always open); the VTEC products page is a wizard over
4.1-4.7 (a later panel opens after the ones before it are confirmed; 4.7 shows what will be computed and reused).
"""
from __future__ import annotations

import copy
import json
from types import SimpleNamespace
import time
import html as _html
import math
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from nicegui import app, run, ui

from .. import __version__, datacheck, datascan, figio, planner, registry, runner, stationinfo, stations
from .. import workspace as wsp
from ..recipe import TEMPLATE, Recipe, has_profile, list_profiles, load_profile
from . import help as helpdoc

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
KIND = {"core": ("Core", "#1e5a8a"), "characterisation": ("Characterisation", "#7b4fa0"),
        "analysis": ("Analysis", "#1f8a70"), "validation": ("Validation", "#c77700"), "science": ("Science", "#c2185b"),
        "export": ("Export", "#455a64")}
SECTIONS = [("s1", "Station and period", "place"), ("s2", "Folders", "folder"), ("s3", "Analyses", "account_tree"),
            ("s4", "Plots", "insert_chart"), ("s5", "Models", "tune"), ("sp", "Processing parameters", "settings"), ("s6", "Data check", "fact_check"),
            ("s7", "Output and recipe", "save"), ("s8", "Plan and run", "play_circle")]
TOPO = Path(__file__).parent / "topojson"
app.add_static_files("/vs-topojson", str(TOPO))
_ROUTES: dict[str, str] = {}


# 4.5 Data check: shown while the files of the chosen days are checked (v0.21.11)
CHECK_WAIT = ("checking the files of the chosen days - please wait a moment (a full year can take up to a minute); "
              "Next (4.6) can be used when the check is done.")

def img_url(f: Path) -> str:
    """URL of a result image with its modification time in it: the browser shows the NEW figure after a re-run
    (a plain file path is cached by the browser under the same name)."""
    f = Path(f).resolve()
    root = str(f.parent)
    if root not in _ROUTES:
        _ROUTES[root] = f"/vs-img/{len(_ROUTES)}"
        app.add_static_files(_ROUTES[root], root)
    return f"{_ROUTES[root]}/{f.name}?v={f.stat().st_mtime_ns}"

CSS = """
body { background: #f3f5f9; }
.vs-card { border-radius: 14px; box-shadow: 0 1px 3px rgba(16,24,40,.08), 0 1px 2px rgba(16,24,40,.04);
           border: 1px solid #e6e9f0; background: white; width: 100%; padding: 22px 26px; scroll-margin-top: 80px; }
.vs-num { width: 34px; height: 34px; border-radius: 50%; background: #1e5a8a; color: white; display: flex;
          align-items: center; justify-content: center; font-weight: 600; }
.vs-hint { color: #5b6475; font-size: 0.9rem; }
.vs-sub { font-weight: 600; color: #1e5a8a; font-size: 1.0rem; }
.vs-step { border: 1px solid #e6e9f0; border-radius: 10px; padding: 10px 14px; background: #fbfcfe; }
.vs-step.on { border-color: #9cc3e6; background: #f2f8fd; }
.vs-tag { font-size: 0.72rem; padding: 1px 8px; border-radius: 10px; color: white; font-weight: 500; }
.vs-model { border: 2px solid #e6e9f0; border-radius: 12px; padding: 12px 16px; cursor: pointer; background: white;
            transition: all .15s; }
.vs-model:hover { border-color: #9cc3e6; }
.vs-model.on { border-color: #1e5a8a; background: #f2f8fd; }
.vs-stat { border-radius: 12px; background: #f2f8fd; padding: 12px 16px; }
.vs-stat .v { font-size: 1.5rem; font-weight: 700; color: #1e5a8a; }
.vs-stat .l { font-size: 0.8rem; color: #5b6475; text-transform: uppercase; letter-spacing: .04em; }
.vs-console { background: #0f1b2a; color: #cfe3ff; font-family: Consolas, monospace; font-size: 12.5px;
              border-radius: 10px; }
.vs-nav .q-item { border-radius: 8px; margin: 1px 8px; }
.vs-help h3 { color: #1e5a8a; font-size: 1.35rem; font-weight: 600; margin: 0.4em 0 0.5em; }
.vs-help h4 { font-size: 1.05rem; font-weight: 600; margin: 1.2em 0 0.4em; color: #23364d; }
.vs-help table { font-size: 0.86rem; border-collapse: collapse; width: 100%; margin-bottom: 0.8em; }
.vs-help th { background: #f2f5f9; text-align: left; }
.vs-help td, .vs-help th { vertical-align: top; padding: 6px 10px; border: 1px solid #e3e7ee; }
.vs-help code { background: #f2f5f9; padding: 0 4px; border-radius: 4px; font-size: 0.85em; }
.vs-stat .v.small { font-size: 1.05rem; padding-top: 0.35rem; }
.vs-card.locked { opacity: .55; padding: 12px 26px; }
.vs-card.done { padding: 12px 26px; }
.vs-card.current { border: 2px solid #9cc3e6; }
.vs-num.done { background: #1f8a70; }
.vs-num.locked { background: #b8c0cc; }
.vs-info td { padding: 3px 10px 3px 0; vertical-align: top; font-size: .9rem; }
.vs-info td.k { color: #5b6475; white-space: nowrap; }
.vs-plan td, .vs-plan th { padding: 5px 10px; font-size: .86rem; border-bottom: 1px solid #edf0f5; text-align: left; }
.vs-num.vsn-s { width: 26px; height: 26px; font-size: .8rem; }
.vs-num.vsn-s.todo { background: white; color: #1e5a8a; border: 2px solid #9cc3e6; }
.vs-wrap { position: relative; display: inline-block; }
.vs-tick { position: absolute; right: -5px; bottom: -5px; width: 14px; height: 14px; border-radius: 50%;
  background: white; color: #1f8a70; font-size: 11px; font-weight: 800; line-height: 14px; text-align: center;
  display: inline-block; box-shadow: 0 0 0 1px #1f8a70; }
.vs-num.busy { background: #c62828; animation: vs-pulse 1.2s ease-in-out infinite; }
@keyframes vs-pulse { 0%, 100% { opacity: 1; } 50% { opacity: .35; } }
.vs-busy { display: inline-flex; align-items: center; gap: 6px; background: #c62828; color: white; border-radius: 999px;
  padding: 4px 12px; font-size: .85rem; font-weight: 600; animation: vs-pulse 1.6s ease-in-out infinite; }
.vs-num.big { width: 42px; height: 42px; font-size: 1.15rem; }
.vs-num.sub { width: auto; min-width: 34px; padding: 0 8px; border-radius: 17px; font-size: .85rem; }
.vs-hero { background: linear-gradient(115deg, #0b2545 0%, #13315c 42%, #1e5a8a 78%, #2f7fb5 100%); color: white;
           box-shadow: 0 2px 10px rgba(11,37,69,.35); }
.vs-title { font-size: 1.85rem; font-weight: 800; letter-spacing: .4px; line-height: 1.1;
            background: linear-gradient(90deg, #ffffff, #bfe3ff); -webkit-background-clip: text; color: transparent; }
.vs-tagline { font-size: .9rem; opacity: .85; letter-spacing: .2px; white-space: nowrap; }
.vs-badges { flex-wrap: nowrap; }
.vs-badge { display: flex; align-items: center; gap: 5px; padding: 4px 11px; border-radius: 999px; font-size: .78rem;
            background: rgba(255,255,255,.12); border: 1px solid rgba(255,255,255,.22); white-space: nowrap; }
@media (max-width: 1560px) { .vs-badge.opt { display: none; } }
@media (max-width: 1180px) { .vs-badges { display: none; } }
.vs-start-hero { background: linear-gradient(120deg, #eef6ff 0%, #f8fbff 55%, #fff7ec 100%); border: 1px solid #dbe8f5;
                 border-radius: 18px; padding: 26px 32px; }
.vs-start-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; width: 100%; }
@media (max-width: 900px) { .vs-start-grid { grid-template-columns: 1fr; } }
.vs-start { position: relative; background: white; border: 1px solid #e1e8f0; border-radius: 18px; padding: 26px 22px 20px;
            cursor: pointer; display: flex; flex-direction: column; gap: 8px; overflow: hidden;
            transition: transform .12s ease, box-shadow .12s ease, border-color .12s ease; }
.vs-start::before { content: ""; position: absolute; left: 0; top: 0; right: 0; height: 5px; background: #1e5a8a; }
.vs-start.cont::before { background: #1f8a70; }
.vs-start.clean::before { background: #c62828; }
.vs-start:hover { transform: translateY(-3px); box-shadow: 0 10px 26px rgba(19,49,92,.16); border-color: #b9d3ea; }
.vs-start.sel { border: 2px solid #1f8a70; box-shadow: 0 6px 18px rgba(31,138,112,.18); }
.vs-start.off { opacity: .45; pointer-events: none; filter: grayscale(.6); }
.vs-start .ic { width: 58px; height: 58px; border-radius: 16px; display: flex; align-items: center; justify-content: center;
                background: #e8f1fa; color: #1e5a8a; }
.vs-start.cont .ic { background: #e5f5ef; color: #1f8a70; }
.vs-start.clean .ic { background: #fdecec; color: #c62828; }
.vs-start .nb { position: absolute; right: 18px; top: 16px; font-size: 2.4rem; font-weight: 800; color: #edf2f7; }
.vs-start .go { margin-top: auto; font-weight: 600; color: #1e5a8a; font-size: .9rem; }
.vs-start.cont .go { color: #1f8a70; }
.vs-start.clean .go { color: #c62828; }
.vs-proj { border: 1px solid #e3e6eb; border-radius: 12px; padding: 12px 16px; background: white; cursor: pointer; }
.vs-proj:hover { border-color: #1f8a70; box-shadow: 0 4px 12px rgba(31,138,112,.12); }
.vs-choice { flex: 1; cursor: pointer; border: 2px solid #cfe1f3; border-radius: 14px; padding: 20px; display: flex;
             flex-direction: column; align-items: center; gap: 4px; text-align: center; background: #f7fbff; }
.vs-choice:hover { border-color: #1e5a8a; box-shadow: 0 4px 14px rgba(30,90,138,.15); }
.vs-choice.clean { border-color: #f3cfcf; background: #fff8f8; }
.vs-choice.clean:hover { border-color: #c62828; }
.vs-figgrid { display: flex; flex-direction: column; gap: 22px; width: 100%; }
.vs-syscard { border: 2px solid #d1d5db; border-radius: 10px; padding: 8px 12px; min-width: 190px; flex: 1 1 190px;
              background: white; display: flex; flex-direction: column; gap: 2px; }
.vs-fig { background: white; border: 1px solid #e3e6eb; border-radius: 10px; padding: 14px; width: 100%; }
.vs-fig .vs-figimg { width: 100%; max-width: 1400px; margin: 0 auto; display: block; }
.vs-fignum { font-weight: 600; color: #1e5a8a; }
.vs-figcap { font-size: .95rem; color: #374151; }
.vs-tabrow { border-bottom: 1px solid #eef0f3; padding: 6px 4px; }
.vs-model.lk { cursor: default; background: #f6f7f9; border-color: #d5d9df; }
.vs-goal { border: 1px solid #e3e6eb; border-radius: 10px; padding: 10px 12px; background: #fbfcfe; }
.vs-mand { background: #f6f7f9; border: 1px solid #e3e6eb; border-radius: 10px; padding: 12px 16px; margin-top: 8px; }
.vs-opt { background: #ffffff; border: 1px solid #cfe1f3; border-radius: 10px; padding: 12px 16px; margin-top: 8px; }
.vs-pid { font-family: ui-monospace, monospace; font-size: .78rem; color: #1e5a8a; background: #eef5fc;
          border-radius: 6px; padding: 1px 7px; min-width: 54px; text-align: center; margin-top: 2px; }
.vs-welcome { background: linear-gradient(135deg, #eef5fc, #ffffff); border: 1px solid #cfe1f3; border-radius: 14px;
              padding: 26px 30px; }
.vs-act { font-size: .75rem; padding: 1px 9px; border-radius: 10px; color: white; font-weight: 600; }
"""


def _esc(x) -> str:
    return _html.escape(str(x))


def blank_recipe() -> Recipe:
    """A new, empty project: no station, no folder, no year, nothing optional ticked."""
    return Recipe(site="", years=[], steps=[], figures=[], models=["M0", "M3"], geometries=["mslm"])


class Studio:
    """Holds the choices (a Recipe) and the run state; one per program run."""

    def __init__(self) -> None:
        self.cat = registry.load()
        self.r = blank_recipe()                                # first run: nothing chosen yet
        last = Path.home() / ".vtecstudio_last_recipe.json"
        if last.exists():
            try:
                self.r = Recipe.load(last)
            except Exception:
                pass
        try:                                                   # figures added to the program since: ticked
            from ..recipe import add_new_figures
            add_new_figures(self.r, [f.id for s in self.cat.steps.values() for f in s.figures])
        except Exception:
            pass
        self.state = runner.RunState()
        self.status: list[datacheck.ItemStatus] = []
        self.station: dict = {}
        self.last_plan = None
        self.started = False                                   # the Continue / Start clean choice was shown
        self.goto = None                                       # page to open after a reload ('New station')
        self.scan = None                      # datascan.Scan of the data folder (Project 1.1)
        self.r.recompute_all = False

    LAYER = {"global": "2 · Global data", "station": "3 · Station check", "pipe": "4 · VTEC products",
             "storm": "Storm analysis"}

    def busy_layer(self) -> str:
        """The layer running now ('' when nothing runs)."""
        return getattr(self, "busy", "") or ("pipe" if self.state.running else "")

    def set_busy(self, key: str) -> None:
        from .. import awake
        if key:
            awake.hold(key)
        else:
            awake.release(getattr(self, "busy", "") or "x")
        self.busy = key

    def period_text(self) -> str:
        """'POTS · 2024 · DOY 050-075 · 26 days' (or what is missing)."""
        try:
            d = self.r.dates()
        except ValueError:
            return "period not valid"
        if not self.r.site or not d:
            return "no station or no day chosen yet"
        by: dict = {}
        for x in d:
            by.setdefault(x.year, []).append(x.timetuple().tm_yday)
        parts = []
        for y, v in by.items():
            rr, a = [], v[0]
            for p_, q in zip(v, v[1:] + [None]):
                if q != p_ + 1:
                    rr.append(f"{a:03d}" if a == p_ else f"{a:03d}-{p_:03d}")
                    a = q
            parts.append(f"{y} · DOY {', '.join(rr)}")
        return f"{self.r.site.upper()} · " + " / ".join(parts) + f" · {len(d)} day{'s' if len(d) != 1 else ''}"

    def clear_project(self, keep_choices: bool = False) -> None:
        """Empty station, data folder, years and days, and forget the folder search and the station look-up (so no
        trace of the previous project is shown). keep_choices: the results folder and the step choices stay."""
        if keep_choices:
            r = self.r
            r.site, r.data_root, r.doy_ranges, r.date_from, r.date_to = "", "", "", "", ""
            r.years, r.months, r.days, r.folders = [], list(range(1, 13)), "all", {}
        else:
            self.r = blank_recipe()
        self.scan, self.status, self.station, self.last_plan = None, [], {}, None

    def plan(self) -> list[str]:
        return registry.resolve(self.cat, self.r.steps, self.r.models)

    def n_days(self) -> int:
        try:
            return len(self.r.dates())
        except ValueError:
            return 0

    def data_ok(self) -> bool:
        return bool(self.status) and all(s.complete for s in self.status)

    def remember(self) -> None:
        try:
            self.r.save(Path.home() / ".vtecstudio_last_recipe.json")
        except OSError:
            pass
        try:                                   # the settings of this project, for 'Continue with an existing station'
            from .. import projects
            projects.remember(self.r)
        except Exception:
            pass


async def browse(target: ui.input) -> None:
    """Folder dialog in the desktop window; in a browser the path is typed or pasted."""
    try:
        import webview
        kind = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        res = await app.native.main_window.create_file_dialog(kind, directory=target.value or "")
        if res:
            target.value = res[0]
    except Exception:
        ui.notify("The folder dialog works in the desktop window. Here, paste the path from Explorer's address bar.")


def scroll_to(anchor: str) -> None:
    ui.run_javascript(f"document.getElementById('{anchor}')?.scrollIntoView({{behavior: 'smooth', block: 'start'}})")


def tag(text: str, color: str):
    return ui.html(f'<span class="vs-tag" style="background:{color}">{text}</span>')


class Section:
    """A numbered wizard panel: header (number, title, status, 'Change' when done), hint, body, Back / Next."""

    def __init__(self, n: int, anchor: str, title: str, hint: str = "", disp: str = "") -> None:
        self.n, self.anchor, self.disp = n, anchor, disp or str(n)
        self.card = ui.element("div").classes("vs-card").props(f"id={anchor}")
        with self.card:
            with ui.row().classes("w-full items-center no-wrap gap-3"):
                self.num = ui.html(f'<div class="vs-num sub">{self.disp}</div>')
                ui.label(title).classes("text-xl font-semibold")
                ui.space()
                self.status = ui.label().classes("text-sm text-gray-500")
                self.change = ui.button("Change", icon="edit").props("flat dense no-caps")
            self.hint = ui.label(hint).classes("vs-hint mt-1 mb-3") if hint else None
            self.body = ui.column().classes("w-full gap-3")
            with ui.row().classes("w-full items-center gap-3 mt-4") as self.foot:
                self.back = ui.button("Back", icon="arrow_back").props("flat no-caps")
                ui.space()
                self.err = ui.label().classes("text-sm text-red-700")
                self.next = ui.button("Next").props("unelevated no-caps icon-right=arrow_forward").mark(f"next{n}")
        self.back.mark(f"back{n}")
        self.change.mark(f"change{n}")

    def set_state(self, state: str) -> None:              # current | done | locked
        self.card.classes(remove="current done locked")
        self.card.classes(add=state)
        self.num.content = f'<div class="vs-num sub {"" if state == "current" else state}">{self.disp}</div>'
        cur = state == "current"
        for el in (self.body, self.foot) + ((self.hint,) if self.hint else ()):
            el.set_visibility(cur)
        self.change.set_visibility(state == "done")
        self.back.set_visibility(self.n > 1)

    def __enter__(self):
        return self.body.__enter__()

    def __exit__(self, *a):
        return self.body.__exit__(*a)


_STUDIO: list[Studio] = []


def build(s: Studio | None = None) -> None:
    """Root page. One Studio per program run, so a page reload keeps the choices and a running job."""
    if s is None:
        if not _STUDIO:
            _STUDIO.append(Studio())
        s = _STUDIO[0]
    ui.colors(primary="#1e5a8a", secondary="#4f8fc0", accent="#c77700", positive="#1f8a70", negative="#c62828")
    ui.add_css(CSS)
    ui.page_title("VTEC Studio")
    nav: dict[str, ui.icon] = {}
    wiz: dict = {}

    with ui.header(elevated=False).classes("vs-hero items-center px-6 py-3 no-wrap"):
        with ui.row().classes("items-center no-wrap gap-3 cursor-pointer").on(
                "click", lambda: wiz["show"]("home")).mark("logo_home").tooltip("Start page"):
            ui.html(LOGO).classes("mr-1")
            with ui.column().classes("gap-0"):
                ui.label("VTEC Studio").classes("vs-title")
                ui.label("Calibrated ionospheric TEC from any GNSS station").classes("vs-tagline")
        ui.space()
        with ui.row().classes("gap-2 items-center vs-badges"):
            for t, ic, opt in (("Any station, any year", "public", False), ("RINEX 2 / 3", "description", True),
                               ("GPS + GLONASS", "satellite_alt", True), ("M0 · M3 · M4 · E4", "functions", False),
                               ("GIM validation", "verified", False), ("ROTI · storms", "bolt", False)):
                with ui.element("div").classes("vs-badge" + (" opt" if opt else "")):
                    ui.icon(ic, size="15px")
                    ui.label(t)
        chip = ui.label().classes("hidden")          # status text kept for the products page (not shown here)
        def to_extract():
            wiz["show"]("results")
            tb = wiz.get("results_tabs")
            if tb:
                tb[0].set_value(tb[1])
        wiz["to_extract"] = to_extract                 # v0.22.1: Extract a period lives in Results (tab) only
        ui.button("Start page", icon="home", on_click=lambda: wiz["show"]("home")).props(
            "flat no-caps color=white").mark("hdr_home").tooltip(
            "Back to the start page: New station · Continue · Start clean")
        busy_pill = ui.element("div").classes("vs-busy").mark("busy_pill")
        with busy_pill:
            ui.spinner("dots", size="18px", color="white")
            busy_lbl = ui.label("")
        busy_pill.set_visibility(False)
        ui.button(icon="add_to_home_screen", on_click=_make_icon).props("flat round color=white").classes(
            "ml-3").tooltip("Create the VTEC Studio icon on the desktop")
        with ui.button(icon="cleaning_services", on_click=lambda: _start_clean(s)).props(
                "flat round color=white").mark("factory_reset"):
            ui.tooltip("Start clean: empty settings (and optionally delete computed results; your data folder is "
                       "never touched)").classes("bg-red-8 text-white text-sm")
        ui.label(f"v{__version__}").classes("text-xs opacity-70 ml-2")

    with ui.left_drawer(value=True, bordered=True).classes("bg-white p-0").props("width=270"):
        with ui.column().classes("w-full gap-0 py-3 vs-nav"):
            ui.label("WORKFLOW").classes("text-xs font-semibold text-gray-400 px-5 pb-1")
            flow_icon: dict[str, ui.html] = {}
            proj_sub: dict = {}

            def flow_item(n, key, title, sub):
                with ui.item(on_click=lambda k=key: show(k)).props("clickable").mark(f"nav_{key}"):
                    with ui.item_section().props("avatar"):
                        flow_icon[key] = ui.html(f'<div class="vs-num vsn-s">{n}</div>')
                    with ui.item_section():
                        ui.label(title).classes("text-sm font-semibold")
                        lb_ = ui.label(sub).classes("text-xs text-gray-500")
                        if key == "project":
                            proj_sub["lbl"] = lb_
            with ui.list().classes("w-full"):
                for n, key, title, sub in FLOW:
                    flow_item(n, key, title, sub)
                    if key == "pipe":
                        index = {a: i for i, (a, _, _) in enumerate(SECTIONS)}
                        for j_, a_ in enumerate(("s3", "s4", "s5", "sp", "s6", "s7", "s8")):
                            i = index[a_]
                            _, t_, ic_ = SECTIONS[i]
                            with ui.item(on_click=lambda i=i: show("pipe", i)).props("clickable dense").classes(
                                    "pl-10"):
                                with ui.item_section().props("avatar").classes("min-w-0"):
                                    ui.icon(ic_, size="16px").classes("text-gray-400")
                                with ui.item_section():
                                    ui.label(f"4.{j_ + 1}  {t_}").classes("text-xs text-gray-600 whitespace-nowrap")
                                with ui.item_section().props("side"):
                                    nav[a_] = ui.icon("radio_button_unchecked", size="14px").classes("text-gray-300")
            ui.separator().classes("my-3")
            with ui.list().classes("w-full"):
                for key, title, icon in (("home", "Start page", "home"), ("help", "Help", "help_outline")):
                    with ui.item(on_click=lambda k=key: show(k)).props("clickable dense").mark(f"nav_{key}"):
                        with ui.item_section().props("avatar"):
                            ui.icon(icon, size="20px").classes("text-gray-500")
                        with ui.item_section():
                            ui.label(title).classes("text-sm")

    def show(key: str, section: int | None = None) -> None:
        """Opens a workflow page (and, on the products page, one of its panels)."""
        import time as _t
        t0 = _t.perf_counter()
        try:
            _show(key, section)
        finally:
            from . import connection
            connection.log_page_time(key, _t.perf_counter() - t0)

    def _show(key: str, section: int | None = None) -> None:
        entering = panels.value != key
        panels.set_value(key)
        if entering:                                       # v0.22.18: a layer opens with an empty log window
            wiz.get(f"{key}_clearlog", lambda: None)()
        wiz.get(f"{key}_refresh", lambda: None)()
        if key == "pipe" and "go" in wiz:
            wiz["go"](wiz["cur"]() if section is None else section, from_nav=True)
        if key == "project" and section is not None:
            ui.timer(0.1, lambda: scroll_to(SECTIONS[section][0]), once=True)
        elif key != "pipe":
            ui.run_javascript("window.scrollTo(0, 0)")         # a new page opens at its top
        paint_flow()
    wiz["show"] = show

    def paint_flow() -> None:
        st = workflow_status(s)
        busy = s.busy_layer()
        for n, key, *_ in FLOW:
            done = st[key][0]
            cur = panels.value == key
            if key == busy:
                flow_icon[key].content = '<div class="vs-num vsn-s busy">&#9679;</div>'
                continue
            flow_icon[key].content = (f'<div class="vs-wrap"><div class="vs-num vsn-s '
                                      f'{"done" if done else ("" if cur else "todo")}" title='
                                      f'"{"done" if done else "not done yet"}">{n}</div>'
                                      + ('<span class="vs-tick">&#10003;</span>' if done else '') + '</div>')
    last_busy = {"k": None}

    def beat():
        b = s.busy_layer()
        busy_pill.set_visibility(bool(b))
        busy_lbl.text = f"Running: {s.LAYER.get(b, b)}" if b else ""
        txt = s.period_text()
        for lb in PERIOD_LABELS:
            lb.text = f"Project: {txt}"
        if proj_sub.get("lbl") is not None and s.r.site:
            proj_sub["lbl"].text = txt
        if b != last_busy["k"]:
            last_busy["k"] = b
            paint_flow()
            wiz.get("home_refresh", lambda: None)()
    ui.timer(1.0, beat)

    def home():
        show("home")

    with ui.tab_panels(value="home").classes("w-full bg-transparent").props("animated=false") as panels:
        with ui.tab_panel("home"):
            with ui.column().classes("w-full max-w-5xl mx-auto gap-5 py-4"):
                _home(s, wiz)
        with ui.tab_panel("project"):
            with ui.column().classes("w-full max-w-5xl mx-auto gap-5 py-4"):
                page_head(1, "Project", "Station, data and period - chosen once, used by every step.", home=home)
                wiz["proj_col"] = ui.column().classes("w-full gap-5")
                next_step(show, "global", "2 · Global data", check=lambda: wiz["v12"]())
        with ui.tab_panel("global"):
            with ui.column().classes("w-full max-w-5xl mx-auto gap-5 py-4"):
                page_head(2, "Global data", "Satellites and products of the year, the same for every station: "
                          "orbits and their screening, satellite health and identity, GLONASS channels, CODE "
                          "satellite biases, GIM maps. Made once per year.", home=home)
                _global(s, wiz)
                next_step(show, "station", "3 · Station check", s=s, own="global")
        with ui.tab_panel("station"):
            with ui.column().classes("w-full max-w-5xl mx-auto gap-5 py-4"):
                page_head(3, "Station check", "The station's files and receiver: days and gaps, tracking, signals, "
                          "SNR, multipath, noise model, receiver DCB, and the reference-day figures.", home=home)
                _station(s, wiz)
                next_step(show, "pipe", "4 · VTEC products", s=s, own="station")
        with ui.tab_panel("pipe").classes("p-0"):
            with ui.column().classes("w-full max-w-5xl mx-auto gap-5 py-4"):
                page_head(4, "VTEC products", "Calibrated STEC / VTEC of every chosen day with the bias models, "
                          "validation against the GIM, final files and the analyses. The usual choices are already "
                          "made: you can go straight to 'Plan and run'.", home=home)
                with ui.row().classes("gap-2"):
                    ui.button("Go to Plan and run", icon="play_circle",
                              on_click=lambda: show("pipe", 8)).props("unelevated no-caps").mark("pipe_quick")
                    ui.label("or go through the panels below to choose analyses, plots, models and parameters."
                             ).classes("text-sm text-gray-500 self-center")
                _pipeline(s, chip, nav, wiz, lambda: show("results"))
        with ui.tab_panel("storm"):
            with ui.column().classes("w-full max-w-5xl mx-auto gap-5 py-4"):
                page_head(5, "Storm analysis", "How the ionosphere above the station of this project changed during a "
                          "geomagnetic storm, compared with quiet days.", home=home)
                _storm(s, wiz, panels)
        with ui.tab_panel("results"):
            with ui.column().classes("w-full max-w-5xl mx-auto py-4"):
                page_head(6, "Results", "Every report, figure and file of this project - with what each one is.", home=home)
                _results_browser(s, wiz)
        with ui.tab_panel("help"):
            with ui.column().classes("w-full max-w-5xl mx-auto py-4"):
                _help(s)
    for sec_ in wiz["proj_secs"]:
        sec_.card.move(wiz["proj_col"])
    ui.timer(3.0, paint_flow)
    paint_flow()
    try:                                               # an essential library missing: say it at once
        from .. import compat
        for _m in compat.problems():
            ui.notify(f"Missing library - {_m}. See Help > Environment.", type="negative", multi_line=True,
                      timeout=0, close_button=True)
    except Exception:                                  # noqa: BLE001
        pass
    # v0.22.1: no start window - the app opens on the start page (New station · Continue · Start clean)
    if getattr(s, "goto", None):                       # a choice on the start page: open its step after the reload
        _k, s.goto = s.goto, None
        if _k == "_next":
            _k = first_step_key(s)
        ui.timer(0.2, lambda: wiz["show"](_k), once=True)


LOGO = ('<svg width="46" height="46" viewBox="0 0 48 48" xmlns="http://www.w3.org/2000/svg">'
        '<circle cx="24" cy="24" r="22" fill="none" stroke="#bfe3ff" stroke-width="1.5" opacity=".55"/>'
        '<ellipse cx="24" cy="24" rx="22" ry="8" fill="none" stroke="#bfe3ff" stroke-width="1.2" opacity=".5"/>'
        '<path d="M4 30 C12 18, 20 34, 28 22 S40 16, 44 20" fill="none" stroke="#ffd166" stroke-width="2.6" '
        'stroke-linecap="round"/><circle cx="36" cy="10" r="3.2" fill="#ffffff"/>'
        '<line x1="36" y1="10" x2="24" y2="38" stroke="#ffffff" stroke-width="1" stroke-dasharray="2 2"/>'
        '<circle cx="24" cy="38" r="2.6" fill="#ffd166"/></svg>')


FLOW = [(1, "project", "Project", "station, data, days, results folder"),
        (2, "global", "Global data", "satellites, orbits, biases, GIM (per year)"),
        (3, "station", "Station check", "files, receiver, noise, DCB, reference day"),
        (4, "pipe", "VTEC products", "processing, models, validation, analyses"),
        (5, "storm", "Storm analysis", "models, E4, ROTI around a storm"),
        (6, "results", "Results", "reports, figures, CSV files, extract a period")]


def project_line(s: Studio) -> str:
    try:
        d = s.r.dates()
    except ValueError:
        d = []
    days = (f"{d[0]:%Y-%m-%d} to {d[-1]:%Y-%m-%d} ({len(d)} days)" if d else "no days chosen")
    return (f"Station {s.r.site.upper() or '-'}   ·   {days}   ·   data: {s.r.data_root or '- not chosen'}   ·   "
            f"results: {s.r.output_root or '- not chosen'}")


def workflow_status(s: Studio) -> dict:
    """(done, note) per workflow page for the chosen station and year."""
    from .. import globalprod as gp
    from .. import stationprod as sp
    out = Path(s.r.output_root) if s.r.output_root else None
    site = (s.r.site or "").upper()
    try:
        yr = s.r.dates()[0].year
    except (ValueError, IndexError):
        yr = int(s.r.years[0]) if s.r.years else 0
    st = {"project": (bool(s.r.data_root and s.r.output_root and s.n_days()), ""),
          "storm": (False, ""), "results": (False, "")}
    g = out and gp.root(str(out), yr) / f"global_{yr}_report.html"
    st["global"] = (bool(g and g.exists()), str(g or ""))
    r = out and sp.root(str(out), site or "SITE", yr) / f"station_{site}_{yr}_report.html"
    st["station"] = (bool(r and r.exists()), str(r or ""))
    runs = sorted(out.glob(f"{site}_{yr}_DOY*")) if out and site and out.exists() else []
    done = [r_ for r_ in runs if list((r_ / "outputs" / "FINAL").glob("*_daily_summary.csv"))]
    reps = sorted((p_ for d_ in done for p_ in d_.glob("products_*_report.html")), key=lambda p_: p_.stat().st_mtime)
    st["pipe"] = (bool(done), str(reps[-1]) if reps else "")
    return st


def parts_blocks(mand, opt, chosen: list, on_change=None) -> dict:
    """Two blocks: 'Always made' (lock) and 'Choose' (checkboxes, unticked unless chosen). Returns id -> checkbox."""
    boxes = {}
    with ui.element("div").classes("vs-mand w-full"):
        with ui.row().classes("items-center gap-2"):
            ui.icon("lock", size="18px").classes("text-gray-500")
            ui.label("Always made (mandatory)").classes("font-semibold")
        for pid, title, what, makes in mand:
            with ui.row().classes("w-full items-start no-wrap gap-3 py-1"):
                ui.icon("lock", size="16px").classes("text-gray-400 mt-1")
                ui.label(pid).classes("vs-pid")
                with ui.column().classes("gap-0"):
                    ui.label(title).classes("font-medium")
                    ui.label(what).classes("text-sm text-gray-600")
                    ui.label("Makes: " + makes).classes("text-xs text-gray-500")
    with ui.element("div").classes("vs-opt w-full"):
        with ui.row().classes("items-center gap-2"):
            ui.icon("tune", size="18px").classes("text-primary")
            ui.label("Choose (optional)").classes("font-semibold")
            ui.label("tick what you want").classes("text-xs text-gray-500")
        for pid, title, what, makes, needed in opt:
            with ui.row().classes("w-full items-start no-wrap gap-3 py-1"):
                boxes[pid] = ui.checkbox(value=pid in chosen).classes("-mt-1").mark(f"part_{pid}")
                if on_change:
                    boxes[pid].on_value_change(lambda *_: on_change())
                ui.label(pid).classes("vs-pid")
                with ui.column().classes("gap-0"):
                    ui.label(title).classes("font-medium")
                    ui.label(what).classes("text-sm text-gray-600")
                    ui.label("Makes: " + makes + ("" if needed in ("-", "") else f"   ·   Needed for: {needed}")
                             ).classes("text-xs text-gray-500")
    return boxes


def drop_other_station_folder(r, site: str) -> str:
    """When the station changes, an observation folder chosen for the previous station that holds no file of the new
    station is dropped (v0.21.2: TRO1 was searched in the POTS folder). Returns the dropped folder or ''."""
    fol = (r.folders or {}).get("obs", "")
    if not fol or not site:
        return ""
    try:
        has = any(f.name.lower().startswith(site.lower()) for i, f in enumerate(Path(fol).iterdir()) if i < 5000)
    except OSError:
        has = False
    if has:
        return ""
    r.folders.pop("obs", None)
    return fol


def _read_check(path) -> dict | None:
    """summary.json of a run (problems, errors, skipped, score) or None."""
    import json as _json
    try:
        return _json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None


def _open_log(path) -> None:
    """Opens the log file of the last run (or says there is none yet)."""
    p = Path(path) if path else None
    if p is not None and p.exists():
        _open(p)
    else:
        ui.notify("No log yet - it is written when this step runs")


def log_button(get_path, mark: str = ""):
    """The 'Log' button next to every Run button: opens the log file of the last run of that step."""
    b = ui.button("Log", icon="receipt_long", on_click=lambda: _open_log(get_path())).props("flat no-caps")
    b.tooltip("Open the log of the last run (it ends with the summary: problems, errors, skipped, score)")
    if mark:
        b.mark(mark)
    return b


def _period_log(s) -> Path | None:
    """run_log.txt of the latest run of the current period (4 · VTEC products)."""
    try:
        if s.state.ctx is not None:
            return s.state.ctx.run_dir / "run_log.txt"
        d = s.r.dates()
        y = d[0].year
        root = wsp.period_root(Path(s.r.output_root), s.r.site.upper(), y, wsp.doys_of(s.r, y), s.r.run_name)
        logs = sorted(root.glob("runs/*/run_log.txt"))
        return logs[-1] if logs else None
    except Exception:                                  # noqa: BLE001
        return None


def est_label(mark: str):
    """v0.22.3: the bold 'time ≈ … · RAM ≈ …' line next to a Run button."""
    return ui.label("").classes("text-sm font-bold").mark(mark)


def set_est(lbl, text: str, warn: bool) -> None:
    lbl.text = text
    lbl.classes(replace="text-sm font-bold " + ("text-red-700" if warn else "text-gray-800"))


def page_estimate(out_root, key: str, days: int | None, nothing_to_do: bool = False) -> tuple[str, bool]:
    """Time and RAM of a page's run (2 Global data, 3 Station check, Storm) from the earlier runs on this computer."""
    from .. import sysres
    m = sysres.measured(out_root, key)
    if nothing_to_do:
        mins = 0.5
    elif m and days and m.get("sec_per_day"):
        mins = m["sec_per_day"] * days / 60.0
    elif m:
        mins = m["seconds"] / 60.0
    else:
        mins = None
    return sysres.estimate_line(mins, (m or {}).get("peak_mb"), bool(m and m["here"]))


def done_state_card(state: dict, use_label: str, on_use, on_run, mark: str) -> None:
    """v0.22.3: what is already there before a Run (donecheck.py): green = done, amber = run advised.
    v0.22.18: information only - it describes what an EARLIER run left in the results folder; its choices (Run /
    Use it) are the buttons in the Run row of the page (one row, all disabled while the layer runs)."""
    v = state.get("verdict")
    if v in (None, "none"):
        return
    good = v == "good"
    with ui.element("div").classes("w-full rounded-lg px-4 py-3").style(
            f"border-left: 6px solid {'#21ba45' if good else '#f2c037'}; background: "
            f"{'#f0faf3' if good else '#fffaf0'}").mark(mark):
        with ui.row().classes("items-center gap-2 no-wrap"):
            ui.icon("task_alt" if good else "report_problem", size="26px").classes(
                "text-positive" if good else "text-warning")
            ui.label("Earlier result in the results folder: " + state["title"]).classes(
                "text-base font-bold " + ("text-positive" if good else "text-amber-800")).mark(mark + "_title")
        ui.label("This box is about the results an EARLIER run left in the folder - not about the run you start "
                 "now (its progress appears in the log below). " +
                 (f"Choose in the row of the Run button: 'Use it' ({use_label}) or Run again." if good else
                  "A new run is advised for the reason below: press Run.")).classes("text-xs text-gray-600")
        for ln in state.get("lines", [])[:8]:
            ui.label(ln).classes("text-xs text-gray-700 break-all")


def use_button(label: str, on_click, mark: str):
    """v0.22.18: 'Use it' next to the Run button (shown when the earlier result is good)."""
    b = ui.button(f"Use it: {label}", icon="arrow_forward", on_click=on_click).props("outline no-caps").mark(mark)
    b.set_visibility(False)
    return b


def ask_if_done(state: dict, what: str, use_label: str, on_use, run_coro, host) -> bool:
    """v0.22.3: when the results are already there and good, the Run button asks: 1 use them / 2 run again.
    Returns True when the dialog was shown (the caller must not run)."""
    if state.get("verdict") != "good":
        return False

    async def again():
        dlg.close()
        with host:
            await run_coro()
    with host, ui.dialog() as dlg, ui.card().classes("px-8 py-6").style("max-width: 720px"):
        ui.label(f"{what}: already done").classes("text-xl font-bold text-positive").mark("ask_done_title")
        ui.label(state["title"]).classes("text-sm font-semibold")
        for ln in state.get("lines", [])[:6]:
            ui.label(ln).classes("text-xs text-gray-700 break-all")
        with ui.column().classes("gap-2 mt-3 w-full"):
            ui.button(f"1 · Use it (recommended): {use_label}", icon="arrow_forward",
                      on_click=lambda: (dlg.close(), on_use())).props("unelevated no-caps").classes("w-full").mark(
                "ask_done_use")
            ui.button("2 · Run again", icon="refresh", on_click=again).props("outline no-caps").classes(
                "w-full").mark("ask_done_again")
            ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
    dlg.open()
    return True


def done_banner(title: str, ok: bool, summary: str, report: str = "", next_label: str = "", on_next=None,
                extra: tuple | None = None, check: dict | None = None, log: str | Path | None = None) -> None:
    """Large message when a layer has finished: complete (green) or stopped / with problems (amber)."""
    with ui.dialog().props("persistent") as dlg, ui.card().classes("items-center text-center px-10 py-8").style(
            "min-width: 560px"):
        ui.icon("task_alt" if ok else "report_problem", size="84px").classes(
            "text-positive" if ok else "text-warning")
        ui.label(title).classes("text-3xl font-bold " + ("text-positive" if ok else "text-warning")).mark("done_banner")
        ui.label("COMPLETE" if ok else "FINISHED WITH PROBLEMS - see the log").classes(
            "text-xl font-semibold tracking-wide")
        ui.label(summary).classes("text-base text-gray-700 mt-2 break-all").style("max-width: 640px")
        if check:                                      # v0.22.19: the run's codes in the short message too
            from .. import problemcodes
            cc = problemcodes.label(check).get("codes") or []
            if cc:
                ui.label("Codes: " + " · ".join(cc)).classes("text-base font-semibold").mark("done_codes")
        if check:                                      # problems / errors / skipped + confidence score, in bold
            from .. import runcheck
            ui.html(runcheck.box_html(check)).classes("text-left w-full").style("max-width: 760px").mark(
                "done_summary")
        with ui.row().classes("gap-3 mt-5"):
            if report and Path(report).exists():
                ui.button("Open report", icon="description", on_click=lambda: _open(Path(report))).props(
                    "outline no-caps")
            if log and Path(log).exists():
                ui.button("Open log", icon="receipt_long", on_click=lambda: _open(Path(log))).props(
                    "outline no-caps").mark("done_log")
            if extra:                                  # (label, icon, function)
                ui.button(extra[0], icon=extra[1], on_click=lambda: (dlg.close(), extra[2]())).props(
                    "outline no-caps").mark("done_extra")
            if on_next and (ok or next_label.startswith("Open")):     # no 'Next layer' after a failure
                ui.button(next_label, icon="arrow_forward", on_click=lambda: (dlg.close(), on_next())).props(
                    "unelevated no-caps").mark("done_next")
            ui.button("Close", on_click=dlg.close).props("flat no-caps").mark("done_close")
    dlg.open()


def _manifest_summary(folder: Path) -> tuple[bool, str]:
    """(all ok, 'n of m parts ok · x min') from a layer's manifest.json."""
    import json as _json
    try:
        mf = _json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, "no manifest written"
    parts = {k: v for k, v in mf.get("parts", mf).items() if isinstance(v, dict) and "status" in v}
    bad = [k for k, v in parts.items() if v.get("status") not in ("ok", "reused")]
    sec = mf.get("seconds") or 0
    txt = f"{len(parts) - len(bad)} of {len(parts)} parts ok" + (f" · {sec / 60:.0f} min" if sec else "")
    return not bad, txt + (f" · check: {', '.join(bad)}" if bad else "")


def _warn_internet(lines: list) -> None:
    """After a run: a message that stays until closed when a download failed (no internet)."""
    bad = [x for x in lines if "INTERNET INTERRUPTED" in str(x) or "CERTIFICATE PROBLEM" in str(x)]
    if bad:
        ui.notify(str(bad[-1]).split("  ", 1)[-1], type="warning", position="center", timeout=0, close_button="OK",
                  multi_line=True)


PERIOD_LABELS: list = []      # 'Project: POTS · 2024 · DOY 050-075 · 26 days' under the page titles


def internet_line(key: str) -> None:
    """Bold line on a page: what needs the internet there."""
    from .. import net
    ui.label(net.NEEDS[key]).classes("text-sm font-bold text-indigo-900").mark(f"net_{key}")


def page_head(n: int, title: str, hint: str, home=None) -> None:
    key = {1: "project", 2: "global", 3: "station", 4: "pipe", 5: "storm"}.get(n)
    _page_head(n, title, hint, home)
    if key:
        with ui.row().classes("w-full items-center gap-2 pl-14"):
            ui.icon("wifi", size="18px").classes("text-indigo-900")
            internet_line(key)
    if key and key != "project":
        with ui.row().classes("w-full items-center gap-2 pl-14"):
            ui.icon("event", size="18px").classes("text-gray-600")
            PERIOD_LABELS.append(ui.label("").classes("text-sm font-semibold text-gray-700").mark(f"period_{key}"))


def _page_head(n: int, title: str, hint: str, home=None) -> None:
    with ui.row().classes("w-full items-center no-wrap gap-3"):
        ui.html(f'<div class="vs-num big">{n}</div>')
        with ui.column().classes("gap-0"):
            ui.label(title).classes("text-2xl font-semibold")
            ui.label(hint).classes("vs-hint")
        if home:
            ui.space()
            ui.button("Start page", icon="home", on_click=home).props("outline no-caps").classes(
                "shrink-0").mark(f"back_home_{n}").tooltip("Back to the start page (Welcome / Overview); nothing "
                                                             "you entered is lost")


def next_step(show, key: str, label: str, check=None, s=None, own: str = "") -> None:
    def go():
        err = check() if check else ""
        if err:
            ui.notify(err, type="warning")
            return
        show(key)
    with ui.row().classes("w-full justify-end items-center mt-2 gap-3"):
        wait = ui.label("").classes("text-sm text-negative font-semibold")
        b = ui.button(f"Next: {label}", on_click=go).props("unelevated no-caps icon-right=arrow_forward").mark(
            f"next_page_{key}")
    if s is not None and own:
        def upd():
            busy = s.busy_layer() == own
            b.set_enabled(not busy)
            wait.text = f"{s.LAYER[own]} is running - wait until it is complete" if busy else ""
        ui.timer(1.0, upd)


# ===================================================================== start page: the three layers in order
def first_step_key(s) -> str:
    """The page that 'Go to its steps' / Continue opens: the first step not done yet among 1-4; when all are done,
    4 · VTEC products (its step list) - not 6 Results (v0.22.8: the user expected the steps, got the file browser)."""
    st = workflow_status(s)
    return next((k for _, k, *_ in FLOW if k in ("project", "global", "station", "pipe") and not st[k][0]), "pipe")


def _home(s: Studio, wiz: dict) -> None:
    """v0.22.1 start page: the welcome with the three choices - 1 New station, 2 Continue with an existing station
    (the list opens here, with Back), 3 Start clean - then the state of the current project and its six steps. Always
    reachable (left column, top bar, logo). While a run is going on the three choices are locked."""
    from .. import projects
    box = ui.column().classes("w-full gap-5")
    view = {"v": "start"}
    text = {"project": ("place", "Choose the station (code or globe), the data folder, the year and days, and where the "
                                 "results go. Everything else uses these choices."),
            "global": ("public", "Orbits and their screening, satellite health and identity, GLONASS channels, CODE "
                                 "satellite biases, GIM maps. Independent of the station; once per year."),
            "station": ("satellite_alt", "Days and gaps, tracking, signals, receiver SNR / multipath / noise model, "
                                         "receiver DCB, reference-day figures. Once per station and period."),
            "pipe": ("insights", "Daily processing to calibrated STEC / VTEC (M0, M3, M4, E4), validation against the "
                                 "GIM, final product files, single CSV files, ROTI, diurnal maxima, time series."),
            "storm": ("bolt", "A geomagnetic storm of the period at this station: VTEC change against quiet days "
                              "and ionospheric irregularities (ROT / ROTI)."),
            "results": ("folder_open", "Every report, figure and CSV file, per step and run.")}

    def locked() -> bool:
        b = s.busy_layer()
        if b:
            ui.notify(f"{s.LAYER.get(b, b)} is running - wait until it finishes (or stop it) before changing the "
                      "station or cleaning.", type="warning", multi_line=True)
        return bool(b)

    def new_station():
        if locked():
            return
        if not (s.r.site or s.r.data_root):                # nothing chosen yet: just open 1 Project
            wiz["show"]("project")
            return
        s.clear_project(keep_choices=True)                 # deletes nothing; the old project stays in 2 Continue
        s.remember()
        s.started, s.goto = True, "project"
        ui.navigate.reload()

    def open_project(e: dict):
        if locked():
            return
        r = e["recipe"]
        try:
            from ..recipe import add_new_figures
            add_new_figures(r, [f.id for st in s.cat.steps.values() for f in st.figures])
        except Exception:                                  # noqa: BLE001
            pass
        s.r = r
        s.scan, s.status, s.station, s.last_plan = None, [], {}, None
        s.started, s.goto = True, "_next"                  # opens the first step not done yet
        s.remember()
        ui.navigate.reload()

    def go_steps():
        k = first_step_key(s)
        if k == "pipe" and all(workflow_status(s)[x][0] for x in ("project", "global", "station", "pipe")):
            ui.notify("Every step of this project is done: here are its 4 · VTEC products (each step: 1 use it / "
                      "2 run again). The files are in 6 · Results.", type="info", multi_line=True)
        wiz["show"](k)

    def set_view(v):
        if v != "start" and locked():
            return
        view["v"] = v
        refresh()

    def card(key, n, icon, title, sub, note, go, on, extra=""):
        cls = f"vs-start {extra}" + ("" if not s.busy_layer() else " off")
        el = ui.element("div").classes(cls).on("click", on)
        with el:
            ui.label(str(n)).classes("nb")
            with ui.element("div").classes("ic"):
                ui.icon(icon, size="32px")
            ui.label(title).classes("text-xl font-bold mt-1")
            ui.label(sub).classes("text-sm text-gray-700")
            ui.label(note).classes("text-xs text-gray-500")
            ui.label(go).classes("go")
        return el

    def listing():
        found = projects.find(s.r.output_root)
        cur = None
        try:
            cur = str(projects.project_file_for(s.r, Path(s.r.output_root).expanduser())) if s.r.site else None
        except Exception:                                  # noqa: BLE001
            pass
        with ui.element("div").classes("vs-card w-full").mark("start_list"):
            with ui.row().classes("w-full items-center no-wrap gap-3"):
                ui.button("Back", icon="arrow_back", on_click=lambda: set_view("start")).props(
                    "flat no-caps").mark("start_back")
                with ui.column().classes("gap-0"):
                    ui.label("2 · Continue with an existing station").classes("text-xl font-bold text-primary")
                    ui.label(f"Projects found in the results folder {s.r.output_root or '- not chosen'}").classes(
                        "text-xs text-gray-500")
            if not found:
                ui.label("No project found in this results folder yet. Use 1 · New station, or choose the results "
                         "folder in 1 Project.").classes("vs-hint mt-2")
            with ui.column().classes("w-full gap-2 mt-2").style("max-height: 62vh; overflow-y: auto"):
                for i, e in enumerate(found):
                    is_cur = cur is not None and str(e["folder"]) == cur
                    with ui.element("div").classes("vs-proj w-full").on(
                            "click", lambda e=e, c=is_cur: (go_steps() if c else open_project(e))):
                        with ui.row().classes("w-full items-center no-wrap gap-3"):
                            ui.icon("place", size="28px").classes("text-positive")
                            with ui.column().classes("gap-0"):
                                ui.label(e["label"] + ("   (open now)" if is_cur else "")).classes(
                                    "text-base font-semibold")
                                tick = lambda ok: "✓" if ok else "–"           # noqa: E731
                                sc = e.get("score")
                                ui.label(f"Global data {tick(e['global'])} · Station check {tick(e['station'])}"
                                         f" · VTEC products {tick(e['products'])}"
                                         + (f" · last run score {sc}" if sc is not None else "")
                                         + (f" · storms: {', '.join(e['storms'])}" if e["storms"] else "")
                                         ).classes("text-sm text-gray-700")
                                ui.label(f"last saved {e['when_text']} · data: {e['recipe'].data_root or '-'}"
                                         ).classes("text-xs text-gray-500")
                            ui.space()
                            ui.button("Open" if not is_cur else "Go to its steps",
                                      on_click=(go_steps if is_cur else (lambda e=e: open_project(e)))).props(
                                "unelevated no-caps color=positive").mark(f"start_open_{i}")

    def refresh(*_):
        box.clear()
        st = workflow_status(s)
        have = bool(s.r.site and s.r.data_root)
        busy = s.busy_layer()
        with box:
            with ui.element("div").classes("vs-start-hero w-full"):
                ui.label("Welcome to VTEC Studio" if have else "Welcome").classes("text-3xl font-bold text-primary")
                ui.label("Calibrated ionospheric TEC from any GNSS station: the RINEX files of a station become "
                         "calibrated slant and vertical TEC, checked against the CODE global maps and analysed "
                         "(ROTI, storms, diurnal maxima), for any station and any year.").classes(
                    "text-base text-gray-700 mt-1")
                ui.label("Choose how to start. You can come back here at any time (Start page in the left column or "
                         "the top bar); choices 1 and 2 delete nothing.").classes("text-sm text-gray-500 mt-2")
            if busy:
                with ui.element("div").classes("vs-card w-full").style("border-color:#c77700;background:#fff8ec"
                                                                       ).mark("start_busy"):
                    with ui.row().classes("w-full items-center no-wrap gap-3"):
                        ui.spinner("dots", size="26px", color="orange")
                        with ui.column().classes("gap-0"):
                            ui.label(f"Running: {s.LAYER.get(busy, busy)}").classes("text-lg font-semibold")
                            ui.label("The start choices are locked until the run finishes (or is stopped).").classes(
                                "text-sm text-gray-600")
                        ui.space()
                        ui.button("Go to the running step", icon="arrow_forward",
                                  on_click=lambda b=busy: wiz["show"](b)).props("unelevated no-caps").mark(
                            "start_running")
            if view["v"] == "continue" and not busy:
                listing()
            else:
                with ui.element("div").classes("vs-start-grid"):
                    card("new", 1, "add_location_alt", "1 · New station",
                         "Start a new project: another station, year or period",
                         "the results folder and your choices stay; results already made are kept and reused",
                         "Choose the station  →", new_station).mark("start_new home_start")
                    card("cont", 2, "play_circle", "2 · Continue",
                         "with a station already made",
                         "the list of the projects in your results folder, with what is done",
                         "Open the list  →", lambda: set_view("continue"), "cont").mark("start_continue")
                    card("clean", 3, "cleaning_services", "3 · Start clean",
                         "empty settings, nothing ticked",
                         "optionally delete computed results; your data folder is never touched",
                         "Start clean  →", lambda: _start_clean(s), "clean").mark("start_clean")
            if not have:
                with ui.row().classes("gap-6 text-sm text-gray-700"):
                    for ic, t in (("folder", "You need: a folder with the station's observation files, the navigation "
                                             "files and the CODE GIM / DCB files (missing ones can be downloaded)"),
                                  ("schedule", "First run: a few minutes per day of data; later runs reuse everything "
                                               "already made")):
                        with ui.row().classes("items-start no-wrap gap-2 max-w-md"):
                            ui.icon(ic, size="20px").classes("text-primary")
                            ui.label(t)
                return
            # ---- the project that is open now
            try:
                d = s.r.dates()
                per = f"{d[0]:%d %b %Y} – {d[-1]:%d %b %Y} · {len(d)} days" if d else "no days chosen"
            except ValueError:
                per = "the period is not valid"
            nxt = next((k for _, k, *_ in FLOW if k in ("project", "global", "station", "pipe") and not st[k][0]), None)
            with ui.element("div").classes("vs-welcome w-full").mark("home_current"):
                with ui.row().classes("w-full items-center no-wrap gap-4"):
                    ui.icon("place", size="34px").classes("text-primary")
                    with ui.column().classes("gap-0"):
                        ui.label(f"Open now: station {s.r.site.upper()}").classes("text-2xl font-bold text-primary")
                        ui.label(per).classes("text-base text-gray-700")
                        ui.label(f"Data: {s.r.data_root}   ·   Results: {s.r.output_root or '- not chosen'}"
                                 ).classes("text-xs text-gray-500")
                    ui.space()
                    ui.button("Change", icon="edit", on_click=lambda: wiz["show"]("project")).props(
                        "outline no-caps")
                    nt = next((f"{n_} · {t}" for n_, k, t, _ in FLOW if k == nxt), "6 · Results")
                    ui.button(f"Go on: {nt}", icon="arrow_forward", on_click=go_steps).props(
                        "unelevated no-caps").mark("home_next")
            ui.label("Steps of this project - a green tick means done; click a step to open it.").classes(
                "text-sm font-semibold text-gray-600 mt-1")
            for n, key, title, sub in FLOW:
                icon, what = text[key]
                done, note = st[key]
                with ui.element("div").classes("vs-card").style("padding: 12px 22px"):
                    with ui.row().classes("w-full items-center no-wrap gap-3"):
                        ui.html(f'<div class="vs-wrap"><div class="vs-num {"done" if done else ""}">{n}</div>'
                                + ('<span class="vs-tick">&#10003;</span>' if done else '') + '</div>')
                        ui.icon(icon, size="24px").classes("text-primary")
                        with ui.column().classes("gap-0"):
                            ui.label(title).classes("text-lg font-semibold")
                            ui.label(what).classes("text-sm text-gray-600")
                            if key == "global" and done:          # v0.22.2: a new station of the same year
                                ui.label(f"Already made for this year - shared by every station: nothing to run "
                                         f"for {(s.r.site or 'this station').upper()}.").classes(
                                    "text-sm font-semibold text-positive").mark("home_global_reuse")
                        ui.space()
                        if busy == key:
                            with ui.element("div").classes("vs-busy").mark(f"home_busy_{key}"):
                                ui.spinner("dots", size="18px", color="white")
                                ui.label("Running - busy")
                        if key in ("global", "station", "pipe") and done and note and Path(note).exists():
                            ui.button("Report", icon="description", on_click=lambda f=note: _open(Path(f))).props(
                                "flat dense no-caps")
                        if key in ("pipe", "results") and st["pipe"][0]:
                            ui.button("Extract a period", icon="content_cut",
                                      on_click=lambda: wiz["to_extract"]()).props("flat dense no-caps").mark(
                                f"home_extract_{key}").tooltip("figures, CSV files and analyses of any span of the "
                                                               "finished run, each in its own folder")
                        ui.button("Open", on_click=lambda k=key: wiz["show"](k)).props("outline no-caps").mark(
                            f"home_{key}")
    wiz["home_refresh"] = refresh
    refresh()


def _start_clean(s: Studio) -> None:
    """Start clean from the start page or the top bar - locked while a run is going on."""
    b = s.busy_layer()
    if b:
        ui.notify(f"{s.LAYER.get(b, b)} is running - Start clean is possible when it has finished (or is stopped).",
                  type="warning", multi_line=True)
        return
    _factory_reset(s)


# ===================================================================== Layer 1: global products of a year
def _global(s: Studio, wiz: dict) -> None:
    """Layer 1 (globalprod.py): everything that depends only on the satellites and the date - made once per year in
    <results>/_global/<year> and used by every station."""
    import threading
    from .. import globalprod as gp
    g = s.r.step_options.setdefault("_global", {})
    st = {"busy": False, "frac": 0.0, "msg": "", "lines": [], "cancel": None, "seen": 0}
    reuse_box = ui.column().classes("w-full gap-0")   # v0.22.2: 'already made for <year>' card, above the settings
    with ui.element("div").classes("vs-card"):
        with ui.row().classes("items-center gap-3"):
            ui.icon("public", size="30px").classes("text-primary")
            ui.label("Settings and run").classes("text-xl font-semibold")
        ui.label("Global data is made once per year from the global files (navigation, GIM, satellite biases): the "
                 "same for every station. The year and the folder come from the Project page; tick the parts and "
                 "press Run.").classes("vs-hint")

        def proj_years() -> list[int]:
            return sorted({int(y) for y in (s.r.years or [])}) or [int(g.get("year") or 2024)]
        y0 = int(g.get("year") or 0)
        with ui.row().classes("items-center gap-6 mt-2 w-full"):
            yr = ui.select(proj_years(), value=y0 if y0 in proj_years() else proj_years()[0],
                           label="Year (from Project)").props("outlined dense").classes("w-40").mark("global_year")
            with ui.column().classes("gap-0 grow"):
                ui.label("Global files searched in").classes("text-xs text-gray-500")
                folder_lbl = ui.label("").classes("text-sm font-mono break-all").mark("global_folder")
        own = ui.checkbox("The global files are in another folder", value=bool(g.get("own_folder"))).mark(
            "global_own")
        dr = ui.input("Folder with the global files (sub-folders searched)",
                      value=g.get("data_root") if g.get("own_folder") else "").props("outlined dense").classes(
            "w-full")
        dr.bind_visibility_from(own, "value")

        def gdir() -> str:
            return (dr.value or "").strip() if own.value else str(s.r.data_root or "")

        def show_folder(*_):
            folder_lbl.text = gdir() or "(no folder yet - choose the data folder on the Project page)"
        own.on_value_change(show_folder)
        dr.on_value_change(show_folder)
        ui.label("Wanted there: navigation files (RINEX 2 brdc .n / .g or RINEX 3 BRDC _MN), GIM (IONEX), CODE monthly "
                 "DCB, daily OSB (.BIA); the IGS satellite metadata is downloaded when missing.").classes(
            "text-xs text-gray-500")
        with ui.expansion("More options (the defaults are right for a normal run)", icon="tune").classes(
                "w-full text-sm").mark("global_more"):
            ui.label("Navigation tables (part L1.2): the broadcast orbits of the whole year, read from the navigation "
                     "files and screened. Building them takes a while; once made they are kept in the results folder "
                     "and reused.").classes("text-xs text-gray-600")
            nm = ui.toggle({"auto": "Reuse if made, else build (default)", "reuse": "Reuse only (never build)",
                            "rebuild": "Build again"}, value=g.get("nav_mode", "auto")).props(
                "no-caps unelevated dense")
            nf = ui.input("Only if you have them from elsewhere: folder with navigation tables made before "
                          "(e.g. by an older run) - leave empty",
                          value=g.get("nav_folder") or s.r.step_options.get("P1_05", {}).get("nav_folder", "")
                          ).props("outlined dense").classes("w-full")
            with ui.row().classes("items-center gap-6"):
                online = ui.checkbox("Download the IGS satellite metadata when missing (needs internet; for L1.4)",
                                     value=g.get("online", True))
                force = ui.checkbox("Recompute every part (ignore what is already made)", value=False)
        from . import guide
        boxes = parts_blocks(guide.L1_MAND, guide.L1_OPT, g.get("parts", []))
        for pid in ("L1.1", "L1.2", "L1.7"):
            boxes[pid] = SimpleNamespace(value=True)
        with ui.row().classes("gap-3 mt-2 items-center"):
            go_btn = ui.button("Run 2 · Global data", icon="play_arrow", on_click=lambda: ask_run()).props(
                "unelevated no-caps size=md").mark("global_build")
            g_use = use_button("Next 3 · Station check", lambda: to_station(), "global_use")
            stop_btn = ui.button("Stop", icon="stop", on_click=lambda: st["cancel"] and st["cancel"].set()).props(
                "flat no-caps color=negative")
            stop_btn.set_visibility(False)
            log_button(lambda: out_dir() / "global_log.txt", "global_log")
            ui.button("Open report", icon="description", on_click=lambda: open_report()).props("flat no-caps")
            ui.button("Open folder", icon="folder_open", on_click=lambda: _open(out_dir())).props("flat no-caps")
        g_est = est_label("global_est")
        ui.label("'Run 2 · Global data' is the only button here that computes: it makes the three mandatory parts and the "
                 "ticked ones, then shows the status below. Parts already made are kept, not redone. 'Open report' and "
                 "'Open folder' only show the results; 'Next: 3 · Station check' only changes the page.").classes(
            "text-xs text-gray-500")
        bar = ui.linear_progress(value=0, show_value=False).props("rounded size=8px")
        bar.set_visibility(False)
        msg = ui.label("").classes("text-sm text-gray-600")
        log = ui.log(max_lines=400).classes("w-full h-40 text-xs").mark("global_logwin")
        log.set_visibility(False)
    stat_box = ui.column().classes("w-full gap-4")
    dlg_host = ui.element("div")                       # dialogs and the done banner live here (never cleared)

    def out_dir() -> Path:
        return gp.root(s.r.output_root or ".", int(yr.value or 2024))

    def project_doys() -> list[int]:
        try:
            return [d.timetuple().tm_yday for d in s.r.dates() if d.year == int(yr.value or 2024)]
        except (ValueError, TypeError, AttributeError):
            return []

    def reuse_info() -> dict:
        return gp.reuse_check(s.r.output_root, int(yr.value or 2024), gdir(), project_doys())

    def to_station():
        wiz["show"]("station")

    def run_again_dialog(rc: dict):
        """Option 2: run again - says what is redone and warns when the year was made from another folder."""
        y = int(yr.value or 2024)

        async def go():
            dlg.close()
            with dlg_host:
                await build_()
        with dlg_host, ui.dialog() as dlg, ui.card().classes("px-8 py-6").style("max-width: 760px"):
            ui.label(f"Run 2 · Global data {y} again?").classes("text-xl font-bold")
            ui.label("Only the parts whose input files changed are computed again; the others are reused. The "
                     "inventory (L1.1) is made again from the folder shown on this page.").classes("text-sm")
            if rc.get("folder") and not rc.get("same_folder"):
                ui.label(f"Attention: {y} was made from another folder: {rc['folder']}. Running from {gdir()} "
                         f"replaces the inventory, the satellite biases (L1.5) and the GIM index (L1.6) of {y} - "
                         "for every station - by what this folder contains. If this folder has fewer global files, "
                         "cancel, tick 'The global files are in another folder' and give the folder above. The "
                         "navigation tables are kept (reused).").classes(
                    "text-sm font-semibold text-amber-800 break-all").mark("global_other_folder")
            with ui.row().classes("gap-3 mt-4 justify-end w-full"):
                ui.button("Cancel", on_click=dlg.close).props("flat no-caps").mark("global_again_cancel")
                ui.button("Run again", icon="play_arrow", on_click=go).props(
                    "unelevated no-caps").mark("global_again_go")
        dlg.open()

    async def ask_run():
        """v0.22.2: when the year is already made, the Run button offers the two options instead of running."""
        if st["busy"]:
            return
        rc = reuse_info() if s.r.output_root else {"verdict": "none"}
        if rc.get("verdict") != "reuse":
            with dlg_host:
                await build_()
            return
        y = int(yr.value or 2024)
        with dlg_host, ui.dialog() as dlg, ui.card().classes("px-8 py-6").style("max-width: 720px"):
            ui.label(f"2 · Global data {y} is already made").classes("text-xl font-bold text-positive")
            ui.label(f"It depends only on the year, not on the station, so {(s.r.site or 'this station').upper()} "
                     "can use it as it is. Choose:").classes("text-sm")
            with ui.column().classes("gap-2 mt-3 w-full"):
                ui.button(f"1 · Use it (recommended) - go to 3 · Station check", icon="arrow_forward",
                          on_click=lambda: (dlg.close(), to_station())).props("unelevated no-caps").classes(
                    "w-full").mark("global_ask_use")
                ui.button("2 · Run again (update)", icon="refresh",
                          on_click=lambda: (dlg.close(), run_again_dialog(rc))).props("outline no-caps").classes(
                    "w-full").mark("global_ask_again")
                ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
        dlg.open()

    def reuse_card(rc: dict):
        """v0.22.2: top card when the year is already made - say clearly that a new station needs no run."""
        y = int(yr.value or 2024)
        site = (s.r.site or "this station").upper()
        good = rc["verdict"] == "reuse"
        with ui.element("div").classes("vs-card").style(
                f"border-left: 6px solid {'#21ba45' if good else '#f2c037'}").mark("global_reuse"):
            with ui.row().classes("items-center gap-3 no-wrap"):
                ui.icon("task_alt" if good else "report_problem", size="34px").classes(
                    "text-positive" if good else "text-warning")
                ui.label(f"Already made for {y} - no need to run it again for {site}" if good else
                         f"Made for {y}, but a run is advised").classes("text-xl font-bold " + (
                    "text-positive" if good else "text-warning")).mark("global_reuse_title")
            ui.label("2 · Global data depends only on the year (satellites, orbits, CODE biases, GIM index), never on "
                     "the station: every station of the year uses the same results.").classes("text-sm")
            ui.label(f"Made {rc['time'] or '-'}" + (f" from {rc['folder']}" if rc['folder'] else "") +
                     f" · {rc['parts_ok']} of {rc['parts']} parts ok" +
                     (f" (check: {', '.join(rc['bad'])})" if rc['bad'] else "")).classes(
                "text-sm text-gray-700 break-all")
            if not good:
                ui.label("Why: " + rc["why"]).classes("text-sm font-semibold text-amber-800")
            elif rc["folder"] and not rc["same_folder"]:
                ui.label("It was made from another data folder - that is fine: the global files are the same "
                         "products for every station.").classes("text-sm text-gray-600")
            for item, d in rc["missing"].items():
                ui.label(f"{item}: no file for DOY {d} of this project's days" +
                         ("" if item == "GPS navigation" else " (information; the station's own GIM folder is used "
                          "by 4 · VTEC products)" if item.startswith("GIM") else "")).classes("text-xs text-gray-600")
            ui.label("This box is about the results an EARLIER run left in the folder, not about a run you start "
                     "now. Choose with the buttons in the row of 'Run 2 · Global data' further down: " +
                     ("'Use it' (recommended) or Run (it asks before running again)." if good else
                      "Run (recommended) or 'Use it' as it is.")).classes("text-xs text-gray-600")
            g_use.set_visibility(True)

    def open_report():
        f = out_dir() / f"global_{int(yr.value or 2024)}_report.html"
        if f.exists():
            _open(f)
        else:
            ui.notify("No report for this year yet - press 'Run 2 · Global data'")

    def remember():
        g.update(year=int(yr.value or 2024), data_root=dr.value or "", own_folder=bool(own.value), nav_mode=nm.value,
                 nav_folder=nf.value or "",
                 online=bool(online.value), parts=[k for k, b in boxes.items() if b.value])
        s.remember()

    def refresh(*_):
        ys = proj_years()                                  # follow the Project page (year and folder)
        if list(yr.options) != ys:
            yr.options = ys
            yr.update()
        if yr.value not in ys:
            yr.value = ys[0]
        show_folder()
        stat_box.clear()
        reuse_box.clear()
        g_use.set_visibility(False)
        if not s.r.output_root:
            with stat_box:
                ui.label("Choose the results folder in Project (1.2) first.").classes("vs-hint")
            return
        mf = gp.status(s.r.output_root, int(yr.value or 2024))
        try:
            _rc = reuse_info() if mf else {"verdict": "none"}
        except Exception:                                  # noqa: BLE001 - information only
            _rc = {"verdict": "none"}
        set_est(g_est, *page_estimate(s.r.output_root, "global", 1, _rc.get("verdict") == "reuse"))
        if mf:
            with reuse_box:
                reuse_card(reuse_info())
        with stat_box:
            with ui.element("div").classes("vs-card"):
                ui.label(f"Status of {int(yr.value or 2024)}  ·  {out_dir()}").classes("text-lg font-semibold")
                if not mf:
                    ui.label("Not built yet for this year.").classes("vs-hint")
                    return
                rows = []
                for pid, title, _ in gp.PARTS:
                    p = mf.get("parts", {}).get(pid, {})
                    keys = {k: v for k, v in p.items() if k not in ("status", "sig", "time", "unreadable", "made_by") and
                            not isinstance(v, (list, dict))}
                    rows.append({"part": pid, "title": title, "status": p.get("status", "not run"),
                                 "when": (p.get("time", "") + (f"  ({p['made_by']})" if p.get("made_by") else "")),
                                 "summary": p.get("why") or ", ".join(
                                     f"{k}: {v}" for k, v in list(keys.items())[:6])})
                ui.table(columns=[{"name": c, "label": c.capitalize(), "field": c, "align": "left"} for c in
                                  ("part", "title", "status", "when", "summary")], rows=rows,
                         row_key="part").props("dense flat wrap-cells").classes("w-full")
            for f in figio.previews(out_dir() / "FIGURES", "FG"):
                with ui.element("div").classes("vs-card"):
                    ui.image(img_url(f)).classes("w-full cursor-pointer").on("click", lambda f=f: _open(f))

    def tick():
        bar.value = st["frac"]
        msg.text = st["msg"]
        go_btn.set_enabled(not st["busy"] and not s.busy_layer())
        g_use.set_enabled(not st["busy"] and not s.busy_layer())
        reuse_box.set_visibility(not st["busy"])           # v0.22.18: the earlier result is hidden while it runs
        while st["seen"] < len(st["lines"]):
            log.push(st["lines"][st["seen"]])
            st["seen"] += 1
    ui.timer(0.5, tick)

    def clear_log():
        """v0.22.18: opening the page shows an empty log (the earlier one stays in global_log.txt - Log button)."""
        if st["busy"] or s.busy_layer() == "global":
            return
        log.clear()
        log.set_visibility(False)
        st["lines"], st["seen"], st["msg"], st["frac"] = [], 0, "", 0.0
        msg.text = ""
        bar.set_visibility(False)
    wiz["global_clearlog"] = clear_log

    async def build_():
        if st["busy"]:
            return
        if not s.r.output_root:
            ui.notify("Choose the results folder in Project (1.2) first")
            return
        if not gdir() or not Path(gdir()).is_dir():
            ui.notify("Choose the data folder on the Project page (or tick 'another folder' here)", type="warning")
            return
        remember()
        o = gp.GOptions(year=int(yr.value), data_root=gdir(), results=str(s.r.output_root), nav_mode=nm.value,
                        nav_folder=nf.value or "", parts=[k for k, b in boxes.items() if b.value],
                        formats=figio.formats(s.r), dpi=int(s.r.dpi or 300), online=bool(online.value),
                        force=bool(force.value))
        if s.busy_layer():
            ui.notify(f"{s.LAYER[s.busy_layer()]} is running - wait until it is complete", type="warning")
            return
        st.update(busy=True, frac=0.0, msg="starting", lines=[], seen=0, cancel=threading.Event())
        s.set_busy("global")
        log.clear()
        log.set_visibility(True)
        bar.set_visibility(True)
        stop_btn.set_visibility(True)
        go_btn.set_enabled(False)

        def prog(f, m):
            st["frac"], st["msg"] = f, m
        err = ""
        from .. import sysres
        smp, t_0 = sysres.Sampler().start(), time.time()
        try:
            await run.io_bound(gp.run, o, st["lines"].append, prog, st["cancel"])
            st["msg"] = "done"
            _warn_internet(st["lines"])
            sysres.record(s.r.output_root, "global", 1, time.time() - t_0, smp.stop(), "")   # v0.22.3: estimate
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            st["msg"] = f"stopped: {err}"
        s.set_busy("")
        ok, summ = _manifest_summary(out_dir())
        done_banner(f"2 · Global data {o.year}", ok and not err, err or summ,
                    str(out_dir() / f"global_{o.year}_report.html"), "Next: 3 · Station check",
                    lambda: wiz["show"]("station"), check=_read_check(out_dir() / "summary.json"),
                    log=out_dir() / "global_log.txt")
        st["busy"] = False
        st["frac"] = 1.0
        stop_btn.set_visibility(False)
        go_btn.set_enabled(True)
        refresh()
    yr.on_value_change(refresh)
    wiz["global_refresh"] = refresh
    refresh()


# ===================================================================== Layer 2: station data checks
def _station(s: Studio, wiz: dict) -> None:
    """Layer 2 part A (stationprod.py): the station's own observation data before any VTEC processing."""
    import threading
    from .. import globalprod as gp
    from .. import stationprod as sp
    st = {"busy": False, "frac": 0.0, "msg": "", "lines": [], "cancel": None, "seen": 0}
    with ui.element("div").classes("vs-card"):
        with ui.row().classes("items-center gap-3"):
            ui.icon("satellite_alt", size="30px").classes("text-primary")
            ui.label("Settings and run").classes("text-xl font-semibold")
        ui.label("Uses the station, data folder and days of the Project page and the orbits of Global data. Tick "
                 "what you want below and press 'Run 3 · Station check'; the report opens with every table and figure.").classes("vs-hint")
        info = ui.label("").classes("text-sm mt-1")
        from . import guide
        so = s.r.step_options.setdefault("_station", {})

        def keep_opts():
            so.update(parts=[k for k, b in boxes.items() if b.value], ref_doy=int(refd.value or 0),
                      gps_l1_code=str(gcode.value or "C1C"))
            s.remember()
        boxes = parts_blocks(guide.L2_MAND, guide.L2_OPT, so.get("parts", []), on_change=keep_opts)
        charz, keepd, refon = boxes["L2.5+6"], boxes["L2.7"], boxes["L2.8"]
        with ui.row().classes("items-center gap-4 pl-10"):
            refd = ui.number("L2.8 reference DOY (0 = the quietest complete day, chosen by Kp)",
                             value=int(so.get("ref_doy", 0)), min=0, max=366, format="%d",
                             on_change=lambda *_: keep_opts()).props("dense outlined").classes("w-96").mark(
                "station_ref_doy")
        with ui.row().classes("items-center gap-4 pl-10"):
            gcode = ui.select({"C1C": "C1C - C/A code (as the VTEC product; default)",
                               "C1W": "C1W - P code (P1-P2, the convention of the CODE receiver DCBs)"},
                              value=str(so.get("gps_l1_code", "C1C")), label="L2.6 GPS receiver DCB: code on L1",
                              on_change=lambda *_: keep_opts()).props("dense outlined").classes("w-96").mark(
                "station_gps_l1_code")
            ui.label("Both are computed every day; this chooses the main value (the other is kept in the tables). "
                     "Only the summary is redone - no day is decoded again.").classes("vs-hint")
        with ui.expansion("More options").classes("w-full text-sm"):
            alld = ui.checkbox("Every day found in the folder (not only the chosen days)", value=False)
            force = ui.checkbox("Scan every day again", value=False)
        charz.mark("station_l25")
        keepd.mark("station_keep_decoded")
        refon.mark("station_l28")
        with ui.row().classes("gap-3 mt-2 items-center"):
            go_btn = ui.button("Run 3 · Station check", icon="play_arrow", on_click=lambda: ask_run()).props(
                "unelevated no-caps size=md").mark("station_build")
            s_use = use_button("Next 4 · VTEC products", lambda: wiz["show"]("pipe"), "station_use")
            stop_btn = ui.button("Stop", icon="stop", on_click=lambda: st["cancel"] and st["cancel"].set()).props(
                "flat no-caps color=negative")
            stop_btn.set_visibility(False)
            log_button(lambda: out_dir() / "station_log.txt", "station_log")
            ui.button("Open report", icon="description", on_click=lambda: open_report()).props("flat no-caps")
            ui.button("Open folder", icon="folder_open", on_click=lambda: _open(out_dir())).props("flat no-caps")
        s_est = est_label("station_est")
        s_done = ui.column().classes("w-full gap-0")
        dlg_host = ui.element("div")
        bar = ui.linear_progress(value=0, show_value=False).props("rounded size=8px")
        bar.set_visibility(False)
        msg = ui.label("").classes("text-sm text-gray-600")
        log = ui.log(max_lines=400).classes("w-full h-40 text-xs").mark("station_logwin")
        log.set_visibility(False)
    stat_box = ui.column().classes("w-full gap-4")

    def year() -> int:
        return int(s.r.years[0]) if s.r.years else 2024

    def out_dir() -> Path:
        return sp.root(s.r.output_root or ".", s.r.site or "SITE", year())

    def open_report():
        f = out_dir() / f"station_{(s.r.site or '').upper()}_{year()}_report.html"
        _open(f) if f.exists() else ui.notify("No report yet - press 'Run 3 · Station check'")

    def chosen_days() -> list[int]:
        try:
            return [] if alld.value else sorted({d.timetuple().tm_yday for d in s.r.dates() if d.year == year()})
        except (ValueError, TypeError):
            return []

    def done_state() -> dict:
        from .. import donecheck
        if not (s.r.output_root and s.r.site):
            return {"verdict": "none"}
        try:
            return donecheck.station(s.r.output_root, s.r.site, year(), chosen_days(), bool(force.value))
        except Exception:                                  # noqa: BLE001 - information only
            return {"verdict": "none"}

    async def ask_run():
        if not ask_if_done(done_state(), "3 · Station check", "Next: 4 · VTEC products", lambda: wiz["show"]("pipe"),
                           build_, dlg_host):
            with dlg_host:
                await build_()

    def show_done():
        s_done.clear()
        stt = done_state()
        with s_done:
            done_state_card(stt, "Next: 4 · VTEC products", lambda: wiz["show"]("pipe"), ask_again, "station_done")
        s_use.set_visibility(stt.get("verdict") == "good")
        n = len(stt.get("todo", [])) if stt.get("verdict") not in (None, "none") else len(chosen_days() or [])
        set_est(s_est, *page_estimate(s.r.output_root, "station", n or None, stt.get("verdict") == "good"))

    async def ask_again():
        with dlg_host:
            await build_()

    def refresh(*_):
        show_done()
        info.text = (f"Station {(s.r.site or '-').upper()} · year {year()} · data folder {s.r.data_root or '-'} · "
                     f"orbits of 2 · Global data: {'ready' if (gp.nav_dir(s.r.output_root or '.', year()) / f'nav_clean_gps_{year()}.csv.gz').exists() else 'not built (run 2 · Global data first)'}")
        stat_box.clear()
        if not s.r.output_root or not s.r.site:
            return
        mf = sp.status(s.r.output_root, s.r.site, year())
        with stat_box:
            with ui.element("div").classes("vs-card"):
                ui.label(f"Status of {s.r.site.upper()} {year()}  ·  {out_dir()}").classes("text-lg font-semibold")
                if not mf:
                    ui.label("Not checked yet.").classes("vs-hint")
                    return
                rows = [{"part": p, "title": t, "summary": json.dumps(mf.get(p, ""), default=str)[:300]}
                        for p, t, _ in sp.PARTS[:-1]]
                ui.label(f"{mf.get('days')} days · made {mf.get('time')} ({mf.get('made_by')})").classes("text-sm")
                ui.table(columns=[{"name": c, "label": c.capitalize(), "field": c, "align": "left"} for c in
                                  ("part", "title", "summary")], rows=rows, row_key="part").props(
                    "dense flat wrap-cells").classes("w-full")
            for f in figio.previews(out_dir() / "FIGURES", "FO"):
                with ui.element("div").classes("vs-card"):
                    ui.image(img_url(f)).classes("w-full cursor-pointer").on("click", lambda f=f: _open(f))

    def tick():
        bar.value = st["frac"]
        msg.text = st["msg"]
        go_btn.set_enabled(not st["busy"] and not s.busy_layer())
        s_use.set_enabled(not st["busy"] and not s.busy_layer())
        s_done.set_visibility(not st["busy"])              # v0.22.18: the earlier result is hidden while it runs
        while st["seen"] < len(st["lines"]):
            log.push(st["lines"][st["seen"]])
            st["seen"] += 1
    ui.timer(0.5, tick)

    def clear_log():
        """v0.22.18: opening the page shows an empty log (the earlier one stays in station_log.txt - Log button)."""
        if st["busy"] or s.busy_layer() == "station":
            return
        log.clear()
        log.set_visibility(False)
        st["lines"], st["seen"], st["msg"], st["frac"] = [], 0, "", 0.0
        msg.text = ""
        bar.set_visibility(False)
    wiz["station_clearlog"] = clear_log

    async def build_(confirmed: bool = False):
        if st["busy"]:
            return
        if not (s.r.output_root and s.r.site and s.r.data_root):
            ui.notify("Choose the station, the data folder and the results folder in the pipeline first")
            return
        if charz.value:
            gt = gp.root(s.r.output_root, year()) / "tables"
            if not list(gt.glob(f"L1_5_*_{year()}*")) or not list(gt.glob(f"L1_6_gim_index_{year()}*")):
                ui.notify("L2.5+6 needs Global data L1.5 and L1.6 of this year (satellite DCBs, GIM): tick them in "
                          "step 2 and run 2 · Global data first. Running the other parts now.", type="warning",
                          multi_line=True, timeout=9000)
        days = [] if alld.value else sorted({d.timetuple().tm_yday for d in s.r.dates() if d.year == year()})
        o = sp.SOptions(site=s.r.site, year=year(), data_root=str(s.r.data_root), results=str(s.r.output_root),
                        days=days, obs_folder=s.r.folders.get("obs", "") if s.r.folders else "",
                        formats=figio.formats(s.r), dpi=int(s.r.dpi or 300), force=bool(force.value),
                        characterise=bool(charz.value), keep_decoded=bool(keepd.value),
                        reference=bool(refon.value), ref_doy=int(refd.value or 0),
                        gps_l1_code=str(gcode.value or "C1C"))
        if s.busy_layer():
            ui.notify(f"{s.LAYER[s.busy_layer()]} is running - wait until it is complete", type="warning")
            return
        if not confirmed:                              # v0.22.14: other settings than the station check already there
            from .. import confchange
            from nicegui import background_tasks
            sroot0 = sp.root(o.results, o.site, o.year)
            try:
                changes = confchange.station_conflict(o, sroot0)
            except Exception:                          # noqa: BLE001 - never block a run on this check
                changes = []
            if changes:
                async def again():
                    with dlg_host:
                        await build_(True)

                def keep(_name):
                    try:
                        kept = confchange.keep_station_copy(sroot0)
                        ui.notify(f"Earlier station check kept in {kept}", type="positive", multi_line=True)
                    except Exception as e:             # noqa: BLE001
                        ui.notify(f"could not keep a copy ({e}) - nothing was run", type="negative", multi_line=True)
                        return
                    background_tasks.create(again())
                conflict_dialog(dlg_host, f"3 · Station check {o.site.upper()} {o.year}: other settings", changes,
                                "Keep a copy of the earlier results, then run",
                                f"The station check has one folder per station and year ({sroot0}). 'Keep a copy' "
                                f"saves its report, tables, figures and log in {sroot0.name}_kept_<date_time> next to "
                                "it; the per-day scans are shared and reused.", keep,
                                lambda: background_tasks.create(again()))
                return
        s.set_busy("station")
        st.update(busy=True, frac=0.0, msg="starting", lines=[], seen=0, cancel=threading.Event())
        log.clear()
        log.set_visibility(True)
        bar.set_visibility(True)
        stop_btn.set_visibility(True)
        go_btn.set_enabled(False)

        def prog(f, m):
            st["frac"], st["msg"] = f, m
        from .. import sysres
        import re as _re
        smp, t_0 = sysres.Sampler().start(), time.time()
        try:
            await run.io_bound(sp.run, o, st["lines"].append, prog, st["cancel"])
            st["msg"] = "done"
            _warn_internet(st["lines"])
            err = ""
            _m = _re.search(r"\((\d+) days scanned now", "\n".join(st["lines"][-30:]))
            if _m and int(_m.group(1)):                       # v0.22.3: measured time per scanned day
                sysres.record(o.results, "station", int(_m.group(1)), time.time() - t_0, smp.stop(), o.site.upper())
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            st["msg"] = f"stopped: {err}"
        s.set_busy("")
        sroot = sp.root(o.results, o.site, o.year)
        ok, summ = _manifest_summary(sroot)
        done_banner(f"3 · Station check {o.site.upper()} {o.year}", ok and not err, err or summ,
                    str(sroot / f"station_{o.site.upper()}_{o.year}_report.html"), "Next: 4 · VTEC products",
                    lambda: wiz["show"]("pipe"), check=_read_check(sroot / "summary.json"),
                    log=sroot / "station_log.txt")
        st["busy"] = False
        st["frac"] = 1.0
        stop_btn.set_visibility(False)
        go_btn.set_enabled(True)
        refresh()
    wiz["station_refresh"] = refresh
    alld.on_value_change(refresh)
    force.on_value_change(refresh)
    refresh()


# ===================================================================== Storm page
def _cells_column_text(line: str) -> str:
    from ..steps.cells import column_text
    return column_text(line)


def _storm(s: Studio, wiz: dict, panels) -> None:
    """Storm analysis (vtecstudio/storm.py) of a results folder that holds the storm days (product + E4)."""
    from .. import storm as stm
    st = {"busy": False}
    with ui.element("div").classes("vs-card"):
        with ui.row().classes("items-center gap-3"):
            ui.icon("bolt", size="30px").classes("text-amber-600")
            ui.label("Choose the storm").classes("text-xl font-semibold")
        ui.label("Reads the product of a results folder (VTEC products). Days that are not processed yet can be "
                 "prepared with one click.").classes("vs-hint")
        with ui.row().classes("items-end gap-4 mt-2"):
            try:
                _d = s.r.dates()
                d0 = _d[len(_d) // 2].isoformat() if _d else ""
            except ValueError:
                d0 = ""
            dt = ui.input("Storm date (YYYY-MM-DD)", value=d0).props("outlined dense").classes("w-48")
            with ui.menu().props("no-parent-event") as menu:
                ui.date().bind_value(dt).props("mask=YYYY-MM-DD")
            with dt.add_slot("append"):
                ui.icon("event").on("click", menu.open).classes("cursor-pointer")
            before = ui.number("Days before", value=1, min=0, max=10, precision=0).props("outlined dense").classes("w-28")
            after = ui.number("Days after", value=3, min=0, max=15, precision=0).props("outlined dense").classes("w-28")
            el = ui.number("Elevation mask ROTI / maps (deg)", value=20, min=5, max=60, precision=0).props(
                "outlined dense").classes("w-56")
        with ui.row().classes("items-end gap-4"):
            qmode = ui.toggle({"auto": "Quiet days: automatic", "iqd": "International Quiet Days",
                               "median27": "27-day median", "manual": "My list"}, value="auto").props(
                "no-caps unelevated dense").mark("storm_qmode")
            nq = ui.number("Number of quiet days", value=5, min=1, max=15, precision=0).props("outlined dense").classes("w-44")
            qlist = ui.input("Quiet days (DOY, e.g. 120,121,125)").props("outlined dense").classes("w-64")
            nq.bind_visibility_from(qmode, "value", backward=lambda v: v in ("auto", "iqd"))
            qlist.bind_visibility_from(qmode, "value", value="manual")
        ui.label("Automatic: the days within 15 days of the storm (outside the window) with the lowest daily Kp sum "
                 "(GFZ), then the lowest median ROTI; without Kp, ROTI only. International Quiet Days: the official "
                 "Q1-Q5 days of the month (GFZ, from Kp; internet once, then stored), quietest first. 27-day median: "
                 "every usable day of the 27 days (one solar rotation) before the storm window, disturbed days "
                 "included - the product must cover those days. Flagged and incomplete days are always left out. "
                 "SYM-H is not used in this version.").classes("text-xs text-gray-500")
        ev_box = ui.row().classes("w-full items-center gap-2")
        folder_sel = ui.select({}, label="Results folder").props("outlined dense").classes("w-full")
        cov_box = ui.column().classes("w-full gap-1")
        st_done = ui.column().classes("w-full gap-0")
        st_host = ui.element("div")
        with ui.row().classes("gap-3 items-center"):
            go_btn = ui.button("Run storm analysis", icon="bolt", on_click=lambda: ask_storm()).props("unelevated no-caps")
            st_use = use_button("show its results", lambda: show_existing(options()), "storm_use")
            storm_stop = ui.button("Stop", icon="stop", on_click=lambda: st.get("cancel") and st["cancel"].set()).props(
                "flat no-caps color=negative").mark("storm_stop")              # v0.22.13
            storm_stop.set_visibility(False)
            log_button(lambda: _storm_log(), "storm_logbtn")
            prep_btn = ui.button("Prepare these days (VTEC products)", icon="playlist_add",
                                 on_click=lambda: prepare()).props("flat no-caps")
        st_est = est_label("storm_est")
        spin = ui.row().classes("items-center gap-2")
        slog = ui.log(max_lines=400).classes("w-full h-40 vs-console p-3").mark("storm_log")
        slog.push("the progress of the storm analysis appears here (also saved as storm_log.txt in the storm folder)")
    res_box = ui.column().classes("w-full gap-4")
    slines = {"lines": [], "seen": 0}

    def _storm_log():
        try:
            fs = sorted(Path(folder_sel.value).glob("outputs/STORM/*/storm_log.txt"), key=lambda q: q.stat().st_mtime)
            return fs[-1] if fs else None
        except Exception:                              # noqa: BLE001
            return None

    def stick():
        st_use.set_enabled(not st["busy"] and not s.busy_layer())
        st_done.set_visibility(not st["busy"])             # v0.22.18: the earlier result is hidden while it runs
        while slines["seen"] < len(slines["lines"]):
            slog.push(slines["lines"][slines["seen"]])
            slines["seen"] += 1
    ui.timer(0.5, stick)

    def clear_log():
        """v0.22.18: opening the page shows an empty log (each analysis keeps its storm_log.txt - Log button)."""
        if st["busy"] or s.busy_layer() == "storm":
            return
        slog.clear()
        slog.push("the progress of the storm analysis appears here (also saved as storm_log.txt in the storm folder)")
        slines["lines"], slines["seen"] = [], 0
    wiz["storm_clearlog"] = clear_log

    def options():
        try:
            d = date.fromisoformat((dt.value or "").strip())
        except ValueError:
            return None
        q = [int(x) for x in (qlist.value or "").replace(";", ",").split(",") if x.strip().isdigit()]
        return stm.StormOptions(storm_date=d, days_before=int(before.value or 0), days_after=int(after.value or 0),
                                quiet_mode=qmode.value, quiet_days=q, n_quiet=int(nq.value or 5),
                                el_min=float(el.value or 20), formats=tuple(figio.formats(s.r)), dpi=int(s.r.dpi or 300))

    def folders():
        out = Path(s.r.output_root or ".")
        return sorted([p for p in out.glob(f"{s.r.site.upper()}_*_DOY*") if (p / "outputs" / "FINAL").is_dir()],
                      reverse=True) if out.exists() else []

    sel_state: dict = {"key": None}

    def refresh(*_):
        if sel_state.get("inside"):                  # v0.22.27: the folder set below calls refresh again
            return
        sel_state["inside"] = True
        try:
            _refresh()
        finally:
            sel_state["inside"] = False

    def _refresh():
        o = options()
        cov_box.clear()
        fs = folders()
        best, info = None, {}
        if o:
            for f in fs:
                c = stm.coverage(f, s.r.site, o)
                info[f] = c
                if not c["missing"] and not c["no_e4"] and (best is None or len(c["quiet_candidates"]) >
                                                             len(info[best]["quiet_candidates"])):
                    best = f
        folder_sel.options = {str(f): f.name + ("" if f not in info else
                              ("  - covers the storm window" if not info[f]["missing"] else
                               f"  - {len(info[f]['missing'])} window days missing")) for f in fs}
        # v0.22.27 (MET3 2023): when the storm date or window changes, the folder follows it (the folder of an
        # earlier choice, e.g. the 2024 run, stayed selected for a 2023 storm); a folder the user picks stays.
        key = (o.storm_date, o.days_before, o.days_after) if o else None
        moved = key != sel_state.get("key")
        sel_state["key"] = key
        cur = Path(folder_sel.value) if folder_sel.value else None
        gone = folder_sel.value not in folder_sel.options
        if best is not None and (gone or (moved and cur in info and (info[cur]["missing"] or info[cur]["no_e4"]))):
            folder_sel.value = str(best)
        elif o and fs and (gone or (moved and cur is not None and not stm.folder_holds(cur, o))):
            same = [f for f in fs if stm.folder_holds(f, o)]
            folder_sel.value = str(same[0] if same else fs[0])
        elif gone:
            folder_sel.value = str(fs[0]) if fs else None
        folder_sel.update()
        with cov_box:
            if o is None:
                ui.label("Type a date as YYYY-MM-DD.").classes("text-sm text-red-700")
            elif not fs:
                ui.label("No results folder with a VTEC product yet.").classes("text-sm text-amber-800")
            elif folder_sel.value:
                c = info.get(Path(folder_sel.value)) or stm.coverage(Path(folder_sel.value), s.r.site, o)
                w = c["window"]
                ok = not c["missing"] and not c["no_e4"]
                ui.html(f"Storm window DOY {w[0]:03d}-{w[-1]:03d} ({o.storm_date - timedelta(days=o.days_before)} to "
                        f"{o.storm_date + timedelta(days=o.days_after)}): " +
                        ("<b style='color:#1f8a70'>all days in the product with E4</b>" if ok else
                         f"<b style='color:#c62828'>missing {c['missing'] or ''} {'without E4 ' + str(c['no_e4']) if c['no_e4'] else ''}</b>") +
                        f"; quiet-day candidates: {len(c['quiet_candidates'])}" +
                        (f" (P3_01-flagged days left out: {', '.join(map(str, c['flagged_excluded']))})"
                         if c.get("flagged_excluded") else "") +
                        (f" (incomplete days left out: {', '.join(map(str, c['incomplete_excluded']))})"
                         if c.get("incomplete_excluded") else "")).classes("text-sm")
                if c["missing"]:                               # v0.22.3: why, and what to do
                    ui.label("Why: " + stm.missing_reason(Path(folder_sel.value), s.r.site, o, c["missing"]) + ".").classes(
                        "text-sm font-semibold text-red-700 break-all").mark("storm_missing_why")
                if len(c["quiet_candidates"]) < 3 and o.quiet_mode == "auto":
                    ui.label("Few quiet-day candidates: prepare the days around the storm (button) for a reliable "
                             "reference.").classes("text-xs text-amber-800")
                go_btn.set_enabled(ok and not st["busy"])
        storm_done(o)
    for w in (dt, before, after, qmode, folder_sel):
        w.on_value_change(refresh)

    def storm_state(o) -> dict:
        from .. import donecheck
        try:
            return donecheck.storm(Path(folder_sel.value), o) if (o and folder_sel.value) else {"verdict": "none"}
        except Exception:                                  # noqa: BLE001
            return {"verdict": "none"}

    def storm_done(o):
        st_done.clear()
        stt = storm_state(o)
        with st_done:
            done_state_card(stt, "show its results below", lambda: show_existing(o), lambda: ask_now(), "storm_done")
        st_use.set_visibility(stt.get("verdict") == "good")
        nwin = (o.days_before + o.days_after + 1) if o else None
        set_est(st_est, *page_estimate(s.r.output_root, "storm", nwin, False))

    def show_existing(o):
        from .. import storm as _s
        p, _ = _s.storm_dir(Path(folder_sel.value), o)
        try:
            summ = {"out_dir": str(p), "storm_date": o.storm_date.isoformat(), "quiet_doys": []}
            show(summ)
        except Exception as e:                             # noqa: BLE001
            ui.notify(f"could not show the earlier results: {e}")

    async def ask_now():
        with st_host:
            await analyse()

    async def ask_storm():
        o = options()
        if not ask_if_done(storm_state(o), "Storm analysis", "show its results", lambda: show_existing(o),
                           analyse, st_host):
            with st_host:
                await analyse()

    def prepare():
        """v0.21.18 (reminder M6): shows the period now and the period it becomes, and changes it only on 'Change'."""
        o = options()
        if o is None:
            ui.notify("Type a date as YYYY-MM-DD")
            return
        d0 = stm.doy_of(o.storm_date)
        pre = stm.MEDIAN_DAYS if o.quiet_mode == "median27" else 15     # days needed before the window
        a, b = max(1, d0 - o.days_before - pre), d0 + o.days_after + 15
        y = o.storm_date.year
        n_y = 366 if date(y, 12, 31).timetuple().tm_yday == 366 else 365
        b = min(b, n_y)
        try:
            dd = s.r.dates()
            now = (f"{s.r.site.upper() or '-'}: {dd[0]} to {dd[-1]} ({len(dd)} days)" if dd else "no days chosen")
        except ValueError as ex:
            now = f"not valid ({ex})"
        new_txt = (f"{s.r.site.upper() or '-'}: {y} DOY {a}-{b} ({b - a + 1} days) = storm window "
                   f"(DOY {max(1, d0 - o.days_before)}-{min(n_y, d0 + o.days_after)}) + {pre} days before, 15 after")
        add = [x for x in (("step P3_03_C5 (E4)" if "P3_03_C5" not in s.r.steps else ""),
                           ("models M4, E4" if not {"M4", "E4"} <= set(s.r.models) else ""),
                           ("figure FE1" if "FE1" not in s.r.figures else "")) if x]

        def apply():
            s.r.years = [y]
            s.r.date_from = s.r.date_to = ""
            s.r.doy_ranges = f"{a}-{b}"
            if "P3_03_C5" not in s.r.steps:
                s.r.steps.append("P3_03_C5")
            s.r.models = list(dict.fromkeys(s.r.models + ["M4", "E4"]))
            s.r.figures = list(dict.fromkeys(s.r.figures + ["FE1"]))
            s.remember()
            dlg.close()
            ui.notify(f"Period set to {y} DOY {a}-{b} (storm window + {pre} days before / 15 after for the quiet "
                      "days and the M4 window), with E4. Go through the panels and press Run; then come back here.",
                      multi_line=True, type="positive", timeout=8000)
            ui.timer(1.0, ui.navigate.reload, once=True)

        with ui.dialog() as dlg, ui.card().classes("w-[620px]").mark("prepare_dialog"):
            ui.label("Change the period of the project?").classes("text-lg font-semibold")
            ui.label("The storm needs its days (and 15 days on each side) in the VTEC product. This CHANGES the "
                     "period chosen in 1 Project; results of the present period are kept in their own folder.").classes(
                "text-sm")
            ui.html(f"<b>Now:</b> {now}<br><b>After:</b> {new_txt}"
                    + (f"<br><b>Also ticked:</b> {', '.join(add)}" if add else "")).classes("text-sm").mark(
                "prepare_summary")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
                ui.button("Change the period", on_click=apply).props("unelevated no-caps").mark("prepare_ok")
        dlg.open()

    async def analyse():
        o = options()
        if o is None or not folder_sel.value:
            return
        if s.busy_layer():
            ui.notify(f"{s.LAYER[s.busy_layer()]} is running - wait until it is complete", type="warning")
            return
        import threading
        s.set_busy("storm")
        st["busy"] = True
        st["cancel"] = threading.Event()
        go_btn.set_enabled(False)
        storm_stop.set_visibility(True)
        slog.clear()                                   # v0.22.13: a new analysis starts with an empty log window
        slines["lines"], slines["seen"] = [], 0
        spin.clear()
        with spin:
            ui.spinner(size="md")
            msg = ui.label("reading the product …").classes("text-sm")
        slines["lines"].append(f"{datetime.now():%H:%M:%S}  storm analysis {s.r.site.upper()} {o.storm_date} started "
                               f"- results {folder_sel.value}")
        lines = slines["lines"]

        @stop_check(st["cancel"])
        def say(m):
            lines.append(f"{datetime.now():%H:%M:%S}  {m}")
            msg.text = str(m)[:120]
        station = (s.station["lat"], s.station["lon"]) if s.station.get("lat") is not None else None
        from .. import sysres
        smp, t_0 = sysres.Sampler().start(), time.time()
        try:
            summ = await run.io_bound(stm.analyse, Path(folder_sel.value), s.r.site, o, None, say, station)
            sysres.record(s.r.output_root, "storm", len(summ.get("window_doys") or [1]), time.time() - t_0,
                          smp.stop(), s.r.site.upper())                       # v0.22.3: estimate
        except StopRequested:
            smp.stop()
            lines.append(f"{datetime.now():%H:%M:%S}  STOPPED by you - the storm analysis was not finished")
            spin.clear()
            with spin:
                ui.label("Storm analysis stopped by you.").classes("text-amber-800")
            st["busy"] = False
            storm_stop.set_visibility(False)
            s.set_busy("")
            refresh()
            return
        except Exception as e:
            lines.append(f"{datetime.now():%H:%M:%S}  STOPPED: {type(e).__name__}: {e}")
            spin.clear()
            with spin:
                ui.label(f"Storm analysis failed: {e} - see the log below and storm_log.txt").classes("text-red-700")
            st["busy"] = False
            storm_stop.set_visibility(False)
            s.set_busy("")
            refresh()
            return
        st["busy"] = False
        storm_stop.set_visibility(False)
        s.set_busy("")
        spin.clear()
        show(summ)
        done_banner(f"Storm analysis {summ.get('storm_date', '')}", True, "figures and tables below on this page",
                    check=summ.get("check"), log=Path(summ["out_dir"]) / "storm_log.txt")
        refresh()

    def show(summ):
        res_box.clear()
        out = Path(summ["out_dir"])
        with res_box:
            with ui.element("div").classes("vs-card"):
                with ui.row().classes("w-full items-center"):
                    ui.label(f"Storm of {summ['storm_date']}").classes("text-xl font-semibold")
                    ui.space()
                    ui.button("Open folder", icon="folder_open", on_click=lambda: _open(out)).props("flat no-caps")
                with ui.grid(columns=4).classes("w-full gap-3"):
                    for v, l in ((f"{summ['dvtec_max']:+.1f}" if "dvtec_max" in summ else "–",
                                  f"max dVTEC (TECU), {summ.get('dvtec_max_time', '')[5:]}"),
                                 (f"{summ['dvtec_min']:+.1f}" if "dvtec_min" in summ else "–",
                                  f"min dVTEC (TECU), {summ.get('dvtec_min_time', '')[5:]}"),
                                 (f"{summ['roti_p90_max']:.2f}" if "roti_p90_max" in summ else "–",
                                  f"max ROTI (TECU/min), {summ.get('roti_max_time', '')[5:]}"),
                                 (", ".join(str(d) for d in summ["quiet_doys"]) or "none", "quiet days (DOY)")):
                        with ui.element("div").classes("vs-stat"):
                            ui.label(v).classes("v" + (" small" if len(v) > 8 else ""))
                            ui.label(l).classes("l")
                mcf = out / "model_comparison.csv"
                if mcf.exists():
                    import pandas as pd
                    M = pd.read_csv(mcf)
                    keep = [c for c in ("model", "max_tecu", "max_time_utc", "mean_minus_e4", "rms_minus_e4",
                                        "corr_with_e4", "mean_minus_gim", "rms_minus_gim") if c in M]
                    ui.label("The models over the storm window (5-min values; E4 = epoch-wise reference)").classes(
                        "font-medium mt-2")
                    ui.html(M[keep].round(2).to_html(index=False, border=0, na_rep="").replace(
                        'class="dataframe"', 'class="vs-plan"')).classes("w-full")
                import html as _h
                ui.html("<pre style='white-space:pre-wrap;font-size:.85rem;background:#f6f8fb;padding:10px;"
                        "border-radius:8px;margin:0'>" + _h.escape((out / "summary.txt").read_text(encoding="utf-8"))
                        + "</pre>").classes("w-full")
            try:
                import pandas as pd
                S = pd.read_csv(out / "storm_5min.csv")
                tr = [{"x": S.time_utc.tolist(), "y": S[c].tolist(), "name": n, "type": "scatter", "mode": "lines",
                       "line": {"width": w, "color": col}, **({"yaxis": "y2"} if ax2 else {})}
                      for c, n, col, w, ax2 in (("e4", "E4 (5-min mean)", "#c62828", 1.2, False),
                                                ("veq_M4", "VEq M4", "#1e5a8a", 1.6, False),
                                                ("veq_M4_p350", "VEq M4 350 km", "#4f8fc0", 1.0, False),
                                                ("veq_M3_mslm", "VEq M3", "#7b4fa0", 1.0, False),
                                                ("veq_M0", "VEq M0", "#9e9e9e", 1.0, False),
                                                ("gim", "CODE GIM", "#2e7d32", 1.0, False),
                                                ("quiet", "quiet reference", "#6b7280", 1.0, False),
                                                ("roti_p90", "ROTI p90", "#c77700", 1.0, True)) if c in S]
                with ui.element("div").classes("vs-card"):
                    ui.label("Interactive: zoom with the mouse, double-click to reset").classes("vs-hint")
                    ui.plotly({"data": tr, "layout": {
                        "height": 420, "margin": {"l": 50, "r": 60, "t": 10, "b": 40}, "legend": {"orientation": "h"},
                        "yaxis": {"title": "VTEC (TECU)"}, "yaxis2": {"title": "ROTI (TECU/min)", "overlaying": "y",
                                                                      "side": "right", "showgrid": False},
                        "xaxis": {"title": "UTC"}}, "config": {"displaylogo": False}}).classes("w-full")
            except Exception:
                pass
            try:                                       # v0.22.20: second panel - VTEC and ROTI (left) with Kp (right)
                import pandas as pd
                from .. import storm as _storm
                S = pd.read_csv(out / "storm_5min.csv")
                kf = out / "kp_3h.csv"
                K = pd.read_csv(kf) if kf.exists() else _storm.kp_window(S.time_utc.iloc[0], S.time_utc.iloc[-1],
                                                                          online=False)
                with ui.element("div").classes("vs-card"):
                    ui.label("Interactive: VTEC and ROTI (left axes) with Kp (right axis, 3-h bars) - zoom with the "
                             "mouse, double-click to reset" + ("" if K is not None and len(K) else
                                                               " · Kp not available for this window")).classes("vs-hint")
                    ui.plotly(_storm.vtec_roti_kp_figure(S, K)).classes("w-full").mark("storm_vrk_panel")
            except Exception:
                pass
            for f in figio.previews(out, "ST"):
                with ui.element("div").classes("vs-card"):
                    ui.image(img_url(f)).classes("w-full cursor-pointer").on("click", lambda f=f: _open(f))
    ev_state = {"key": None}

    async def storms_of_period():
        from .. import kpindex
        try:
            d = s.r.dates()
        except ValueError:
            return
        key = (d[0], d[-1]) if d else None
        if key == ev_state["key"] or not d:
            return
        ev_state["key"] = key
        try:
            res = await run.io_bound(kpindex.period, d, True, (s.r.folders or {}).get("kp_file") or None)
        except Exception:
            res = None
        ev_box.clear()
        with ev_box:
            if not res or not res["storms"]:
                ui.label("Storms of the chosen period: " + ("none with Kp >= 5-" if res else "Kp not available") +
                         " - type a date.").classes("text-sm text-gray-500")
                return
            ui.label("Storms of the chosen period (click one):").classes("text-sm text-gray-600")
            for e in sorted(res["storms"], key=lambda e: -e.kp_max)[:8]:
                ui.chip(f"{e.t_max:%Y-%m-%d} · {e.label} · Kp {e.kp_max:.1f}", icon="bolt",
                        on_click=lambda e=e: (setattr(dt, "value", e.t_max.date().isoformat()), refresh())).props(
                    "outline color=orange-9 dense")
            strongest = max(res["storms"], key=lambda e: e.kp_max)
            try:
                cur_d = date.fromisoformat(dt.value)
            except (TypeError, ValueError):
                cur_d = None
            if cur_d is None or cur_d < d[0] or cur_d > d[-1]:      # a date outside the period: the strongest storm
                dt.value = strongest.t_max.date().isoformat()
                refresh()

    def refresh_all(*_):
        refresh()
        ui.timer(0.05, storms_of_period, once=True)
    wiz["storm_refresh"] = refresh_all

    def storm_set(d):
        dt.value = d.isoformat()
        panels.set_value("storm")
        refresh()
        ui.notify(f"Storm page set to {d} - choose the window and press Analyse", type="positive")
    wiz["storm_set"] = storm_set
    refresh()


# ===================================================================== Pipeline page
def globe_figure(res: dict, zoom: bool = False) -> dict:
    """Orthographic globe centred on the station: station (red star), nearest reference places, and the ring that
    the ionospheric pierce points reach at 10 deg elevation on the 506.7-km MSLM shell (offline map data)."""
    lat, lon = res["lat"], res["lon"]
    near = res.get("nearest", [])
    R, H, el = 6371.0, 506.7, math.radians(10.0)
    psi = math.pi / 2 - el - math.asin(R * math.cos(el) / (R + H))       # Earth central angle of the IPP
    p1, l1 = math.radians(lat), math.radians(lon)
    ring_lat, ring_lon = [], []
    for k in range(0, 361, 4):
        b = math.radians(k)
        p2 = math.asin(math.sin(p1) * math.cos(psi) + math.cos(p1) * math.sin(psi) * math.cos(b))
        l2 = l1 + math.atan2(math.sin(b) * math.sin(psi) * math.cos(p1), math.cos(psi) - math.sin(p1) * math.sin(p2))
        ring_lat.append(math.degrees(p2))
        ring_lon.append(math.degrees(l2))
    known = stations.known()
    others = [k for k in sorted(known) if known[k].get("lat") is not None and k != res.get("site")]
    data = [
        {"type": "scattergeo", "lat": [known[k]["lat"] for k in others], "lon": [known[k]["lon"] for k in others],
         "mode": "markers", "customdata": others, "marker": {"size": 5, "color": "#7b8794", "opacity": 0.75},
         "hoverinfo": "text", "hovertext": [f"{k} - {known[k].get('country', '')} (click to choose)" for k in others]},
        {"type": "scattergeo", "lat": ring_lat, "lon": ring_lon, "mode": "lines", "hoverinfo": "text",
         "text": f"pierce points reach {psi * R:.0f} km (elevation 10 deg, 506.7-km shell)",
         "line": {"color": "#1e5a8a", "width": 1.5, "dash": "dot"}},
        {"type": "scattergeo", "lat": [p["lat"] for p in near], "lon": [p["lon"] for p in near],
         "mode": "markers+text" if zoom else "markers", "text": [p["name"] for p in near],
         "textposition": [("top " if i % 2 == 0 else "bottom ") + ("right" if ((p["lon"] - lon + 540) % 360 - 180) >= 0
                                                                     else "left") for i, p in enumerate(near)],
         "textfont": {"size": 11, "color": "#2b3646"}, "marker": {"size": 6, "color": "#4b5563"},
         "hoverinfo": "text", "hovertext": [f"{p['name']} ({p['country']}): {p['km']:.0f} km" for p in near]},
        {"type": "scattergeo", "lat": [lat], "lon": [lon], "mode": "markers+text", "text": [res.get("site", "")],
         "textposition": "middle left" if near and ((near[0]["lon"] - lon + 540) % 360 - 180) >= 0 else "middle right",
         "textfont": {"size": 15, "color": "#c62828"},
         "marker": {"size": 16, "color": "#c62828", "symbol": "star", "line": {"width": 1, "color": "white"}},
         "hoverinfo": "text", "hovertext": [f"{res.get('site', '')}  {lat:.4f}, {lon:.4f}"]},
    ]
    if not res.get("site"):                   # no position yet: only the station points
        data = data[:1]
    layout = {"geo": {"projection": {"type": "orthographic", "rotation": {"lon": lon, "lat": lat},
                                     "scale": 4.0 if zoom else 1.0},
                      "resolution": 50, "showland": True, "landcolor": "#f1efe6", "showocean": True,
                      "oceancolor": "#cfe1f3", "showlakes": True, "lakecolor": "#cfe1f3", "showcountries": True,
                      "countrycolor": "#8a94a3", "countrywidth": 0.6, "showcoastlines": True,
                      "coastlinecolor": "#4b5563", "coastlinewidth": 0.8, "showframe": False,
                      "bgcolor": "rgba(0,0,0,0)",
                      "lataxis": {"showgrid": True, "dtick": 10, "gridcolor": "#b9c7d8", "gridwidth": 0.5},
                      "lonaxis": {"showgrid": True, "dtick": 30, "gridcolor": "#b9c7d8", "gridwidth": 0.5}},
              "margin": {"l": 0, "r": 0, "t": 0, "b": 0}, "showlegend": False, "height": 400,
              "paper_bgcolor": "rgba(0,0,0,0)"}
    return {"data": data, "layout": layout,
            "config": {"topojsonURL": "/vs-topojson/", "displaylogo": False, "scrollZoom": True,
                       "modeBarButtonsToRemove": ["select2d", "lasso2d", "toImage"]}}


def conflict_dialog(host, title: str, changes: list[str], keep_label: str, keep_hint: str, on_keep, on_replace,
                    name_value: str | None = None):
    """v0.22.14: the same station and days were computed with other settings - ask before mixing or replacing.
    on_keep(name) for 4 (name of the new results folder) or on_keep(None) for 3."""
    with host:
        with ui.dialog() as dlg, ui.card().classes("w-[720px]").mark("conflict_dialog"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("call_split", size="26px").classes("text-amber-700")
                ui.label(title).classes("text-lg font-semibold")
            ui.label("Results for this station and these days already exist, made with other settings:").classes(
                "text-sm")
            ui.html("<ul style='margin:4px 0 4px 18px'>" + "".join(f"<li>{_esc(c)}</li>" for c in changes[:12])
                    + (f"<li>… and {len(changes) - 12} more</li>" if len(changes) > 12 else "") + "</ul>").classes(
                "text-sm")
            ui.label("To avoid mixing the two configurations, keep the earlier results (recommended) or replace "
                     "them.").classes("text-sm text-gray-700")
            nm = None
            if name_value is not None:
                nm = ui.input("Name of the new results folder (added to the folder name)", value=name_value).props(
                    "outlined dense").classes("w-80").mark("conflict_name")
            ui.label(keep_hint).classes("text-xs text-gray-500")

            def keep():
                v = (nm.value or "").strip() if nm is not None else None
                if nm is not None and not v:
                    ui.notify("Give a name for the new results folder", type="warning")
                    return
                dlg.close()
                on_keep(v)

            def replace():
                dlg.close()
                on_replace()
            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
                ui.button("Replace the earlier results", icon="sync", on_click=replace).props(
                    "flat no-caps color=negative").mark("conflict_replace")
                ui.button(keep_label, icon="call_split", on_click=keep).props("unelevated no-caps").mark(
                    "conflict_keep")
        dlg.open()


class StopRequested(BaseException):
    """v0.22.13: raised from a progress callback when the user pressed Stop (storm analysis, extract). A
    BaseException, so the 'never spoil the analysis' handlers inside the analysis do not swallow it."""


def stop_check(ev):
    """A callback wrapper: raise StopRequested at the next message once ev is set."""
    def wrap(fn):
        def inner(*a, **k):
            if ev is not None and ev.is_set():
                raise StopRequested("stopped by you")
            return fn(*a, **k)
        return inner
    return wrap


SYS_ICON = {"G": ("GPS", "#1e5a8a"), "R": ("GLONASS", "#a12622"), "E": ("Galileo", "#1f8a70"), "C": ("BeiDou", "#8a5300")}


def set_systems(s, v: str) -> None:
    """v0.22.13: the satellite systems of the calibration ('G', 'R', 'GR'), chosen with the tick boxes of
    Project 1.1 part 4 (stored in the processing parameters, as before)."""
    from .. import params as prm
    (s.r.step_options.get("P3_01_C2") or {}).pop("systems", None)        # v0.5 kept it as a step option
    p = {**(s.r.params or {}), "systems": v}
    eff = prm.effective(SimpleNamespace(params=p, step_options={}))
    s.r.params = {kk: eff[kk] for kk in p if kk in eff and eff[kk] != prm.DEFAULTS[kk]}


def systems_verdict(code: str, ticked: bool, sv: dict | None, nav: dict, nd: int) -> tuple[str, str]:
    """(colour, text) of one satellite system on the Project page."""
    if code not in "GR":
        return "grey", "processing comes in a later version"
    if not ticked:
        return "grey", "not ticked - not used in the calculation"
    if sv is None:
        return "grey", "checking the files …"
    seen = sv["per_sys"].get(code, {}).get("days", 0)
    if sv["read"] and not seen:
        return "red", "not in the observation files - nothing to compute with this system"
    if nav.get(code, 0) == 0:
        return "red", "no navigation file for it on the chosen days"
    if seen < sv["read"] or nav.get(code, 0) < nd:
        return "amber", "ready on part of the days"
    return "green", "ready to continue"


def _pipeline(s: Studio, chip: ui.label, nav: dict, wiz: dict, show_results) -> None:
    refreshers = []
    busy = {"v": False}
    secs: list[Section] = []

    def changed() -> None:
        s.remember()
        for f in refreshers:
            f()

    valid: dict[str, str] = {}

    def mark(anchor: str, state: str) -> None:            # ok | warn | todo (the wizard paints the navigation)
        valid[anchor] = state

    # ---------------------------------------------------------------- 1
    sec = Section(1, "s1", "Station, data and period",
                  "1) Choose the station: type its code or click it on the globe - its information appears at once. "
                  "2) Choose the data folder: it is searched (with all its sub-folders) for the station's files. "
                  "3) Choose the year and days among those found.")
    sec.disp = "1.1"
    secs.append(sec)
    with sec:
        ui.label("1 · Station").classes("vs-sub")
        with ui.row().classes("w-full items-start no-wrap gap-5"):
            with ui.column().classes("gap-3").style("width: 420px"):
                codes = sorted(stations.known())
                code = ui.input("Station code (4 characters)", value=s.r.site, autocomplete=codes,
                                placeholder="e.g. POTS, WTZR, TEHN").props(
                    "outlined dense maxlength=4 input-class=uppercase").classes("w-64").mark("station_code")
                ui.label(f"{len(stations.igs())} IGS stations are on the globe (grey points; click one to choose it); "
                         "any other station is placed from the RINEX header of its data.").classes("text-xs text-gray-500")
                info = ui.column().classes("w-full gap-1")
                st_note = ui.label().classes("text-xs text-gray-500")
                prof_lbl = ui.label().classes("vs-hint")
            with ui.column().classes("flex-grow gap-1"):
                globe = ui.plotly({"data": [], "layout": {"height": 420}}).classes("w-full")
                with ui.row().classes("gap-1 items-center"):
                    gz = ui.toggle({False: "Whole globe", True: "Zoom on station"}, value=False,
                                   on_change=lambda e: s.station.get("lat") is not None and globe.update_figure(
                                       globe_figure(s.station, bool(e.value)))).props("dense no-caps unelevated")
                    ui.label("drag to turn · scroll to zoom · click a grey point · dotted ring = reach of the pierce "
                             "points").classes("text-xs text-gray-500 ml-2")
        look = {"busy": False, "last": None}

        async def find_station(site=None, force=False):
            site = (site or code.value or "").strip().upper()[:4]
            if len(site) != 4 or look["busy"] or (site == look["last"] and not force):
                return
            look.update(busy=True, last=site)
            if code.value != site:
                code.value = site
            info.clear()
            with info:
                ui.spinner(size="md")
            obs = None
            sc = s.scan if s.scan is not None and s.scan.site == site else None
            if sc is not None and sc.group("obs"):
                obs = sc.group("obs").hits[0].path
            try:
                res = await run.io_bound(stationinfo.lookup, site, s.r, True, obs)
            finally:
                look["busy"] = False
            show_station(res)
            if s.r.site != site:
                old_site = s.r.site
                s.r.site = site
                s.scan = None
                gone = drop_other_station_folder(s.r, site)
                if gone:
                    ui.notify(f"The observation folder chosen for {old_site or 'the previous station'} ({gone}) has "
                              f"no {site} files: it is no longer used - the search below looks for {site} files.",
                              type="warning", multi_line=True, timeout=12000)
                changed()
                if s.r.data_root:
                    await do_scan()

        def on_code(e):
            v = (e.value or "").strip().upper()
            if len(v) == 4:
                ui.timer(0.4, lambda v=v: find_station(v), once=True)
        code.on_value_change(on_code)

        def on_click(e):
            try:
                p = e.args["points"][0]
                cd = p.get("customdata")
                cd = cd[0] if isinstance(cd, list) else cd
            except (KeyError, IndexError, TypeError):
                return
            if isinstance(cd, str) and len(cd) == 4:
                code.value = cd
        globe.on("plotly_click", on_click)

        def show_station(res):
            info.clear()
            s.station = res
            rows = [("Station", res.get("site", "") + (f"  ({res['igs']})" if res.get("igs") else "") +
                     (f"  marker {res['marker']}" if res.get("marker") and res.get("marker") != res.get("site") else "")),
                    ("Place", res.get("place", "")), ("Region", res.get("region", "")),
                    ("Country", res.get("country", ""))]
            if "lat" in res:
                rows += [("Latitude", f"{res['lat']:.4f}°  ({abs(res['lat']):.2f}° {'S' if res['lat'] < 0 else 'N'})"),
                         ("Longitude", f"{res['lon']:.4f}°  ({abs(res['lon']):.2f}° {'W' if res['lon'] < 0 else 'E'})"),
                         ("Height", f"{res['height']:.1f} m (ellipsoid)" if res.get("height") is not None else ""),
                         ("Geomagnetic lat.", f"{res['gmlat']:.1f}° (dipole)" if "gmlat" in res else ""),
                         ("Magnetic noon", f"about {res['noon_ut']:.1f} UT" if "noon_ut" in res else ""),
                         ("Local solar time", res.get("lst", ""))]
            rows += [("Receiver", res.get("receiver", "")), ("Antenna", res.get("antenna", "")),
                     ("Systems", res.get("systems", "")),
                     ("Position from", res.get("source", "")), ("Names from", res.get("names_from", ""))]
            with info:
                with ui.element("div").classes("vs-step w-full"):
                    ui.html("<table class='vs-info'>" + "".join(
                        f"<tr><td class='k'>{k}</td><td class='{'font-semibold' if k in ('Station', 'Place') else ''}'>"
                        f"{v}</td></tr>" for k, v in rows if v not in (None, "")) + "</table>")
                if res.get("nearest"):
                    ui.label("Nearest reference places: " + "; ".join(
                        f"{p['name']} {p['km']:.0f} km" for p in res["nearest"])).classes("text-xs text-gray-500")
            st_note.text = res.get("note", "")
            if "lat" in res:
                globe.update_figure(globe_figure(res, bool(gz.value)))
            else:
                globe.update_figure(globe_figure({"lat": -60.0, "lon": 0.0, "site": ""}, False))

        if len((s.r.site or "").strip()) == 4:
            ui.timer(0.3, lambda: find_station(force=True), once=True)
        else:                                                  # new project: the whole globe, no station marked
            globe.update_figure(globe_figure({"lat": 20.0, "lon": 10.0, "site": ""}, False))

        # ---- 2 · data folder and what it contains
        ui.label("2 · Data folder").classes("vs-sub mt-2")
        with ui.row().classes("w-full items-center no-wrap"):
            dr = ui.input("Data folder (searched with all its sub-folders - nothing outside it)", value=s.r.data_root,
                          placeholder="e.g. D:\\...\\GNSS_data\\STATION_2024").props("outlined dense").classes(
                "flex-grow").mark("data_root")
            ui.button(icon="folder_open", on_click=lambda: browse(dr)).props("flat round").tooltip("Choose folder")
            ui.button("Search", icon="manage_search", on_click=lambda: do_scan()).props("unelevated no-caps")
        scan_box = ui.column().classes("w-full gap-2")

        def on_root(e):
            v = (e.value or "").strip().strip('"')
            if v != s.r.data_root:
                s.r.data_root = v
                s.scan = None
                changed()
                if Path(v).is_dir():
                    ui.timer(0.6, do_scan, once=True)
        dr.on_value_change(on_root)

        async def do_scan():
            root = (s.r.data_root or "").strip()
            scan_box.clear()
            if not root:
                return
            if not Path(root).is_dir():
                with scan_box:
                    ui.label(f"Folder not found: {root}").classes("text-red-700 text-sm")
                return
            with scan_box:
                with ui.row().classes("items-center gap-2"):
                    ui.spinner(size="sm")
                    ui.label(f"Searching {root} for the files of {s.r.site} …").classes("text-sm")
            sc = await run.io_bound(datascan.scan, root, s.r.site)
            s.scan = sc
            # the folders where the files are, so the data check and the processing find them
            prof = load_profile(s.r.site)
            set_now = []
            for item, fol in sc.folder_choices().items():
                spec = prof.get("data_items", {}).get(item)
                if spec is None:
                    continue
                default = spec["folder"].replace("{data_root}", root)
                if os.path.normcase(os.path.normpath(fol)) != os.path.normcase(os.path.normpath(default)):
                    if s.r.folders.get(item) != fol:
                        s.r.folders[item] = fol
                        set_now.append(item)
                elif item in s.r.folders:
                    s.r.folders.pop(item)
            show_scan(sc, set_now)
            if sc.years() and not set(s.r.years) & set(sc.years()):
                s.r.years = sc.years()[-1:]
                yr_sel.value = s.r.years
            changed()
            if sc.group("obs") and (not s.station.get("source") or s.station.get("source") != "RINEX header"):
                await find_station(s.r.site, force=True)

        def show_scan(sc, set_now):
            scan_box.clear()
            with scan_box:
                obs = sc.group("obs")
                head = (f"{sc.n_files} files searched in {sc.seconds:.1f} s" + (" (stopped at the limit)" if sc.truncated
                                                                                  else "") + f" · {sc.root}")
                ui.label(head).classes("text-xs text-gray-500")
                if not obs:
                    others = sc.stations_found()
                    ui.label(f"No observation file of {sc.site} in this folder." +
                             (f" Stations found: {', '.join(others[:12])} - click one to choose it." if others else "")
                             ).classes("text-sm text-amber-800")
                    if others:
                        with ui.row().classes("gap-1"):
                            for o in others[:12]:
                                ui.button(o, on_click=lambda o=o: setattr(code, "value", o)).props("flat dense no-caps")
                rows = ""
                for cat, g in sc.groups.items():
                    if cat == "obs_other":
                        continue
                    use = datascan.USED.get(cat, "")
                    col = "#1f8a70" if use.startswith("used") else "#6b7280"
                    unit = "months" if g.monthly else "days"
                    fol = g.folders()
                    try:
                        fol_txt = "<br>".join(f"{_esc(os.path.relpath(f, sc.root))} ({n})" for f, n in fol[:3])
                    except ValueError:
                        fol_txt = "<br>".join(f"{_esc(f)} ({n})" for f, n in fol[:3])
                    fol_txt += (f"<br>… {len(fol) - 3} more folders" if len(fol) > 3 else "")
                    extra = f"<br><span class='vs-hint'>{_esc(g.centres())}</span>" if g.centres() else ""
                    if cat.startswith("nav") and g.stations():
                        extra = f"<br><span class='vs-hint'>{_esc(g.stations())}</span>"
                    cp = g.copies()
                    nfiles = (f"<b>{len(g.hits)}</b>" + (f"<br><span class='vs-hint' style='font-size:11px'>{cp} "
                              f"copies / {'month' if g.monthly else 'day'}</span>" if cp > 1 else ""))
                    extra += f"<br><span style='font-size:11px;color:#6b7280'>e.g. {_esc(g.example())}</span>"
                    rows += (f"<tr><td><b>{_esc(g.label)}</b>{extra}<br><span style='color:{col};font-size:11px'>"
                             f"{_esc(use)}</span></td><td style='text-align:right'>{nfiles}</td>"
                             f"<td>{_esc(g.span())}<br><span class='vs-hint'>{g.n_units()} {unit}"
                             f"{f', {g.gaps()} missing in between' if g.gaps() else ', no gap'}</span></td>"
                             f"<td style='font-size:11px'>{_esc(g.coverage())}</td><td style='font-size:11px'>"
                             f"{_esc(g.formats())}</td><td style='font-size:11px'>{fol_txt}</td></tr>")
                if rows:
                    ui.html("<table class='vs-plan w-full'><tr><th>Data</th><th>files</th><th>from - to</th>"
                            "<th>coverage</th><th>formats</th><th>folders (files)</th></tr>" + rows + "</table>"
                            ).classes("w-full")
                if sc.group("obs_other"):
                    ui.label("Other stations in the folder (not used): " + sc.group("obs_other").stations()
                             ).classes("text-xs text-gray-500")
                if sc.n_unknown:
                    ui.label(f"{sc.n_unknown} other files are not GNSS data files (ignored).").classes("text-xs text-gray-500")
                if set_now:
                    ui.label("Folders set automatically for: " + ", ".join(set_now) + " (see Project 1.2, Advanced)."
                             ).classes("text-xs text-positive")
            ref_avail()

        # ---- 3 · year and days
        ui.label("3 · Year and days").classes("vs-sub mt-2")
        avail = ui.label().classes("text-sm")
        with ui.row().classes("items-center gap-2"):
            yr_sel = ui.select(list(range(1995, date.today().year + 1)), label="Years", multiple=True, value=s.r.years,
                               on_change=lambda e: (setattr(s.r, "years", sorted(e.value or [])), changed(),
                                                    ref_avail())).props("outlined dense use-chips").classes("w-72")
            use_all = ui.button("Use all days found", icon="done_all", on_click=lambda: use_found()).props(
                "flat no-caps").mark("use_found")

        req_box = ui.column().classes("w-full gap-1")

        def ref_req():
            req_box.clear()
            sc = s.scan
            if sc is None:
                return
            try:
                dates = s.r.dates()
            except ValueError:
                dates = []
            from .. import params as prm
            rows, colour, verdict = datascan.requirements(sc, dates, prm.effective(s.r)["systems"])
            bg = {"green": "#e6f4ea", "amber": "#fff4e0", "red": "#fdecea", "grey": "#f1f3f5"}[colour]
            fg = {"green": "#1e6b34", "amber": "#8a5300", "red": "#a12622", "grey": "#4b5563"}[colour]
            stc = {"ok": "#1e6b34", "partial": "#8a5300", "missing": "#a12622", "not readable": "#a12622"}
            lev = {"mandatory": "#a12622", "mandatory for GLONASS": "#a12622", "recommended": "#8a5300"}
            with req_box:
                ui.label("4 · What VTEC needs, and what your folder has for the chosen days").classes("vs-sub mt-2")
                systems_block(sc, dates)
                body = "".join(
                    f"<tr><td><b>{_esc(n.item)}</b></td><td style='color:{lev.get(n.level, '#4b5563')}'>{_esc(n.level)}"
                    f"</td><td style='color:{stc.get(n.status, '#4b5563') if n.level != 'optional' and not n.level.startswith('not needed') else '#4b5563'};"
                    f"font-weight:600'>{_esc(n.status)}"
                    + (f" ({n.found}/{n.total})" if n.total else "") + f"</td><td style='font-size:12px'>{_esc(n.why)}"
                    + (f"<br><span style='color:#a12622'>{_esc(n.note)}</span>" if n.note else "") + "</td></tr>"
                    for n in rows)
                ui.html("<table class='vs-plan w-full'><tr><th>Data</th><th>needed</th><th>chosen days</th>"
                        "<th>used for</th></tr>" + body + "</table>").classes("w-full")
                ui.html(f"<div style='background:{bg};color:{fg};padding:8px 12px;border-radius:6px;font-weight:600'>"
                        f"{_esc(verdict)}</div>").classes("w-full").mark("data_verdict")

        # v0.22.13: satellite systems - tick boxes, a count of what the observation files hold, locked during a run
        sys_st = {"key": None, "res": None, "busy": False, "boxes": [], "lock": None}

        async def survey(sc, dates, key, n):
            from .. import syscount
            sys_st["busy"] = True
            try:
                res = await run.io_bound(syscount.survey, sc, dates, n)
            except Exception as e:                         # noqa: BLE001
                res = {"sampled": 0, "with_obs": 0, "read": 0, "errors": [str(e)], "per_sys": {}}
            sys_st["busy"] = False
            if sys_st["key"] == key:
                sys_st["res"] = res
                ref_req()

        def systems_block(sc, dates):
            from .. import params as prm, syscount
            from nicegui import background_tasks
            cur = prm.effective(s.r)["systems"]
            key = (id(sc), tuple(dates))
            if key != sys_st["key"]:
                sys_st.update(key=key, res=None)
                if dates:
                    background_tasks.create(survey(sc, dates, key, 12))
            sv = sys_st["res"]
            nav = syscount.nav_days(sc, dates)
            nd = len(set(dates))
            busy = bool(s.busy_layer())

            def tick(code, on):
                if s.busy_layer():
                    ui.notify(f"{s.LAYER.get(s.busy_layer())} is running - the satellite systems can be changed when "
                              "it has finished or is stopped.", type="warning", multi_line=True)
                    ref_req()
                    return
                now = set(prm.effective(s.r)["systems"])
                now = (now | {code}) if on else (now - {code})
                v = "".join(c for c in "GR" if c in now)
                if not v:
                    ui.notify("Keep at least one satellite system ticked.", type="warning")
                    ref_req()
                    return
                set_systems(s, v)
                changed()
            sys_st["boxes"] = []
            with ui.element("div").classes("vs-step w-full").mark("sys_block"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("satellite_alt", size="22px").classes("text-primary")
                    ui.label("Satellite systems used in the calculation").classes("font-semibold")
                    if sys_st["busy"] or (dates and sv is None):
                        ui.spinner(size="sm")
                        ui.label("reading the observation files …").classes("text-xs text-gray-500")
                with ui.row().classes("w-full gap-3 mt-1 items-stretch"):
                    for code in "GREC":
                        name, col = SYS_ICON[code]
                        ticked = code in cur
                        colour, verdict_ = systems_verdict(code, ticked, sv, nav, nd)
                        fg = {"green": "#1e6b34", "amber": "#8a5300", "red": "#a12622", "grey": "#6b7280"}[colour]
                        active = code in "GR"
                        with ui.element("div").classes("vs-syscard").style(
                                f"border-color:{col if ticked else '#d1d5db'};opacity:{1 if active else .55}"):
                            with ui.row().classes("items-center gap-2 no-wrap"):
                                ui.icon("satellite_alt", size="26px").style(f"color:{col}")
                                cb = ui.checkbox(name, value=ticked, on_change=lambda e, c=code: tick(c, e.value)
                                                 ).mark(f"sys_{code}")
                                cb.set_enabled(active and not busy)
                                if active:
                                    sys_st["boxes"].append(cb)
                            if sv is not None and sv["read"]:
                                ps = sv["per_sys"].get(code)
                                ui.label((f"observed on {ps['days']} of {sv['read']} checked days · "
                                          f"{ps['min']}-{ps['max']} satellites (median {ps['med']})") if ps else
                                         f"not observed (0 of {sv['read']} checked days)").classes("text-xs")
                            if active:
                                ui.label(f"navigation files: {nav.get(code, 0)} of {nd} chosen days").classes("text-xs")
                            ui.label(verdict_).classes("text-xs font-semibold").style(f"color:{fg}")
                if sv is not None:
                    more = (f"Checked {sv['read']} of the {sv['with_obs']} chosen days with an observation file"
                            + (" (spread over the period)" if sv["sampled"] < sv["with_obs"] else "") + ".")
                    with ui.row().classes("items-center gap-2"):
                        ui.label(more).classes("text-xs text-gray-500")
                        if sv["sampled"] < sv["with_obs"]:
                            def all_days(sc=sc, dates=dates, key=key):
                                sys_st["res"] = None
                                background_tasks.create(survey(sc, dates, key, len(dates)))
                                ref_req()
                            ui.button("Check every chosen day", icon="fact_check", on_click=all_days).props(
                                "flat dense no-caps").mark("sys_all_days")
                    for e_ in sv["errors"][:3]:
                        ui.label("not readable: " + e_).classes("text-xs text-red-700")
                ui.label("Only the ticked systems are used, in every step (M0, M3, M4, E4, receiver DCB, figures). "
                         "GPS + GLONASS together is the full calculation; one system alone gives a product from that "
                         "system only. Changing the ticks after products exist makes 4 · VTEC products compute again "
                         "(shown in 4.7 before you run). The ticks are locked while a run is going on. Galileo and "
                         "BeiDou are counted but not processed yet.").classes("text-xs text-gray-500")
                lk = ui.label("Locked: a run is going on - stop it or wait until it has finished to change the "
                              "systems.").classes("text-xs text-amber-800 font-medium").mark("sys_locked")
                lk.set_visibility(busy)
                sys_st["lock"] = lk

        def sys_lock_tick():
            busy = bool(s.busy_layer())
            for cb in sys_st["boxes"]:
                cb.set_enabled(not busy)
            if sys_st["lock"] is not None:
                sys_st["lock"].set_visibility(busy)
        ui.timer(1.0, sys_lock_tick)

        def use_found():
            sc = s.scan
            if sc is None or not sc.years():
                return
            ys = [y for y in s.r.years if y in sc.years()] or sc.years()[-1:]
            s.r.years = ys
            yr_sel.value = ys
            mode.value = "doy"
            doy_in.value = datascan._ranges(sc.obs_doys(ys[0]))
            s.r.doy_ranges = doy_in.value
            changed()

        def ref_avail():
            sc = s.scan
            use_all.set_visibility(bool(sc and sc.years()))
            if sc is None:
                avail.text = "Choose the data folder to see which days have data."
                ref_req()
                return
            if not sc.years():
                avail.text = f"No observation file of {sc.site} found - the days cannot be checked."
                ref_req()
                return
            parts = [f"{y}: DOY {datascan._ranges(sc.obs_doys(y), 3)} ({len(sc.obs_doys(y))} days)" for y in sc.years()]
            txt = f"Observation files of {sc.site} found for " + "; ".join(parts)
            try:
                chosen = [d for d in s.r.dates()]
                have = {(d.year, d.timetuple().tm_yday) for y in sc.years() for d in
                        [date(y, 1, 1) + timedelta(days=k - 1) for k in sc.obs_doys(y)]}
                miss = [d for d in chosen if (d.year, d.timetuple().tm_yday) not in have]
                if chosen:
                    txt += f".  Chosen: {len(chosen)} days" + (f", {len(miss)} without observation file "
                                                               f"(e.g. {miss[0]:%Y} DOY {miss[0].timetuple().tm_yday:03d})"
                                                               if miss else ", all with data")
            except ValueError:
                pass
            avail.text = txt
            ref_req()
        mode = ui.toggle({"cal": "Months and days", "doy": "Day-of-year ranges", "dates": "From - to (any dates)"},
                         value="dates" if (s.r.date_from and s.r.date_to) else ("doy" if s.r.doy_ranges else "cal")
                         ).props("no-caps rounded unelevated toggle-color=primary")
        with ui.column().classes("w-full gap-3").bind_visibility_from(mode, "value", value="cal"):
            with ui.row().classes("gap-1"):
                mbtn = {}
                for i, m in enumerate(MONTHS, 1):
                    mbtn[i] = ui.button(m, on_click=lambda i=i: toggle_month(i)).props("no-caps unelevated dense").classes("w-14")
                ui.button("All", on_click=lambda: (setattr(s.r, "months", list(range(1, 13))), changed())
                          ).props("flat dense no-caps").classes("ml-2")
                ui.button("None", on_click=lambda: (setattr(s.r, "months", []), changed())).props("flat dense no-caps")
            ui.input("Days of the month", value=s.r.days, placeholder="all   or   1-10, 15",
                     on_change=lambda e: (setattr(s.r, "days", e.value), changed())).props("outlined dense").classes("w-72")
        with ui.column().classes("w-full").bind_visibility_from(mode, "value", value="doy"):
            doy_in = ui.input("Day-of-year ranges", value=s.r.doy_ranges, placeholder="e.g. 60-90, 132, 280-290",
                              on_change=lambda e: (setattr(s.r, "doy_ranges", e.value), changed())
                              ).props("outlined dense").classes("w-96")
        with ui.row().classes("w-full items-center gap-3").bind_visibility_from(mode, "value", value="dates"):
            def set_dates(*_):
                s.r.date_from, s.r.date_to = (d_from.value or "").strip(), (d_to.value or "").strip()
                try:
                    ys = sorted({d.year for d in s.r.dates()}) if s.r.date_from and s.r.date_to else []
                except ValueError:
                    ys = []
                if ys:
                    s.r.years = ys
                changed()
            d_from = ui.input("From (YYYY-MM-DD)", value=s.r.date_from, on_change=set_dates).props(
                "outlined dense").classes("w-48").mark("date_from")
            d_to = ui.input("To (YYYY-MM-DD)", value=s.r.date_to, on_change=set_dates).props(
                "outlined dense").classes("w-48").mark("date_to")
            ui.label("May cross a year end (e.g. 2024-12-20 to 2025-01-10): the run then makes one results folder "
                     "per year.").classes("text-xs text-gray-500")

        def set_mode(e):
            if e.value != "dates":
                s.r.date_from = s.r.date_to = ""
            else:
                set_dates()
            s.r.doy_ranges = doy_in.value if e.value == "doy" else ""
            changed()
        mode.on_value_change(set_mode)

        # ---- geomagnetic storms of the chosen period (Kp, GFZ; NOAA G-scale)
        kp_card = ui.element("div").classes("vs-step w-full")
        kp_state = {"key": None, "busy": False}

        def kp_hint():
            kp_state["key"] = None
            kp_card.clear()
            with kp_card:
                with ui.row().classes("items-center gap-2"):
                    ui.icon("bolt", size="22px").classes("text-gray-400")
                    ui.label("Geomagnetic storms").classes("font-semibold text-gray-600")
                ui.label("Choose the year (and the days): the Kp index of the period and its storms, with their "
                         "NOAA category G1-G5, appear here.").classes("text-sm text-gray-500").mark("kp_hint")

        async def ref_storms(force=False):
            from .. import kpindex
            try:
                d = s.r.dates()
            except ValueError:
                return
            if not d:
                kp_hint()
                return
            key = (tuple(d[:1] + d[-1:]), len(d), (s.r.folders or {}).get("kp_file", ""))
            if (key == kp_state["key"] and not force) or kp_state["busy"]:
                return
            kp_state.update(key=key, busy=True)
            kp_card.clear()
            with kp_card:
                with ui.row().classes("items-center gap-2"):
                    ui.icon("bolt", size="22px").classes("text-amber-600")
                    ui.label("Geomagnetic storms in the chosen period").classes("font-semibold")
                    ui.spinner(size="sm")
            try:
                res = await run.io_bound(kpindex.period, d, True, (s.r.folders or {}).get("kp_file") or None)
                err = ""
            except Exception as e:
                res, err = None, str(e)
            kp_state["busy"] = False
            kp_card.clear()
            with kp_card:
                with ui.row().classes("w-full items-center gap-2"):
                    ui.icon("bolt", size="22px").classes("text-amber-600")
                    ui.label("Geomagnetic storms in the chosen period").classes("font-semibold")
                    ui.space()
                    ui.button(icon="refresh", on_click=lambda: ref_storms(True)).props("flat round dense").tooltip(
                        "Fetch again")
                if res is None:
                    from .. import net as _net
                    _net.take()
                    if _net.is_cert_error(err):                 # v0.22.2 (N1): internet works, certificate not
                        ui.label("CERTIFICATE PROBLEM").classes("text-sm font-bold text-negative").mark("kp_cert")
                        ui.label(_net.CERT_FIX[0].upper() + _net.CERT_FIX[1:] + ".").classes(
                            "text-sm text-amber-800 break-all")
                    else:
                        ui.label("INTERNET INTERRUPTED? ").classes("text-sm font-bold text-negative")
                    ui.label(f"Kp could not be read ({err[:120]}). Online the program reads Kp from GFZ Potsdam "
                             "(kp.gfz.de) and keeps a copy; offline, give a Kp file downloaded from kp.gfz.de:"
                             ).classes("text-sm text-amber-800")
                    ui.input("Kp file (Kp_ap_since_1932.txt or a JSON of the GFZ web service)",
                             value=(s.r.folders or {}).get("kp_file", ""),
                             on_change=lambda e: (s.r.folders.__setitem__("kp_file", e.value.strip().strip('"')),
                                                  s.remember())).props("outlined dense").classes("w-full")
                    return
                ev = res["storms"]
                from collections import Counter
                cnt = Counter(e.g for e in ev)
                ui.html(f"<b>{len(ev)} storm{'s' if len(ev) != 1 else ''}</b> (Kp &ge; 5-, NOAA G-scale)" +
                        (": " + ", ".join(f"{cnt[g]} &times; G{g}" for g in sorted(cnt)) if ev else "") +
                        f"<span class='vs-hint'> &nbsp;·&nbsp; {res['source']}" +
                        (f"; {res['preliminary']} values still preliminary" if res.get("preliminary") else "") +
                        "</span>").classes("text-sm")
                kp = res["kp"]
                if kp:
                    col = {0: "#9ca3af", 1: "#f2c94c", 2: "#f2994a", 3: "#eb5757", 4: "#b02a2a", 5: "#6b0f0f"}
                    gl = [kpindex.g_level(k) for _, k, _ in kp]
                    ui.plotly({"data": [{"type": "bar", "x": [t.isoformat() for t, _, _ in kp], "y": [k for _, k, _ in kp],
                                         "marker": {"color": [col[g] for g in gl]}, "hovertemplate": "%{x}<br>Kp %{y:.2f}<extra></extra>"}],
                               "layout": {"height": 170, "margin": {"l": 40, "r": 10, "t": 6, "b": 30}, "bargap": 0,
                                          "yaxis": {"title": "Kp", "range": [0, 9], "dtick": 3},
                                          "shapes": [{"type": "line", "xref": "paper", "x0": 0, "x1": 1, "y0": 4.667,
                                                      "y1": 4.667, "line": {"dash": "dot", "color": "#c62828", "width": 1}}]},
                               "config": {"displaylogo": False}}).classes("w-full")
                if ev:
                    rows = "".join(
                        f"<tr><td>{i}</td><td>{e.start:%Y-%m-%d %H:%M}</td><td>{e.end:%Y-%m-%d %H:%M}</td>"
                        f"<td>{(e.end - e.start).total_seconds() / 3600:.0f} h</td><td><b>{kpindex.kp_text(e.kp_max)}</b> "
                        f"at {e.t_max:%d %b %H} UT</td><td><span class='vs-act' style='background:{col[e.g]}'>"
                        f"{e.label}</span></td><td>{', '.join(map(str, e.doys()))}</td></tr>"
                        for i, e in enumerate(ev, 1))
                    ui.html("<table class='vs-plan w-full'><tr><th>#</th><th>start (UTC)</th><th>end</th><th>length</th>"
                            f"<th>largest Kp</th><th>NOAA scale</th><th>DOY</th></tr>{rows}</table>").classes("w-full")
                    with ui.row().classes("gap-1 items-center"):
                        ui.label("Analyse on the Storm page:").classes("text-xs text-gray-500")
                        for i, e in enumerate(ev, 1):
                            ui.button(f"#{i} {e.t_max:%d %b}", on_click=lambda e=e: wiz.get("storm_set", lambda *_: None)(
                                e.t_max.date())).props("flat dense no-caps")
                ui.label("Storm = consecutive 3-h Kp >= 5- (G1 or more), merged across gaps of up to 6 h. NOAA scale: "
                         "G1 Kp 5, G2 Kp 6, G3 Kp 7, G4 Kp 8 to 9-, G5 Kp 9.").classes("text-xs text-gray-500")
        refreshers.append(lambda: ui.timer(0.8, ref_storms, once=True))
        if s.n_days():
            ui.timer(0.5, ref_storms, once=True)              # at once: the storms of the chosen days
        else:
            kp_hint()                                         # no day chosen yet: only the hint

        def toggle_month(i):
            s.r.months = sorted(set(s.r.months) ^ {i})
            changed()

        def ref1():
            try:
                p = load_profile(s.r.site) if s.r.site else {}
                prof_lbl.text = ("" if not s.r.site else
                                 f"Profile {s.r.site}: {p.get('description', '')}" if not p.get("generic") else
                                 f"{s.r.site}: processed with the general rules (RINEX 2 and 3, any folder layout). The "
                                 "slip-detector noise model is measured on this station (Station check, L2.5); the "
                                 "other processing choices are the built-in defaults (Processing parameters).")
            except Exception as e:
                prof_lbl.text = f"profile error: {e}"
            for i, b in mbtn.items():
                on = i in s.r.months
                b.props(f"color={'primary' if on else 'grey-3'} text-color={'white' if on else 'grey-8'}")
            try:
                d = s.r.dates()
                sec.status.text = f"{len(d)} day{'s' if len(d) != 1 else ''} selected" + (f"  ·  {d[0]} → {d[-1]}" if d else "")
                mark("s1", "ok" if d else "warn")
            except ValueError:
                sec.status.text = "Day list not understood – use numbers and ranges like 1-10, 15"
                mark("s1", "warn")
        refreshers.append(ref1)
        refreshers.append(ref_avail)
        req_box.move(sec.body)                                       # last item of panel 1
        if s.r.data_root and Path(s.r.data_root).is_dir():
            ui.timer(0.9, do_scan, once=True)

    # ---------------------------------------------------------------- 2
    sec2 = Section(2, "s2", "Folders", "Where the results will be written (the data folder is chosen in 1.1 above).")
    sec2.disp = "1.2"
    secs.append(sec2)
    with sec2:
        dr2 = ui.label().classes("text-sm")
        with ui.row().classes("w-full items-center no-wrap"):
            orr = ui.input("Results folder", value=s.r.output_root, placeholder="any folder, e.g. D:\\...\\VTEC_Studio_results",
                           on_change=lambda e: (setattr(s.r, "output_root", e.value.strip().strip('"')), changed())
                           ).props("outlined dense").classes("flex-grow")
            ui.button(icon="folder_open", on_click=lambda: browse(orr)).props("flat round").tooltip("Choose folder")
        with ui.expansion("Advanced: a different folder for one data item (filled in by the data search)",
                          icon="tune").classes("w-full text-sm"):
            adv = {}
            for k, spec in load_profile(s.r.site).get("data_items", {}).items():
                adv[k] = ui.input(spec["label"], value=s.r.folders.get(k, ""), placeholder=spec["folder"],
                         on_change=lambda e, k=k: (s.r.folders.__setitem__(k, e.value.strip().strip('"'))
                                                   if e.value.strip() else s.r.folders.pop(k, None), changed())
                         ).props("outlined dense").classes("w-full")

        def ref2():
            dr2.text = f"Data folder: {s.r.data_root or '(choose it in 1.1 above)'}"
            for k, w in adv.items():
                if (w.value or "") != s.r.folders.get(k, ""):
                    w.value = s.r.folders.get(k, "")
            ok = bool(s.r.output_root)
            sec2.status.text = "results folder set" if ok else "choose the results folder"
            mark("s2", "ok" if ok else "warn")
        refreshers.append(ref2)

    def _n_days():
        try:
            return len(s.r.dates())
        except (ValueError, AttributeError):
            return 0

    def short_notice(box, mark_):
        """v0.22.24: what a short period cannot give (4.1 and 4.7); empty for 31 days or more."""
        from .. import shortperiod as _sp
        box.clear()
        lines = _sp.notice_lines(_n_days())
        box.set_visibility(bool(lines))
        if lines:
            with box:
                with ui.row().classes("items-center gap-2"):
                    ui.icon("info", size="20px").classes("text-amber-800")
                    ui.label(lines[0]).classes("font-medium text-amber-900 text-sm")
                for ln in lines[1:]:
                    ui.label(ln.strip()).classes("text-xs text-amber-900")
                cur = str((s.r.step_options.get("P3_01_C2") or {}).get("ref_days_around", "0") or "0")

                def set_ref(v):
                    s.r.step_options.setdefault("P3_01_C2", {})["ref_days_around"] = v
                    s.remember()
                    for f_ in refreshers:
                        try:
                            f_()
                        except Exception:                    # noqa: BLE001 - a refresh never stops the page
                            pass
                with ui.row().classes("items-center gap-2 mt-1"):
                    ui.label("Reference days for M4 (processed, no product):").classes("text-xs text-amber-900")
                    tg = ui.toggle({"0": "off", "15": "+-15 days", "30": "+-30 days"}, value=cur,
                                   on_change=lambda e: set_ref(e.value)).props("dense no-caps size=sm")
                    tg.mark(f"{mark_}_ref")

    # ---------------------------------------------------------------- 3
    sec3 = Section(3, "s3", "Analyses", "What is always computed (lock), then choose by goal. The detailed list "
                                        "below holds every analysis and its options.")
    sec3.disp = "4.1"
    secs.append(sec3)
    with sec3:
        sp_box3 = ui.column().classes("w-full gap-0 rounded-lg px-4 py-2 bg-amber-50").mark("short_notice_41")
        refreshers.append(lambda: short_notice(sp_box3, "short_notice_41"))
        short_notice(sp_box3, "short_notice_41")
        with ui.row().classes("w-full items-center gap-3"):
            flt = ui.input(placeholder="Search analyses ...").props("outlined dense clearable").classes("w-72")
            shown = {x.kind for x in s.cat.steps.values() if not x.moved}
            for k, (lab, col) in KIND.items():
                if k in shown:
                    tag(lab, col)
        from . import guide
        with ui.element("div").classes("vs-mand w-full"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("lock", size="18px").classes("text-gray-500")
                ui.label("Always computed (mandatory)").classes("font-semibold")
            for st in [x for x in s.cat.ordered() if x.required]:
                with ui.row().classes("w-full items-start no-wrap gap-3 py-1"):
                    ui.icon("lock", size="16px").classes("text-gray-400 mt-1")
                    ui.label(st.id).classes("vs-pid")
                    with ui.column().classes("gap-0"):
                        ui.label(st.title).classes("font-medium")
                        ui.label(st.what).classes("text-sm text-gray-600")
            ui.label("Always written (in <results>/<SITE>_<year>_DOY.../outputs):").classes("text-sm font-medium mt-2")
            for f, w in guide.L3_MAND_FILES:
                with ui.row().classes("items-start no-wrap gap-2"):
                    ui.icon("lock", size="14px").classes("text-gray-400 mt-1")
                    ui.label(f).classes("text-xs font-mono text-primary")
                    ui.label(w).classes("text-xs text-gray-600")
        goal_cb: dict[str, tuple] = {}
        with ui.element("div").classes("vs-opt w-full"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("flag", size="18px").classes("text-primary")
                ui.label("Choose by goal").classes("font-semibold")
                ui.label("tick what you want; the app ticks the analyses and plots each goal needs").classes(
                    "text-xs text-gray-500")
            with ui.grid(columns=2).classes("w-full gap-3 mt-1"):
                for gid, gt, gw, gsteps, gmodels in guide.GOALS:
                    figs = [f.id for x in gsteps if x in s.cat.steps for f in s.cat.steps[x].figures]
                    with ui.row().classes("vs-goal items-start no-wrap gap-2"):
                        cb = ui.checkbox(value=all(x in s.r.steps for x in gsteps)).classes("-mt-1").mark(
                            f"goal_{gid}")
                        with ui.column().classes("gap-0"):
                            ui.label(gt).classes("font-medium")
                            ui.label(gw).classes("text-sm text-gray-600")
                            ui.label(("Plots: " + " ".join(figs)) if figs else "Files (no plots)").classes(
                                "text-xs text-gray-500")
                    goal_cb[gid] = (cb, gsteps, gmodels, figs)

        def on_goal(gid: str, val: bool) -> None:
            if busy["v"]:
                return
            cb, gsteps, gmodels, figs = goal_cb[gid]
            for x in gsteps:
                if val and x not in s.r.steps:
                    s.r.steps.append(x)
                if not val and x in s.r.steps:
                    s.r.steps.remove(x)
            for f in figs:
                if val and f not in s.r.figures:
                    s.r.figures.append(f)
                if not val and f in s.r.figures:
                    s.r.figures.remove(f)
            if val:
                add = [m for m in gmodels if m not in s.r.models]
                add += [m for m in registry.implied_models(s.cat, s.plan(), s.r.models + add) if m not in add]
                if add:
                    s.r.models += add
                    ui.notify(f"Model(s) {', '.join(add)} added: this goal needs them.")
            changed()
        for gid, (cb, *_r) in goal_cb.items():
            cb.on_value_change(lambda e, gid=gid: on_goal(gid, e.value))
        adv_an = ui.expansion("All analyses in detail (advanced: every step and its options)", value=False).classes(
            "w-full mt-2").props("header-class='font-semibold text-primary'")
        rows: dict[str, tuple] = {}
        exp_hdr = {}
        for ph, ph_title in s.cat.phases.items():
            steps = [x for x in s.cat.ordered() if x.phase == ph and not x.moved]
            if not steps:
                continue
            exp = ui.expansion(ph_title, value=ph in ("P3_01", "P3_03")).classes("w-full").props("header-class=font-medium")
            exp_hdr[ph] = (exp, ph_title, [x.id for x in steps])
            with exp:
                with ui.column().classes("w-full gap-2 pb-2"):
                    for st in steps:
                        with ui.row().classes("vs-step w-full items-start no-wrap gap-3") as row:
                            cb = ui.checkbox(value=st.required or st.id in s.r.steps).classes("-mt-1")
                            if st.required or st.run is None:
                                cb.disable()
                            with ui.column().classes("gap-1 flex-grow"):
                                with ui.row().classes("items-center gap-2"):
                                    if st.required:
                                        ui.icon("lock", size="16px").classes("text-gray-400")
                                    ui.label(st.title).classes("font-medium")
                                    ui.label(st.id).classes("text-xs text-gray-400")
                                    lab, col = KIND.get(st.kind, (st.kind, "#888"))
                                    tag(lab, col)
                                    if st.figures:
                                        tag(f"{len(st.figures)} plots", "#6b7280")
                                    if st.needs_model:
                                        tag("needs " + " or ".join(st.needs_model), "#3949ab")
                                    if st.run is None:
                                        tag("planned - not in this version yet", "#9ca3af")
                                    auto = tag("auto", "#4f8fc0")
                                ui.label(st.what).classes("text-sm text-gray-600")
                                opt_box = _options(s, st, changed) if st.options else None
                        rows[st.id] = (cb, row, auto, f"{st.id} {st.title} {st.what} {st.kind}".lower(), opt_box)

        for _ph, (exp_, *_x) in exp_hdr.items():
            exp_.move(adv_an)

        def on_step(sid: str, val: bool) -> None:
            if busy["v"]:
                return
            if val and sid not in s.r.steps:
                s.r.steps.append(sid)
            if not val and sid in s.r.steps:
                s.r.steps.remove(sid)
            if not val and sid in s.plan():
                ui.notify(f"{sid} stays on: another ticked step needs it.")
            add = registry.implied_models(s.cat, s.plan(), s.r.models)
            if add:
                s.r.models += add
                ui.notify(f"Model(s) {', '.join(add)} added: a ticked step needs them.")
            changed()

        for sid, (cb, *_rest) in rows.items():  # noqa: B007
            cb.on_value_change(lambda e, sid=sid: on_step(sid, e.value))
        flt.on_value_change(lambda e: [r[1].set_visibility(not e.value or e.value.lower() in r[3]) for r in rows.values()])

        def ref3():
            plan = s.plan()
            busy["v"] = True
            for sid, (cb, row, auto, _, opt_box) in rows.items():
                is_auto = sid in plan and sid not in s.r.steps and not s.cat.steps[sid].required
                cb.set_value(sid in plan)
                auto.set_visibility(is_auto)
                if opt_box is not None:
                    opt_box.set_visibility(sid in plan)
                if sid in plan:
                    row.classes(add="on")
                else:
                    row.classes(remove="on")
            for gid, (cb, gsteps, *_r) in goal_cb.items():
                cb.set_value(all(x in plan for x in gsteps))
            busy["v"] = False
            for ph, (exp, title, ids) in exp_hdr.items():
                exp.text = f"{title}   ·   {sum(i in plan for i in ids)} of {len(ids)} selected"
            sec3.status.text = f"{len(plan)} steps will run"
            mark("s3", "ok")
        refreshers.append(ref3)

    # ---------------------------------------------------------------- 4
    sec4 = Section(4, "s4", "Plots", "Click a plot to select or deselect it. Only plots of the steps that will run "
                                     "are offered.")
    sec4.disp = "4.2"
    secs.append(sec4)
    with sec4:
        with ui.element("div").classes("vs-card w-full"):
            ui.label("Time span shown in the figures").classes("font-medium")
            ui.label("The analyses always cover the whole chosen period; this only changes what the figures show. "
                     "A specific range limits the day-of-year and date axes of every figure to it, chooses the example "
                     "days inside it, and is the span of the time-series plots (FT1-FT4) and of the ROTI figures. "
                     "Times in UTC.").classes("vs-hint")
            rng_mode = ui.radio({"full": "Full chosen period", "range": "A specific range"},
                                value="range" if (s.r.plot_from or s.r.plot_to) else "full").props("inline dense")
            with ui.row().classes("items-end gap-3") as rng_row:
                rng_from = ui.input("From (UTC)", value=s.r.plot_from, placeholder="2024-03-02 00:00").props(
                    "outlined dense").classes("w-52")
                rng_to = ui.input("To (UTC)", value=s.r.plot_to, placeholder="2024-03-05 00:00").props(
                    "outlined dense").classes("w-52")
                rng_msg = ui.label("").classes("text-sm")

            def set_range(*_):
                if rng_mode.value == "full":
                    s.r.plot_from = s.r.plot_to = ""
                else:
                    s.r.plot_from, s.r.plot_to = (rng_from.value or "").strip(), (rng_to.value or "").strip()
                rng_row.set_visibility(rng_mode.value == "range")
                try:
                    r = figio.display_range(s.r)
                    rng_msg.text = (f"shown: {figio.range_label(r)}" if r else "shown: the whole chosen period")
                    rng_msg.classes(replace="text-sm text-gray-600")
                except (ValueError, IndexError) as e:
                    rng_msg.text = str(e)
                    rng_msg.classes(replace="text-sm text-red-700")
                s.remember()
            for w in (rng_mode, rng_from, rng_to):
                w.on_value_change(set_range)
            set_range()
        plots_box = ui.column().classes("w-full gap-3")

        def ref4():
            plots_box.clear()
            plan = s.plan()
            steps = [s.cat.steps[x] for x in plan if s.cat.steps[x].figures and s.cat.steps[x].run is not None]
            avail = [f.id for st in steps if st.run is not None for f in st.figures]
            n_sel = len([f for f in s.r.figures if f in avail])
            sec4.status.text = f"{n_sel} of {len(avail)} plots selected"
            mark("s4", "ok" if n_sel or not avail else "todo")
            with plots_box:
                if not steps:
                    ui.label("The steps chosen so far have no plots. Tick analyses in 4.1.").classes("vs-hint")
                    return
                with ui.row().classes("gap-2"):
                    ui.button("Select all available", icon="done_all", on_click=lambda: (s.r.figures.extend(
                        f for f in avail if f not in s.r.figures), changed())).props("flat dense no-caps")
                    ui.button("Clear", icon="clear", on_click=lambda: (s.r.figures.clear(), changed())).props("flat dense no-caps")
                ui.label(f"Ticked plots are saved in <results folder>\\{s.r.site.upper()}_<year>_DOY<days>\\outputs\\FIGURES ("
                         + ", ".join(f.upper() for f in figio.formats(s.r)) + "; formats in 4.6) and shown on the "
                         "Results page; every plot of a step is also inside its HTML report (outputs\\logs)."
                         ).classes("vs-hint")
                for st in steps:
                    with ui.column().classes("gap-1"):
                        if st.run is None:
                            ui.label(f"{st.title} - not available yet in this version (its plots cannot be made)"
                                     ).classes("text-sm text-gray-400")
                            continue
                        ui.label(st.title).classes("text-sm font-medium text-gray-700")
                        with ui.row().classes("gap-1"):
                            from .. import shortperiod as _sp
                            nd_ = _n_days()
                            for f in st.figures:
                                on = f.id in s.r.figures
                                few = nd_ and not _sp.fig_ok(f.id, nd_)      # v0.22.24: needs more days
                                ch = ui.chip(f"{f.id} · {f.title}" + (f" (needs >= {_sp.fig_min(f.id)} days)" if few else ""),
                                             icon="check" if on else "add",
                                             color=("grey-4" if few else "primary") if on else "grey-2",
                                             text_color=("grey-8" if few else "white") if on else ("grey-6" if few else "grey-9"),
                                             on_click=lambda fid=f.id: (_toggle(s.r.figures, fid, fid not in s.r.figures),
                                                                        changed()))
                                if few:
                                    ch.tooltip(f"Not drawn for this period: it shows days through the period and "
                                               f"needs >= {_sp.fig_min(f.id)} days (the period has {nd_}); its table / "
                                               "CSV is still written. Stays ticked for longer periods.").mark(f"fig_few_{f.id}")
        refreshers.append(ref4)

    # ---------------------------------------------------------------- 5
    sec5 = Section(5, "s5", "Models", "Lock = always computed. Click the other cards to add them. Each model and "
                                      "geometry becomes columns in the saved VTEC files (Results > Models explains "
                                      "which).")
    sec5.disp = "4.3"
    secs.append(sec5)
    with sec5:
        mod_box = ui.column().classes("w-full gap-4")

        def ref5():
            mod_box.clear()
            from . import guide
            s.r.models = list(dict.fromkeys(guide.LOCKED_MODELS["models"] + s.r.models))
            s.r.geometries = list(dict.fromkeys(guide.LOCKED_MODELS["geometries"] + s.r.geometries))
            locked = set(guide.LOCKED_MODELS["models"] + guide.LOCKED_MODELS["geometries"])
            sec5.status.text = f"{', '.join(s.r.models) or 'no model'}  ·  {', '.join(s.r.geometries) or 'no geometry'}"
            mark("s5", "ok" if s.r.models and s.r.geometries else "warn")
            with mod_box:
                for group, key, attr in (("VTEC / bias models", "vtec_models", "models"),
                                         ("Mapping geometry", "geometries", "geometries"),
                                         ("Reference", "references", "references")):
                    ui.label(group).classes("text-sm font-semibold text-gray-700")
                    with ui.grid(columns=2).classes("w-full gap-3"):
                        for m in s.cat.models.get(key, []):
                            on = m["id"] in getattr(s.r, attr)
                            lk = m["id"] in locked
                            el = ui.element("div").classes("vs-model" + (" on" if on else "") + (" lk" if lk else ""))
                            if not lk:
                                el.on("click", lambda mid=m["id"], attr=attr: _model(s, attr, mid, changed))
                            with el:
                                with ui.row().classes("items-center no-wrap gap-2"):
                                    ui.icon("lock" if lk else ("check_circle" if on else "radio_button_unchecked"),
                                            size="20px").classes("text-gray-500" if lk else (
                                                "text-primary" if on else "text-gray-300"))
                                    ui.label(m["title"]).classes("font-medium")
                                    if lk:
                                        ui.label("always computed").classes("text-xs text-gray-500")
                                if m.get("what"):
                                    ui.label(m["what"]).classes("text-sm text-gray-600 mt-1")
        refreshers.append(ref5)

    # ---------------------------------------------------------------- 6 processing parameters
    from .. import params as prm
    secP = Section(6, "sp", "Processing parameters", "The physical choices of the processing. The defaults are the "
                                                     "built-in reference values; a change is applied everywhere "
                                                     "it acts and recomputes exactly what depends on it.")
    secP.disp = "4.4"
    secs.append(secP)
    with secP:
        pbox = ui.column().classes("w-full gap-3")

        def setp(k, v):
            if v in (None, ""):
                return
            from types import SimpleNamespace
            if k == "systems":
                (s.r.step_options.get("P3_01_C2") or {}).pop("systems", None)    # v0.5 kept it as a step option
            p = {**(s.r.params or {}), k: v}
            eff = prm.effective(SimpleNamespace(params=p, step_options={}))
            s.r.params = {kk: eff[kk] for kk in p if kk in eff and eff[kk] != prm.DEFAULTS[kk]}   # only changes
            s.remember()
            refP(rebuild=False)

        def reset():
            s.r.params = {}
            (s.r.step_options.get("P3_01_C2") or {}).pop("systems", None)
            s.remember()
            refP()

        def refP(rebuild=True):
            p = prm.effective(s.r)
            secP.status.text = prm.describe(s.r)
            if not rebuild:
                return
            pbox.clear()
            with pbox:
                def row(title, hint):
                    with ui.column().classes("gap-0"):
                        ui.label(title).classes("font-medium")
                        ui.label(hint).classes("text-xs text-gray-500")
                with ui.element("div").classes("vs-step w-full"):
                    with ui.row().classes("w-full items-center no-wrap gap-4"):
                        ui.number("Elevation mask (deg)", value=p["el_mask"], min=0, max=40, step=1,
                                  on_change=lambda e: setp("el_mask", e.value)).props("outlined dense").classes("w-48")
                        row("Elevation mask of the calibration", "rays below it are not used in the M0 / M3 / M4 fits, "
                            "the GIM comparison, E4 and the figures (default 10 deg). Higher = less multipath and "
                            "mapping error, fewer rays. The slip detector keeps its own frozen 10 deg.")
                with ui.element("div").classes("vs-step w-full"):
                    with ui.row().classes("w-full items-center no-wrap gap-4"):
                        ui.number("Shell height (km)", value=p["shell_h_km"], min=150, max=1500, step=10,
                                  on_change=lambda e: setp("shell_h_km", e.value)).props("outlined dense").classes("w-48")
                        ui.number("Mapping alpha", value=p["mslm_alpha"], min=0.9, max=1.0, step=0.0001, format="%.4f",
                                  on_change=lambda e: setp("mslm_alpha", e.value)).props("outlined dense").classes("w-40")
                        row("Single-layer geometry of the main product (columns *_mslm)",
                            "default: CODE modified single layer, 506.7 km with alpha 0.9782. Alpha 1.0 = the classic "
                            "thin-shell mapping 1/cos(z') at the chosen height. Moves the pierce points and the "
                            "slant-to-vertical factor. (The 350-km PyTECGg geometry stays as it is.)")
                with ui.element("div").classes("vs-step w-full"):
                    with ui.row().classes("w-full items-center no-wrap gap-4"):
                        ui.label({"GR": "GPS + GLONASS", "G": "GPS only", "R": "GLONASS only"}.get(
                            p["systems"], p["systems"])).classes("text-base font-semibold w-48").mark("sys_44")
                        row("Satellite systems in the calibration", "chosen with the tick boxes in 1 Project, "
                            "1.1 part 4 (what VTEC needs), where the observation files are counted per system. "
                            "Galileo and BeiDou come in a later version.")
                with ui.element("div").classes("vs-step w-full"):
                    with ui.row().classes("w-full items-center no-wrap gap-4"):
                        ui.number("E4 minimum satellites", value=p["e4_min_sats"], min=3, max=15, step=1,
                                  on_change=lambda e: setp("e4_min_sats", int(e.value or 5))).props(
                            "outlined dense").classes("w-48")
                        row("Satellites needed for one E4 epoch", "E4 fits a level and two gradients at every 30-s "
                            "epoch; fewer satellites = more epochs but a weaker fit (default 5).")
                with ui.expansion("Precise orbits (SP3), clocks, and the error of the VTEC", icon="info").classes("w-full"):
                    ui.markdown(
                        "- **Clocks** - satellite and receiver clock errors are identical on both frequencies, so they "
                        "cancel exactly in the geometry-free combination that gives TEC; clock files change nothing.\n"
                        "- **SP3 precise orbits** - orbits enter only through the elevation and the pierce point. "
                        "Broadcast orbits are good to about 1 m at 20 000 km: an angle of about 0.00001 deg, far "
                        "below anything the VTEC can see. SP3 would matter for positioning, not for TEC; it can be "
                        "added later if you need it for comparison.\n"
                        "- **Error of the VTEC** - every product file already carries it: `sd_*` (formal 1-sigma of the "
                        "fit) and `sdtot_*` = sqrt(sd^2 + L^2), where L is the day-to-day level scatter against the GIM "
                        "(1.30 TECU for M4). E4 has `sd_E4` and `sdtot_E4`. Their medians are in the export log.")
                ui.button("Reset to the defaults", icon="restart_alt", on_click=reset).props("flat no-caps")
                ui.label("A changed parameter makes the daily processing of the chosen days run again (about 40 s per "
                         "day) and the later steps recompute; 4.7 shows it before you run. Give the run a name "
                         "in 4.6 to keep the earlier results of these days.").classes("vs-hint")
        refreshers.append(refP)

    # ---------------------------------------------------------------- 7
    sec6 = Section(7, "s6", "Data check", "Files needed by the steps above for the chosen days (checked when this "
                                          "panel opens). Next is locked until the data are complete.")
    sec6.disp = "4.5"
    secs.append(sec6)
    with sec6:
        ui.button("Check again", icon="fact_check", on_click=lambda: do_check_async()).props("flat no-caps")
        data_box = ui.column().classes("w-full gap-2")
        ui.checkbox("Continue with the days that have data, although some files are missing", value=s.r.run_incomplete,
                    on_change=lambda e: (setattr(s.r, "run_incomplete", e.value), s.remember())).classes("text-sm")
        chk_state = {"busy": False, "note": None}

        def drop_check_note() -> None:
            """The 'please wait' notice of 4.5 goes away when the check is done or 4.6 opens (v0.21.11)."""
            n, chk_state["note"] = chk_state["note"], None
            if n is not None:
                try:
                    n.dismiss()
                except Exception:                            # noqa: BLE001 - the notice may be gone already
                    pass

        def do_check():
            s.status = datacheck.check(s.r, s.cat, s.plan())
            show_status()
            ref_run()

        async def do_check_async():
            """The data check in the background, with a visible 'please wait' (v0.21.11: for a full year the check
            takes a while and the program looked frozen)."""
            if chk_state["busy"]:
                return
            chk_state["busy"] = True
            sec6.status.text = "checking ..."
            data_box.clear()
            with data_box:
                with ui.row().classes("w-full items-center gap-3 rounded-lg px-4 py-3 bg-amber-50 text-amber-900"):
                    ui.spinner(size="24px")
                    ui.label(CHECK_WAIT).classes("font-medium").mark("check_wait")
            drop_check_note()
            try:
                chk_state["note"] = ui.notification("4.5 Data check: " + CHECK_WAIT, spinner=True, timeout=None,
                                                    position="top", type="ongoing")
            except Exception:                                # noqa: BLE001 - the notice is only a help
                chk_state["note"] = None
            try:
                s.status = await run.io_bound(datacheck.check, s.r, s.cat, s.plan())
            finally:
                chk_state["busy"] = False
                drop_check_note()
            show_status()
            ref_run()
        wiz["check_busy"] = lambda: chk_state["busy"]
        wiz["drop_check_note"] = drop_check_note
        wiz["check_async"] = do_check_async

        def show_status():
            data_box.clear()
            with data_box:
                if not s.status:
                    sec6.status.text = "not checked yet"
                    mark("s6", "todo")
                    ui.label("Not checked yet – press the button.").classes("vs-hint")
                    return
                req = [x for x in s.status if not getattr(x, "optional", False)]
                n_need, n_found = sum(x.needed for x in req), sum(x.found for x in req)
                ok = s.data_ok()
                sec6.status.text = f"{n_found} of {n_need} files found"
                mark("s6", "ok" if ok else "warn")
                with ui.row().classes("w-full items-center gap-3 rounded-lg px-4 py-3 " +
                                      ("bg-green-50 text-green-900" if ok else "bg-red-50 text-red-900")):
                    ui.icon("check_circle" if ok else "error", size="24px")
                    ui.label(f"All {n_need} files found – ready to run." if ok else
                             f"{n_need - n_found} of {n_need} files missing – see the red rows.").classes("font-medium")
                for x in s.status:
                    opt_ = getattr(x, "optional", False)            # v0.22.26: reference days
                    state = ("optional" if opt_ and x.found < x.needed else "complete" if x.complete else
                             "folder not found" if not x.folder_exists else "missing")
                    color = "grey-7" if opt_ and x.found < x.needed else "positive" if x.complete else "negative"
                    with ui.row().classes("vs-step w-full items-center no-wrap gap-4"):
                        with ui.column().classes("gap-0 w-72"):
                            ui.label(x.label).classes("font-medium text-sm")
                            ui.label("used by " + ", ".join(x.used_by)).classes("text-xs text-gray-500")
                        with ui.column().classes("gap-1 w-40"):
                            ui.linear_progress(value=x.found / x.needed if x.needed else 0, show_value=False,
                                               color=color).props("rounded size=8px")
                            ui.label(f"{x.found} / {x.needed}").classes("text-xs text-gray-600")
                        ui.badge(state, color=color).classes("px-2")
                        with ui.column().classes("gap-0 flex-grow min-w-0"):
                            if x.missing:
                                ui.label((f"not found ({len(x.missing)}, skipped by the run): " if getattr(x, "optional", False)
                                          else f"missing ({len(x.missing)}): ") + datacheck.compact(x.missing, 12)).classes(
                                    "text-xs " + ("text-gray-600" if getattr(x, "optional", False) else "text-red-700")
                                ).mark(f"missing_{x.id}")
                            ui.label(x.folder).classes("text-xs text-gray-500 truncate").tooltip(x.folder)
                    if x.missing and not getattr(x, "optional", False):   # v0.21.11: what the missing days change
                        with ui.expansion(f"What the {len(x.missing)} missing files change - {x.label}",
                                          icon="info").classes("w-full text-sm").mark(f"impact_{x.id}"):
                            ui.markdown(datacheck.impact_markdown(x, s.cat, s.plan(), s.r.figures))
        show_status()

    # ---------------------------------------------------------------- 7
    sec7 = Section(8, "s7", "Output and recipe", "Where the results go, figure formats, and the recipe (every choice "
                                                 "of these panels, to repeat a run later).")
    sec7.disp = "4.6"
    secs.append(sec7)
    with sec7:
        out_lbl = ui.html().classes("text-sm")
        ui.input("Run name (optional)", value=s.r.run_name,
                 placeholder="empty = the folder of these days; a name = a separate folder, e.g. M3only",
                 on_change=lambda e: (setattr(s.r, "run_name", e.value.strip()), ref7())
                 ).props("outlined dense").classes("w-96")

        def ref7():
            s.remember()
            try:
                y = s.r.dates()[0].year
                f = wsp.period_root(Path(s.r.output_root or "."), s.r.site, y, wsp.doys_of(s.r, y), s.r.run_name)
                out_lbl.content = (f"Results of this run: <code>{f}</code><br><span class='vs-hint'>Same days and no "
                                   "name: the folder of the last run of these days is updated (its settings are kept "
                                   "in runs\\). A run name keeps a separate folder, e.g. to compare settings.</span>")
            except (ValueError, IndexError):
                out_lbl.content = ""
        refreshers.append(ref7)
        with ui.row().classes("items-end gap-6"):
            def set_fmt(v):
                s.r.figure_formats = [x for x in figio.FORMATS if x in (v or [])] or ["jpg"]
                sec7.status.text = ", ".join(s.r.figure_formats) + f" · {s.r.dpi} dpi"
                s.remember()
            ui.select(figio.FORMATS, label="Figure formats", multiple=True, value=figio.formats(s.r),
                      on_change=lambda e: set_fmt(e.value)).props("outlined dense use-chips").classes("w-64")
            ui.number("Resolution (dpi)", value=s.r.dpi, min=72, max=1200, step=50,
                      on_change=lambda e: (setattr(s.r, "dpi", int(e.value or 300)), s.remember())
                      ).props("outlined dense").classes("w-40")
        ui.label("Recipe file (optional): every choice of this project (station, days, folders, ticks, models, "
                 "parameters) in one small JSON file. Not needed to run: each run already writes its own recipe.json "
                 "into its results folder. Use Save to keep a copy anywhere you like (any path), and Load to bring "
                 "back the same choices later or on another computer.").classes("vs-hint")
        with ui.row().classes("w-full items-center no-wrap gap-2"):
            rp = ui.input("Recipe file (optional)", placeholder="e.g. D:\\...\\storm_may2024.json").props("outlined dense").classes("flex-grow")
            ui.button("Save", icon="save", on_click=lambda: (s.r.save(rp.value), ui.notify(f"Saved {rp.value}", type="positive"))
                      if rp.value else ui.notify("Enter a file name first")).props("flat no-caps")
            ui.button("Load", icon="upload_file", on_click=lambda: _load(s, rp.value)).props("flat no-caps")
        ui.label("JPG is the default and the only format saved unless you add others (PNG for the web, PDF / SVG "
                 "for vector figures in a paper). The HTML reports always embed their own copies.").classes("vs-hint")
        sec7.status.text = ", ".join(figio.formats(s.r)) + f" · {s.r.dpi} dpi"
        mark("s7", "ok")

    # ---------------------------------------------------------------- 8
    sec8 = Section(9, "s8", "Plan and run", "What this run will compute and what it reuses (same settings and "
                                            "inputs as before), then Run.")
    sec8.disp = "4.7"
    secs.append(sec8)
    with sec8:
        sp_box8 = ui.column().classes("w-full gap-0 rounded-lg px-4 py-2 bg-amber-50").mark("short_notice_47")
        refreshers.append(lambda: short_notice(sp_box8, "short_notice_47"))
        short_notice(sp_box8, "short_notice_47")
        stats = ui.grid(columns=5).classes("w-full gap-3")
        plan_box = ui.column().classes("w-full gap-2")
        ui.checkbox("Recompute everything (ignore all saved results for this run)",
                    on_change=lambda e: refresh_plan()).classes("text-sm").bind_value(s.r, "recompute_all")
        lock = ui.row().classes("w-full items-center gap-2 rounded-lg px-4 py-2 bg-amber-50 text-amber-900")
        with lock:
            ui.icon("hourglass_top", size="20px")
            lock_lbl = ui.label()
        with ui.row().classes("items-center gap-3"):
            run_btn = ui.button("Run 4 · VTEC products", icon="play_arrow", on_click=lambda: ask_run()).props(
                "size=lg unelevated no-caps").classes("px-8").mark("run")
            p_use = use_button("Next 5 · Storm analysis", lambda: wiz["show"]("storm"), "products_use")
            cancel_btn = ui.button("Stop", icon="stop", color="negative",
                                   on_click=lambda: s.state.ctx and s.state.ctx.cancel.set()).props("flat no-caps")
            log_button(lambda: _period_log(s), "run_log")
            res_btn = ui.button("Open the results", icon="folder_open", on_click=show_results).props("flat no-caps")

            def settings_page():
                from .. import settings_report
                try:
                    rows = s.last_plan.rows if s.last_plan is not None else None
                    pth = settings_report.save(s.r, s.cat, rows, "saved with the button next to Run")
                except Exception as e:
                    ui.notify(f"could not write the settings report: {e}", type="negative")
                    return
                ui.notify(f"Settings saved: {pth}", type="positive", multi_line=True)
                _open(pth)
            ui.button("Settings report", icon="summarize", on_click=settings_page).props("flat no-caps").tooltip(
                "An HTML page with every setting, folder, analysis and plot of this run, saved in "
                "<results folder>\\History_settings (one is also written automatically at every Run)").mark("settings_report")
        p_est = est_label("run_est")
        p_done = ui.column().classes("w-full gap-0")
        p_host = ui.element("div")
        prog = ui.linear_progress(value=0, show_value=False).props("rounded size=10px").classes("w-full")
        prog_lbl = ui.label().classes("text-sm")
        logv = ui.log(max_lines=500).classes("w-full h-72 vs-console p-3").mark("run_logwin")
        ACT = {"reuse": ("reuse", "#1f8a70"), "compute": ("compute", "#1e5a8a"), "recompute": ("recompute", "#c77700"),
               "skip": ("skip", "#9ca3af")}

        def stat(v, label):
            with ui.element("div").classes("vs-stat"):
                ui.label(str(v)).classes("v" + (" small" if len(str(v)) > 8 else ""))
                ui.label(label).classes("l")

        async def refresh_plan():
            plan_box.clear()
            with plan_box:
                ui.spinner(size="md")
            try:
                P = await run.io_bound(planner.make, copy.deepcopy(s.r), s.cat, s.plan())
            except Exception as e:
                plan_box.clear()
                with plan_box:
                    ui.label(f"Plan not available: {e}").classes("text-red-700")
                return
            s.last_plan = P
            from .. import donecheck as _dc, sysres as _sr
            try:
                s.done_state = _dc.products(P)
            except Exception:                              # noqa: BLE001 - information only
                s.done_state = {"verdict": "none"}
            p_done.clear()
            with p_done:
                done_state_card(s.done_state, "Next: 5 · Storm analysis / 6 · Results", lambda: wiz["show"]("storm"),
                                lambda: do_run(), "products_done")
            p_use.set_visibility((s.done_state or {}).get("verdict") == "good")
            set_est(p_est, *_sr.estimate_line(P.minutes, P.peak_mb or None, P.measured_here))
            stats.clear()
            with stats:
                stat(s.n_days(), "days")
                stat(len(s.plan()), "steps")
                stat(len([f for f in s.r.figures if f in s.cat.figures]), "plots")
                stat(", ".join(s.r.models) or "–", "models")
                stat(f"~{P.minutes:.0f} min" if P.minutes >= 1 else "< 1 min", "estimated time")
            plan_box.clear()
            with plan_box:
                ui.html(f"Results folder: <code>{P.folder}</code>" + (" <b>(new)</b>" if P.new_folder else "") +
                        f"<br><span class='vs-hint'>Shared daily processing: <code>{P.cache}</code></span>")
                for n_ in P.notes:
                    ui.label(n_).classes("text-sm text-amber-800")
                rep, keep = P.effects()
                with ui.row().classes("w-full gap-3 no-wrap items-stretch"):
                    for title, items, col, icon in (("This run replaces", rep, "#c77700", "autorenew"),
                                                    ("This run keeps", keep, "#1f8a70", "inventory_2")):
                        if not items:
                            continue
                        with ui.element("div").classes("vs-step flex-1").style(f"border-left: 4px solid {col}"):
                            with ui.row().classes("items-center gap-2"):
                                ui.icon(icon, size="20px").style(f"color:{col}")
                                ui.label(title).classes("font-semibold")
                            ui.html("<ul style='margin:4px 0 0 18px;font-size:.86rem;list-style:disc'>" +
                                    "".join(f"<li>{x}</li>" for x in items) + "</ul>")
                ui.label("To keep the current results of these days unchanged, go back to 4.6 and give this run "
                         "a name: it then writes to a separate folder.").classes("vs-hint") if not P.new_folder else None
                rows = "".join(
                    f"<tr><td><code>{r.sid}</code></td><td>{r.title}</td><td><span class='vs-act' style='background:"
                    f"{ACT[r.action][1]}'>{ACT[r.action][0]}</span></td><td>{r.detail}</td>"
                    f"<td style='text-align:right'>{'' if r.minutes < 0.5 else f'~{r.minutes:.0f} min'}</td></tr>"
                    for r in P.rows)
                ui.html("<table class='vs-plan w-full'><tr><th>step</th><th>analysis</th><th>action</th>"
                        f"<th>why</th><th></th></tr>{rows}</table>").classes("w-full")
        wiz["enter8"] = refresh_plan

        def ref_run():
            lock_lbl.text = "A run is in progress." if s.state.running else ""
            lock.set_visibility(s.state.running)
            run_btn.set_enabled(not s.busy_layer() and s.n_days() > 0)
            p_use.set_enabled(not s.busy_layer())
            p_done.set_visibility(not s.state.running)          # v0.22.18: the earlier result is hidden while it runs
            cancel_btn.set_visibility(s.state.running)
            res_btn.set_visibility(bool(s.state.ctx) and not s.state.running)
            sec8.status.text = "running …" if s.state.running else ""
            chip.text = (f"{s.r.site}  ·  {s.n_days()} day{'s' if s.n_days() != 1 else ''}  ·  " +
                         ("data complete" if s.data_ok() else "data not checked" if not s.status else "data incomplete"))
        refreshers.append(ref_run)

        shown = {"n": 0}
        if s.state.ctx is not None and not s.state.running:     # v0.22.13: an earlier run's log is not shown again
            shown["n"] = len(s.state.ctx._log)                  # (it stays in its run_log.txt - Log button)

        def clear_log():
            """v0.22.18: opening 4 · VTEC products shows an empty log unless it is running (run_log.txt keeps it)."""
            if s.state.running or s.busy_layer() == "pipe":
                return
            logv.clear()
            shown["n"] = len(s.state.ctx._log) if s.state.ctx is not None else 0
            prog.value = 0
            prog_lbl.text = ""
        wiz["pipe_clearlog"] = clear_log

        async def _run_now():
            checked_run()

        def ask_run():
            st_ = getattr(s, "done_state", None) or {}
            if not ask_if_done(st_, "4 · VTEC products", "Next: 5 · Storm analysis", lambda: wiz["show"]("storm"),
                               _run_now, p_host):
                checked_run()

        def checked_run():
            """v0.22.14: the same days computed before with other settings -> keep (new folder) / replace / cancel."""
            from .. import confchange
            try:
                out = Path(s.r.output_root or ".").expanduser()
                ys = sorted({d.year for d in s.r.dates()})
                folders = [wsp.period_root(out, s.r.site, y, wsp.doys_of(s.r, y), s.r.run_name) for y in ys]
                changes = []
                for f in folders:
                    changes += [c for c in confchange.products_conflict(s.r, f) if c not in changes]
            except Exception:                              # noqa: BLE001 - never block a run on this check
                changes, folders = [], []
            if not changes:
                do_run()
                return

            def keep(name):
                s.r.run_name = wsp.safe_name(name)
                s.remember()
                ui.notify(f"This run goes to a results folder of its own: …_{s.r.run_name} (the earlier results stay "
                          "unchanged).", type="info", multi_line=True)
                do_run()
            base = folders[0]
            conflict_dialog(p_host, "4 · VTEC products: other settings for the same days", changes,
                            "Keep the earlier results: new results folder",
                            f"The new folder will be {base.name}_<name>. Its daily processing is kept separately "
                            "when the satellite systems or a physical parameter differ, so the earlier folder keeps "
                            "its own days. The name can also be set in 4.6 (run name).", keep, do_run,
                            confchange.suggest_name(s.r, out, base))

        def do_run():
            if s.busy_layer():
                ui.notify(f"{s.LAYER[s.busy_layer()]} is running - wait until it is complete", type="warning")
                return
            from .. import awake
            awake.hold("pipe")
            s.remember()
            logv.clear()
            shown["n"] = 0
            runner.start(copy.deepcopy(s.r), s.cat, s.plan(), s.state)    # the run keeps its own copy of the choices
            s.r.recompute_all = False                                       # a one-time choice
            prog_lbl.text = "Starting …"
            ref_run()

        def tick():
            st = s.state
            if not st.ctx:
                return
            new = st.ctx._log[shown["n"]:]
            for line in new:
                if "[note of the original study" in line:      # v0.21.15: kept in run_log.txt, not on the page
                    continue
                logv.push(_cells_column_text(line))
            shown["n"] += len(new)
            prog.value = st.fraction
            if st.running:
                prog_lbl.text = f"Step {st.index + 1} of {st.total}: {st.current}  {st.ctx._progress.get('step_msg', '')}"
            elif st.done:
                st.done = False
                ref_run()
                res = list(st.results.values())
                prog_lbl.text = (f"Finished: {res.count('ok')} done, {res.count('not wired yet')} not wired yet, "
                                 f"{sum(v.startswith('error') for v in res)} errors, "
                                 f"{sum(v.startswith('skipped') for v in res)} skipped.  Results: "
                                 f"{st.ctx.year_root(st.ctx.years()[0])}")
                from .. import awake
                awake.release("pipe")
                n_err = sum(v.startswith("error") for v in res)
                done_banner("4 · VTEC products", n_err == 0,
                            f"{res.count('ok')} steps done, {n_err} errors, "
                            f"{sum(v.startswith('skipped') for v in res)} skipped · results in "
                            f"{st.ctx.year_root(st.ctx.years()[0])}", st.ctx.shared.get("report", ""), "Open Results",
                            lambda: wiz["show"]("results"),
                            ("Extract a period", "content_cut", lambda: wiz["to_extract"]()),
                            check=st.ctx.shared.get("summary"), log=st.ctx.run_dir / "run_log.txt")
                wiz.get("results_refresh", lambda: None)()
        ui.timer(0.5, tick)

    def reset_check():
        s.status = []
        show_status()

    refreshers.insert(0, reset_check)
    changed()

    # ---------------------------------------------------------------- wizard: one panel after the other
    def v1():
        if not s.r.data_root or not Path(s.r.data_root).is_dir():
            return "choose the data folder"
        if not has_profile(s.r.site) and (s.scan is None or not s.scan.group("obs")):
            return f"no observation file of {s.r.site} found in the data folder"
        try:
            return "" if s.r.dates() else "choose at least one day"
        except ValueError:
            return "the day list is not understood"

    def v2():
        return "" if s.r.output_root else "choose the results folder"

    def v5():
        return "" if s.r.models and s.r.geometries else "choose at least one model and one geometry"

    def v6():
        if wiz.get("check_busy", lambda: False)():
            return "the data check is still running - wait a moment"
        if not s.status:
            return "the data have not been checked"
        return "" if s.data_ok() or s.r.run_incomplete else "data incomplete: complete them, or tick the box to continue"

    checks = {0: v1, 1: v2, 4: v5, 6: v6}
    cur = {"k": 2}                                        # 0-1 = Project page (always open), 2-8 = VTEC products
    P = 2

    def v12():
        for j in (0, 1):
            err = checks[j]()
            secs[j].err.text = err
            if err:
                return f"Project {secs[j].disp}: {err}"
        return ""
    wiz["v12"] = v12
    wiz["cur"] = lambda: cur["k"]

    def paint():
        for k, sc in enumerate(secs):
            if k < P:                                     # Project page: both panels always open
                sc.set_state("current")
                sc.back.set_visibility(False)
                continue
            st = "current" if k == cur["k"] else ("done" if k < cur["k"] else "locked")
            sc.set_state(st)
            sc.back.set_visibility(k > P)
            icon, color = {"done": ("check_circle", "text-positive"), "current": ("radio_button_checked", "text-primary"),
                           "locked": ("radio_button_unchecked", "text-gray-400")}[st]
            if sc.anchor in nav:
                nav[sc.anchor].name = icon
                nav[sc.anchor].classes(replace=color)
        secs[-1].next.set_visibility(False)
        secs[0].next.text = "Check and continue to 1.2"
        secs[0].next.tooltip("Checks the station, data folder and days of this panel, then goes to the results "
                             "folder (1.2)")
        secs[1].next.set_visibility(False)

    def go(k: int, from_nav: bool = False) -> None:
        if k < P:                                         # a Project panel: that page
            wiz["show"]("project", k)
            return
        if s.state.running and k != cur["k"]:
            ui.notify("A run is in progress - the panels can be changed when it has finished (or after Cancel).")
            return
        err = v12()
        if err:
            wiz["show"]("project")
            ui.notify(f"{err} - complete the Project page first", type="warning")
            return
        if k > cur["k"]:                                    # confirm the panels on the way; stop at an incomplete one
            for j in range(cur["k"], k):
                if j == 6 and not s.status:
                    do_check()
                err = checks.get(j, lambda: "")()
                if err:
                    secs[j].err.text = err
                    cur["k"] = j
                    paint()
                    if j == 8:
                        ui.timer(0.05, wiz["enter8"], once=True)
                    ui.notify(f"{secs[j].disp} first: {err}", type="warning")
                    ui.timer(0.1, lambda: scroll_to(secs[j].anchor), once=True)
                    return
        cur["k"] = k
        paint()
        if k == 6:
            ui.timer(0.05, wiz["check_async"], once=True)
        else:
            wiz["drop_check_note"]()
        if k == 8:
            ui.timer(0.05, wiz["enter8"], once=True)
        ui.timer(0.1, lambda: scroll_to(secs[k].anchor), once=True)

    def nxt(k: int) -> None:
        err = checks.get(k, lambda: "")()
        secs[k].err.text = err
        if err:
            ui.notify(f"{secs[k].disp}: {err}", type="warning", position="center")
            return
        if k == 0:
            ui.notify(f"Station, data and period complete ({s.n_days()} days) - now the results folder (1.2)",
                      type="positive")
            ui.timer(0.1, lambda: scroll_to(secs[1].anchor), once=True)
            return
        cur["k"] = k + 1
        paint()
        if k + 1 == 6:
            ui.timer(0.05, wiz["check_async"], once=True)
        else:
            wiz["drop_check_note"]()
        if k + 1 == 8:
            ui.timer(0.05, wiz["enter8"], once=True)
        ui.timer(0.1, lambda: scroll_to(secs[k + 1].anchor), once=True)

    for k, sc in enumerate(secs):
        sc.next.on_click(lambda k=k: nxt(k))
        sc.back.on_click(lambda k=k: go(k - 1))
        sc.change.on_click(lambda k=k: go(k))
    wiz["go"] = go
    wiz["proj_secs"] = secs[:P]
    if s.state.running:
        cur["k"] = 8
    paint()


def _options(s: Studio, st, changed):
    """Inputs for the options of one step (shown under the step while it is going to run)."""
    vals = s.r.step_options.setdefault(st.id, {})
    for o in st.options:
        vals.setdefault(o["name"], o.get("default"))

    def setv(name, v):
        vals[name] = v
        s.remember()

    box = ui.column().classes("w-full gap-2 mt-2 pl-3 border-l-2 border-blue-200")
    with box:
        for o in st.options:
            n, lab, typ = o["name"], o["label"], o.get("type", "text")
            if typ == "choice":
                ui.select(o["choices"], label=lab, value=vals[n],
                          on_change=lambda e, n=n: setv(n, e.value)).props("outlined dense").classes("w-full")
            elif typ == "bool":
                ui.switch(lab, value=bool(vals[n]), on_change=lambda e, n=n: setv(n, e.value)).classes("text-sm")
            elif typ == "number":
                ui.number(lab, value=vals[n], on_change=lambda e, n=n: setv(n, e.value)).props(
                    "outlined dense").classes("w-80")
            else:
                with ui.row().classes("w-full items-center no-wrap"):
                    inp = ui.input(lab, value=vals[n] or "", placeholder=o.get("help", ""),
                                   on_change=lambda e, n=n: setv(n, e.value.strip().strip('"'))
                                   ).props("outlined dense").classes("flex-grow")
                    if typ == "folder":
                        ui.button(icon="folder_open", on_click=lambda inp=inp: browse(inp)).props("flat round dense")
    return box


def clean_targets(s: Studio, parts: list[str]) -> list[Path]:
    """Folders made by the app that 'Start clean' may delete - only inside the results folder, never the data folder
    (nor anything that contains it or lies inside it)."""
    out = Path(s.r.output_root).expanduser().resolve() if s.r.output_root else None
    if out is None or not out.is_dir():
        return []
    site = (s.r.site or "").upper()
    cand = []
    if "global" in parts:
        cand.append(out / "_global")
    if "station" in parts and site:
        cand.append(out / "_station" / site)
    if "products" in parts and site:
        cand += sorted(out.glob(f"{site}_[0-9][0-9][0-9][0-9]_*"))
    if "cache" in parts and site:
        cand += sorted((out / "_cache").glob(f"{site}_*"))
    data = Path(s.r.data_root).expanduser().resolve() if s.r.data_root else None
    safe = []
    for c in cand:
        c = c.resolve()
        if not c.exists() or c == out or out not in c.parents:
            continue
        if data is not None and (c == data or c in data.parents or data in c.parents):
            continue                                       # never touch the data (sources)
        safe.append(c)
    return safe


def _size(p: Path) -> str:
    try:
        n = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
    except OSError:
        return "?"
    return f"{n / 1e9:.2f} GB" if n > 1e9 else f"{n / 1e6:.0f} MB"


def _factory_reset(s: Studio) -> None:
    """Start clean: every setting and path back to empty (nothing ticked); optionally also delete what the app
    computed for this project (inside the results folder). The data folder (sources) is never touched."""
    with ui.dialog() as dlg, ui.card().classes("w-[640px]"):
        with ui.row().classes("items-center gap-2"):
            ui.icon("cleaning_services", size="26px").classes("text-negative")
            ui.label("Start clean").classes("text-xl font-semibold")
        ui.label("Your data folder (RINEX, navigation, GIM, DCB files) is never changed or deleted.").classes(
            "text-sm text-positive font-medium")
        lvl = ui.radio({"settings": "Settings only: station, period, folders, every choice back to empty (nothing "
                                    "ticked). Computed results stay and are reused if you choose the same again.",
                        "results": "Settings and computed results: also delete what the app made for this project"},
                       value="settings").mark("clean_level")
        box = ui.column().classes("w-full gap-1 pl-8")
        picks = {}
        with box:
            cur = (s.r.site or "-").upper()           # v0.21.18 (reminder M9): whose results are deleted
            ui.html(f"<b>Warning:</b> this deletes the results of the station now in 1 Project, <b>{cur}</b> "
                    f"({', '.join(str(y) for y in s.r.years) or 'no year'}) - not those of a station you are about to "
                    "start. Global data (2) is shared by every station of the results folder.").classes(
                "text-sm text-negative font-medium border border-red-300 rounded p-2").mark("clean_warning")
            for k, t in (("global", "2 · Global data of every year: _global (shared by every station)"),
                         ("station", f"3 · Station check of {(s.r.site or '-').upper()}: _station"),
                         ("products", f"4 · VTEC products of {(s.r.site or '-').upper()}: the results folders"),
                         ("cache", f"Daily processing cache of {(s.r.site or '-').upper()}: _cache")):
                picks[k] = ui.checkbox(t, value=(k != "global"))      # shared data: only when ticked
            lst = ui.label("").classes("text-xs text-gray-600 whitespace-pre-wrap")
            sure = ui.checkbox("I understand: the folders listed above are deleted").mark("clean_sure")
        save_first = ui.checkbox("Save a settings report of the current settings first", value=True)

        def upd(*_):
            box.set_visibility(lvl.value == "results")
            t = clean_targets(s, [k for k, c in picks.items() if c.value])
            lst.text = ("Will be deleted:\n" + "\n".join(f"  {p}  ({_size(p)})" for p in t)) if t else \
                "Nothing to delete (no computed results found for this project)."
        lvl.on_value_change(upd)
        for c in picks.values():
            c.on_value_change(upd)
        upd()

        def go():
            if lvl.value == "results" and not sure.value:
                ui.notify("Tick 'I understand' to delete the listed folders", type="warning")
                return
            if save_first.value and s.r.output_root:
                try:
                    from .. import settings_report
                    settings_report.save(s.r, s.cat, None, "saved before Start clean")
                except Exception:
                    pass
            if lvl.value == "results":
                import shutil
                gone = []
                for p in clean_targets(s, [k for k, c in picks.items() if c.value]):
                    shutil.rmtree(p, ignore_errors=True)
                    gone.append(p.name)
                ui.notify(f"Deleted: {', '.join(gone) or 'nothing'}", type="positive")
            s.clear_project()
            try:
                (Path.home() / ".vtecstudio_last_recipe.json").unlink(missing_ok=True)
            except OSError:
                pass
            dlg.close()
            ui.navigate.reload()
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
            ui.button("Start clean", icon="cleaning_services", color="negative", on_click=go).props(
                "no-caps").mark("factory_reset_confirm")
    dlg.open()


def _make_icon() -> None:
    from .. import shortcut
    try:
        ui.notify(f"Desktop icon created: {shortcut.create()}", type="positive")
    except Exception as e:
        ui.notify(str(e), type="warning", multi_line=True)


def _toggle(lst: list, item, on: bool):
    if on and item not in lst:
        lst.append(item)
    if not on and item in lst:
        lst.remove(item)


def _model(s: Studio, attr: str, mid: str, changed) -> None:
    lst = getattr(s.r, attr)
    _toggle(lst, mid, mid not in lst)
    if attr == "models":
        add = registry.implied_models(s.cat, s.plan(), s.r.models)
        if add:
            s.r.models += add
            ui.notify(f"{', '.join(add)} added (needed by {mid} or by a ticked step).")
    changed()


def _load(s: Studio, path: str) -> None:
    try:
        s.r = Recipe.load(path)
        s.remember()
        ui.notify("Recipe loaded – the page reloads.", type="positive")
        ui.navigate.reload()
    except Exception as e:
        ui.notify(f"Cannot load: {e}", type="negative")


# ===================================================================== Results and Help
def _open(path: Path) -> None:
    """Opens a file or folder with the Windows default program (Explorer, browser, image viewer)."""
    import os
    import subprocess
    import sys
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))                            # noqa: S606
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as e:
        ui.notify(f"cannot open {path}: {e}", type="warning")


def _count(folder: Path, pat: str) -> int:
    try:
        return sum(1 for _ in folder.glob(pat))
    except OSError:
        return 0


def _extract_panel(s: Studio) -> None:
    """Results > Extract a period: figures and CSV files of any span of a finished run, nothing recomputed."""
    from .. import extract as ex
    ui.label("Run a long period once (for example the whole year); then choose any span inside it - a storm, a week, "
             "a few hours - and get its time-series figures and CSV files. Nothing is computed again: the files are "
             "read from the finished results and written to <results folder>\\EXTRACTS\\<start>_<end> - a new "
             "folder every time (the same span again gets _2, _3 ...), so earlier extracts are never replaced.").classes(
        "vs-hint")
    st = {"busy": False, "frac": 0.0, "msg": "", "lines": [], "seen": 0}
    with ui.row().classes("w-full items-end gap-3 mt-2"):
        src = ui.select({}, label="Finished results").props("outlined dense").classes("w-96").mark("ext_src")
        ui.button(icon="refresh", on_click=lambda: fill()).props("flat round").tooltip("look again")
    span = ui.label("").classes("text-sm text-gray-600").mark("ext_span")
    with ui.row().classes("w-full items-end gap-3"):
        a = ui.input("Start (UTC)", placeholder="2024-05-10 12:00").props("outlined dense").classes("w-56").mark(
            "ext_start")
        b = ui.input("End (UTC)", placeholder="2024-05-13 00:00").props("outlined dense").classes("w-56").mark(
            "ext_end")
        ui.label("YYYY-MM-DD or YYYY-MM-DD HH:MM; the end is not included").classes("text-xs text-gray-500")
    with ui.row().classes("w-full items-center gap-6"):
        f_fig = ui.checkbox("Time-series figures (FT1-FT4)", value=True)
        f_csv = ui.checkbox("Single CSV files", value=True)
        f_day = ui.checkbox("Copies of the daily product files", value=False)
        f_ana = ui.checkbox("Analyses of the span: per-day tables cut to the span (with their means), product vs GIM "
                            "(EX1), ROTI figures FR1-FR6", value=True).mark("ext_analyses")
    with ui.row().classes("w-full items-center gap-6"):
        sat = ui.toggle({"none": "No per-satellite CSV", "wide": "Satellites wide (VTEC M4)",
                         "long": "Satellites long (all columns)", "both": "Both"}, value="wide").props(
            "no-caps unelevated dense")
        tsc = ui.toggle({"UTC": "UTC", "GPST": "GPS time"}, value="UTC").props("no-caps unelevated dense")
    with ui.row().classes("items-center gap-3"):
        go = ui.button("Make the extract", icon="content_cut").props("unelevated no-caps").mark("ext_go")
        ext_stop = ui.button("Stop", icon="stop", on_click=lambda: st.get("cancel") and st["cancel"].set()).props(
            "flat no-caps color=negative").mark("ext_stop")                  # v0.22.13
        ext_stop.set_visibility(False)
        opn = ui.button("Open folder", icon="folder_open").props("flat no-caps")
        opn.set_visibility(False)
    bar = ui.linear_progress(value=0, show_value=False).props("rounded size=8px")
    bar.set_visibility(False)
    msg = ui.label("").classes("text-sm text-gray-600")
    log = ui.log(max_lines=200).classes("w-full h-36 text-xs")
    log.set_visibility(False)
    done_box = ui.column().classes("w-full gap-1 mt-2")

    def fill():
        runs = ex.finished_runs(s.r.output_root, s.r.site)
        src.options = {str(p): p.name for p in runs}
        src.update()
        if runs and src.value not in src.options:
            src.value = str(runs[0])
        if not runs:
            span.text = ("No finished results yet for this station: run 4 · VTEC products first - the extract "
                         "reads its FINAL product.")
        show_span()
        list_done()

    def show_span(*_):
        if not src.value:
            return
        try:
            s0, s1 = ex.span_of(Path(src.value))
            span.text = f"Product available {s0:%Y-%m-%d} to {s1 - timedelta(days=1):%Y-%m-%d} (UTC days)"
            if not a.value:
                a.value = f"{s0:%Y-%m-%d}"
            if not b.value:
                b.value = f"{min(s1, s0 + timedelta(days=3)):%Y-%m-%d}"
        except Exception as e:
            span.text = f"cannot read this results folder: {e}"
        list_done()

    def list_done():
        done_box.clear()
        if not src.value:
            return
        ex_dir = Path(src.value) / "EXTRACTS"
        items = sorted(ex_dir.glob("*_*"), reverse=True) if ex_dir.exists() else []
        with done_box:
            if items:
                ui.label("Extracts already made").classes("font-semibold text-sm")
            for p in items[:20]:
                with ui.row().classes("items-center gap-2"):
                    ui.icon("folder", size="18px").classes("text-primary")
                    ui.label(p.name).classes("text-sm font-mono")
                    ui.button("Open", on_click=lambda q=p: _open(q)).props("flat dense no-caps")

    src.on_value_change(show_span)

    async def run_it():
        if st["busy"] or not src.value:
            return
        import threading
        st.update(busy=True, frac=0.0, msg="starting", lines=[], seen=0, cancel=threading.Event())
        log.clear()
        log.set_visibility(True)
        bar.set_visibility(True)
        go.set_enabled(False)
        ext_stop.set_visibility(True)

        @stop_check(st["cancel"])
        def prog(f, m=""):
            st["frac"], st["msg"] = f, m

        @stop_check(st["cancel"])
        def say(line):
            st["lines"].append(line)
        try:
            out = await run.io_bound(ex.extract, src.value, a.value, b.value, f_fig.value, f_csv.value, sat.value,
                                     f_day.value, tsc.value, say, prog, st["cancel"], f_ana.value)
            st["msg"] = "done"
            opn.on_click(lambda: _open(out))
            opn.set_visibility(True)
            n_f = len(list((out / "FIGURES").glob("*.jpg"))) if (out / "FIGURES").exists() else 0
            n_c = len(list((out / "CSV").glob("*.csv*"))) if (out / "CSV").exists() else 0
            n_t = len(list((out / "TABLES").rglob("*.csv*"))) if (out / "TABLES").exists() else 0
            done_banner("Extract of a period", True, f"{n_f} figure files, {n_c} CSV files, {n_t} tables in {out}",
                        "", "", None)
        except StopRequested:
            st["msg"] = "stopped by you - the extract is not complete"
            st["lines"].append(st["msg"])
            ui.notify(st["msg"], type="warning")
        except Exception as e:
            st["msg"] = f"stopped: {type(e).__name__}: {e}"
            ui.notify(st["msg"], type="warning", multi_line=True)
        st["busy"] = False
        ext_stop.set_visibility(False)
        go.set_enabled(True)
        list_done()

    go.on_click(run_it)

    def tick():
        bar.value = st["frac"]
        msg.text = st["msg"]
        for ln in st["lines"][st["seen"]:]:
            log.push(ln)
        st["seen"] = len(st["lines"])
    ui.timer(0.5, tick)
    ui.timer(0.3, fill, once=True)


def _results_browser(s: Studio, wiz: dict) -> None:
    """Results in five tabs: reports and folders, figures, tables / CSV files, models, glossary of every ID."""
    from . import guide
    with ui.tabs().classes("w-full").props("align=left no-caps active-color=primary indicator-color=primary") as tabs:
        t_rep = ui.tab("Reports and folders", icon="folder_open")
        t_ext = ui.tab("Extract a period", icon="content_cut").mark("res_tab_ext")
        t_fig = ui.tab("Figures", icon="image").mark("res_tab_fig")
        t_tab = ui.tab("Tables and CSV files", icon="table_chart").mark("res_tab_tab")
        t_mod = ui.tab("Models", icon="functions").mark("res_tab_mod")
        t_glo = ui.tab("Glossary (all IDs)", icon="menu_book").mark("res_tab_glo")
    wiz["results_tabs"] = (tabs, t_ext)
    with ui.tab_panels(tabs, value=t_rep).classes("w-full bg-transparent"):
        with ui.tab_panel(t_rep).classes("p-0 pt-3"):
            _results(s, wiz)
        with ui.tab_panel(t_fig).classes("p-0 pt-3"):
            with ui.row().classes("w-full items-center gap-3"):
                f_layer = ui.select(["all", "Global data", "Station check", "VTEC products", "Storm"], value="all",
                                    label="Made by").props("outlined dense").classes("w-48")
                f_q = ui.input(placeholder="search ID or words, e.g. FO5, ROTI, storm").props(
                    "outlined dense clearable").classes("w-80")
                f_n = ui.label("").classes("text-sm text-gray-500")
            fig_grid = ui.element("div").classes("vs-figgrid w-full mt-2")
        with ui.tab_panel(t_tab).classes("p-0 pt-3"):
            t_q = ui.input(placeholder="search file name or words").props("outlined dense clearable").classes("w-80")
            tab_box = ui.column().classes("w-full gap-0 mt-2")
        with ui.tab_panel(t_mod).classes("p-0 pt-3"):
            with ui.column().classes("w-full gap-3"):
                ui.label("The models compute the same thing - vertical TEC above the station - in different ways. Each "
                         "chosen model is a set of columns in the product files.").classes("vs-hint")
                cols = {"M0": "vtec file: vtec_M0 (350 km shell) · veq file: veq_M0",
                        "M3": "vtec file: stec_M3, vtec_M3_mslm (+ _p350) · veq file: veq_M3_mslm (+ veq_M3_p350)",
                        "M4": "vtec file: stec_M4, vtec_M4_mslm (+ _p350) · veq file: veq_M4_mslm (+ veq_M4_p350) "
                              "- the recommended main product",
                        "E4": "FINAL/HIGHRATE: E4 every 30 s; single CSV files: *_E4_30s.csv; veq file: e4 at 5 min",
                        "mslm": "columns ending _mslm (CODE modified single layer, 506.7 km)",
                        "p350": "columns ending _p350 (thin shell at 350 km)"}
                for m in s.cat.models.get("vtec_models", []) + s.cat.models.get("geometries", []):
                    with ui.element("div").classes("vs-step w-full"):
                        with ui.row().classes("items-center gap-2"):
                            if m["id"] in guide.LOCKED_MODELS["models"] + guide.LOCKED_MODELS["geometries"]:
                                ui.icon("lock", size="16px").classes("text-gray-400")
                            ui.label(m["title"]).classes("font-semibold")
                        ui.label(m.get("what", "")).classes("text-sm text-gray-600")
                        ui.label("Where: " + cols.get(m["id"], "-")).classes("text-xs font-mono text-primary")
                ui.label("Every column of the product files is explained in FINAL/README_<SITE>_<year>_VTEC.txt.").classes(
                    "text-sm text-gray-600")
        with ui.tab_panel(t_glo).classes("p-0 pt-3"):
            g_q = ui.input(placeholder="search an ID or a word").props("outlined dense clearable").classes("w-80")
            rows_g = guide.glossary(s.cat)
            gtab = ui.table(columns=[{"name": "id", "label": "ID", "field": "id", "align": "left", "sortable": True},
                                     {"name": "layer", "label": "Step", "field": "layer", "align": "left",
                                      "sortable": True},
                                     {"name": "meaning", "label": "Meaning", "field": "meaning", "align": "left"}],
                            rows=rows_g, row_key="id", pagination=25).classes("w-full").props("dense wrap-cells")
            g_q.bind_value_to(gtab, "filter")
        with ui.tab_panel(t_ext).classes("p-0 pt-3"):
            _extract_panel(s)

    def year() -> int:
        try:
            return s.r.dates()[0].year
        except (ValueError, IndexError):
            return int(s.r.years[0]) if s.r.years else 2024

    def which(p: Path) -> str:
        parts = p.parts
        return ("Global data" if "_global" in parts else "Station check" if "_station" in parts else
                "Storm" if "STORM" in parts else "VTEC products")

    def ref_figs(*_):
        fig_grid.clear()
        if not s.r.output_root:
            return
        fs = guide.figure_files(Path(s.r.output_root), s.r.site, year())
        q = (f_q.value or "").lower()
        shown = 0
        with fig_grid:
            for f in fs:
                lay = which(f)
                fid, title = guide.fig_title(f.name, s.cat)
                if f_layer.value != "all" and lay != f_layer.value:
                    continue
                if q and q not in f"{fid} {title} {f.name}".lower():
                    continue
                shown += 1
                if shown > 120:
                    break
                with ui.element("div").classes("vs-fig"):        # v0.22.12: one large figure per row, in order
                    ui.image(_thumb(f, BIG)).classes("vs-figimg cursor-pointer").props("fit=contain").on(
                        "click", lambda f=f: _open(f))
                    with ui.row().classes("items-center gap-2 mt-1 no-wrap"):
                        ui.label(f"Figure {shown}").classes("vs-fignum")
                        ui.label(fid).classes("vs-pid")
                        ui.label(lay).classes("text-xs text-gray-500")
                    ui.label(title).classes("text-sm")
                    ui.label(str(f.parent)).classes("text-xs text-gray-400 break-all")
                    with ui.row().classes("gap-1"):
                        ui.button("Open", icon="open_in_new", on_click=lambda f=f: _open(f)).props("flat dense no-caps")
                        ui.button("Folder", icon="folder", on_click=lambda f=f: _open(f.parent)).props(
                            "flat dense no-caps")
        f_n.text = f"{shown} of {len(fs)} figures" + (" (first 120 shown)" if shown > 120 else "")

    def ref_tabs(*_):
        tab_box.clear()
        if not s.r.output_root:
            return
        q = (t_q.value or "").lower()
        fs = guide.table_files(Path(s.r.output_root), s.r.site, year())
        with tab_box:
            for f in fs[:400]:
                lay, what = guide.describe(f.name)
                lay = lay or which(f)
                if q and q not in f"{f.name} {what} {lay}".lower():
                    continue
                with ui.row().classes("vs-tabrow w-full items-center no-wrap gap-3"):
                    ui.icon("table_chart", size="18px").classes("text-primary")
                    with ui.column().classes("gap-0 grow"):
                        with ui.row().classes("items-center gap-2"):
                            ui.label(f.name).classes("font-mono text-sm")
                            ui.label(lay).classes("text-xs text-gray-500")
                        ui.label(what or "-").classes("text-sm text-gray-600")
                        ui.label(str(f.parent)).classes("text-xs text-gray-400 break-all")
                    ui.button("Open", on_click=lambda f=f: _open(f)).props("flat dense no-caps")
                    ui.button("Folder", on_click=lambda f=f: _open(f.parent)).props("flat dense no-caps")

    f_layer.on_value_change(ref_figs)
    f_q.on_value_change(ref_figs)
    t_q.on_value_change(ref_tabs)
    old_ref = wiz.get("results_refresh")

    def ref_all(*_):
        if old_ref:
            old_ref()
        ref_figs()
        ref_tabs()
    wiz["results_refresh"] = ref_all


BIG = (1800, 1800)          # v0.22.12: Results figures are shown one per row, large


def _thumb(f: Path, size: tuple = (640, 420)) -> Path:
    """A copy of a figure for the Results browser (kept in ~/.vtecstudio_thumbs, remade when the figure or the size
    changes). v0.22.12: the Figures tab asks for BIG copies (one figure per row)."""
    import hashlib
    d = Path.home() / ".vtecstudio_thumbs"
    try:
        st = f.stat()
        t = d / (hashlib.md5(f"{f}|{st.st_mtime_ns}|{size[0]}x{size[1]}".encode()).hexdigest() + ".jpg")
        if not t.exists():
            from PIL import Image
            d.mkdir(exist_ok=True)
            with Image.open(f) as im:
                im.thumbnail(size)
                im.convert("RGB").save(t, "JPEG", quality=82)
        return t
    except Exception:
        return f


def _results(s: Studio, wiz: dict) -> None:
    """One card per results folder (station, year, period [, name]); the shared cache; leftovers of old versions."""
    box = ui.column().classes("w-full gap-4")

    def confirm_delete(folder: Path):
        with ui.dialog() as dlg, ui.card():
            ui.label(f"Delete {folder.name}?").classes("text-lg font-semibold")
            ui.label("The product, figures, reports and run records of this folder are deleted. The shared daily "
                     "processing (cache) is kept, so running these days again is fast.").classes("vs-hint")
            with ui.row().classes("w-full justify-end"):
                ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
                ui.button("Delete", color="negative", on_click=lambda: (do_delete(folder), dlg.close())).props("no-caps")
        dlg.open()

    def do_delete(folder: Path):
        try:
            wsp.remove_tree(folder)
            ui.notify(f"{folder.name} deleted", type="positive")
        except OSError as e:
            ui.notify(f"cannot delete {folder}: {e} (a file open?)", type="warning", multi_line=True)
        show()

    view = {"all": False}

    def show():
        """v0.22.0: only the station of the project (1 Project) by default; other stations behind a switch."""
        box.clear()
        out = Path(s.r.output_root or ".")
        site = (s.r.site or "").upper()
        mine = lambda name: view["all"] or not site or name.upper().startswith(site + "_")     # noqa: E731
        every = sorted([p for p in out.glob("*_*_DOY*") if (p / "outputs").is_dir()],
                       key=lambda p: max([r.stat().st_mtime for r in (p / "runs").glob("*")] or [0]),
                       reverse=True) if out.exists() else []
        folders = [p for p in every if mine(p.name)]
        others = sorted({p.name.split("_")[0].upper() for p in every} |
                        ({p.name.upper() for p in (out / "_station").iterdir() if p.is_dir()}
                         if (out / "_station").is_dir() else set()) - ({site} if site else set()))
        with box:
            with ui.row().classes("w-full items-center"):
                ui.label("Results").classes("text-2xl font-semibold")
                ui.space()
                ui.button("Open results folder", icon="folder_open", on_click=lambda: _open(out)).props("flat no-caps")
                ui.button("Refresh", icon="refresh", on_click=show).props("flat no-caps")
            if site and others:
                with ui.row().classes("w-full items-center gap-2"):
                    ui.label((f"Showing every station: {site}, " + ", ".join(others)) if view["all"] else
                             f"Showing only {site} (the station of 1 Project). Other stations in this results folder: "
                             f"{', '.join(others)}.").classes("text-sm text-gray-600").mark("results_scope")

                    def _toggle(e):
                        view["all"] = bool(e.value)
                        show()
                    ui.switch("Show other stations too", value=view["all"], on_change=_toggle).props("dense").mark(
                        "results_all")
            ui.label("Where the results are: 2 · Global data and 3 · Station check each write one report (HTML, every table and figure) "
                     "- listed first; 4 · VTEC products writes one folder per station, year and period (and run name), listed "
                     "below; it always holds the result of the LAST run of those days, every run's settings and log "
                     "are kept in its runs list.").classes("vs-hint")
            years = {str(y) for y in (s.r.years or [])}
            reps = ([r for r in sorted(out.glob("_global/*/global_*_report.html"))
                     if view["all"] or not years or r.parent.name in years] +
                    [r for r in sorted(out.glob("_station/*/*/station_*_report.html")) if mine(r.parent.parent.name + "_")] +
                    [r for r in sorted(out.glob("*_*_DOY*/products_*_report.html")) if mine(r.parent.name)]
                    ) if out.exists() else []
            if reps:
                with ui.element("div").classes("vs-card"):
                    ui.label("Reports of 2 · Global data, 3 · Station check and 4 · VTEC products").classes(
                        "text-lg font-semibold")
                    for r in reps:
                        fd = r.parent / "FIGURES" if not r.name.startswith("products") else r.parent / "outputs" / "FIGURES"
                        figs = list(fd.glob("*.jpg")) if fd.exists() else []
                        with ui.row().classes("w-full items-center gap-3"):
                            ui.icon("public" if r.name.startswith("global") else "insights" if r.name.startswith(
                                "products") else "satellite_alt").classes(
                                "text-gray-500")
                            ui.label(r.stem.replace("_report", "").replace("_", " ")).classes("font-medium w-56")
                            ui.label(f"{len(figs)} figures  ·  updated "
                                     f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(r.stat().st_mtime))}").classes(
                                "text-sm text-gray-600")
                            ui.space()
                            ui.button("Open report", icon="open_in_new", on_click=lambda r=r: _open(r)).props(
                                "flat dense no-caps")
                            ui.button("Folder", icon="folder_open", on_click=lambda r=r: _open(r.parent)).props(
                                "flat dense no-caps")
            if not folders:
                with ui.element("div").classes("vs-card"):
                    ui.label(f"No VTEC-product results of {site} yet in {out}." if site and not view["all"] else
                             f"No results yet in {out}.").classes("vs-hint")
            for ws_ in folders:
                o = ws_ / "outputs"
                runs = sorted((ws_ / "runs").glob("*"), reverse=True) if (ws_ / "runs").exists() else []
                last = runs[0] if runs else None
                rec = None
                if last and (last / "recipe.json").exists():
                    try:
                        rec = Recipe.load(last / "recipe.json")
                    except Exception:
                        rec = None
                with ui.element("div").classes("vs-card"):
                    with ui.row().classes("w-full items-center gap-3"):
                        ui.icon("satellite_alt", size="26px").classes("text-primary")
                        ui.label(ws_.name.replace("_", "  ")).classes("text-xl font-semibold")
                        ui.space()
                        ui.button(icon="folder_open", on_click=lambda p=ws_: _open(p)).props("flat round").tooltip("Open")
                        ui.button(icon="delete_outline", on_click=lambda p=ws_: confirm_delete(p)).props(
                            "flat round color=negative").tooltip("Delete this results folder")
                    if rec is not None:
                        ui.label(f"last run {last.name[:8]} {last.name[9:11]}:{last.name[11:13]}  ·  models "
                                 f"{', '.join(rec.models)}  ·  geometries {', '.join(rec.geometries)}  ·  "
                                 f"{len(rec.figures)} plots ticked").classes("text-sm text-gray-600")
                    n_fin = _count(o / "FINAL", "*_veq.csv")
                    with ui.grid(columns=3).classes("w-full gap-3 mt-2"):
                        for title, icon, path, txt in (
                                ("VTEC product", "inventory_2", o / "FINAL",
                                 f"{n_fin} days · vtec + veq per day, README" +
                                 (" · E4 30-s" if (o / "FINAL" / "HIGHRATE").exists() else "")),
                                ("Figures", "insert_chart", o / "FIGURES", f"{len(figio.previews(o / 'FIGURES'))} figures"),
                                ("Reports (HTML)", "description", o / "logs",
                                 f"{_count(o / 'logs', '*.html')} reports: every table and figure")):
                            with ui.element("div").classes("vs-step cursor-pointer").on(
                                    "click", lambda p=path: _open(p) if p.exists() else ui.notify("not created yet")):
                                with ui.row().classes("items-center gap-2"):
                                    ui.icon(icon, size="22px").classes("text-primary")
                                    ui.label(title).classes("font-medium")
                                ui.label(txt).classes("text-sm text-gray-600")
                    reps = sorted((o / "logs").glob("*.html")) if (o / "logs").exists() else []
                    if reps:
                        with ui.row().classes("gap-2 mt-2"):
                            for r in reps:
                                ui.button(r.stem.replace("_log", ""), icon="open_in_new",
                                          on_click=lambda r=r: _open(r)).props("flat dense no-caps")
                    figs = figio.previews(o / "FIGURES")
                    if figs:
                        from . import guide
                        with ui.element("div").classes("vs-figgrid mt-2"):   # v0.22.12: one large figure per row
                            for k, f in enumerate(figs[:40], 1):
                                fid, title = guide.fig_title(f.name, s.cat)
                                with ui.element("div").classes("vs-fig"):
                                    ui.image(img_url(f)).classes("vs-figimg rounded-lg cursor-pointer").props(
                                        "fit=contain").on("click", lambda f=f: _open(f))
                                    with ui.row().classes("items-center gap-2 mt-1 no-wrap"):
                                        ui.label(f"Figure {k}").classes("vs-fignum")
                                        ui.label(fid).classes("vs-pid")
                                        ui.label(f.stem.split("_P")[0]).classes("text-xs text-gray-600")
                                    ui.label(title).classes("vs-figcap")
                    if runs:
                        with ui.expansion(f"Runs of this folder ({len(runs)})", icon="history").classes("w-full"):
                            for rd in runs[:30]:
                                log = rd / "run_log.txt"
                                txt = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
                                errs = txt.count("ERROR")
                                with ui.expansion(rd.name.replace("_", "  ") + ("" if not errs else f"  ·  {errs} errors"),
                                                  icon="task_alt" if not errs else "report").classes("w-full"):
                                    ui.button("Open run folder", icon="folder_open",
                                              on_click=lambda rd=rd: _open(rd)).props("flat dense no-caps")
                                    if (rd / "plan.txt").exists():
                                        ui.code((rd / "plan.txt").read_text(encoding="utf-8")).classes("w-full")
                                    ui.code(txt[-8000:] or "(no log)").classes("w-full")
            caches = [c for c in sorted((out / wsp.CACHE_DIR).glob("*_*")) if mine(c.name)] \
                if (out / wsp.CACHE_DIR).exists() else []
            for c in caches:
                n_days = _count(c / "outputs" / "P3_01" / "days", "veq_*.csv")
                with ui.element("div").classes("vs-card"):
                    with ui.row().classes("w-full items-center gap-3"):
                        ui.icon("cached", size="24px").classes("text-gray-500")
                        ui.label(f"Shared daily processing {c.name.replace('_', ' ')}").classes("font-semibold")
                        ui.space()
                        ui.button(icon="folder_open", on_click=lambda p=c: _open(p)).props("flat round")
                    ui.label(f"{n_days} days processed (M0 + M3) + navigation tables. Used by every results folder "
                             "of this station and year; a day is reused only when its inputs and settings are the "
                             "same. Deleting it only costs time (about 40 s per day).").classes("vs-hint")
            old = [p for p in (out / "runs", *(out.glob("*_[12][0-9][0-9][0-9]")), *(out.glob("[12][0-9][0-9][0-9]")))
                   if p.is_dir()] if out.exists() else []
            if old:
                with ui.element("div").classes("vs-card"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("cleaning_services", size="22px").classes("text-amber-700")
                        ui.label("Left over from earlier versions - safe to delete").classes("font-semibold")
                    for p in old:
                        with ui.row().classes("items-center gap-2"):
                            ui.label(str(p)).classes("text-sm")
                            ui.button(icon="folder_open", on_click=lambda p=p: _open(p)).props("flat round dense")
                    ui.label("Their daily processing was moved to the cache the first time v0.4 ran (if it could). "
                             "Close Explorer windows on them, then delete them in Explorer.").classes("vs-hint")
    wiz["results_refresh"] = show
    show()


def _help(s: Studio) -> None:
    pages = helpdoc.pages(s.cat, s.r)
    with ui.row().classes("w-full items-center gap-3"):
        ui.icon("help_outline", size="30px").classes("text-primary")
        ui.label("Help").classes("text-2xl font-semibold")
    with ui.element("div").classes("vs-card p-0"):
        with ui.tabs().props("align=left no-caps dense").classes("text-primary") as tabs:
            tl = {name: ui.tab(name) for name in pages}
        ui.separator()
        with ui.tab_panels(tabs, value=tl["Quick start"]).classes("w-full"):
            for name, md in pages.items():
                with ui.tab_panel(tl[name]):
                    if name == "Plots: files and data":            # v0.22.0: read again from the project's folder
                        def _refresh_plots(el=None):
                            from . import helpfigs
                            plots_md.content = helpfigs.markdown_figures(s.cat, s.r)
                        ui.button("Refresh (read the figure folders again)", icon="refresh",
                                  on_click=lambda: _refresh_plots()).props("flat no-caps dense").mark("help_plots_refresh")
                        plots_md = ui.markdown(md, extras=["tables", "fenced-code-blocks"], sanitize=False).classes(
                            "vs-help w-full").mark("help_plots")
                        continue
                    # generated by the program (typeset equations are inline images): no user content to sanitize
                    ui.markdown(md, extras=["tables", "fenced-code-blocks"], sanitize=False).classes("vs-help w-full")
