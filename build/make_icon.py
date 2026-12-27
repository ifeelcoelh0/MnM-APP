"""Writes icon.ico: python3 build/make_icon.py icon.ico (needs tkinter, which the drawings import)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui.ornaments import icon

if __name__ == '__main__':
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    images = [icon(s) for s in sizes]
    images[-1].save(Path(sys.argv[1]), sizes=[(s, s) for s in sizes], append_images=images[:-1])
