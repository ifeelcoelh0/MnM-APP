"""Keeps Tesseract loaded in a separate process, for one game window.

Starting tesseract.exe for every reading costs more than reading one line.
This process loads the library installed with it once and answers requests on
its standard input. If anything here fails, the app goes back to tesseract.exe.

Request: width, height (two 32-bit integers) and that many grey pixels.
Answer: length (32-bit integer) and the words found, as Tesseract's TSV.
"""
from __future__ import annotations
import ctypes
from ctypes import util
import os
from pathlib import Path
import struct
import sys


def find_library(executable: str) -> tuple[str, bytes | None]:
    """The library next to the program, and its data folder."""
    if os.name != 'nt':
        return util.find_library('tesseract') or '', None
    folder = Path(executable).parent
    names = sorted([*folder.glob('libtesseract*.dll'), *folder.glob('tesseract*.dll')])
    if not names:
        raise FileNotFoundError('biblioteca do Tesseract')
    os.add_dll_directory(str(folder))
    os.environ['PATH'] = f'{folder};' + os.environ.get('PATH', '')
    data = next((d for d in (folder / 'tessdata', folder.parent / 'share/tessdata') if (d / 'eng.traineddata').exists()), None)
    return str(names[0]), str(data).encode('mbcs') if data else None


def load(executable: str):
    name, data = find_library(executable)
    lib, handle = ctypes.CDLL(name), ctypes.c_void_p
    lib.TessBaseAPICreate.restype = handle
    lib.TessBaseAPIInit3.argtypes = [handle, ctypes.c_char_p, ctypes.c_char_p]
    lib.TessBaseAPISetPageSegMode.argtypes = [handle, ctypes.c_int]
    lib.TessBaseAPISetImage.argtypes = [handle, ctypes.c_char_p] + [ctypes.c_int] * 4
    lib.TessBaseAPISetSourceResolution.argtypes = [handle, ctypes.c_int]
    lib.TessBaseAPIGetTsvText.argtypes, lib.TessBaseAPIGetTsvText.restype = [handle, ctypes.c_int], handle
    lib.TessDeleteText.argtypes = [handle]
    api = lib.TessBaseAPICreate()
    if lib.TessBaseAPIInit3(api, data, b'eng'):
        raise RuntimeError('dados do Tesseract')
    lib.TessBaseAPISetPageSegMode(api, 6)

    def read(width: int, height: int, pixels: bytes) -> bytes:
        lib.TessBaseAPISetImage(api, pixels, width, height, 1, width)
        lib.TessBaseAPISetSourceResolution(api, 70)
        text = lib.TessBaseAPIGetTsvText(api, 0)
        if not text:
            return b''
        try:
            return ctypes.string_at(text)
        finally:
            lib.TessDeleteText(text)
    return read


def main():
    source, answer = sys.stdin.buffer, sys.stdout.buffer
    read = load(sys.argv[1])
    while len(head := source.read(8)) == 8:
        width, height = struct.unpack('<II', head)
        found = read(width, height, source.read(width * height))
        answer.write(struct.pack('<I', len(found)) + found)
        answer.flush()
    os._exit(0)  # the library complains when it is closed in order


if __name__ == '__main__':
    main()
