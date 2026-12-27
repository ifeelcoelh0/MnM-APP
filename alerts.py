"""Decides when to warn the user. No interface here; the sound is in native.py."""
from __future__ import annotations

SHOW_S = 6
FRESH_S = 15  # a line read much later is history, not a warning


class Alerts:
    def __init__(self, prefs: dict, beep=lambda kind: None):
        self.prefs, self.beep = prefs, beep
        self._warned = set()
        self.message, self.until = '', 0.0

    def raise_alert(self, kind: str, message: str, now: float):
        self.message, self.until = message, now + SHOW_S
        if self.prefs['sound']:
            self.beep(kind)

    def current(self, now: float) -> str:
        return self.message if now < self.until else ''

    def is_low(self, timer, now: float) -> bool:
        """Mezzes and debuffs follow the user's choice; buffs last much longer."""
        if timer.group == 'buff':
            return timer.warning(now)
        left = timer.remaining(now)
        return left is not None and left <= self.prefs['warn_seconds']

    def check(self, timers, now: float):
        alive = set()
        for t in timers:
            key = (t.ability, t.target, t.started)
            alive.add(key)
            if key in self._warned or not self.is_low(t, now):
                continue
            self._warned.add(key)
            if not t.remaining(now):
                continue
            wanted = self.prefs['alert_mez'] if t.group == 'mez' else t.group == 'buff' and self.prefs['alert_buff']
            if wanted:
                self.raise_alert('ending', f'{t.ability} a acabar: {t.target}', now)
        self._warned &= alive

    def on_moment(self, m, player: str, broken_mez, now: float):
        """`broken_mez`: the mezz timer this message ended before its time."""
        if now - m.timestamp > FRESH_S:
            return
        if m.kind == 'resist' and m.actor == player and self.prefs['alert_resist']:
            self.raise_alert('resist', f'{m.ability} resistido: {m.target}', now)
        elif broken_mez and self.prefs['alert_mez']:
            self.raise_alert('broken', f'{broken_mez.ability} quebrado: {broken_mez.target}', now)
