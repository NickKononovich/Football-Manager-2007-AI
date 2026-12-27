"""Пути к fmhook, auto и engine — импортировать первым в модулях аспектов."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # fmmod
for p in (ROOT / "fmhook", ROOT / "auto", ROOT / "engine"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
DATA = ROOT / "data"
