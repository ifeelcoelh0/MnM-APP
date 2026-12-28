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
    crash_file = folder / 'crash.txt'
    try:  # opening the app again must not lose what happened
        if crash_file.stat().st_size:
            crash_file.replace(folder / 'crash_before.txt')
    except OSError:
        pass  # there is none, or an app that is already open is using it
    crash = open(crash_file, 'w', encoding='utf-8')
    faulthandler.enable(crash)
    try:
        runpy.run_path(str(Path(__file__).with_name('app.py')), run_name='__main__')
    except Exception:
        traceback.print_exc(file=crash)
        crash.flush()
        ctypes.windll.user32.MessageBoxW(None, f'The app stopped because of an error. The details are in:\n{crash.name}',
                                         'M&M Companion', 0x10)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
