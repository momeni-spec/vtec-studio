"""Creates the 'VTEC Studio' desktop icon (Windows). Used by the button in the program and by make_desktop_shortcut.py."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def create() -> str:
    """Returns the path of the created shortcut; raises RuntimeError with a readable message on failure."""
    if not sys.platform.startswith("win"):
        raise RuntimeError("Desktop icons are created on Windows only.")
    target = ROOT / "VTEC_Studio.pyw"
    pyw = Path(sys.executable).with_name("pythonw.exe")
    if not pyw.exists():
        pyw = Path(sys.executable)
    icon = ROOT / "vtecstudio" / "gui" / "vtecstudio.ico"
    try:
        import pythoncom
        import win32com.client
    except ImportError as e:
        raise RuntimeError(f"pywin32 not found ({e}). Create it by hand: target \"{pyw}\" \"{target}\"") from e
    pythoncom.CoInitialize()                                    # needed when called from a worker thread
    shell = win32com.client.Dispatch("WScript.Shell")
    desktop = Path(shell.SpecialFolders("Desktop"))
    lnk = shell.CreateShortCut(str(desktop / "VTEC Studio.lnk"))
    lnk.TargetPath = str(pyw)
    lnk.Arguments = f'"{target}"'
    lnk.WorkingDirectory = str(ROOT)
    if icon.exists():
        lnk.IconLocation = str(icon)
    lnk.Description = "VTEC Studio - GNSS VTEC processing"
    lnk.save()
    return str(desktop / "VTEC Studio.lnk")
