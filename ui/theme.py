"""Colours, fonts and widget styles: a 16-bit castle at night. Sizes are in design pixels (100% scale)."""
from __future__ import annotations
import tkinter as tk
from tkinter import font as tkfont, ttk

import native
from places import FONTS

BG, NAV, PANEL, LINE = '#120D1E', '#0B0815', '#1B1430', '#3B2D5E'
INK, SOFT, MUTED = '#F2ECFF', '#CFC4E8', '#A99BCB'
BUTTON, BUTTON_LINE, TRACK, OTHER_BAR, FORMER_BAR = '#2A1F49', '#66509C', '#2F2450', '#7B66B8', '#4C3F75'
ACCENT, ACCENT_INK, ACCENT_HOVER, ACCENT_DARK, ACCENT_TEXT = '#F0C75E', '#1B1230', '#FFDD8A', '#6B1839', '#FFE6B0'
WARN, BLOOD = '#FF6B5E', '#E8456B'
EDGE_LIGHT, EDGE_DARK = '#AA9AD9', '#392F55'  # of the frames

# (family, size at which one pixel of the letters is one pixel of the screen, enlargement)
TEXT, TITLE = ('Companion Pixel', 16, 1.14), ('Companion Blackletter', 21, 1.5)
FALLBACK = ('Segoe UI', 'Inter', 'DejaVu Sans')
_scale, _text, _title = 1.0, TEXT, TITLE


def setup(root: tk.Tk):
    global _scale, _text, _title
    _scale = max(1.0, root.winfo_fpixels('1i') / 96)
    native.add_fonts(FONTS)
    families = set(tkfont.families(root))
    plain = next((f for f in FALLBACK if f in families), 'TkDefaultFont'), 1, 1.0  # the app opens without its fonts
    _text, _title = (face if face[0] in families else plain for face in (TEXT, TITLE))
    root.configure(bg=BG)
    root.option_add('*TCombobox*Listbox.background', BUTTON)
    root.option_add('*TCombobox*Listbox.foreground', INK)
    root.option_add('*TCombobox*Listbox.selectBackground', ACCENT_DARK)
    root.option_add('*TCombobox*Listbox.selectForeground', ACCENT_TEXT)
    root.option_add('*TCombobox*Listbox.font', font(14))
    root.option_add('*TCombobox*Listbox.borderWidth', 0)
    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('.', font=font(14), background=BG, foreground=INK)
    field = dict(fieldbackground=BUTTON, background=BUTTON, foreground=INK, arrowcolor=SOFT, insertcolor=INK,
                 bordercolor=BUTTON_LINE, lightcolor=BUTTON, darkcolor=BUTTON, padding=(px(8), px(7)))
    style.configure('TCombobox', arrowsize=px(14), **field)
    style.map('TCombobox', fieldbackground=[('readonly', BUTTON)], foreground=[('readonly', INK)],
              selectbackground=[('readonly', BUTTON)], selectforeground=[('readonly', INK)],
              bordercolor=[('focus', ACCENT)], background=[('active', BUTTON_LINE)])
    style.configure('TEntry', **field)
    style.map('TEntry', bordercolor=[('focus', ACCENT)])
    style.configure('Vertical.TScrollbar', background=BUTTON_LINE, troughcolor=BG, bordercolor=BG,
                    lightcolor=BUTTON_LINE, darkcolor=BUTTON_LINE, arrowcolor=SOFT, gripcount=0)
    style.map('Vertical.TScrollbar', background=[('disabled', BG), ('active', OTHER_BAR)],
              arrowcolor=[('disabled', BG)], lightcolor=[('disabled', BG)], darkcolor=[('disabled', BG)])
    style.configure('Treeview', background=PANEL, fieldbackground=PANEL, foreground=INK, borderwidth=0,
                    font=font(14), rowheight=px(32))
    style.map('Treeview', background=[('selected', PANEL)], foreground=[('selected', INK)])
    style.configure('Treeview.Heading', background=PANEL, foreground=MUTED, font=font(13), relief='flat',
                    borderwidth=0, padding=(0, px(4)))
    style.map('Treeview.Heading', background=[('active', PANEL)])
    style.configure('Treeview.Cell', padding=0)
    style.layout('Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])  # no frame around the rows
    style.configure('Horizontal.TScale', background=ACCENT, troughcolor=TRACK, bordercolor=PANEL,
                    lightcolor=ACCENT, darkcolor=ACCENT)


def px(size: float) -> int:
    return round(size * _scale)


def _pixels(face, size, factor) -> int:
    """The exact multiple of the pixels of the letters when it is near: there they are sharpest."""
    _, grid, enlarge = face
    wanted = size * _scale * factor * enlarge
    whole = max(1, round(wanted / grid)) * grid
    return whole if abs(wanted - whole) <= 0.14 * whole or wanted < whole == grid else round(wanted)


def font(size: float, bold=False, factor=1.0):
    """Negative: pixels, so that text and drawings always grow together.
    The pixel letters have a single weight; `bold` only counts without them."""
    return (_text[0], -max(8, _pixels(_text, size, factor)), 'bold' if bold and _text is not TEXT else 'normal')


def title_font(size: float, factor=1.0):
    return (_title[0], -_pixels(_title, size, factor), 'normal')
