"""The update button: looks for a version, downloads it and hands over."""
from __future__ import annotations
import logging
import queue
import threading
import tkinter as tk
from tkinter import messagebox

import places
import updates
from .definitions import APP_NAME, APP_VERSION
from .widgets import button, label, set_text, title
from . import theme as t

log = logging.getLogger('mnm')


class Updater:
    """State of the update. Work runs in a thread; `poll` applies its answers."""
    def __init__(self, app):
        self.app = app
        self.folder = places.UPDATES
        self.url = updates.source_url()
        self.usable = places.INSTALLED and bool(self.url)
        self.release: updates.Release | None = None
        self.installer = None  # set only when the app must close and hand over
        self.busy = False
        self.text = ('' if self.usable else
                     'Updates are not available.' if places.INSTALLED else
                     'Updates need the installed app.')
        self.outcome = ''  # of an update made just before opening
        self.answers: queue.Queue = queue.Queue()
        if self.folder:
            outcome = updates.result(self.folder, APP_VERSION)
            if outcome == 'done':
                self.outcome = f'Updated to version {APP_VERSION}.'
            elif outcome:
                self.outcome = 'The update was not completed. You still have the previous version, with all your data.'
            if self.outcome:
                app.status.set(self.outcome)
        if self.usable and app.prefs['check_updates']:
            self.look(quiet=True)

    def _run(self, work, *kind):
        self.busy = True
        def job():
            try:
                self.answers.put((*kind, work(), ''))
            except updates.UpdateError as exc:
                self.answers.put((*kind, None, str(exc)))
            except Exception:
                log.exception('Update')
                self.answers.put((*kind, None, 'The update failed. Nothing was installed.'))
        threading.Thread(target=job, daemon=True).start()

    def look(self, quiet=False):
        if self.usable and not self.busy:
            self.text = 'Checking for updates...'
            self._run(lambda: updates.check(APP_VERSION, self.url), 'checked', quiet)

    def press(self, ask=True):
        """The one button: look for a version, or install the one found.
        The start screen does not ask, because it already says what happens."""
        if self.busy or not self.usable:
            return
        if self.release is None:
            self.look()
            return
        release = self.release
        notes = f'\n\n{release.notes}' if release.notes else ''
        reading = '\n\nTracking stops.' if self.app.capturing else ''
        if ask and not messagebox.askyesno('Update', f'Install version {release.version}? The app closes, updates and opens again. '
                                   f'Your history and settings stay.{reading}{notes}'):
            return
        self.text = 'Downloading...'
        self._run(lambda: updates.download(release, self.folder, lambda part: self.answers.put(('progress', part))),
                  'downloaded')

    def poll(self):
        while True:
            try:
                kind, *rest = self.answers.get_nowait()
            except queue.Empty:
                return
            if kind == 'progress':
                self.text = f'Downloading... {rest[0]:.0%}'
            else:
                self.busy = False
                getattr(self, '_' + kind)(*rest)
            if self.app._closing:
                return
            self.app.main_ui.show_update(self)

    def _checked(self, quiet, release, error):
        self.release = release
        if error:
            self.text = error
        elif release:
            self.text = self.available
        else:
            self.text = 'You have the latest version.'
        if not quiet:
            self.app.status.set(self.text)

    def _downloaded(self, installer, error):
        if error:
            self.text = error
            self.app.status.set(error)
            return
        self.text = f'Version {self.release.version} is ready to install.'
        self.installer = installer
        self.app.close()
        if not self.app._closing:  # something could not be saved, and the user stayed
            self.installer = None

    def hand_over(self):
        """After everything is saved and closed."""
        if self.installer:
            updates.expect(self.folder, self.release.version)
            updates.start_installer(self.installer)

    @property
    def available(self) -> str:
        return f'Version {self.release.version} is available.' if self.release else ''

    @property
    def action(self) -> str:
        return 'Update' if self.release else 'Check now'


def ask_for_old_data(root: tk.Tk, search, inspect, bring) -> bool:
    """First run after installing. False when the user closed without choosing."""
    from tkinter import filedialog
    t.setup(root)
    root.title(APP_NAME)
    body = tk.Frame(root, bg=t.BG, padx=t.px(28), pady=t.px(24))
    body.pack(fill='both', expand=True)
    title(body, 'Bring the history of the previous version?', 20).pack(anchor='w')
    note = label(body, 'The sessions, the party and the settings are copied to the installed app. '
                       'The old folder is not changed.', 14, color=t.SOFT)
    note.configure(wraplength=t.px(560), justify='left')
    note.pack(anchor='w', pady=(t.px(6), t.px(16)))
    message = label(body, 'Looking in your folders...', 14, color=t.MUTED)
    message.configure(wraplength=t.px(560), justify='left')
    message.pack(anchor='w')
    choices = tk.Frame(body, bg=t.BG)
    choices.pack(fill='x', pady=t.px(8))
    done = tk.BooleanVar(root, False)
    finished = tk.StringVar(root, '')

    def take(found):
        set_text(message, 'Copying...')
        root.update_idletasks()
        try:
            bring(found.folder)
        except OSError as exc:
            set_text(message, str(exc), fg=t.WARN)
            return
        done.set(True)
        finished.set('ok')

    def browse():
        folder = filedialog.askdirectory(title='Folder of the old version')
        if not folder:
            return
        found = inspect(folder)
        if found:
            take(found)
        else:
            set_text(message, 'That folder has no data of the app. Choose the folder that has start_windows.bat.', fg=t.WARN)

    def fresh():
        done.set(True)
        finished.set('ok')

    row = tk.Frame(body, bg=t.BG)
    row.pack(fill='x', pady=(t.px(12), 0))
    button(row, 'Choose another folder...', browse).pack(side='left')
    button(row, 'Start from scratch', fresh).pack(side='left', padx=t.px(8))
    root.protocol('WM_DELETE_WINDOW', lambda: finished.set('closed'))

    answers: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: answers.put(_quietly(search)), daemon=True).start()

    def show():
        try:
            found = answers.get_nowait()
        except queue.Empty:
            show.job = root.after(100, show)
            return
        show.job = None
        set_text(message, 'This data was found:' if found else 'No data was found in the usual folders.')
        for i, old in enumerate(found[:5]):
            button(choices, 'Bring  ' + old.text, lambda o=old: take(o), primary=i == 0).pack(fill='x', pady=t.px(3))
    show.job = None
    show()
    root.wait_variable(finished)
    if show.job:
        root.after_cancel(show.job)
    body.destroy()
    return done.get()


def _quietly(search):
    try:
        return search()
    except OSError:
        log.exception('Looking for old data')
        return []
