"""M&M Companion: control centre over the combat engine.

Python 3.11+ on Windows. Run `py app.py` after installing requirements.
"""
from __future__ import annotations
import csv
import json
import logging
from logging.handlers import RotatingFileHandler
from collections import deque, Counter
from dataclasses import replace
from datetime import datetime
import os
from pathlib import Path
import queue
import re
import sqlite3
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from catalog import CLASSES, Catalog, read_import
from alerts import Alerts
from engine import OLD_PLACEHOLDER, PLACEHOLDER, Event, NewerDatabase, PartyConfig, PartyStats, interpret_line
from safe_store import InstanceLock, read_json, set_aside, write_json
from letters import Letters
from reconciler import Reconciler, join_wrapped
from recorder import Recorder
from ocr_engine import Engine
from ocr_source import OCRReader, OCR_TIMEOUT_S, AUTO_PROFILE, PROFILES, FrameChangeDetector
from session_history import read_archive
from session_lifecycle import archive_and_rotate, finish_interrupted_rotation, SessionClock
from combat_context import AbilityBook, AmountMonitor, unique_name_match
from durations import DurationBook
from game_frames import Frames, PartyList, drawn, likeness, spelled
from moments import MomentReader, is_chatter, resist_table
import native
import old_data
import places
from party_finder import MAX_PARTY, PartyFinder, Suggestion
from personal import PersonalStats
import preferences
from roster import PlayerRoster
from targets import Targets
from timers import TimerBoard
from windows import COMBINED, MEMBERS, PARTY, PERSONAL, TARGET, TITLES, valid_region
from ui.main_window import MainWindow
from ui.overlay import LEVELS, Overlay
from ui.definitions import APP_NAME, APP_VERSION, MODES, OLD_MODES, fmt_number
from ui.updating import Updater, ask_for_old_data
from ui import theme as ui_theme, view as views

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
MAX_REREADS, REREAD_EVERY_S = 8, 0.5  # of a screen that stopped changing
# What may be missing before and after a row that is part of a longer message.
WRAPPED = (('', ' damage.'), ('', ' of damage.'), ('', ' points of damage.'),
           ('', ' Health.'), ('You hit a wolf ', ''), ('You hit a wolf for ', ''))
HOW_TO_DRAG = {
    TARGET: 'Select an enemy first. Then drag a box around the game window with its name and health. Esc cancels.',
    MEMBERS: 'Drag a box around the names and bars of your party, with room for all of them. Esc cancels.'}
MAX_OCR_FAILURES = 5       # consecutive; one bad scan must not end the session
TARGET_EVERY_S, MEMBERS_EVERY_S = 0.25, 2.0
LEFT_PARTY_S = 10  # out of the party list for this long
PET_LIKENESS = 0.5  # between its tiny letters and a name in the chat
MAX_CAPTURE_FAILURES = 20  # about 10 s, e.g. lock screen or resolution change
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


def valid_preferences(data) -> dict:
    """Keep every usable preference; one bad field must not cost the others."""
    if not isinstance(data, dict):
        raise ValueError('invalid structure')
    data = {**data, 'mode': OLD_MODES.get(str(data.get('mode')), data.get('mode'))}
    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    checks = {
        'region': valid_region(data.get('region')),
        'party_region': valid_region(data.get('party_region')),
        'target_region': valid_region(data.get('target_region')),
        'members_region': valid_region(data.get('members_region')),
        'screen': isinstance(data.get('screen'), list) and len(data['screen']) == 2
                  and all(number(v) for v in data['screen']),
        'mode': data.get('mode') in MODES,
        'tesseract': isinstance(data.get('tesseract'), str),
        'opacity': number(data.get('opacity')) and 0.3 <= data['opacity'] <= 1,
        'overlay_x': number(data.get('overlay_x')),
        'overlay_y': number(data.get('overlay_y')),
    }
    if not isinstance(data.get('panels'), dict) and checks['overlay_x'] and checks['overlay_y']:
        data = {**data, 'panels': {'party': [data['overlay_x'], data['overlay_y']]}}  # single overlay before 0.9
    return {**preferences.load(data), **{key: data[key] for key, usable in checks.items() if usable}}


def salvage_events(damaged: Path, stats: PartyStats) -> int:
    """Copy whatever is still readable from a damaged session into a new one."""
    import contextlib
    saved = []
    with contextlib.closing(sqlite3.connect(f'{damaged.resolve().as_uri()}?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        names = [n.strip() for n in PartyStats._COLUMNS.split(',')]
        try:
            for row in db.execute('SELECT * FROM events ORDER BY id'):
                values = {n: row[n] for n in names if n in row.keys() and row[n] is not None}
                if isinstance(values.get('amount'), int) and isinstance(values.get('timestamp'), float):
                    values['inferred_target'] = bool(values.get('inferred_target'))
                    saved.append(Event(**values))
        except (sqlite3.Error, TypeError):
            pass  # keep the rows before the damage
    stats.add_many(saved)
    return len(saved)


def open_session(config, notices: list[str]) -> PartyStats:
    """Open the active session. A damaged database is set aside, never deleted."""
    try:
        return PartyStats(config, DB_FILE)
    except sqlite3.OperationalError:
        raise  # locked, full disk or no permission: the data itself may be fine
    except sqlite3.DatabaseError as exc:
        log.error('Damaged database: %s', exc)
        damaged = set_aside(DB_FILE)
        for suffix in ('-journal', '-wal', '-shm'):
            extra = DB_FILE.with_name(DB_FILE.name + suffix)
            if extra.exists():
                extra.rename(damaged.with_name(damaged.name + suffix))
        stats = PartyStats(config, DB_FILE)
        try:
            count = salvage_events(damaged, stats)
        except sqlite3.Error:
            count = 0
        notices.append(f'The session database was damaged. {count} events were recovered; '
                       f'the original file was kept as {damaged.name}.')
        return stats


class App:
    # Technical counters stored inside the session database, archive included.
    METRICS = ('frames', 'ocr_calls', 'skipped_unchanged', 'dropped_frames', 'roi_scans', 'full_scans',
               'avg_ocr_ms', 'avg_capture_ms', 'avg_preparation_ms', 'avg_parse_ms', 'queue_wait_ms', 'error_count')

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(f'{APP_NAME} {APP_VERSION}')
        self.root.report_callback_exception = self.on_ui_error
        scale = max(1.0, root.winfo_fpixels('1i') / 96)
        width = min(round(1200 * scale), root.winfo_screenwidth() - 40)
        height = min(round(840 * scale), root.winfo_screenheight() - 100)
        self.root.geometry(f'{width}x{height}')
        self.root.minsize(min(width, round(1000 * scale)), min(height, round(600 * scale)))
        self.notices: list[str] = []
        self.ui_preferences = read_json(UI_FILE, valid_preferences, self.notices) or {}
        self.prefs = preferences.load(self.ui_preferences)
        self.config = PartyConfig.load(CONFIG_FILE, self.notices)
        self.stats = open_session(self.config, self.notices)
        self.stats.window_s = self.prefs['dps_window']
        done = finish_interrupted_rotation(self.stats, DATA)
        if done:
            self.notices.append(f'The previous session was already saved as {done.name}; a new count begins.')
        self.ask_before_resuming = self.stats.event_count > 0
        self.roster = PlayerRoster(ROSTER_FILE, self.notices)
        for name in self.config.members:
            self.roster.add(name)
        self.catalog = Catalog.load(CATALOG_FILE, self.notices)
        self.abilities = AbilityBook(ABILITY_FILE, self.notices, self.catalog,
                                     lambda name: self.config.class_of(name))
        self.moment_reader = MomentReader(self.config, self.catalog)
        self.finder = PartyFinder(self.catalog)
        self.suggestions, self._suggested_at = [], None
        self.durations = DurationBook(DATA / 'durations.json', self.notices)
        self.timers = TimerBoard(self.config, self.catalog, self.durations.of)
        self.targets = Targets()
        self.target_read = ''
        self.members_state = 0, 0  # names read in the party list, and frames not read yet
        self.absent: dict[str, float] = {}  # players out of the party list, since when
        self.kept_out: set[str] = set()  # removed by the user while still in the list
        self.added_by_hand: set[str] = set()
        self.pets_filled: set[str] = set()
        self.pets_away: dict[str, dict[str, str]] = {}  # of players who left, in case they return
        self.enemies_hit: set[str] = set()  # as the chat writes them
        self.recent_moments = deque(self.stats.moments(), maxlen=2000)
        self.alerts = Alerts(self.prefs, native.Beeper())
        self.unread_lines = deque(maxlen=30)
        self.audit_counts = Counter()
        self.audit_samples = deque(maxlen=150)
        # The main window (the personal one when there are two) and the party's.
        self.reconciler = Reconciler(countable=self.is_known_line)
        self.party_reconciler = Reconciler(countable=self.is_combat_event)
        self.amounts = AmountMonitor()
        self.rebuild_personal(lambda e: self.amounts.is_atypical(e.kind, e.source, e.ability, e.amount))
        self.unsaved_rejected: list[tuple[float, str, str, str]] = []
        self.unsaved_moments = []
        self.unsaved_events: list[Event] = []  # accepted, but SQLite refused them
        self.error_count = 0
        self.last_error = ''
        self.msg_queue: queue.Queue = queue.Queue()
        self.workers: list[threading.Thread] = []
        self.running_windows: set[str] = set()
        self.frame_queues: list[queue.Queue] = []
        self.window_health: dict[str, dict] = {}
        self.recorder: Recorder | None = None
        self.raw_debug = deque(maxlen=500)  # volatile unless the user explicitly exports it
        self.dropped_frames = 0
        self.queue_wait_ms = 0.0
        self.pending_frames = 0
        self.stop_signal = threading.Event()
        self.capturing = False
        self.generation = 0
        self.region = self.ui_preferences.get('region')
        self.party_region = self.ui_preferences.get('party_region')
        prior_screen = self.ui_preferences.get('screen')
        # Windows of the game that are not chat; the user may leave them out.
        self.frame_regions = {kind: self.ui_preferences[f'{kind}_region'] for kind in (TARGET, MEMBERS)
                              if self.ui_preferences.get(f'{kind}_region')}
        self.region_needs_review = bool((self.region or self.party_region or self.frame_regions) and prior_screen and prior_screen !=
            [root.winfo_screenwidth(),root.winfo_screenheight()])
        # Kept on disk until a new region is chosen, so that returning to the
        # original resolution brings the region back.
        self.parked_frames = {}
        self.parked_region = (self.region, self.party_region, prior_screen) if self.region_needs_review else None
        if self.region_needs_review:
            self.parked_frames, self.frame_regions = self.frame_regions, {}
            self.region = self.party_region = None  # Do not OCR the wrong UI after a resolution change.
        self.clock = SessionClock.load(CLOCK_FILE, self.notices)
        # Older sessions may not have a clock sidecar. On recovery we must not
        # count the hours during which the app was shut down as measured time.
        # The last event is always inside measured time, even if the clock is lost.
        if self.stats.event_count and self.clock.paused_at is None:
            self.clock.pause(max(self.clock.last_saved_at or 0, self.stats.last_timestamp))
        self._last_clock_save = 0.0
        self.frames = 0
        self.avg_ocr_ms = 0.0
        self.read_by = {}  # window: rows read with the letters of the game, rows by Tesseract, size of the text
        self.ocr_samples: list[float] = []
        self.ocr_calls = 0
        self.skipped_unchanged = 0
        self.avg_capture_ms = 0.0
        self.avg_preparation_ms = 0.0
        self.avg_parse_ms = 0.0
        self.roi_scans = 0
        self.full_scans = 0
        self.load_metrics()
        self.rebuild_finder()
        self.mode = tk.StringVar(value=self.ui_preferences.get('mode', 'DPS 60s') if self.ui_preferences.get('mode') in MODES else 'DPS 60s')
        self.MODES = MODES
        self.me = tk.StringVar(value=self.config.player_name)
        self.other = tk.StringVar(value=', '.join(self.config.players))
        self.pet_map = tk.StringVar(value=', '.join(f'{k}={v}' for k, v in self.config.pets.items()))
        self.player_choice = tk.StringVar()
        self.my_class = tk.StringVar(value=self.config.class_of(self.config.player_name))

        self.tesseract = tk.StringVar(value=places.tesseract_path(self.ui_preferences.get('tesseract')))
        self.status = tk.StringVar(value='Ready.' if self.region else
                                   'The size of the screen changed. Choose the chat windows again.' if self.region_needs_review else
                                   'Welcome. Follow the steps to get started.')
        self.opacity = tk.DoubleVar(value=self.ui_preferences.get('opacity',0.89))
        self.overlay: Overlay | None = None
        self.view = None  # what the screens show; see ui/view.py
        self._front_checked = 0.0
        self._combat_lines = None, {}  # (configuration, {line: is it a result?})
        self.pressed: queue.Queue = queue.Queue()
        self.shortcuts = native.Shortcuts(self.pressed)
        self._resists_at, self._resists = None, []
        self.last_render = 0.0
        self.pending_redraw = False
        self.last_ocr_wall = None
        self.last_frame_age_ms = 0.0
        self.last_drop_at = None
        self.stopped_by = ''  # the error that ended the reading, until it starts again
        self.last_reconcile_state = 'baseline'
        self._closing = False
        self.updater = Updater(self)
        self.build()
        self.poll_job = self.root.after(200, self.poll)
        self._preferences_job = self._notice_job = None
        if self.notices:
            for notice in self.notices:
                log.warning(notice)
            self.status.set(self.notices[0])
            self._notice_job = self.root.after(300, lambda: messagebox.showwarning('Data recovery', '\n\n'.join(self.notices)))
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.start_shortcuts()

    def build(self):
        """Compose the four pages; App remains the controller."""
        self.main_ui = MainWindow(self)
        self.mode.trace_add('write', lambda *_: self.mode_changed())
        self.render()

    def refresh_party_list(self):
        """Refresh visible party, friends, pets and class from the canonical model."""
        if hasattr(self, 'main_ui'):
            self.main_ui.pages['group'].refresh()
            self.main_ui.pages['combat'].refresh()

    def mode_changed(self):
        if hasattr(self, 'main_ui'):
            self.main_ui.pages['combat'].refresh()
        self.render()
        self.save_preferences()

    def rebuild_personal(self, also=lambda e: None):
        """Only at the start and when past credit changes; otherwise it is incremental."""
        version = self.personal.version + 1 if hasattr(self, 'personal') else 0
        self.personal = PersonalStats(self.config.player_name, self.prefs['fight_idle'])
        for e in self.stats.iter_events():
            also(e)
            self.personal.add_event(e, *self.stats.attribute_event(e))
        for m in self.stats.moments():
            self.personal.add_moment(m, self.is_mez(m))
        self.personal.version += version  # never repeats, so screens notice

    def is_mez(self, moment) -> bool:
        return moment.kind == 'effect_start' and any(a.category == 'mez' for a in self.catalog.find(moment.ability))

    # Choices made in Settings
    def set_pref(self, key, value):
        self.prefs[key] = value
        if key == 'dps_window':
            self.stats.window_s = value
        elif key == 'fight_idle':
            self.rebuild_personal()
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

    def add_party_player(self):
        name = self.player_choice.get().strip()
        if not self.roster.add(name):
            # Already known is fine; invalid names are not.
            if not any(n.casefold() == name.casefold() for n in self.roster.names):
                messagebox.showwarning('Player', 'Enter a valid character name.')
                return
        members = [n.strip() for n in self.other.get().split(',') if n.strip()]
        if name.casefold() in {n.casefold() for n in members + [self.me.get()]}:
            self.refresh_party_list()
            return
        if len(members) >= MAX_PARTY - 1:
            messagebox.showwarning('Party', 'At most 6 characters, including yours.')
            return
        members.append(name)
        self.added_by_hand.add(name)
        self.kept_out.discard(name.casefold())
        self.other.set(', '.join(members))
        self.player_choice.set('')
        self.apply_config()

    def remove_party_player(self, name: str):
        self.added_by_hand.discard(name)
        if name in self.finder.listed:
            self.kept_out.add(name.casefold())
            self.finder.dismiss(Suggestion('player', name))
        members = [n.strip() for n in self.other.get().split(',') if n.strip()]
        self.other.set(', '.join(n for n in members if n.casefold() != name.casefold()))
        pets = {pet: owner for pet, owner in self.config.pets.items() if owner.casefold() != name.casefold()}
        self.pet_map.set(', '.join(f'{pet}={owner}' for pet,owner in pets.items()))
        self.apply_config()

    def forget_player(self):
        name = self.player_choice.get().strip()
        if not name:
            messagebox.showinfo('Forget player', 'Choose the name to forget first.')
            return
        if name.casefold() in {n.casefold() for n in self.config.members}:
            messagebox.showwarning('Forget player', 'Remove this player from the party first.')
            return
        if messagebox.askyesno('Forget player', f'Remove {name} from the list of players you have played with?'):
            self.roster.remove(name)
            self.player_choice.set('')
            self.refresh_party_list()

    def pick_tesseract(self):
        f = filedialog.askopenfilename(title='tesseract.exe', filetypes=[('Program', '*.exe'), ('All files', '*.*')])
        if f: self.tesseract.set(f)

    def apply_config(self):
        players = [p.strip() for p in self.other.get().split(',') if p.strip()]
        me = self.me.get().strip() or PLACEHOLDER
        distinct = {n.casefold() for n in players + [me]}
        if len(players) >= MAX_PARTY or len(distinct) != len(players) + 1:
            messagebox.showerror('Party', 'A party has at most 6 players, and each name only once.')
            return
        pets = {}
        for pair in self.pet_map.get().split(','):
            if not pair.strip(): continue
            if '=' not in pair:
                messagebox.showerror('Pet format', 'Use Pet=Owner, Pet2=Owner2')
                return
            pet, owner = [x.strip() for x in pair.split('=', 1)]
            if pet and owner: pets[pet] = owner
        previous = self.config.player_name
        renamed = False
        if me.casefold() != previous.casefold():
            # Only the placeholder of a first run, always the same person.
            renamed = previous in (PLACEHOLDER, OLD_PLACEHOLDER) or not self.stats.event_count or messagebox.askyesno(
                'Character name', f'Is {me} the same character as {previous}, with the name corrected?\n\n'
                f'Yes: the results of this session and the pets move to {me}.\n'
                f'No: the results of {previous} stay separate.')
            pets = {pet: (me if owner.casefold() == previous.casefold() else owner) for pet, owner in pets.items()
                    if renamed or owner.casefold() != previous.casefold()}
        self.pet_map.set(', '.join(f'{pet}={owner}' for pet, owner in pets.items()))
        classes = dict(self.config.classes)
        if renamed and previous in classes:
            classes.setdefault(me, classes.pop(previous))
        new = PartyConfig(me, players, pets, aliases=self.config.aliases, classes=classes)
        if new.to_dict() != self.config.to_dict():
            known = {n.casefold() for n in self.config.members + list(self.config.pets)}
            joined = [n for n in new.members + list(new.pets) if n.casefold() not in known]
            self.use_config(new)
            if renamed:
                self.stats.rename_owner(previous, me)
                self.rebuild_personal()
            self.offer_recovery(joined)
        try:
            self.config.save(CONFIG_FILE)
        except OSError as exc:
            self.note_error('Configuration not saved', exc)
            messagebox.showwarning('Group', f'The change is active, but it could not be saved.\n\n{exc}')
        for name in new.members:
            self.roster.add(name)
        self.other.set(', '.join(players))
        self.refresh_party_list()
        self.render()
        self.status.set('Group saved.')

    def use_config(self, new: PartyConfig):
        self.config = self.moment_reader.config = self.timers.config = new
        self.stats.config = new  # Past events keep the player credited at the time.
        if new.player_name != self.personal.player:
            self.rebuild_personal()
        self.my_class.set(new.class_of(new.player_name))

    def set_class(self, player: str, class_name: str):
        """A class belongs to the character and stays when they leave the party."""
        classes = {k: v for k, v in self.config.classes.items() if k != player}
        if class_name in CLASSES:
            classes[player] = class_name
        new = PartyConfig.from_dict({**self.config.to_dict(), 'classes': classes})
        self.use_config(new)
        try:
            new.save(CONFIG_FILE)
        except OSError as exc:
            self.note_error('Configuration not saved', exc)
        self.refresh_party_list()
        self.render()

    def suggested_class(self, player: str) -> str:
        return self.finder.listed.get(player) or self.catalog.suggest_class(self.abilities.known.get(player, ()))

    def import_abilities(self):
        path = filedialog.askopenfilename(title='Import abilities',
                                          filetypes=[('CSV or JSON', '*.csv *.json'), ('All files', '*.*')])
        if not path:
            return
        try:
            accepted, refused = read_import(Path(path))
            if accepted:
                self.catalog.add(accepted)
                self.moment_reader = MomentReader(self.config, self.catalog)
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

    def rebuild_finder(self):
        """What this session already knew about the party, after opening the app."""
        self.finder.reset()
        for e in self.stats.iter_events():
            self.follow_spelling(e)
        for m in self.recent_moments:
            if m.kind == 'death':
                self.finder.add_slain(m.raw)
        for _, _, line, reason, _ in self.stats.rejected():
            if reason == 'unconfigured_actor':
                self.finder.add_line(line)

    def follow_spelling(self, e):
        name, read = (e.target, e.target_raw) if e.kind == 'incoming' else (e.source, e.source_raw)
        if read and read.casefold() not in ('you', 'your', 'yourself'):
            self.finder.add_spelling(name, read)

    def look_for_party(self):
        """Names that need no question are corrected; the others become suggestions."""
        state = self.finder.version, self.config
        if self._suggested_at and (self._suggested_at[0], self._suggested_at[1]) == state:
            return
        if self._suggested_at and self._suggested_at[1] is self.config and time.time() - self._suggested_at[2] < 1:
            return
        found = self.finder.suggestions(self.config)
        for s in found:
            if s.kind == 'spelling' and s.certain:
                self.finder.dismiss(s)  # once: undoing it by hand is respected
                self.correct_spelling(s.other, s.name)
                return  # the rest is looked at again with the new names
        self._suggested_at = *state, time.time()
        self.suggestions = found
        self.main_ui.show_suggestions(found)

    def answer_suggestion(self, suggestion, yes: bool, owner: str = ''):
        """The user's answer. 'No' is remembered until the end of the session."""
        s, config = suggestion, self.config
        if not yes:
            self.finder.dismiss(s)
        elif s.kind == 'spelling':
            self.correct_spelling(s.other, s.name)
        elif s.kind == 'same':
            self.change_group([s.other], aliases={**config.aliases, s.name: s.other})
        elif s.kind == 'player' and len(config.members) < MAX_PARTY:
            classes = {s.name: s.other, **config.classes} if s.other else config.classes
            self.added_by_hand.add(s.name)
            self.change_group([s.name], players=[*config.players, s.name], classes=classes)
        elif s.kind == 'pet' and owner in config.members:
            found = self.finder.pet_class(s.name)
            classes = {owner: found, **config.classes} if found else config.classes
            self.change_group([s.name], pets={**config.pets, s.name: owner}, classes=classes)
        self._suggested_at = None
        self.look_for_party()

    def add_suggested_players(self):
        """Everybody the game itself called a party member, at once."""
        for s in [s for s in self.suggestions if s.kind == 'player' and s.certain]:
            self.answer_suggestion(s, True)

    def change_group(self, joined: list[str], **changes):
        """A change the user has already confirmed; earlier lines of `joined` count too."""
        self.save_group(PartyConfig.from_dict({**self.config.to_dict(), **changes}))
        self.offer_recovery(joined, ask=False)
        self.refresh_party_list()
        self.render()
        self.status.set(f'Group updated: {", ".join(joined)}.')

    def correct_spelling(self, old: str, new: str):
        """The same player or pet, as the game writes the name."""
        c = self.config
        def fix(name):
            return new if name == old else name
        aliases = {k: fix(v) for k, v in c.aliases.items() if k.casefold() != new.casefold()}
        if old.casefold() != new.casefold():
            aliases[old] = new
        if not self.save_events():
            return
        self.save_group(PartyConfig(fix(c.player_name), [fix(p) for p in c.players],
                                    {fix(pet): fix(owner) for pet, owner in c.pets.items()}, aliases,
                                    {fix(p): v for p, v in c.classes.items()}))
        self.stats.rename_member(old, new)
        self.abilities.rename(old, new)
        if old in self.roster.names:
            self.roster.remove(old)
            self.roster.add(new)
        self.rebuild_personal()
        self.refresh_party_list()
        self.render()
        self.status.set(f'{old} is now {new} in Group, as the game writes it.')

    def save_group(self, new: PartyConfig):
        """Use a changed party and keep it, with the lists that the screens edit."""
        self.use_config(new)
        self.me.set(new.player_name)
        self.other.set(', '.join(new.players))
        self.pet_map.set(', '.join(f'{pet}={owner}' for pet, owner in new.pets.items()))
        for name in new.members:
            self.roster.add(name)
        try:
            new.save(CONFIG_FILE)
        except OSError as exc:
            self.note_error('Configuration not saved', exc)

    def offer_recovery(self, joined: list[str], ask=True):
        """Someone joined the party late: their earlier lines were kept."""
        try:
            self.save_rejected()
            found = self.stats.recoverable(joined) if joined else []
            if found:
                events = [e for _, group in found for e in group]
                since = datetime.fromtimestamp(min(e.timestamp for e in events)).strftime('%H:%M')
                totals = {kind: sum(e.amount for e in events if e.kind == kind)
                          for kind in ('damage', 'healing', 'incoming')}
                if not ask or messagebox.askyesno('Earlier results',
                        f'This session has {len(events)} actions by {", ".join(joined)}, since {since}, '
                        f'read before they joined the party:\n\nDamage {fmt_number(totals["damage"])}  ·  '
                        f'Healing {fmt_number(totals["healing"])}  ·  Taken {fmt_number(totals["incoming"])}'
                        '\n\nInclude them in the results?'):
                    self.stats.recover(found)
                    self.rebuild_personal()
        except sqlite3.Error as exc:
            self.note_error('Recovering earlier lines', exc)
        finally:
            # Those same lines may still be on screen; never count them again.
            self.reconciler.settle_visible()
            self.party_reconciler.settle_visible()

    def correct_history(self):
        """Explicit action: apply today's names and pet owners to this session."""
        if not self.save_events():
            messagebox.showerror('Fix results', f'Some results are not saved yet.\n\n{self.last_error}')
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
        self.rebuild_personal()
        self.render()
        self.status.set(f'{len(changes)} results fixed in this session.')

    def save_preferences(self):
        try:
            parked = self.parked_region and not (self.region or self.party_region or self.frame_regions)
            region, party_region, screen = (self.parked_region if parked else
                (self.region, self.party_region, [self.root.winfo_screenwidth(),self.root.winfo_screenheight()]))
            frames = self.parked_frames if parked else self.frame_regions
            write_json(UI_FILE, {**self.prefs, 'region':region, 'party_region':party_region, 'screen':screen,
                **{f'{kind}_region': frames.get(kind) for kind in (TARGET, MEMBERS)},
                'mode':self.mode.get(), 'tesseract':self.tesseract.get(), 'opacity':self.opacity.get()})
        except (OSError,ValueError,tk.TclError) as exc:
            self.status.set(f'The settings could not be saved: {exc}')

    def save_preferences_soon(self):
        """For sliders: one write after the movement ends, not one per pixel."""
        if self._preferences_job is not None:
            self.root.after_cancel(self._preferences_job)
        self._preferences_job = self.root.after(500, self._save_preferences_now)

    def _save_preferences_now(self):
        self._preferences_job = None
        self.save_preferences()

    def get_report(self):
        report = self.stats.report(now=self.view_now())
        report['duration'] = self.clock.effective_duration(self.stats.first_timestamp,self.view_now())
        return report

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

    def session_started(self) -> bool:
        return self.capturing or bool(self.stats.event_count or self.recent_moments)

    def toggle_run(self):
        if self.capturing:
            if self.stop_worker(wait=True):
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
        if not self.stop_worker(wait=True):
            messagebox.showerror(title, 'Still finishing the last lines. Try again in a moment.')
            return False, None
        self.clock.pause(time.time())
        if not self.save_events():
            messagebox.showerror(title, 'Some results could not be saved yet. The session is still open; '
                                 f'try again.\n\n{self.last_error}')
            return False, None
        try:
            self.save_moments()
            self.save_rejected()
            self.save_metrics()
            saved = archive_and_rotate(self.stats, self.config, DATA, clock=self.clock)
        except Exception as exc:
            messagebox.showerror(title, f'The session could not be saved in Sessions. Nothing was lost.\n\n{exc}')
            self.status.set('The session could not be ended and is still open.')
            return False, None
        self.ask_before_resuming = False
        self.stopped_by = ''
        self.reconciler.reset()
        self.party_reconciler.reset()
        self.recent_moments.clear()
        self.finder.reset()
        self.timers.clear()
        self.targets.clear()
        self.enemies_hit.clear()
        self.absent.clear()
        self.durations.forget_running()
        self.rebuild_personal()
        self.unread_lines.clear()
        self.abilities.begin_session()
        self.clock.reset()
        self.clock.save(CLOCK_FILE)
        self.abilities.save()
        self.clear_metrics()
        return True, saved

    def reset(self):
        """Backward-compatible development API; use new_session in the UI."""
        self.new_session()

    def open_sessions(self):
        target = DATA / 'sessions'
        target.mkdir(parents=True,exist_ok=True)
        if os.name == 'nt':
            os.startfile(str(target))
        else:
            messagebox.showinfo('History', f'Sessions folder: {target}')

    def capture_quality(self) -> tuple[str, bool]:
        """What to tell the user about the reading, and whether all is well."""
        if self.unsaved_events:
            return f'{len(self.unsaved_events)} results not saved', False
        if self.stopped_by:
            return 'Stopped by a problem', False
        if not self.capturing:
            return 'Paused' if self.session_started() else 'Not started', False
        if self.last_drop_at is not None and time.time() - self.last_drop_at < 5:
            return 'Some lines may be missing', False
        if self.pending_frames >= 3 or self.last_frame_age_ms > 3500:
            return 'Running behind', False
        if self.last_ocr_wall and time.time() - self.last_ocr_wall > 2.5:
            return 'Running behind', False
        if self.last_reconcile_state in ('uncertain-no-overlap', 'rebaseline-after-loss', 'uncertain-incremental'):
            return 'Some lines may be missing', False
        if self.last_reconcile_state == 'scrolled-back':
            return 'The chat is scrolled up', False
        return 'Tracking', True

    def window_states(self) -> dict[str, tuple[str, bool]]:
        """Short state of each window being read, for the side bar."""
        states = {}
        for window in self.regions():
            health = self.window_health.get(window, {})
            seen = health.get('last_ocr_wall')
            if not self.capturing:
                states[window] = 'Off', False
            elif seen is None:
                states[window] = 'Starting', True
            elif health.get('pending_frames', 0) >= 3 or time.time() - seen > 2.5:
                states[window] = 'Behind', False
            elif health.get('last_reconcile_state') in ('uncertain-no-overlap', 'rebaseline-after-loss'):
                states[window] = 'Catching up', False
            elif health.get('last_reconcile_state') == 'scrolled-back':
                states[window] = 'Scrolled up', False
            else:
                states[window] = 'Tracking', True
        return states

    def view_now(self):
        return time.time()

    def ingest_lines(self, lines: list[str], timestamp: float | None = None, diagnostics=None, window=COMBINED,
                     exact=False):
        parsed_batch = []
        for line in lines:
            try:
                decision = interpret_line(line, self.config, timestamp=timestamp, abilities=self.abilities)
            except Exception as exc:
                # One bad line must not discard the other lines of this scan.
                self.note_error(f'Line ignored {line!r}', exc)
                self.audit_counts['error'] += 1
                self.audit_samples.append({'line':line, 'reason':'error', 'normalized':''})
                continue
            events = [replace(e, window=window) for e in decision.events]
            parsed = [e if exact else self.mark_atypical(e) for e in events if self.stats.counts(e)]
            reason = decision.reason if parsed or not events else 'other_window'
            moment = None
            if reason == 'noncombat' and window != PARTY:
                moment = self.moment_reader.read(line, timestamp or time.time(), window, self.abilities)
                if moment:
                    reason = moment.kind
                    self.unsaved_moments.append(moment)
                    self.recent_moments.append(moment)
                    self.follow_moment(moment)
            for e in events:
                self.follow_spelling(e)
            if not events and decision.reason == 'unconfigured_actor':
                self.finder.add_line(line)
            if reason in ('death', 'noncombat'):
                self.finder.add_slain(line)
            for e in parsed:
                if e.kind == 'damage':
                    self.timers.on_damage(e.target, e.timestamp)
                    self.enemies_hit.add(e.target)
                    if e.source == self.config.player_name and e.ability != 'Damage Shield':
                        self.targets.attack(e.target, e.timestamp)
            self.audit_counts[reason] += 1
            if diagnostics is not None:
                diagnostics.append({'line': line, 'normalized': decision.normalized,
                    'reason': reason, 'corrections': decision.corrections,
                    'events': [{'source': e.source, 'kind': e.kind, 'amount': e.amount,
                                'ability': e.ability, 'target': e.target,
                                'confidence': e.confidence, 'corrections': e.corrections}
                               for e in parsed]})
            if parsed:
                parsed_batch.extend(parsed)
            elif events or moment:
                pass  # counted from the other window, or kept as a moment
            elif decision.reason != 'noncombat':
                self.stats.unknown(line)
                self.unsaved_rejected.append((timestamp or time.time(), line, decision.reason, window))
                self.audit_samples.append({'line':line, 'reason':decision.reason,
                                           'normalized':decision.normalized})
            elif re.search(r'\bfor\s+\S*\d', line, re.I):
                # Looks like a result with an amount (e.g. 'for 40 Heaith'):
                # not counted, but it must be visible in the session record.
                self.audit_counts['unrecognized_amount'] += 1
                self.unsaved_rejected.append((timestamp or time.time(), line, 'unrecognized_amount', window))
            elif is_chatter(line):
                self.audit_counts['chatter'] += 1
            elif window == PERSONAL:
                # The real formats are still unknown: keep them to learn from.
                self.unsaved_rejected.append((timestamp or time.time(), line, 'unread', window))
                self.unread_lines.append(line)
        for e in parsed_batch:
            self.personal.add_event(e, *self.stats.attribute_event(e))
        self.unsaved_events.extend(parsed_batch)
        self.save_events()
        self.save_moments()
        return len(parsed_batch)

    def follow_moment(self, moment):
        now = time.time()
        mezzes = [t for t in self.timers.active(now) if t.group == 'mez' and (t.remaining(now) or 0) > 2]
        self.follow_effect(moment)
        left = self.timers.active(now) if mezzes else []
        ended = moment.kind in ('awaken', 'effect_end')
        broken = next((t for t in mezzes if ended and not any(t is other for other in left)), None)
        self.personal.add_moment(moment, self.is_mez(moment))
        self.alerts.on_moment(moment, self.config.player_name, broken, now)
        self.pending_redraw = True

    def follow_effect(self, m):
        """Timers, how long effects last, and which enemy is being fought."""
        mob = self.targets.number_at(m.target, m.timestamp) if m.target else None
        if m.kind == 'death':
            current, mob = self.targets.died(m.target)
            if current and mob is None:
                self.timers.on_target_death(m.target, m.timestamp)
        elif m.kind == 'miss' and m.actor == self.config.player_name:
            self.targets.attack(m.target, m.timestamp)
        elif m.kind == 'effect_start' and len(m.alternatives) == 1:
            self.durations.started(m.ability, m.target, m.timestamp)
        elif m.kind == 'effect_end':
            self.durations.ended(m.ability, m.target, m.timestamp)
        self.timers.on_moment(m, mob)

    def reading_gap(self):
        self.timers.on_reading_gap()
        self.durations.forget_running()

    def save_moments(self):
        if self.unsaved_moments:
            try:
                self.stats.add_moments(self.unsaved_moments)
            except sqlite3.Error as exc:
                self.note_error('Combat moments not saved', exc)  # retried with the next ones
                return
            self.unsaved_moments = []

    def resists(self) -> list[dict]:
        if self._resists_at != self.personal.version:
            self._resists_at = self.personal.version
            self._resists = resist_table(self.recent_moments, self.config.player_name)
        return self._resists

    def save_rejected(self):
        if self.unsaved_rejected:
            self.stats.add_rejected(self.unsaved_rejected)
            self.unsaved_rejected = []

    def save_metrics(self):
        values = {name: getattr(self, name) for name in self.METRICS}
        values.update({name: getattr(self.reconciler, name) for name in Reconciler.COUNTERS})
        values['party_window'] = {name: getattr(self.party_reconciler, name) for name in Reconciler.COUNTERS}
        values['parser_counts'] = dict(self.audit_counts)
        values['ocr_samples_ms'] = [round(v, 1) for v in self.ocr_samples]
        values['app_version'] = APP_VERSION
        values['read_by'] = self.read_by_text()
        self.stats.set_info('metrics', values)

    def load_metrics(self):
        """Continue the counters of the recovered session."""
        stored = self.stats.get_info('metrics')
        if not isinstance(stored, dict):
            return
        def number(v):
            return isinstance(v, (int, float)) and not isinstance(v, bool)
        for owner, names in ((self, self.METRICS), (self.reconciler, Reconciler.COUNTERS)):
            for name in names:
                if number(stored.get(name)):
                    setattr(owner, name, stored[name])
        party = stored.get('party_window')
        for name in Reconciler.COUNTERS:
            if isinstance(party, dict) and number(party.get(name)):
                setattr(self.party_reconciler, name, party[name])
        counts, samples = stored.get('parser_counts'), stored.get('ocr_samples_ms')
        if isinstance(counts, dict):
            self.audit_counts.update({k: v for k, v in counts.items() if isinstance(v, int)})
        if isinstance(samples, list):
            self.ocr_samples = [v for v in samples if number(v)]

    def is_combat_event(self, line: str) -> bool:
        """Side-effect free check used to track which screen rows were counted.

        The same rows are asked about on every reading, so answers are kept.
        """
        config, known = self._combat_lines
        if config is not self.config or len(known) > 5000:
            config, known = self._combat_lines = self.config, {}
        if line not in known:
            try:
                known[line] = bool(interpret_line(line, config, timestamp=0.0).events)
            except Exception:
                known[line] = False
        return known[line]

    def is_whole_result(self, line: str) -> bool:
        """Also of someone outside the party, who can be recovered later."""
        if self.is_combat_event(line):
            return True
        try:
            return interpret_line(line, self.config, timestamp=0.0).reason == 'unconfigured_actor'
        except Exception:
            return False

    def is_known_line(self, line: str) -> bool:
        return self.is_combat_event(line) or self.moment_reader.read(line, 0.0) is not None

    def is_legible(self, row: str) -> bool:
        """A row that is understood, or that would be with the rest of its message."""
        return self.is_known_line(row) or any(
            self.is_combat_event(f'{before}{row}{after}') for before, after in WRAPPED)

    def mark_atypical(self, e: Event) -> Event:
        if not self.amounts.is_atypical(e.kind, e.source, e.ability, e.amount):
            return e
        self.audit_counts['suspect_amount'] += 1
        return replace(e, confidence='suspect_amount',
                       corrections='; '.join(x for x in (e.corrections, 'unusual amount') if x))

    def save_events(self) -> bool:
        """Write accepted events. On failure keep them in memory and retry later."""
        if not self.unsaved_events:
            return True
        try:
            self.stats.add_many(self.unsaved_events)
        except (sqlite3.Error, OSError) as exc:
            self.note_error(f'{len(self.unsaved_events)} events not saved', exc)
            return False
        except Exception as exc:
            # Not a storage problem: isolate the event that cannot be stored.
            self.note_error('Batch of events refused', exc)
            batch, self.unsaved_events = self.unsaved_events, []
            for event in batch:
                try:
                    self.stats.add(event)
                except sqlite3.Error:
                    self.unsaved_events.append(event)
                except Exception as single:
                    self.note_error(f'Event rejected {event.raw!r}', single)
            return not self.unsaved_events
        self.unsaved_events = []
        return True

    def note_error(self, what: str, exc: BaseException):
        """Log and count a contained failure; repeated ones are logged once."""
        self.error_count += 1
        message = f'{what}: {type(exc).__name__}: {exc}'
        if message != self.last_error:
            log.error(message, exc_info=(type(exc), exc, exc.__traceback__))
        self.last_error = message

    def on_ui_error(self, exc_type, exc, tb):
        self.note_error('Interface error', exc)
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

    def set_opacity(self):
        if self.overlay:
            self.overlay.refresh_style()

    def window_visible(self) -> bool:
        return self.root.state() not in ('iconic', 'withdrawn')

    def render(self):
        """One path for the main window and the overlay, and only for what is on screen."""
        if not hasattr(self, 'main_ui'):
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

    def read_by_text(self) -> dict:
        return {TITLES[window]: dict(zip(('letters', 'tesseract', 'size'), counts)) for window, counts in self.read_by.items()}

    def reader_text(self) -> str:
        """How much each window was read with the letters of the game, since the reading started."""
        parts = [f'{TITLES[window]} {letters} of {letters + tesseract} (size {size:.2f})' if size else
                 f'{TITLES[window]} none of {tesseract}' for window, (letters, tesseract, size) in sorted(self.read_by.items())]
        return f'Rows read with the letters of the game: {", ".join(parts) or "not started"}'

    def diagnostic_text(self) -> str:
        samples = sorted(self.ocr_samples)
        p95 = samples[min(len(samples) - 1, int(len(samples) * 0.95))] if samples else 0
        return (f'Events: {self.stats.event_count} | Captures: {self.frames} | Readings: {self.ocr_calls} | '
                f'Unchanged: {self.skipped_unchanged}\n'
                f'Reading mean/p95: {self.avg_ocr_ms:.0f}/{p95:.0f} ms | '
                f'Capture: {self.avg_capture_ms:.1f} ms | Preparation: {self.avg_preparation_ms:.1f} ms\n'
                f'{self.reader_text()}\n'
                f'Lost continuity: {self.reconciler.uncertain_frames}, party {self.party_reconciler.uncertain_frames} | '
                f'Queue: {self.pending_frames} | Captures dropped: {self.dropped_frames} | '
                f'Wait in queue: {self.queue_wait_ms:.0f} ms\n'
                f'Interpret and save: {self.avg_parse_ms:.1f} ms | State: {self.capture_quality()[0]} | '
                f'Delay to the screen: {self.last_frame_age_ms:.0f} ms\n'
                f'Outcomes: {dict(self.audit_counts)}\n'
                f'Rereadings ignored: {self.reconciler.rereads_ignored} | Contained errors: {self.error_count}'
                f'{" | Last: " + self.last_error[:120] if self.last_error else ""}\n'
                f'Session: {DB_FILE}\n'
                f'Combat lines not recognised: {len(self.stats.invalid)}\n'
                + '\n'.join('  ? ' + line[:135] for line in [*self.stats.invalid[-3:], *list(self.unread_lines)[-5:]]))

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
            self.write_csv(path, stats, events, moments, rejected)
        except OSError as exc:
            messagebox.showerror(title, f'The file could not be written. If it is open in another program, '
                                 f'close it and try again.\n\n{exc}')
            return
        self.status.set(f'Session exported: {path}')

    @staticmethod
    def write_csv(path, stats, events, moments, rejected):
        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f, delimiter=';')
            writer.writerow(['timestamp_utc_epoch', 'source', 'owner', 'kind', 'amount', 'ability', 'target', 'school', 'inferred_target', 'raw', 'source_raw', 'target_raw', 'confidence', 'normalized', 'corrections', 'pet', 'attribution', 'window'])
            for e in events:
                # Single attribution path shared with the ranking, including
                # raw names from migrated sessions and pet ownership.
                owner, pet = stats.attribute_event(e)
                writer.writerow([e.timestamp, e.source, owner or '', e.kind, e.amount,
                                 e.ability, e.target, e.school, e.inferred_target, e.raw, e.source_raw, e.target_raw,
                                 e.confidence, e.normalized, e.corrections, pet or '', e.attribution, e.window])
            # Without an amount, but needed to check the reading against the game.
            blank = [''] * 4
            for m in moments:
                writer.writerow([m.timestamp, m.actor, '', m.kind, '', m.ability, m.target, '', '', m.raw, '', '',
                                 m.certainty, *blank, m.window])
            for _, at, line, reason, window in rejected:
                writer.writerow([at, '', '', 'unread', '', '', '', '', '', line, '', '', reason, *blank, window])

    def export_diagnostic(self):
        """Export in-memory OCR stages only on request, without recording game files."""
        path = filedialog.asksaveasfilename(defaultextension='.json',
             initialfile='mnm_report_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '.json',
             filetypes=[('JSON', '*.json')])
        if not path: return
        self.save_record()
        payload = {'version': APP_VERSION, 'ocr_strategy': 'letters of the game, then Tesseract',
                   'read_by': self.read_by_text(),
                   'totals': self.get_report(),
                   'metrics': {'screenshots': self.frames, 'ocr_calls': self.ocr_calls,
                   'roi_scans': self.roi_scans, 'full_scans': self.full_scans,
                   'dropped': self.dropped_frames, 'uncertain': self.reconciler.uncertain_frames},
                   'rereads_ignored': self.reconciler.rereads_ignored,
                   'errors': {'count': self.error_count, 'last': self.last_error},
                   'parser_counts': dict(self.audit_counts),
                   'rejected_lines': [{'timestamp': t, 'line': line, 'reason': reason, 'window': window}
                                      for _, t, line, reason, window in self.stats.rejected()],
                   'moments': [{k: v for k, v in vars(m).items() if k != 'alternatives'} for m in self.stats.moments()],
                   'windows': {'personal' if self.party_region else 'combined': self.region, 'party': self.party_region},
                   'party_window': {name: getattr(self.party_reconciler, name) for name in Reconciler.COUNTERS},
                   'parser_rejected_samples': list(self.audit_samples),
                   'frames': list(self.raw_debug)}
        Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
        self.status.set(f'Report saved: {path}')

    def clear_party_region(self):
        """Back to a single window with everything."""
        if not self.stop_worker(wait=True):
            return
        self.clock.pause(time.time())
        self.party_region = None
        self.save_preferences()
        self.show_regions()
        self.status.set('The party window is no longer used. Press Start tracking to continue.')

    def show_regions(self):
        self.main_ui.refresh_regions()
        self.render()

    def warn_if_covered(self):
        """The capture reads the screen, so anything on top of a window hides its text."""
        names = [TITLES[w].lower() for w in (self.overlay.covering() if self.overlay else ())]
        if names:
            self.status.set(f'The overlay covers the {" and the ".join(names)}, so that text cannot be read. '
                            'Drag the overlay somewhere else.')

    def regions(self) -> dict[str, dict]:
        """Reading areas by window, for capture and for the overlay layout."""
        found = {PERSONAL if self.party_region else COMBINED: self.region, PARTY: self.party_region}
        return {window: region for window, region in found.items() if region}

    def areas(self) -> dict[str, dict]:
        """Every part of the screen that is read, chat or not."""
        return {**self.regions(), **self.frame_regions}

    def clear_frame_region(self, kind):
        go_on = self.capturing
        if not self.stop_worker(wait=True):
            return
        self.clock.pause(time.time())
        self.frame_regions.pop(kind, None)
        self.targets.clear()
        self.absent.clear()
        self.members_state = 0, 0
        self.finder.set_listed({})
        self.save_preferences()
        self.show_regions()
        if go_on:
            self.start_live()
        self.status.set(f'{TITLES[kind]} is no longer used.')

    def try_frame(self, kind) -> str:
        """What can be read there now, in words, so the user knows whether the box is right."""
        engine = Engine(self.tesseract.get().strip().strip('"'), OCR_TIMEOUT_S)
        try:
            from mss import mss
            frames, image = Frames(kind, engine), None
            with mss() as capture:
                image = self.grab(capture, self.frame_regions[kind])
            if kind == TARGET:
                name = frames.target(image)[0]
                return f'Target saved. It reads: {spelled(name)}.' if name else (
                    'Target saved. No enemy is selected there now; select one and choose the area again to check it.')
            for _ in range(9):
                party = frames.members(image)
            self.follow_members(party, time.time())
            found, unread = self.finder.listed if party.names else {}, party.unread
            missing = f' {unread} more could not be read.' if unread else ''
            return f'Party list saved. It reads: {", ".join(found)}.{missing}' if found else (
                'Party list saved, but the names could not be read.' if unread else
                'Party list saved. No party there now; your group is filled when you are in one.')
        except Exception as exc:
            self.note_error('Area not checked', exc)
            return f'{TITLES[kind]} saved.'
        finally:
            engine.close()

    @staticmethod
    def grab(capture, region):
        from PIL import Image
        shot = capture.grab(region)
        return Image.frombytes('RGB', shot.size, shot.bgra, 'raw', 'BGRX')

    def select_region(self, window=COMBINED):
        self.main_ui.keep_typed()
        go_on = self.capturing and window in (TARGET, MEMBERS)
        if not self.stop_worker(wait=True):
            messagebox.showerror('Choose area', 'Still finishing the last lines. Try again in a moment.')
            return
        self.clock.pause(time.time())
        was_hidden = self.overlay is None or self.overlay.hidden
        if not was_hidden:
            self.overlay.set_hidden(True)
        self.root.withdraw()
        win = tk.Toplevel(self.root)
        win.attributes('-fullscreen', True)
        win.attributes('-topmost', True)
        win.attributes('-alpha', 0.30)
        win.configure(bg='black')
        canvas = tk.Canvas(win, bg='black', highlightthickness=0, cursor='cross')
        canvas.pack(fill='both', expand=True)
        canvas.create_text(win.winfo_screenwidth() // 2, 80, fill='white', font=ui_theme.font(28),
                           text=HOW_TO_DRAG.get(window) or f'Drag a box around the text of the {TITLES[window].lower()}, without its scroll bar. Esc cancels.')
        start = [0, 0]
        box = [None]
        middle = []
        def press(ev):
            start[:] = [ev.x, ev.y]
            box[0] = canvas.create_rectangle(ev.x, ev.y, ev.x, ev.y, outline=ui_theme.ACCENT, width=3)
        def move(ev):
            if box[0]: canvas.coords(box[0], start[0], start[1], ev.x, ev.y)
        def release(ev):
            ox, oy = win.winfo_rootx(), win.winfo_rooty()
            left = min(start[0], ev.x) + ox
            top = min(start[1], ev.y) + oy
            width, height = abs(start[0] - ev.x), abs(start[1] - ev.y)
            if width >= 80 and height >= (20 if window in (TARGET, MEMBERS) else 40):
                region = {'left': left, 'top': top, 'width': width, 'height': height}
                if window in (TARGET, MEMBERS):
                    self.frame_regions[window] = region
                elif window == PARTY:
                    self.party_region = region
                else:
                    self.region = region
                middle[:] = [left + width // 2, top + height // 2]
                self.region_needs_review = False
                self.parked_frames.pop(window, None)
                self.show_regions()
                self.status.set(f'{TITLES[window]} saved. Check the text to be sure that all of it is inside.')
            else:
                self.status.set('That box is too small. Drag from one corner to the opposite one.')
            cleanup()
        def cleanup(_=None):
            win.destroy()
            self.root.update_idletasks()
            if middle and window in (TARGET, MEMBERS):
                self.root.update()
                time.sleep(0.2)  # until the screen shows the game again
                self.status.set(self.try_frame(window))
            if middle:  # our windows are out of the way: what is there is the game
                self.prefs['game_exe'] = native.program_at(*middle) or self.prefs['game_exe']
                self.save_preferences()
            if not was_hidden:
                self.overlay.set_hidden(False)
            self.root.deiconify()
            self.root.lift()
            if go_on:  # these areas change nothing in what is counted
                read = self.status.get()
                if self.start_live() and middle:
                    self.status.set(read)
        canvas.bind('<ButtonPress-1>', press)
        canvas.bind('<B1-Motion>', move)
        canvas.bind('<ButtonRelease-1>', release)
        win.bind('<Escape>', cleanup)
        win.focus_force()

    def check_ocr(self):
        try:
            import pytesseract
            exe = self.tesseract.get().strip().strip('"')
            if exe: pytesseract.pytesseract.tesseract_cmd = exe
            return str(pytesseract.get_tesseract_version())
        except Exception as exc:
            messagebox.showerror('Text reader',
                                 f'The text reader (Tesseract) was not found. Install the app again, or choose tesseract.exe in Settings, Advanced.\n\n{exc}')
            return None

    def clear_metrics(self):
        self.frames = self.ocr_calls = self.skipped_unchanged = 0
        self.avg_ocr_ms = self.avg_capture_ms = self.avg_preparation_ms = self.avg_parse_ms = 0.0
        self.ocr_samples.clear()
        self.dropped_frames = 0
        self.queue_wait_ms = 0.0
        self.pending_frames = 0
        self.raw_debug.clear()
        self.audit_counts.clear()
        self.audit_samples.clear()
        self.roi_scans = self.full_scans = 0
        self.last_frame_age_ms = 0.0
        self.last_drop_at = None
        self.error_count = 0
        self.last_error = ''

    def stop_worker(self, wait=False):
        """Stop producer+consumer before changing session identity or baseline."""
        self.stop_signal.set()
        if wait:
            for thread in self.workers:
                if thread.is_alive() and thread is not threading.current_thread():
                    thread.join(timeout=OCR_TIMEOUT_S + 2)
            if any(t.is_alive() for t in self.workers):
                self.status.set('Still finishing the last lines. Try again in a moment.')
                return False
            # Consume the last completed OCR scans before archiving.
            while True:
                try:
                    item = self.msg_queue.get_nowait()
                except queue.Empty:
                    break
                if item[-1] == self.generation and item[0] == 'scan':
                    self.process_scan_safely(item)
        # Normally empty: the OCR worker finishes the queue before stopping.
        # Anything left could not be read; record it explicitly as unprocessed.
        for pending in self.frame_queues:
            self.dropped_frames += pending.qsize()
            if pending.qsize():
                self.last_drop_at = time.time()
            while not pending.empty():
                try: pending.get_nowait()
                except queue.Empty: break
        self.frame_queues = []
        self.workers = []
        self.running_windows.clear()
        self.generation += 1
        self.capturing = False
        self.stop_recording()
        return True

    def start_recording(self):
        """Only while reading, and only if the user turned it on in Settings."""
        self.stop_recording()
        if not self.prefs['record_images']:
            return
        try:
            self.recorder = Recorder(RECORDINGS, {'version': APP_VERSION, 'windows': self.regions(),
                                                  'party': self.config.to_dict()},
                                     on_end=lambda exc: self.msg_queue.put(
                                         ('worker_warning', 'Recording stopped', exc, self.generation)))
        except OSError as exc:
            self.note_error('Recording not started', exc)

    def stop_recording(self):
        if self.recorder:
            self.recorder.close()
            self.recorder = None

    def open_recordings(self):
        try:
            RECORDINGS.mkdir(parents=True, exist_ok=True)
            os.startfile(str(RECORDINGS))
        except (OSError, AttributeError) as exc:
            messagebox.showinfo('Recordings', f'The recordings are in:\n{RECORDINGS}\n\n{exc}')

    def toggle_live(self):
        self.toggle_run()

    def start_live(self, resume=True):
        if self.capturing:
            return True
        self.main_ui.keep_typed()
        if not self.region:
            self.ask_for_setup()
            return False
        if not self.check_ocr():
            return False
        if not self.stop_worker(wait=True):
            return False
        self.start_recording()
        self.reconciler.restart() # Do not recount old text on resume.
        self.party_reconciler.restart()
        self.reading_gap()
        self.window_health = {}
        self.stop_signal=threading.Event()
        self.capturing=True
        self.stopped_by = ''
        self.last_ocr_wall=None
        self.last_reconcile_state='baseline'
        # One capture and one OCR thread per window, so a burst in the party
        # window never delays the personal one. Within a window, order is kept.
        for window, region in self.regions().items():
            # Keep OCR close to live capture instead of processing a long stale queue.
            # Any overflow is observable; skipped screenshots are not equated with lost attacks.
            frames=queue.Queue(maxsize=3)
            self.frame_queues.append(frames)
            self.running_windows.add(window)
            self.workers += [
                threading.Thread(target=self.live_capture_loop, daemon=True,
                    args=(self.stop_signal,self.generation,dict(region),frames,window)),
                threading.Thread(target=self.live_ocr_loop, daemon=True,
                    args=(self.stop_signal,self.generation,self.tesseract.get(),AUTO_PROFILE,frames,False,window))]
        if self.frame_regions:
            self.workers.append(threading.Thread(target=self.live_frames_loop, daemon=True, args=(
                self.stop_signal, self.generation, self.tesseract.get(), {k: dict(r) for k, r in self.frame_regions.items()})))
        for thread in self.workers:
            thread.start()
        if resume:
            self.clock.resume(time.time())
        self.clock.save(CLOCK_FILE)
        self.save_preferences()
        self.show_overlay()
        self.status.set('Tracking. Only what happens from now on counts.')
        self.root.after(400, self.warn_if_covered)  # once the overlay is on screen
        return True

    def live_frames_loop(self, stop, generation, exe, regions):
        """The target and the party list. They are an extra: a failure here never stops the counting."""
        engine = Engine(exe.strip().strip('"'), OCR_TIMEOUT_S)
        frames, due, failures = {kind: Frames(kind, engine) for kind in regions}, dict.fromkeys(regions, 0.0), 0
        try:
            from mss import mss
            while not stop.is_set() and failures < MAX_CAPTURE_FAILURES:
                try:
                    with mss() as capture:
                        while not stop.is_set():
                            for kind, region in regions.items():
                                if time.monotonic() < due[kind]:
                                    continue
                                due[kind] = time.monotonic() + (TARGET_EVERY_S if kind == TARGET else MEMBERS_EVERY_S)
                                at, image = time.time(), self.grab(capture, region)
                                found = frames[kind].target(image) if kind == TARGET else frames[kind].members(image)
                                self.msg_queue.put((kind, found, at, generation))
                            failures = 0
                            stop.wait(0.05 if TARGET in regions else 0.25)
                except Exception as exc:
                    failures += 1
                    if failures in (1, MAX_CAPTURE_FAILURES):
                        self.msg_queue.put(('worker_warning', 'Target or party list not read', exc, generation))
                    stop.wait(0.5)
        except Exception as exc:
            self.msg_queue.put(('worker_warning', 'Target or party list not read', exc, generation))
        finally:
            engine.close()

    def follow_target(self, found, at):
        name, health, scaled = found
        if name:
            enemies = {t.target for t in self.timers.active(time.time())} | set(self.personal.taken) | self.enemies_hit
            name = spelled(name, enemies)
            friend = name.casefold() in {n.casefold() for n in (*self.config.members, *self.config.pets)}
            # Another player, or a merchant, has one name and no article. An enemy like that shows once it is fought.
            if friend or name not in enemies and ' ' not in name:
                name = ''
        if scaled:
            self.targets.clear()  # the healths seen so far were measured with a shorter bar
        self.target_read = name
        self.targets.look(name, health, at)

    def name_in_chat(self, name: str) -> str:
        """The chat writes names exactly; in the party list some letters touch each other."""
        if self.finder.spellings.get(name, {}).get(name) or self.finder.results[name]:
            return name
        heard = {n for n, times in self.finder.results.items() if times >= 2} | set(self.finder.slain) | set(self.config.members)
        for known in (heard, set(self.roster.names)):
            same = [n for n in known if n != name and drawn(n) == drawn(name)]
            if len(same) == 1:
                return same[0]
        return unique_name_match(name, [n for n in heard if n != name]) or name

    def follow_members(self, seen: PartyList, at: float):
        """The group follows the party list of the game: who joins, who leaves and who is swapped."""
        names, spelling, unread = {}, {}, seen.unread
        for read, class_name in seen.names.items():
            name = self.config.resolve(read) or read
            better = self.name_in_chat(name)
            if better != name and name in self.config.players and better not in self.config.members:
                self.correct_spelling(name, better)
                self.offer_recovery([better], ask=False)
            spelling[read] = better
            names[better] = class_name or self.finder.listed.get(better, '')
        if (len(names), unread) != self.members_state:
            self.members_state = len(names), unread
            self.main_ui.pages['group'].refresh()
        if not names:
            self.absent.clear()  # another program in front, a loading screen, or no party: nothing to go by
            return
        self.kept_out &= {n.casefold() for n in names}
        self.added_by_hand -= set(names)  # from now on the list decides
        if unread:
            self.absent.clear()  # the one missing can be the one not read
        else:
            self.absent = {p: self.absent.get(p, at) for p in self.config.players if p not in names}
        pets = {spelling[owner]: readings for owner, readings in seen.pets.items()}
        self.finder.set_listed(names, pets)
        self.fill_group(names, at)
        self.fill_pets(pets)

    def fill_pets(self, pets: dict[str, list[str]]):
        """A pet under its owner in the party list is the name in the chat that looks most like it."""
        config, finder = self.config, self.finder
        for owner, readings in pets.items():
            if owner not in config.members or any(likeness(readings, p) >= PET_LIKENESS for p, o in config.pets.items() if o == owner):
                continue
            likely = sorted(((likeness(readings, n), n) for n, times in finder.results.items() if times >= 2 and n not in finder.listed
                             and not finder.slain[n] and not config.resolve(n) and n not in self.pets_filled), reverse=True)
            if likely and likely[0][0] >= PET_LIKENESS and (len(likely) == 1 or likely[0][0] - likely[1][0] >= 0.15):
                pet = likely[0][1]
                self.pets_filled.add(pet)  # once: removing it by hand is respected
                self.change_group([pet], pets={**config.pets, pet: owner})
                return  # the others with the new group, next time

    def fill_group(self, names: dict[str, str], at: float):
        config = self.config
        if config.player_name in (PLACEHOLDER, OLD_PLACEHOLDER):
            return  # one of the names is the user's, and it is not known which
        known = {n.casefold() for n in (*config.members, *config.pets)} | self.kept_out
        joined = [n for n in names if n.casefold() not in known]
        gone = {p for p, since in self.absent.items() if at - since >= LEFT_PARTY_S and p not in self.added_by_hand}
        players = [p for p in config.players if p not in gone]
        for p in [p for p in players if p not in names]:  # a full party: the places are of those in the list
            if joined and len(players) + 1 + len(joined) > MAX_PARTY:
                players.remove(p)
        joined = joined[:MAX_PARTY - 1 - len(players)]
        gone = [p for p in config.players if p not in players]
        classes = {**{n: c for n, c in names.items() if c and (n in joined or n in config.members)}, **config.classes}
        if not joined and not gone and classes == config.classes:
            return
        pets = dict(config.pets)
        for p in gone:
            self.pets_away[p] = {pet: owner for pet, owner in pets.items() if owner == p}
            pets = {pet: owner for pet, owner in pets.items() if owner != p}
        for p in joined:
            pets.update({pet: owner for pet, owner in self.pets_away.pop(p, {}).items() if pet not in pets})
        changed = dict(players=[*players, *joined], pets=pets, classes=classes)
        if joined:
            self.change_group(joined, **changed)
        else:
            self.save_group(PartyConfig.from_dict({**config.to_dict(), **changed}))
            self.refresh_party_list()
            self.render()
        changes = [f'{", ".join(who)} {what}' for who, what in ((joined, 'joined'), (gone, 'left')) if who]
        if changes:
            self.status.set(f'Party: {"; ".join(changes)}.')

    def live_capture_loop(self, stop, generation, region, frames, window=COMBINED):
        """Capture independently of Tesseract, preserving changed frames in order.

        The 8 Hz capture does not mean OCR can process 8 images/sec. Overflow
        is reported explicitly; it must not silently invent event completeness.
        """
        try:
            from mss import mss
            from PIL import Image
            detector = FrameChangeDetector()
            failures = 0
            while not stop.is_set():
                try:
                    # A new MSS handle after each failure: screen handles become
                    # invalid after a lock screen or a resolution change.
                    with mss() as capture:
                        while not stop.is_set():
                            start = time.perf_counter()
                            shot = capture.grab(region)
                            failures = 0
                            pil = Image.frombytes('RGB', shot.size, shot.bgra, 'raw', 'BGRX')
                            capture_ms = (time.perf_counter() - start) * 1000
                            self.queue_frame(pil, capture_ms, detector, frames, generation, window)
                            stop.wait(max(0.02, 0.125 - (time.perf_counter() - start)))
                except Exception as exc:
                    failures += 1
                    if failures >= MAX_CAPTURE_FAILURES:
                        raise
                    if failures == 1:
                        self.msg_queue.put(('worker_warning', 'Screen capture failed', exc, generation))
                    stop.wait(0.5)
        except Exception as exc:
            self.msg_queue.put(('error', f'Capture: {exc}', generation))

    def queue_frame(self, pil, capture_ms, detector, frames, generation, window=COMBINED):
        changed, check_ms, ratio = detector.check(pil)
        dropped = 0
        # A line that stops moving would be read only once. More looks at the same
        # screen, spaced out, let it be confirmed or corrected. They cost nothing
        # once every row is confirmed.
        now = time.perf_counter()
        if changed:
            detector.rereads, detector.reread_at = MAX_REREADS, now + REREAD_EVERY_S
        again = not changed and detector.rereads > 0 and now >= detector.reread_at and frames.empty()
        if again:
            detector.rereads -= 1
            detector.reread_at = now + REREAD_EVERY_S
        if changed or again:
            item = (pil, time.time(), capture_ms, check_ms, ratio, time.perf_counter())
            try:
                frames.put_nowait(item)
            except queue.Full:
                # Prefer the most recent visual states, but report the lost one.
                try:
                    frames.get_nowait()
                    dropped = 1
                except queue.Empty:
                    pass  # the OCR thread has just made room
                frames.put_nowait(item)
        self.msg_queue.put(('capture', changed, capture_ms, dropped, frames.qsize(), window, generation))

    def live_ocr_loop(self, stop, generation, exe, profile, frames, incremental, window=COMBINED):
        """Single OCR consumer per window, so frames are interpreted in capture order."""
        reader = None
        try:
            reader = OCRReader(exe, profile, detect_unchanged=False, incremental=incremental, reuse_rows=True,
                               legible=self.is_legible, letters=Letters())
            failures = 0
            # After a stop, finish the last screenshots already taken: they hold
            # the final attacks before the pause.
            while not (stop.is_set() and frames.empty()):
                try:
                    image, timestamp, capture_ms, check_ms, ratio, queued_at = frames.get(timeout=0.2)
                except queue.Empty:
                    continue
                wait_ms = (time.perf_counter() - queued_at) * 1000
                try:
                    result = reader.scan(image, capture_ms=capture_ms)
                except Exception as exc:
                    failures += 1
                    if failures >= MAX_OCR_FAILURES:
                        raise
                    if stop.is_set():
                        break  # do not make a pause wait for a hung Tesseract
                    self.msg_queue.put(('worker_warning', 'A reading failed', exc, generation))
                    continue
                failures = 0
                if reader.memory.whole:
                    # Rows cannot be told apart, so every look costs a full reading:
                    # rest as long as it took and go on with the latest screenshot.
                    stop.wait(min(2.0, result.tesseract_ms / 1000))
                    skipped = 0
                    while frames.qsize() > 1:
                        frames.get_nowait()
                        skipped += 1
                    if skipped:
                        self.msg_queue.put(('skipped', skipped, generation))
                recorder = self.recorder
                if recorder:
                    recorder.add(window, timestamp, image if ratio >= reader.detector.threshold else None, result.lines)
                if result.lines is None:
                    self.msg_queue.put(('unchanged', window, generation))
                    continue
                self.read_by[window] = reader.memory.read_by
                result.check_ms = check_ms
                result.changed_pixels = ratio
                self.msg_queue.put(('scan', result, timestamp, wait_ms, window, generation))
        except Exception as exc:
            self.msg_queue.put(('error', f'OCR: {exc}', generation))
        finally:
            if reader is not None:
                reader.close()
            self.msg_queue.put(('stopped', window, generation))

    def process_scan_safely(self, item):
        try:
            self.process_scan(item[1], item[2], item[3], item[4])
        except Exception as exc:
            self.note_error('Reading ignored', exc)

    def note_health(self, window, **values):
        """With two windows the indicators show the worse of them."""
        self.window_health.setdefault(window, {}).update(values)
        both = self.window_health.values()
        for name in values:
            seen = [h[name] for h in both if name in h]
            if name == 'last_reconcile_state':
                worse = next((v for v in seen if v.startswith(('uncertain', 'rebaseline', 'scrolled'))), values[name])
            else:
                worse = min(seen) if name == 'last_ocr_wall' else max(seen)
            setattr(self, name, worse)

    def process_scan(self, scan, timestamp, wait_ms, window=COMBINED):
        reconciler = self.party_reconciler if window == PARTY else self.reconciler
        self.queue_wait_ms += (wait_ms - self.queue_wait_ms) / (self.ocr_calls + 1)
        self.note_health(window, last_frame_age_ms=max(0.0, (time.time()-timestamp)*1000),
                         last_ocr_wall=time.time())
        lines = join_wrapped(scan.lines or [], self.is_whole_result,
                             lambda line: self.is_whole_result(line) or self.is_known_line(line))
        latency_ms = scan.tesseract_ms
        prep_ms = scan.preparation_ms
        self.ocr_calls += 1
        self.avg_ocr_ms += (latency_ms - self.avg_ocr_ms) / self.ocr_calls
        self.avg_preparation_ms += (prep_ms - self.avg_preparation_ms) / self.ocr_calls
        self.ocr_samples.append(latency_ms)
        if len(self.ocr_samples) > 300:
            self.ocr_samples.pop(0)
        t0 = time.perf_counter()
        if scan.is_delta:
            new_lines, quality = reconciler.feed_delta(lines, scan.scroll_px)
            self.roi_scans += 1
        else:
            new_lines, quality = reconciler.feed(lines, scan.exact)
            self.full_scans += 1
        self.note_health(window, last_reconcile_state=quality)
        if window != PARTY and quality in ('uncertain-no-overlap', 'rebaseline-after-loss'):
            self.reading_gap()
        decisions = []
        conflicts = list(reconciler.conflicts)
        count = self.ingest_lines(new_lines, timestamp=timestamp, diagnostics=decisions, window=window,
                                  exact=scan.exact)
        if window != PARTY and quality == 'returned' and new_lines:
            self.reading_gap()  # these lines came while another tab was open
        for counted, reading in conflicts:
            self.audit_counts['uncertain_amount'] += 1
            try:
                self.stats.flag_amount(counted, reading)
            except sqlite3.Error as exc:
                self.note_error('Rereading not flagged', exc)
        for counted, better in reconciler.corrections:
            self.correct_amount(counted, better)
        # Includes baseline, rejected and uncertain OCR lines so the stage
        # that lost a skill can be identified after the session.
        self.raw_debug.append({'timestamp': timestamp, 'window': window, 'state': quality,
            'ocr_ms': latency_ms, 'strategy': ('roi' if scan.is_delta else 'full'),
            'scroll_px': scan.scroll_px, 'ocr_raw_lines': lines,
            'new_lines': new_lines, 'conflicts': conflicts,
            'corrected': list(reconciler.corrections), 'decisions': decisions})
        duration_ms = (time.perf_counter() - t0) * 1000
        self.avg_parse_ms += (duration_ms - self.avg_parse_ms) / self.ocr_calls
        if count:
            self.pending_redraw = True
            self.status.set(f'Tracking. {fmt_number(self.stats.event_count)} results in this session.')
        elif quality == 'uncertain-no-overlap':
            self.status.set('The chat moved too fast to follow. Some lines may be missing.')

    def correct_amount(self, counted: str, better: str):
        """Most readings of a line on screen show another amount."""
        events = interpret_line(better, self.config, timestamp=0.0).events
        if len(events) != 1 or not self.save_events():
            return
        try:
            before = self.stats.correct_amount(counted, events[0].amount, better)
        except sqlite3.Error as exc:
            self.note_error('Amount not corrected', exc)
            return
        if before:
            self.personal.correct(before, *self.stats.attribute_event(before), events[0].amount)
            self.audit_counts['corrected_amount'] += 1
            self.pending_redraw = True

    def poll(self):
        """Periodic UI tick. The next one is ALWAYS scheduled, whatever fails."""
        if self._closing:
            return
        try:
            for task in (self.drain_messages, self.save_events, self.refresh_if_due, self.run_shortcuts,
                         self.look_for_party, self.follow_game, self.save_state_if_due, self.updater.poll):
                try:
                    task()
                except Exception as exc:
                    self.note_error(f'Failure in {task.__name__}', exc)
        finally:
            if not self._closing:
                self.poll_job = self.root.after(100, self.poll)

    def drain_messages(self):
        processed = 0
        while processed < 50:
            try: item = self.msg_queue.get_nowait()
            except queue.Empty: break
            processed += 1
            kind = item[0]
            if item[-1] != self.generation:
                continue
            if kind == 'error':
                self.stop_signal.set()
                self.capturing = False
                self.stopped_by = item[1]
                self.clock.pause(time.time())
                self.status.set('Tracking stopped because of a problem. Press Start tracking to try again.')
                log.error('Capture ended: %s', item[1])
            elif kind == 'worker_warning':
                self.note_error(item[1], item[2])
                self.status.set(f'{item[1]}. Trying again.')
            elif kind == 'stopped':
                self.running_windows.discard(item[1])
                if not self.running_windows:
                    self.capturing = False
                    self.clock.pause(time.time())
            elif kind == 'skipped':
                self.dropped_frames += item[1]
            elif kind == 'unchanged':
                self.note_health(item[1], last_ocr_wall=time.time(), last_frame_age_ms=0.0)
            elif kind == 'capture':
                _, changed, capture_ms, dropped, pending, window, _generation = item
                self.frames += 1
                self.dropped_frames += dropped
                if dropped: self.last_drop_at = time.time()
                self.note_health(window, pending_frames=pending)
                self.avg_capture_ms += (capture_ms - self.avg_capture_ms) / self.frames
                if not changed:
                    self.skipped_unchanged += 1
                    if pending == 0 and self.last_ocr_wall:
                        self.note_health(window, last_ocr_wall=time.time())  # nothing new on screen is not stale data
            elif kind == 'scan':
                self.process_scan_safely(item)
            elif kind == TARGET:
                self.follow_target(item[1], item[2])
            elif kind == MEMBERS:
                self.follow_members(item[1], item[2])

    def refresh_if_due(self):
        # Show accepted combat events promptly; refresh idle diagnostics less often.
        elapsed = time.time() - self.last_render
        if (self.pending_redraw and elapsed >= 0.2) or elapsed >= 1.0:
            self.pending_redraw = False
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

    def save_record(self):
        """Technical record of the session; a failure never stops the counting."""
        try:
            self.save_rejected()
            if self.stats.event_count or self.ocr_calls:
                self.save_metrics()
        except sqlite3.Error as exc:
            self.note_error('Technical record not saved', exc)

    def close(self):
        if not self.stop_worker(wait=True):
            messagebox.showerror('Closing', 'Still finishing the last lines. Try again in a moment.')
            return
        if not self.save_events() and not messagebox.askyesno('Results not saved',
                f'{len(self.unsaved_events)} results could not be saved and will be lost if you close.\n\n'
                f'{self.last_error}\n\nClose anyway?'):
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
                self.note_error('Could not save on closing', exc)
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
