# htmllog.py — tiny HTML log for the COTE PyTECGg notebooks.
# One section per cell; re-running a cell REPLACES its section (no duplicates).
# Saved after every call to <logdir>/<notebook>_log.html  (+ a .json store,
# so the log survives a kernel restart).
import json, html, io, base64, datetime
from pathlib import Path

_CSS = """body{font-family:Segoe UI,Arial,sans-serif;max-width:1200px;margin:20px auto;color:#222}
h1{border-bottom:2px solid #446}h2{background:#eef;padding:6px;margin-top:30px}
.t{border-collapse:collapse;font-size:12px}.t td,.t th{border:1px solid #ccc;padding:2px 6px}
.t th{background:#f3f3f3}.n{padding:6px;margin:6px 0;border-left:5px solid}
.info{border-color:#46a;background:#f2f6ff}.ok{border-color:#2a2;background:#f0fff0}
.warn{border-color:#d90;background:#fff8e6}.bad{border-color:#c22;background:#fff0f0}
.small{color:#777;font-size:11px}pre{background:#f7f7f7;padding:6px;font-size:12px}"""

def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

class HtmlLog:
    def __init__(self, logdir, notebook, reset=False):
        self.dir = Path(logdir); self.dir.mkdir(parents=True, exist_ok=True)
        self.nb = notebook
        self.html_path = self.dir / f"{notebook}_log.html"
        self.json_path = self.dir / f"{notebook}_log.json"
        self.cells, self.cur = {}, None
        if self.json_path.exists() and not reset:
            self.cells = json.loads(self.json_path.read_text(encoding="utf-8"))

    # start (or restart) the section of cell n
    def cell(self, n, title):
        self.cur = f"{int(n):02d}"
        self.cells[self.cur] = {"title": title, "time": _now(), "items": []}
        print(f"=== Cell {int(n)}: {title} ===")
        self._save()

    def _add(self, kind, content):
        if self.cur is None:
            raise RuntimeError("call log.cell(n, title) first")
        self.cells[self.cur]["items"].append([kind, content]); self._save()

    def text(self, *lines):                      # plain text (also printed)
        for s in lines:
            print(s); self._add("p", html.escape(str(s)))

    def note(self, msg, level="info"):           # coloured box: info / ok / warn / bad
        print(f"[{level.upper()}] {msg}")
        self._add("note", [level, html.escape(str(msg))])

    def pre(self, s):                            # fixed-width block (e.g. raw file lines)
        print(s); self._add("pre", html.escape(str(s)))

    def table(self, df, title=None, max_rows=100, index=False):
        n = len(df); shown = df.head(max_rows)
        try:
            from IPython.display import display; display(shown)
        except Exception:
            print(shown.to_string())
        h = (f"<b>{html.escape(title)}</b><br>" if title else "")
        h += shown.to_html(index=index, border=0, classes="t", na_rep="")
        if n > max_rows:
            h += f'<div class="small">showing first {max_rows} of {n} rows</div>'
        self._add("raw", h)

    def fig(self, fig, title=None, dpi=110):     # embed a matplotlib figure
        buf = io.BytesIO(); fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
        b64 = base64.b64encode(buf.getvalue()).decode()
        h = (f"<b>{html.escape(title)}</b><br>" if title else "") + f'<img src="data:image/png;base64,{b64}">'
        self._add("raw", h)

    def _save(self):
        self.json_path.write_text(json.dumps(self.cells), encoding="utf-8")
        out = [f"<html><head><meta charset='utf-8'><title>{self.nb}</title><style>{_CSS}</style></head><body>",
               f"<h1>{self.nb} — log</h1><div class='small'>saved {_now()}</div>"]
        for k in sorted(self.cells):
            c = self.cells[k]
            out.append(f"<h2>Cell {int(k)} — {html.escape(c['title'])} <span class='small'>({c['time']})</span></h2>")
            for kind, x in c["items"]:
                if kind == "p":      out.append(f"<p>{x}</p>")
                elif kind == "pre":  out.append(f"<pre>{x}</pre>")
                elif kind == "note": out.append(f"<div class='n {x[0]}'>{x[1]}</div>")
                else:                out.append(x)
        out.append("</body></html>")
        self.html_path.write_text("\n".join(out), encoding="utf-8")
