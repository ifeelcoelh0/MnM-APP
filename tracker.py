"""From the lines of the chat to the results of the session. No threads and no interface here.

It owns what the current session has counted: the results, the timers, the enemy
being fought and the lines that were not understood. `App` gives it each reading.
"""
from __future__ import annotations
from collections import deque
from dataclasses import replace
import re
import sqlite3
import time

from combat_context import AbilityBook, AmountMonitor
from durations import DurationBook
from engine import Event, PartyConfig, interpret_line
from game_frames import spelled
from health import LOST, Health
from moments import MomentReader, is_chatter
from personal import PersonalStats
from reconciler import Reconciler, join_wrapped
from targets import Targets
from timers import TimerBoard
from windows import COMBINED, PARTY, PERSONAL

# What may be missing before and after a row that is part of a longer message.
WRAPPED = (('', ' damage.'), ('', ' of damage.'), ('', ' points of damage.'),
           ('', ' Health.'), ('You hit a wolf ', ''), ('You hit a wolf for ', ''))


class Tracker:
    """`finder` gets the evidence of who is in the party; `alerts` and `say` tell the user."""
    def __init__(self, stats, catalog, abilities: AbilityBook, durations: DurationBook, finder, alerts, health: Health,
                 fight_idle: float, say=lambda text: None):
        self.stats, self.catalog, self.abilities, self.durations = stats, catalog, abilities, durations
        self.finder, self.alerts, self.health, self.say = finder, alerts, health, say
        self.config: PartyConfig = stats.config
        self.moment_reader = MomentReader(self.config, catalog)
        self.timers = TimerBoard(self.config, catalog, durations.of)
        self.targets = Targets()
        self.target_read = ''
        self.enemies_hit: set[str] = set()  # as the chat writes them
        # The main window (the personal one when there are two) and the party's.
        self.reconciler = Reconciler(countable=self.is_known_line)
        self.party_reconciler = Reconciler(countable=self.is_combat_event)
        self.amounts = AmountMonitor()
        self.personal = PersonalStats(self.config.player_name, fight_idle)
        self.unsaved_rejected: list[tuple[float, str, str, str]] = []
        self.unsaved_moments = []
        self.unsaved_events: list[Event] = []  # accepted, but SQLite refused them
        self.unread_lines = deque(maxlen=30)
        self.changed = False  # something new to show
        self._combat_lines = None, {}  # (configuration, {line: is it a result?})
        health.load(stats.get_info('metrics'), self.reconciler, self.party_reconciler)
        self.rebuild_personal()
        self._look_back()

    def _look_back(self):
        """What this session already knew about amounts and the party, after opening the app."""
        for e in self.stats.iter_events():
            self.amounts.is_atypical(e.kind, e.source, e.ability, e.amount)
            self._follow_spelling(e)
        for m in self.stats.moments():
            if m.kind == 'death':
                self.finder.add_slain(m.raw)
        for _, _, line, reason, _ in self.stats.rejected():
            if reason == 'unconfigured_actor':
                self.finder.add_line(line)

    def use_config(self, new: PartyConfig):
        """Past events keep the player credited at the time."""
        self.config = self.moment_reader.config = self.timers.config = self.stats.config = new
        if new.player_name != self.personal.player:
            self.rebuild_personal()

    def catalog_changed(self):
        self.moment_reader = MomentReader(self.config, self.catalog)

    def rebuild_personal(self):
        """Only at the start and when past credit changes; otherwise it is incremental."""
        self.personal.restart(self.config.player_name)
        for e in (*self.stats.iter_events(), *self.unsaved_events):
            self.personal.add_event(e, *self.stats.attribute_event(e))
        for m in (*self.stats.moments(), *self.unsaved_moments):
            self.personal.add_moment(m, self.is_mez(m))

    def is_mez(self, moment) -> bool:
        return moment.kind == 'effect_start' and any(a.category == 'mez' for a in self.catalog.find(moment.ability))

    # Start, pause and end
    def restart(self):
        """The reading starts or goes on: old text on the screen does not count again."""
        self.reconciler.restart()
        self.party_reconciler.restart()
        self.reading_gap()
        self.health.start()

    def reading_gap(self):
        self.timers.on_reading_gap()
        self.durations.forget_running()

    def settle_visible(self):
        """What is on screen now was counted in another way."""
        self.reconciler.settle_visible()
        self.party_reconciler.settle_visible()

    def clear(self):
        """After the session was saved in the history."""
        self.reconciler.reset()
        self.party_reconciler.reset()
        self.timers.clear()
        self.targets.clear()
        self.enemies_hit.clear()
        self.durations.forget_running()
        self.unread_lines.clear()
        self.rebuild_personal()
        self.abilities.begin_session()
        self.health.clear()

    @property
    def started(self) -> bool:
        return bool(self.stats.event_count or self.personal.moments)

    # Saving
    def save_events(self) -> bool:
        """Write accepted events. On failure keep them in memory and retry later."""
        if not self.unsaved_events:
            return True
        try:
            self.stats.add_many(self.unsaved_events)
        except (sqlite3.Error, OSError) as exc:
            self.health.note_error(f'{len(self.unsaved_events)} events not saved', exc)
            return False
        except Exception as exc:
            # Not a storage problem: isolate the event that cannot be stored.
            self.health.note_error('Batch of events refused', exc)
            batch, self.unsaved_events = self.unsaved_events, []
            for event in batch:
                try:
                    self.stats.add(event)
                except sqlite3.Error:
                    self.unsaved_events.append(event)
                except Exception as single:
                    self.health.note_error(f'Event rejected {event.raw!r}', single)
            return not self.unsaved_events
        self.unsaved_events = []
        return True

    def save_moments(self) -> bool:
        if self.unsaved_moments:
            try:
                self.stats.add_moments(self.unsaved_moments)
            except sqlite3.Error as exc:
                self.health.note_error('Combat moments not saved', exc)  # retried with the next ones
                return False
            self.unsaved_moments = []
        return True

    def save_rejected(self):
        if self.unsaved_rejected:
            self.stats.add_rejected(self.unsaved_rejected)
            self.unsaved_rejected = []

    # What a line is. The same rows are asked about on every reading, so answers are kept.
    def is_combat_event(self, line: str) -> bool:
        """Side-effect free check used to track which screen rows were counted."""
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

    # Readings
    def read_safely(self, scan, timestamp, wait_ms, window=COMBINED):
        try:
            self.read(scan, timestamp, wait_ms, window)
        except Exception as exc:
            self.health.note_error('Reading ignored', exc)

    def read(self, scan, timestamp, wait_ms, window=COMBINED):
        """One reading of a chat window: count what is new in it."""
        reconciler = self.party_reconciler if window == PARTY else self.reconciler
        self.health.read(window, scan, timestamp, wait_ms)
        lines = join_wrapped(scan.lines or [], self.is_whole_result,
                             lambda line: self.is_whole_result(line) or self.is_known_line(line))
        t0 = time.perf_counter()
        new_lines, quality = reconciler.feed(lines, scan.exact)
        self.health.note(window, last_reconcile_state=quality)
        if window != PARTY and quality in LOST:
            self.reading_gap()
        decisions = []
        conflicts = list(reconciler.conflicts)
        count = self.ingest_lines(new_lines, timestamp=timestamp, diagnostics=decisions, window=window,
                                  exact=scan.exact)
        if window != PARTY and quality == 'returned' and new_lines:
            self.reading_gap()  # these lines came while another tab was open
        for counted, reading in conflicts:
            self.health.outcomes['uncertain_amount'] += 1
            try:
                self.stats.flag_amount(counted, reading)
            except sqlite3.Error as exc:
                self.health.note_error('Rereading not flagged', exc)
        for counted, better in reconciler.corrections:
            self._correct_amount(counted, better)
        # Includes baseline, rejected and uncertain OCR lines so the stage
        # that lost a skill can be identified after the session.
        self.health.readings.append({'timestamp': timestamp, 'window': window, 'state': quality,
            'ocr_ms': scan.tesseract_ms, 'ocr_raw_lines': lines, 'new_lines': new_lines, 'conflicts': conflicts,
            'corrected': list(reconciler.corrections), 'decisions': decisions})
        self.health.interpreted((time.perf_counter() - t0) * 1000)
        if count:
            self.changed = True
            self.say(f'Tracking. {self.stats.event_count:,} results in this session.')
        elif quality == 'uncertain-no-overlap':
            self.say('The chat moved too fast to follow. Some lines may be missing.')

    def ingest_lines(self, lines: list[str], timestamp: float | None = None, diagnostics=None, window=COMBINED,
                     exact=False) -> int:
        """Count these lines; returns how many results they had."""
        counted = []
        for line in lines:
            try:
                decision = interpret_line(line, self.config, timestamp=timestamp, abilities=self.abilities)
            except Exception as exc:
                # One bad line must not discard the other lines of this scan.
                self.health.note_error(f'Line ignored {line!r}', exc)
                self.health.outcomes['error'] += 1
                self.health.samples.append({'line': line, 'reason': 'error', 'normalized': ''})
                continue
            events = [replace(e, window=window) for e in decision.events]
            parsed = [e if exact else self._mark_atypical(e) for e in events if self.stats.counts(e)]
            reason = decision.reason if parsed or not events else 'other_window'
            if reason == 'noncombat' and window != PARTY:
                moment = self.moment_reader.read(line, timestamp or time.time(), window, self.abilities)
                if moment:
                    reason = moment.kind
                    self.unsaved_moments.append(moment)
                    self._follow_moment(moment)
            self._show_to_finder(line, events, decision.reason, reason)
            for e in parsed:
                if e.kind == 'damage':
                    self._follow_damage(e)
            self.health.outcomes[reason] += 1
            if diagnostics is not None:
                diagnostics.append({'line': line, 'normalized': decision.normalized,
                    'reason': reason, 'corrections': decision.corrections,
                    'events': [{'source': e.source, 'kind': e.kind, 'amount': e.amount,
                                'ability': e.ability, 'target': e.target,
                                'confidence': e.confidence, 'corrections': e.corrections}
                               for e in parsed]})
            counted.extend(parsed)
            if not events and reason == decision.reason:  # not counted here or from the other window, nor a moment
                self._keep_uncounted(line, decision, timestamp or time.time(), window)
        for e in counted:
            self.personal.add_event(e, *self.stats.attribute_event(e))
        self.unsaved_events.extend(counted)
        self.save_events()
        self.save_moments()
        return len(counted)

    def _show_to_finder(self, line, events, understood, reason):
        for e in events:
            self._follow_spelling(e)
        if not events and understood == 'unconfigured_actor':
            self.finder.add_line(line)
        if reason in ('death', 'noncombat'):
            self.finder.add_slain(line)

    def _follow_spelling(self, e):
        name, read = (e.target, e.target_raw) if e.kind == 'incoming' else (e.source, e.source_raw)
        if read and read.casefold() not in ('you', 'your', 'yourself'):
            self.finder.add_spelling(name, read)

    def _keep_uncounted(self, line, decision, at, window):
        """The session keeps what was not counted, so that it can be seen and sometimes recovered."""
        health = self.health
        if decision.reason != 'noncombat':
            self.stats.unknown(line)
            self.unsaved_rejected.append((at, line, decision.reason, window))
            health.samples.append({'line': line, 'reason': decision.reason, 'normalized': decision.normalized})
        elif re.search(r'\bfor\s+\S*\d', line, re.I):
            # Looks like a result with an amount (e.g. 'for 40 Heaith').
            health.outcomes['unrecognized_amount'] += 1
            self.unsaved_rejected.append((at, line, 'unrecognized_amount', window))
        elif is_chatter(line):
            health.outcomes['chatter'] += 1
        elif window == PERSONAL:
            # The real formats are still unknown: keep them to learn from.
            self.unsaved_rejected.append((at, line, 'unread', window))
            self.unread_lines.append(line)

    def _mark_atypical(self, e: Event) -> Event:
        if not self.amounts.is_atypical(e.kind, e.source, e.ability, e.amount):
            return e
        self.health.outcomes['suspect_amount'] += 1
        return replace(e, confidence='suspect_amount',
                       corrections='; '.join(x for x in (e.corrections, 'unusual amount') if x))

    def _correct_amount(self, counted: str, better: str):
        """Most readings of a line on screen show another amount."""
        events = interpret_line(better, self.config, timestamp=0.0).events
        if len(events) != 1 or not self.save_events():
            return
        try:
            before = self.stats.correct_amount(counted, events[0].amount, better)
        except sqlite3.Error as exc:
            self.health.note_error('Amount not corrected', exc)
            return
        if before:
            self.personal.correct(before, *self.stats.attribute_event(before), events[0].amount)
            self.health.outcomes['corrected_amount'] += 1
            self.changed = True

    # The fight: timers, how long effects last, and which enemy is being fought
    def _follow_damage(self, e):
        self.timers.on_damage(e.target, e.timestamp)
        self.enemies_hit.add(e.target)
        if e.source == self.config.player_name and e.ability != 'Damage Shield':
            self.targets.attack(e.target, e.timestamp)

    def _follow_moment(self, moment):
        now = time.time()
        mezzes = [t for t in self.timers.active(now) if t.group == 'mez' and (t.remaining(now) or 0) > 2]
        self._follow_effect(moment)
        left = self.timers.active(now) if mezzes else []
        ended = moment.kind in ('awaken', 'effect_end')
        broken = next((t for t in mezzes if ended and not any(t is other for other in left)), None)
        self.personal.add_moment(moment, self.is_mez(moment))
        self.alerts.on_moment(moment, self.config.player_name, broken, now)
        self.changed = True

    def _follow_effect(self, m):
        mob = self.targets.number_at(m.target, m.timestamp) if m.target else None
        if m.kind == 'death':
            self.durations.died(m.target)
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

    def follow_target(self, found, at):
        """What the target window of the game shows: (name, health, whether the scale changed)."""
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
