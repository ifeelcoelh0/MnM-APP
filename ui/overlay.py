"""Three independent panels over the game. No reading or storage lives here.

Locked: clicks go through to the game. Unlocked: panels can be dragged and
show whether they cover a window that is being read.
"""
from __future__ import annotations
import os
import tkinter as tk

import native
from preferences import PANELS
from windows import TITLES, covered
from . import theme as t
from .definitions import MODES, mode_label
from .widgets import RankRows, TimerRows, button, label, set_text

NAMES = {'timers': 'Timers', 'me': 'Os meus números', 'party': 'Party DPS'}
WIDTHS = {'timers': 310, 'me': 310, 'party': 270}
SIZES = {'Pequeno': 0.85, 'Médio': 1.0, 'Grande': 1.25}
MAX_TIMERS = 6


def on_screen(root, x, y, margin=60):
    """Bring a saved position back when its monitor is no longer connected."""
    left, top, width, height = 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()
    if os.name == 'nt':
        import ctypes
        left, top, width, height = (ctypes.windll.user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    return (int(min(max(x, left), left + width - margin)), int(min(max(y, top), top + height - margin)))


class Panel(tk.Toplevel):
    def __init__(self, overlay, name):
        app = overlay.app
        super().__init__(app.root, bg=t.NAV)
        self.withdraw()
        self.overlay, self.name = overlay, name
        self.factor = SIZES[app.prefs['overlay_size']]
        self.title(NAMES[name])
        self.overrideredirect(True)
        self.attributes('-topmost', True)
        self.width = t.px(WIDTHS[name] * self.factor)
        self.bar = tk.Frame(self, bg=t.ACCENT)
        self.bar_text = tk.Label(self.bar, text=NAMES[name], bg=t.ACCENT, fg=t.ACCENT_INK, font=t.font(13, True), anchor='w')
        self.bar_text.pack(side='left', padx=t.px(10), pady=t.px(3))
        self.bar_note = tk.Label(self.bar, text='arrastar', bg=t.ACCENT, fg=t.ACCENT_INK, font=t.font(13), anchor='e')
        self.bar_note.pack(side='right', padx=t.px(10))
        self.body = tk.Frame(self, bg=t.NAV, padx=t.px(13 * self.factor), pady=t.px(11 * self.factor))
        self.body.pack(fill='both', expand=True)
        self.inner = self.width - 2 * t.px(13 * self.factor)
        self.build(self.body)
        self._grabbed = (0, 0)
        self._alpha = None
        self._spread(self)
        self.geometry('+%d+%d' % on_screen(app.root, *app.prefs['panels'].get(name, overlay.default_place(name))))

    def _spread(self, widget):
        widget.bind('<ButtonPress-1>', self._grab)
        widget.bind('<B1-Motion>', self._drag)
        widget.bind('<ButtonRelease-1>', lambda _: self.overlay.moved())
        widget.bind('<ButtonPress-3>', self.overlay.menu)
        for child in widget.winfo_children():
            self._spread(child)

    def _grab(self, event):
        self._grabbed = event.x_root - self.winfo_x(), event.y_root - self.winfo_y()

    def _drag(self, event):
        if not self.overlay.locked:
            self.geometry(f'+{event.x_root - self._grabbed[0]}+{event.y_root - self._grabbed[1]}')

    def rect(self):
        return self.winfo_rootx(), self.winfo_rooty(), self.winfo_width(), self.winfo_height()

    def set_locked(self, locked):
        if locked:
            self.bar.pack_forget()
        else:
            self.bar.pack(fill='x', before=self.body)

    def set_visible(self, visible, opacity):
        """Opacity instead of withdraw: showing a window again could take the
        keyboard from the game."""
        # Below 1.0 so that Windows keeps the layered style click-through needs.
        alpha = round(min(0.99, opacity), 2) if visible else 0.0
        if alpha != self._alpha:
            self._alpha = alpha
            self.attributes('-alpha', alpha)

    def mark_covering(self, hidden):
        color = t.WARN if hidden else t.ACCENT
        for widget in (self.bar, self.bar_text, self.bar_note):
            widget.configure(bg=color)
        self.bar_note.configure(text='tapa a leitura' if hidden else 'arrastar')


class TimersPanel(Panel):
    def build(self, body):
        self.rows = TimerRows(body, self.factor, self.inner)
        self.rows.pack(fill='x')
        self.alert = tk.Label(body, bg=t.NAV, fg=t.WARN, font=t.font(14, True, self.factor), anchor='w', padx=0,
                              justify='left', wraplength=self.inner)
        self.has_content = False

    def show(self, view):
        rows = view.timers[:MAX_TIMERS]
        self.rows.show(rows or ([] if self.overlay.locked else [('0 s', 'Alvo', 'Habilidade', '', 0, False)]))
        if view.alert:
            set_text(self.alert, view.alert)
            if not self.alert.winfo_manager():
                self.alert.pack(anchor='w', pady=(t.px(8), 0))
        elif self.alert.winfo_manager():
            self.alert.pack_forget()
        self.has_content = bool(rows or view.alert)


class MePanel(Panel):
    has_content = True

    def build(self, body):
        self.numbers = []
        line = tk.Frame(body, bg=t.NAV, width=self.inner)
        line.pack(fill='x')
        for i in range(3):
            line.columnconfigure(i, weight=1, uniform='n')
            cell = tk.Frame(line, bg=t.NAV)
            cell.grid(row=0, column=i, sticky='w')
            value = tk.Label(cell, bg=t.NAV, fg=t.INK, font=t.font(22, True, self.factor), anchor='w')
            value.pack(anchor='w')
            name = tk.Label(cell, bg=t.NAV, fg=t.MUTED, font=t.font(13, False, self.factor), anchor='w')
            name.pack(anchor='w')
            self.numbers.append((value, name))
        line.rowconfigure(0, minsize=t.px(46 * self.factor))
        tk.Frame(body, bg=t.NAV, width=self.inner, height=0).pack()
        self.problem = tk.Label(body, bg=t.NAV, fg=t.WARN, font=t.font(13, False, self.factor), anchor='w')

    def show(self, view):
        for (value, name), (number, short) in zip(self.numbers, view.short_stats):
            set_text(value, number)
            set_text(name, short)
        if view.problem:
            set_text(self.problem, view.problem)
            if not self.problem.winfo_manager():
                self.problem.pack(anchor='w', pady=(t.px(4), 0))
        elif self.problem.winfo_manager():
            self.problem.pack_forget()


class PartyPanel(Panel):
    has_content = True

    def build(self, body):
        self.title_line = tk.Label(body, bg=t.NAV, fg=t.MUTED, font=t.font(13, False, self.factor), anchor='w', padx=0)
        self.title_line.pack(fill='x', pady=(0, t.px(6 * self.factor)))
        self.rows = RankRows(body, self.factor, self.inner)
        self.rows.pack(fill='x')

    def show(self, view):
        set_text(self.title_line, view.mode_text)
        self.rows.show(view.ranking)


KINDS = {'timers': TimersPanel, 'me': MePanel, 'party': PartyPanel}


class Overlay:
    def __init__(self, app):
        self.app = app
        self.locked = app.prefs['overlay_locked']
        self.hidden = False
        self.behind = False  # another program is in front of the game
        self.panels: dict[str, Panel] = {}
        self.toolbar = None
        self.rebuild()

    def default_place(self, name):
        w, h = self.app.root.winfo_screenwidth(), self.app.root.winfo_screenheight()
        return {'timers': (t.px(24), t.px(90)), 'me': ((w - t.px(310)) // 2, h * 3 // 5),
                'party': (w - t.px(300), t.px(150))}[name]

    def wanted(self, name):
        return not self.hidden and self.app.prefs[f'show_{name}']

    def rebuild(self):
        """After a change of size or of which panels are on."""
        for panel in self.panels.values():
            panel.destroy()
        self.panels = {name: KINDS[name](self, name) for name in PANELS if self.wanted(name)}
        if self.app.view is not None:
            self.render(self.app.view)
        for panel in self.panels.values():
            panel.set_locked(self.locked)
            panel.deiconify()
            panel.update_idletasks()  # creates the outer window that refresh_style changes
        self._show_toolbar()
        self.refresh_style()

    def _show_toolbar(self):
        if self.toolbar is not None:
            self.toolbar.destroy()
            self.toolbar = None
        if self.locked or not self.panels:
            return
        bar = self.toolbar = tk.Toplevel(self.app.root, bg=t.NAV, padx=t.px(14), pady=t.px(10))
        bar.overrideredirect(True)
        bar.attributes('-topmost', True)
        self.hint = label(bar, '', 14)
        self.hint.pack(side='left', padx=(0, t.px(16)))
        button(bar, 'Trancar overlay', lambda: self.app.lock_overlay(True), primary=True).pack(side='left')
        self.check_covered()
        bar.update_idletasks()
        bar.geometry(f'+{(bar.winfo_screenwidth() - bar.winfo_reqwidth()) // 2}+{t.px(16)}')

    def set_locked(self, locked):
        self.locked = locked
        for panel in self.panels.values():
            panel.set_locked(locked)
        self._show_toolbar()
        if self.app.view is not None:
            self.render(self.app.view)
        self.refresh_style()

    def set_hidden(self, hidden):
        if hidden != self.hidden:
            self.hidden = hidden
            self.rebuild()

    def refresh_style(self):
        """Opacity and click-through; cheap enough to repeat."""
        for panel in self.panels.values():
            visible = not self.locked or (not self.behind and panel.has_content)
            panel.set_visible(visible, self.app.opacity.get())
            native.set_click_through(panel, self.locked)

    def covering(self) -> dict[str, list[str]]:
        """Panels over a window that is being read, and which windows."""
        regions = self.app.regions()
        return {name: hidden for name, panel in self.panels.items() if (hidden := covered(panel.rect(), regions))}

    def check_covered(self):
        found = self.covering()
        for name, panel in self.panels.items():
            panel.mark_covering(name in found)
        text = 'Arrasta os painéis para onde quiseres.'
        if found:
            name, hidden = next(iter(found.items()))
            text = f'Afasta o painel {NAMES[name]} da {TITLES[hidden[0]].lower()}.'
        if self.toolbar is not None:
            set_text(self.hint, text)
        return found

    def moved(self):
        if not self.locked:
            self.app.prefs['panels'].update({n: [p.winfo_x(), p.winfo_y()] for n, p in self.panels.items()})
            self.check_covered()
            self.app.save_preferences()

    def menu(self, event):
        menu = tk.Menu(self.app.root, tearoff=0)
        for mode in MODES:
            menu.add_radiobutton(label=mode_label(mode, self.app.prefs['dps_window']), value=mode, variable=self.app.mode)
        menu.add_separator()
        menu.add_command(label='Trancar overlay', command=lambda: self.app.lock_overlay(True))
        menu.add_command(label='Definições', command=self.app.show_settings)
        menu.add_command(label='Ocultar overlay', command=self.app.hide_overlay)
        menu.tk_popup(event.x_root, event.y_root)

    def render(self, view):
        for panel in self.panels.values():
            panel.show(view)

    def destroy(self):
        for window in [*self.panels.values(), self.toolbar]:
            if window is not None:
                window.destroy()
        self.panels, self.toolbar = {}, None
