"""Main window: Combate, Grupo, Sessões and Definições.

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

from catalog import CLASSES
from preferences import CHOICES, parse_shortcut
from session_history import enumerate_archives, inspect_archive
from timers import GROUP
from windows import COMBINED, PARTY, PERSONAL, TITLES
from . import theme as t
from .definitions import APP_NAME, APP_VERSION, MODES, fmt_clock, fmt_number, mode_label
from .view import LAYOUTS, role_of
from .widgets import (Choice, RankRows, ScrollArea, Section, Switch, Table, TimerRows, button, forget_measures,
                      label, set_text, wrap_to_width)

NO_CLASS = 'Escolher classe'
BIG_ARCHIVE = 2_000_000  # bytes; larger ones are read without freezing the window


class MainWindow(tk.Frame):
    NAV = [('combate', 'Combate'), ('grupo', 'Grupo'), ('sessoes', 'Sessões'), ('definicoes', 'Definições')]

    def __init__(self, app):
        forget_measures()
        t.setup(app.root)
        super().__init__(app.root, bg=t.BG)
        self.app = app
        self.pack(fill='both', expand=True)
        footer = tk.Label(self, textvariable=app.status, bg=t.NAV, fg=t.SOFT, font=t.font(13), anchor='w',
                          padx=t.px(16), pady=t.px(7))
        footer.pack(side='bottom', fill='x')
        nav = tk.Frame(self, bg=t.NAV, width=t.px(204), padx=t.px(12), pady=t.px(20))
        nav.pack(side='left', fill='y')
        nav.pack_propagate(False)
        label(nav, APP_NAME, 18, True).pack(anchor='w', padx=t.px(12), pady=(0, t.px(22)))
        self.nav_buttons = {}
        for page, title in self.NAV:
            b = tk.Button(nav, text=title, command=lambda p=page: self.show_page(p), relief='flat', bd=0, anchor='w',
                          padx=t.px(12), pady=t.px(9), activebackground=t.LINE, activeforeground='#FFFFFF',
                          highlightthickness=1, highlightbackground=t.NAV, highlightcolor=t.ACCENT, cursor='hand2')
            b.pack(fill='x', pady=1)
            self.nav_buttons[page] = b
        label(nav, f'v{APP_VERSION}', 12, color=t.MUTED).pack(side='bottom', anchor='w', padx=t.px(12))
        app.live_button = button(nav, 'Iniciar leitura', app.toggle_run, primary=True)
        app.live_button.pack(side='bottom', fill='x', padx=t.px(12), pady=(t.px(12), t.px(16)))
        self.update_button = button(nav, '', app.updater.press)  # shown only when there is a new version
        self.health = tk.Frame(nav, bg=t.NAV)
        self.health.pack(side='bottom', fill='x', padx=t.px(12))
        self.health_rows = {}
        area = tk.Frame(self, bg=t.BG)
        area.pack(side='left', fill='both', expand=True)
        area.grid_rowconfigure(0, weight=1)
        area.grid_columnconfigure(0, weight=1)
        self.pages = {}
        for key, kind in (('combate', CombatPage), ('grupo', GroupPage), ('sessoes', SessionsPage),
                          ('definicoes', SettingsPage)):
            page = self.pages[key] = kind(area, app)
            page.grid(row=0, column=0, sticky='nsew')
        self.selected_page = ''
        self.show_page('combate')

    def show_page(self, name):
        if name not in self.pages:
            raise ValueError(name)
        self.selected_page = name
        for key, b in self.nav_buttons.items():
            on = key == name
            b.configure(bg='#2C3641' if on else t.NAV, fg='#FFFFFF' if on else t.SOFT, font=t.font(15, on))
        self.pages[name].tkraise()
        self.pages[name].opened()
        if self.app.view is not None:
            self.pages[name].update_view(self.app.view)

    def update_view(self, view):
        """Only the page on screen is refreshed."""
        self.pages[self.selected_page].update_view(view)
        self.update_health()

    def show_update(self, updater):
        if updater.release:
            set_text(self.update_button, updater.text if updater.busy else f'Atualizar para {updater.release.version}')
            if not self.update_button.winfo_manager():
                self.update_button.pack(side='bottom', fill='x', padx=t.px(12), before=self.health)
        self.pages['definicoes'].show_update(updater)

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
        set_text(self.app.live_button, 'Pausar leitura' if self.app.capturing else 'Iniciar leitura')


SHORT_TITLES = {COMBINED: 'Combate', PERSONAL: 'Pessoal', PARTY: 'Party DPS'}


class Page(ScrollArea):
    TITLE = ''

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.head = tk.Frame(self.body, bg=t.BG)
        self.head.pack(fill='x', pady=(0, t.px(16)))
        label(self.head, self.TITLE, 26, True).pack(side='left')
        self.build()

    def build(self): ...
    def opened(self): ...
    def update_view(self, view): ...
    def refresh(self): ...

    def section(self, title, parent=None):
        s = Section(parent or self.body, title)
        s.pack(fill='x', pady=(0, t.px(16)))
        return s


def class_picker(parent, value, on_pick, none=NO_CLASS, width=15):
    box = ttk.Combobox(parent, values=(none,) + CLASSES, state='readonly', width=width, font=t.font(14))
    box.set(value or none)

    def picked(_):
        box.selection_clear()
        on_pick('' if box.get() == none else box.get())
    box.bind('<<ComboboxSelected>>', picked)
    return box


class CombatPage(Page):
    TITLE = 'Combate'

    def build(self):
        app = self.app
        button(self.head, 'Nova sessão', app.new_session).pack(side='right')
        self.overlay_button = button(self.head, 'Mostrar overlay', app.toggle_overlay)
        self.overlay_button.pack(side='right', padx=t.px(8))
        self.class_box = class_picker(self.head, app.my_class.get(), lambda c: app.set_class(app.config.player_name, c))
        self.class_box.pack(side='right')
        label(self.head, 'A tua classe', 13, color=t.MUTED).pack(side='right', padx=(0, t.px(8)))
        strip = tk.Frame(self.body, bg=t.BG)
        strip.pack(fill='x', pady=(0, t.px(18)))
        self.numbers = []
        for i in range(4):
            cell = tk.Frame(strip, bg=t.BG)
            cell.pack(side='left', padx=(0, t.px(36)))
            pair = label(cell, '0,0', 28, True), label(cell, '', 13, color=t.MUTED)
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
            button(section.head, 'Iniciar à mão', lambda: TimerDialog(self.app)).pack(side='right')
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
        section = Section(parent, 'A tua cura')
        self.blocks['heal'] = Table(section, [('Alvo', 180), ('Curas', 70), ('Curado', 90)], 'Ainda sem curas.')
        self.blocks['heal_ability'] = Table(section, [('Habilidade', 180), ('Curas', 70), ('Curado', 90)])
        self.blocks['heal'].pack(fill='x')
        self.blocks['heal_ability'].pack(fill='x', pady=(t.px(8), 0))
        return section

    def _resists(self, parent):
        section = self._table(parent, 'resists', 'Resists', [('Habilidade', 160), ('Lançada', 62), ('Resistida', 68), ('%', 46)],
                              'Ainda sem resists.')
        self.last_resist = label(section, '', color=t.WARN)
        self.last_resist.pack(fill='x', pady=(t.px(8), 0))
        wrap_to_width(self.last_resist, section, t.px(36))
        return section

    def opened(self):
        self.refresh()

    def refresh(self):
        app = self.app
        self.class_box.set(app.my_class.get() or NO_CLASS)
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
        set_text(self.overlay_button, 'Ocultar overlay' if app.overlay and not app.overlay.hidden else 'Mostrar overlay')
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
                [(r['ability'], '?' if r['attempts'] is None else r['attempts'], r['resisted'] + r['immune'],
                  '?' if r['percent'] is None else f'{r["percent"]:.0f}%') for r in self.app.resists()[:8]])
            last = mine.last_resist
            set_text(self.last_resist, f'Último: {last.ability} em {last.target}, às '
                     f'{datetime.fromtimestamp(last.timestamp):%H:%M:%S}' if last else '')


WEIGHTS = {'resists': 3, 'taken': 3}  # room for whole names; the others get 2
BLOCKS = {
    'mez': lambda p, at: p._timers(at, 'mez', 'Mezzes', 'Nenhum mezz ativo.', by_hand=True),
    'debuffs': lambda p, at: p._timers(at, 'debuffs', 'Debuffs nos inimigos', 'Nenhum debuff ativo.'),
    'buffs': lambda p, at: p._timers(at, 'buffs', 'Buffs', 'Nenhum buff ativo.'),
    'damage': lambda p, at: p._table(at, 'damage', 'O teu dano', [('Ataque', 170), ('Acertos', 70), ('Falhas', 70),
                                     ('% falhas', 70), ('Dano', 90)], 'Ainda sem dano.'),
    'taken': lambda p, at: p._table(at, 'taken', 'Dano que recebes', [('Inimigo', 140), ('Golpes', 60), ('Dano', 80)],
                                    'Nenhum ainda.'),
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
        super().__init__(app, 'Iniciar timer à mão')
        mine = app.catalog.of_class(app.my_class.get())
        names = [a.name for a in mine if a.category in GROUP and a.status != 'removed']
        ability, target = tk.StringVar(value=names[0] if names else ''), tk.StringVar()
        for text, make in (('Habilidade', lambda: ttk.Combobox(self, textvariable=ability, values=names, width=30, font=t.font(14))),
                           ('Alvo', lambda: ttk.Entry(self, textvariable=target, width=32, font=t.font(14)))):
            label(self, text, 13, color=t.MUTED).pack(anchor='w', pady=(0, t.px(4)))
            field = make()
            field.pack(fill='x', pady=(0, t.px(12)))

        def go(_=None):
            app.start_timer_by_hand(ability.get(), target.get())
            self.destroy()
        button(self, 'Iniciar', go, primary=True).pack(anchor='e')
        self.bind('<Return>', go)
        field.focus_set()


class GroupPage(Page):
    TITLE = 'Grupo'

    def build(self):
        app = self.app
        me = self.section('A tua personagem')
        line = tk.Frame(me, bg=t.PANEL)
        line.pack(fill='x')
        name = ttk.Entry(line, textvariable=app.me, width=24, font=t.font(14))
        name.pack(side='left')
        name.bind('<Return>', lambda _: app.apply_config())
        button(line, 'Guardar nome', app.apply_config).pack(side='left', padx=t.px(8))
        self.my_class = class_picker(line, app.my_class.get(), lambda c: app.set_class(app.config.player_name, c))
        self.my_class.pack(side='left', padx=(t.px(16), 0))
        note = label(me, 'A classe decide o que aparece primeiro em Combate. Nunca altera os totais.', 13, color=t.MUTED)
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
        button(add, 'Juntar à party', app.add_party_player).pack(side='left', padx=t.px(8))
        button(add, 'Esquecer jogador', app.forget_player).pack(side='right')

        pets = self.section('Pets')
        self.pets = tk.Frame(pets, bg=t.PANEL)
        self.pets.pack(fill='x')
        self.pets.columnconfigure(1, weight=1)
        self.pet_name, self.pet_owner = tk.StringVar(), tk.StringVar()
        add = tk.Frame(pets, bg=t.PANEL)
        add.pack(fill='x', pady=(t.px(8), 0))
        label(add, 'Nome', 13, color=t.MUTED).pack(side='left', padx=(0, t.px(6)))
        ttk.Entry(add, textvariable=self.pet_name, width=18, font=t.font(14)).pack(side='left')
        label(add, 'Dono', 13, color=t.MUTED).pack(side='left', padx=(t.px(14), t.px(6)))
        self.owner_box = ttk.Combobox(add, textvariable=self.pet_owner, state='readonly', width=18, font=t.font(14))
        self.owner_box.pack(side='left')
        button(add, 'Guardar pet', self.add_pet).pack(side='left', padx=t.px(8))

        fix = self.section('Corrigir esta sessão')
        button(fix, 'Corrigir sessão atual...', app.correct_history).pack(side='right', padx=(t.px(16), 0))
        note = label(fix, 'Mudar o grupo ou o dono de um pet conta a partir desse momento. Se um nome ou um dono estava '
                     'errado desde o início, corrige aqui os resultados já guardados.', 13, color=t.MUTED)
        note.pack(side='left', fill='x', expand=True)
        wrap_to_width(note, note)
        self._drawn = None
        self.refresh()

    def opened(self):
        self.refresh()

    def refresh(self):
        app, config = self.app, self.app.config
        self.my_class.set(app.my_class.get() or NO_CLASS)
        self.known.configure(values=[n for n in app.roster.names if n not in config.members])
        self.owner_box.configure(values=config.members)
        if self.pet_owner.get() not in config.members:
            self.pet_owner.set(config.player_name)
        guesses = {p: app.suggested_class(p) for p in config.players if not config.class_of(p)}
        state = config.to_dict(), guesses
        if state == self._drawn:
            return
        self._drawn = state
        set_text(self.counter, f'{len(config.members)} de 6, contigo')
        for area in (self.members, self.pets):
            for child in area.winfo_children():
                child.destroy()
        if not config.players:
            label(self.members, 'Só tu. Junta os outros jogadores para os comparares.', color=t.MUTED).grid(sticky='w')
        for i, player in enumerate(config.players):
            label(self.members, player, 14, True).grid(row=i, column=0, sticky='w', padx=(0, t.px(20)), pady=t.px(3))
            class_picker(self.members, config.class_of(player), lambda c, p=player: app.set_class(p, c),
                         'Desconhecida').grid(row=i, column=1, sticky='w')
            if guesses.get(player):
                label(self.members, f'Parece {guesses[player]}', 13, color=t.MUTED).grid(row=i, column=2, sticky='w',
                                                                                       padx=t.px(12))
            button(self.members, 'Retirar', lambda p=player: app.remove_party_player(p)).grid(row=i, column=3, pady=t.px(3))
        if not config.pets:
            label(self.pets, 'Nenhum pet. O dano de um pet conta para o dono.', color=t.MUTED).grid(sticky='w')
        for i, (pet, owner) in enumerate(sorted(config.pets.items(), key=lambda kv: kv[0].casefold())):
            label(self.pets, pet, 14, True).grid(row=i, column=0, sticky='w', padx=(0, t.px(20)))
            label(self.pets, f'de {owner}', color=t.SOFT).grid(row=i, column=1, sticky='w')
            button(self.pets, 'Retirar', lambda p=pet: self.remove_pet(p)).grid(row=i, column=2, pady=t.px(3))

    def _use_pets(self, pets):
        self.app.pet_map.set(', '.join(f'{k}={v}' for k, v in pets.items()))
        self.app.apply_config()

    def add_pet(self):
        pet, owner = self.pet_name.get().strip(), self.pet_owner.get()
        members = self.app.config.members
        if not pet or len(pet) > 50 or not all(c.isalnum() or c in " '-" for c in pet):
            messagebox.showwarning('Pet', 'Indica um nome de pet válido.')
            return
        if owner not in members or pet.casefold() in {m.casefold() for m in members}:
            messagebox.showwarning('Pet', 'Escolhe um dono da party. O pet não pode ter o nome de um jogador.')
            return
        pets = {k: v for k, v in self.app.config.pets.items() if k.casefold() != pet.casefold()}
        self._use_pets({**pets, pet: owner})
        self.pet_name.set('')

    def remove_pet(self, pet):
        self._use_pets({k: v for k, v in self.app.config.pets.items() if k != pet})


def archive_title(path) -> str:
    m = re.match(r'session_(\d{8})_(\d{4})', path.name)
    return f'{datetime.strptime("".join(m.groups()), "%Y%m%d%H%M"):%d/%m/%Y  %H:%M}' if m else path.stem


class SessionsPage(Page):
    TITLE = 'Sessões'

    def build(self):
        app = self.app
        button(self.head, 'Abrir pasta', app.open_sessions).pack(side='right')
        button(self.head, 'Exportar CSV da atual', app.export_csv).pack(side='right', padx=t.px(8))
        columns = tk.Frame(self.body, bg=t.BG)
        columns.pack(fill='both', expand=True)
        columns.columnconfigure(1, weight=1)
        side = tk.Frame(columns, bg=t.PANEL, padx=t.px(6), pady=t.px(6))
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
        self.mine = self.section('O teu combate', right)
        self.numbers = []
        for name in ('Mezzes', 'Resistidos', 'Interrompidos', 'Dano recebido', 'Em combate'):
            cell = tk.Frame(self.mine, bg=t.PANEL)
            cell.pack(side='left', padx=(0, t.px(30)))
            value = label(cell, '0', 24, True)
            value.pack(anchor='w')
            label(cell, name, 13, color=t.MUTED).pack(anchor='w')
            self.numbers.append(value)
        self.result = self.section('Resultados', right)
        self.summary = tk.StringVar()
        note = tk.Label(self.result, textvariable=self.summary, bg=t.PANEL, fg=t.SOFT, font=t.font(13), justify='left',
                        anchor='w', padx=0, bd=0)
        note.pack(fill='x', pady=(0, t.px(10)))
        wrap_to_width(note, self.result, t.px(36))
        self.totals = Table(self.result, [('Jogador', 170), ('Dano', 80), ('Do total', 70), ('DPS médio', 80),
                                          ('Cura', 80), ('Recebido', 80)], 'Sem resultados.')
        self.totals.pack(fill='x')
        self.items, self._cache, self._current_at = [], {}, None

    def opened(self):
        self.refresh()

    def refresh(self):
        from app import DATA
        chosen = self.chosen()
        self.items = enumerate_archives(DATA / 'sessions')
        self.list.delete(0, 'end')
        self.list.insert('end', ' Sessão atual', *(' ' + archive_title(p) for p in self.items))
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
            self.summary.set('A abrir a sessão...')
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
            self.summary.set(f'Não foi possível abrir a sessão: {record.error}')
            self.totals.show_rows([])
            return
        text = (f'{record.label}  ·  {fmt_clock(record.duration)} entre o primeiro e o último resultado  ·  '
                f'{fmt_number(record.events)} eventos')
        if record.unattributed:
            text += f'  ·  {record.unattributed} sem dono'
        if record.metrics:
            text += (f'\nLeituras {fmt_number(record.metrics.get("ocr_calls", 0))}  ·  Capturas descartadas '
                     f'{fmt_number(record.metrics.get("dropped_frames", 0))}  ·  Sem continuidade '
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
        self.summary.set(f'{fmt_clock(report["duration"]) if report["events"] else "0:00"} de leitura  ·  '
                         f'{fmt_number(report["events"])} eventos')
        self.show_totals(report['totals'], report['pets_by_owner'], report['duration'])
        values = (mine.mezzes, mine.counts['resist'] + mine.counts['immune'], mine.counts['interrupt'],
                  sum(a for _, a in mine.taken.values()))
        for cell, text in zip(self.numbers, [*map(fmt_number, values), fmt_clock(mine.combat_seconds(report['now']))]):
            set_text(cell, text)


class SettingsPage(Page):
    TITLE = 'Definições'

    def build(self):
        app, prefs = self.app, self.app.prefs
        windows = self.section('Janelas do jogo')
        self.regions = {}
        for window, hint in ((PERSONAL, 'Os teus números, timers e resists'), (PARTY, 'O dano dos outros jogadores')):
            line = windows.row(SHORT_TITLES[window], hint)
            button(line, 'Escolher zona', lambda w=window: app.select_region(w)).pack(side='right')
            if window == PARTY:
                self.remove_party = button(line, 'Retirar', app.clear_party_region)
            self.regions[window] = label(line, '', color=t.SOFT)
            self.regions[window].pack(side='right', padx=t.px(16))
        line = windows.row('Testar leitura', 'Mostra lado a lado a imagem e o texto lido em cada janela.')
        button(line, 'Testar agora', lambda: ReadingTest(app), primary=True).pack(side='right')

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
        switch(overlay, 'show_timers', 'Timers')
        switch(overlay, 'show_me', 'Os meus números')
        switch(overlay, 'show_party', 'Party DPS')
        choice(overlay, 'overlay_size', 'Tamanho', text=str)
        ttk.Scale(overlay.row('Opacidade'), variable=app.opacity, from_=0.55, to=1.0, length=t.px(170),
                  command=lambda _: (app.set_opacity(), app.save_preferences_soon())).pack(side='right', pady=t.px(8))
        self.controls['overlay_locked'] = Switch(overlay.row('Trancado', 'Os cliques passam para o jogo.'),
                                                 prefs['overlay_locked'], app.lock_overlay)
        self.controls['overlay_locked'].pack(side='right')
        switch(overlay, 'only_with_game', 'Só com o jogo à frente', 'Esconde o overlay quando mudas de programa.')

        counting = self.section('Contagem', sides[0])
        choice(counting, 'dps_window', 'DPS calculado sobre')
        choice(counting, 'fight_idle', 'Combate termina após', 'Sem mensagens de combate.')

        warnings = self.section('Timers e avisos', sides[1])
        choice(warnings, 'warn_seconds', 'Avisar antes do fim', 'Mezzes e debuffs.')
        switch(warnings, 'sound', 'Som')
        switch(warnings, 'alert_mez', 'Mezz a acabar ou quebrado')
        switch(warnings, 'alert_resist', 'Habilidade resistida')
        switch(warnings, 'alert_buff', 'Buff a acabar', 'Até 2 minutos antes.')
        switch(warnings, 'show_estimated', 'Mostrar fins estimados', 'Quando o jogo não confirma o fim.')

        shortcuts = self.section('Atalhos', sides[1])
        for action, title in (('lock', 'Trancar ou mover overlay'), ('pause', 'Pausar ou retomar'),
                              ('new_session', 'Nova sessão')):
            ShortcutButton(shortcuts.row(title), app, action).pack(side='right')

        news = self.section('Atualizações')
        line = news.row(f'Versão {APP_VERSION}', 'As atualizações não mexem no histórico nem nas definições.')
        self.update_action = button(line, '', app.updater.press)
        self.update_action.pack(side='right')
        self.update_text = label(line, '', color=t.SOFT)
        self.update_text.pack(side='right', padx=t.px(16))
        switch(news, 'check_updates', 'Procurar ao abrir', 'Pergunta ao GitHub se há uma versão nova. Só instala quando carregas em Atualizar.')
        self.show_update(app.updater)

        base = self.section('Habilidades', self.body)
        line = base.row('Base de habilidades', 'Dados da comunidade: The Games Wiki, licença CC BY-NC-SA 4.0. '
                        'Podes juntar as tuas por CSV ou JSON.')
        button(line, 'Importar...', app.import_abilities).pack(side='right')
        self.base_text = label(line, '', color=t.SOFT)
        self.base_text.pack(side='right', padx=t.px(16))

        tech = self.section('Diagnóstico')
        button(tech.row('Exportar diagnóstico', 'Para investigar leituras erradas.'), 'Exportar...',
               app.export_diagnostic).pack(side='right')
        line = tech.row('Tesseract', 'Programa que lê o texto do ecrã.')
        button(line, 'Procurar...', app.pick_tesseract).pack(side='right')
        ttk.Entry(line, textvariable=app.tesseract, width=44, font=t.font(13)).pack(side='right', padx=t.px(8))
        line = tech.row('Detalhes técnicos')
        self.details = tk.Label(tech, bg=t.PANEL, fg=t.SOFT, font=('Consolas', -t.px(13)), justify='left', anchor='w')
        wrap_to_width(self.details, tech, t.px(36))
        self.details_button = button(line, 'Mostrar', self.toggle_details)
        self.details_button.pack(side='right')
        self.refresh()

    def show_update(self, updater):
        set_text(self.update_text, updater.text)
        set_text(self.update_action, updater.action, state='normal' if updater.usable and not updater.busy else 'disabled')

    def toggle_details(self):
        shown = bool(self.details.winfo_manager())
        self.details.pack_forget() if shown else self.details.pack(fill='x', pady=(t.px(6), 0))
        self.details_button.configure(text='Mostrar' if shown else 'Esconder')
        self.update_view(None)

    def opened(self):
        self.refresh()

    def refresh(self):
        app = self.app
        for window, region in ((PERSONAL, app.region), (PARTY, app.party_region)):
            missing = 'O ecrã mudou: escolhe de novo' if app.region_needs_review else 'Por escolher'
            set_text(self.regions[window], f'{region["width"]} × {region["height"]} px' if region else missing,
                     fg=t.SOFT if region else t.WARN)
        if app.party_region:
            self.remove_party.pack(side='right', padx=(0, t.px(8)))
        else:
            self.remove_party.pack_forget()
        self.controls['overlay_locked'].show(app.prefs['overlay_locked'])
        mine = [a for a in app.catalog.of_class(app.my_class.get()) if a.status != 'removed']
        total = sum(a.status != 'removed' for a in app.catalog.abilities)
        set_text(self.base_text, f'{len(mine)} de {app.my_class.get()}, {total} no total' if mine else f'{total} no total')

    def update_view(self, _view):
        if self.details.winfo_manager():
            set_text(self.details, self.app.diagnostic_text())


ALT = 0x20000 if os.name == 'nt' else 0x8  # on Windows 0x8 is Num Lock


class ShortcutButton(tk.Frame):
    def __init__(self, parent, app, action):
        super().__init__(parent, bg=t.PANEL)
        self.app, self.action = app, action
        self.button = button(self, app.prefs['shortcuts'][action], self.listen)
        self.button.configure(width=16)
        self.button.pack()
        self.button.bind('<FocusOut>', lambda _: self.show())

    def show(self):
        self.button.unbind('<KeyPress>')
        self.button.configure(text=self.app.prefs['shortcuts'][self.action])

    def listen(self):
        self.button.configure(text='Carrega nas teclas')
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
        super().__init__(app, 'Testar leitura')
        self.done = []
        if not app.regions():
            label(self, 'Escolhe primeiro a zona de uma janela do jogo.').pack()
            return
        self.note = label(self, 'A ler...', 14, color=t.MUTED)
        self.note.pack(anchor='w')
        exe = app.tesseract.get()
        threading.Thread(target=self.read, args=(app.regions(), exe), daemon=True).start()
        self.after(100, self.wait)

    def read(self, regions, exe):
        try:
            from mss import mss
            from PIL import Image
            from ocr_source import AUTO_PROFILE, OCRReader
            with mss() as capture:
                shots = {w: capture.grab(r) for w, r in regions.items()}
            found = []
            for window, shot in shots.items():
                image = Image.frombytes('RGB', shot.size, shot.bgra, 'raw', 'BGRX')
                result = OCRReader(exe, AUTO_PROFILE, detect_unchanged=False).scan(image)
                found.append((window, image, result.lines or [], result.tesseract_ms))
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
            self.app.note_error('Teste de leitura', found)
            set_text(self.note, f'Não foi possível ler: {found}', fg=t.WARN)
            return
        self.note.destroy()
        from PIL import ImageTk
        self.images = []
        for window, image, lines, ms in found:
            label(self, f'{TITLES[window]}, lida em {ms / 1000:.1f} s'.replace('.', ','), 15, True).pack(anchor='w', pady=(t.px(8), t.px(6)))
            row = tk.Frame(self, bg=t.BG)
            row.pack(fill='x')
            small = image.copy()
            small.thumbnail((t.px(480), t.px(260)))
            self.images.append(ImageTk.PhotoImage(small, master=self))
            tk.Label(row, image=self.images[-1], bg=t.NAV, bd=0).pack(side='left', anchor='n')
            label(row, '\n'.join(line[:90] for line in lines[-14:]) or 'Nenhum texto lido.', 13, color=t.SOFT,
                  wraplength=t.px(420)).pack(side='left', anchor='n', padx=(t.px(16), 0))
        button(self, 'Fechar', self.destroy).pack(anchor='e', pady=(t.px(16), 0))
