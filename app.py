"""M&M Companion: control centre over the combat engine.

Python 3.11+ on Windows. Run `py app.py` after installing requirements.

`App` joins the parts and runs the session: Capture (images to text, in threads),
Tracker (text to results), Group (who is in the party) and the screens in `ui`.
"""
from __future__ import annotations
from collections import Counter
import csv
from datetime import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import queue
import sqlite3
import time
import tkinter as tk
from tkinter import filedialog, messagebox

from alerts import Alerts
from capture import Capture, look_at
from catalog import Catalog, read_import
from combat_context import AbilityBook
from durations import DurationBook
from engine import NewerDatabase, PartyConfig
import export
from game_frames import spelled
from group import Group
from health import Health
import native
import old_data
from party_finder import PartyFinder
import places
import preferences
from recorder import Recorder
from roster import PlayerRoster
from safe_store import InstanceLock, read_json, write_json
from session_history import read_archive
from session_lifecycle import SessionClock, archive_and_rotate, finish_interrupted_rotation, open_session
from tracker import Tracker
from windows import COMBINED, MEMBERS, PARTY, PERSONAL, TARGET, TITLES
from ui import view as views
from ui.area_picker import pick_area
from ui.definitions import APP_NAME, APP_VERSION, fmt_number
from ui.main_window import MainWindow
from ui.overlay import LEVELS, Overlay
from ui.updating import Updater, ask_for_old_data

DATA = places.DATA
CONFIG_FILE = DATA / 'config.json'
DB_FILE = DATA / 'current_session.sqlite3'
UI_FILE = DATA / 'ui.json'
ROSTER_FILE = DATA / 'players.json'
ABILITY_FILE = DATA / 'abilities.json'
CATALOG_FILE = DATA / 'habilidades_importadas.json'  # name of the Portuguese versions, kept so their imports still open
RECORDINGS = DATA / 'recordings'
CLOCK_FILE = DATA / 'current_session.meta.json'
LOCK_FILE = DATA / 'app.lock'
HOW_TO_DRAG = {
    TARGET: 'Select an enemy first. Then drag a box around the game window with its name and health. Esc cancels.',
    MEMBERS: 'Drag a box around the names and bars of your party, with room for all of them. Esc cancels.'}
STILL_FINISHING = 'Still finishing the last lines. Try again in a moment.'
log = logging.getLogger('mnm')


def setup_logging(folder: Path):
    """Rotating technical log; the app must still start if it cannot be written."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(folder / 'app.log', maxBytes=1_000_000,
                                      backupCount=3, encoding='utf-8', delay=True)
    except OSError:
        return
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    log.addHandler(handler)
    log.setLevel(logging.INFO)

class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.main_ui = self.overlay = None
        self.view = None  # what the screens show; see ui/view.py
        self._closing = False
        self.notices: list[str] = []
        self._size_window()
        saved = read_json(UI_FILE, preferences.valid_preferences, self.notices) or {}
        self.prefs = preferences.load(saved)
        self.status = tk.StringVar()
        self.mode = tk.StringVar(value=saved.get('mode', 'DPS 60s'))
        self.opacity = tk.DoubleVar(value=saved.get('opacity', 0.89))
        self.tesseract = tk.StringVar(value=places.tesseract_path(saved.get('tesseract')))
        self._load_areas(saved)
        self._load_session()
        self.capture, self.capturing = Capture(), False
        self.stopped_by = ''  # the error that ended the reading, until it starts again
        self.pressed: queue.Queue = queue.Queue()
        self.shortcuts = native.Shortcuts(self.pressed)
        self.last_render = self._front_checked = self._last_clock_save = 0.0
        self.status.set('Ready.' if self.region else
                        'The size of the screen changed. Choose the chat windows again.' if self.region_needs_review else
                        'Welcome. Follow the steps to get started.')
        self.updater = Updater(self)
        self.main_ui = MainWindow(self)
        self.mode.trace_add('write', lambda *_: self.mode_changed())
        self.render()
        self.poll_job = root.after(200, self.poll)
        self._preferences_job = self._notice_job = None
        if self.notices:
            for notice in self.notices:
                log.warning(notice)
            self.status.set(self.notices[0])
            self._notice_job = root.after(300, lambda: messagebox.showwarning('Data recovery', '\n\n'.join(self.notices)))
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.start_shortcuts()

    def _size_window(self):
        root = self.root
        root.title(f'{APP_NAME} {APP_VERSION}')
        root.report_callback_exception = self.on_ui_error
        scale = max(1.0, root.winfo_fpixels('1i') / 96)
        width = min(round(1200 * scale), root.winfo_screenwidth() - 40)
        height = min(round(840 * scale), root.winfo_screenheight() - 100)
        root.geometry(f'{width}x{height}')
        root.minsize(min(width, round(1000 * scale)), min(height, round(600 * scale)))

    def _load_areas(self, saved):
        self.region, self.party_region = saved.get('region'), saved.get('party_region')
        # Windows of the game that are not chat; the user may leave them out.
        self.frame_regions = {kind: saved[f'{kind}_region'] for kind in (TARGET, MEMBERS) if saved.get(f'{kind}_region')}
        # After a resolution change the wrong place would be read. The areas stay on disk until a new one
        # is chosen, so that returning to the original resolution brings them back.
        screen = saved.get('screen')
        self.region_needs_review = bool(self.areas() and screen and screen != self.screen_size())
        self.parked_region, self.parked_frames = None, {}
        if self.region_needs_review:
            self.parked_region = self.region, self.party_region, screen
            self.parked_frames, self.frame_regions = self.frame_regions, {}
            self.region = self.party_region = None

    def _load_session(self):
        """What is saved: the group, the abilities and the session that was not ended."""
        notices = self.notices
        config = PartyConfig.load(CONFIG_FILE, notices)
        self.stats = open_session(config, DB_FILE, notices)
        self.stats.window_s = self.prefs['dps_window']
        done = finish_interrupted_rotation(self.stats, DATA)
        if done:
            notices.append(f'The previous session was already saved as {done.name}; a new count begins.')
        self.ask_before_resuming = self.stats.event_count > 0
        self.catalog = Catalog.load(CATALOG_FILE, notices)
        self.abilities = AbilityBook(ABILITY_FILE, notices, self.catalog, lambda name: self.stats.config.class_of(name))
        self.durations = DurationBook(DATA / 'durations.json', notices)
        self.finder = PartyFinder(self.catalog)
        self.alerts = Alerts(self.prefs, native.Beeper())
        self.health = Health()
        self.tracker = Tracker(self.stats, self.catalog, self.abilities, self.durations, self.finder, self.alerts,
                               self.health, self.prefs['fight_idle'], self.say)
        self.personal, self.timers, self.targets = self.tracker.personal, self.tracker.timers, self.tracker.targets
        self.roster = PlayerRoster(ROSTER_FILE, notices)
        self.group = Group(self.tracker, self.finder, self.roster, CONFIG_FILE, self)
        self.clock = SessionClock.load(CLOCK_FILE, notices)
        # Older sessions may not have a clock sidecar. On recovery we must not
        # count the hours during which the app was shut down as measured time.
        # The last event is always inside measured time, even if the clock is lost.
        if self.stats.event_count and self.clock.paused_at is None:
            self.clock.pause(max(self.clock.last_saved_at or 0, self.stats.last_timestamp))

    @property
    def config(self) -> PartyConfig:
        return self.group.config

    @property
    def my_class(self) -> str:
        return self.config.class_of(self.config.player_name)

    @property
    def sessions_folder(self) -> Path:
        return DATA / 'sessions'

    # What the other parts tell the user
    def say(self, text: str):
        self.status.set(text)

    def warn(self, title: str, text: str):
        messagebox.showwarning(title, text)

    def ask(self, title: str, text: str) -> bool:
        return messagebox.askyesno(title, text)

    def suggest(self, found):
        self.main_ui.show_suggestions(found)

    def group_changed(self):
        if self.main_ui:
            self.main_ui.pages['group'].refresh()
            self.main_ui.pages['combat'].refresh()
            self.render()

    def mode_changed(self):
        self.main_ui.pages['combat'].refresh()
        self.render()
        self.save_preferences()

    # Choices made in Settings
    def set_pref(self, key, value):
        self.prefs[key] = value
        if key == 'dps_window':
            self.stats.window_s = value
        elif key == 'fight_idle':
            self.personal.idle_s = value
            self.tracker.rebuild_personal()
        elif key == 'record_images' and self.capturing:
            self.start_recording()
        elif self.overlay and key == 'overlay_size' and not self.overlay.hidden:
            self.overlay.rebuild()
        self.save_preferences_soon()
        self.render()

    def start_shortcuts(self):
        self.shortcuts.start(self.prefs['shortcuts'])
        if self.shortcuts.refused:
            self.status.set('Another program already uses ' + ', '.join(self.shortcuts.refused)
                            + '. Choose other shortcuts in Settings.')

    def set_shortcut(self, action, text):
        if text in (keys for other, keys in self.prefs['shortcuts'].items() if other != action):
            self.status.set(f'{text} is already used by another action.')
            return
        self.prefs['shortcuts'][action] = text
        self.save_preferences()
        self.start_shortcuts()

    def run_shortcuts(self):
        actions = {'size': self.next_overlay_level, 'pause': self.toggle_run, 'new_session': self.new_session}
        try:
            action = self.pressed.get_nowait()
        except queue.Empty:
            return
        actions[action]()

    def pick_tesseract(self):
        path = filedialog.askopenfilename(title='tesseract.exe', filetypes=[('Program', '*.exe'), ('All files', '*.*')])
        if path:
            self.tesseract.set(path)

    def import_abilities(self):
        path = filedialog.askopenfilename(title='Import abilities',
                                          filetypes=[('CSV or JSON', '*.csv *.json'), ('All files', '*.*')])
        if not path:
            return
        try:
            accepted, refused = read_import(Path(path))
            if accepted:
                self.catalog.add(accepted)
                self.tracker.catalog_changed()
        except (OSError, ValueError, csv.Error) as exc:
            messagebox.showerror('Import abilities', f'The import failed. Nothing changed.\n\n{exc}')
            return
        report = f'{len(accepted)} abilities imported, {len(refused)} rows refused.'
        self.status.set(report)
        if refused:
            messagebox.showwarning('Import abilities', report + '\n\n' + '\n'.join(refused[:10]))
        self.render()

    def start_timer_by_hand(self, ability: str, target: str):
        if not ability.strip():
            return
        timer = self.timers.start_by_hand(ability.strip(), target.strip() or 'target', time.time())
        self.status.set(f'Timer started: {timer.ability}.' if timer else
                        'That ability is not in the list, or is not a mez, debuff or buff.')
        self.render()

    def screen_size(self) -> list[int]:
        return [self.root.winfo_screenwidth(), self.root.winfo_screenheight()]

    def save_preferences(self):
        try:
            parked = self.parked_region and not self.areas()
            region, party_region, screen = self.parked_region if parked else (
                self.region, self.party_region, self.screen_size())
            frames = self.parked_frames if parked else self.frame_regions
            write_json(UI_FILE, {**self.prefs, 'region': region, 'party_region': party_region, 'screen': screen,
                                 **{f'{kind}_region': frames.get(kind) for kind in (TARGET, MEMBERS)},
                                 'mode': self.mode.get(), 'tesseract': self.tesseract.get(), 'opacity': self.opacity.get()})
        except (OSError, ValueError, tk.TclError) as exc:
            self.status.set(f'The settings could not be saved: {exc}')

    def save_preferences_soon(self):
        """For sliders: one write after the movement ends, not one per pixel."""
        if self._preferences_job is not None:
            self.root.after_cancel(self._preferences_job)
        self._preferences_job = self.root.after(500, self._save_preferences_now)

    def _save_preferences_now(self):
        self._preferences_job = None
        self.save_preferences()

    # Overlay
    def show_overlay(self):
        if self.overlay is None:
            self.overlay = Overlay(self)
        self.overlay.set_hidden(False)
        self.render()

    def hide_overlay(self):
        if self.overlay:
            self.overlay.set_hidden(True)
        self.render()

    def toggle_overlay(self):
        self.hide_overlay() if self.overlay and not self.overlay.hidden else self.show_overlay()

    def set_overlay_level(self, level: str):
        """Minimized, normal or expanded."""
        self.prefs['overlay_level'] = level
        self.save_preferences()
        self.show_overlay()

    def next_overlay_level(self):
        """Every size in turn; a hidden overlay comes back as it was."""
        if self.overlay is None or self.overlay.hidden:
            self.show_overlay()
        else:
            self.set_overlay_level(LEVELS[(LEVELS.index(self.prefs['overlay_level']) + 1) % len(LEVELS)])

    def set_opacity(self):
        if self.overlay:
            self.overlay.refresh_style()

    # Session
    def session_started(self) -> bool:
        return self.capturing or self.tracker.started

    def get_report(self):
        now = time.time()
        report = self.stats.report(now=now)
        report['duration'] = self.clock.effective_duration(self.stats.first_timestamp, now)
        return report

    def toggle_run(self):
        if self.capturing:
            if self.stop_reading():
                self.clock.pause(time.time())
                self.clock.save(CLOCK_FILE)
                self.abilities.save()
                self.save_record()
                self.status.set('Paused. Your results are saved.')
        elif self.ask_before_resuming and self.stats.event_count:
            first, last = (datetime.fromtimestamp(t) for t in (self.stats.first_timestamp, self.stats.last_timestamp))
            damage = sum(row['damage'] for row in self.get_report()['totals'].values())
            answer = messagebox.askyesnocancel('Continue the last session?',
                f'The last session was not ended. It goes from {first:%d %b %H:%M} to {last:%d %b %H:%M}, with '
                f'{fmt_number(damage)} damage.\n\n'
                'Yes: continue it.\nNo: save it in Sessions and start a new one.')
            if answer is None:
                return
            if answer:
                self.ask_before_resuming = not self.start_live(resume=True)
            else:
                self.new_session()
        else:
            self.start_live(resume=True)
        self.render()

    def new_session(self):
        """Save this session in the history and start another at once."""
        # Check preconditions BEFORE modifying the previous session.
        if not self.region:
            self.ask_for_setup()
            return
        if not self.check_ocr():
            return
        closed, saved = self.close_session('New session')
        if not closed:
            return
        if self.start_live(resume=False):
            self.status.set('New session. The previous one is in Sessions.' if saved else 'New session.')
        else:
            self.status.set('The previous session is in Sessions, but the new one did not start. Press Start tracking.')
        self.render()

    def end_session(self):
        """Stop reading and save this session in the history. The next start begins another."""
        closed, saved = self.close_session('End session')
        if closed:
            self.status.set('Session ended. You can find it in Sessions.' if saved else 'Session ended. There was nothing to save.')
        self.render()

    def close_session(self, title: str) -> tuple[bool, Path | None]:
        """(whether it is closed, its file in the history). On failure the session stays as it was."""
        if not self.stop_reading():
            messagebox.showerror(title, STILL_FINISHING)
            return False, None
        self.clock.pause(time.time())
        if not (self.tracker.save_events() and self.tracker.save_moments()):
            messagebox.showerror(title, 'Some results could not be saved yet. The session is still open; '
                                 f'try again.\n\n{self.health.last_error}')
            return False, None
        try:
            self.tracker.save_rejected()
            self.save_metrics()
            saved = archive_and_rotate(self.stats, self.config, DATA, clock=self.clock)
        except Exception as exc:
            messagebox.showerror(title, f'The session could not be saved in Sessions. Nothing was lost.\n\n{exc}')
            self.status.set('The session could not be ended and is still open.')
            return False, None
        self.ask_before_resuming = False
        self.stopped_by = ''
        self.tracker.clear()
        self.group.new_session()
        self.clock.reset()
        self.clock.save(CLOCK_FILE)
        self.abilities.save()
        return True, saved

    def correct_history(self):
        """Explicit action: apply today's names and pet owners to this session."""
        if not self.tracker.save_events():
            messagebox.showerror('Fix results', f'Some results are not saved yet.\n\n{self.health.last_error}')
            return
        changes = self.stats.pending_corrections()
        if not changes:
            messagebox.showinfo('Fix results', 'Nothing to fix: the results already match your group.')
            return
        moves = Counter((old, new + (f' (pet {pet})' if pet else '')) for _, old, new, pet in changes)
        summary = '\n'.join(f'{old} → {new}: {count} results' for (old, new), count in moves.most_common(8))
        if not messagebox.askyesno('Fix results', 'These results change to match your group:\n\n'
                f'{summary}\n\nA copy of the session is kept first. Continue?'):
            return
        self.stats.archive(DB_FILE.with_name(DB_FILE.stem + '.before-correction.sqlite3'))
        self.stats.correct_history(changes)
        self.tracker.rebuild_personal()
        self.render()
        self.status.set(f'{len(changes)} results fixed in this session.')

    def save_metrics(self):
        self.stats.set_info('metrics', {**self.health.to_dict(self.tracker.reconciler, self.tracker.party_reconciler),
                                        'app_version': APP_VERSION, 'read_by': export.read_by(self.capture.read_by)})

    def save_record(self):
        """Technical record of the session; a failure never stops the counting."""
        try:
            self.tracker.save_moments()
            self.tracker.save_rejected()
            if self.stats.event_count or self.health.ocr_calls:
                self.save_metrics()
        except sqlite3.Error as exc:
            self.health.note_error('Technical record not saved', exc)

    def open_sessions(self):
        self.sessions_folder.mkdir(parents=True, exist_ok=True)
        if os.name == 'nt':
            os.startfile(str(self.sessions_folder))
        else:
            messagebox.showinfo('History', f'Sessions folder: {self.sessions_folder}')

    def export_csv(self, saved: Path | None = None):
        """One session as CSV: the archive `saved`, or the current one."""
        title = 'Export as CSV'
        try:
            if saved:
                stats, events, moments, rejected = read_archive(saved)
            else:
                self.save_record()
                stats, events, moments, rejected = (self.stats, self.stats.events, self.stats.moments(),
                                                    self.stats.rejected())
        except (OSError, ValueError, TypeError, sqlite3.Error) as exc:
            messagebox.showerror(title, f'The session could not be opened.\n\n{exc}')
            return
        if not (events or moments or rejected):
            messagebox.showinfo(title, 'This session is empty: there is nothing to export.' if saved else
                                'The current session is empty: there is nothing to export.\n\n'
                                'To export an earlier one, choose it in the list first.')
            return
        name = saved.stem if saved else 'mnm_events_' + datetime.now().strftime('%Y%m%d_%H%M%S')
        path = filedialog.asksaveasfilename(defaultextension='.csv', initialfile=name + '.csv',
                                            filetypes=[('CSV', '*.csv')])
        if not path:
            return
        try:
            export.write_csv(path, stats, events, moments, rejected)
        except OSError as exc:
            messagebox.showerror(title, f'The file could not be written. If it is open in another program, '
                                 f'close it and try again.\n\n{exc}')
            return
        self.status.set(f'Session exported: {path}')

    def export_diagnostic(self):
        """A report of the last readings, only on request. No pictures in it."""
        path = filedialog.asksaveasfilename(defaultextension='.json',
                                            initialfile='mnm_report_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '.json',
                                            filetypes=[('JSON', '*.json')])
        if not path:
            return
        self.save_record()
        regions = {'personal' if self.party_region else 'combined': self.region, 'party': self.party_region}
        found = export.report(self.tracker, self.get_report(), APP_VERSION, self.capture.read_by, regions)
        Path(path).write_text(json.dumps(found, indent=2, ensure_ascii=False), encoding='utf-8')
        self.status.set(f'Report saved: {path}')

    def diagnostic_text(self) -> str:
        return export.details(self.tracker, self.capture.read_by, self.capture_quality()[0], DB_FILE)

    # Areas of the screen
    def regions(self) -> dict[str, dict]:
        """Reading areas by window, for capture and for the overlay layout."""
        found = {PERSONAL if self.party_region else COMBINED: self.region, PARTY: self.party_region}
        return {window: region for window, region in found.items() if region}

    def areas(self) -> dict[str, dict]:
        """Every part of the screen that is read, chat or not."""
        return {**self.regions(), **self.frame_regions}

    def show_regions(self):
        self.main_ui.refresh_regions()
        self.render()

    def warn_if_covered(self):
        """The capture reads the screen, so anything on top of a window hides its text."""
        names = [TITLES[w].lower() for w in (self.overlay.covering() if self.overlay else ())]
        if names:
            self.status.set(f'The overlay covers the {" and the ".join(names)}, so that text cannot be read. '
                            'Drag the overlay somewhere else.')

    def clear_party_region(self):
        """Back to a single window with everything."""
        if not self.stop_reading():
            return
        self.clock.pause(time.time())
        self.party_region = None
        self.save_preferences()
        self.show_regions()
        self.status.set('The party window is no longer used. Press Start tracking to continue.')

    def clear_frame_region(self, kind):
        go_on = self.capturing
        if not self.stop_reading():
            return
        self.clock.pause(time.time())
        self.frame_regions.pop(kind, None)
        self.targets.clear()
        self.group.forget_list()
        self.save_preferences()
        self.show_regions()
        if go_on:
            self.start_live()
        self.status.set(f'{TITLES[kind]} is no longer used.')

    def select_region(self, window=COMBINED):
        self.main_ui.keep_typed()
        go_on = self.capturing and window in (TARGET, MEMBERS)  # these areas change nothing in what is counted
        if not self.stop_reading():
            messagebox.showerror('Choose area', STILL_FINISHING)
            return
        self.clock.pause(time.time())
        overlay = self.overlay if self.overlay and not self.overlay.hidden else None
        if overlay:
            overlay.set_hidden(True)
        self.root.withdraw()

        def done(box):
            if box:
                self._use_area(window, box)
            elif box is not None:
                self.status.set('That box is too small. Drag from one corner to the opposite one.')
            if overlay:
                overlay.set_hidden(False)
            self.root.deiconify()
            self.root.lift()
            if go_on:
                read = self.status.get()
                if self.start_live() and box:
                    self.status.set(read)
        pick_area(self.root, HOW_TO_DRAG.get(window) or f'Drag a box around the text of the {TITLES[window].lower()}, '
                  'without its scroll bar. Esc cancels.', 20 if window in (TARGET, MEMBERS) else 40, done)

    def _use_area(self, window, box):
        """Our windows are out of the way: what is there is the game."""
        if window in (TARGET, MEMBERS):
            self.frame_regions[window] = box
        elif window == PARTY:
            self.party_region = box
        else:
            self.region = box
        self.region_needs_review = False
        self.parked_frames.pop(window, None)
        self.show_regions()
        self.status.set(f'{TITLES[window]} saved. Check the text to be sure that all of it is inside.')
        if window in (TARGET, MEMBERS):
            self.root.update()
            time.sleep(0.2)  # until the screen shows the game again
            self.status.set(self.try_frame(window))
        middle = box['left'] + box['width'] // 2, box['top'] + box['height'] // 2
        self.prefs['game_exe'] = native.program_at(*middle) or self.prefs['game_exe']
        self.save_preferences()

    def try_frame(self, kind) -> str:
        """What can be read there now, in words, so the user knows whether the box is right."""
        try:
            found = look_at(kind, self.frame_regions[kind], self.tesseract_exe())
            if kind == TARGET:
                return f'Target saved. It reads: {spelled(found[0])}.' if found[0] else (
                    'Target saved. No enemy is selected there now; select one and choose the area again to check it.')
            self.group.follow_list(found, time.time())
            names = self.finder.listed if found.names else {}
            missing = f' {found.unread} more could not be read.' if found.unread else ''
            return f'Party list saved. It reads: {", ".join(names)}.{missing}' if names else (
                'Party list saved, but the names could not be read.' if found.unread else
                'Party list saved. No party there now; your group is filled when you are in one.')
        except Exception as exc:
            self.health.note_error('Area not checked', exc)
            return f'{TITLES[kind]} saved.'

    # Reading
    def tesseract_exe(self) -> str:
        return self.tesseract.get().strip().strip('"')

    def check_ocr(self):
        try:
            import pytesseract
            if self.tesseract_exe():
                pytesseract.pytesseract.tesseract_cmd = self.tesseract_exe()
            return str(pytesseract.get_tesseract_version())
        except Exception as exc:
            messagebox.showerror('Text reader', 'The text reader (Tesseract) was not found. Install the app again, or choose '
                                 f'tesseract.exe in Settings, Advanced.\n\n{exc}')
            return None

    def start_live(self, resume=True) -> bool:
        if self.capturing:
            return True
        self.main_ui.keep_typed()
        if not self.region:
            self.ask_for_setup()
            return False
        if not self.check_ocr() or not self.stop_reading():
            return False
        self.start_recording()
        self.tracker.restart()
        self.capturing, self.stopped_by = True, ''
        self.capture.start(self.regions(), self.frame_regions, self.tesseract_exe(), self.tracker.is_legible)
        if resume:
            self.clock.resume(time.time())
        self.clock.save(CLOCK_FILE)
        self.save_preferences()
        self.show_overlay()
        self.status.set('Tracking. Only what happens from now on counts.')
        self.root.after(400, self.warn_if_covered)  # once the overlay is on screen
        return True

    def stop_reading(self) -> bool:
        """Before changing the session or what is read. What was already read is counted first."""
        left = self.capture.stop(lambda item: self.tracker.read_safely(*item[1:5]))
        if left is None:
            self.status.set(STILL_FINISHING)
            return False
        self.health.drop(left)
        self.capturing = False
        return True

    def start_recording(self):
        """Only while reading, and only if the user turned it on in Settings."""
        self.capture.stop_recording()
        if not self.prefs['record_images']:
            return
        capture = self.capture
        try:
            capture.record_with(Recorder(
                RECORDINGS, {'version': APP_VERSION, 'windows': self.regions(), 'party': self.config.to_dict()},
                on_end=lambda exc: capture.messages.put(('worker_warning', 'Recording stopped', exc, capture.generation))))
        except OSError as exc:
            self.health.note_error('Recording not started', exc)

    def open_recordings(self):
        try:
            RECORDINGS.mkdir(parents=True, exist_ok=True)
            os.startfile(str(RECORDINGS))
        except (OSError, AttributeError) as exc:
            messagebox.showinfo('Recordings', f'The recordings are in:\n{RECORDINGS}\n\n{exc}')

    def drain_messages(self):
        """What the reading threads found since the last time."""
        for _ in range(50):
            try:
                kind, *item, generation = self.capture.messages.get_nowait()
            except queue.Empty:
                return
            if generation == self.capture.generation:
                self._use_message(kind, item)

    def _use_message(self, kind, item):
        if kind == 'scan':
            self.tracker.read_safely(*item)
        elif kind == 'capture':
            changed, capture_ms, dropped, pending, window = item
            self.health.captured(window, changed, capture_ms, dropped, pending)
        elif kind == 'unchanged':
            self.health.unchanged(*item)
        elif kind == 'skipped':
            self.health.dropped_frames += item[0]
        elif kind == TARGET:
            self.tracker.follow_target(*item)
        elif kind == MEMBERS:
            self.group.follow_list(*item)
        elif kind == 'worker_warning':
            self.health.note_error(*item)
            self.status.set(f'{item[0]}. Trying again.')
        elif kind == 'error':
            self.capture.ask_to_stop()
            self.capturing = False
            self.stopped_by = item[0]
            self.clock.pause(time.time())
            self.status.set('Tracking stopped because of a problem. Press Start tracking to try again.')
            log.error('Capture ended: %s', item[0])
        elif kind == 'stopped':
            self.capture.running.discard(item[0])
            if not self.capture.running:
                self.capturing = False
                self.clock.pause(time.time())

    def capture_quality(self) -> tuple[str, bool]:
        """What to tell the user about the reading, and whether all is well."""
        if self.tracker.unsaved_events:
            return f'{len(self.tracker.unsaved_events)} results not saved', False
        if self.stopped_by:
            return 'Stopped by a problem', False
        if not self.capturing:
            return 'Paused' if self.session_started() else 'Not started', False
        return self.health.quality()

    def window_states(self) -> dict[str, tuple[str, bool]]:
        """Short state of each window being read, for the side bar."""
        return {window: self.health.of_window(window) if self.capturing else ('Off', False) for window in self.regions()}

    # Screens
    def on_ui_error(self, exc_type, exc, tb):
        self.health.note_error('Interface error', exc)
        self.status.set('Something went wrong. If it happens again, save a report in Settings, Help.')

    def ask_for_setup(self):
        """Nothing can be read before the user shows where the chat is."""
        self.root.deiconify()
        self.root.lift()
        self.main_ui.show_page('setup')
        self.status.set('First choose the area of your personal window.')

    def show_settings(self):
        self.root.deiconify()
        self.root.lift()
        self.main_ui.show_page('settings')

    def window_visible(self) -> bool:
        return self.root.state() not in ('iconic', 'withdrawn')

    def render(self):
        """One path for the main window and the overlay, and only for what is on screen."""
        if not self.main_ui:
            return
        overlay = self.overlay if self.overlay and not self.overlay.hidden else None
        window = self.window_visible()
        if not (window or overlay):
            return
        self.last_render = time.time()
        self.view = views.build(self, self.get_report())
        if window:
            self.main_ui.update_view(self.view)
        if overlay:
            overlay.render(self.view)
            overlay.refresh_style()

    def render_timers(self):
        """Countdowns between two full updates, without touching the totals."""
        if self.view is None or not views.show_timers(self.view, self, time.time()):
            return
        page = self.main_ui.pages['combat']
        if self.main_ui.selected_page == 'combat' and self.window_visible():
            page.show_timers(self.view)
        if self.overlay:
            self.overlay.show_timers(self.view)
            self.overlay.refresh_style()

    # Ten times a second
    def poll(self):
        """Periodic UI tick. The next one is ALWAYS scheduled, whatever fails."""
        if self._closing:
            return
        try:
            for task in (self.drain_messages, self.tracker.save_events, self.refresh_if_due, self.run_shortcuts,
                         self.group.look, self.follow_game, self.save_state_if_due, self.updater.poll):
                try:
                    task()
                except Exception as exc:
                    self.health.note_error(f'Failure in {task.__name__}', exc)
        finally:
            if not self._closing:
                self.poll_job = self.root.after(100, self.poll)

    def refresh_if_due(self):
        # Show accepted combat events promptly; refresh idle diagnostics less often.
        elapsed = time.time() - self.last_render
        if (self.tracker.changed and elapsed >= 0.2) or elapsed >= 1.0:
            self.tracker.changed = False
            self.last_render = time.time()
            self.render()
        else:
            self.render_timers()

    def follow_game(self):
        """Optional: the overlay leaves the screen with the game."""
        if not self.overlay or time.time() - self._front_checked < 0.5:
            return
        self._front_checked = time.time()
        game, behind = self.prefs['game_exe'], False
        if self.prefs['only_with_game'] and game:
            front = native.program_in_front()
            behind = bool(front) and front not in (game, 'python.exe', 'pythonw.exe', native.OWN_PROGRAM)
        if behind != self.overlay.behind:
            self.overlay.behind = behind
            self.overlay.refresh_style()

    def save_state_if_due(self):
        if time.time() - self._last_clock_save > 15.0:
            self._last_clock_save = time.time()  # a locked file is retried in 15 s
            self.clock.save(CLOCK_FILE)
            self.abilities.save()
            self.durations.save()
            self.save_record()

    def close(self):
        if not self.stop_reading():
            messagebox.showerror('Closing', STILL_FINISHING)
            return
        if not self.tracker.save_events() and not messagebox.askyesno('Results not saved',
                f'{len(self.tracker.unsaved_events)} results could not be saved and will be lost if you close.\n\n'
                f'{self.health.last_error}\n\nClose anyway?'):
            return
        self._closing = True
        if self.poll_job is not None:
            try:
                self.root.after_cancel(self.poll_job)
            except tk.TclError:
                pass
            self.poll_job = None
        for job in (self._preferences_job, self._notice_job):
            if job is not None:
                self.root.after_cancel(job)
        self.shortcuts.stop()
        self.clock.pause(time.time())
        for save in (lambda: self.config.save(CONFIG_FILE), lambda: self.clock.save(CLOCK_FILE),
                     self.abilities.save, self.durations.save, self.save_preferences, self.save_record, self.stats.close):
            try:  # one file that cannot be written must not block the others
                save()
            except Exception as exc:
                self.health.note_error('Could not save on closing', exc)
        if self.overlay:
            self.overlay.destroy()
        self.root.destroy()


def set_icon(root):
    try:
        root.iconbitmap(default=str(places.ICON))
    except tk.TclError:
        pass  # only Windows reads .ico


if __name__ == '__main__':
    native.use_real_pixels()
    native.let_the_game_go_first()
    root = tk.Tk()
    set_icon(root)
    if places.INSTALLED and not old_data.has_data(DATA):
        if not ask_for_old_data(root, lambda: old_data.search(old_data.usual_places()), old_data.inspect,
                                lambda folder: old_data.bring(folder, DATA)):
            root.destroy()
            raise SystemExit(0)
    setup_logging(DATA / 'logs')
    lock = InstanceLock(LOCK_FILE)
    try:
        if not lock.acquire():
            root.withdraw()
            messagebox.showwarning(APP_NAME, 'M&M Companion is already open.')
            raise SystemExit(0)
        app = App(root)
    except (OSError, sqlite3.Error, NewerDatabase) as exc:
        log.exception('The app did not open')
        root.withdraw()
        messagebox.showerror(APP_NAME, f'The data could not be opened. Nothing was changed.\n\n{exc}')
        raise SystemExit(1)
    root.mainloop()
    lock.release()
    app.updater.hand_over()
