"""Tries the installer on a clean Windows, as a user would. Used by GitHub Actions.

    python build/try_on_windows.py FOLDER_WITH_INSTALLER FOLDER_WITH_NEXT_VERSION SCREENSHOTS
    python build/try_on_windows.py FOLDER_WITH_BETA5 FOLDER_WITH_INSTALLER SCREENSHOTS beta5
    python build/try_on_windows.py FOLDER_WITH_OLDER_VERSION FOLDER_OF_THE_PUBLISHED_ONE SCREENSHOTS published

It installs and removes the app for the current user: never run it on a
computer where the app is in use.
"""
import base64
import ctypes
from ctypes import wintypes as w
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time

from PIL import ImageGrab

LOCAL = Path(os.environ['LOCALAPPDATA'])
APP = LOCAL / 'Programs' / 'MnM Companion'
EXE = APP / 'MnM Companion.exe'
DATA = LOCAL / 'MnM Companion' / 'data'
NAME = 'MnM_Companion_Setup.exe'
RUNNING = []
user32 = ctypes.windll.user32
user32.FindWindowW.restype = w.HWND
user32.SendMessageW.argtypes = user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.SetForegroundWindow.argtypes = [w.HWND]


def windows():
    """{title: handle} of what is on screen."""
    found = {}
    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(handle, _):
        if user32.IsWindowVisible(w.HWND(handle)):
            text = ctypes.create_unicode_buffer(300)
            user32.GetWindowTextW(w.HWND(handle), text, 300)
            if text.value:
                found[text.value] = handle
        return True
    user32.EnumWindows(each, 0)
    return found


def wait(what, condition, seconds=40):
    until = time.time() + seconds
    while time.time() < until:
        value = condition()
        if value:
            print('ok  ', what, flush=True)
            return value
        time.sleep(0.25)
    shoot('failure')
    crash = DATA.parent / 'crash.txt'
    print(crash.read_text('utf-8') if crash.exists() else 'no crash.txt')
    print('process:', RUNNING and RUNNING[0].poll())
    raise SystemExit(f'FAILED: {what}; windows: {list(windows())}')


def shoot(name):
    image = ImageGrab.grab()
    image.save(SHOTS / f'{name}.png')
    small = io.BytesIO()  # also in the log, for whoever cannot download files from GitHub
    image.convert('RGB').save(small, 'JPEG', quality=60)
    text = base64.b64encode(small.getvalue()).decode()
    for i in range(0, len(text), 4000):  # long lines are cut
        print(f"IMAGE {name} {text[i:i + 4000]}", flush=True)


def press(handle, *keys):
    user32.SetForegroundWindow(handle)
    time.sleep(0.5)
    for key in keys:
        user32.keybd_event(key, 0, 0, 0)
        user32.keybd_event(key, 0, 2, 0)
        time.sleep(0.3)


def click(x, y):
    user32.SetCursorPos(x, y)
    time.sleep(0.3)
    user32.mouse_event(2, 0, 0, 0, 0)
    user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.5)


def shortcut(key):
    for code in (0x11, 0x12, key):
        user32.keybd_event(code, 0, 0, 0)
    for code in (key, 0x12, 0x11):
        user32.keybd_event(code, 0, 2, 0)
    time.sleep(0.5)


def drag(x, y, dx, dy):
    user32.SetCursorPos(x, y)
    time.sleep(0.3)
    user32.mouse_event(2, 0, 0, 0, 0)
    for step in range(1, 11):
        user32.SetCursorPos(x + dx * step // 10, y + dy * step // 10)
        time.sleep(0.05)
    user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.5)


def corner(handle):
    r = w.RECT()
    user32.GetWindowRect(w.HWND(handle), ctypes.byref(r))
    return r.left, r.top


def titled(text):
    return lambda: next((h for t, h in windows().items() if t.startswith(text)), None)


def version(folder):
    return json.loads((folder / 'latest.json').read_text('utf-8'))['version']


def app_window(folder):
    return titled(f'M&M Companion {version(folder)}')


def close(handle):
    user32.PostMessageW(handle, 0x0010, 0, 0)
    wait('the app closes', lambda: not titled('M&M Companion')())


def main(first, following):
    old = Path.home() / 'Downloads' / 'MnM_Companion_v0.9.0-beta4_Windows' / 'data'
    (old / 'sessions').mkdir(parents=True)
    (old / 'config.json').write_text(json.dumps({'player_name': 'Pedra', 'players': ['Grolm'], 'pets': {}, 'aliases': {}}))
    (old / 'ui.json').write_text(json.dumps({'tesseract': r'C:\Program Files\Tesseract-OCR\tesseract.exe', 'dps_window': 30}))
    sqlite3.connect(old / 'sessions' / 'session_20261227_120000.sqlite3').close()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from engine import Event, PartyConfig, PartyStats
    stats = PartyStats(PartyConfig('Pedra', ['Grolm'], {}, {}), old / 'current_session.sqlite3')
    stats.add(Event(time.time() - 600, 'Grolm', 'damage', 1234, 'Slash', 'a bat', raw='x'))
    stats.close()

    subprocess.run([first / NAME, '/S'], check=True, timeout=180)
    assert EXE.exists() and (Path.home() / 'Desktop' / 'MnM Companion.lnk').exists()
    print('ok   installed', flush=True)

    # The app's own fonts load without being installed in Windows.
    check = SHOTS / 'fonts.py'
    check.write_text('''import sys
from pathlib import Path
import tkinter as tk
from tkinter import font
from ui import theme
root = tk.Tk()
theme.setup(root)
Path(sys.argv[1]).write_text(", ".join(font.Font(font=f).actual("family") for f in (theme.font(14), theme.title_font(20))))
''')
    subprocess.run([EXE, check, SHOTS / 'fonts.txt'], timeout=60, cwd=APP)
    text = (SHOTS / 'fonts.txt').read_text() if (SHOTS / 'fonts.txt').exists() else 'nothing'
    assert text == 'Companion Pixel, Companion Blackletter', text
    print('ok   the fonts', flush=True)

    # The Tesseract that comes with it reads, both ways the app can use it.
    check = SHOTS / 'read.py'
    check.write_text('''import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import ocr_engine, places
image = Image.new("L", (900, 60), 255)
ImageDraw.Draw(image).text((10, 10), "Grolm slashes a bat for 157 points of damage.", 0, ImageFont.truetype("arial.ttf", 32))
found = []
for failures in (0, 9):
    engine = ocr_engine.Engine(places.tesseract_path(None), 20)
    engine.failures = failures
    found.append(engine.read(image)[0][1] + f" [{engine.failures}]")
    engine.close()
Path(sys.argv[1]).write_text("\\n".join(found))
''')
    subprocess.run([EXE, check, SHOTS / 'read.txt'], timeout=90, cwd=APP)
    text = (SHOTS / 'read.txt').read_text() if (SHOTS / 'read.txt').exists() else 'nothing'
    assert text.splitlines() == ['Grolm slashes a bat for 157 points of damage. [0]', 'Grolm slashes a bat for 157 points of damage. [9]'], text
    print('ok   the included Tesseract, loaded and as a program', flush=True)

    # So does the reader of the game's letters.
    check = SHOTS / 'letters.py'
    check.write_text('''import sys
from pathlib import Path
from PIL import Image
from letters import Letters
from ocr_source import RowMemory
memory = RowMemory(letters=Letters())
lines = memory.read(Image.open(sys.argv[2]), lambda image: [])
memory.letters.close()
Path(sys.argv[1]).write_text("\\n".join(lines))
''')
    image = Path(__file__).resolve().parents[1] / 'tests/fixtures/game_letters.png'
    subprocess.run([EXE, check, SHOTS / 'letters.txt', image], timeout=60, cwd=APP)
    text = (SHOTS / 'letters.txt').read_text() if (SHOTS / 'letters.txt').exists() else 'nothing'
    assert text.splitlines()[0] == "Grolm's Holy Strike hits a tundra wolf for 157 points of Holy Damage.", text
    print('ok   the letters of the game', flush=True)

    RUNNING.append(subprocess.Popen([EXE]))
    handle = wait('asks about the history', titled('M&M Companion'))
    time.sleep(4)
    shoot('1-history')
    press(handle, 0x09, 0x20)  # Tab, Space: the first folder found
    handle = wait('opens', app_window(first))
    time.sleep(3)
    shoot('2-open')
    ui = json.loads((DATA / 'ui.json').read_text('utf-8'))
    assert (DATA / 'sessions' / 'session_20261227_120000.sqlite3').exists() and ui['dps_window'] == 30
    print('ok   history copied', flush=True)

    # As the button does it: the installer starts while the app is closing.
    update = LOCAL / 'MnM Companion' / 'updates'
    update.mkdir(exist_ok=True)
    (update / 'pendente.txt').write_text(version(following))
    installing = subprocess.Popen([following / NAME, '/UPDATE'])
    time.sleep(6)
    shoot('3-updating')
    assert app_window(first)(), 'an open app must not be replaced'
    close(handle)
    handle = wait('the new version opens by itself', app_window(following), 60)
    installing.wait(30)
    time.sleep(3)
    shoot('4-updated')
    assert not (update / 'pendente.txt').exists()
    assert not [p.name for p in APP.parent.iterdir() if p.name.startswith('MnM Companion.')]
    shortcut(0x4F)  # Ctrl+Alt+O shows the overlay
    time.sleep(2)
    shoot('5-overlay')
    close(handle)
    config = json.loads((DATA / 'config.json').read_text('utf-8'))
    with sqlite3.connect(DATA / 'current_session.sqlite3') as db:
        assert db.execute('SELECT sum(amount) FROM events').fetchone()[0] == 1234 and config['player_name'] == 'Pedra'
    db.close()
    print('ok   data intact after the update', flush=True)
    log = (DATA / 'logs' / 'app.log')
    print(log.read_text('utf-8') if log.exists() else 'no error log')

    subprocess.run([APP / 'Uninstall.exe', '/S'], check=True)
    wait('uninstalled', lambda: not APP.exists())
    assert (DATA / 'config.json').exists()
    print('ok   the data stays', flush=True)


GAME = '''import sys, tkinter as tk
root = tk.Tk()
root.title('Pretend game')
root.attributes('-fullscreen', True)
root.configure(bg='#506040')
root.bind('<ButtonRelease-1>', lambda e: open(sys.argv[1], 'a').write(f'{e.x_root},{e.y_root}\\n'))
root.mainloop()
'''


def from_beta5(beta5, following):
    """What the user has: 0.9.0-beta5, in Portuguese, with its settings. Then the overlay, over a pretend game."""
    shutil.rmtree(DATA.parent, ignore_errors=True)
    DATA.mkdir(parents=True)
    (DATA / 'config.json').write_text(json.dumps({'player_name': 'Pedra', 'players': ['Grolm'], 'pets': {}, 'aliases': {}}))
    (DATA / 'ui.json').write_text(json.dumps({
        'mode': 'Dano total', 'overlay_size': 'Grande', 'panels': {'party': [400, 60], 'me': [5, 5]}, 'show_me': True,
        'overlay_locked': True, 'check_updates': False}))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from engine import Event, PartyConfig, PartyStats
    subprocess.run([next(beta5.glob('*.exe')), '/S'], check=True, timeout=180)
    RUNNING.append(subprocess.Popen([EXE]))
    handle = wait('beta5 opens', titled('M&M Companion 0.9.0-beta5'))
    time.sleep(3)
    update = DATA.parent / 'updates'
    update.mkdir(exist_ok=True)
    (update / 'pendente.txt').write_text(version(following))
    installer = update / 'MnM_Companion_Instalador.exe'  # the name beta5 downloads it under
    shutil.copy2(following / NAME, installer)
    subprocess.Popen([installer, '/UPDATE'])
    time.sleep(4)
    close(handle)
    handle = wait('the new version opens after beta5', app_window(following), 60)
    time.sleep(2)
    shoot('b1-after-beta5')
    close(handle)
    assert not (APP / 'app' / 'arranque.py').exists() and not (update / 'pendente.txt').exists()

    def saved():
        return json.loads((DATA / 'ui.json').read_text('utf-8'))
    ui = saved()
    assert (ui['mode'], ui['overlay_size'], ui['overlay_at']) == ('Total damage', 'Large', [400, 60]), ui
    print('ok   the settings of beta5 are kept', flush=True)

    stats = PartyStats(PartyConfig('Pedra', ['Grolm'], {}, {}), DATA / 'current_session.sqlite3')
    now = time.time()
    stats.add_many([Event(now, name, 'damage', amount, 'Slash', 'a bat', raw=f'{name}{amount}')
                    for name, amount in (('Pedra', 1234), ('Pedra', 432), ('Grolm', 900))])
    stats.close()
    RUNNING.append(subprocess.Popen([EXE]))
    handle = wait('opens again', app_window(following))
    clicks, script = SHOTS / 'clicks.txt', SHOTS / 'game.py'
    script.write_text(GAME)
    clicks.write_text('')
    game = subprocess.Popen([sys.executable, script, clicks])
    try:
        window = wait('the pretend game opens', titled('Pretend game'))
        time.sleep(1)
        click(100, 700)
        shortcut(0x4F)
        time.sleep(1.5)
        shoot('b2-normal')
        user32.GetForegroundWindow.restype = w.HWND

        def game_in_front():
            assert user32.GetForegroundWindow() == window, 'the overlay took the keyboard from the game'
        game_in_front()
        # Medium sizes times 1.25: five buttons of 32, from the right end of a bar of 438.
        plus, stop, middle = 400 + 438 - 15 - 32 * 4 + 16 - 4 * 3 - 6, 400 + 438 - 15 - 32 - 4 - 16, 60 + 10 + 16
        click(plus, middle)
        shoot('b3-expanded')
        assert saved()['overlay_level'] == 'expanded', saved()
        game_in_front()
        before = len(clicks.read_text().splitlines())
        click(500, 200)
        assert len(clicks.read_text().splitlines()) == before + 1, 'the body does not let clicks through'
        print('ok   the bar takes clicks and the body lets them through', flush=True)
        drag(500, middle, -150, 40)
        assert saved()['overlay_at'] == [250, 100], saved()['overlay_at']
        game_in_front()
        click(stop - 150, middle + 40)
        shoot('b4-confirm')
        assert not list((DATA / 'sessions').glob('*.sqlite3'))
        click(stop - 150, middle + 40)
        time.sleep(1)
        shoot('b5-ended')
        assert len(list((DATA / 'sessions').glob('*.sqlite3'))) == 1
        game_in_front()
        print('ok   dragged, and the session ended and saved from the bar', flush=True)
    except AssertionError:
        shoot('failure')
        raise
    finally:
        game.kill()
    close(handle)
    subprocess.run([APP / 'Uninstall.exe', '/S'], check=True)
    wait('uninstalled', lambda: not APP.exists())
    log = DATA / 'logs' / 'app.log'
    print(log.read_text('utf-8') if log.exists() else 'no error log')


def published(older, latest):
    """The real thing: an older app finds the version on GitHub and the button installs it."""
    DATA.mkdir(parents=True)
    (DATA / 'config.json').write_text(json.dumps({'player_name': 'Pedra', 'players': [], 'pets': {}, 'aliases': {}}))
    subprocess.run([older / NAME, '/S'], check=True, timeout=180)
    RUNNING.append(subprocess.Popen([EXE]))
    handle = wait('the old version opens', app_window(older))
    time.sleep(8)
    shoot('6-button')
    # The update button is just above the golden one.
    image, (left, top) = ImageGrab.grab().convert('RGB'), corner(handle)
    golden = [y for y in range(top + 100, image.height) if image.getpixel((left + 40, y)) == (0xF0, 0xC7, 0x5E)]
    user32.SetForegroundWindow(handle)
    click(left + 90, golden[0] - 25)
    question = wait('asks before installing', titled('Update'))
    shoot('7-question')
    press(question, 0x0D)
    handle = wait('the published version opens by itself', app_window(latest), 120)
    time.sleep(3)
    shoot('8-published')
    assert json.loads((DATA / 'config.json').read_text('utf-8'))['player_name'] == 'Pedra'
    close(handle)


if __name__ == '__main__':
    SHOTS = Path(sys.argv[3]).resolve()
    SHOTS.mkdir(parents=True, exist_ok=True)
    {'published': published, 'beta5': from_beta5}.get(''.join(sys.argv[4:]), main)(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
