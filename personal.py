"""The user's own numbers, kept up to date one result at a time.

Reading them never scans the session, so the screen can be refreshed often.
"""
from __future__ import annotations
from collections import defaultdict

from moments import Resists


class PersonalStats:
    def __init__(self, player: str, idle_s: float = 10):
        self.idle_s, self.version = idle_s, -1
        self.restart(player)

    def restart(self, player: str):
        """From zero. The version never repeats, so that the screens notice."""
        self.player = player
        self.version += 1
        self.damage = defaultdict(lambda: [0, 0])      # ability -> [hits, amount]
        self.heal_ability = defaultdict(lambda: [0, 0])
        self.heal_target = defaultdict(lambda: [0, 0])
        self.taken = defaultdict(lambda: [0, 0])       # enemy -> [hits, amount]
        self.misses = defaultdict(int)
        self.interrupts = defaultdict(int)
        self.counts = defaultdict(int)                 # moments of the user, by kind
        self.mezzes = 0
        self.last_resist = None
        self.fight_start = self.last_at = None
        self.finished_s = 0.0
        self.moments = 0
        self.resists = Resists(self.player)

    def add_event(self, e, owner: str, pet: str | None = None):
        self.version += 1
        self._in_combat(e.timestamp)
        if owner != self.player:
            return
        for table, key in self._tables(e, pet):
            row = table[key]
            row[0] += 1
            row[1] += e.amount

    def _tables(self, e, pet):
        if e.kind == 'incoming':
            return [(self.taken, e.source or 'Unknown')]
        if e.kind == 'healing':
            return [(self.heal_ability, e.ability or 'Heal'), (self.heal_target, e.target or 'Unknown')]
        ability = e.ability or 'Attack'
        return [(self.damage, f'{pet}: {ability}' if pet else ability)]

    def correct(self, e, owner: str, pet: str | None, amount: int):
        """`e` was counted with another amount; the number of hits is the same."""
        self.version += 1
        if owner != self.player:
            return
        for table, key in self._tables(e, pet):
            table[key][1] += amount - e.amount

    def add_moment(self, m, is_mez: bool = False):
        self.version += 1
        self.moments += 1
        self.resists.add(m)
        if m.kind == 'effect_start' and is_mez:
            self.mezzes += 1
        if m.actor != self.player:
            return
        self.counts[m.kind] += 1
        if m.kind == 'miss':
            self.misses[m.ability or 'Attack'] += 1
        elif m.kind == 'interrupt':
            self.interrupts[m.ability or 'Ability'] += 1
        elif m.kind == 'resist':
            self.last_resist = m

    def _in_combat(self, at: float):
        """A fight goes on while less than `idle_s` passes between results."""
        if self.last_at is None:
            self.fight_start = self.last_at = at
        elif at > self.last_at:  # the two windows can arrive slightly out of order
            if at - self.last_at > self.idle_s:
                self.finished_s += self.last_at - self.fight_start
                self.fight_start = at
            self.last_at = at

    def fighting(self, now: float) -> bool:
        return self.last_at is not None and now - self.last_at <= self.idle_s

    def fight_seconds(self, now: float) -> float:
        """Length of the current fight, or of the last one."""
        if self.last_at is None:
            return 0.0
        end = max(now, self.last_at) if self.fighting(now) else self.last_at
        return end - self.fight_start

    def combat_seconds(self, now: float) -> float:
        return self.finished_s + self.fight_seconds(now)

    def damage_rows(self) -> list[tuple[str, int, int, float | None, int]]:
        """(ability, hits, misses, % missed, amount), highest damage first."""
        rows = []
        for ability in {*self.damage, *self.misses}:
            hits, amount = self.damage.get(ability, (0, 0))
            missed = self.misses.get(ability, 0)
            rows.append((ability, hits, missed, 100 * missed / (hits + missed) if missed else 0.0, amount))
        return sorted(rows, key=lambda r: (-r[4], r[0]))

    @staticmethod
    def ordered(table) -> list[tuple[str, int, int]]:
        return sorted(((k, n, amount) for k, (n, amount) in table.items()), key=lambda r: (-r[2], r[0]))
