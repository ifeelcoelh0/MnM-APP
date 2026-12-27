"""v0.9: preferences, personal numbers, warnings, pages and overlay."""
from pathlib import Path
import queue
import tempfile
import time
import unittest
from unittest import mock

from PIL import Image

from alerts import Alerts
from catalog import CLASSES
from engine import Event, Moment, PartyConfig, PartyStats, interpret_line, score
from ocr_source import FrameChangeDetector, OCRResult
from personal import PersonalStats
import preferences
from reconciler import Reconciler
from tests_support import GRAPHICAL, AppCase
from windows import PERSONAL


class Preferences(unittest.TestCase):
    def test_invalid_choices_fall_back_one_by_one(self):
        found = preferences.load({'dps_window': 30, 'warn_seconds': 7, 'fight_idle': True, 'sound': 'sim',
                                  'show_me': False, 'panels': {'me': [5, 'x'], 'party': [4.6, -9]},
                                  'shortcuts': {'lock': 'F8', 'pause': 'Alt+F9'}})
        self.assertEqual((found['dps_window'], found['warn_seconds'], found['fight_idle'], found['sound'], found['show_me']),
                         (30, 5, 10, True, False))
        self.assertEqual(found['panels'], {'party': [4, -9]})
        self.assertEqual(found['shortcuts'], {'lock': 'Ctrl+Alt+O', 'pause': 'Alt+F9', 'new_session': 'Ctrl+Alt+N'})

    def test_shortcuts_never_take_a_plain_key(self):
        self.assertEqual(preferences.parse_shortcut('Ctrl+Alt+O'), (3, 0x4F))
        self.assertEqual(preferences.parse_shortcut('Ctrl+F12'), (2, 0x7B))
        for text in ('O', 'Shift+O', 'Ctrl+', 'Ctrl+F13', 'Ctrl+ç', 'Super+O'):
            self.assertIsNone(preferences.parse_shortcut(text), text)


class Numbers(unittest.TestCase):
    def test_fights_are_separated_by_quiet_time(self):
        mine = PersonalStats('Pedra', 10)
        for at in (100, 105, 114, 113, 200, 203):
            mine.add_event(Event(at, 'Grolm', 'damage', 1, '', 'a bat'), 'Grolm')
        self.assertEqual((mine.fight_seconds(205), mine.fight_seconds(500), mine.combat_seconds(500)), (5, 3, 17))
        self.assertEqual((mine.fighting(205), mine.fighting(500), dict(mine.damage)), (True, False, {}))

    def test_dps_window_is_configurable(self):
        stats = PartyStats(PartyConfig('Pedra'))
        self.addCleanup(stats.close)
        stats.add_many([Event(at, 'Pedra', 'damage', 60, '', 'a bat') for at in (1000, 1050)])
        for window, dps in ((60, 2), (30, 2), (15, 4), (60, 2)):
            stats.window_s = window
            self.assertAlmostEqual(score(stats.report(now=1055), 'Pedra', 'DPS 60s'), dps)


class Warnings(unittest.TestCase):
    def setUp(self):
        self.prefs, self.heard = preferences.load({}), []
        self.alerts = Alerts(self.prefs, self.heard.append)

    def test_each_mez_warns_once(self):
        t = mock.Mock(ability='Mesmerize', target='a bat', started=100.0, group='mez')
        t.remaining = lambda now: max(0, 130 - now)
        for now in (120, 125, 126, 129):
            self.alerts.check([t], now)
        self.assertEqual((self.heard, self.alerts.current(126), self.alerts.current(132)),
                         (['ending'], 'Mesmerize a acabar: a bat', ''))

    def test_old_lines_and_disabled_warnings_stay_silent(self):
        resist = Moment(100.0, 'resist', 'Pedra', 'Exhaustion', 'a bat', '', 'assumed', PERSONAL)
        self.alerts.on_moment(resist, 'Pedra', None, 200.0)
        self.prefs['alert_resist'] = False
        self.alerts.on_moment(resist, 'Pedra', None, 101.0)
        self.assertEqual((self.heard, self.alerts.message), ([], ''))
        self.prefs['alert_resist'], self.prefs['sound'] = True, False
        self.alerts.on_moment(resist, 'Pedra', None, 101.0)
        self.assertEqual((self.heard, self.alerts.current(102.0)), ([], 'Exhaustion resistido: a bat'))


HIT = 'You hit a bat for {} points of damage.'


class Rereading(unittest.TestCase):
    """Several readings of the same line correct each other."""
    def feed(self, *amounts):
        r, seen = Reconciler(), []
        r.feed(['Grolm hits a cat for 5 points of damage.', 'Grolm hits a cow for 6 points of damage.'])
        for amount in amounts:
            fresh, _ = r.feed(['Grolm hits a cat for 5 points of damage.', 'Grolm hits a cow for 6 points of damage.',
                               HIT.format(amount)])
            seen.append((fresh, list(r.corrections)))
        return seen

    def test_the_majority_wins_and_the_line_counts_once(self):
        seen = self.feed(35, 135, 135, 135, 35)
        self.assertEqual([fresh for fresh, _ in seen], [[HIT.format(35)], [], [], [], []])
        self.assertEqual([fixed for _, fixed in seen], [[], [], [(HIT.format(35), HIT.format(135))], [], []])

    def test_one_bad_reading_changes_nothing(self):
        self.assertFalse(any(fixed for _, fixed in self.feed(135, 135, 35, 135, 35)))

    def test_lines_without_an_amount_are_not_voted(self):
        r = Reconciler()
        for _ in range(3):
            r.feed(['a bat awakens', 'a cat resisted your Rend IV', 'a cow awakens'])
        self.assertEqual(r.corrections, [])

    def test_corrected_amount_reaches_every_total(self):
        with tempfile.TemporaryDirectory() as d:
            for path in (None, Path(d) / 'e.sqlite3'):
                stats = PartyStats(PartyConfig('Pedra', [], {'Kobo': 'Pedra'}), path)
                stats.add_many([Event(1000, 'Kobo', 'damage', 35, 'Bite', 'a bat', raw='x'), Event(1001, 'Pedra', 'damage', 1, 'Hit', 'a bat', raw='y')])
                stats.report(now=1005)
                self.assertEqual(stats.correct_amount('x', 135, 'z').amount, 35)
                self.assertIsNone(stats.correct_amount('x', 135, 'z'))
                report = stats.report(now=1005)
                self.assertEqual((report['totals']['Pedra']['damage'], report['recent']['Pedra']['damage'],
                                  report['pets_by_owner']['Pedra']['Kobo']['damage'], report['events']), (136, 136, 135, 2))
                stats.rebuild()
                self.assertEqual(stats.report(now=1005)['totals'], report['totals'])
                stats.close()

    def test_only_a_missing_space_is_repaired(self):
        config = PartyConfig('Pedra')
        self.assertEqual([interpret_line(f'You hit a bat for{n} points of damage.', config).events[0].amount
                          for n in ('71', ' 1,234')], [71, 1234])
        self.assertEqual(interpret_line('You hit a bat for7l points of damage.', config).events, [])


@GRAPHICAL
class Interface(AppCase):
    def setUp(self):
        super().setUp()
        PartyConfig('Pedra', ['Grolm'], {'Kobo': 'Pedra'}).save(self.d / 'config.json')
        self.ui = self.open()

    def settle(self, limit=3):
        """Every pending redraw ends; a layout that keeps resizing itself would not."""
        end = time.time() + limit
        self.ui.root.after_cancel(self.ui.poll_job)
        import _tkinter
        while self.ui.root.tk.dooneevent(_tkinter.DONT_WAIT):
            self.assertLess(time.time(), end, 'the window never stops redrawing')

    def test_every_class_and_page_settles(self):
        app, now = self.ui, time.time()
        app.ingest_lines(['You hit a tundra wolf for 50 points of damage.', 'a tundra wolf resisted your Omen of Lethargy V.',
                          'A tundra wolf hits YOU for 9 points of damage.'], now)
        for ability in ('Mesmerize', 'Exhaustion'):
            app.start_timer_by_hand(ability, 'an elder frost giant shaman of the north')
        for size in ('1200x840', '1000x600'):
            app.root.geometry(size)
            for class_name in ('', *CLASSES):
                app.set_class('Pedra', class_name)
                app.render()
                self.settle()
                page = app.main_ui.pages['combate']
                self.assertEqual(len(page.blocks['mez'][0]._data), 1, class_name)  # a running mez is always visible
            for name in app.main_ui.pages:
                app.main_ui.show_page(name)
                self.settle()
            app.main_ui.show_page('combate')

    def test_overlay_is_saved_locked_and_warns_when_it_covers_a_reading(self):
        app = self.ui
        app.show_overlay()
        app.lock_overlay(False)
        self.settle()
        x, y, w, h = app.overlay.panels['party'].rect()
        app.region = {'left': x + 5, 'top': y + 5, 'width': w, 'height': h}
        self.assertEqual(list(app.overlay.check_covered()), ['party'])
        app.region = None
        self.assertEqual(app.overlay.check_covered(), {})
        app.overlay.panels['party'].geometry('+300+310')
        self.settle()
        app.overlay.moved()
        app.lock_overlay(True)
        self.assertIsNone(app.overlay.toolbar)
        app.set_pref('show_me', False)
        self.assertEqual(set(app.overlay.panels), {'timers', 'party'})
        app.close()
        again = self.open()
        self.assertEqual((again.prefs['panels']['party'], again.prefs['show_me'], again.prefs['overlay_locked']),
                         ([300, 310], False, True))

    def test_a_correction_reaches_the_personal_numbers(self):
        def scan(at, *lines):
            self.ui.process_scan(OCRResult(list(lines)), at, 0, PERSONAL)
        now, old = time.time(), [HIT.format(1), HIT.format(2)]
        scan(now, *old)
        for amount in (35, 135, 135):
            scan(now, *old, HIT.format(amount))
        self.assertEqual(self.ui.personal.damage_rows(), [('Hit', 1, 0, 0.0, 135)])
        self.assertEqual(self.ui.get_report()['totals']['Pedra']['damage'], 135)

    def test_a_still_screen_is_looked_at_again_for_a_while(self):
        frames, detector, image = queue.Queue(maxsize=8), FrameChangeDetector(), Image.new('RGB', (90, 60))
        self.ui.queue_frame(image, 0, detector, frames, 0)
        self.ui.queue_frame(image, 0, detector, frames, 0)  # still busy with the first
        self.assertEqual(frames.qsize(), 1)
        frames.get()
        self.ui.queue_frame(image, 0, detector, frames, 0)
        self.assertEqual(frames.qsize(), 0)  # too soon
        looks = 0
        for _ in range(20):
            detector.reread_at = 0
            self.ui.queue_frame(image, 0, detector, frames, 0)
            while not frames.empty():
                looks += bool(frames.get())
        self.assertEqual((looks, detector.rereads), (self.app.MAX_REREADS, 0))

    def test_only_the_visible_page_is_refreshed(self):
        pages = self.ui.main_ui.pages
        with mock.patch.object(pages['combate'], 'update_view') as hidden, \
                mock.patch.object(pages['grupo'], 'update_view') as shown:
            self.ui.main_ui.show_page('grupo')
            self.ui.render()
        self.assertEqual((hidden.called, shown.called), (False, True))

    def test_choices_reach_the_numbers_and_the_disk(self):
        app = self.ui
        app.set_pref('dps_window', 15)
        app.main_ui.show_page('combate')
        self.assertEqual((app.get_report()['window'], app.main_ui.pages['combate'].mode_box.cget('values')[0]),
                         (15, 'DPS, últimos 15 s'))
        app.set_shortcut('pause', 'Ctrl+Alt+O')  # already used to lock
        self.assertEqual(app.prefs['shortcuts']['pause'], 'Ctrl+Alt+P')
        app.close()
        self.assertEqual(self.open().stats.window_s, 15)


if __name__ == '__main__':
    unittest.main()
