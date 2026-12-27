"""Where things are: beside the code in the zip, or in the user's profile once installed.

The installer puts `installed.txt` next to the code. An installed copy is
replaced whole by each update, so nothing of the user can be kept inside it.
"""
from __future__ import annotations
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
INSTALLED = (HERE / 'installed.txt').exists()
ICON = HERE / 'icon.ico'
FONTS = HERE / 'fonts'
OLD_TESSERACT = r'C:\Program Files\Tesseract-OCR\tesseract.exe'


def _profile() -> Path:
    return Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'MnM Companion'


DATA = _profile() / 'data' if INSTALLED else HERE / 'data'
UPDATES = _profile() / 'updates' if INSTALLED else None
SHIPPED_TESSERACT = HERE.parent / 'tesseract' / 'tesseract.exe' if INSTALLED else None


def tesseract_path(saved: str | None) -> str:
    """The one the user chose, or the one that came with the installed app."""
    shipped = str(SHIPPED_TESSERACT) if SHIPPED_TESSERACT and SHIPPED_TESSERACT.exists() else ''
    if not shipped:
        return OLD_TESSERACT if saved is None else saved
    chosen = (saved or '').strip().strip('"')
    if not chosen or chosen.lower() == OLD_TESSERACT.lower() or not Path(chosen).exists():
        return shipped
    return chosen
