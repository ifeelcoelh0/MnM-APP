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
# Blocks of Combat, row by row. DPS, healing and damage taken are always on top.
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
    dps: str = ''                                    # the user's, always
    fight: str = ''                                  # length of the current or last fight
    next_timer: tuple | None = None                  # (clock, ability, target, low), the first to end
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
        note, fraction = 'no duration', None
    else:
        note = 'ended' if not left else 'ending' if low else 'estimated' if timer.estimated else ''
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
    before = view.by_group, view.alert, view.next_timer
    view.by_group, view.alert = groups, app.alerts.current(now)
    view.timers = groups['mez'] + groups['debuff'] + groups['buff']
    running = [x for x in active if x.remaining(now)]
    first = min(running, key=lambda x: x.remaining(now), default=None)
    view.next_timer = first and (timer_clock(first, now), first.ability, first.target, app.alerts.is_low(first, now))
    return before != (view.by_group, view.alert, view.next_timer)


def rank_rows(report, app) -> list[tuple]:
    mode = app.mode.get()
    rows = ranking(report, app.config.members, mode)
    top = max([value for _, value, _ in rows] + [0.001])
    shown = []
    for who, value, active in rows:
        me = who == app.config.player_name
        shown.append((who if active else f'{who} (left)', fmt_number(float(value) if 'PS' in mode else value),
                      round(value / top, 3), t.ACCENT if me else t.OTHER_BAR if active else t.FORMER_BAR, me))
    return shown


def build(app, report) -> View:
    now, me, view = report['now'], app.config.player_name, View()
    recent = report['recent'].get(me, {}).get('incoming', 0) / report['window']
    numbers = [(score(report, me, 'DPS 60s'), 'Your DPS'), (score(report, me, 'HPS 60s'), 'Your healing per second'),
               (recent, 'Damage taken per second')]
    view.dps = fmt_number(float(numbers[0][0]))
    if role_of(app.config.class_of(me)) == HEALER:
        numbers[0], numbers[1] = numbers[1], numbers[0]
    view.stats = [(fmt_number(float(v)), text) for v, text in numbers]
    fighting = app.personal.fighting(now) and app.capturing
    view.fight = fmt_clock(app.personal.fight_seconds(now))
    view.stats.append((view.fight, 'Current fight' if fighting else 'Last fight'))
    view.ranking = rank_rows(report, app)
    mode = app.mode.get()
    total = sum(value for _, value, _ in ranking(report, app.config.members, mode))
    view.party_total = fmt_number(float(total) if 'PS' in mode else total)
    view.mode_text = mode_label(mode, report['window'])
    text, fine = app.capture_quality()
    view.problem = '' if fine else text
    show_timers(view, app, now)
    return view


def details(app) -> dict[str, list]:
    """The user's session for the expanded overlay: {title and columns: rows}. Empty tables are left out."""
    mine, tables = app.personal, {}
    tables['Your damage', 'Hits', 'Misses', 'Damage'] = [
        (name, fmt_number(hits), fmt_number(missed), fmt_number(amount))
        for name, hits, missed, _, amount in mine.damage_rows()[:8]]
    tables['Resists', '', 'Resisted', '%'] = [
        (r['ability'], '', str(r['resisted'] + r['immune']) if r['attempts'] is None else
         f"{r['resisted'] + r['immune']} of {r['attempts']}", '?' if r['percent'] is None else f"{r['percent']:.0f}%")
        for r in app.resists()[:5]]
    tables['Your healing', '', 'Heals', 'Healed'] = [
        (name, '', fmt_number(count), fmt_number(amount)) for name, count, amount in mine.ordered(mine.heal_ability)[:5]]
    return {columns: rows for columns, rows in tables.items() if rows}
