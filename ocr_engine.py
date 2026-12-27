"""One image in, lines of text with their position out."""
from __future__ import annotations
import logging
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import threading

log = logging.getLogger('mnm')
WORKER = Path(__file__).with_name('ocr_worker.py')
NO_WINDOW = 0x08000000  # Windows: no console window


def lines_of(tsv: str) -> list[tuple[float, str]]:
    """(vertical centre, text) of each line, from Tesseract's table of words."""
    lines: dict[tuple, list] = {}
    for row in tsv.splitlines():
        cell = row.split('\t', 11)
        if len(cell) == 12 and cell[0] == '5' and cell[11].strip():
            lines.setdefault(tuple(cell[1:5]), []).append((int(cell[7]) + int(cell[9]) / 2, cell[11].strip()))
    return [(sum(y for y, _ in words) / len(words), ' '.join(w for _, w in words)) for words in lines.values()]


class Engine:
    """Tesseract kept loaded; tesseract.exe when that is not possible."""
    def __init__(self, executable: str, timeout: float):
        self.executable, self.timeout = executable, timeout
        self.failures = 0
        self._process = None

    def read(self, image) -> list[tuple[float, str]]:
        image = image.convert('L')
        if self.failures < 2:
            try:
                found = lines_of(self._ask(image))
                self.failures = 0
                return found
            except Exception as exc:
                self.failures += 1
                self.close()
                log.warning('Tesseract carregado indisponível (%s); a usar o programa.', exc)
        import pytesseract
        if self.executable:
            pytesseract.pytesseract.tesseract_cmd = self.executable
        return lines_of(pytesseract.image_to_data(image, lang='eng', config='--psm 6', timeout=self.timeout))

    def _ask(self, image) -> str:
        if self._process is None:
            self._process = subprocess.Popen(
                [sys.executable, str(WORKER), self.executable or shutil.which('tesseract') or ''], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, creationflags=NO_WINDOW if os.name == 'nt' else 0)
        process = self._process
        watchdog = threading.Timer(self.timeout, process.kill)
        watchdog.start()
        try:
            process.stdin.write(struct.pack('<II', *image.size) + image.tobytes())
            process.stdin.flush()
            head = process.stdout.read(4)
            if len(head) < 4:
                raise RuntimeError('sem resposta')
            size = struct.unpack('<I', head)[0]
            found = process.stdout.read(size)
        finally:
            watchdog.cancel()
        if len(found) < size:
            raise RuntimeError('resposta incompleta')
        return found.decode('utf-8', 'replace')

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
