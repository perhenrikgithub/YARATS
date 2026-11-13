"""YARATS -- Yet Another RAT System: printable, scannable iRAT sheets and grading."""
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
LATEX_DIR = PACKAGE_ROOT / "latex"
STY_PATH = LATEX_DIR / "yarats-irat.sty"

__version__ = "0.1.0"
