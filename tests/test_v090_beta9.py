"""Every hit counts once: bursts, the log scrolled back, other tabs; and the recording."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import preferences
from catalog import Catalog
from engine import PartyConfig, interpret_line
from moments import MomentReader
from party_finder import PartyFinder
from reconciler import Reconciler
from recorder import Recorder
from tests_support import GRAPHICAL, AppCase

CONFIG = PartyConfig('Pedra', players=['Grolm'])


def counts(line):
    return bool(interpret_line(line, CONFIG, timestamp=0.0).events)


def hit(n, who='You slash'):
    return f'{who} a tundra wolf for {n} points of damage.'


LOG = [hit(n) for n in range(100, 160)]
CHAT = [f'Mirra says, line {n}' for n in range(8)]
SIZE = 8


class Tracking(unittest.TestCase):
    def setUp(self):
        self.r = Reconciler(counts)

    def look(self, *views):
        """The new lines of each view; a number is the last line of the log on screen."""
        self.states, new = [], []
        for view in views:
            lines, state = self.r.feed(LOG[view - SIZE:view] if isinstance(view, int) else list(view))
            self.states.append(state)
            new += [line for line in lines if counts(line)]
        return new

    def test_a_burst_that_leaves_one_line_or_none(self):
        self.look(8)
        self.assertEqual(self.look(15), LOG[8:15])
        self.assertEqual(self.look(23), LOG[15:23])
        self.assertEqual(self.look(23, 24), LOG[23:24])

    def test_a_burst_with_lines_like_the_ones_before(self):
        heal = [f"Grolm's Mend heals {who} for 17 Health." for who in ('Grolm', 'Pedra', 'Grolm', 'Pedra')]
        before = [LOG[0], *heal, *LOG[1:4]]
        self.look(before)
        self.assertEqual(self.look([*LOG[2:4], hit(90), *heal, hit(91)]), [hit(90), *heal, hit(91)])

    def test_a_burst_of_the_same_few_lines_of_a_damage_shield(self):
        shield = "Grolm's Thorns hits a tundra wolf for 4 points of damage."
        bite = 'a tundra wolf hits Grolm for {} points of damage.'.format
        self.look(LOG[:6], [shield, bite(42), shield, hit(20), shield, bite(84)])
        burst = [hit(20), shield, bite(46), shield, hit(12), shield]
        self.assertEqual(self.look(burst, burst), burst)

    def test_scrolling_back_and_down_again_counts_nothing(self):
        for views in ([20, 20, 20, 24], [23, 22, 21, 20, 21, 22, 23, 24], [16, 12, 12, 24]):
            with self.subTest(views=views):
                self.setUp()
                self.assertEqual(self.look(8, 14, 20, 24), LOG[8:24])
                self.assertEqual(self.look(*views), [])
                self.assertEqual(self.states[0], 'scrolled-back')
                self.assertEqual(self.look(26), LOG[24:26])

    def test_scrolling_back_above_what_was_on_screen_at_the_start(self):
        self.look(20, 22)
        self.assertEqual(self.look(18, 14, 10, 10, 18, 22), [])
        self.assertEqual(self.look(23), LOG[22:23])

    def test_another_tab_and_back(self):
        for looks in (1, 2, 3, 6):
            with self.subTest(looks=looks):
                self.setUp()
                self.look(8, 14, 20)
                self.assertEqual(self.look(*[CHAT] * looks, 20), [])
                self.assertEqual(self.look(*[CHAT] * looks, 24), LOG[20:24])

    def test_lines_of_one_moment_in_another_order_after_a_tab(self):
        self.look(8, 14, *[CHAT] * 4)
        view = LOG[7:15]
        view[5], view[6] = view[6], view[5]
        self.assertEqual(self.look(view), LOG[14:15])

    def test_a_bad_reading_of_the_whole_view_is_not_a_burst(self):
        self.look(8)
        garbled = [line.replace('tundra wolf', 'tumdra w0lf') for line in LOG[:8]]
        self.assertEqual(self.look(garbled, 8), [])

    def test_a_missed_reading_of_the_last_line_does_not_repeat_it(self):
        self.look(8, 10)
        self.assertEqual(self.look(*[LOG[2:9]] * 5, 10), [])
        self.assertEqual(self.look(11), LOG[10:11])


class Lines(unittest.TestCase):
    def event(self, line):
        event, = interpret_line(line, CONFIG, timestamp=0.0).events
        return event.source, event.kind, event.ability, event.target, event.amount

    def test_the_weapon_is_not_part_of_the_name(self):
        for weapon in ('their bow', 'their offhand', 'their ofthand', 'your offhand'):
            self.assertEqual(self.event(f'Grolm pierces a tundra wolf with {weapon} for 24 points of damage.'),
                             ('Grolm', 'damage', 'Pierce', 'a tundra wolf', 24))
        self.assertEqual(self.event('a tundra wolf hits Grolm with their offhand for 5 points of damage.'),
                         ('a tundra wolf', 'incoming', 'Hit', 'Grolm', 5))
        miss = MomentReader(CONFIG, Catalog.load()).read(
            'You try to slash a tundra wolf with your offhand, but miss!', 1.0)
        self.assertEqual((miss.kind, miss.target), ('miss', 'a tundra wolf'))

    def test_bleeding_and_burning_count(self):
        self.assertEqual(self.event("Grolm's Barbed Wound bleeds a tundra wolf for 12 points of Bleed Damage."),
                         ('Grolm', 'damage', 'Barbed Wound', 'a tundra wolf', 12))
        self.assertEqual(self.event('Your Flame Lick burns a tundra wolf for 7 points of Fire Damage.'),
                         ('Pedra', 'damage', 'Flame Lick', 'a tundra wolf', 7))
        self.assertEqual(self.event("a tundra wolf's Rend bleeds YOU for 3 points of Bleed Damage."),
                         ('a tundra wolf', 'incoming', 'Rend', 'Pedra', 3))
        finder = PartyFinder(Catalog.load())
        finder.add_line("Mirra's Barbed Wound bleeds a tundra wolf for 12 points of Bleed Damage.")
        self.assertEqual(finder.abilities['Mirra'], {'Barbed Wound': 1})


class Recording(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / 'recordings'

    def test_it_is_off_until_the_user_turns_it_on(self):
        self.assertIs(preferences.load({})['record_images'], False)

    def test_images_and_what_was_read(self):
        recorder = Recorder(self.folder, {'version': 'x'})
        image = Image.new('RGB', (40, 10), (9, 8, 7))
        recorder.add('party', 1.0, image, ['a'])
        recorder.add('party', 1.4, None, None)
        recorder.close()
        rows = [json.loads(row) for row in (recorder.folder / 'readings.jsonl').read_text('utf-8').splitlines()]
        self.assertEqual([(row['t'], row['image'], row['lines']) for row in rows],
                         [(1.0, 'party_000001.png', ['a']), (1.4, None, None)])
        with Image.open(recorder.folder / 'party_000001.png') as kept:
            self.assertEqual(kept.convert('RGB').tobytes(), image.tobytes())
        other = Recorder(self.folder, {})
        other.close()
        self.assertNotEqual(other.folder, recorder.folder)

    def test_it_stops_at_its_largest_size(self):
        ended = []
        recorder = Recorder(self.folder, {}, max_bytes=100, on_end=ended.append)
        for n in range(20):
            recorder.add('', n, Image.new('RGB', (50, 50)), [])
        recorder._thread.join(5)
        recorder.close()
        self.assertEqual(len(ended), 1)
        self.assertLess(len(list(recorder.folder.glob('*.png'))), 5)


@GRAPHICAL
class InTheApp(AppCase):
    def test_the_recording_follows_the_switch(self):
        ui = self.open()
        with mock.patch.object(self.app, 'RECORDINGS', self.d / 'recordings'):
            ui.start_recording()
            self.assertIsNone(ui.capture.recorder)
            ui.capturing = True
            ui.set_pref('record_images', True)
            folder = ui.capture.recorder.folder
            self.assertEqual(folder.parent, self.d / 'recordings')
            ui.set_pref('record_images', False)
            self.assertIsNone(ui.capture.recorder)
            ui.capturing = False
            self.assertEqual(len(list(folder.parent.iterdir())), 1)

    def test_a_scrolled_chat_is_shown(self):
        ui = self.open()
        ui.capturing = True
        ui.health.note('party', last_reconcile_state='scrolled-back')
        ui.health.note('personal', last_reconcile_state='matched')
        self.assertEqual(ui.capture_quality(), ('The chat is scrolled up', False))
        ui.capturing = False


if __name__ == '__main__':
    unittest.main()
