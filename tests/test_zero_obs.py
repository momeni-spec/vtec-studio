"""v0.21.10: an observation written as 0.000 is missing, not a value (RINEX 3.05 sect. 5.1: "Missing observations are
written as 0.0 or blanks"). TRO1 2024 real-time stream files (gl_Rinex) write L2 = C2W = S2W = 0.000 when L2 is not
tracked; read as values they made 352 days of the year impossible (VEq -5e7 TECU). Real excerpt: TRO1 DOY 077,
01:30-01:50, G and R only (G04 L2 lost at 01:41:30-01:42:00)."""
from pathlib import Path

import numpy as np
import pandas as pd

from vtecstudio import legacy

DATA = Path(__file__).parent / "data" / "TRO100NOR_S_20240770000_01D_30S_MO_0130-0150.rnx.gz"
C = 299792458.0


def test_zero_to_nan_unit():
    df = pd.DataFrame({"sv": ["G04"] * 3, "L1": [1.2e8, 1.2e8, 1.2e8], "L2": [9e7, 0.0, 9e7], "P2": [2e7, 0.0, 2e7],
                       "S2": [20.0, 0.0, 21.0], "LLI_L2": [0, -1, 0]})
    out, n = legacy.zero_to_nan(df)
    assert n == 3 and out.L2.isna().tolist() == [False, True, False] and out.LLI_L2.tolist() == [0, -1, 0]


def test_tro1_stream_file_zeros_are_missing(tmp_path):
    (dc,) = legacy.load("day_chain")
    legacy.enable_rinex3(dc, None)
    df, info = dc.decode(DATA)
    assert info.get("zero_obs_as_missing", 0) > 0
    g = df[df.sv == "G04"].sort_values("t")
    t = pd.to_datetime(g.epoch)
    lost = g[(t >= "2024-03-17 01:41:30") & (t <= "2024-03-17 01:42:00")]
    assert len(lost) == 2 and lost.L2.isna().all() and lost.P2.isna().all()
    ok = df[df.sys == "G"].dropna(subset=["L1", "L2"]).sort_values(["sv", "t"])
    gf = C / 1575.42e6 * ok.L1 - C / 1227.6e6 * ok.L2
    jump = gf.groupby(ok.sv).diff().abs()
    assert jump.max() < 1e3                    # before the fix: 2.5e7 m (L2 = 0 read as a value)
    assert not (df[["L1", "L2", "C1", "P2"]] == 0).any().any()
