"""Read-only inspection of archived sessions; never opens archives for writing.

Archived SQLite remains the source of truth. Player attribution is delegated to
PartyStats.attribute_event, using the party snapshot saved with each archive.
"""
from __future__ import annotations
from dataclasses import dataclass, fields
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from engine import Event, Moment, PartyConfig, PartyStats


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
    paused: float = 0  # seconds without reading between the first and the last result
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
        return max(0, self.ended - self.started - self.paused)


def enumerate_archives(directory: Path):
    """Only enumerate archives in the selected history directory."""
    folder = Path(directory)
    if not folder.is_dir():
        return []
    return sorted(folder.glob('session_*.sqlite3'), key=lambda p: p.name, reverse=True)


def saved_party(path: Path) -> PartyConfig:
    """The party saved with an archive. Strictly read-only: an archive is never
    repaired or renamed here."""
    config_file = Path(path).with_suffix('.json')
    if not Path(path).is_file():
        raise ValueError('File not found')
    if not config_file.exists():
        raise ValueError('Party configuration missing')
    try:
        return PartyConfig.from_dict(json.loads(config_file.read_text(encoding='utf-8')))
    except ValueError:
        raise ValueError('Party configuration damaged') from None


def open_archive(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f'{Path(path).resolve().as_uri()}?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _columns(conn, table):
    return {r['name'] for r in conn.execute(f'PRAGMA table_info({table})')}


def archived_events(conn):
    """Every event in order; columns that older versions did not have are empty."""
    cols = _columns(conn, 'events')
    if not {'timestamp', 'source', 'kind', 'amount', 'ability', 'target'}.issubset(cols):
        raise ValueError('Invalid event schema')
    names = [f.name for f in fields(Event)]
    for row in conn.execute(f"SELECT {','.join(n for n in names if n in cols)} FROM events ORDER BY id"):
        found = {k: row[k] for k in row.keys() if row[k] is not None}
        yield Event(**{'source': '', 'kind': '', 'ability': '', 'target': '', **found,
                       'timestamp': float(row['timestamp']), 'amount': int(row['amount']),
                       'inferred_target': bool(found.get('inferred_target')),
                       'confidence': found.get('confidence') or 'confirmed'})


def read_archive(path: Path) -> tuple[PartyStats, list[Event], list[Moment], list[tuple]]:
    """Everything in an archive: whose attribution to use, events, moments and
    lines that were not counted. Raises ValueError, OSError or sqlite3.Error."""
    owner_stats = PartyStats(saved_party(path))
    conn = open_archive(path)
    try:
        moments, rejected = [], []
        cols = _columns(conn, 'moments')
        if cols:
            names = [f.name for f in fields(Moment) if f.name in cols]
            moments = [Moment(**{k: r[k] for k in names if r[k] is not None})
                       for r in conn.execute(f"SELECT {','.join(names)} FROM moments ORDER BY id")]
        cols = _columns(conn, 'rejected_lines')
        if cols:
            window = 'window' if 'window' in cols else "''"
            rejected = [tuple(r) for r in conn.execute(
                f'SELECT id, timestamp, line, reason, {window} FROM rejected_lines ORDER BY id')]
        return owner_stats, list(archived_events(conn)), moments, rejected
    finally:
        conn.close()


def paused_seconds(path: Path, first: float | None, last: float | None) -> float:
    """Pauses saved with an archive; 0 for the versions that did not save them."""
    if first is None:
        return 0
    try:
        periods = json.loads(Path(path).with_suffix('.meta.json').read_text(encoding='utf-8'))['pause_periods']
        # The last one is still open: it began when the session was closed.
        spans = [(float(start), last if end is None else float(end)) for start, end in periods]
    except (OSError, ValueError, TypeError, KeyError):
        return 0
    return sum(max(0, min(end, last) - max(start, first)) for start, end in spans)


def inspect_archive(path: Path) -> ArchivedSession:
    """Stream archive events and resolve with its *saved* party, not today's one."""
    path = Path(path)
    stamp = path.stat().st_mtime if path.is_file() else 0
    label = datetime.fromtimestamp(stamp).strftime('%d %b %Y %H:%M') if stamp else path.name
    try:
        config = saved_party(path)
        owner_stats = PartyStats(config)  # no SQLite connection, only shared attribution logic
        totals = {member: {'damage': 0, 'healing': 0, 'incoming': 0} for member in config.members}
        conn = open_archive(path)
        try:
            count, missing, first, last = 0, 0, None, None
            for e in archived_events(conn):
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
                label = datetime.fromtimestamp(first).strftime('%d %b %Y %H:%M')
            metrics = None
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='session_info'").fetchone():
                found = conn.execute("SELECT value FROM session_info WHERE key='metrics'").fetchone()
                metrics = json.loads(found[0]) if found else None
            return ArchivedSession(path, label, count, first, last, totals, missing, metrics=metrics,
                                   paused=paused_seconds(path, first, last))
        finally:
            conn.close()
    except (OSError, ValueError, TypeError, sqlite3.Error, KeyError) as exc:
        return ArchivedSession(path, label, 0, None, None, {}, error=str(exc))
