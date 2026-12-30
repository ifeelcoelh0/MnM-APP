"""Which enemy the user is fighting.

With the target window of the game being read, it is the one selected there.
Without it, the last one the user attacked, because the chat never says which
one is selected. No screen and no reading here.

Enemies often share a name. The health tells some of them apart: it does not
go up by itself in a fight, so a jump means that another one was selected.
"""
from __future__ import annotations
from collections import deque
from dataclasses import dataclass
from itertools import count

FORGET_S = 30  # without attacking, when only the chat is known
SILENT_S = 5  # without news of the target window, the chat decides again
REMEMBER_S = 180  # an enemy that is no longer selected
RISE, NEAR, DROP = 8, 4, 25  # points of health
ALMOST_DEAD = 20


@dataclass
class Mob:
    number: int
    name: str
    health: float
    seen: float


class Targets:
    def __init__(self):
        self._numbers = count(1)
        self.clear()

    def clear(self):
        self._attacked = '', 0.0
        self._mobs: list[Mob] = []
        self._now: Mob | None = None
        self._looks = deque(maxlen=60)  # (time, the enemy selected then or None)

    def attack(self, name: str, at: float):
        if at >= self._attacked[1]:
            self._attacked = name, at

    def look(self, name: str, health: float, at: float):
        """What the target window shows; '' when nobody is selected."""
        if not name:
            self._now = None
        else:
            self._now = self._which(name, health, at)
            self._now.health, self._now.seen = health, at
        self._looks.append((at, self._now))

    def _which(self, name, health, at) -> Mob:
        self._mobs = [m for m in self._mobs if at - m.seen <= REMEMBER_S]
        now = self._now
        same = now is not None and now.name.casefold() == name.casefold()
        others = [m for m in self._mobs if m is not now and m.name.casefold() == name.casefold()]
        if same and -DROP < health - now.health < RISE:
            return now
        # One selected before keeps its health, or lost some to the others meanwhile.
        back = [m for m in others if health - m.health <= NEAR and (not same or abs(health - m.health) <= NEAR)]
        if back:
            return min(back, key=lambda m: abs(health - m.health))
        if same and health < now.health:
            return now  # a very hard blow
        new = Mob(next(self._numbers), name, health, at)
        self._mobs.append(new)
        return new

    def current(self, now: float) -> tuple[str, int | None]:
        """(name, number that tells it from others of the same name, or None)"""
        if self._looks and now - self._looks[-1][0] <= SILENT_S:
            return (self._now.name, self._now.number) if self._now else ('', None)
        name, at = self._attacked
        return (name, None) if name and now - at <= FORGET_S else ('', None)

    def number_at(self, name: str, at: float) -> int | None:
        """The enemy of this name that was selected when a line came."""
        before = [look for look in self._looks if look[0] <= at + 0.5]
        if not before or at - before[-1][0] > SILENT_S:
            return None
        mob = before[-1][1]
        return mob.number if mob and mob.name.casefold() == name.casefold() else None

    def died(self, name: str) -> tuple[bool, int | None]:
        """(whether it was surely or probably the one being fought, its number)"""
        named = [m for m in self._mobs if m.name.casefold() == name.casefold()]
        weakest = min(named, key=lambda m: m.health, default=None)
        if weakest and (len(named) == 1 or weakest.health <= ALMOST_DEAD):
            self._mobs.remove(weakest)
            if weakest is self._now:
                self._now = None
                self._looks.append((self._looks[-1][0], None))
            return True, weakest.number
        if not named and self._attacked[0].casefold() == name.casefold():
            self._attacked = '', self._attacked[1]
            return True, None
        return False, None
