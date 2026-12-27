"""Small-file persistence that survives crashes, damaged files and a second copy.

A write replaces the file in one step and keeps the previous good version as
`<name>.bak`. A damaged file is set aside, never overwritten or deleted.
"""
from __future__ import annotations
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import time


def _replace(source: Path, target: Path):
    """os.replace, tolerating a brief lock by antivirus or indexing on Windows."""
    for attempt in range(4):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == 3:
                raise
            time.sleep(0.05 * (attempt + 1))


def backup_path(path: Path) -> Path:
    return path.with_name(path.name + '.bak')


def _is_json(raw: bytes) -> bool:
    try:
        json.loads(raw.decode('utf-8'))
        return True
    except ValueError:
        return False


def write_json(path: Path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, indent=2, ensure_ascii=False).encode('utf-8')
    temporary = path.with_name(path.name + '.tmp')
    if path.exists():
        current = path.read_bytes()
        if current == data:
            return
        if _is_json(current):
            temporary.write_bytes(current)
            _replace(temporary, backup_path(path))
    try:
        with open(temporary, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def set_aside(path: Path) -> Path:
    """Rename a damaged file so it can still be examined or repaired."""
    path = Path(path)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    target = path.with_name(f'{path.stem}.danificado-{stamp}{path.suffix}')
    _replace(path, target)
    return target


def read_json(path: Path, parse, notices: list[str] | None = None):
    """Return parse(content), or None when there is nothing usable.

    `parse` validates and must raise ValueError for a wrong structure. When the
    file is damaged, the last good copy is restored and `notices` explains it.
    """
    path = Path(path)
    notices = notices if notices is not None else []
    if not path.exists():
        return None

    def attempt(source):
        try:
            return parse(json.loads(source.read_bytes().decode('utf-8')))
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError) as exc:
            raise ValueError(str(exc)) from exc

    try:
        return attempt(path)
    except OSError as exc:
        notices.append(f'Não foi possível ler {path.name}: {exc}')
        return None
    except ValueError:
        pass
    try:
        kept = set_aside(path).name
    except OSError:
        kept = path.name
    try:
        value = attempt(backup_path(path))
        shutil.copyfile(backup_path(path), path)
        notices.append(f'{path.name} estava danificado. Foi reposta a última cópia boa; o original ficou em {kept}.')
        return value
    except (OSError, ValueError):
        notices.append(f'{path.name} estava danificado e não havia cópia boa. Foram usados valores iniciais; '
                       f'o original ficou em {kept}.')
        return None


class InstanceLock:
    """One running app per data folder. The system frees it if the app crashes."""
    def __init__(self, path: Path):
        self.path = Path(path)
        self._file = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, 'a+b')
        try:
            handle.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._file = handle
        return True

    def release(self):
        if self._file:
            self._file.close()
            self._file = None
