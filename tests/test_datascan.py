"""v0.8: data search of the data folder, IGS station list, automatic profile of a new station."""
from pathlib import Path

from vtecstudio import datascan, stationinfo, stations
from vtecstudio.recipe import Recipe, has_profile, load_profile


def touch(p: Path):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")


def test_scan_finds_everything(tmp_path):
    r = tmp_path / "cote00ata"
    for d in list(range(50, 60)) + [62, 63]:
        touch(r / "obs" / "rinex2" / f"cote{d:03d}0.24d.gz")
        touch(r / "nav" / f"brdc{d:03d}0.24n.gz")
        touch(r / "nav" / f"brdc{d:03d}0.24g.gz")
        touch(r / "GIM_2024" / f"COD0OPSFIN_2024{d:03d}0000_01D_01H_GIM.INX.gz")
    touch(r / "obs" / "COTE00ATA_R_20230100000_01D_30S_MO.crx.gz")          # RINEX 3, 2023
    touch(r / "GIM_2023" / "codg0100.23i.Z")
    touch(r / "obs" / "mcm40500.24o")                                       # another station
    for m in (2, 3):
        touch(r / "DCB" / "DCB_monthy" / f"P1P224{m:02d}.DCB.Z")
        touch(r / "DCB" / "DCB_monthy" / f"P1C124{m:02d}.DCB.Z")
    touch(r / "DCB" / "CAS0MGXRAP_20240500000_01D_01D_DCB.BSX.gz")
    touch(r / "notes.txt")
    touch(tmp_path / "outside" / "cote0700.24d.gz")                         # outside the chosen folder: not found
    S = datascan.scan(r, "COTE")
    obs = S.group("obs")
    assert len(obs.hits) == 13 and S.years() == [2023, 2024] and S.obs_doys(2024) == list(range(50, 60)) + [62, 63]
    assert obs.gaps() > 300                                                 # days missing between first and last
    assert "RINEX 3" in obs.formats() and "Hatanaka" in obs.formats()
    assert len(S.group("nav_gps").hits) == 12 and len(S.group("nav_glo").hits) == 12
    assert S.group("dcb_p1p2").months() == [(2024, 2), (2024, 3)] and S.group("dcb_p1p2").gaps() == 0
    assert S.group("bias_daily") and S.group("obs_other").stations() == "MCM4 (1)"
    assert S.n_unknown == 1
    ch = S.folder_choices()
    assert ch["dcb_p1p2"] == str(r / "DCB" / "DCB_monthy")                 # the user's monthly-DCB sub-folder
    assert ch["gim"] == str(r / "GIM_{yyyy}")                               # one folder per year -> template
    assert ch["nav_gps"] == str(r / "nav")


def test_igs_list_and_magnetic_noon():
    c = stations.igs()["COTE"]
    assert c["name9"] == "COTE00ATA" and c["country"] == "Antarctica" and abs(c["lat"] + 77.806) < 0.01
    assert abs(stations.magnetic_noon_ut(c["lat"], c["lon"]) - 22.0) <= 0.2      # project value 22.0 UT
    assert len(stations.igs()) > 500


def test_new_station_profile_and_lookup(tmp_path, monkeypatch):
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    monkeypatch.setattr(stations, "USER", tmp_path / "st.json")
    assert has_profile("COTE") and not has_profile("MCM4")
    p = load_profile("MCM4")
    assert p["generic"] and abs(p["latitude_deg"] + 77.838) < 0.01 and p["data_items"]["obs"]
    res = stationinfo.lookup("MCM4", Recipe(site="MCM4"), online=False)
    assert res["source"] == "IGS station list" and res["igs"] == "MCM400ATA" and res["country"]
    assert "noon_ut" in res and "JAVAD" in res["receiver"]


def test_requirements_verdict(tmp_path):
    from datetime import date, timedelta
    r = tmp_path / "pots"
    for d in range(1, 6):
        touch(r / "obs" / f"pots{d:03d}0.24d.gz")
        touch(r / "nav" / f"brdc{d:03d}0.24n.gz")
    touch(r / "obs" / "pots0060.24o")                                        # plain RINEX 2: read since v0.21
    touch(r / "nav" / "brdc0060.24n.gz")
    S = datascan.scan(r, "POTS")
    days = [date(2024, 1, 1) + timedelta(days=k) for k in range(6)]
    rows, colour, text = datascan.requirements(S, days)
    obs = rows[0]
    assert obs.level == "mandatory" and obs.status == "ok" and (obs.found, obs.total) == (6, 6) and not obs.note
    assert rows[2].status == "missing" and colour == "amber" and "GPS only" in text
    rows, colour, text = datascan.requirements(datascan.scan(tmp_path / "empty", "POTS"), days)
    assert colour == "red"


def test_folder_choice_prefers_readable_files(tmp_path):
    r = tmp_path / "pots"
    for d in range(1, 4):
        touch(r / "rinex3" / f"POTS00DEU_R_2024{d:03d}0000_01D_30S_MO.crx.gz")
        touch(r / "rinex3" / f"POTS00DEU_R_2024{d:03d}0000_01D_30S_MO.crx")             # 2 copies per day
    for d in range(1, 10):
        touch(r / "plain" / f"pots{d:03d}0.24o")                    # plain RINEX 2: readable (v0.21), more days
    S = datascan.scan(r, "POTS")
    assert S.folder_choices()["obs"] == str(r / "plain")
    assert S.group("obs").copies() >= 2


def test_mixed_navigation_counts(tmp_path):
    from datetime import date
    r = tmp_path / "pots"
    for d in range(1, 4):
        touch(r / "obs" / f"POTS00DEU_R_2024{d:03d}0000_01D_30S_MO.crx")
        touch(r / "NAV_2024" / f"BRDC00IGS_R_2024{d:03d}0000_01D_MN.rnx")
    S = datascan.scan(r, "POTS")
    assert S.group("nav_gps") is None and len(S.group("nav_mixed").hits) == 3
    rows, colour, text = datascan.requirements(S, [date(2024, 1, d) for d in (1, 2, 3)])
    assert colour == "green" and rows[1].status == "ok" and rows[2].status == "ok" and "GPS + GLONASS" in text
