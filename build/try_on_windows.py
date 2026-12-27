"""Tries the installer on a clean Windows, as a user would. Used by GitHub Actions.

    python build/try_on_windows.py FOLDER_WITH_INSTALLER FOLDER_WITH_NEXT_VERSION SCREENSHOTS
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
import sqlite3
import subprocess
import sys
import time

from PIL import ImageGrab

LOCAL = Path(os.environ['LOCALAPPDATA'])
APP = LOCAL / 'Programs' / 'MnM Companion'
EXE = APP / 'MnM Companion.exe'
DATA = LOCAL / 'MnM Companion' / 'data'
NAME = 'MnM_Companion_Instalador.exe'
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
    shoot('falha')
    crash = DATA.parent / 'falha.txt'
    print(crash.read_text('utf-8') if crash.exists() else 'sem falha.txt')
    print('processo:', RUNNING and RUNNING[0].poll())
    raise SystemExit(f'FALHOU: {what}; janelas: {list(windows())}')


def shoot(name):
    image = ImageGrab.grab()
    image.save(SHOTS / f'{name}.png')
    small = io.BytesIO()  # also in the log, for whoever cannot download files from GitHub
    image.convert('RGB').save(small, 'JPEG', quality=60)
    text = base64.b64encode(small.getvalue()).decode()
    for i in range(0, len(text), 4000):  # long lines are cut
        print(f"IMAGEM {name} {text[i:i + 4000]}", flush=True)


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
    wait('a app fecha', lambda: not titled('M&M Companion')())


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
    print('ok   instalada', flush=True)

    # The Tesseract that comes with it reads, both ways the app can use it.
    check = SHOTS / 'ler.py'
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
    subprocess.run([EXE, check, SHOTS / 'lido.txt'], timeout=90, cwd=APP)
    text = (SHOTS / 'lido.txt').read_text() if (SHOTS / 'lido.txt').exists() else 'nada'
    assert text.splitlines() == ['Grolm slashes a bat for 157 points of damage. [0]', 'Grolm slashes a bat for 157 points of damage. [9]'], text
    print('ok   Tesseract incluído, carregado e como programa', flush=True)

    RUNNING.append(subprocess.Popen([EXE]))
    handle = wait('pergunta pelo histórico', titled('M&M Companion'))
    time.sleep(4)
    shoot('1-historico')
    press(handle, 0x09, 0x20)  # Tab, Space: the first folder found
    handle = wait('abre', app_window(first))
    time.sleep(3)
    shoot('2-aberta')
    ui = json.loads((DATA / 'ui.json').read_text('utf-8'))
    assert (DATA / 'sessions' / 'session_20261227_120000.sqlite3').exists() and ui['dps_window'] == 30
    print('ok   histórico copiado', flush=True)

    # As the button does it: the installer starts while the app is closing.
    update = LOCAL / 'MnM Companion' / 'updates'
    update.mkdir(exist_ok=True)
    (update / 'pendente.txt').write_text(version(following))
    installing = subprocess.Popen([following / NAME, '/UPDATE'])
    time.sleep(6)
    shoot('3-a-atualizar')
    assert app_window(first)(), 'a app aberta não pode ser substituída'
    close(handle)
    handle = wait('a versão nova abre sozinha', app_window(following), 60)
    installing.wait(30)
    time.sleep(3)
    shoot('4-atualizada')
    assert not (update / 'pendente.txt').exists()
    assert not [p.name for p in APP.parent.iterdir() if p.name.startswith('MnM Companion.')]
    left, top = corner(handle)
    click(left + 772, top + 75)  # Mostrar overlay
    time.sleep(2)
    shoot('5-overlay')
    close(handle)
    config = json.loads((DATA / 'config.json').read_text('utf-8'))
    with sqlite3.connect(DATA / 'current_session.sqlite3') as db:
        assert db.execute('SELECT sum(amount) FROM events').fetchone()[0] == 1234 and config['player_name'] == 'Pedra'
    db.close()
    print('ok   dados intactos depois de atualizar', flush=True)
    log = (DATA / 'logs' / 'app.log')
    print(log.read_text('utf-8') if log.exists() else 'sem registo de erros')

    subprocess.run([APP / 'Desinstalar.exe', '/S'], check=True)
    wait('desinstalada', lambda: not APP.exists())
    assert (DATA / 'config.json').exists()
    print('ok   os dados ficam', flush=True)


def published(older, latest):
    """The real thing: an older app finds the version on GitHub and the button installs it."""
    DATA.mkdir(parents=True)
    (DATA / 'config.json').write_text(json.dumps({'player_name': 'Pedra', 'players': [], 'pets': {}, 'aliases': {}}))
    subprocess.run([older / NAME, '/S'], check=True, timeout=180)
    RUNNING.append(subprocess.Popen([EXE]))
    handle = wait('abre a versão antiga', app_window(older))
    time.sleep(8)
    shoot('6-botao')
    # The update button is just above the blue one.
    image, (left, top) = ImageGrab.grab().convert('RGB'), corner(handle)
    blue = [y for y in range(top + 100, image.height) if image.getpixel((left + 40, y)) == (0x8C, 0xC2, 0xEE)]
    user32.SetForegroundWindow(handle)
    click(left + 90, blue[0] - 25)
    question = wait('pergunta antes de instalar', titled('Atualizar'))
    shoot('7-pergunta')
    press(question, 0x0D)
    handle = wait('a versão publicada abre sozinha', app_window(latest), 120)
    time.sleep(3)
    shoot('8-publicada')
    assert json.loads((DATA / 'config.json').read_text('utf-8'))['player_name'] == 'Pedra'
    close(handle)


if __name__ == '__main__':
    SHOTS = Path(sys.argv[3]).resolve()
    SHOTS.mkdir(parents=True, exist_ok=True)
    (published if sys.argv[4:] else main)(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
