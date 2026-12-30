"""Small building blocks. Each one redraws only what changed since the last call."""
from __future__ import annotations
from functools import lru_cache
import re
import tkinter as tk
from tkinter import font as tkfont, ttk

from . import ornaments, theme as t
from .icons import icon


def label(parent, text='', size=14, bold=False, color=t.INK, **kw):
    return tk.Label(parent, text=text, font=t.font(size, bold), fg=color, bg=parent.cget('bg'), bd=0,
                    padx=0, pady=0, anchor='w', justify='left', **kw)


def title(parent, text, size):
    """Blackletter, with the first letter in red, as in manuscripts."""
    whole = tk.Frame(parent, bg=parent.cget('bg'))
    for part, color in ((text[:1], t.BLOOD), (text[1:], t.INK)):
        tk.Label(whole, text=part, font=t.title_font(size), fg=color, bg=whole.cget('bg'), bd=0, padx=0,
                 pady=0).pack(side='left')
    return whole


class Button(tk.Button):
    """A button in a frame of its own: Windows does not draw coloured borders on
    buttons. Placing or removing the button places or removes the frame."""
    def __init__(self, parent, line, **options):
        self.line, self.edge = line, tk.Frame(parent, bg=line)
        super().__init__(self.edge, relief='flat', bd=0, highlightthickness=0, cursor='hand2', **options)
        tk.Button.pack(self, fill='both', expand=True, padx=t.px(2), pady=t.px(2))
        for name in ('pack', 'pack_forget', 'grid', 'grid_forget', 'winfo_manager'):
            setattr(self, name, getattr(self.edge, name))
        self.bind('<FocusIn>', lambda _: self.edge.configure(bg=t.INK))
        self.bind('<FocusOut>', lambda _: self.edge.configure(bg=self.line))

    def outline(self, color):
        self.line = color
        self.edge.configure(bg=color)


def button(parent, text, command, primary=False):
    colors = (t.ACCENT, t.ACCENT_INK, t.ACCENT_HOVER) if primary else (t.BUTTON, t.INK, t.LINE)
    return Button(parent, colors[0] if primary else t.BUTTON_LINE, text=text, command=command, font=t.font(14, primary),
                  bg=colors[0], fg=colors[1], activebackground=colors[2], activeforeground=colors[1],
                  disabledforeground=t.MUTED, padx=t.px(14), pady=t.px(6))


def set_text(widget, text, **options):
    """Tk redraws on every configure, even with the same value."""
    options['text'] = text
    changed = {k: v for k, v in options.items() if str(widget.cget(k)) != str(v)}
    if changed:
        widget.configure(**changed)


def wrap_to_width(widget, container, margin=0):
    """For a label packed with fill='x'. It asks for almost no width: otherwise
    its size and the container's would keep changing each other for ever."""
    widget.configure(width=1)
    container.bind('<Configure>', lambda e: widget.configure(wraplength=max(80, e.width - margin)), add='+')


class Choice(tk.Frame):
    """One value out of a few, all visible."""
    def __init__(self, parent, options, chosen, on_pick, text=str):
        super().__init__(parent, bg=parent.cget('bg'))
        self.buttons = {}
        for value in options:
            b = button(self, text(value), lambda v=value: (self.show(v), on_pick(v)))
            b.pack(side='left', padx=(0 if not self.buttons else t.px(4), 0))
            self.buttons[value] = b
        self.show(chosen)

    def show(self, chosen):
        for value, b in self.buttons.items():
            on = value == chosen
            b.configure(bg=t.ACCENT_DARK if on else t.BUTTON, fg=t.ACCENT_TEXT if on else t.INK,
                        activebackground=t.ACCENT_DARK if on else t.LINE)
            b.outline(t.ACCENT if on else t.BUTTON_LINE)


class Switch(Choice):
    def __init__(self, parent, on, on_change):
        tk.Frame.__init__(self, parent, bg=parent.cget('bg'))
        self.on, self.on_change = on, on_change
        self.button = button(self, '', self.flip)
        self.button.configure(width=9)
        self.button.pack()
        self.show(on)

    def flip(self):
        self.show(not self.on)
        self.on_change(self.on)

    def show(self, on):
        self.on = on
        self.button.configure(text='On' if on else 'Off', bg=t.ACCENT_DARK if on else t.BUTTON,
                              fg=t.ACCENT_TEXT if on else t.INK, activebackground=t.ACCENT_DARK if on else t.LINE)
        self.button.outline(t.ACCENT if on else t.BUTTON_LINE)


class Section(tk.Frame):
    """A titled panel. `head` takes extra controls on the right of the title."""
    PAD = 22

    def __init__(self, parent, name):
        super().__init__(parent, bg=t.PANEL, padx=t.px(self.PAD), pady=t.px(18))
        ornaments.Frame(self, outside=parent.cget('bg'))
        self.head = tk.Frame(self, bg=t.PANEL)
        self.head.pack(fill='x', pady=(0, t.px(10)))
        title(self.head, name, 20).pack(side='left')

    def row(self, title, hint=''):
        """A setting: explanation on the left; the caller packs its control on the right."""
        tk.Frame(self, bg=t.LINE, height=1).pack(fill='x')
        line = tk.Frame(self, bg=t.PANEL, pady=t.px(8))
        line.pack(fill='x')
        text = tk.Frame(line, bg=t.PANEL)
        text.pack(side='left', fill='x', expand=True)
        label(text, title, 14, True).pack(anchor='w')
        if hint:
            note = label(text, hint, 13, color=t.MUTED)
            note.pack(anchor='w', fill='x')
            wrap_to_width(note, text)
        return line


class Table(ttk.Treeview):
    """Rows of text; keeps its place and height, and skips identical updates."""
    def __init__(self, parent, columns, empty=''):
        names = [str(i) for i in range(len(columns))]
        super().__init__(parent, columns=names, show='headings', selectmode='none', height=1, takefocus=0)
        self.empty, self._shown = empty, None
        for name, (title, width) in zip(names, columns):
            side = 'w' if name == '0' else 'e'
            self.heading(name, text=title, anchor=side)
            self.column(name, width=t.px(width), minwidth=width_of(title, t.font(13)) + t.px(12), anchor=side, stretch=True)

    def show_rows(self, rows):
        rows = [tuple(map(str, r)) for r in rows] or [(self.empty,)]
        if rows == self._shown:
            return
        old = self.get_children()
        for item, row in zip(old, rows):
            if self._shown and self.item(item, 'values') != row:
                self.item(item, values=row)
        for row in rows[len(old):]:
            self.insert('', 'end', values=row)
        if len(old) > len(rows):
            self.delete(*old[len(rows):])
        if self._shown is None or len(rows) != len(self._shown):
            self.configure(height=len(rows))
        self._shown = rows


@lru_cache(maxsize=2000)
def fit(text: str, font: tuple, width: int) -> str:
    """Shorten with an ellipsis; measuring is slow, so results are remembered."""
    f = _font(font)
    if f.measure(text) <= width:
        return text
    while text and f.measure(text + '…') > width:
        text = text[:-1]
    return text.rstrip() + '…'


@lru_cache(maxsize=50)
def _font(font):
    return tkfont.Font(font=font)


@lru_cache(maxsize=200)
def width_of(text: str, font: tuple) -> int:
    return _font(font).measure(text)


def forget_measures():
    """Fonts belong to a Tk instance."""
    fit.cache_clear()
    width_of.cache_clear()
    _font.cache_clear()


class Rows(tk.Canvas):
    """Reuses the drawn items: a countdown changes one text and one bar."""
    ROW, BAR = 44, 7

    def __init__(self, parent, factor=1.0, width=200):
        super().__init__(parent, bg=parent.cget('bg'), highlightthickness=0, bd=0, width=width, height=1)
        self.factor, self._items, self._data, self._height = factor, [], [], 1
        self._segments = {}  # (width, height): image
        self.bind('<Configure>', self._resized)
        self._width = width

    def u(self, size):
        return t.px(size * self.factor)

    def f(self, size, bold=False):
        return t.font(size, bold, self.factor)

    def _resized(self, event):
        if event.width != self._width:
            self._width, data = event.width, self._data
            self._data = []
            self.show(data)

    def show(self, data):
        for i, row in enumerate(data):
            if i == len(self._items):
                self._items.append(self.create_row())
                self._data = self._data[:i]
            if i >= len(self._data) or self._data[i] != row:
                self.draw(self._items[i], i * self.u(self.ROW), row)
        for items in self._items[len(data):]:
            self.delete(*items)
        del self._items[len(data):]
        self._data = list(data)
        height = max(1, len(data) * self.u(self.ROW) - self.u(self.GAP))
        if height != self._height:
            self._height = height
            self.configure(height=height)

    def create_bar(self):
        return (self.create_rectangle(0, 0, 0, 0, width=0, fill=t.TRACK), self.create_rectangle(0, 0, 0, 0, width=0),
                self.create_image(0, 0, anchor='nw'))

    def draw_bar(self, items, left, top, fraction, color):
        """A bar in segments; anything above zero fills at least one."""
        width, height, step = self._width - left, self.u(self.BAR), max(4, self.u(8))
        filled = min(width, max(1, round(width * min(1, fraction) / step)) * step) if fraction > 0 else 0
        if fraction >= 1:
            filled = width
        self.set(items[1], left, top, left + filled, top + height, fill=color)
        if self.coords(items[0]) != [left, top, left + width, top + height]:
            if (width, height) not in self._segments:
                self._segments = {(width, height): ornaments.segments(self, width, height, step, max(1, self.u(1.6)))}
            self.set(items[0], left, top, left + width, top + height)
            self.set(items[2], left, top, image=self._segments[width, height])

    def set(self, item, *place, **options):
        if place:
            self.coords(item, *place)
        self.itemconfigure(item, **options)


class RankRows(Rows):
    """(name, value, fraction, bar colour, highlighted)"""
    ROW, GAP = 34, 6

    def create_row(self):
        return (self.create_text(0, 0, anchor='nw'), self.create_text(0, 0, anchor='ne'),
                *self.create_bar())

    def draw(self, items, y, row):
        name, value, fraction, color, bold = row
        w, font = self._width, self.f(14, bold)
        room = w - len(value) * width_of('0', font) - self.u(12)
        ink = t.ACCENT if bold else t.INK
        self.set(items[0], 0, y, text=fit(name, font, room), font=font, fill=ink)
        self.set(items[1], w, y, text=value, font=font, fill=ink)
        self.draw_bar(items[2:], 0, y + self.u(21), fraction, color)


class TimerRows(Rows):
    """(clock, target, ability, note, fraction left or None, warning)"""
    ROW, GAP = 52, 8

    def create_row(self):
        return (self.create_text(0, 0, anchor='w'), self.create_text(0, 0, anchor='nw'),
                self.create_text(0, 0, anchor='ne'), self.create_text(0, 0, anchor='nw'),
                *self.create_bar())

    def draw(self, items, y, row):
        clock, target, ability, note, fraction, low = row
        w, left, color = self._width, self.u(78), t.WARN if low else t.ACCENT
        title, small = self.f(15, True), self.f(13)
        room = w - left - (width_of(note, small) + self.u(10) if note else 0)  # the ability shares its line
        self.set(items[0], 0, y + self.u(22), text=clock, font=self.f(26, True), fill=color)
        self.set(items[1], left, y, text=fit(target, title, w - left), font=title, fill=t.INK)
        self.set(items[2], w, y + self.u(19), text=note, font=small, fill=t.WARN if low else t.MUTED)
        self.set(items[3], left, y + self.u(19), text=fit(ability, small, room), font=small, fill=t.MUTED)
        self.draw_bar(items[4:], left, y + self.u(39), fraction or 0, color)


class EffectRows(Rows):
    """(picture, text, clock, fraction left or None, warning, note)"""
    ROW, GAP = 40, 6

    def create_row(self):
        return (self.create_image(0, 0, anchor='nw'), self.create_text(0, 0, anchor='nw'), self.create_text(0, 0, anchor='ne'),
                self.create_text(0, 0, anchor='nw'), *self.create_bar())

    def draw(self, items, y, row):
        picture, text, clock, fraction, low, note = row
        w, left, font, small = self._width, self.u(42), self.f(14), self.f(12)
        color = t.WARN if low else t.MUTED if fraction is None else t.ACCENT
        self.set(items[0], 0, y + self.u(1), image=icon(self, picture, 2, self.factor))
        self.set(items[1], left, y + self.u(1), font=font, fill=t.INK,
                 text=fit(text, font, w - left - width_of(clock, font) - self.u(10)))
        self.set(items[2], w, y + self.u(1), text=clock, font=font, fill=color)
        self.set(items[3], left, y + self.u(19), text=note, font=small, fill=t.MUTED)
        self.draw_bar(items[4:], left, y + self.u(23), fraction or 0, color)
        for item in items[4:]:
            self.itemconfigure(item, state='hidden' if fraction is None else 'normal')


class TableRows(Rows):
    """(name, number, number, number); a heading has True at the end."""
    ROW, GAP = 21, 3
    ENDS = (0.61, 0.8, 1.0)  # right edge of each column of numbers

    def create_row(self):
        return (self.create_text(0, 0, anchor='nw'), *(self.create_text(0, 0, anchor='ne') for _ in self.ENDS))

    def draw(self, items, y, row):
        heading, w = len(row) == 5, self._width
        font, small = self.f(13, heading), self.f(12 if heading else 13)
        first = next((i for i, text in enumerate(row[1:4]) if text), 2)
        room = round(w * self.ENDS[first]) - width_of(row[1 + first], small) - self.u(10)
        self.set(items[0], 0, y, text=fit(row[0], font, room), font=font, fill=t.ACCENT if heading else t.SOFT)
        for item, end, text in zip(items[1:], self.ENDS, row[1:4]):
            self.set(item, round(w * end), y, text=text, font=small, fill=t.MUTED if heading else t.INK)


ICONS = {
    'minus': ('#######',),
    'plus': ('...#...', '...#...', '...#...', '#######', '...#...', '...#...', '...#...'),
    'pause': ('##.##', '##.##', '##.##', '##.##', '##.##', '##.##', '##.##'),
    'play': ('#....', '##...', '###..', '####.', '###..', '##...', '#....'),
    'stop': ('######', '######', '######', '######', '######', '######'),
    'restart': ('....#..', '..####.', '.#..#.#', '#.....#', '#.....#', '#.....#', '.#...#.', '..###..'),
}


class IconButton(tk.Canvas):
    """Drawn, because the fonts of each Windows show these symbols differently."""
    def __init__(self, parent, icon, command, size, hint=lambda text: None):
        super().__init__(parent, width=size, height=size, bg=t.BUTTON, highlightthickness=0, bd=0, cursor='hand2')
        self.size, self.icon, self.hint, self.text, self._on = size, None, hint, '', True
        self.command = command
        self.show(icon)
        self.bind('<Enter>', lambda _: self._over(True))
        self.bind('<Leave>', lambda _: self._over(False))
        self.bind('<ButtonRelease-1>', self._released)

    def _over(self, on):
        self.configure(bg=t.LINE if on and self._on else t.BUTTON)
        self.hint(self.text if on else '')

    def _released(self, event):
        if self._on and 0 <= event.x < self.size and 0 <= event.y < self.size:
            self.command()

    def show(self, icon, text='', on=True, color=t.INK):
        if (icon, text, on, color) == self.icon:
            return
        self.icon, self.text, self._on = (icon, text, on, color), text, on
        self.delete('all')
        ink, cell = color if on else t.BUTTON_LINE, max(1, round(self.size / 13))
        rows = ICONS[icon]
        left, top = (self.size - len(rows[0]) * cell) // 2, (self.size - len(rows) * cell) // 2
        for y, row in enumerate(rows):
            for run in re.finditer('#+', row):
                self.create_rectangle(left + run.start() * cell, top + y * cell, left + run.end() * cell,
                                      top + (y + 1) * cell, fill=ink, width=0)


class ScrollArea(tk.Frame):
    """Vertical scrolling page; the wheel works anywhere over it."""
    def __init__(self, parent):
        super().__init__(parent, bg=t.BG)
        self.canvas = tk.Canvas(self, bg=t.BG, highlightthickness=0, bd=0)
        self.bar = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._scrolled)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.body = tk.Frame(self.canvas, bg=t.BG, padx=t.px(28), pady=t.px(22))
        self._window = self.canvas.create_window(0, 0, window=self.body, anchor='nw')
        self.body.bind('<Configure>', lambda _: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>', lambda e: self.canvas.itemconfigure(self._window, width=e.width))
        self.bind('<Enter>', lambda _: self._wheel(True))
        self.bind('<Leave>', lambda _: self._wheel(False))

    def _scrolled(self, first, last):
        needed = float(first) > 0 or float(last) < 1
        if needed != bool(self.bar.winfo_manager()):
            if needed:
                self.bar.pack(side='right', fill='y', before=self.canvas)
            else:
                self.bar.pack_forget()
        self.bar.set(first, last)

    def _wheel(self, on):
        for event, step in (('<MouseWheel>', None), ('<Button-4>', -1), ('<Button-5>', 1)):
            if on:
                self.bind_all(event, lambda e, s=step: self._scroll(e, s))
            else:
                self.unbind_all(event)

    def _scroll(self, event, step):
        if self.bar.winfo_manager() and not isinstance(event.widget, (str, tk.Listbox)):
            self.canvas.yview_scroll(step or -int(event.delta / 120), 'units')
