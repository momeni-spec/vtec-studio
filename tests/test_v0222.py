"""v0.22.2:
N1 - downloads check the server certificate with the Windows store (truststore) and certifi, so a fresh Windows needs
     no 'setx SSL_CERT_FILE'; a certificate failure is reported as CERTIFICATE PROBLEM with the fix (found 12 Dec
     2026: SSL CERTIFICATE_VERIFY_FAILED for GFZ and IGS on a new Windows 11 PC, shown as 'INTERNET INTERRUPTED').
Global reuse - 2 · Global data depends only on the year: a new station of a year already made is told so clearly,
     with two options (1 use it, 2 run again), also when Run is pressed."""
import asyncio
import json
import re
import ssl
import urllib.error
from pathlib import Path

import pytest
from nicegui.testing.user_simulation import user_simulation

from vtecstudio import globalprod as gp
from vtecstudio import net
from vtecstudio.gui import app as gapp
from vtecstudio.recipe import Recipe

ROOT = Path(__file__).parent.parent
CERT = urllib.error.URLError(ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify "
                                                             "failed: unable to get local issuer certificate"))


# ------------------------------------------------------------------ N1 certificates
def test_cert_error_named_with_fix():
    assert net.is_cert_error(CERT) and not net.is_cert_error(TimeoutError()) and net.why(CERT) == net.CERT_TAG
    net.take()
    net.failed("Kp index 2024 from GFZ (kp.gfz.de)", CERT)
    net.failed("place name of the station (OpenStreetMap)", TimeoutError())
    m = net.message(net.take())
    assert "CERTIFICATE PROBLEM" in m and "pip install truststore" in m and "SSL_CERT_FILE" in m
    assert "INTERNET INTERRUPTED" in m and "OpenStreetMap" in m.split("INTERNET INTERRUPTED")[1]
    net.failed("IGS satellite metadata for L1.4 (files.igs.org)", CERT)
    m = net.message(net.take())
    assert "INTERNET INTERRUPTED" not in m and "CERTIFICATE PROBLEM" in m


def test_urlopen_tries_the_next_store_only_on_certificate_errors(monkeypatch):
    calls = []

    def fake(req, timeout, context):
        calls.append(context)
        if context == "store1":
            raise CERT
        if context == "bad":
            raise TimeoutError()
        return "ok"
    monkeypatch.setattr(net.urllib.request, "urlopen", fake)
    monkeypatch.setattr(net, "_CTX", [("a", "store1"), ("b", "store2")])
    assert net.urlopen("u") == "ok" and calls == ["store1", "store2"]
    calls.clear()
    monkeypatch.setattr(net, "_CTX", [("a", "bad"), ("b", "store2")])
    with pytest.raises(TimeoutError):                     # no connection: not hidden by trying other stores
        net.urlopen("u")
    assert calls == ["bad"]
    monkeypatch.setattr(net, "_CTX", [("a", "store1")])
    with pytest.raises(urllib.error.URLError):
        net.urlopen("u")


def test_contexts_verify_and_include_certifi(monkeypatch):
    monkeypatch.setattr(net, "_CTX", None)
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    ctx = net._contexts()
    assert ctx and all(c.verify_mode == ssl.CERT_REQUIRED and c.check_hostname for _, c in ctx)   # never switched off
    assert "certifi" in ctx[-1][0]
    monkeypatch.setattr(net, "_CTX", None)


def test_every_download_goes_through_net():
    for f in (ROOT / "vtecstudio").rglob("*.py"):
        if f.name == "net.py":
            continue
        assert not re.search(r"urllib\.request\.urlopen\(|requests\.get\(", f.read_text(encoding="utf-8")), f


def test_kp_card_says_certificate_problem():
    src = (ROOT / "vtecstudio" / "gui" / "app.py").read_text(encoding="utf-8")
    assert "_net.is_cert_error(err)" in src and '"CERTIFICATE PROBLEM" in str(x)' in src
    assert "CERTIFICATE PROBLEM" in (ROOT / "docs" / "OPERATING_GUIDE.md").read_text(encoding="utf-8")


# ------------------------------------------------------------------ Global data reused by a new station
def _global_year(out: Path, folder: str, nav_status="ok", gps_missing="") -> None:
    g = gp.root(out, 2024)
    (g / "tables").mkdir(parents=True)
    parts = {p: {"status": "ok", "time": "2026-12-10 09:00"} for p in ("L1.1", "L1.3", "L1.4", "L1.5", "L1.6")}
    parts["L1.2"] = {"status": nav_status, "time": "2026-12-10 09:30"}
    (g / "manifest.json").write_text(json.dumps({"year": 2024, "parts": parts,
                                                 "options": {"data_root": folder, "year": 2024}}))
    (g / "global_2024_report.html").write_text("<html></html>")
    (g / "tables" / "L1_1_calendar_2024.csv").write_text(
        "item,days_found,days_missing,missing_doys,note\n"
        f"GPS navigation,360,6,\"{gps_missing}\",\n"
        "GLONASS navigation,366,0,,\n"
        "GIM COD,364,2,\"40-41\",\n")


def test_reuse_check(tmp_path):
    out = tmp_path / "res"
    assert gp.reuse_check(out, 2024)["verdict"] == "none"
    _global_year(out, str(tmp_path / "POTS_2024"))
    rc = gp.reuse_check(out, 2024, str(tmp_path / "ONSA_2024"), range(30, 51))
    assert rc["verdict"] == "reuse" and rc["ok"] and rc["parts_ok"] == 6 and not rc["same_folder"]
    assert rc["missing"] == {"GIM COD": "40-41"} and rc["time"] == "2026-12-10 09:30"
    assert gp.reuse_check(out, 2024, str(tmp_path / "POTS_2024"))["same_folder"]


def test_reuse_check_advises_a_run(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _global_year(a, "X", nav_status="failed")
    rc = gp.reuse_check(a, 2024)
    assert rc["verdict"] == "run" and "L1.2" in rc["why"] and rc["bad"] == ["L1.2"]
    _global_year(b, "X", gps_missing="100-105")
    assert gp.reuse_check(b, 2024, "X", range(1, 50))["verdict"] == "reuse"       # gap outside the project days
    rc = gp.reuse_check(b, 2024, "X", range(95, 110))
    assert rc["verdict"] == "run" and "100-105" in rc["why"]


def test_global_page_tells_new_station_and_offers_two_options(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("VTEC_OFFLINE", "1")
    out = tmp_path / "res"
    _global_year(out, str(tmp_path / "POTS_2024"))
    (tmp_path / "ONSA_2024").mkdir()

    async def scenario():
        studio = gapp.Studio()
        studio.r = Recipe(site="ONSA", years=[2024], doy_ranges="1-5", data_root=str(tmp_path / "ONSA_2024"),
                          output_root=str(out), steps=[], figures=[])
        async with user_simulation(root=lambda: gapp.build(studio)) as user:
            await user.open("/")
            await user.should_see(marker="home_global_reuse")              # start page: nothing to run
            user.find(marker="nav_global").click()
            await user.should_see("Already made for 2024 - no need to run it again for ONSA")
            await user.should_see("It was made from another data folder")
            user.find(marker="global_build").click()                       # Run pressed: the two options
            await user.should_see("2 · Global data 2024 is already made")
            await user.should_see(marker="global_ask_use")
            user.find(marker="global_ask_again").click()                   # option 2: warns about the folder
            await user.should_see(marker="global_other_folder")
            user.find(marker="global_again_cancel").click()
            user.find(marker="global_use").click()                         # option 1: next step, nothing run
            await user.should_see("The station's files and receiver")
            assert not (gp.root(out, 2024) / "global_log.txt").exists()
            user.find(marker="nav_global").click()                         # option 2 really runs (via the dialog)
            user.find(marker="global_build").click()                       # v0.22.18: Run asks 1 use / 2 run again
            user.find(marker="global_ask_again").click()
            user.find(marker="global_again_go").click()
            for _ in range(100):
                await asyncio.sleep(0.2)
                if studio.busy_layer() == "" and (gp.root(out, 2024) / "global_log.txt").exists():
                    break
            assert (gp.root(out, 2024) / "global_log.txt").exists()
            await user.should_see(marker="done_banner")                    # the banner is shown (not lost)
    asyncio.run(scenario())
