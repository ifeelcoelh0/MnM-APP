"""Choosing a class: a field that opens the list of classes, each with its picture."""
from __future__ import annotations
import tkinter as tk

from catalog import CLASSES
from . import theme as t
from .icons import icon
from .widgets import label

ROWS = 6  # of the open list
STEPS = {'Up': -1, 'Down': 1, 'Left': -ROWS, 'Right': ROWS}


class ClassPicker(tk.Frame):
    """`none` is what the field says, and offers, when there is no class."""
    def __init__(self, parent, value, on_pick, none, width=170):
        super().__init__(parent, bg=t.BUTTON_LINE, padx=1, pady=1, cursor='hand2', takefocus=1)
        self.none, self.on_pick, self.value, self.opened = none, on_pick, None, None
        inner = tk.Frame(self, bg=t.BUTTON, width=t.px(width), height=t.px(36))
        inner.pack()
        inner.pack_propagate(False)
        self.picture = tk.Label(inner, bg=t.BUTTON, bd=0)
        self.text = label(inner, '', 14)
        self.text.pack(side='left', padx=t.px(8))
        arrow = tk.Canvas(inner, width=t.px(14), height=t.px(8), bg=t.BUTTON, highlightthickness=0, bd=0)
        arrow.create_polygon(t.px(1), 0, t.px(13), 0, t.px(7), t.px(7), fill=t.SOFT)
        arrow.pack(side='right', padx=t.px(8))
        for widget in (self, inner, self.picture, self.text, arrow):
            widget.bind('<Button-1>', lambda _: self.open())
        for key in ('<Return>', '<space>', '<Down>'):
            self.bind(key, lambda _: self.open())
        self.bind('<FocusIn>', lambda _: self.configure(bg=t.ACCENT))
        self.bind('<FocusOut>', lambda _: self.configure(bg=t.BUTTON_LINE))
        self.set(value)

    def get(self) -> str:
        return self.value

    def set(self, value):
        value = value if value in CLASSES else ''
        if value == self.value:
            return
        self.value = value
        self.text.configure(text=value or self.none)
        self.picture.pack_forget()
        if value:
            self.picture.configure(image=icon(self, value))
            self.picture.pack(side='left', padx=(t.px(4), 0), before=self.text)

    def open(self):
        if not self.opened:
            self.focus_set()
            self.opened = ClassList(self)

    def pick(self, value):
        self.close()
        if value != self.value:
            self.set(value)
            self.on_pick(value)

    def close(self):
        if self.opened:
            self.opened.destroy()
            self.opened = None
            self.focus_set()


class ClassList(tk.Toplevel):
    def __init__(self, picker):
        super().__init__(picker, bg=t.ACCENT, padx=t.px(2), pady=t.px(2))
        self.withdraw()
        self.overrideredirect(True)
        self.picker, self.cells = picker, []
        inside = tk.Frame(self, bg=t.BUTTON, padx=t.px(6), pady=t.px(6))
        inside.pack()
        for i, value in enumerate((*CLASSES, '')):
            cell = tk.Frame(inside, bg=t.BUTTON, width=t.px(156), height=t.px(38), cursor='hand2')
            cell.pack_propagate(False)
            cell.grid(row=min(i % ROWS if value else ROWS, ROWS), column=i // ROWS if value else 0,
                      columnspan=1 if value else 3, sticky='w')
            if value:
                tk.Label(cell, image=icon(self, value), bg=t.BUTTON, bd=0).pack(side='left', padx=(t.px(5), t.px(8)))
            label(cell, value or picker.none, 14, color=t.INK if value else t.MUTED).pack(
                side='left', padx=0 if value else t.px(8))
            for widget in (cell, *cell.winfo_children()):
                widget.bind('<Enter>', lambda _, at=i: self.mark(at))
                widget.bind('<ButtonRelease-1>', lambda _, v=value: picker.pick(v))
            self.cells.append((value, cell))
        self.at = next(i for i, (value, _) in enumerate(self.cells) if value == picker.value)
        self.mark(self.at)
        self.update_idletasks()
        width, height = self.winfo_reqwidth(), self.winfo_reqheight()
        x, y = picker.winfo_rootx() + picker.winfo_width() - width, picker.winfo_rooty() + picker.winfo_height() + t.px(3)
        if y + height > self.winfo_screenheight():
            y = max(0, picker.winfo_rooty() - height - t.px(3))
        self.geometry(f'+{max(picker.winfo_toplevel().winfo_rootx(), x)}+{y}')
        self.deiconify()
        self.lift()
        for key, step in STEPS.items():
            self.bind(f'<{key}>', lambda _, by=step: self.mark(max(0, min(self.at + by, len(self.cells) - 1))))
        self.bind('<Return>', lambda _: picker.pick(self.cells[self.at][0]))
        self.bind('<Escape>', lambda _: picker.close())
        self.bind('<Button-1>', self._outside)
        self.bind('<FocusOut>', lambda e: e.widget is self and self.after_idle(self._left))
        self.focus_force()
        self.after(10, self._grab)

    def _grab(self):
        """With it, a click anywhere else in the app closes the list."""
        try:
            self.grab_set()
        except tk.TclError:
            pass  # not on screen yet: losing the focus still closes it

    def _outside(self, event):
        if not (0 <= event.x_root - self.winfo_rootx() < self.winfo_width()
                and 0 <= event.y_root - self.winfo_rooty() < self.winfo_height()):
            self.picker.close()

    def _left(self):
        if self.winfo_exists() and self.focus_get() is None:
            self.picker.close()

    def mark(self, at):
        for i in (self.at, at):
            _, cell = self.cells[i]
            color = t.ACCENT_DARK if i == at else t.BUTTON
            for widget in (cell, *cell.winfo_children()):
                widget.configure(bg=color)
        self.at = at
