"""Catalogue of steps, figures and models, plus the plug-in mechanism.

Metadata lives in YAML (vtecstudio/catalog/*.yaml and plugins/*.yaml); the code that runs a step is a Python function
registered with @implements("<step id>") in vtecstudio/steps/*.py or plugins/*.py. A step without code is listed in
the program but reported as "not wired yet" when run.
"""
from __future__ import annotations

import importlib
import importlib.util
import pkgutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent
CATALOG = PKG / "catalog"
PLUGINS = ROOT / "plugins"

_IMPL: dict[str, Callable] = {}


class NotAvailable(Exception):
    """A step that cannot run for these data (e.g. a COTE-only cell on a RINEX 3 station): reported, not an error."""


def implements(step_id: str):
    """Decorator: register the function that runs a step. Signature fn(ctx) -> dict (summary values)."""
    def deco(fn: Callable) -> Callable:
        _IMPL[step_id] = fn
        return fn
    return deco


@dataclass
class Figure:
    id: str
    title: str
    step: str


@dataclass
class Step:
    id: str
    phase: str
    title: str
    what: str = ""
    kind: str = "analysis"
    required: bool = False
    depends_on: list[str] = field(default_factory=list)
    after: list[str] = field(default_factory=list)      # run after these steps WHEN they are in the plan (not added)
    needs_data: list[str] = field(default_factory=list)
    needs_model: list[str] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)
    minutes_per_day: float = 0.0
    options: list[dict] = field(default_factory=list)   # {name, label, type: choice|folder|file|bool|text, default, choices, help}
    cell: str = ""                                      # "<notebook>#<index>": run the original notebook cell
    moved: str = ""                                     # done elsewhere now (layer 2): not offered, never run here
    source: str = "catalog"

    def option_defaults(self) -> dict:
        return {o["name"]: o.get("default") for o in self.options}

    @property
    def run(self) -> Callable | None:
        if self.id in _IMPL:
            return _IMPL[self.id]
        if self.cell:
            from .steps.cells import make_runner
            return make_runner(self)
        return None


@dataclass
class Catalog:
    phases: dict[str, str]
    steps: dict[str, Step]
    models: dict

    @property
    def figures(self) -> dict[str, Figure]:
        return {f.id: f for s in self.steps.values() for f in s.figures}

    def ordered(self) -> list[Step]:
        order = list(self.phases)
        return sorted(self.steps.values(), key=lambda s: (order.index(s.phase) if s.phase in order else 99,
                                                          list(self.steps).index(s.id)))


def _steps_from_yaml(path: Path, source: str) -> tuple[dict, list[Step]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = []
    for d in data.get("steps", []):
        figs = [Figure(id=f["id"], title=f["title"], step=d["id"]) for f in d.get("figures", [])]
        kw = {k: v for k, v in d.items() if k != "figures"}
        out.append(Step(figures=figs, source=source, **kw))
    return data.get("phases", {}), out


def _import_python(folder: Path, package: str | None):
    """Imports every module so that their @implements decorators register."""
    if package:
        for m in pkgutil.iter_modules([str(folder)]):
            importlib.import_module(f"{package}.{m.name}")
        return
    for p in sorted(folder.glob("*.py")):
        if p.name.startswith("_"):
            continue
        spec = importlib.util.spec_from_file_location(f"vtec_plugin_{p.stem}", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)


def load(plugins: Path | None = PLUGINS) -> Catalog:
    phases, steps = _steps_from_yaml(CATALOG / "steps.yaml", "catalog")
    if plugins and plugins.exists():
        for p in sorted(plugins.glob("*.yaml")):
            ph, st = _steps_from_yaml(p, f"plugin {p.name}")
            phases.update({k: v for k, v in ph.items() if k not in phases})
            steps += st
    _import_python(PKG / "steps", "vtecstudio.steps")
    if plugins and plugins.exists():
        _import_python(plugins, None)
    models = yaml.safe_load((CATALOG / "models.yaml").read_text(encoding="utf-8"))
    by_id: dict[str, Step] = {}
    for s in steps:
        by_id[s.id] = s                      # a plug-in with an existing id replaces the catalogue entry
    for s in by_id.values():
        bad = [d for d in s.depends_on if d not in by_id]
        if bad:
            raise ValueError(f"step {s.id}: unknown dependency {bad}")
    return Catalog(phases=phases, steps=by_id, models=models)


def resolve(cat: Catalog, selected: list[str], models: list[str]) -> list[str]:
    """Selected steps + required steps + model-driven steps + all their dependencies, in pipeline order.
    Steps that need a model which is not chosen are dropped."""
    selected = [x for x in selected if not (x in cat.steps and cat.steps[x].moved)]
    want = set(selected) | {s.id for s in cat.steps.values() if s.required}
    want |= {s.id for s in cat.steps.values() if s.needs_model and set(s.needs_model) & set(models)}
    want = {w for w in want if not cat.steps[w].needs_model or set(cat.steps[w].needs_model) & set(models)}
    stack = list(want)
    while stack:
        for d in cat.steps[stack.pop()].depends_on:
            if d not in want:
                want.add(d)
                stack.append(d)
    # pipeline order, but every step after the steps it reads (e.g. the P3_02 validation figures read FINAL)
    rank = {s.id: i for i, s in enumerate(cat.ordered())}
    out: list[str] = []
    left = sorted(want, key=rank.get)
    while left:
        nxt = next((w for w in left if all(d in out or d not in want
                                           for d in cat.steps[w].depends_on + cat.steps[w].after)), left[0])
        out.append(nxt)
        left.remove(nxt)
    return out


def implied_models(cat: Catalog, plan: list[str], models: list[str]) -> list[str]:
    """Models that must be added because a planned step needs one (e.g. an analysis that depends on M4)."""
    add = []
    for sid in plan:
        need = cat.steps[sid].needs_model
        if need and not set(need) & (set(models) | set(add)):
            add.append(need[0])
    reqs = {m["id"]: m.get("requires", []) for m in cat.models.get("vtec_models", [])}
    for m in list(models) + add:
        add += [r for r in reqs.get(m, []) if r not in models and r not in add]
    return add
