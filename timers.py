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

    @property
    def estimated(self) -> bool:
        return bool(self.reasons) or self.duration is None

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
        return {'group': self.group, 'ability': self.ability, 'target': self.target, 'duration': self.duration,
                'remaining': self.remaining(now), 'elapsed': max(0.0, now - self.started),
                'estimated': self.estimated, 'reasons': list(self.reasons), 'warning': self.warning(now)}


class TimerBoard:
    def __init__(self, config, catalog):
        self.config, self.catalog = config, catalog
        self._timers: dict[tuple[str, str], Timer] = {}

    @staticmethod
    def _key(ability, target):
        return ability.casefold(), target.casefold()

    def start(self, ability: str, target: str, at: float, reasons=()) -> Timer | None:
        """None when this kind of ability has no timer."""
        entries = self.catalog.find(ability, self.config.class_of(self.config.player_name))
        entry = next((e for e in entries if e.category in GROUP), None)
        if entry is None:
            return None
        group = GROUP[entry.category]
        if group != 'buff' and target == self.config.player_name:
            return None  # the game already shows the debuffs on the user
        timer = Timer(group, ability, target, at, entry.duration(split_rank(ability)[1]),
                      entry.breaks_on_damage or group == 'mez', list(reasons))
        before = self._timers.get(self._key(ability, target))
        if before and before.remaining(at) != 0 and _COMMON_NAME.match(target):
            timer.doubt(SAME_NAME)
        self._timers[self._key(ability, target)] = timer
        return timer

    def start_by_hand(self, ability: str, target: str, at: float) -> Timer | None:
        return self.start(ability, target, at, [STARTED_BY_HAND])

    def cancel(self, ability: str, target: str):
        self._timers.pop(self._key(ability, target), None)

    def on_moment(self, m):
        if m.kind == 'effect_start':
            self.start(m.ability, m.target, m.timestamp, [SHARED_MESSAGE] if len(m.alternatives) > 1 else [])
        elif m.kind in ('effect_end', 'awaken'):
            names = {n.casefold() for n in m.alternatives or (m.ability,)}
            ended = [t for t in self._on(m.target, m.timestamp)
                     if (t.group == 'mez' if m.kind == 'awaken' else self._base(t.ability) in names)]
            if ended:
                first = min(ended, key=lambda t: t.started + (t.duration or 0))
                self.cancel(first.ability, first.target)
        elif m.kind == 'death':
            for t in self._on(m.target, m.timestamp):
                if _COMMON_NAME.match(t.target):
                    t.doubt(MAY_HAVE_DIED)
                else:
                    self.cancel(t.ability, t.target)

    def on_damage(self, target: str, at: float):
        for t in self._on(target, at):
            if t.breaks_on_damage:
                t.doubt(MAY_HAVE_BROKEN)

    def on_reading_gap(self):
        """A pause or a loss of continuity: an end may have passed unseen."""
        for t in self._timers.values():
            t.doubt(READING_GAP)

    def _base(self, ability: str) -> str:
        found = self.catalog.find(ability)
        return (found[0].name if found else ability).casefold()

    def _on(self, target: str, at: float) -> list[Timer]:
        """The windows are read separately: ignore what happened before the start."""
        return [t for t in self._timers.values() if t.target.casefold() == target.casefold() and at > t.started]

    def active(self, now: float) -> list[Timer]:
        """Mezzes, then debuffs, then buffs; the first to end comes first."""
        for t in list(self._timers.values()):
            lasts = FORGET_UNKNOWN_S if t.duration is None else t.duration + KEEP_EXPIRED_S
            if now > t.started + lasts:
                self.cancel(t.ability, t.target)
        return sorted(self._timers.values(), key=lambda t: (
            ORDER[t.group], t.duration is None, t.started + (t.duration or 0)))

    def clear(self):
        self._timers.clear()
