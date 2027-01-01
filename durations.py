"""How long effects last, measured in the user's own fights.

The chat says when an effect starts and when it wears off. One pair proves
little: a line may be missed, or two enemies may share a name. So a duration
is used only when most of the last pairs agree on it.
"""
from __future__ import annotations
from collections import defaultdict, deque
from pathlib import Path

from safe_store import read_json, write_json

KEEP = 20  # pairs of each ability; old ones leave, because levels change durations
ENOUGH, SHARE = 3, 0.6  # pairs that must agree, and what part of all of them
MAX_S = 3600


def agreed(samples) -> int | None:
    """The duration most of the samples are near, in whole seconds."""
    best = []
    for middle in samples:
        near = [s for s in samples if abs(s - middle) <= max(1.5, 0.05 * middle)]
        if len(near) > len(best):
            best = near
    if len(best) < ENOUGH or len(best) < SHARE * len(samples):
        return None
    best.sort()
    return max(1, round(best[len(best) // 2]))


def _parse(data) -> dict[str, list[float]]:
    return {name: [float(s) for s in found if 0 < s <= MAX_S][-KEEP:] for name, found in data['samples'].items()}


class DurationBook:
    def __init__(self, path: Path | None = None, notices: list[str] | None = None):
        self.path, self.dirty = path, False
        self.samples = defaultdict(lambda: deque(maxlen=KEEP))
        for name, found in ((read_json(path, _parse, notices) if path else None) or {}).items():
            self.samples[name].extend(found)
        self._started: dict[tuple[str, str], float] = {}

    def started(self, ability: str, target: str, at: float):
        self._started[ability.casefold(), target.casefold()] = at

    def ended(self, ability: str, target: str, at: float):
        since = self._started.pop((ability.casefold(), target.casefold()), None)
        if since is not None and 0 < at - since <= MAX_S:
            self.samples[ability.casefold()].append(round(at - since, 1))
            self.dirty = True

    def died(self, target: str):
        """Its effects went with it: an end read later is of another one with the same name."""
        name = target.casefold()
        self._started = {key: at for key, at in self._started.items() if key[1] != name}

    def forget_running(self):
        """The reading stopped: an end or a new start may have passed unseen."""
        self._started.clear()

    def of(self, ability: str) -> int | None:
        found = self.samples.get(ability.casefold())
        return agreed(found) if found else None

    def save(self):
        if self.dirty and self.path:
            write_json(self.path, {'format': 1, 'samples': {name: list(s) for name, s in sorted(self.samples.items()) if s}})
            self.dirty = False
