"""Countdown of mezzes, debuffs and buffs. No user interface and no OCR here.

A timer never claims more than what was read. When the end cannot be known for
certain it is marked as estimated, with the reason.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import re

from combat_context import split_rank

GROUP = {'mez': 'mez', 'debuff': 'debuff', 'dot': 'debuff', 'slow': 'debuff', 'snare': 'debuff', 'root': 'debuff',
         'fear': 'debuff', 'charm': 'debuff', 'stun': 'debuff', 'buff': 'buff'}
ORDER = {'mez': 0, 'debuff': 1, 'buff': 2}
WARN_S = {'mez': 5, 'debuff': 10, 'buff': 120}
KEEP_EXPIRED_S = 3
FORGET_UNKNOWN_S = 600  # unknown duration and no end seen
SHARED_MESSAGE = 'several abilities show the same message'
SAME_NAME = 'there may be another target with the same name'
MAY_HAVE_BROKEN = 'may have been broken by damage'
READING_GAP = 'the reading stopped during the effect'
MAY_HAVE_DIED = 'a target with this name died'
STARTED_BY_HAND = 'started by hand'
MEASURED = 'the duration was measured in your fights'
_COMMON_NAME = re.compile(r'(?:an?|the)\s', re.I)


@dataclass
class Timer:
    group: str  # mez, debuff, buff
    ability: str
    target: str
    started: float
    duration: int | None  # None: unknown, so only the elapsed time is shown
    breaks_on_damage: bool = False
    reasons: list[str] = field(default_factory=list)
    number: int = 1  # more than one target with this name
    category: str = ''  # of the ability: slow, root, dot...
    mob: int | None = None  # the enemy selected in the game when it started; see targets.py

    @property
    def estimated(self) -> bool:
        return bool(self.reasons) or self.duration is None

    @property
    def label(self) -> str:
        return self.target if self.number == 1 else f'{self.target} ({self.number})'

    def doubt(self, reason: str):
        if reason not in self.reasons:
            self.reasons.append(reason)

    def remaining(self, now: float) -> float | None:
        return None if self.duration is None else max(0.0, self.started + self.duration - now)

    def warning(self, now: float) -> bool:
        left = self.remaining(now)
        return left is not None and left <= min(WARN_S[self.group], self.duration / 4)

    def view(self, now: float) -> dict:
        """What any screen needs to draw this timer."""
        return {'group': self.group, 'ability': self.ability, 'target': self.label, 'duration': self.duration,
                'remaining': self.remaining(now), 'elapsed': max(0.0, now - self.started),
                'estimated': self.estimated, 'reasons': list(self.reasons), 'warning': self.warning(now)}


class TimerBoard:
    def __init__(self, config, catalog, measured=lambda ability: None):
        self.config, self.catalog, self.measured = config, catalog, measured
        self._timers: list[Timer] = []

    @staticmethod
    def _key(ability, target):
        return ability.casefold(), target.casefold()

    def start(self, ability: str, target: str, at: float, reasons=(), mob=None) -> Timer | None:
        """None when this kind of ability has no timer."""
        entries = self.catalog.find(ability, self.config.class_of(self.config.player_name))
        entry = next((e for e in entries if e.category in GROUP), None)
        if entry is None:
            return None
        group = GROUP[entry.category]
        if group != 'buff' and target == self.config.player_name:
            return None  # the game already shows the debuffs on the user
        duration, breaks = entry.duration(split_rank(ability)[1]), entry.breaks_on_damage or group == 'mez'
        timer = Timer(group, ability, target, at, duration, breaks, list(reasons), category=entry.category, mob=mob)
        if duration is None and not breaks:  # damage can end those early, so what was measured says little
            timer.duration = self.measured(entry.name)
            if timer.duration:
                timer.doubt(MEASURED)
        same = [t for t in self._timers if self._key(t.ability, t.target) == self._key(ability, target)]
        if not _COMMON_NAME.match(target):
            self._timers = [t for t in self._timers if t not in same]
            self._timers.append(timer)
            return timer
        if mob is not None:  # the game showed which one it was
            renewed = next((t for t in same if t.mob == mob), None)
        else:
            for t in same:
                if t.remaining(at) != 0:
                    timer.doubt(SAME_NAME)
                    t.doubt(SAME_NAME)
            # Nobody repeats an effect that has most of its time left: it is on
            # another target with the same name. Otherwise the oldest one is renewed.
            # A proc is not chosen: it repeats at any moment on the one being hit.
            early = [] if entry.proc else [t for t in same if t.duration and t.remaining(at) > t.duration / 2]
            renewed = min((t for t in same if t not in early), key=lambda t: t.started, default=None)
        if renewed:
            timer.number = renewed.number
            self.cancel(renewed)
        else:
            timer.number = next(n for n in range(1, len(same) + 2) if n not in {t.number for t in same})
        self._timers.append(timer)
        return timer

    def start_by_hand(self, ability: str, target: str, at: float) -> Timer | None:
        return self.start(ability, target, at, [STARTED_BY_HAND])

    def cancel(self, timer: Timer):
        self._timers = [t for t in self._timers if t is not timer]

    def on_moment(self, m, mob=None):
        """`mob`: the enemy it is about, when the game showed which one."""
        if m.kind == 'effect_start':
            self.start(m.ability, m.target, m.timestamp, [SHARED_MESSAGE] if len(m.alternatives) > 1 else [], mob)
        elif m.kind in ('effect_end', 'awaken'):
            names = {n.casefold() for n in m.alternatives or (m.ability,)}
            ended = [t for t in self._on(m.target, m.timestamp)
                     if (t.group == 'mez' if m.kind == 'awaken' else self._base(t.ability) in names)]
            if ended:
                first = min(ended, key=lambda t: t.started + (t.duration or 0))
                self.cancel(first)
        elif m.kind == 'death':
            for t in self._on(m.target, m.timestamp):
                if mob is not None and t.mob is not None:
                    if t.mob == mob:
                        self.cancel(t)
                elif _COMMON_NAME.match(t.target):
                    t.doubt(MAY_HAVE_DIED)
                else:
                    self.cancel(t)

    def on_target_death(self, target: str, at: float):
        """The one being fought died: its debuffs went with it. A mez was on another one."""
        debuffs = [t for t in self._on(target, at) if t.group == 'debuff' and t.mob is None]
        if all(t.number == 1 for t in debuffs):
            for t in debuffs:
                self.cancel(t)

    def on_damage(self, target: str, at: float):
        for t in self._on(target, at):
            if t.breaks_on_damage:
                t.doubt(MAY_HAVE_BROKEN)

    def on_reading_gap(self):
        """A pause or a loss of continuity: an end may have passed unseen."""
        for t in self._timers:
            t.doubt(READING_GAP)

    def _base(self, ability: str) -> str:
        found = self.catalog.find(ability)
        return (found[0].name if found else ability).casefold()

    def _on(self, target: str, at: float) -> list[Timer]:
        """The windows are read separately: ignore what happened before the start."""
        return [t for t in self._timers if t.target.casefold() == target.casefold() and at > t.started]

    def active(self, now: float) -> list[Timer]:
        """Mezzes, then debuffs, then buffs; the first to end comes first."""
        for t in list(self._timers):
            lasts = FORGET_UNKNOWN_S if t.duration is None else t.duration + KEEP_EXPIRED_S
            if now > t.started + lasts:
                self.cancel(t)
        return sorted(self._timers, key=lambda t: (
            ORDER[t.group], t.duration is None, t.started + (t.duration or 0)))

    def clear(self):
        self._timers.clear()
