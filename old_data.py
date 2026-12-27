"""Brings the history of a version unzipped by hand into the installed app.

The old folder is only read. The copy is finished and checked before it takes
its place, so an interruption leaves nothing half done.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import shutil

from safe_store import InstanceLock

MARKS = ('current_session.sqlite3', 'config.json', 'ui.json')
SKIP_COPY = {'app.lock'}
MAX_DEPTH, MAX_FOLDERS = 4, 20_000  # below each place; a home folder can be huge
SKIP_SEARCH = {'node_modules', 'appdata', '$recycle.bin'}


@dataclass(frozen=True)
class OldData:
    folder: Path       # the `data` folder itself
    last_used: float
    sessions: int      # archived

    @property
    def text(self) -> str:
        when = datetime.fromtimestamp(self.last_used).strftime('%d %b %Y %H:%M')
        count = '1 saved session' if self.sessions == 1 else f'{self.sessions} saved sessions'
        return f'{self.folder.parent.name}: used on {when}, {count}'


def has_data(folder: Path) -> bool:
    return any((Path(folder) / name).is_file() for name in MARKS)


def inspect(folder: Path) -> OldData | None:
    """`folder` may be the `data` folder or the app folder that contains it."""
    for data in (Path(folder), Path(folder) / 'data'):
        try:
            # A lone config.json belongs to any program; the app also has one of these.
            if not has_data(data) or not ((data / 'current_session.sqlite3').is_file() or (data.parent / 'engine.py').is_file()):
                continue
            used = max((data / name).stat().st_mtime for name in MARKS if (data / name).is_file())
            return OldData(data, used, len(list((data / 'sessions').glob('session_*.sqlite3'))))
        except OSError:
            continue
    return None


def usual_places() -> list[Path]:
    home = Path.home()
    roots = [home, *(Path(os.environ[v]) for v in ('OneDrive', 'OneDriveConsumer') if os.environ.get(v))]
    # Also as a Portuguese Windows calls them.
    names = ('Downloads', 'Transferências', 'Desktop', 'Ambiente de Trabalho', 'Documents', 'Documentos')
    found = [root / name for root in roots for name in names]
    return list(dict.fromkeys(p for p in found if p.is_dir()))


def search(places: list[Path]) -> list[OldData]:
    """Most recently used first."""
    found, left = {}, MAX_FOLDERS
    for place in places:
        depth = len(place.parts)
        for folder, inside, _files in os.walk(place):
            left -= 1
            if left < 0:
                break
            if 'data' in inside:
                data = inspect(Path(folder) / 'data')
                if data:
                    found[data.folder] = data
                    inside.remove('data')
            deep = len(Path(folder).parts) - depth >= MAX_DEPTH
            inside[:] = [] if deep else [n for n in inside if n.lower() not in SKIP_SEARCH and not n.startswith('.')]
    return sorted(found.values(), key=lambda d: -d.last_used)


def _files(folder: Path) -> dict[str, int]:
    return {str(p.relative_to(folder)): p.stat().st_size for p in folder.rglob('*')
            if p.is_file() and p.name not in SKIP_COPY}


def bring(source: Path, target: Path):
    """Raises OSError, with nothing changed, if the copy cannot be completed."""
    source, target = Path(source), Path(target)
    if has_data(target):
        raise OSError('This installation already has data.')
    lock = InstanceLock(source / 'app.lock') if (source / 'app.lock').exists() else None
    if lock and not lock.acquire():
        raise OSError('The old version is still open. Close it and try again.')
    partial = target.with_name(target.name + '.copying')
    try:
        if partial.exists():
            shutil.rmtree(partial)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copytree(source, partial, ignore=lambda _folder, names: SKIP_COPY & set(names))
        except shutil.Error as exc:
            raise OSError(f'Some files were not copied: {exc.args[0][0][0]}') from exc
        if _files(partial) != _files(source):
            raise OSError('The copy is different from the original.')
        if target.exists():
            target.rename(target.with_name(f'{target.name}.empty-{datetime.now():%Y%m%d_%H%M%S}'))
        partial.rename(target)
    finally:
        if lock:
            lock.release()
        shutil.rmtree(partial, ignore_errors=True)
