"""v0.8.4: persistent metrics, late party members and safe session changes."""
import json
import sqlite3
import unittest
from unittest import mock

from engine import PartyConfig, PartyStats, parse_line
from ocr_source import OCRResult
from reconciler import Reconciler
from session_history import enumerate_archives, inspect_archive
from session_lifecycle import archive_and_rotate, finish_interrupted_rotation
import engine
from tests_support import AppCase, Folder, GRAPHICAL

CFG = PartyConfig('Tu', ['Grolm'], {}, {})
MINE = 'You pierce a bat for 3 points of damage.'
LATE = ['Quero slashes a bat for 50 points of damage.',
        'a bat bites Quero for 6 points of damage.',
        'Jumel slashes a bat for 9 points of damage.']


class Rotation(Folder):
    def stats(self):
        st = PartyStats(CFG, self.d / 'current.sqlite3')
        st.add(parse_line(MINE, CFG, 100)[0])
        self.addCleanup(st.close)
        return st

    def test_stop_between_archive_and_clear_does_not_duplicate(self):
        st = self.stats()
        with mock.patch.object(st, 'reset', side_effect=sqlite3.OperationalError('locked')):
            with self.assertRaises(sqlite3.OperationalError):
                archive_and_rotate(st, CFG, self.d)
        self.assertEqual(st.event_count, 1)
        self.assertIsNotNone(finish_interrupted_rotation(st, self.d))
        self.assertEqual(st.event_count, 0)
        self.assertEqual(len(enumerate_archives(self.d / 'sessions')), 1)

    def test_events_added_after_the_interruption_are_never_cleared(self):
        st = self.stats()
        with mock.patch.object(st, 'reset', side_effect=sqlite3.OperationalError('locked')):
            with self.assertRaises(sqlite3.OperationalError):
                archive_and_rotate(st, CFG, self.d)
        st.add(parse_line(MINE, CFG, 101)[0])
        self.assertIsNone(finish_interrupted_rotation(st, self.d))
        self.assertEqual(st.event_count, 2)

    def test_failed_archive_leaves_no_files(self):
        st = self.stats()
        with mock.patch('session_lifecycle.os.replace', side_effect=OSError('full')):
            with self.assertRaises(OSError):
                archive_and_rotate(st, CFG, self.d)
        self.assertEqual(list((self.d / 'sessions').iterdir()), [])
        self.assertEqual((st.event_count, st.get_info('archiving_to')), (1, None))


class Rejected(Folder):
    def test_recovery_is_exact_and_happens_once(self):
        for db in (None, self.d / 'a.sqlite3'):
            st = PartyStats(CFG, db)
            st.add(parse_line(MINE, CFG, 100)[0])
            st.add_rejected([(50.0 + i, line, 'unconfigured_actor') for i, line in enumerate(LATE)])
            st.config = PartyConfig('Tu', ['Grolm', 'Quero'], {}, {})
            st.recover(st.recoverable(['Quero']))
            t = st.report(101)['totals']
            self.assertEqual((t['Quero']['damage'], t['Quero']['incoming'], t['Tu']['damage']), (50, 6, 3))
            self.assertEqual(st.first_timestamp, 50.0)
            self.assertEqual(st.recoverable(['Quero']), [])
            self.assertEqual([r[2] for r in st.rejected()], [LATE[2]])
            st.close()

    def test_size_limit_drops_the_oldest(self):
        st = PartyStats(CFG, self.d / 'a.sqlite3')
        with mock.patch.object(engine, 'MAX_REJECTED', 10):
            st.add_rejected([(float(i), str(i), 'syntax') for i in range(25)])
        self.assertEqual([r[2] for r in st.rejected()], [str(i) for i in range(15, 25)])
        st.close()

    def test_resume_keeps_counters_new_session_clears_them(self):
        r = Reconciler()
        r.feed(['a']); r.feed(['b'])
        r.restart()
        self.assertEqual((r.uncertain_frames, r.previous), (1, []))
        r.reset()
        self.assertEqual(r.uncertain_frames, 0)


@GRAPHICAL
class AppRecord(AppCase):
    def feed(self, ui, *screens):
        for i, lines in enumerate(screens):
            ui.tracker.read(OCRResult(list(lines), tesseract_ms=100.0), 100.0 + i, 0.0)

    def test_metrics_survive_restart_and_reach_the_archive(self):
        ui = self.open()
        self.feed(ui, ['A row', 'B row'], ['A row', 'B row', MINE], ['x'], ['A row', 'B row', MINE])
        ui.health.dropped_frames = 4
        before = (ui.health.ocr_calls, ui.tracker.reconciler.uncertain_frames, dict(ui.health.outcomes), ui.health.avg_ocr_ms)
        self.assertEqual(before[:2], (4, 1))
        ui.close()
        ui = self.open()
        self.assertEqual((ui.health.ocr_calls, ui.tracker.reconciler.uncertain_frames, dict(ui.health.outcomes), ui.health.avg_ocr_ms), before)
        self.assertEqual(ui.health.dropped_frames, 4)
        ui.region = {'left': 0, 'top': 0, 'width': 300, 'height': 200}
        ui.check_ocr = lambda: 'ok'
        ui.start_live = lambda resume=True: True
        ui.new_session()
        self.assertEqual((ui.health.ocr_calls, ui.tracker.reconciler.uncertain_frames, ui.health.dropped_frames), (0, 0, 0))
        self.assertIsNone(ui.stats.get_info('metrics'))
        record = inspect_archive(enumerate_archives(self.d / 'sessions')[0])
        self.assertEqual((record.metrics['ocr_calls'], record.metrics['dropped_frames']), (4, 4))
        ui.set_pref('technical', True)
        ui.main_ui.show_page('sessions')
        page = ui.main_ui.pages['sessions']
        page.select(page.items[0])
        self.assertIn('Captures dropped 4', ui.main_ui.pages['sessions'].summary.get())

    def test_late_member_recovered_once_even_if_still_on_screen(self):
        for answer, damage in ((True, 50), (False, 0)):
            with self.subTest(answer=answer):
                ui = self.open()
                self.feed(ui, ['A row', 'B row'], ['A row', 'B row', LATE[0], MINE])
                self.box.askyesno.reset_mock()
                self.box.askyesno.return_value = answer
                ui.group.add('Quero')
                self.box.askyesno.assert_called_once()
                self.feed(ui, ['A row', 'B row', LATE[0], MINE], ['B row', LATE[0], MINE])
                self.assertEqual(ui.stats.report(110)['totals']['Quero']['damage'], damage)
                # A later, genuinely new attack counts normally.
                self.feed(ui, ['B row', LATE[0], MINE, LATE[0].replace('50', '20')])
                self.assertEqual(ui.stats.report(110)['totals']['Quero']['damage'], damage + 20)
                ui.close()
                for p in self.d.iterdir():
                    p.is_file() and p.unlink()

    def test_misread_heal_is_recorded(self):
        ui = self.open()
        ui.tracker.ingest_lines(['Your Healing Touch heals you for 40 Heaith.', 'You begin casting.'], 100)
        ui.save_record()
        self.assertEqual([r[3] for r in ui.stats.rejected()], ['unrecognized_amount'])
        target = self.d / 'd.json'
        with mock.patch.object(self.app.filedialog, 'asksaveasfilename', return_value=str(target)):
            ui.export_diagnostic()
        self.assertEqual(len(json.loads(target.read_text(encoding='utf-8'))['rejected_lines']), 1)

    def test_choice_when_resuming_an_older_session(self):
        ui = self.open()
        ui.tracker.ingest_lines([MINE], 100)
        ui.toggle_run()  # same run: no question (stops at the missing region)
        self.box.askyesnocancel.assert_not_called()
        ui.close()
        ui = self.open()
        calls = []
        ui.start_live = lambda resume=True: calls.append('continuar') or True
        ui.new_session = lambda: calls.append('nova')
        for answer in (None, False, True):
            self.box.askyesnocancel.return_value = answer
            ui.toggle_run()
        self.assertEqual(calls, ['nova', 'continuar'])
        ui.toggle_run()
        self.assertEqual(self.box.askyesnocancel.call_count, 3)


if __name__ == '__main__':
    unittest.main()
