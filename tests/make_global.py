"""Test data for layer 1 (global products): make(folder) writes, under folder,
  NAV_2024/   the real IGS BRDC mixed navigation file of 2024 DOY 077 (GPS + GLONASS records only; tests/data)
  GIM_2024/   synthetic CODE IONEX DOY 076-078 (tests/make_gim.py)
  GIM_IGS/    the DOY 077 map again, named as an IGS file (second centre in its own folder)
  DCB/        CODE monthly P1P2 DCB of March 2024 (real file) and P1C1 (synthetic, satellites + 2 stations)
  OSB/        CODE daily Bias-SINEX OSB of DOY 077 (real file, trimmed to the satellites, POTS, ABMF, 20 phase lines)
  igs_satellite_metadata.snx   synthetic IGS satellite metadata (identifier, PRN, GLONASS channel blocks)
The synthetic values are made so that the tests can check the arithmetic: OSB-derived P1-P2 = C1W - C2W etc."""
from __future__ import annotations

import gzip
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
NAV = HERE / "data" / "BRDC00IGS_R_20240770000_01D_MN.rnx.gz"


def glonass_k() -> dict:
    sys.path.insert(0, str(HERE.parent))
    from vtecstudio import rinex3
    _, r, _ = rinex3.read_nav3(NAV)
    return {sv: int(g.k.mode().iloc[0]) for sv, g in r.groupby("sv")}


def make(folder: Path) -> dict:
    folder = Path(folder)
    (folder / "NAV_2024").mkdir(parents=True, exist_ok=True)
    shutil.copy2(NAV, folder / "NAV_2024" / NAV.name)
    subprocess.run([sys.executable, str(HERE / "make_gim.py"), str(folder), "76", "77", "78"], check=True)
    (folder / "GIM_IGS").mkdir(exist_ok=True)
    shutil.copy2(folder / "GIM_2024" / "COD0OPSFIN_20240770000_01D_01H_GIM.INX.gz",
                 folder / "GIM_IGS" / "IGS0OPSFIN_20240770000_01D_02H_GIM.INX.gz")
    gps = [f"G{p:02d}" for p in range(1, 33)]
    k = glonass_k()
    glo = sorted(k)
    (folder / "DCB").mkdir(exist_ok=True)
    shutil.copy2(HERE / "data" / "P1P22403.DCB", folder / "DCB" / "P1P22403.DCB")      # real CODE file, March 2024
    L = ["CODE'S MONTHLY GPS/GLONASS P1-C1 DCB SOLUTION, YEAR 2024, MONTH 03", "-" * 80, "",
         "DIFFERENTIAL (P1-C1) CODE BIASES FOR SATELLITES AND RECEIVERS:", "",
         "PRN / STATION NAME        VALUE (NS)  RMS (NS)", "***   ****************    *****.***   *****.***"]
    for i, sv in enumerate(gps + glo):                                           # synthetic, with 2 stations
        L.append(f"{sv:<26}{0.1 * (i % 7 - 3):>9.3f}{0.012:>12.3f}")
    L.append(f"{'G    POTS 14106M003':<26}{-0.2345:>9.3f}{0.020:>12.3f}")
    L.append(f"{'R    POTS 14106M003':<26}{0.321:>9.3f}{0.030:>12.3f}")
    (folder / "DCB" / "P1C12403.DCB").write_text("\n".join(L) + "\n")
    (folder / "OSB").mkdir(exist_ok=True)                    # real CODE OSB of DOY 077 (satellites, POTS, ABMF)
    shutil.copy2(HERE / "data" / "COD0OPSFIN_20240770000_01D_01D_OSB.BIA.gz", folder / "OSB")
    gps3 = {"G04", "G11", "G14", "G18", "G23", "G28"}                            # GPS III satellites in March 2024
    S = ["%=SNX 2.02 IGS 2024:001:00000 IGS 0000:000:00000 0000:000:00000 P 00000 0", "+SATELLITE/IDENTIFIER",
         "*SVN_ COSPAR_ID SatCat Block__________ Comment"]
    P = ["+SATELLITE/PRN", "*SVN_ Valid_From____ Valid_To______ PRN Comment"]
    C = ["+SATELLITE/FREQUENCY_CHANNEL", "*SVN_ Valid_From____ Valid_To______ chn Comment"]
    for i, sv in enumerate(gps):
        blk = "GPS-IIIA" if sv in gps3 else ("GPS-IIF" if i % 2 == 0 else "GPS-IIR-M")
        S.append(f" G{100 + i} 2010-{i:03d}A  {37000 + i} {blk:<15} test")
        P.append(f" G{100 + i} 2010:001:00000 0000:000:00000 {sv}")
    P.append(" G199 2000:001:00000 2024:050:00000 G01")              # G01 was another satellite until DOY 050
    S.append(" G199 2000-001A  20000 GPS-IIR         old G01")
    for i, sv in enumerate(glo):
        S.append(f" R{700 + i} 2011-{i:03d}A  {38000 + i} GLO-M           test")
        P.append(f" R{700 + i} 2011:001:00000 0000:000:00000 {sv}")
        kk = k[sv] + (1 if i == 0 else 0)                              # first slot disagrees on purpose
        C.append(f" R{700 + i} 2011:001:00000 0000:000:00000 {kk:>3}")
    S.append("-SATELLITE/IDENTIFIER")
    P.append("-SATELLITE/PRN")
    C.append("-SATELLITE/FREQUENCY_CHANNEL")
    (folder / "igs_satellite_metadata.snx").write_text("\n".join(S + P + C) + "\n%ENDSNX\n")
    return {"glonass_k": k, "first_glo": glo[0]}


if __name__ == "__main__":
    print(make(Path(sys.argv[1])))
