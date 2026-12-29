"""Reads the rows of the game's chat with the shapes of its own letters.

A small program (the folder `letters`) draws each line again with the letters
of the game and compares it with the image, pixel by pixel. What it cannot
explain in full it does not read, so an amount is never a guess; those rows
go to Tesseract. It only knows text on black.
"""
from __future__ import annotations
import logging
import os
from pathlib import Path
import struct
import subprocess
import threading

import places

log = logging.getLogger('mnm')
NAME = 'letters.exe' if os.name == 'nt' else 'letters'
NO_WINDOW = 0x08000000  # Windows: no console window
MAX_FAILURES = 2
TIMEOUT_S = 8  # reading takes milliseconds; finding the size of the text, about one second


def find_program() -> Path | None:
    """Beside the installed app, or built from source."""
    for path in (places.HERE.parent / 'letters' / NAME, places.HERE / 'letters' / 'target' / 'release' / NAME):
        if path.is_file():
            return path
    return None


class Letters:
    """The program kept running for one window, because it learns the size of its text."""
    def __init__(self, program: Path | None = None):
        self.program = program or find_program()
        self.size = 0.0  # of the text, as a share of the learned one; 0 while unknown
        self.failures = 0
        self._process = None

    @property
    def usable(self) -> bool:
        return self.program is not None and self.failures < MAX_FAILURES

    def read(self, image, rows: list[tuple[int, int, bool]]) -> list[str | None]:
        """`image`: the brightest channel. `rows`: top, bottom, and whether an edge may cut it."""
        nothing = [None] * len(rows)
        if not rows or not self.usable:
            return nothing
        try:
            size, *lines = self._ask(image, rows).split('\n')
            if len(lines) != len(rows):
                raise RuntimeError('wrong answer')
            self.size, self.failures = float(size), 0
        except Exception as exc:
            self.failures += 1
            self.close()
            log.warning('The letters of the game were not read (%s); using Tesseract.', exc)
            return nothing
        return [line[1:] if line else None for line in lines]

    def _ask(self, image, rows) -> str:
        if self._process is None:
            self._process = subprocess.Popen(
                [str(self.program)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=NO_WINDOW if os.name == 'nt' else 0)
        process = self._process
        watchdog = threading.Timer(TIMEOUT_S, process.kill)
        watchdog.start()
        try:
            process.stdin.write(struct.pack('<III', *image.size, len(rows)) +
                                b''.join(struct.pack('<III', *row) for row in rows) + image.tobytes())
            process.stdin.flush()
            head = process.stdout.read(4)
            if len(head) < 4:
                raise RuntimeError('no answer')
            size = struct.unpack('<I', head)[0]
            found = process.stdout.read(size)
        finally:
            watchdog.cancel()
        if len(found) < size:
            raise RuntimeError('incomplete answer')
        return found.decode('utf-8')

    def close(self):
        process, self._process = self._process, None
        if process is not None:
            process.kill()
            for pipe in (process.stdin, process.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass
            process.wait(2)
