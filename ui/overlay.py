"""The overlay: a small bar that takes clicks and, attached to it, a body that lets them through.

The bar moves the overlay, changes its size and controls the session. Minimized,
only the bar is on screen. No reading or storage lives here.
"""
from __future__ import annotations
import time
import tkinter as tk

import native
from preferences import CHOICES
from windows import TITLES, covered
from . import ornaments, theme as t
from .definitions import MODES, mode_label
from .view import details
from .widgets import EffectRows, IconButton, RankRows, TableRows, fit, set_text, wrap_to_width

WIDTH = 350
SIZES = {'Small': 0.9, 'Medium': 1.0, 'Large': 1.25}
LEVELS = CHOICES['overlay_level'][0]
MINIMIZED, NORMAL, EXPANDED = LEVELS
MAX_TIMERS = {NORMAL: 6, EXPANDED: 4}
CONFIRM_S = 3  # ending a session takes two clicks, the second within this time


class Window(tk.Toplevel):
    def __init__(self, app, title):
        super().__init__(app.root, bg=t.NAV)
        self.withdraw()
        self.title(title)
        self.overrideredirect(True)
        self.attributes('-topmost', True)
        self._alpha = self._at = None

    def set_visible(self, visible, opacity):
        """Opacity instead of withdraw: showing a window again could take the
        keyboard from the game."""
        # Below 1.0 so that Windows keeps the layered style click-through needs.
        alpha = round(min(0.99, opacity), 2) if visible else 0.0
        if alpha != self._alpha:
            self._alpha = alpha
            self.attributes('-alpha', alpha)

    @property
    def visible(self):
        return bool(self._alpha)

    def move(self, x, y):
        if (x, y) != self._at:
            self._at = x, y
            self.geometry(f'+{x}+{y}')

    def rect(self):
        return self.winfo_rootx(), self.winfo_rooty(), self.winfo_width(), self.winfo_height()


class Bar(Window):
    """The user's DPS, the time of the fight, one line of text and the buttons."""
    def __init__(self, overlay, factor):
        super().__init__(overlay.app, 'M&M Overlay')
        self.overlay, app = overlay, overlay.app
        def u(size):
            return t.px(size * factor)
        pad = u(8)
        self.configure(padx=pad + u(4), pady=u(8))
        ornaments.Frame(self, factor)
        top, size = tk.Frame(self, bg=t.NAV), u(26)
        top.pack(fill='x')
        grip = tk.Canvas(top, width=pad, height=size, bg=t.NAV, highlightthickness=0, bd=0)
        for x in (1, 5):
            for y in (5, 11, 17, 23):
                grip.create_rectangle(u(x), u(y), u(x) + u(2), u(y) + u(2), fill=t.OTHER_BAR, width=0)
        grip.pack(side='left', padx=(0, pad))
        def part(parent, size, bold, color):
            return tk.Label(parent, bg=t.NAV, fg=color, font=t.font(size, bold, factor), anchor='w', bd=0, padx=0, pady=0)
        self.dps, self.unit = part(top, 18, True, t.INK), part(top, 13, False, t.MUTED)
        self.fight, self.line = part(top, 15, False, t.SOFT), part(self, 13, False, t.MUTED)
        self.unit.configure(text='DPS')
        self.dps.pack(side='left')
        self.unit.pack(side='left', padx=(u(4), 0), pady=(u(3), 0))
        self.buttons = {}
        buttons = tk.Frame(top, bg=t.NAV)
        buttons.pack(side='right')
        for name, icon, command in (('minus', 'minus', lambda: overlay.step(-1)), ('plus', 'plus', lambda: overlay.step(1)),
                                    ('run', 'play', app.toggle_run),
                                    ('end', 'stop', lambda: overlay.confirm('end', app.end_session)),
                                    ('restart', 'restart', lambda: overlay.confirm('restart', app.new_session))):
            b = self.buttons[name] = IconButton(buttons, icon, command, size, overlay.set_hint)
            b.pack(side='left', padx=(pad if name == 'run' else u(3), 0))
        self.fight.pack(side='right', padx=(0, pad))
        self.room = t.px(WIDTH * factor) - 2 * (pad + u(4))
        tk.Frame(self, bg=t.NAV, width=self.room, height=u(4)).pack()  # the width of the body
        self.line.pack(fill='x')
        self.line_font = t.font(13, False, factor)
        for widget in (self, grip, top, self.dps, self.unit, self.fight, self.line):
            widget.configure(cursor='fleur')
            widget.bind('<ButtonPress-1>', self._grab)
            widget.bind('<B1-Motion>', self._drag)
            widget.bind('<ButtonRelease-1>', lambda _: overlay.moved())
        self._right_click(self)

    def _right_click(self, widget):
        widget.bind('<ButtonPress-3>', self.overlay.menu)
        for child in widget.winfo_children():
            self._right_click(child)

    def _grab(self, event):
        self._grabbed = event.x_root - self.winfo_x(), event.y_root - self.winfo_y()

    def _drag(self, event):
        self.overlay.place(event.x_root - self._grabbed[0], event.y_root - self._grabbed[1], (event.x_root, event.y_root))

    def show(self, view, text, color):
        set_text(self.dps, view.dps)
        set_text(self.fight, view.fight)
        self.show_line(text, color)

    def show_line(self, text, color):
        set_text(self.line, fit(text, self.line_font, self.room), fg=color)


class Body(Window):
    """The enemy being fought, timers and party; expanded, also the user's damage, misses, resists and healing."""
    def __init__(self, overlay, factor):
        super().__init__(overlay.app, 'M&M Overlay details')
        pad = t.px(14 * factor)
        inner = t.px(WIDTH * factor) - 2 * pad
        self.configure(padx=pad, pady=t.px(12 * factor))
        ornaments.Frame(self, factor)
        self.gap = t.px(12 * factor)
        self.alert = tk.Label(self, bg=t.NAV, fg=t.WARN, font=t.font(14, True, factor), anchor='w', justify='left',
                              bd=0, padx=0, pady=0, wraplength=inner)
        self.target = tk.Frame(self, bg=t.NAV)
        self.target_font, self.inner = t.font(15, True, factor), inner
        self.target_name = tk.Label(self.target, bg=t.NAV, fg=t.INK, font=self.target_font, anchor='w', bd=0, padx=0, pady=0)
        self.target_name.pack(fill='x')
        self.on_target = EffectRows(self.target, factor, inner)
        self.timers = EffectRows(self, factor, inner)
        self.party = tk.Frame(self, bg=t.NAV)
        self.metric = tk.Label(self.party, bg=t.NAV, fg=t.MUTED, font=t.font(13, False, factor), anchor='w', bd=0, padx=0)
        self.metric.pack(fill='x', pady=(0, t.px(5 * factor)))
        self.ranking = RankRows(self.party, factor, inner)
        self.ranking.pack(fill='x')
        self.tables = TableRows(self, factor, inner)
        self.parts = [self.alert, self.target, self.timers, self.party, self.tables]
        self._packed = []
        self._details_at = None

    def arrange(self, wanted):
        if wanted != self._packed:
            for part in self._packed:
                part.pack_forget()
            for i, part in enumerate(wanted):
                part.pack(fill='x', pady=(self.gap if i else 0, 0))
            self._packed = wanted

    @property
    def has_content(self):
        return bool(self._packed)

    def show_timers(self, view, prefs):
        level = prefs['overlay_level']
        room = MAX_TIMERS.get(level, 0) if prefs['show_timers'] else 0
        here = view.on_target[:room]
        rows = view.elsewhere[:room - len(here)]
        self.timers.show(rows)
        set_text(self.target_name, fit(view.target, self.target_font, self.inner))
        self.on_target.show(here)
        if bool(here) != bool(self.on_target.winfo_manager()):
            self.on_target.pack(fill='x', pady=(self.gap // 2, 0)) if here else self.on_target.pack_forget()
        set_text(self.alert, view.alert or self.alert.cget('text'))
        shown = {self.alert: view.alert, self.target: room and view.target, self.timers: rows, self.party: prefs['show_party'] or level == EXPANDED,
                 self.tables: level == EXPANDED and self.tables._data}
        self.arrange([part for part in self.parts if shown[part] and level != MINIMIZED])

    def show(self, view, app):
        level = app.prefs['overlay_level']
        if level != MINIMIZED:
            set_text(self.metric, view.mode_text)
            self.ranking.show(view.ranking)
        if level == EXPANDED and self._details_at != app.personal.version:
            self._details_at = app.personal.version
            lines = []
            for columns, rows in details(app).items():
                lines += [('', '', '', '')] * bool(lines) + [(*columns, True), *rows]
            self.tables.show(lines)
        self.show_timers(view, app.prefs)


class Overlay:
    def __init__(self, app):
        self.app = app
        self.behind = False  # another program is in front of the game
        self.bar: Bar | None = None
        self.body: Body | None = None
        self.hint = ''
        self._armed, self._armed_until = '', 0.0
        self._above = False
        self.rebuild()

    @property
    def hidden(self):
        return self.bar is None

    @property
    def level(self):
        return self.app.prefs['overlay_level']

    def rebuild(self):
        """At the start and after a change of size."""
        self.destroy()
        factor = SIZES[self.app.prefs['overlay_size']]
        self.bar, self.body = Bar(self, factor), Body(self, factor)
        self.body.bind('<Configure>', lambda e: e.widget is self.body and self.place())
        if self.app.view is not None:
            self.render(self.app.view)
        for window in (self.bar, self.body):
            window.set_visible(False, 0)  # never at the wrong place, not even for a moment
            window.deiconify()
            window.update_idletasks()  # creates the outer window that refresh_style changes
        self.place()
        self.refresh_style()

    def destroy(self):
        for window in (self.bar, self.body):
            if window is not None:
                window.destroy()
        self.bar = self.body = None

    def set_hidden(self, hidden):
        if hidden != self.hidden:
            self.destroy() if hidden else self.rebuild()

    # Place and size
    def place(self, x=None, y=None, pointer=None):
        """Inside one monitor, with the body under the bar, or over it when it does not fit."""
        bar, body, root = self.bar, self.body, self.app.root
        if bar is None:
            return
        width, height = bar.winfo_reqwidth(), bar.winfo_reqheight()
        if x is None:
            x, y = bar._at or self.app.prefs['overlay_at'] or (root.winfo_screenwidth() - width - t.px(24), t.px(150))
        left, top, right, bottom = native.monitor_at(*(pointer or (x + width // 2, y + height // 2))) or (
            0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
        x, y = max(left, min(x, right - width)), max(top, min(y, bottom - height))
        bar.move(x, y)
        tall = body.winfo_reqheight()
        over, under = y - tall >= top, y + height + tall <= bottom
        if over != under:
            self._above = over
        elif not over:
            self._above = y - top > bottom - y - height  # fits nowhere: the larger side
        body.move(x, y - tall if self._above else y + height)

    def moved(self):
        if self.bar._at:
            self.app.prefs['overlay_at'] = list(self.bar._at)
            self.show_line()
            self.app.save_preferences()

    def step(self, by):
        at = LEVELS.index(self.level) + by
        if 0 <= at < len(LEVELS):
            self.app.set_overlay_level(LEVELS[at])

    def covering(self) -> list[str]:
        """Windows being read that are under the overlay."""
        regions = self.app.areas()
        return sorted({name for window in (self.bar, self.body) if window is not None and window.visible
                       for name in covered(window.rect(), regions)})

    def refresh_style(self):
        """Opacity and click-through; cheap enough to repeat."""
        if self.bar is None:
            return
        opacity, on = self.app.opacity.get(), not self.behind
        self.bar.set_visible(on, opacity)
        self.body.set_visible(on and self.body.has_content, opacity)
        native.set_click_through(self.bar, not on)
        native.set_click_through(self.body, True)

    # Session buttons
    def confirm(self, name, action):
        """No question in a window: it would take the keyboard from the game."""
        if self._armed == name and time.time() < self._armed_until:
            self._armed = ''
            action()
        else:
            self._armed, self._armed_until = name, time.time() + CONFIRM_S
        self.show_line()

    def set_hint(self, text):
        self.hint = text
        if not text:
            self._armed = ''  # the pointer left the button
        self.show_line()

    def line(self) -> tuple[str, str]:
        """The one line of text of the bar, most important first."""
        app, view = self.app, self.app.view
        if self._armed and time.time() < self._armed_until:
            return {'end': 'Click again to end and save', 'restart': 'Click again to restart'}[self._armed], t.WARN
        if self.hint:
            return self.hint, t.SOFT
        hidden = self.covering()
        if hidden:
            return f'Covers the {TITLES[hidden[0]].lower()}: move it', t.WARN
        alone = self.level == MINIMIZED or not app.prefs['show_timers']
        if view.alert and self.level == MINIMIZED:
            return view.alert, t.WARN
        text, fine = app.capture_quality()
        if app.capturing and alone and view.next_timer:
            clock, ability, target, low = view.next_timer
            return f'{clock}  {ability}: {target}', t.WARN if low else t.INK
        return text, t.MUTED if fine or not (app.capturing or app.stopped_by) else t.WARN

    def show_line(self):
        if self.bar is not None and self.app.view is not None:
            self.bar.show_line(*self.line())

    def menu(self, event):
        app, menu = self.app, tk.Menu(self.app.root, tearoff=0)
        for mode in MODES:
            menu.add_radiobutton(label=mode_label(mode, app.prefs['dps_window']), value=mode, variable=app.mode)
        menu.add_separator()
        menu.add_command(label='Settings', command=app.show_settings)
        menu.add_command(label='Hide overlay', command=app.hide_overlay)
        menu.tk_popup(event.x_root, event.y_root)

    # Content
    def show_timers(self, view):
        if self.bar is not None:
            self.body.show_timers(view, self.app.prefs)
            self.show_line()

    def render(self, view):
        if self.bar is None:
            return
        app, buttons = self.app, self.bar.buttons
        self.bar.show(view, *self.line())
        self.body.show(view, app)
        buttons['minus'].show('minus', 'Show less', self.level != MINIMIZED)
        buttons['plus'].show('plus', 'Show more', self.level != EXPANDED)
        started = app.session_started()
        buttons['run'].show(*(('pause', 'Pause') if app.capturing else
                              ('play', 'Resume' if started else 'Start tracking')))
        buttons['end'].show('stop', 'End session and save', started)
        buttons['restart'].show('restart', 'Save and restart')
