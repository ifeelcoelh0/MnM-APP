"""Keeps what was captured and what was read from it, to investigate mistakes.

Only when the user turns it on. The images show the chosen areas of the screen
and stay on this computer, in the data folder, until the user deletes them.
"""
from __future__ import annotations
from datetime import datetime
import json
from pathlib import Path
import queue
import threading

MAX_BYTES = 500_000_000  # one recording; about an hour or more of two windows
MAX_WAITING = 40  # images; a slow disk must not take all the memory


class Recorder:
    def __init__(self, parent: Path, info: dict, max_bytes: int = MAX_BYTES, on_end=lambda exc: None):
        self.folder = self._new_folder(Path(parent))
        (self.folder / 'info.json').write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding='utf-8')
        self.max_bytes, self.written, self.missing = max_bytes, 0, 0
        self.on_end = on_end
        self._items: queue.Queue = queue.Queue(maxsize=MAX_WAITING)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._write, daemon=True)
        self._thread.start()

    @staticmethod
    def _new_folder(parent: Path) -> Path:
        name = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        for number in range(1, 1000):
            folder = parent / (name if number == 1 else f'{name}_{number}')
            try:
                folder.mkdir(parents=True)
                return folder
            except FileExistsError:
                pass
        raise OSError('no free name for the recording')

    def add(self, window: str, timestamp: float, image, lines):
        """`image` is None for another look at the same screen. Never waits."""
        if self._stop.is_set():
            return
        try:
            self._items.put_nowait((window, timestamp, image, lines))
        except queue.Full:
            self.missing += 1

    def close(self, wait_s: float = 5):
        self._stop.set()
        self._thread.join(wait_s)

    def _write(self):
        ended, number = None, 0
        try:
            with (self.folder / 'readings.jsonl').open('w', encoding='utf-8') as readings:
                while not (self._stop.is_set() and self._items.empty()):
                    try:
                        window, timestamp, image, lines = self._items.get(timeout=0.2)
                    except queue.Empty:
                        continue
                    name = None
                    if image is not None:
                        number += 1
                        name = f'{window or "window"}_{number:06d}.png'
                        image.save(self.folder / name, compress_level=1)
                        self.written += (self.folder / name).stat().st_size
                    text = json.dumps({'t': timestamp, 'window': window, 'image': name, 'lines': lines,
                                       'missing': self.missing}, ensure_ascii=False) + '\n'
                    readings.write(text)
                    readings.flush()
                    self.written += len(text)
                    if self.written >= self.max_bytes:
                        ended = OSError('it reached its largest size')
                        break
        except Exception as exc:  # a full disk must not stop the reading
            ended = exc
        self._stop.set()
        if ended:
            self.on_end(ended)
