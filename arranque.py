"""Starts the installed app. There is no console, so a failure is shown and kept."""
import ctypes
import faulthandler
from pathlib import Path
import runpy
import traceback

import places


def main():
    folder = places.UPDATES.parent if places.UPDATES else places.HERE / 'data'
    folder.mkdir(parents=True, exist_ok=True)
    crash = open(folder / 'falha.txt', 'w', encoding='utf-8')
    faulthandler.enable(crash)
    try:
        runpy.run_path(str(Path(__file__).with_name('app.py')), run_name='__main__')
    except Exception:
        traceback.print_exc(file=crash)
        crash.flush()
        ctypes.windll.user32.MessageBoxW(None, f'A app parou por causa de um erro. Os detalhes estão em:\n{crash.name}',
                                         'M&M Companion', 0x10)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
