"""Colours, sizes and widget styles. Sizes are in design pixels (100% scale)."""
from __future__ import annotations
import tkinter as tk
from tkinter import font as tkfont, ttk

BG, NAV, PANEL, LINE = '#15191E', '#101418', '#1E242B', '#303843'
INK, SOFT, MUTED = '#E9EDF2', '#C3CCD6', '#A9B4C1'
BUTTON, BUTTON_LINE, TRACK, OTHER_BAR, FORMER_BAR = '#28303A', '#465160', '#36404C', '#66768A', '#4A5563'
ACCENT, ACCENT_INK, ACCENT_DARK, ACCENT_TEXT = '#8CC2EE', '#10202E', '#223D55', '#D3E9FB'
WARN = '#F6B263'

_scale, _family = 1.0, 'Segoe UI'


def setup(root: tk.Tk):
    global _scale, _family
    _scale = max(1.0, root.winfo_fpixels('1i') / 96)
    families = set(tkfont.families(root))
    _family = next((f for f in ('Segoe UI', 'Inter', 'DejaVu Sans') if f in families), 'TkDefaultFont')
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


def font(size: float, bold=False, factor=1.0):
    """Negative: pixels, so that text and drawings always grow together."""
    return (_family, -max(8, round(size * _scale * factor)), 'bold' if bold else 'normal')
