"""Persistent friend list, separate from the currently active party."""
from __future__ import annotations
from pathlib import Path
from safe_store import read_json, write_json

class PlayerRoster:
    def __init__(self, path: Path, notices: list[str] | None = None):
        self.path = Path(path)
        self.names = []
        for name in read_json(self.path, self._parse, notices) or []:
            self.add(name, persist=False)

    @staticmethod
    def _parse(data):
        names = data.get('players', [])
        if not isinstance(names, list):
            raise ValueError('estrutura inválida')
        return [n for n in names if isinstance(n, str)]

    def add(self, name: str, persist=True) -> bool:
        name = str(name).strip()
        if not name or not name.replace("'", '').replace('-', '').isalnum() or len(name) > 40:
            return False
        if any(n.casefold() == name.casefold() for n in self.names):
            return False
        self.names.append(name)
        self.names.sort(key=str.casefold)
        if persist:
            self.save()
        return True

    def remove(self, name: str) -> bool:
        previous = len(self.names)
        self.names = [n for n in self.names if n.casefold() != name.strip().casefold()]
        if len(self.names) < previous:
            self.save()
            return True
        return False

    def save(self):
        write_json(self.path, {'version':1, 'players':self.names})
