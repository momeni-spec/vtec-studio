"""Double-click (or desktop shortcut) to start VTEC Studio without a console window."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vtecstudio.launcher import main  # noqa: E402

if __name__ in {"__main__", "__mp_main__"}:
    main()
