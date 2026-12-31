"""Main window: Combat, Group, Sessions, Settings and the first steps.

Pages only call public actions of App. Reading, storage and session changes
stay in App and the engine.
"""
from __future__ import annotations
from datetime import datetime
import os
import re
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from engine import PLACEHOLDER
from preferences import CHOICES, parse_shortcut
from session_history import enumerate_archives, inspect_archive
from timers import GROUP
from windows import COMBINED, MEMBERS, PARTY, PERSONAL, TARGET, TITLES
from . import ornaments, theme as t
from .definitions import APP_NAME, APP_VERSION, MODES, fmt_clock, fmt_number, mode_label
from .class_picker import ClassPicker
from .icons import forget as forget_icons, icon
from .start_screen import StartScreen
from .view import LAYOUTS, role_of
from .widgets import (Choice, RankRows, ScrollArea, Section, Switch, Table, TimerRows, button, forget_measures,
                      label, set_text, title, wrap_to_width)

NO_CLASS = 'Choose class'
BIG_ARCHIVE = 2_000_000  # bytes; larger ones are read without freezing the window


class MainWindow(tk.Frame):
    NAV = [('setup', 'Guide'), ('combat', 'Combat'), ('group', 'Group'), ('sessions', 'Sessions'), ('settings', 'Settings')]

    def __init__(self, app):
        forget_measures()
        forget_icons()
        t.setup(app.root)
        super().__init__(app.root, bg=t.BG)
        self.app = app
        self.pack(fill='both', expand=True)
        footer = tk.Label(self, textvariable=app.status, bg=t.NAV, fg=t.SOFT, font=t.font(13), anchor='w',
                          padx=t.px(16), pady=t.px(7))
        footer.pack(side='bottom', fill='x')
        nav = tk.Frame(self, bg=t.NAV, width=t.px(204), padx=t.px(12), pady=t.px(16))
        nav.pack(side='left', fill='y')
        nav.pack_propagate(False)
        self.emblem = ornaments.emblem(nav)
        tk.Label(nav, image=self.emblem, bg=t.NAV, bd=0).pack(pady=(0, t.px(4)))
        for line, size in zip(APP_NAME.split(), (27, 20)):
            title(nav, line, size).pack()
        ornaments.rule(nav, t.px(150)).pack(pady=(t.px(8), t.px(12)))
        self.nav_buttons = {}
        for page, name in self.NAV:
            b = tk.Button(nav, text=name, command=lambda p=page: self.show_page(p), relief='flat', bd=0, anchor='w',
                          padx=t.px(12), pady=t.px(9), activebackground=t.LINE, activeforeground=t.ACCENT_TEXT,
                          highlightthickness=1, highlightbackground=t.NAV, highlightcolor=t.ACCENT, cursor='hand2')
            if page != 'setup':  # refresh_regions places it
                b.pack(fill='x', pady=1)
            self.nav_buttons[page] = b
        label(nav, f'v{APP_VERSION}', 12, color=t.MUTED).pack(side='bottom', anchor='w', padx=t.px(12))
        app.live_button = button(nav, 'Start tracking', app.toggle_run, primary=True)
        app.live_button.pack(side='bottom', fill='x', padx=t.px(12), pady=(t.px(12), t.px(16)))
        self.update_button = button(nav, '', app.updater.press)  # shown only when there is a new version
        self.health = tk.Frame(nav, bg=t.NAV)
        self.health.pack(side='bottom', fill='x', padx=t.px(12))
        self.health_rows = {}
        area = tk.Frame(self, bg=t.BG)
        area.pack(side='left', fill='both', expand=True)
        area.grid_rowconfigure(1, weight=1)
        area.grid_columnconfigure(0, weight=1)
        self.suggestion = SuggestionBar(area, app)
        self.pages = {}
        for key, kind in (('setup', SetupPage), ('combat', CombatPage), ('group', GroupPage), ('sessions', SessionsPage),
                          ('settings', SettingsPage)):
            page = self.pages[key] = kind(area, app)
            page.grid(row=1, column=0, sticky='nsew')
        self.selected_page, self.start_screen = '', None
        self.refresh_regions()
        self.show_page('combat' if app.region else 'setup')
        self.start_screen = StartScreen(self, app, self.leave_start, lambda: self.show_page('setup'))
        self.start_screen.place(relwidth=1, relheight=1)

    def leave_start(self):
        if self.start_screen:
            self.start_screen.destroy()
            self.start_screen = None

    def show_page(self, name):
        if name not in self.pages:
            raise ValueError(name)
        self.keep_typed()
        self.leave_start()
        self.selected_page = name
        for key, b in self.nav_buttons.items():
            on = key == name
            b.configure(bg=t.ACCENT_DARK if on else t.NAV, fg=t.ACCENT_TEXT if on else t.SOFT, font=t.font(15, on))
        self.pages[name].tkraise()
        self.pages[name].opened()
        if self.app.view is not None:
            self.pages[name].update_view(self.app.view)

    def update_view(self, view):
        """Only the page on screen is refreshed."""
        self.pages[self.selected_page].update_view(view)
        self.update_health()

    def keep_typed(self):
        """The name written in the first steps counts without a button to save it."""
        if self.selected_page == 'setup':
            self.pages['setup'].save_name()

    def refresh_regions(self):
        guide = self.nav_buttons['setup']  # first until there is something to read, then last
        guide.pack_forget()
        if self.app.region:
            guide.pack(fill='x', pady=1, after=self.nav_buttons['settings'])
        else:
            guide.pack(fill='x', pady=1, before=self.nav_buttons['combat'])
        for page in ('setup', 'settings'):
            self.pages[page].refresh()

    def show_suggestions(self, found):
        self.suggestion.show(found)

    def show_update(self, updater):
        if updater.release:
            set_text(self.update_button, updater.text if updater.busy else 'Update')
            if not self.update_button.winfo_manager():
                self.update_button.pack(side='bottom', fill='x', padx=t.px(12), before=self.health)
        self.pages['settings'].show_update(updater)
        if self.start_screen:
            self.start_screen.show(updater)

    def update_health(self):
        states = self.app.window_states()
        if list(self.health_rows) != list(states):
            for child in self.health.winfo_children():
                child.destroy()
            self.health_rows = {}
            for window in states:
                line = tk.Frame(self.health, bg=t.NAV)
                line.pack(fill='x', pady=1)
                label(line, SHORT_TITLES[window], 13, color=t.SOFT).pack(side='left')
                self.health_rows[window] = label(line, '', 13)
                self.health_rows[window].pack(side='right')
        for window, (text, fine) in states.items():
            set_text(self.health_rows[window], text, fg=t.ACCENT if fine else t.WARN if self.app.capturing else t.MUTED)
        set_text(self.app.live_button, 'Pause' if self.app.capturing else 'Start tracking')


class SuggestionBar(tk.Frame):
    """One question at a time about who is in the party, above every page."""
    def __init__(self, parent, app):
        super().__init__(parent, bg=t.PANEL, padx=t.px(22), pady=t.px(10))
        self.app, self.shown, self.owner = app, None, tk.StringVar()

    def show(self, found):
        first = found[0] if found else None
        sure = sum(s.kind == 'player' and s.certain for s in found)
        # Another count of results is not another question, and must not close the list of owners.
        state = first and (first.key, first.other, first.certain, sure, len(found), tuple(self.app.config.members))
        if state == self.shown:
            return
        self.shown = state
        for child in self.winfo_children():
            child.destroy()
        if not first:
            self.grid_remove()
            return
        text, yes, no = suggestion_text(first)
        buttons = tk.Frame(self, bg=t.PANEL)
        buttons.pack(side='right')
        answer = self.app.answer_suggestion
        if first.kind == 'pet':
            self.owner.set(first.other)
            ttk.Combobox(buttons, textvariable=self.owner, values=self.app.config.members, state='readonly', width=16,
                         font=t.font(14)).pack(side='left', padx=(0, t.px(8)))
        self.yes = button(buttons, yes, lambda: self.accept(first), primary=True)
        self.yes.pack(side='left')
        if sure > 1 and first.kind == 'player':
            button(buttons, f'Add all {sure}', self.app.add_suggested_players).pack(side='left', padx=(t.px(8), 0))
        self.no = button(buttons, no, lambda: answer(first, False))
        self.no.pack(side='left', padx=(t.px(8), 0))
        more = f'   (1 of {len(found)})' if len(found) > 1 else ''
        note = label(self, text + more, 14)
        note.pack(side='left', fill='x', expand=True, padx=(0, t.px(16)))
        wrap_to_width(note, note)
        self.grid(row=0, column=0, sticky='ew')

    def accept(self, suggestion):
        if suggestion.kind == 'pet' and not self.owner.get():
            self.app.status.set(f'Choose the owner of {suggestion.name} first.')
            return
        self.app.answer_suggestion(suggestion, True, self.owner.get())


def suggestion_text(s) -> tuple[str, str, str]:
    """(question, yes, no)"""
    if s.kind == 'player':
        looks = f' Probably {"an" if s.other[0] in "AEIOU" else "a"} {s.other}.' if s.other else ''
        if s.certain:
            return f'{s.name} is in your party, but not in Group.{looks}', 'Add', 'No'
        return f'{s.name} is fighting beside you.{looks} In your party?', 'Add', 'No'
    if s.kind == 'pet':
        return f'{s.name} looks like a pet. Whose is it?', 'Add pet', 'Not a pet'
    if s.kind == 'same':
        return f'Are {s.name} and {s.other} the same player?', 'Yes', 'No'
    return f'The game writes {s.name}, and your group has {s.other}. Change it?', 'Change', 'No'


SHORT_TITLES = {COMBINED: 'Combat', PERSONAL: 'Personal', PARTY: 'Party'}


class Page(ScrollArea):
    TITLE = ''

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.head = tk.Frame(self.body, bg=t.BG)
        self.head.pack(fill='x', pady=(0, t.px(6)))
        title(self.head, self.TITLE, 28).pack(side='left')
        ornaments.rule(self.body).pack(fill='x', pady=(0, t.px(14)))
        self.build()

    def build(self): ...
    def opened(self): ...
    def update_view(self, view): ...
    def refresh(self): ...

    def section(self, name, parent=None):
        s = Section(parent or self.body, name)
        s.pack(fill='x', pady=(0, t.px(16)))
        return s


def class_picker(parent, value, on_pick, none=NO_CLASS):
    return ClassPicker(parent, value, on_pick, none)


class CombatPage(Page):
    TITLE = 'Combat'

    def build(self):
        app = self.app
        button(self.head, 'New session', app.new_session).pack(side='right')
        self.end_button = button(self.head, 'End session', app.end_session)
        self.end_button.pack(side='right', padx=(0, t.px(8)))
        self.overlay_button = button(self.head, 'Show overlay', app.toggle_overlay)
        self.overlay_button.pack(side='right', padx=t.px(8))
        self.class_box = class_picker(self.head, app.my_class.get(), lambda c: app.set_class(app.config.player_name, c))
        self.class_box.pack(side='right')
        strip = tk.Frame(self.body, bg=t.BG)
        strip.pack(fill='x', pady=(0, t.px(18)))
        self.numbers = []
        for i in range(4):
            cell = tk.Frame(strip, bg=t.BG)
            cell.pack(side='left', padx=(0, t.px(36)))
            pair = label(cell, '0.0', 28, True), label(cell, '', 13, color=t.MUTED)
            for part in pair:
                part.pack(anchor='w')
            self.numbers.append(pair)
        columns = tk.Frame(self.body, bg=t.BG)
        columns.pack(fill='both', expand=True)
        columns.columnconfigure(0, weight=1)
        self.left = tk.Frame(columns, bg=t.BG)
        self.left.grid(row=0, column=0, sticky='new')
        party = Section(columns, 'Party')
        party.grid(row=0, column=1, sticky='ne', padx=(t.px(16), 0))
        self.mode_box = ttk.Combobox(party, state='readonly', width=22, font=t.font(14))
        self.mode_box.pack(fill='x', pady=(0, t.px(14)))
        self.mode_box.bind('<<ComboboxSelected>>', self._mode_picked)
        self.rank = RankRows(party, width=t.px(230))
        self.rank.pack(fill='x')
        tk.Frame(party, bg=t.LINE, height=1).pack(fill='x', pady=t.px(12))
        foot = tk.Frame(party, bg=t.PANEL)
        foot.pack(fill='x')
        label(foot, 'Total', color=t.MUTED).pack(side='left')
        self.total = label(foot, '', bold=True)
        self.total.pack(side='right')
        self._layout = self._tables_at = None
        self.blocks = {}

    def _mode_picked(self, _):
        self.mode_box.selection_clear()
        self.app.mode.set(MODES[self.mode_box.current()])

    def _arrange(self, layout):
        """The same blocks for every class; the class decides which and in what order."""
        self._layout, self._tables_at = layout, None
        for child in self.left.winfo_children():
            child.destroy()
        self.blocks = {}
        for names in layout:
            row = tk.Frame(self.left, bg=t.BG)
            row.pack(fill='x', pady=(0, t.px(16)))
            for i, name in enumerate(names):
                row.columnconfigure(i, weight=WEIGHTS.get(name, 2), uniform='block')
                BLOCKS[name](self, row).grid(row=0, column=i, sticky='nsew', padx=(t.px(16) if i else 0, 0))

    def _timers(self, parent, name, title, empty, by_hand=False):
        section = Section(parent, title)
        if by_hand:
            button(section.head, 'Add timer', lambda: TimerDialog(self.app)).pack(side='right')
        note = label(section, empty, color=t.MUTED)
        note.pack(anchor='w')
        rows = TimerRows(section, width=t.px(200))
        self.blocks[name] = rows, note
        return section

    def _table(self, parent, name, title, columns, empty):
        section = Section(parent, title)
        table = Table(section, columns, empty)
        table.pack(fill='x')
        self.blocks[name] = table
        return section

    def _heal(self, parent):
        section = Section(parent, 'Your healing')
        self.blocks['heal'] = Table(section, [('Target', 180), ('Heals', 70), ('Healed', 90)], 'No heals yet.')
        self.blocks['heal_ability'] = Table(section, [('Ability', 180), ('Heals', 70), ('Healed', 90)])
        self.blocks['heal'].pack(fill='x')
        self.blocks['heal_ability'].pack(fill='x', pady=(t.px(8), 0))
        return section

    def _resists(self, parent):
        section = self._table(parent, 'resists', 'Resists', [('Ability', 150), ('Casts', 62), ('Resisted', 68), ('%', 44)],
                              'No resists yet.')
        self.last_resist = label(section, '', color=t.WARN)
        self.last_resist.pack(fill='x', pady=(t.px(8), 0))
        wrap_to_width(self.last_resist, section, t.px(2 * Section.PAD))
        return section

    def opened(self):
        self.refresh()

    def refresh(self):
        app = self.app
        self.class_box.set(app.my_class.get())
        window = app.prefs['dps_window']
        self.mode_box.configure(values=[mode_label(m, window) for m in MODES])
        self.mode_box.set(mode_label(app.mode.get(), window))

    def update_view(self, view):
        app = self.app
        layout = LAYOUTS[role_of(app.my_class.get())]
        if view.by_group.get('mez') and ('mez',) not in layout:
            layout = (('mez',),) + layout
        if layout != self._layout:
            self._arrange(layout)
        for (value, name), (number, text) in zip(self.numbers, view.stats):
            set_text(value, number)
            set_text(name, text)
        self.rank.show(view.ranking)
        set_text(self.total, view.party_total)
        self.end_button.configure(state='normal' if app.session_started() else 'disabled')
        set_text(self.overlay_button, 'Hide overlay' if app.overlay and not app.overlay.hidden else 'Show overlay')
        self.show_timers(view)
        if self._tables_at != app.personal.version:
            self._tables_at = app.personal.version
            self._show_tables(app.personal)

    def show_timers(self, view):
        for name, group in (('mez', 'mez'), ('debuffs', 'debuff'), ('buffs', 'buff')):
            if name in self.blocks:
                rows, note = self.blocks[name]
                data = view.by_group.get(group, [])
                if bool(data) != bool(rows.winfo_manager()):
                    if data:
                        note.pack_forget()
                        rows.pack(fill='x')
                    else:
                        rows.pack_forget()
                        note.pack(anchor='w')
                rows.show(data)

    def _show_tables(self, mine):
        number = fmt_number
        if 'damage' in self.blocks:
            self.blocks['damage'].show_rows([(name, number(hits), number(missed), f'{percent:.0f}%', number(amount))
                                             for name, hits, missed, percent, amount in mine.damage_rows()[:12]])
        if 'taken' in self.blocks:
            self.blocks['taken'].show_rows([(n, number(c), number(a)) for n, c, a in mine.ordered(mine.taken)[:8]])
        if 'heal' in self.blocks:
            self.blocks['heal'].show_rows([(n, number(c), number(a)) for n, c, a in mine.ordered(mine.heal_target)[:6]])
            self.blocks['heal_ability'].show_rows(
                [(n, number(c), number(a)) for n, c, a in mine.ordered(mine.heal_ability)[:8]])
        if 'resists' in self.blocks:
            self.blocks['resists'].show_rows(
                [(r['ability'], '–' if r['attempts'] is None else r['attempts'], r['resisted'] + r['immune'],
                  '–' if r['percent'] is None else f'{r["percent"]:.0f}%') for r in self.app.resists()[:8]])
            last = mine.last_resist
            set_text(self.last_resist, f'Last: {last.ability} on {last.target}, '
                     f'{datetime.fromtimestamp(last.timestamp):%H:%M:%S}' if last else '')


WEIGHTS = {'resists': 3, 'taken': 3}  # room for whole names; the others get 2
BLOCKS = {
    'mez': lambda p, at: p._timers(at, 'mez', 'Mezzes', 'No mezzes running.', by_hand=True),
    'debuffs': lambda p, at: p._timers(at, 'debuffs', 'Debuffs on enemies', 'No debuffs running.'),
    'buffs': lambda p, at: p._timers(at, 'buffs', 'Buffs', 'No buffs running.'),
    'damage': lambda p, at: p._table(at, 'damage', 'Your damage', [('Attack', 170), ('Hits', 70), ('Misses', 70),
                                     ('Miss %', 70), ('Damage', 90)], 'No damage yet.'),
    'taken': lambda p, at: p._table(at, 'taken', 'Damage you take', [('Enemy', 140), ('Hits', 60), ('Damage', 80)],
                                    'No damage yet.'),
    'heal': lambda p, at: p._heal(at),
    'resists': lambda p, at: p._resists(at),
}


class Dialog(tk.Toplevel):
    def __init__(self, app, title):
        super().__init__(app.root, bg=t.BG, padx=t.px(22), pady=t.px(20))
        self.app = app
        self.title(title)
        self.transient(app.root)
        self.bind('<Escape>', lambda _: self.destroy())
        self.geometry(f'+{app.root.winfo_rootx() + t.px(120)}+{app.root.winfo_rooty() + t.px(90)}')


class TimerDialog(Dialog):
    def __init__(self, app):
        super().__init__(app, 'Add a timer')
        mine = app.catalog.of_class(app.my_class.get())
        names = [a.name for a in mine if a.category in GROUP and a.status != 'removed']
        ability, target = tk.StringVar(value=names[0] if names else ''), tk.StringVar()
        for text, make in (('Ability', lambda: ttk.Combobox(self, textvariable=ability, values=names, width=30, font=t.font(14))),
                           ('Target', lambda: ttk.Entry(self, textvariable=target, width=32, font=t.font(14)))):
            label(self, text, 13, color=t.MUTED).pack(anchor='w', pady=(0, t.px(4)))
            field = make()
            field.pack(fill='x', pady=(0, t.px(12)))

        def go(_=None):
            app.start_timer_by_hand(ability.get(), target.get())
            self.destroy()
        button(self, 'Start timer', go, primary=True).pack(anchor='e')
        self.bind('<Return>', go)
        field.focus_set()


class WindowRows:
    """Where each chat window is. The same rows in the first steps and in Settings."""
    def __init__(self, section, app):
        self.app, self.states = app, {}
        button(section.row('Chat filters', 'What to turn on in the game, so that everything counts.'), 'Show filters',
               lambda: FiltersDialog(app)).pack(side='right')
        for window, name, hint in ((PERSONAL, 'Personal window', 'The chat with your own hits, heals, buffs and debuffs.'),
                                   (PARTY, 'Party window (optional)', 'A second chat, with the damage of the other players.')):
            line = section.row(name, hint)
            button(line, 'Choose area', lambda w=window: app.select_region(w)).pack(side='right')
            if window == PARTY:
                self.remove = button(line, 'Remove', app.clear_party_region)
            self.states[window] = label(line, '', color=t.SOFT)
            self.states[window].pack(side='right', padx=t.px(16))
        self.check = button(section.row('Check the text', 'Compares each chat with what the app reads from it.'), 'Check',
                            lambda: ReadingTest(app))
        self.check.pack(side='right')

    def refresh(self):
        app = self.app
        for window, region in ((PERSONAL, app.region), (PARTY, app.party_region)):
            moved = app.region_needs_review and not region and app.parked_region[window == PARTY]
            set_text(self.states[window], 'Ready' if region else 'The screen changed: choose it again' if moved else
                     'Not chosen', fg=t.ACCENT if region else t.WARN if moved or window == PERSONAL else t.MUTED)
        self.check.configure(state='normal' if app.regions() else 'disabled')
        if app.party_region:
            self.remove.pack(side='right', padx=(0, t.px(8)))
        else:
            self.remove.pack_forget()


class FrameRows:
    """Windows of the game that are not chat. The app works without them."""
    def __init__(self, section, app):
        self.app, self.lines = app, {}
        for kind, name, hint in ((TARGET, 'Target', 'The enemy you selected. Without it, the overlay shows the last one you attacked.'),
                                 (MEMBERS, 'Party list', 'Fills your group by itself, and follows who joins and who leaves.')):
            line = section.row(name, hint)
            button(line, 'Choose area', lambda k=kind: app.select_region(k)).pack(side='right')
            remove = button(line, 'Remove', lambda k=kind: app.clear_frame_region(k))
            state = label(line, '', color=t.SOFT)
            state.pack(side='right', padx=t.px(16))
            self.lines[kind] = state, remove

    def refresh(self):
        for kind, (state, remove) in self.lines.items():
            ready, moved = kind in self.app.frame_regions, kind in self.app.parked_frames
            set_text(state, self.reads(kind) or 'Ready' if ready else 'The screen changed: choose it again' if moved else 'Not chosen',
                     fg=t.ACCENT if ready else t.WARN if moved else t.MUTED)
            remove.pack(side='right', padx=(0, t.px(8))) if ready else remove.pack_forget()


    def reads(self, kind) -> str:
        if kind == MEMBERS:
            names = len(self.app.finder.listed)
            return f'Reads {names} player{"s" * (names != 1)}' if names else ''
        return f'Reads {self.app.target_read}' if self.app.capturing and self.app.target_read else ''


class SetupPage(Page):
    """The first steps, for somebody who has never seen the app."""
    TITLE = 'Guide'

    def build(self):
        app = self.app
        note = label(self.body, 'M&M Companion turns the combat chat on your screen into damage, healing and timers.', 14, color=t.SOFT)
        note.pack(fill='x', pady=(0, t.px(16)))
        wrap_to_width(note, note)
        me = self.section('1. Your character')
        self.name = tk.StringVar()
        line = me.row('Name and class', 'Write the name as the game does.')
        self.my_class = class_picker(line, app.my_class.get(), self.pick_class)
        self.my_class.pack(side='right')
        field = ttk.Entry(line, textvariable=self.name, width=20, font=t.font(14))
        field.pack(side='right', padx=t.px(8))
        field.bind('<Return>', lambda _: self.save_name())
        self._saved_name = None
        self.windows = WindowRows(self.section('2. Your chat windows'), app)
        self.frames = FrameRows(self.section('3. Target and party (optional)'), app)
        ready = self.section('4. Play')
        self.go = button(ready.row('Start before you fight', 'A small bar with your numbers appears over the game. Play in a '
                                   'window or borderless window, not in full screen.'), 'Start tracking', self.start, primary=True)
        self.go.pack(side='right')
        self.refresh()

    def update_view(self, _view):
        self.frames.refresh()

    def opened(self):
        self.refresh()

    def refresh(self):
        name = self.app.config.player_name
        if name != self._saved_name:  # otherwise keep what is being typed
            self._saved_name = name
            self.name.set('' if name == PLACEHOLDER else name)
        self.my_class.set(self.app.my_class.get())
        self.windows.refresh()
        self.frames.refresh()
        ready = bool(self.app.region)
        self.go.configure(state='normal' if ready else 'disabled', bg=t.ACCENT if ready else t.BUTTON)
        self.go.outline(t.ACCENT if ready else t.BUTTON_LINE)

    def save_name(self):
        name = self.name.get().strip()
        if name and name != self.app.config.player_name:
            self.app.me.set(name)
            self.app.apply_config()

    def pick_class(self, class_name):
        self.save_name()
        self.app.set_class(self.app.config.player_name, class_name)

    def start(self):
        if not self.app.capturing:
            self.app.toggle_run()
        if self.app.capturing:
            self.app.main_ui.show_page('combat')


# As the chat options of the game name them.
FILTERS = {
    'Personal window': ('Combat Hit: Mine, Victim, Pet', 'Combat Miss: Mine, Victim', 'Ability Hit Benefit: Mine, Victim',
                        'Ability Hit Detriment: Mine, Victim', 'Damage Shield Hit: Mine, Victim', 'Ability Miss: Mine',
                        'Ability Resist: Mine', 'Ability Status', 'Ability: Mine, Pet', 'Buff Tick Benefit: Mine',
                        'Buff Apply Benefit: Mine, Victim', 'Buff Fade Benefit: Mine, Victim', 'Buff Tick Detriment: Mine, Victim',
                        'Buff Apply Detriment: Mine', 'Buff Fade Detriment: Mine', 'Death: Me, Mine, Other', 'Line of Sight'),
    'Party window': ('Combat Hit: Pet, Other, Other Player', 'Ability Hit Detriment: Other, Other Player',
                     'Damage Shield Hit: Other Player', 'Buff Tick Detriment: Other'),
}
EXTRA_FILTERS = {  # of the personal window
    'Only if you have a pet': ('Ability Hit Benefit: Pet', 'Ability Hit Detriment: Pet'),
    'To see healing over time on you': ('Buff Tick Benefit: Victim',),
}


class FiltersDialog(Dialog):
    def __init__(self, app):
        super().__init__(app, 'Chat filters')
        for text, color in (('In the game, make one chat window for yourself and another for the party. Give both a black background '
                             'and room for about 12 lines.', t.SOFT),
                            ('Then open Settings > Chat Settings > Chat Filters, choose the window to filter, and turn on only '
                             'the messages in its list.', t.INK)):
            label(self, text, 14, color=color, wraplength=t.px(620)).pack(anchor='w', pady=(0, t.px(10)))
        columns = tk.Frame(self, bg=t.BG)
        columns.pack(fill='x')
        for i, (window, names) in enumerate(FILTERS.items()):
            section = Section(columns, window)
            first = section if not i else first
            section.grid(row=0, column=i, sticky='nsew', padx=(t.px(16) if i else 0, 0))
            for name in names:
                label(section, name, 14).pack(anchor='w', pady=t.px(1))
        for heading, names in EXTRA_FILTERS.items():
            label(first, heading, 13, color=t.MUTED).pack(anchor='w', pady=(t.px(10), 0))
            for name in names:
                label(first, name, 14).pack(anchor='w', pady=t.px(1))
        button(self, 'Close', self.destroy).pack(anchor='e', pady=(t.px(16), 0))


class GroupPage(Page):
    TITLE = 'Group'

    def build(self):
        app = self.app
        me = self.section('Your character')
        line = tk.Frame(me, bg=t.PANEL)
        line.pack(fill='x')
        name = ttk.Entry(line, textvariable=app.me, width=24, font=t.font(14))
        name.pack(side='left')
        name.bind('<Return>', lambda _: app.apply_config())
        button(line, 'Save name', app.apply_config).pack(side='left', padx=t.px(8))
        self.my_class = class_picker(line, app.my_class.get(), lambda c: self.pick_class(app.config.player_name, c))
        self.my_class.pack(side='left', padx=(t.px(16), 0))
        self.my_pet = tk.Frame(me, bg=t.PANEL)
        self.my_pet.pack(fill='x')
        note = label(me, 'Your class decides what the Combat page shows first.', 13, color=t.MUTED)
        note.pack(anchor='w', pady=(t.px(10), 0))

        party = self.section('Party')
        self.counter = label(party.head, '', 14, color=t.MUTED)
        self.counter.pack(side='right')
        self.members = tk.Frame(party, bg=t.PANEL)
        self.members.pack(fill='x')
        self.members.columnconfigure(2, weight=1)
        add = tk.Frame(party, bg=t.PANEL)
        add.pack(fill='x', pady=(t.px(12), 0))
        self.known = ttk.Combobox(add, textvariable=app.player_choice, width=22, font=t.font(14))
        self.known.pack(side='left')
        self.known.bind('<Return>', lambda _: app.add_party_player())
        button(add, 'Add to party', app.add_party_player).pack(side='left', padx=t.px(8))
        self.forget = button(add, 'Forget player', app.forget_player)
        app.player_choice.trace_add('write', lambda *_: self.show_forget())

        pets = self.section('Pets')
        tk.Label(pets.head, image=icon(pets, 'pet', 1.5), bg=t.PANEL, bd=0).pack(side='left', padx=t.px(10))
        self.pets = tk.Frame(pets, bg=t.PANEL)
        self.pets.pack(fill='x')
        self.pets.columnconfigure(1, weight=1)
        self.pet_name, self.pet_owner = tk.StringVar(), tk.StringVar()
        add = tk.Frame(pets, bg=t.PANEL)
        add.pack(fill='x', pady=(t.px(8), 0))
        label(add, 'Name', 13, color=t.MUTED).pack(side='left', padx=(0, t.px(6)))
        ttk.Entry(add, textvariable=self.pet_name, width=18, font=t.font(14)).pack(side='left')
        label(add, 'Owner', 13, color=t.MUTED).pack(side='left', padx=(t.px(14), t.px(6)))
        self.owner_box = ttk.Combobox(add, textvariable=self.pet_owner, state='readonly', width=18, font=t.font(14))
        self.owner_box.pack(side='left')
        button(add, 'Save pet', self.add_pet).pack(side='left', padx=t.px(8))

        fix = self.section('Fix this session')
        button(fix, 'Fix results...', app.correct_history).pack(side='right', padx=(t.px(16), 0))
        note = label(fix, 'Changes to your group count from now on. If a name or a pet owner was wrong from the start, '
                     'this also changes the results so far.', 13, color=t.MUTED)
        note.pack(side='left', fill='x', expand=True)
        wrap_to_width(note, note)
        self._drawn, self.pet_fields = None, {}
        self.new_pets = {}  # owner -> name being typed, kept when the page is drawn again
        self.refresh()

    def opened(self):
        self.refresh()

    def show_forget(self):
        """Only for a name that is on the list and out of the party."""
        if self.app.player_choice.get() in self.known.cget('values'):
            self.forget.pack(side='right')
        else:
            self.forget.pack_forget()

    def _pet_field(self, parent, owner):
        """The name of the pet, asked as soon as the class of its owner has one."""
        line = tk.Frame(parent, bg=t.PANEL)
        name = self.new_pets.setdefault(owner, tk.StringVar())
        label(line, 'Pet', 13, color=t.MUTED).pack(side='left', padx=(0, t.px(6)))
        field = ttk.Entry(line, textvariable=name, width=13, font=t.font(14))
        field.pack(side='left')

        def save(_=None):
            if self.save_pet(name.get().strip(), owner):
                name.set('')
        field.bind('<Return>', save)
        button(line, 'Save pet', save).pack(side='left', padx=t.px(8))
        self.pet_fields[owner] = field
        return line

    def wants_pet(self, player):
        config = self.app.config
        return config.class_of(player) in self.app.catalog.pet_classes and player not in config.pets.values()

    def pick_class(self, player, class_name):
        self.app.set_class(player, class_name)
        if player in self.pet_fields:
            self.pet_fields[player].focus_set()

    def refresh(self):
        app, config = self.app, self.app.config
        self.my_class.set(app.my_class.get())
        self.known.configure(values=[n for n in app.roster.names if n not in config.members])
        self.owner_box.configure(values=config.members)
        if self.pet_owner.get() not in config.members:
            self.pet_owner.set(config.player_name)
        guesses = {p: app.suggested_class(p) for p in config.players if not config.class_of(p)}
        listed = MEMBERS in app.frame_regions
        state = config.to_dict(), guesses, listed, app.members_state
        if state == self._drawn:
            return
        self._drawn = state
        writing = next((p for p, f in self.pet_fields.items() if f.focus_get() is f), None) if self.pet_fields else None
        self.pet_fields = {}
        set_text(self.counter, f'{len(config.members)} of 6, with you')
        for area in (self.members, self.pets, self.my_pet):
            for child in area.winfo_children():
                child.destroy()
        self.my_pet.configure(height=1)  # an empty frame keeps its last height
        if self.wants_pet(config.player_name):
            self._pet_field(self.my_pet, config.player_name).pack(anchor='w', pady=(t.px(10), 0))
        if listed:
            names, unread = app.members_state
            text = 'Filled from the party list of the game while tracking.'
            text += f' {names} read' + (f', {unread} not read yet.' if unread else '.') if names or unread else ''
            label(self.members, text, 13, color=t.WARN if unread else t.MUTED).grid(row=6, columnspan=4, sticky='w', pady=(t.px(8), 0))
        elif not config.players:
            label(self.members, 'Only you so far. Add the players of your party to compare damage.', color=t.MUTED).grid(sticky='w')
        for i, player in enumerate(config.players):
            label(self.members, player, 14, True).grid(row=i, column=0, sticky='w', padx=(0, t.px(20)), pady=t.px(3))
            class_picker(self.members, config.class_of(player), lambda c, p=player: self.pick_class(p, c),
                         'Unknown').grid(row=i, column=1, sticky='w')
            if guesses.get(player):
                button(self.members, f'Looks like {guesses[player]}. Use it',
                       lambda p=player, c=guesses[player]: self.pick_class(p, c)).grid(row=i, column=2, sticky='w', padx=t.px(12))
            elif self.wants_pet(player):
                self._pet_field(self.members, player).grid(row=i, column=2, sticky='w', padx=t.px(12))
            button(self.members, 'Remove', lambda p=player: app.remove_party_player(p)).grid(row=i, column=3, pady=t.px(3))
        if not config.pets:
            label(self.pets, 'No pets. The damage of a pet counts for its owner.', color=t.MUTED).grid(sticky='w')
        for i, (pet, owner) in enumerate(sorted(config.pets.items(), key=lambda kv: kv[0].casefold())):
            label(self.pets, pet, 14, True).grid(row=i, column=0, sticky='w', padx=(0, t.px(20)))
            label(self.pets, f'owned by {owner}', color=t.SOFT).grid(row=i, column=1, sticky='w')
            button(self.pets, 'Remove', lambda p=pet: self.remove_pet(p)).grid(row=i, column=2, pady=t.px(3))
        if writing in self.pet_fields:
            self.pet_fields[writing].focus_set()

    def _use_pets(self, pets):
        self.app.pet_map.set(', '.join(f'{k}={v}' for k, v in pets.items()))
        self.app.apply_config()

    def add_pet(self):
        if self.save_pet(self.pet_name.get().strip(), self.pet_owner.get()):
            self.pet_name.set('')

    def save_pet(self, pet, owner) -> bool:
        members = self.app.config.members
        if not pet or len(pet) > 50 or not all(c.isalnum() or c in " '-" for c in pet):
            messagebox.showwarning('Pet', 'Enter a valid pet name.')
            return False
        if owner not in members or pet.casefold() in {m.casefold() for m in members}:
            messagebox.showwarning('Pet', 'Choose an owner from the party. A pet cannot have the name of a player.')
            return False
        pets = {k: v for k, v in self.app.config.pets.items() if k.casefold() != pet.casefold()}
        self._use_pets({**pets, pet: owner})
        return True

    def remove_pet(self, pet):
        self._use_pets({k: v for k, v in self.app.config.pets.items() if k != pet})


def archive_title(path) -> str:
    m = re.match(r'session_(\d{8})_(\d{4})', path.name)
    return f'{datetime.strptime("".join(m.groups()), "%Y%m%d%H%M"):%d %b %Y  %H:%M}' if m else path.stem


class SessionsPage(Page):
    TITLE = 'Sessions'

    def build(self):
        app = self.app
        button(self.head, 'Open folder', app.open_sessions).pack(side='right')
        button(self.head, 'Export (CSV)', lambda: app.export_csv(self.chosen())).pack(side='right', padx=t.px(8))
        columns = tk.Frame(self.body, bg=t.BG)
        columns.pack(fill='both', expand=True)
        columns.columnconfigure(1, weight=1)
        side = tk.Frame(columns, bg=t.PANEL, padx=t.px(14), pady=t.px(14))
        ornaments.Frame(side, outside=t.BG)
        side.grid(row=0, column=0, sticky='nw', padx=(0, t.px(16)))
        bar = ttk.Scrollbar(side, orient='vertical')
        self.list = tk.Listbox(side, height=18, width=20, bg=t.PANEL, fg=t.INK, font=t.font(15), bd=0, relief='flat',
                               highlightthickness=0, selectbackground=t.ACCENT_DARK, selectforeground=t.ACCENT_TEXT,
                               activestyle='none', exportselection=False, yscrollcommand=bar.set)
        bar.configure(command=self.list.yview)
        self.list.pack(side='left')
        bar.pack(side='right', fill='y')
        self.list.bind('<<ListboxSelect>>', lambda _: self.show_selected())
        right = tk.Frame(columns, bg=t.BG)
        right.grid(row=0, column=1, sticky='new')
        self.mine = self.section('Your combat', right)
        self.numbers = []
        for name in ('Mezzes', 'Resisted', 'Interrupted', 'Damage taken', 'In combat'):
            cell = tk.Frame(self.mine, bg=t.PANEL)
            cell.pack(side='left', padx=(0, t.px(30)))
            value = label(cell, '0', 24, True)
            value.pack(anchor='w')
            label(cell, name, 13, color=t.MUTED).pack(anchor='w')
            self.numbers.append(value)
        self.result = self.section('Results', right)
        self.summary = tk.StringVar()
        note = tk.Label(self.result, textvariable=self.summary, bg=t.PANEL, fg=t.SOFT, font=t.font(13), justify='left',
                        anchor='w', padx=0, bd=0)
        note.pack(fill='x', pady=(0, t.px(10)))
        wrap_to_width(note, self.result, t.px(2 * Section.PAD))
        self.totals = Table(self.result, [('Player', 170), ('Damage', 80), ('Share', 70), ('DPS', 80),
                                          ('Healing', 80), ('Taken', 80)], 'No results yet.')
        self.totals.pack(fill='x')
        self.items, self._cache, self._current_at = [], {}, None

    def opened(self):
        self.refresh()

    def refresh(self):
        from app import DATA
        chosen = self.chosen()
        self.items = enumerate_archives(DATA / 'sessions')
        self.list.delete(0, 'end')
        self.list.insert('end', ' Current session', *(' ' + archive_title(p) for p in self.items))
        self.select(chosen if chosen in self.items else None)

    def chosen(self):
        """The archive being shown; None is the current session."""
        at = self.list.curselection()
        return self.items[at[0] - 1] if at and at[0] and at[0] <= len(self.items) else None

    def select(self, path):
        self.list.selection_clear(0, 'end')
        self.list.selection_set(self.items.index(path) + 1 if path else 0)
        self.show_selected()

    def show_selected(self):
        path = self.chosen()
        self._current_at = None
        if path is None:
            self.mine.pack(fill='x', pady=(0, t.px(16)), before=self.result)
            if self.app.view is not None:
                self.update_view(self.app.view)
            return
        self.mine.pack_forget()
        key = path, path.stat().st_mtime if path.exists() else 0
        if key in self._cache:
            self.show_archive(self._cache[key])
        elif not path.exists() or path.stat().st_size < BIG_ARCHIVE:
            self._cache[key] = inspect_archive(path)
            self.show_archive(self._cache[key])
        else:
            self.summary.set('Opening the session...')
            self.totals.show_rows([])
            done = []
            threading.Thread(target=lambda: done.append(inspect_archive(path)), daemon=True).start()
            self._wait(key, done)

    def _wait(self, key, done):
        if not done:
            self.after(80, lambda: self._wait(key, done))
            return
        self._cache[key] = done[0]
        if self.chosen() == key[0]:
            self.show_archive(done[0])

    def show_archive(self, record):
        if record.error:
            self.summary.set(f'The session could not be opened: {record.error}')
            self.totals.show_rows([])
            return
        text = (f'{record.label}  ·  {fmt_clock(record.duration)}')
        if record.unattributed:
            text += f'  ·  {fmt_number(record.unattributed)} results from outside the party'
        if record.metrics and self.app.prefs['technical']:
            text += (f'\nEvents {fmt_number(record.events)}  ·  Readings {fmt_number(record.metrics.get("ocr_calls", 0))}  ·  Captures dropped '
                     f'{fmt_number(record.metrics.get("dropped_frames", 0))}  ·  Lost continuity '
                     f'{fmt_number(record.metrics.get("uncertain_frames", 0))}')
        self.summary.set(text)
        self.show_totals(record.totals, {}, max(1, record.duration))

    def show_totals(self, totals, pets_by_owner, duration):
        everyone = sum(r['damage'] for r in totals.values()) or 1
        rows = []
        for name, r in sorted(totals.items(), key=lambda kv: -kv[1]['damage']):
            for who, n in [(name, r)] + [(f'   {pet} (pet)', p) for pet, p in pets_by_owner.get(name, {}).items()]:
                rows.append((who, fmt_number(n['damage']), f'{100 * n["damage"] / everyone:.0f}%',
                             fmt_number(n['damage'] / duration), fmt_number(n['healing']), fmt_number(n['incoming'])))
        self.totals.show_rows(rows)

    def update_view(self, view):
        app, mine = self.app, self.app.personal
        if self.chosen() is not None or self._current_at == (mine.version, int(time.time()) // 5):
            return
        self._current_at = mine.version, int(time.time()) // 5
        report = app.get_report()
        self.summary.set(f'Tracked for {fmt_clock(report["duration"]) if report["events"] else "0:00"}')
        self.show_totals(report['totals'], report['pets_by_owner'], report['duration'])
        values = (mine.mezzes, mine.counts['resist'] + mine.counts['immune'], mine.counts['interrupt'],
                  sum(a for _, a in mine.taken.values()))
        for cell, text in zip(self.numbers, [*map(fmt_number, values), fmt_clock(mine.combat_seconds(report['now']))]):
            set_text(cell, text)


class SettingsPage(Page):
    TITLE = 'Settings'

    def build(self):
        app, prefs = self.app, self.app.prefs
        self.windows = WindowRows(self.section('Chat windows'), app)
        self.frames = FrameRows(self.section('Target and party (optional)'), app)

        columns = tk.Frame(self.body, bg=t.BG)
        columns.pack(fill='x')
        sides = []
        for i in range(2):
            columns.columnconfigure(i, weight=1, uniform='side')
            side = tk.Frame(columns, bg=t.BG)
            side.grid(row=0, column=i, sticky='new', padx=(t.px(16) if i else 0, 0))
            sides.append(side)
        self.controls = {}

        def switch(section, key, title, hint=''):
            self.controls[key] = Switch(section.row(title, hint), prefs[key], lambda on: app.set_pref(key, on))
            self.controls[key].pack(side='right')

        def choice(section, key, title, hint='', text=lambda v: f'{v} s'):
            self.controls[key] = Choice(section.row(title, hint), CHOICES[key][0], prefs[key],
                                        lambda v: app.set_pref(key, v), text)
            self.controls[key].pack(side='right')

        overlay = self.section('Overlay', sides[0])
        switch(overlay, 'show_timers', 'Show timers')
        switch(overlay, 'show_party', 'Show party', 'The largest view always has it.')
        choice(overlay, 'overlay_size', 'Size', text=str)
        ttk.Scale(overlay.row('Opacity'), variable=app.opacity, from_=0.55, to=1.0, length=t.px(170),
                  command=lambda _: (app.set_opacity(), app.save_preferences_soon())).pack(side='right', pady=t.px(8))
        switch(overlay, 'only_with_game', 'Only over the game', 'Hides it while you use another program.')

        counting = self.section('Combat', sides[0])
        choice(counting, 'dps_window', 'DPS over the last')
        choice(counting, 'fight_idle', 'A fight ends after', 'This long without combat.')

        warnings = self.section('Alerts', sides[1])
        choice(warnings, 'warn_seconds', 'Warn me before the end', 'Of mezzes and debuffs.')
        switch(warnings, 'sound', 'Sound')
        switch(warnings, 'alert_mez', 'Mez ending or broken')
        switch(warnings, 'alert_resist', 'Ability resisted')
        switch(warnings, 'alert_buff', 'Buff ending', 'Up to 2 minutes before.')
        switch(warnings, 'show_estimated', 'Show estimated timers', 'The ones the game does not confirm.')

        shortcuts = self.section('Shortcuts', sides[1])
        for action, title in (('size', 'Change overlay size'), ('pause', 'Start or pause'),
                              ('new_session', 'New session')):
            ShortcutButton(shortcuts.row(title), app, action).pack(side='right')

        help_ = self.section('Help')
        button(help_.row('Report a problem', 'Saves a file to send to whoever helps you. It has the text of your combat '
                         'chat, with the names in it.'), 'Save report...', app.export_diagnostic).pack(side='right')
        line = help_.row(f'Version {APP_VERSION}', 'Updating keeps your sessions and settings.')
        self.update_action = button(line, '', app.updater.press)
        self.update_action.pack(side='right')
        self.update_text = label(line, '', color=t.SOFT)
        self.update_text.pack(side='right', padx=t.px(16))
        switch(help_, 'check_updates', 'Check for updates at startup', 'Nothing is installed until you say so.')
        help_.row('Credits', 'Made by players. Not connected to the makers of Monsters & Memories. Ability data from '
                  'The Games Wiki (CC BY-NC-SA 4.0). Text reader adapted from Battleglass, with permission.')
        self.show_update(app.updater)

        foot = tk.Frame(self.body, bg=t.BG)
        foot.pack(fill='x', pady=(0, t.px(16)))
        self.advanced_button = button(foot, 'Show advanced settings', self.toggle_advanced)
        self.advanced_button.pack(side='left')
        self.advanced = Section(self.body, 'Advanced')  # placed by toggle_advanced
        line = self.advanced.row('Ability list', 'Add or correct abilities from a CSV or JSON file.')
        button(line, 'Import...', app.import_abilities).pack(side='right')
        self.base_text = label(line, '', color=t.SOFT)
        self.base_text.pack(side='right', padx=t.px(16))
        line = self.advanced.row('Record chat images', 'Helps to find out why something was read wrong. They stay on this '
                                 'computer, up to 500 MB each time.')
        self.controls['record_images'] = Switch(line, prefs['record_images'], lambda on: app.set_pref('record_images', on))
        self.controls['record_images'].pack(side='right')
        button(line, 'Open folder', app.open_recordings).pack(side='right', padx=t.px(8))
        line = self.advanced.row('Tesseract', 'The program that reads what the game letters cannot.')
        button(line, 'Browse...', app.pick_tesseract).pack(side='right')
        ttk.Entry(line, textvariable=app.tesseract, width=40, font=t.font(13)).pack(side='right', padx=t.px(8))
        line = self.advanced.row('Technical details', 'Shown here and in saved sessions.')
        self.controls['technical'] = Switch(line, prefs['technical'], self.show_technical)
        self.controls['technical'].pack(side='right')
        self.details = tk.Label(self.advanced, bg=t.PANEL, fg=t.SOFT, font=('Consolas', -t.px(13)), justify='left', anchor='w')
        wrap_to_width(self.details, self.advanced, t.px(2 * Section.PAD))
        if prefs['technical']:
            self.details.pack(fill='x', pady=(t.px(6), 0))
        self.refresh()

    def show_update(self, updater):
        set_text(self.update_text, updater.text)
        set_text(self.update_action, updater.action, state='normal' if updater.usable and not updater.busy else 'disabled')

    def toggle_advanced(self):
        shown = bool(self.advanced.winfo_manager())
        if shown:
            self.advanced.pack_forget()
        else:
            self.advanced.pack(fill='x', pady=(0, t.px(16)))
            self.update_view(None)
            self.update_idletasks()
            self.canvas.yview_moveto(1)
        set_text(self.advanced_button, 'Show advanced settings' if shown else 'Hide advanced settings')

    def show_technical(self, on):
        self.app.set_pref('technical', on)
        self.details.pack(fill='x', pady=(t.px(6), 0)) if on else self.details.pack_forget()
        self.update_view(None)

    def opened(self):
        self.refresh()

    def refresh(self):
        app = self.app
        self.windows.refresh()
        self.frames.refresh()
        mine = [a for a in app.catalog.of_class(app.my_class.get()) if a.status != 'removed']
        total = sum(a.status != 'removed' for a in app.catalog.abilities)
        set_text(self.base_text, f'{len(mine)} for {app.my_class.get()}, {total} in total' if mine and app.my_class.get() else f'{total} in total')

    def update_view(self, _view):
        self.frames.refresh()
        if self.advanced.winfo_manager() and self.app.prefs['technical']:
            set_text(self.details, self.app.diagnostic_text())


ALT = 0x20000 if os.name == 'nt' else 0x8  # on Windows 0x8 is Num Lock


class ShortcutButton(tk.Frame):
    def __init__(self, parent, app, action):
        super().__init__(parent, bg=t.PANEL)
        self.app, self.action = app, action
        self.button = button(self, app.prefs['shortcuts'][action], self.listen)
        self.button.configure(width=16)
        self.button.pack()
        self.button.bind('<FocusOut>', lambda _: self.show(), add='+')

    def show(self):
        self.button.unbind('<KeyPress>')
        self.button.configure(text=self.app.prefs['shortcuts'][self.action])

    def listen(self):
        self.button.configure(text='Press the keys')
        self.button.focus_set()
        self.button.bind('<KeyPress>', self.pressed)

    def pressed(self, event):
        if event.keysym == 'Escape':
            self.show()
            return 'break'
        held = [name for name, on in (('Ctrl', event.state & 0x4), ('Alt', event.state & ALT),
                                      ('Shift', event.state & 0x1)) if on]
        text = '+'.join(held + [event.keysym.upper() if len(event.keysym) == 1 else event.keysym])
        if parse_shortcut(text):
            self.app.set_shortcut(self.action, text)
            self.show()
        return 'break'


class ReadingTest(Dialog):
    """One reading of each window, without counting anything."""
    def __init__(self, app):
        super().__init__(app, 'Check the text')
        self.done = []
        if not app.regions():
            label(self, 'Choose the area of a chat window first.').pack()
            return
        self.note = label(self, 'Reading...', 14, color=t.MUTED)
        self.note.pack(anchor='w')
        exe = app.tesseract.get()
        threading.Thread(target=self.read, args=(app.regions(), exe), daemon=True).start()
        self.after(100, self.wait)

    def read(self, regions, exe):
        try:
            from mss import mss
            from PIL import Image
            from letters import Letters
            from ocr_source import AUTO_PROFILE, OCRReader
            with mss() as capture:
                shots = {w: capture.grab(r) for w, r in regions.items()}
            found = []
            for window, shot in shots.items():
                image = Image.frombytes('RGB', shot.size, shot.bgra, 'raw', 'BGRX')
                reader = OCRReader(exe, AUTO_PROFILE, detect_unchanged=False, reuse_rows=True, letters=Letters())
                try:
                    result = reader.scan(image)
                finally:
                    reader.close()
                found.append((window, image, result.lines or []))
            self.done.append(found)
        except Exception as exc:
            self.done.append(exc)

    def wait(self):
        if not self.winfo_exists():
            return  # closed before the reading ended
        if not self.done:
            self.after(100, self.wait)
            return
        found = self.done[0]
        if isinstance(found, Exception):
            self.app.note_error('Reading test', found)
            set_text(self.note, f'The text could not be read: {found}', fg=t.WARN)
            return
        self.note.destroy()
        from PIL import ImageTk
        self.images = []
        label(self, 'The text on the right should match the picture on the left. If a part is missing, choose the area again.',
              14, color=t.SOFT, wraplength=t.px(880)).pack(anchor='w')
        for window, image, lines in found:
            label(self, TITLES[window], 15, True).pack(anchor='w', pady=(t.px(14), t.px(6)))
            row = tk.Frame(self, bg=t.BG)
            row.pack(fill='x')
            small = image.copy()
            small.thumbnail((t.px(480), t.px(260)))
            self.images.append(ImageTk.PhotoImage(small, master=self))
            tk.Label(row, image=self.images[-1], bg=t.NAV, bd=0).pack(side='left', anchor='n')
            label(row, '\n'.join(line[:90] for line in lines[-14:]) or 'No text found. Is the chat visible, with a black background?', 13, color=t.SOFT,
                  wraplength=t.px(420)).pack(side='left', anchor='n', padx=(t.px(16), 0))
        button(self, 'Close', self.destroy).pack(anchor='e', pady=(t.px(16), 0))
