"""Turns the state of the app into what the screens show. No widgets here."""
from __future__ import annotations
from dataclasses import dataclass, field
import math

from engine import ranking, score
from . import theme as t
from .definitions import fmt_clock, fmt_number, mode_label

CONTROL, HEALER, CASTER, MELEE = 'control', 'healer', 'caster', 'melee'
ROLES = {'Enchanter': CONTROL, 'Bard': CONTROL, 'Cleric': HEALER, 'Druid': HEALER, 'Shaman': HEALER,
         'Wizard': CASTER, 'Elementalist': CASTER, 'Necromancer': CASTER}
# Blocks of Combate, row by row. DPS, healing and damage taken are always on top.
LAYOUTS = {
    CONTROL: (('mez',), ('debuffs',), ('resists', 'buffs'), ('damage',)),
    HEALER: (('heal',), ('buffs', 'debuffs'), ('resists', 'taken')),
    CASTER: (('damage',), ('debuffs', 'buffs'), ('resists', 'taken')),
    MELEE: (('damage',), ('taken', 'buffs'), ('debuffs',)),
}


def role_of(class_name: str) -> str:
    return ROLES.get(class_name, MELEE)


@dataclass
class View:
    stats: list = field(default_factory=list)        # (value, label), the most relevant first
    short_stats: list = field(default_factory=list)  # the same, for the overlay
    timers: list = field(default_factory=list)       # every timer, mezzes first
    by_group: dict = field(default_factory=dict)
    ranking: list = field(default_factory=list)
    party_total: str = ''
    mode_text: str = ''
    alert: str = ''
    problem: str = ''


def timer_clock(timer, now: float) -> str:
    left = timer.remaining(now)
    if left is None:
        return fmt_clock(now - timer.started)
    left = math.ceil(left)
    if left >= 3600:
        return f'{left // 3600}h{left // 60 % 60:02d}'
    return f'{left} s' if timer.duration <= 60 else fmt_clock(left)


def timer_row(timer, now: float, low: bool) -> tuple:
    left = timer.remaining(now)
    if left is None:
        note, fraction = 'sem duração', None
    else:
        note = 'acabou' if not left else 'a acabar' if low else 'estimado' if timer.estimated else ''
        fraction = round(left / timer.duration, 2)  # finer steps only cost redraws
    return timer_clock(timer, now), timer.target, timer.ability, note, fraction, low


def show_timers(view: View, app, now: float) -> bool:
    """Refresh only the countdowns; returns whether anything visible changed."""
    active = app.timers.active(now)
    app.alerts.check(active, now)
    if not app.prefs['show_estimated']:
        active = [x for x in active if not x.estimated]
    groups = {'mez': [], 'debuff': [], 'buff': []}
    for timer in active:
        groups[timer.group].append(timer_row(timer, now, app.alerts.is_low(timer, now)))
    before = view.by_group, view.alert
    view.by_group, view.alert = groups, app.alerts.current(now)
    view.timers = groups['mez'] + groups['debuff'] + groups['buff']
    return before != (view.by_group, view.alert)


def rank_rows(report, app) -> list[tuple]:
    mode = app.mode.get()
    rows = ranking(report, app.config.members, mode)
    top = max([value for _, value, _ in rows] + [0.001])
    shown = []
    for who, value, active in rows:
        me = who == app.config.player_name
        shown.append((who if active else f'{who} (saiu)', fmt_number(float(value) if 'PS' in mode else value),
                      round(value / top, 3), t.ACCENT if me else t.OTHER_BAR if active else t.FORMER_BAR, me))
    return shown


def build(app, report) -> View:
    now, me, view = report['now'], app.config.player_name, View()
    recent = report['recent'].get(me, {}).get('incoming', 0) / report['window']
    numbers = [(score(report, me, 'DPS 60s'), 'O teu DPS', 'DPS'),
               (score(report, me, 'HPS 60s'), 'A tua cura por segundo', 'Cura/s'),
               (recent, 'Dano recebido por segundo', 'Recebido/s')]
    if role_of(app.config.class_of(me)) == HEALER:
        numbers[0], numbers[1] = numbers[1], numbers[0]
    view.stats = [(fmt_number(float(v)), long) for v, long, _ in numbers]
    fighting = app.personal.fighting(now) and app.capturing
    view.stats.append((fmt_clock(app.personal.fight_seconds(now)), 'Combate atual' if fighting else 'Último combate'))
    view.short_stats = [(fmt_number(float(v)), short) for v, _, short in numbers]
    view.ranking = rank_rows(report, app)
    mode = app.mode.get()
    total = sum(value for _, value, _ in ranking(report, app.config.members, mode))
    view.party_total = fmt_number(float(total) if 'PS' in mode else total)
    view.mode_text = mode_label(mode, report['window'])
    text, fine = app.capture_quality()
    view.problem = '' if fine else text
    show_timers(view, app, now)
    return view
