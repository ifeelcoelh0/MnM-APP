"""Decoration in pixel art: frames, rules, bars, the castle and the icon.

It stays in the margins, never behind text, and is drawn again only when
something changes size. A drawn pixel is `t.px(2)` wide, except in the castle.
"""
from __future__ import annotations
import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from . import theme as t

BAT = ('.#...#...#...#.',
       '##...##.##...##',
       '###..#####..###',
       '###############',
       '.#############.',
       '..#..#####..#..',
       '.......#.......')


class Frame:
    """The border of a panel or window, behind its contents."""
    def __init__(self, owner, factor=1.0, outside=None):
        self.pixel, self.outside, self.size = max(1, t.px(2 * factor)), outside, None
        self.canvas = tk.Canvas(owner, bg=owner.cget('bg'), highlightthickness=0, bd=0)
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1, bordermode='outside')
        tk.Misc.lower(self.canvas)
        self.canvas.bind('<Configure>', lambda e: self.draw(e.width, e.height))

    def draw(self, w, h):
        if (w, h) == self.size:
            return
        self.size, c, p = (w, h), self.canvas, self.pixel
        c.delete('all')

        def box(x, y, x2, y2, color):
            c.create_rectangle(min(x, x2), min(y, y2), max(x, x2), max(y, y2), fill=color, width=0)
        light, dark, s = t.EDGE_LIGHT, t.EDGE_DARK, 3 * p
        box(s, 0, w - s, p, light)
        box(0, s, p, h - s, light)
        box(s, h - p, w - s, h, dark)
        box(w - p, s, w, h - s, dark)
        for x, dx in ((0, p), (w, -p)):
            for y, dy in ((0, p), (h, -p)):  # steps instead of the corner
                def cell(i, j, wide, tall, color):
                    box(x + i * dx, y + j * dy, x + (i + wide) * dx, y + (j + tall) * dy, color)
                if self.outside:
                    cell(0, 0, 3, 1, self.outside)
                    cell(0, 0, 1, 3, self.outside)
                    cell(1, 1, 1, 1, self.outside)
                    cell(3, 3, 2, 2, t.BLOOD)
                color = light if y == 0 else dark
                cell(1, 2, 1, 1, color)
                cell(2, 1, 1, 1, color)


def rule(parent, width=200):
    """A line with a bat, under a title."""
    p = max(1, t.px(2))
    c = tk.Canvas(parent, width=width, height=len(BAT) * p, bg=parent.cget('bg'), highlightthickness=0, bd=0)

    def draw(event):
        c.delete('all')
        middle = event.width // 2

        def cells(i, j, wide, color):
            c.create_rectangle(middle + i * p, j * p, middle + (i + wide) * p, (j + 1) * p, fill=color, width=0)
        for j, row in enumerate(BAT):
            for i, on in enumerate(row):
                if on == '#':
                    cells(i - 7, j, 1, t.BLOOD)
        end = middle // p
        solid = max(9, end * 6 // 10)
        for side in (1, -1):
            cells(9 * side, 3, (solid - 9) * side, t.EDGE_LIGHT)
            for i in range(solid + 1, end, 2):  # dotted towards the ends
                cells(i * side, 3, side, t.EDGE_LIGHT)
    c.bind('<Configure>', draw)
    return c


def segments(canvas, width, height, step, gap):
    """A transparent image with the gaps between the segments of a bar."""
    column = Image.new('RGBA', (max(1, width), max(1, height)))
    d = ImageDraw.Draw(column)
    color = canvas.cget('bg')
    for x in range(step - gap, width, step):
        d.rectangle((x, 0, x + gap - 1, height), fill=color)
    return ImageTk.PhotoImage(column, master=canvas)


SMALL_BAT = ((0, 0), (1, 1), (2, 1), (3, 2), (4, 1), (5, 1), (6, 0), (2, 2), (4, 2))


def castle(sky=None) -> Image.Image:
    """A castle in front of the moon, 48 x 48."""
    image = Image.new('RGBA', (48, 48), sky or (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    d.ellipse((7, 2, 41, 36), fill='#5A2350')
    d.ellipse((9, 4, 39, 34), fill='#E9D9B0')
    d.ellipse((9, 4, 35, 31), fill='#FFF3CF')
    for x, y, r in ((16, 12, 2), (28, 9, 1), (32, 18, 3), (14, 21, 1)):
        d.ellipse((x - r, y - r, x + r, y + r), fill='#DCC797')
    stone, edge = '#1D1236', '#4A3680'
    d.polygon((0, 47, 6, 40, 42, 40, 47, 47), fill=stone)
    d.rectangle((10, 30, 38, 47), fill=stone)
    for x in range(10, 39, 4):
        d.rectangle((x, 28, x + 1, 30), fill=stone)
    for x, wide, top, roof in ((21, 6, 18, 10), (12, 4, 25, 7), (32, 4, 23, 8), (6, 3, 34, 5), (39, 3, 33, 5)):
        d.rectangle((x, top, x + wide, 47), fill=stone)
        d.line((x, top, x, 47), fill=edge)
        for i in range(roof):
            half = (wide / 2 + 1) * i / roof
            d.line((x + wide / 2 - half, top - roof + i, x + wide / 2 + half, top - roof + i), fill=stone)
    for x, y in ((23, 22), (14, 28), (33, 27), (40, 37), (7, 38)):
        d.rectangle((x, y, x + 1, y + 2), fill=t.ACCENT)
    d.rectangle((22, 38, 26, 47), fill=t.NAV)
    d.point(((22, 38), (26, 38)), fill=stone)
    for left, top in ((3, 8), (37, 3)):
        d.point([(left + x, top + y) for x, y in SMALL_BAT], fill=t.BLOOD)
    return image


def emblem(master, size=100, background=t.NAV):
    times = max(1, round(t.px(size) / 48))
    return ImageTk.PhotoImage(castle(background).resize((48 * times, 48 * times), Image.Resampling.NEAREST), master=master)


# The icon at small sizes: the moon behind three towers. N night, M moon, S stone, W window, B blood
SMALL_ICON = ('.NNNNNNNNNNNNNN.',
              'NNNNNMMMMMMNNNNN',
              'NNNNMMMMMMMMNNNN',
              'NBNMMMMMSMMMMNBN',
              'NNNMMMMSSSMMMNNN',
              'NNMMMMMSSSMMMMNN',
              'NNMMSMMSWSMMSMNN',
              'NNMSSSMSSSMSSSNN',
              'NNMSSSMSSSMSSSNN',
              'NNMSWSSSSSSSWSNN',
              'NNNSSSSSSSSSSSNN',
              'NNNSSSSSWSSSSSNN',
              'NNNSSSSWWWSSSSNN',
              'NNSSSSSWWWSSSSSN',
              'NSSSSSSWWWSSSSSS',
              '.SSSSSSWWWSSSSS.')


def icon(size: int) -> Image.Image:
    if size < 48:
        colors = {'N': '#3A1C5C', 'M': '#FFF3CF', 'S': '#120B24', 'W': t.ACCENT, 'B': t.BLOOD}
        art = Image.new('RGBA', (16, 16))
        for y, row in enumerate(SMALL_ICON):
            for x, name in enumerate(row):
                if name in colors:
                    art.putpixel((x, y), Image.new('RGBA', (1, 1), colors[name]).getpixel((0, 0)))
    else:
        art = Image.new('RGBA', (48, 48))
        shape = Image.new('L', (48, 48))
        d = ImageDraw.Draw(shape)
        d.rectangle((2, 0, 45, 47), fill=255)
        d.rectangle((0, 2, 47, 45), fill=255)
        d.rectangle((1, 1, 46, 46), fill=255)
        art.paste(castle('#2B1747'), mask=shape)
    whole = -(-size // art.width) * art.width  # enlarged with sharp pixels, then reduced if it is not a multiple
    large = art.resize((whole, whole), Image.Resampling.NEAREST)
    return large if whole == size else large.resize((size, size), Image.Resampling.BOX)
