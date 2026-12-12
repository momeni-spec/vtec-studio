"""pandas 3 (copy-on-write) on the user's computer: the original cells write into arrays from to_numpy() / .values
(e.g. the DDM gap filling of P3_03_C6, 'assignment destination is read-only'). The prelude makes them writable.
Checked against pandas 2.3.3: every layer-3 table of POTS DOY 063+077 identical (DDM included)."""
import subprocess
import sys

from vtecstudio import envinfo
from vtecstudio.steps.cells import PRELUDE


def test_prelude_makes_arrays_writable():
    code = PRELUDE + """
import pandas as pd, numpy as np
s = pd.Series([1.0, np.nan, 3.0]).interpolate()
x = s.to_numpy(); x[0:2] = 7.0
v = pd.DataFrame({"a": [1.0, 2.0]}).values; v[0, 0] = 5.0
w = s.values; w[0] = 9.0
print("ok", x.tolist(), v[0, 0], w[0])
"""
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    assert "ok [7.0, 7.0, 3.0] 5.0 9.0" in r.stdout


def test_versions_line():
    s = envinfo.line()
    assert s.startswith("versions: VTEC Studio") and "pandas " in s and "numpy " in s
