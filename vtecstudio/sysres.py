"""Memory of this computer and of the running steps; measured run times (v0.22.3).

- ram()                       total and free RAM (MB) of this computer
- rss_mb(pid=None)            memory now in use by a process (this one by default), MB
- Sampler                     background thread: peak memory of this process and of one child process during a step
- out_of_memory(text)         does an error / log line say the computer ran out of memory?
- record(...) / estimate(...) measured seconds per day and peak memory of every step on this computer, kept in
                              <results>/History_settings/step_stats.json, used for the estimate next to every Run button

Nothing here needs a library outside Python (Windows: kernel32 through ctypes; Linux / macOS: /proc or resource).
Found 12 Dec 2026 (ONS1 2024 on the second PC): M4 (P3_02_C2) stopped with MemoryError for arrays of 5-11 MB - the
computer itself had no free RAM left - and the run gave no warning before or after.
"""
from __future__ import annotations

import json
import os
import platform
import re
import sys
import threading
import time
from pathlib import Path

WIN = sys.platform.startswith("win")
OOM_RE = re.compile(r"MemoryError|out of memory|Unable to allocate|std::bad_alloc|cannot allocate memory", re.I)
OOM_CODES = {3221225477, -1073741819, 3221225495, -1073741801, -9, 137}   # access violation / no memory / killed


# ===================================================================== RAM of the computer and of processes
def ram() -> dict:
    """{'total_mb', 'free_mb'} of this computer (NaN-free: 0 when unknown)."""
    try:
        if WIN:
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return {"total_mb": m.ullTotalPhys / 2**20, "free_mb": m.ullAvailPhys / 2**20}
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, _, v = line.partition(":")
            info[k] = float(v.split()[0]) / 1024.0
        return {"total_mb": info.get("MemTotal", 0.0), "free_mb": info.get("MemAvailable", info.get("MemFree", 0.0))}
    except Exception:                                              # noqa: BLE001 - information only
        return {"total_mb": 0.0, "free_mb": 0.0}


def _win_mem(pid: int) -> tuple[float, float]:
    """(working set now, peak working set) of a Windows process, MB."""
    import ctypes
    from ctypes import wintypes

    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000 | 0x0400 | 0x0010, False, int(pid))
    if not h:
        return 0.0, 0.0
    try:
        c = PMC()
        c.cb = ctypes.sizeof(PMC)
        if not k32.K32GetProcessMemoryInfo(h, ctypes.byref(c), c.cb):
            return 0.0, 0.0
        return c.WorkingSetSize / 2**20, c.PeakWorkingSetSize / 2**20
    finally:
        k32.CloseHandle(h)


def rss_mb(pid: int | None = None) -> float:
    """Memory in use now by a process (MB); 0 when unknown."""
    pid = os.getpid() if pid is None else int(pid)
    try:
        if WIN:
            return _win_mem(pid)[0]
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return float(line.split()[1]) / 1024.0
    except Exception:                                              # noqa: BLE001
        pass
    return 0.0


class Sampler:
    """Peak memory while a step runs: this process (the program, its threads) + the child process of an original
    cell, sampled every `every` s. peak_mb = peak of this process + peak of the child (both measured)."""

    def __init__(self, every: float = 1.0):
        self.every, self.own, self.child, self.pid = every, 0.0, 0.0, None
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> "Sampler":
        self.own = rss_mb()
        self._t.start()
        return self

    def watch(self, pid: int | None) -> None:
        self.pid = pid

    def _loop(self):
        while not self._stop.wait(self.every):
            self.own = max(self.own, rss_mb())
            if self.pid:
                self.child = max(self.child, rss_mb(self.pid))

    def child_done(self, pid: int) -> None:
        """Last look at a child that is ending (Windows keeps its peak working set while the handle is open)."""
        if WIN:
            try:
                self.child = max(self.child, _win_mem(pid)[1])
            except Exception:                                      # noqa: BLE001
                pass
        self.pid = None

    def stop(self) -> float:
        self._stop.set()
        return self.peak_mb

    @property
    def peak_mb(self) -> float:
        return round(self.own + self.child, 0)


def out_of_memory(text: str = "") -> bool:
    """Does an error or a log line say that the computer ran out of memory?"""
    return bool(OOM_RE.search(text or ""))


def ram_line() -> str:
    r = ram()
    if not r["total_mb"]:
        return "RAM of this computer: unknown"
    return f"RAM of this computer: {r['total_mb'] / 1024:.1f} GB, free now {r['free_mb'] / 1024:.1f} GB"


# ===================================================================== measured times and memory per step
def host() -> str:
    return platform.node() or "this computer"


def stats_file(out_root) -> Path:
    return Path(out_root or ".").expanduser() / "History_settings" / "step_stats.json"


def _read(out_root) -> dict:
    try:
        return json.loads(stats_file(out_root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def record(out_root, key: str, days: int, seconds: float, peak_mb: float, site: str = "") -> None:
    """Keeps the last 12 measurements of one step (or page: 'global', 'station', 'storm') on this computer."""
    if not out_root or seconds <= 0:
        return
    d = _read(out_root)
    lst = d.setdefault(host(), {}).setdefault(key, [])
    lst.append({"time": time.strftime("%Y-%m-%d %H:%M"), "site": site, "days": int(max(0, days)),
                "seconds": round(float(seconds), 1), "peak_mb": round(float(peak_mb or 0.0), 0)})
    del lst[:-12]
    try:
        f = stats_file(out_root)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(d, indent=1), encoding="utf-8")
    except OSError:
        pass


def measured(out_root, key: str) -> dict | None:
    """{'sec_per_day', 'peak_mb', 'n', 'here'} from earlier runs (this computer first, then any), or None."""
    d = _read(out_root)
    for here, rows in ((True, d.get(host(), {}).get(key, [])),
                       (False, [r for h, v in d.items() if h != host() for r in v.get(key, [])])):
        rows = [r for r in rows if r.get("seconds", 0) > 0]
        if not rows:
            continue
        per = sorted(r["seconds"] / max(1, r["days"]) for r in rows if r.get("days", 0) >= 1)
        peak = max((r.get("peak_mb", 0) for r in rows), default=0)
        return {"sec_per_day": per[len(per) // 2] if per else None, "seconds": sorted(r["seconds"] for r in rows)[len(rows) // 2],
                "peak_mb": peak or None, "n": len(rows), "here": here}
    return None


def fmt_minutes(m: float) -> str:
    if m < 1:
        return "< 1 min"
    if m < 90:
        return f"{m:.0f} min"
    return f"{int(m // 60)} h {int(round(m % 60)):02d} min"


def estimate_line(minutes: float | None, peak_mb: float | None, measured_here: bool) -> tuple[str, bool]:
    """(text, warn): the bold line next to a Run button. warn = the RAM needed is more than the RAM free now."""
    r = ram()
    t = "time ≈ " + (fmt_minutes(minutes) if minutes is not None else "?")
    if peak_mb:
        t += f" · RAM ≈ {peak_mb / 1024:.1f} GB"
    else:
        t += " · RAM: measured after the first run on this computer"
    if r["total_mb"]:
        t += f" (this computer: {r['total_mb'] / 1024:.0f} GB, {r['free_mb'] / 1024:.1f} GB free)"
    if not measured_here:
        t += " · rough (not yet measured on this computer)"
    warn = bool(peak_mb and r["free_mb"] and peak_mb > 0.9 * r["free_mb"])
    if warn:
        t += " - NOT ENOUGH FREE RAM: close other programs first"
    return t, warn
