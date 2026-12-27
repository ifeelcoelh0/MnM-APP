"""Read-only inspection of archived sessions; never opens archives for writing.

Archived SQLite remains the source of truth. Player attribution is delegated to
PartyStats.attribute_event, using the party snapshot saved with each archive.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from engine import Event, PartyConfig, PartyStats


@dataclass(frozen=True)
class ArchivedSession:
    path: Path
    label: str
    events: int
    started: float | None
    ended: float | None
    totals: dict[str, dict[str, int]]
    unattributed: int = 0
    error: str = ''
    metrics: dict | None = None

    @property
    def total_damage(self):
        return sum(row['damage'] for row in self.totals.values())

    @property
    def total_healing(self):
        return sum(row['healing'] for row in self.totals.values())

    @property
    def duration(self):
        if self.started is None or self.ended is None:
            return 0
        return max(0, self.ended - self.started)


def enumerate_archives(directory: Path):
    """Only enumerate archives in the selected history directory."""
    folder = Path(directory)
    if not folder.is_dir():
        return []
    return sorted(folder.glob('session_*.sqlite3'), key=lambda p: p.name, reverse=True)


def inspect_archive(path: Path) -> ArchivedSession:
    """Stream archive events and resolve with its *saved* party, not today's one."""
    path = Path(path)
    stamp = path.stat().st_mtime if path.is_file() else 0
    label = datetime.fromtimestamp(stamp).strftime('%d/%m/%Y %H:%M') if stamp else path.name
    if not path.is_file():
        return ArchivedSession(path, label, 0, None, None, {}, error='Ficheiro não encontrado')
    try:
        config_file = path.with_suffix('.json')
        if not config_file.exists():
            return ArchivedSession(path, label, 0, None, None, {}, error='Configuração da party em falta')
        try:  # strictly read-only: an archive is never repaired or renamed here
            config = PartyConfig.from_dict(json.loads(config_file.read_text(encoding='utf-8')))
        except ValueError:
            return ArchivedSession(path, label, 0, None, None, {}, error='Configuração da party danificada')
        owner_stats = PartyStats(config)  # no SQLite connection, only shared attribution logic
        totals = {member: {'damage': 0, 'healing': 0, 'incoming': 0} for member in config.members}
        conn = sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro', uri=True)
        conn.row_factory = sqlite3.Row
        try:
            cols = {r['name'] for r in conn.execute('PRAGMA table_info(events)')}
            if not {'timestamp','source','kind','amount','ability','target'}.issubset(cols):
                raise ValueError('Esquema de eventos inválido')
            defaults = {'school': "''", 'raw': "''", 'inferred_target': '0',
                        'source_raw': "''", 'target_raw': "''", 'confidence': "'confirmed'",
                        'normalized': "''", 'corrections': "''",
                        'owner': "''", 'pet': "''", 'attribution': "''"}
            fields = ['timestamp','source','kind','amount','ability','target'] + list(defaults)
            expressions = [name if name in cols else f'{defaults[name]} AS {name}' for name in fields]
            count, missing, first, last = 0, 0, None, None
            for row in conn.execute('SELECT ' + ','.join(expressions) + ' FROM events ORDER BY id'):
                e = Event(float(row['timestamp']), row['source'] or '', row['kind'] or '',
                          int(row['amount']), row['ability'] or '', row['target'] or '',
                          row['school'] or '', row['raw'] or '', bool(row['inferred_target']),
                          row['source_raw'] or '', row['target_raw'] or '',
                          row['confidence'] or 'confirmed', row['normalized'] or '',
                          row['corrections'] or '', row['owner'] or '', row['pet'] or '',
                          row['attribution'] or '')
                count += 1
                first = e.timestamp if first is None else min(first, e.timestamp)
                last = e.timestamp if last is None else max(last, e.timestamp)
                owner, _pet = owner_stats.attribute_event(e)
                if e.kind in ('damage','healing','incoming'):
                    totals.setdefault(owner, {'damage': 0, 'healing': 0, 'incoming': 0})
                    totals[owner][e.kind] += e.amount
                else:
                    missing += 1
            if first is not None:
                label = datetime.fromtimestamp(first).strftime('%d/%m/%Y %H:%M')
            metrics = None
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='session_info'").fetchone():
                found = conn.execute("SELECT value FROM session_info WHERE key='metrics'").fetchone()
                metrics = json.loads(found[0]) if found else None
            return ArchivedSession(path, label, count, first, last, totals, missing, metrics=metrics)
        finally:
            conn.close()
    except (OSError, ValueError, TypeError, sqlite3.Error, KeyError) as exc:
        return ArchivedSession(path, label, 0, None, None, {}, error=str(exc))
