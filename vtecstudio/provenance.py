"""Data source on every figure: which data file(s) a figure was drawn from.

Every figure the program saves gets, above its title, one small line
    Data: <folder relative to the results folder>\\<file>.csv   (or '<pattern> (n daily files)')
and next to the figure a text file <figure>_data.txt with the full paths of every data file the step had read and
written up to that figure - so the figure can be redrawn with one's own scripts.

How the file is found: while a step runs, every table it reads or writes (pandas read_csv / read_parquet / to_csv /
to_parquet) is noted. A figure shows the tables written since the previous figure; if none, those read since then;
if none, the last ones of the step. The full list is always in the _data.txt file.

The same code (SRC) runs in the program and in every cell process (figio.PRELUDE).
"""
from __future__ import annotations

SRC = r'''
import os as _po, re as _pre, threading as _pth, time as _ptime
from pathlib import Path as _PP
import pandas as _ppd
from matplotlib.figure import Figure as _PF
_pl = _pth.local()
_PEXT = (".csv", ".csv.gz", ".parquet", ".txt", ".dat")

def _pev():
    if not hasattr(_pl, "ev"):
        _pl.ev, _pl.mark, _pl.figs = [], 0, {}
    return _pl

def _pnote(path, mode):
    try:
        p = str(path)
    except Exception:
        return
    if not isinstance(path, (str, _PP)) or not p.lower().endswith(_PEXT):
        return
    _pev().ev.append((_po.path.abspath(p), mode))

def _pwrap_read(f):
    def g(*a, **k):
        _pnote(a[0] if a else k.get("filepath_or_buffer", k.get("path")), "r")
        return f(*a, **k)
    g.__wrapped__ = f
    return g

def _pwrap_write(f):
    def g(self, *a, **k):
        r = f(self, *a, **k)
        path = a[0] if a else k.get("path_or_buf", k.get("path"))
        if path is not None:
            _pnote(path, "w")
        return r
    g.__wrapped__ = f
    return g

if not getattr(_ppd, "_vtec_prov", False):
    _ppd.read_csv = _pwrap_read(_ppd.read_csv)
    _ppd.read_parquet = _pwrap_read(_ppd.read_parquet)
    _ppd.DataFrame.to_csv = _pwrap_write(_ppd.DataFrame.to_csv)
    _ppd.DataFrame.to_parquet = _pwrap_write(_ppd.DataFrame.to_parquet)
    _ppd._vtec_prov = True

def _pgroup(paths):
    """[(folder, name or pattern, count)] - daily files folded into one pattern."""
    seen, out = {}, []
    for p in paths:
        d, n = _po.path.split(p)
        key = (d, _pre.sub(r"\d{3,}", "*", n))
        if key not in seen:
            seen[key] = [n]
            out.append(key)
        elif n not in seen[key]:
            seen[key].append(n)
    return [(d, seen[(d, k)][0] if len(seen[(d, k)]) == 1 else k, len(seen[(d, k)])) for d, k in out]

def _prel(d):
    root = _po.environ.get("VTEC_RESULTS_ROOT", "")
    try:
        if root and _po.path.commonpath([_po.path.abspath(root), d]) == _po.path.abspath(root):
            return _po.path.relpath(d, _po.path.abspath(root))
    except ValueError:
        pass
    return d

def _pline(paths):
    g = _pgroup(paths)
    parts = []
    for d, n, c in g[:3]:
        parts.append(_po.path.join(_prel(d), n) + (f"  ({c} files)" if c > 1 else ""))
    more = f"  + {len(g) - 3} more (see _data.txt)" if len(g) > 3 else ""
    return "Data: " + ";  ".join(parts) + more

_psave0 = _PF.savefig
def _psave(self, fname, *a, **k):
    st = _pev()
    is_file = isinstance(fname, (str, _PP))
    if id(self) not in st.figs:
        new = st.ev[st.mark:]
        w = [p for p, m in new if m == "w"]
        r = [p for p, m in new if m == "r"]
        if not w and not r:
            w = [p for p, m in st.ev if m == "w"][-2:]
            r = [p for p, m in st.ev if m == "r"][-2:]
        show = list(dict.fromkeys(w + r))
        st.figs[id(self)] = show
        st.mark = len(st.ev)
        if show and not getattr(self, "_vtec_src", None):
            try:
                _x, _y = 0.005, 0.999                      # fallback: the top of the figure
                try:                       # above everything already drawn (titles, legends outside the axes)
                    _bb = self.get_tightbbox(self.canvas.get_renderer())
                    _y = _bb.y1 / self.get_figheight() + 0.004     # v0.21.18 (M7): just above the drawn content, no empty band
                    _x = min(0.005, _bb.x0 / self.get_figwidth())
                except Exception:
                    pass
                _txt, _w = _pline(show), max(40, int(self.get_figwidth() * 72 / (6.5 * 0.62)))
                _rows, _cur = [], ""
                for _part in _txt.split(";  "):         # wrapped to the figure width (never widens the figure)
                    _cur = _part if not _cur else (_cur + ";  " + _part if len(_cur) + 3 + len(_part) <= _w
                                                   else (_rows.append(_cur) or _part))
                _rows.append(_cur)
                self._vtec_src = self.text(_x, _y, "\n".join(_rows), ha="left", va="bottom", fontsize=6.5,
                                           color="0.35", transform=self.transFigure, family="monospace")
            except Exception:
                pass
    r_ = _psave0(self, fname, *a, **k)
    if is_file:
        try:
            stem = _po.path.splitext(str(fname))[0]
            allp = []
            for p, m in st.ev:
                if (p, m) not in allp:
                    allp.append((p, m))
            lines = ["Data of the figure " + _po.path.basename(str(fname)), "",
                     "shown on the figure (written or read just before it):"]
            lines += ["  " + p for p in st.figs.get(id(self), [])]
            lines += ["", "every table written by this step so far:"] + ["  " + p for p, m in allp if m == "w"]
            lines += ["", "every table read by this step so far:"] + ["  " + p for p, m in allp if m == "r"]
            with open(stem + "_data.txt", "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        except Exception:
            pass
    return r_
if not getattr(_PF, "_vtec_prov", False):
    _PF.savefig = _psave
    _PF._vtec_prov = True

def vtec_prov_reset():
    """Start a new step: forget the files of the previous one (this thread)."""
    _pl.ev, _pl.mark, _pl.figs = [], 0, {}
'''

_ns: dict = {}


def install() -> None:
    """Patch pandas and matplotlib in this process (once)."""
    if not _ns:
        exec(SRC, _ns)


def reset() -> None:
    """A new step starts in this thread."""
    install()
    _ns["vtec_prov_reset"]()
