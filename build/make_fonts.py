"""Prepares the two pixel fonts of the app from the originals in Google Fonts.

    python3 build/make_fonts.py Jersey10-Regular.ttf Jacquard12-Regular.ttf

Both are under the SIL Open Font Licence, which allows changed copies without a
reserved name. Here the size of the grid changes, so that one pixel of the
letters is one pixel of the screen at 16 (text) and at 21 (titles); the hints
are removed, because they would move the edges off that grid.
"""
from pathlib import Path
import sys

from fontTools.ttLib import TTFont

FONTS = Path(__file__).resolve().parents[1] / 'fonts'


def prepare(source: str, family: str, file: str, cell: int, size: int):
    font = TTFont(source)
    font['head'].unitsPerEm = cell * size
    for table in ('fpgm', 'prep', 'cvt '):
        if table in font:
            del font[table]
    for glyph in font['glyf'].glyphs.values():
        glyph.expand(font['glyf'])
        glyph.removeHinting()
    names = font['name']
    for number in (16, 17, 21, 22, 25):
        names.removeNames(nameID=number)
    for number, text in ((1, family), (2, 'Regular'), (3, f'{family} for M&M Companion'), (4, family),
                         (6, family.replace(' ', ''))):
        names.setName(text, number, 3, 1, 0x409)
    font.save(FONTS / file)


if __name__ == '__main__':
    prepare(sys.argv[1], 'Companion Pixel', 'CompanionPixel.ttf', 75, 16)
    prepare(sys.argv[2], 'Companion Blackletter', 'CompanionBlackletter.ttf', 60, 21)
