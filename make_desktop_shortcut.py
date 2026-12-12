"""Run once:  C:\\Users\\<you>\\anaconda3\\python.exe make_desktop_shortcut.py
(or use the 'Desktop icon' button at the top right of the program)."""
import sys

from vtecstudio import shortcut

try:
    print("Shortcut created:", shortcut.create())
except RuntimeError as e:
    sys.exit(str(e))
