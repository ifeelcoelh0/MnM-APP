"""v0.8.4: contained failures, strict numbers and no double counting."""
from __future__ import annotations
import os
from pathlib import Path
import queue
import sqlite3
import tempfile
import threading
import unittest
from unittest import mock

from combat_context import AmountMonitor
from engine import MAX_AMOUNT, Event, PartyConfig, PartyStats, interpret_line, parse_amount, parse_line
from ocr_source import OCRResult
from reconciler import Reconciler

CFG = PartyConfig('Tu', ['Grolm', 'Quero'], pets={}, aliases={})
A = 'Grolm slashes a mystic gobling for 11 points of damage.'
B = 'You try to pierce a laughing gobling, but miss!'
X = 'You pierce a laughing gobling for 135 points of damage.'
X2 = 'You pierce a laughing gobling for 185 points of damage.'
Y = "Quero's Arcane Volley hits a mystic gobling for 60 points of Magic Damage."


def countable(line):
    return bool(parse_line(line, CFG))


class Numbers(unittest.TestCase):
    def test_gate(self):
        for text, value in (('0', 0), ('35', 35), ('1234', 1234), ('1,234', 1234),
                            ('1,234,567', 1234567), (str(MAX_AMOUNT), MAX_AMOUNT)):
            self.assertEqual(parse_amount(text), (value, ''))
        for text in ('', ',', ',,', '3,5', '1,2,3', '1,23', '35,', ',35', '0,123', '035',
                     '1,2345', '٣٥', '-5', str(MAX_AMOUNT + 1), '9' * 5000):
            value, reason = parse_amount(text)
            self.assertIsNone(value, text)
            self.assertTrue(reason)

    def test_invalid_numbers_are_rejected_with_a_reason_never_raise(self):
        for number in (',', '3,5', '1,2,3', '9' * 20):
            for line in (f'You pierce a bat for {number} points of damage.',
                         f'You pierce a bat for {number} damage',
                         f'Your Healing Touch heals you for {number} Health.',
                         f'a bat bites YOU for {number} points of damage.'):
                with self.subTest(line=line):
                    decision = interpret_line(line, CFG)
                    self.assertEqual(decision.events, [])
                    self.assertEqual(decision.reason, 'invalid_number')
        self.assertEqual(parse_line('You pierce a bat for 1,234 points of damage.', CFG)[0].amount, 1234)

    def test_missing_digit_is_marked_but_not_changed(self):
        monitor = AmountMonitor()
        for value in range(120, 150):
            self.assertFalse(monitor.is_atypical('damage', 'Tu', 'Pierce', value))
        self.assertTrue(monitor.is_atypical('damage', 'Tu', 'Pierce', 35))
        self.assertTrue(monitor.is_atypical('damage', 'Tu', 'Pierce', 1350))
        self.assertFalse(monitor.is_atypical('damage', 'Tu', 'Pierce', 270))  # critical
        self.assertFalse(monitor.is_atypical('damage', 'Tu', 'Pierce', 0))    # absorbed
        self.assertFalse(monitor.is_atypical('damage', 'Grolm', 'Pierce', 35))  # no history


class PetNames(unittest.TestCase):
    def test_pet_with_spaces_is_credited_to_its_owner(self):
        cfg = PartyConfig('Tu', ['Grolm'], {'Bone Golem': 'Grolm'}, {})
        st = PartyStats(cfg)
        for line in ('Bone Golem hits a bat for 5 points of damage.',
                     "Bone Golem's Crushing Blow hits a bat for 7 points of damage."):
            st.add(parse_line(line, cfg, 100)[0])
        self.assertEqual(st.report(100)['pets_by_owner']['Grolm']['Bone Golem']['damage'], 12)
        self.assertEqual(parse_line('Bone Dragon hits a bat for 5 points of damage.', cfg), [])


class NoDoubleCounting(unittest.TestCase):
    def setUp(self):
        self.r = Reconciler(countable)

    def start(self, *rows):
        self.r.feed([A, B])
        return self.r.feed([A, B, *rows])[0]

    def test_reread_with_other_number_counts_once(self):
        self.assertEqual(self.start(X), [X])
        self.assertEqual(self.r.feed([B, X2, Y])[0], [Y])
        self.assertEqual(self.r.conflicts, [(X, X2)])
        # Reported once, and the first reading remains the counted one.
        self.assertEqual(self.r.feed([B, X2, Y])[0], [])
        self.assertEqual(self.r.conflicts, [])
        self.assertEqual(self.r.feed([B, X, Y])[0], [])

    def test_two_real_identical_attacks_count_twice(self):
        self.assertEqual(self.start(X), [X])
        self.assertEqual(self.r.feed([B, X, X])[0], [X])
        self.assertEqual(self.r.feed([X, X, X])[0], [X])

    def test_new_attack_after_a_run_of_identical_ones(self):
        other = X.replace('135', '142')
        self.r.feed([A, B, X, X, X])
        self.assertEqual(self.r.feed([B, X, X, X, other])[0], [other])
        self.assertEqual(self.r.feed([X, X, X, other, X])[0], [X])

    def test_reread_and_new_similar_attack(self):
        self.start(X)
        third = X.replace('135', '142')
        self.assertEqual(self.r.feed([B, X2, third])[0], [third])

    def test_garbled_row_is_counted_once_when_it_becomes_legible(self):
        garbage = 'Y0u p~~rce a la##hing g for 1E5 p'
        self.assertEqual(self.start(garbage), [garbage])
        self.assertEqual(self.r.feed([B, X])[0], [X])
        self.assertEqual(self.r.feed([B, garbage])[0], [])
        self.assertEqual(self.r.feed([B, X, Y])[0], [Y])

    def test_baseline_rows_never_count_on_reread(self):
        self.r.feed([A, B, X])
        self.assertEqual(self.r.feed([A, B, X2])[0], [])

    def test_rank_misread_is_not_an_amount_conflict(self):
        one = 'Your Infused Slash IV hits a mystic gobling for 54 points of damage.'
        self.start(one)
        self.assertEqual(self.r.feed([A, B, one.replace('IV', '1V')])[0], [])
        self.assertEqual(self.r.conflicts, [])


class Storage(unittest.TestCase):
    def test_failed_batch_leaves_no_partial_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = PartyStats(CFG, Path(tmp) / 'a.sqlite3')
            good = parse_line(X, CFG, 100)[0]
            with self.assertRaises(OverflowError):
                st.add_many([good, Event(101, 'Tu', 'damage', 10 ** 20, 'Pierce', 'bat')])
            st.add(good)
            self.assertEqual(len(list(st.iter_events())), 1)
            self.assertEqual(st.report(101)['totals']['Tu']['damage'], 135)
            st.close()

    def test_flag_keeps_value_and_records_other_reading(self):
        with tempfile.TemporaryDirectory() as tmp:
            for db in (None, Path(tmp) / 'a.sqlite3'):
                st = PartyStats(CFG, db)
                st.add_many([parse_line(A, CFG, 99)[0], parse_line(X, CFG, 100)[0]])
                self.assertTrue(st.flag_amount(X, X2))
                self.assertFalse(st.flag_amount('inexistente', X2))
                first, event = st.iter_events()
                self.assertEqual(first.confidence, 'confirmed')
                self.assertEqual((event.amount, event.confidence), (135, 'uncertain_amount'))
                self.assertIn('185', event.corrections)
                st.close()


@unittest.skipUnless(os.name == 'nt' or os.environ.get('DISPLAY'), 'Needs graphical environment')
class ResilientApp(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import app
        self.app = app
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.patch = mock.patch.multiple(app, DATA=d, CONFIG_FILE=d/'config.json', UI_FILE=d/'ui.json',
            DB_FILE=d/'current.sqlite3', ROSTER_FILE=d/'players.json', ABILITY_FILE=d/'abilities.json', CATALOG_FILE=d/'importadas.json',
            CLOCK_FILE=d/'clock.json')
        self.patch.start()
        app.log.disabled = True
        self.root = tk.Tk()
        self.ui = app.App(self.root)

    def tearDown(self):
        try:
            if not self.ui._closing:
                self.ui.close()
        finally:
            self.app.log.disabled = False
            self.patch.stop()
            self.tmp.cleanup()

    def scan(self, *lines):
        self.ui.capture.messages.put(('scan', OCRResult(list(lines)), 100.0, 0.0, '', self.ui.capture.generation))

    def tick(self):
        self.root.after_cancel(self.ui.poll_job)
        self.ui.poll_job = None
        self.ui.poll()
        self.assertIsNotNone(self.ui.poll_job, 'poll() must always schedule the next run')

    def test_failing_scan_does_not_stop_the_next_one(self):
        self.scan(A, B)
        self.tick()
        with mock.patch.object(self.ui.tracker.reconciler, 'feed', side_effect=RuntimeError('failure')):
            self.scan(A, B, X)
            self.tick()
        self.assertEqual(self.ui.health.error_count, 1)
        self.scan(A, B, X)
        self.tick()
        self.assertEqual(self.ui.stats.event_count, 1)

    def test_one_failing_line_keeps_the_rest_of_the_scan(self):
        import tracker
        real = tracker.interpret_line
        def flaky(line, *args, **kw):
            if line == X and kw.get('abilities'):
                raise ValueError('failure')
            return real(line, *args, **kw)
        self.ui.tracker.use_config(CFG)
        with mock.patch.object(tracker, 'interpret_line', flaky):
            self.assertEqual(self.ui.tracker.ingest_lines([A, X, Y], 100), 2)

    def test_locked_state_file_does_not_stop_polling(self):
        self.ui._last_clock_save = 0
        with mock.patch.object(self.ui.clock, 'save', side_effect=PermissionError('em uso')):
            self.tick()
        self.assertEqual(self.ui.health.error_count, 1)

    def test_events_wait_in_memory_while_database_is_locked(self):
        with mock.patch.object(self.ui.stats, 'add_many', side_effect=sqlite3.OperationalError('locked')):
            self.ui.tracker.ingest_lines([X], 100)
            self.assertEqual(len(self.ui.tracker.unsaved_events), 1)
            self.assertIn('not saved', self.ui.capture_quality()[0])
        self.assertEqual(self.ui.stats.event_count, 0)
        self.tick()
        self.assertEqual((self.ui.stats.event_count, self.ui.tracker.unsaved_events), (1, []))

    def test_new_session_refuses_to_discard_unsaved_events(self):
        self.ui.region = {'left': 0, 'top': 0, 'width': 300, 'height': 200}
        self.ui.check_ocr = lambda: 'ok'
        with mock.patch.object(self.ui.stats, 'add_many', side_effect=sqlite3.OperationalError('locked')), \
             mock.patch.object(self.app.messagebox, 'showerror') as warned, \
             mock.patch.object(self.app, 'archive_and_rotate') as rotate:
            self.ui.tracker.ingest_lines([X], 100)
            self.ui.new_session()
        warned.assert_called_once()
        rotate.assert_not_called()
        self.assertEqual(len(self.ui.tracker.unsaved_events), 1)

    def test_disputed_and_atypical_values_reach_the_database(self):
        self.scan(A, B); self.scan(A, B, X); self.scan(B, X2)
        self.tick()
        event, = self.ui.stats.iter_events()
        self.assertEqual((event.amount, event.confidence), (135, 'uncertain_amount'))
        self.ui.tracker.ingest_lines([X] * 20 + [X.replace('135', '35')], 101)
        self.assertEqual(list(self.ui.stats.iter_events())[-1].confidence, 'suspect_amount')

    def run_ocr(self, outcomes, after_stop=1):
        frames, stop = queue.Queue(), threading.Event()
        for _ in outcomes:
            frames.put((None, 100.0, True, 0.0))
        class Reader:
            memory = mock.Mock(whole=False)
            def __init__(self, *a, **k): self.left = list(outcomes)
            def close(self): pass
            def scan(self, *a, **k):
                result = self.left.pop(0)
                if len(self.left) < after_stop: stop.set()
                if isinstance(result, Exception): raise result
                return result
        with mock.patch('capture.OCRReader', Reader):
            self.ui.capture.ocr_loop(stop, 7, '', frames, None)
        kinds = []
        while not self.ui.capture.messages.empty():
            kinds.append(self.ui.capture.messages.get()[0])
        return kinds

    def test_ocr_tolerates_isolated_failures_only(self):
        bad = RuntimeError('timeout')
        self.assertEqual(self.run_ocr([bad, OCRResult([]), bad, OCRResult([])]),
                         ['worker_warning', 'scan', 'worker_warning', 'scan', 'stopped'])
        self.assertEqual(self.run_ocr([bad] * 6)[-2:], ['error', 'stopped'])

    def test_screenshots_taken_before_a_pause_are_still_read(self):
        good = OCRResult([])
        self.assertEqual(self.run_ocr([good] * 3, after_stop=3), ['scan'] * 3 + ['stopped'])
        # but a failing Tesseract does not hold the pause
        self.assertEqual(self.run_ocr([RuntimeError('timeout')] * 3, after_stop=3)[-1], 'stopped')

    def test_quiet_screen_is_not_reported_as_stale(self):
        self.ui.capturing = True
        self.ui.health.last_ocr_wall = 1.0
        self.assertEqual(self.ui.capture_quality()[0], 'Running behind')
        self.ui.capture.messages.put(('capture', False, 1.0, 0, 0, '', self.ui.capture.generation))
        self.tick()
        self.assertIn('Tracking', self.ui.capture_quality()[0])
        self.ui.capturing = False

    def test_capture_recovers_with_a_new_handle(self):
        stop, opened = threading.Event(), []
        class Shot:
            size, bgra = (80, 40), b'\0' * (80 * 40 * 4)
        class Screen:
            def __init__(self): opened.append(self)
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def grab(self, region):
                if len(opened) == 1: raise OSError('locked screen')
                stop.set()
                return Shot
        frames = queue.Queue(maxsize=3)
        with mock.patch('mss.mss', Screen):
            self.ui.capture.capture_loop(stop, 7, {}, frames)
        self.assertEqual(len(opened), 2)
        self.assertEqual(frames.qsize(), 1)


if __name__ == '__main__':
    unittest.main()
