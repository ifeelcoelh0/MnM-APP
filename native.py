"""Windows-only services: screen scale, click-through, shortcuts, fonts and sound.

Each one does nothing on other systems, and a failure never stops the app.
"""
from __future__ import annotations
import ctypes
import logging
import os
from pathlib import PureWindowsPath
import queue
import sys
import threading

from preferences import parse_shortcut

WINDOWS = os.name == 'nt'
OWN_PROGRAM = PureWindowsPath(sys.executable).name.lower()  # 'mnm companion.exe' once installed
log = logging.getLogger('mnm')
GWL_EXSTYLE, GA_ROOT = -20, 2
EX_TRANSPARENT, EX_TOOLWINDOW, EX_LAYERED, EX_NOACTIVATE = 0x20, 0x80, 0x80000, 0x08000000
BELOW_NORMAL = 0x4000
WM_QUIT, WM_HOTKEY, MOD_NOREPEAT = 0x0012, 0x0312, 0x4000
_fonts = set()  # already loaded
TONES = {'ending': ((880, 110), (880, 110)), 'broken': ((988, 120), (740, 200)), 'resist': ((440, 160),)}


def use_real_pixels():
    """Before the first window: the screen capture and the interface must agree
    on coordinates when Windows scales the display to 125% or 150%."""
    if not WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError) as exc:
            log.warning('Screen scale not set: %s', exc)


def add_fonts(folder):
    """The app's own fonts, only for this program: nothing is installed in Windows."""
    if not WINDOWS:
        return
    try:
        add = ctypes.windll.gdi32.AddFontResourceExW
        add.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p]
        for file in sorted(folder.glob('*.ttf')):
            if file not in _fonts and add(str(file), 0x10, None):  # 0x10: private
                _fonts.add(file)
            elif file not in _fonts:
                log.warning('Font not loaded: %s', file.name)
    except (AttributeError, OSError) as exc:
        log.warning('Fonts not loaded: %s', exc)


def let_the_game_go_first():
    """Below-normal priority, also for tesseract.exe: when the processor is
    full, the game is served before the reading."""
    if not WINDOWS:
        return
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        if not kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), BELOW_NORMAL):
            log.warning('Priority not set')
    except (AttributeError, OSError) as exc:
        log.warning('Priority not set: %s', exc)


def _user32():
    user32 = ctypes.windll.user32
    from ctypes import wintypes as w
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = [w.HWND, w.UINT], w.HWND
    user32.GetWindowLongPtrW.argtypes, user32.GetWindowLongPtrW.restype = [w.HWND, ctypes.c_int], ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [w.POINT], w.HWND
    user32.GetForegroundWindow.restype = w.HWND
    user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    return user32


def set_click_through(window, on: bool):
    """Clicks reach the game and the panel never takes the keyboard from it.

    Tk rewrites these flags when the opacity changes, so this is called often;
    it only writes when something is different. The flags belong to the outer
    window: on the inner one, where Tk draws, they leave a black rectangle.
    """
    if not WINDOWS:
        return
    try:
        handle = int(window.wm_frame(), 16)
        if handle in (0, window.winfo_id()):
            return  # Tk has not created the outer window yet; the next call does it
        user32 = _user32()
        before = user32.GetWindowLongPtrW(handle, GWL_EXSTYLE)
        after = before | EX_TOOLWINDOW | EX_LAYERED | EX_NOACTIVATE
        after = after | EX_TRANSPARENT if on else after & ~EX_TRANSPARENT
        if after != before:
            user32.SetWindowLongPtrW(handle, GWL_EXSTYLE, after)
    except (AttributeError, OSError) as exc:
        log.warning('Overlay without click-through: %s', exc)


def monitor_at(x: int, y: int) -> tuple[int, int, int, int] | None:
    """(left, top, right, bottom) of the monitor nearest to this point, or None when unknown."""
    if not WINDOWS:
        return None
    try:
        from ctypes import wintypes as w

        class Info(ctypes.Structure):
            _fields_ = [('size', w.DWORD), ('monitor', w.RECT), ('work', w.RECT), ('flags', w.DWORD)]
        user32 = ctypes.windll.user32
        user32.MonitorFromPoint.argtypes, user32.MonitorFromPoint.restype = [w.POINT, w.DWORD], w.HANDLE
        user32.GetMonitorInfoW.argtypes = [w.HANDLE, ctypes.POINTER(Info)]
        info = Info(size=ctypes.sizeof(Info))
        if not user32.GetMonitorInfoW(user32.MonitorFromPoint(w.POINT(int(x), int(y)), 2), ctypes.byref(info)):
            return None
        r = info.monitor  # the whole of it: a game may cover the taskbar
        return r.left, r.top, r.right, r.bottom
    except (AttributeError, OSError):
        return None


def _program(handle) -> str:
    from ctypes import wintypes as w
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.argtypes, kernel32.OpenProcess.restype = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE
    kernel32.CloseHandle.argtypes = [w.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    pid = w.DWORD()
    _user32().GetWindowThreadProcessId(handle, ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)  # limited query: enough for the name
    if not process:
        return ''
    try:
        size = w.DWORD(1024)
        text = ctypes.create_unicode_buffer(size.value)
        found = kernel32.QueryFullProcessImageNameW(process, 0, text, ctypes.byref(size))
        return PureWindowsPath(text.value).name.casefold() if found else ''
    finally:
        kernel32.CloseHandle(process)


def program_at(x: int, y: int) -> str:
    """Program shown at this point, to learn which one is the game."""
    if not WINDOWS:
        return ''
    try:
        from ctypes import wintypes as w
        user32 = _user32()
        handle = user32.WindowFromPoint(w.POINT(int(x), int(y)))
        name = _program(user32.GetAncestor(handle, GA_ROOT)) if handle else ''
        return '' if name in ('python.exe', 'pythonw.exe', 'explorer.exe') else name
    except (AttributeError, OSError):
        return ''


def program_in_front() -> str:
    if not WINDOWS:
        return ''
    try:
        handle = _user32().GetForegroundWindow()
        return _program(handle) if handle else ''
    except (AttributeError, OSError):
        return ''


class Shortcuts:
    """Global shortcuts, which also work while the game has the keyboard."""
    def __init__(self, pressed: queue.Queue):
        self.pressed = pressed
        self.refused: list[str] = []
        self._thread, self._thread_id = None, None

    def start(self, shortcuts: dict[str, str]):
        self.stop()
        self.refused = []
        if not WINDOWS:
            return
        ready = threading.Event()
        self._thread = threading.Thread(target=self._listen, args=(dict(shortcuts), ready), daemon=True)
        self._thread.start()
        ready.wait(2)

    def _listen(self, shortcuts, ready):
        try:
            from ctypes import wintypes as w
            user32, message = ctypes.windll.user32, w.MSG()
            self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
            user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # creates the message queue
            actions = {}
            for number, (action, text) in enumerate(shortcuts.items(), 1):
                modifiers, key = parse_shortcut(text)
                if user32.RegisterHotKey(None, number, modifiers | MOD_NOREPEAT, key):
                    actions[number] = action
                else:
                    self.refused.append(text)
            ready.set()
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == WM_HOTKEY and message.wParam in actions:
                    self.pressed.put(actions[message.wParam])
            for number in actions:
                user32.UnregisterHotKey(None, number)
        except Exception as exc:
            log.warning('Shortcuts unavailable: %s', exc)
        finally:
            ready.set()

    def stop(self):
        if self._thread and self._thread.is_alive() and self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(2)
        self._thread = self._thread_id = None


class Beeper:
    """Short tones from one background thread: a sound never delays the reading."""
    def __init__(self):
        self._queue = queue.Queue(maxsize=2)
        self._thread = None

    def __call__(self, kind: str):
        if not WINDOWS:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._play, daemon=True)
            self._thread.start()
        try:
            self._queue.put_nowait(kind)
        except queue.Full:
            pass  # several warnings at once: two are enough to be heard

    def _play(self):
        import winsound
        while True:
            for tone, length in TONES[self._queue.get()]:
                try:
                    winsound.Beep(tone, length)
                except RuntimeError:
                    pass  # no sound device
