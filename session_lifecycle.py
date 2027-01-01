"""Session boundaries independent from OCR/UI; safe backup before reset."""
import contextlib
from datetime import datetime
import logging
import os
from pathlib import Path
import sqlite3
import time
from engine import Event, PartyStats
from safe_store import read_json, set_aside, write_json

log = logging.getLogger('mnm')


def open_session(config, file: Path, notices: list[str]) -> PartyStats:
    """Open the active session. A damaged database is set aside, never deleted."""
    try:
        return PartyStats(config, file)
    except sqlite3.OperationalError:
        raise  # locked, full disk or no permission: the data itself may be fine
    except sqlite3.DatabaseError as exc:
        log.error('Damaged database: %s', exc)
        damaged = set_aside(file)
        for suffix in ('-journal', '-wal', '-shm'):
            extra = file.with_name(file.name + suffix)
            if extra.exists():
                extra.rename(damaged.with_name(damaged.name + suffix))
        stats = PartyStats(config, file)
        try:
            count = _salvage_events(damaged, stats)
        except sqlite3.Error:
            count = 0
        notices.append(f'The session database was damaged. {count} events were recovered; '
                       f'the original file was kept as {damaged.name}.')
        return stats


def _salvage_events(damaged: Path, stats: PartyStats) -> int:
    """Copy whatever is still readable from a damaged session into a new one."""
    saved = []
    with contextlib.closing(sqlite3.connect(f'{damaged.resolve().as_uri()}?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        names = [n.strip() for n in PartyStats._COLUMNS.split(',')]
        try:
            for row in db.execute('SELECT * FROM events ORDER BY id'):
                values = {n: row[n] for n in names if n in row.keys() and row[n] is not None}
                if isinstance(values.get('amount'), int) and isinstance(values.get('timestamp'), float):
                    values['inferred_target'] = bool(values.get('inferred_target'))
                    saved.append(Event(**values))
        except (sqlite3.Error, TypeError):
            pass  # keep the rows before the damage
    stats.add_many(saved)
    return len(saved)


def finish_interrupted_rotation(stats, data_dir: Path) -> Path | None:
    """The session was archived but the app stopped before clearing it.

    Clears it only if the finished archive holds every active event.
    """
    name = stats.get_info('archiving_to')
    if not name:
        return None
    archive = Path(data_dir) / 'sessions' / Path(name).name
    try:
        with contextlib.closing(sqlite3.connect(f'{archive.resolve().as_uri()}?mode=ro', uri=True)) as db:
            complete = db.execute('SELECT COUNT(*) FROM events').fetchone()[0] == stats.event_count
    except sqlite3.Error:
        complete = False
    if complete:
        stats.reset()
        return archive
    stats.set_info('archiving_to', None)
    return None


def archive_and_rotate(stats, config, data_dir: Path, at=None, clock=None) -> Path | None:
    """Archive active data and only then clear it. Never erase after backup failure.

    OCR producer/consumer MUST be stopped before invoking this function.
    The next OCR scan must establish a fresh baseline after this call.
    """
    if not stats.event_count and not stats.moments():
        stats.reset()
        return None
    finished = finish_interrupted_rotation(stats, data_dir)
    if finished:
        return finished
    stamp = (at or datetime.now()).strftime('%Y%m%d_%H%M%S_%f')
    destination = Path(data_dir) / 'sessions' / f'session_{stamp}.sqlite3'
    destination.parent.mkdir(parents=True, exist_ok=True)
    # The archive gets its final name last, so a visible archive is complete.
    partial = destination.with_name(destination.name + '.partial')
    sidecars = [destination.with_suffix('.json'), destination.with_suffix('.meta.json')]
    try:
        stats.set_info('archiving_to', destination.name)
        stats.archive(partial)
        config.save(sidecars[0])
        if clock is not None:
            write_json(sidecars[1], {'pause_periods': clock.intervals(), 'format_version': 1})
        os.replace(partial, destination)
    except Exception:
        # Leave the live events untouched, even if a backup is incomplete.
        for leftover in [partial, *sidecars]:
            leftover.unlink(missing_ok=True)
        with contextlib.suppress(sqlite3.Error):
            stats.set_info('archiving_to', None)
        raise
    stats.reset()
    return destination


class SessionClock:
    """Track pauses for active-duration DPS/HPS, without fabricating events."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.paused_at = None
        self.completed_pauses = []
        self.last_saved_at = None

    def pause(self, now):
        if self.paused_at is None:
            self.paused_at = now

    def resume(self, now):
        if self.paused_at is not None:
            self.completed_pauses.append((self.paused_at, now))
            self.paused_at = None

    @classmethod
    def load(cls, path: Path, notices: list[str] | None = None):
        clock = cls()
        state = read_json(path, cls._parse, notices)
        if state:
            clock.completed_pauses, clock.paused_at, clock.last_saved_at = state
        return clock

    @staticmethod
    def _parse(state):
        pauses = [(float(start), float(end)) for start, end in state.get('completed_pauses', [])
                  if start is not None and end is not None and end >= start]
        paused, saved = (None if v is None else float(v)
                         for v in (state.get('paused_at'), state.get('last_saved_at')))
        return pauses, paused, saved

    def save(self, path: Path):
        self.last_saved_at = time.time()
        write_json(path, {'version':1, 'paused_at':self.paused_at,
             'completed_pauses':self.completed_pauses, 'last_saved_at':self.last_saved_at})

    def intervals(self):
        return [list(p) for p in self.completed_pauses] + (
            [[self.paused_at, None]] if self.paused_at is not None else [])

    def effective_duration(self, first_event, now):
        if first_event is None:
            return 1.0
        total = max(0, now - first_event)
        periods = list(self.completed_pauses)
        if self.paused_at is not None:
            periods.append((self.paused_at, now))
        downtime = sum(max(0, min(end, now)-max(start, first_event)) for start,end in periods)
        return max(1.0, total - downtime)
