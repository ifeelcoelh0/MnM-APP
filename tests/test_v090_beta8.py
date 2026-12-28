"""What three long sessions in the game showed (2026-12-28)."""
import csv
import random
import sqlite3
import time
import unittest
from unittest import mock

from PIL import Image, ImageChops, ImageDraw, ImageFont

from catalog import Catalog
from combat_context import AbilityBook
from engine import PartyConfig, interpret_line
from ocr_source import Ink, OCRResult, RowMemory
from reconciler import Reconciler, join_wrapped
from test_v090_companion import GRAPHICAL, PERSONAL, AppCase, party

HIT = 'You slash a tundra wolf for {} points of damage.'


class RowsBetweenPixels(unittest.TestCase):
    """The rows of the game are not a whole number of pixels apart.

    `recognise` cannot read, so each row carries its place in the log as a very
    dark pixel on the right, which is not text for the app.
    """
    ROWS, WIDTH = 9, 330

    def screen(self, log, last, pitch, ground=None):
        image = Image.new('RGB', (self.WIDTH, round(self.ROWS * pitch) + 8), (10, 10, 10))
        font = ImageFont.load_default(size=48)
        for i, n in enumerate(range(last - self.ROWS, last)):
            y = 4 + i * pitch
            row = Image.new('L', ((self.WIDTH - 20) * 4, 18 * 4))
            ImageDraw.Draw(row).text((0, int(y % 1 * 4)), log[n], font=font, fill=255)
            image.paste((240, 240, 240), (4, int(y)), row.reduce(4))
            if ground:  # the game behind a transparent window, moving
                box = 0, int(y) - 1, self.WIDTH - 8, int(y) + 17
                behind = ground.crop((last * 7 % 90, last * 5 % 40, last * 7 % 90 + box[2], last * 5 % 40 + 18))
                image.paste(ImageChops.lighter(image.crop(box), behind), box)
            image.paste((10 + n, 10, 10), (self.WIDTH - 6, int(y), self.WIDTH, int(y) + 16))
        return image

    def recognise(self, image):
        self.asked += len(Ink(image).bands)
        return [((top + bottom) / 2, self.log[image.getpixel((self.WIDTH - 3, (top + bottom) // 2))[0] - 10])
                for top, bottom in Ink(image).bands]

    def test_a_hit_never_gets_the_amount_of_the_one_before(self):
        self.log = [HIT.format(n) for n in (47, 71, 23, 34, 27, 59, 68, 46, 58, 74, 57, 20, 36, 84, 76, 50, 38, 55, 71,
                                            19, 32, 79, 62, 17, 42, 63, 56, 25, 34, 41)]
        spots = Image.frombytes('L', (80, 20), random.Random(1).randbytes(1600)).resize((480, 120), Image.Resampling.BICUBIC)
        moving = Image.merge('RGB', [spots.point(lambda v: v * 0.3)] * 3)
        for pitch, ground in ((15, None), (15.25, None), (15.4, None), (15.5, None), (15.8, None), (17.4, moving)):
            memory, last, self.asked = RowMemory(), self.ROWS, 0
            memory.REREAD_S = 0
            for scroll in (0, 1, 1, 2, 0, 1, 3, 1, 2, 4, 1, 1, 0, 2):
                scroll = min(scroll, 2) if ground else scroll
                last += scroll
                lines = memory.read(self.screen(self.log, last, pitch, ground), self.recognise)
                self.assertEqual(memory.new_rows, scroll if last > self.ROWS else self.ROWS, (pitch, last))
                if lines is not None:
                    self.assertEqual(lines, self.log[last - self.ROWS:last], (pitch, last))
            # Every row is still read twice, and only twice.
            self.assertLessEqual(self.asked, 2 * last, pitch)


class TwoMessages(unittest.TestCase):
    def setUp(self):
        config = PartyConfig('You', ['Dawnmere', 'Grolm'])
        self.countable = lambda line: bool(interpret_line(line, config, 0.0).events)

    def join(self, *rows):
        return join_wrapped(list(rows), self.countable)

    def test_a_message_without_its_end_does_not_take_the_next_one(self):
        lost = "Dawnmere's Holy Strike hits a tundra wolf for 74 points of"
        rows = "Grolm's Barbed Arrow IV hits a tundra wolf for 29", 'points of damage.'
        self.assertEqual(self.join(lost, *rows), [lost, ' '.join(rows)])
        self.assertEqual(self.join('Your pace quickens,', *rows), ['Your pace quickens,', ' '.join(rows)])

    def test_three_rows_of_one_message_are_still_joined(self):
        for rows in (["Dawnmere's Lesser Arcane Volley hits a", 'tundra wolf for 22 points of Magic', 'Damage.'],
                     ['a very old and angry tundra', 'wolf hits YOU for 12 points', 'of damage.']):
            self.assertEqual(self.join(*rows), [' '.join(rows)])


class RepeatedHits(unittest.TestCase):
    def test_the_same_hits_twice_do_not_hide_the_new_ones(self):
        r, a, b, c, d = Reconciler(), *(HIT.format(n) for n in (29, 13, 18, 14))
        r.feed([d])
        self.assertEqual(r.feed([d, a, b, c, d, a, b])[0], [a, b, c, d, a, b])
        new = [HIT.format(n) for n in (18, 14, 80, 93)]
        # [a, b, c, d] is on screen again, but these are later hits.
        self.assertEqual(r.feed([a, b, *new])[0], new)
        self.assertEqual(r.feed([a, b, *new])[0], [])


class Names(unittest.TestCase):
    def read(self, line, *others):
        found = interpret_line(line, PartyConfig('You', ['Grolm', *others], {'Kobo': 'Grolm'}), 0.0).events
        return [(e.source, e.ability, e.target, e.amount) for e in found]

    def test_a_lost_apostrophe(self):
        strike = 'Celestial Strike III hits a tundra wolf for 80 points of damage.'
        expected = 'Celestial Strike III', 'a tundra wolf', 80
        self.assertEqual(self.read(f'Grolms {strike}'), [('Grolm', *expected)])
        self.assertEqual(self.read(f'Grolm"s {strike}'), [('Grolm', *expected)])
        self.assertEqual(self.read(f'Kobos {strike}'), [('Kobo', *expected)])
        self.assertEqual(self.read('Grolms Strike hits a cat for 9 points of damage.'), [('Grolm', 'Strike', 'a cat', 9)])
        self.assertEqual(self.read('Grolms Holy Light heals You for 12 Health.'), [('Grolm', 'Holy Light', 'You', 12)])

    def test_other_names_are_not_taken_for_it(self):
        strike = 'Holy Strike hits a cat for 9 points of damage.'
        self.assertEqual(self.read(f'Gralls {strike}'), [])
        self.assertEqual(self.read(f"Grolms's {strike}", 'Grolms')[0][0], 'Grolms')
        self.assertEqual(self.read(f'Grolms {strike}', 'Grolms'), [])
        self.assertEqual(self.read('Grolm slashes a cat for 9 points of damage.'), [('Grolm', 'Slash', 'a cat', 9)])

    def test_three_strokes_are_rank_three_when_it_is_known(self):
        book = AbilityBook(catalog=Catalog.load())
        for rank in ('II', 'III'):
            book.observe('Grolm', f'Rending Cut {rank}')
        for text, name in (('LIL', 'III'), ('IL]', 'III'), ('IIT', 'III'), ('IL', 'IL')):
            self.assertEqual(book.normalize('Grolm', f'Rending Cut {text}')[0], f'Rending Cut {name}')


@GRAPHICAL
class ExportSelected(AppCase):
    def setUp(self):
        super().setUp()
        party(Pedra='Spellblade').save(self.d / 'config.json')
        self.ui = self.open()
        self.ui.region = dict(left=0, top=0, width=300, height=200)
        self.out = self.d / 'out.csv'
        self.page = self.ui.main_ui.pages['sessions']

    def scan(self, *lines):
        self.ui.process_scan(OCRResult(list(lines)), time.time(), 0.0, PERSONAL)

    def export(self, path):
        self.page.refresh()
        self.page.select(path)
        self.out.unlink(missing_ok=True)
        with mock.patch.object(self.app.filedialog, 'asksaveasfilename', return_value=str(self.out)) as ask:
            self.ui.export_csv(self.page.chosen())
        if not self.out.exists():
            self.assertFalse(ask.called)
            return None
        rows = list(csv.DictReader(self.out.read_text(encoding='utf-8-sig').splitlines(), delimiter=';'))
        return [(r['owner'], r['kind'], r['raw']) for r in rows]

    def test_the_selected_session_and_not_the_current_one(self):
        first, hit = HIT.format(1), HIT.format(5)
        self.scan(first)
        self.scan(first, hit, 'a cat resists your Phase Strike!', 'You feel strong.')
        saved = self.ui.close_session('End')[1]
        before = saved.read_bytes()
        self.assertEqual(self.export(saved), [('Pedra', 'damage', hit), ('', 'resist', 'a cat resists your Phase Strike!'),
                                              ('', 'unread', 'You feel strong.')])
        self.assertEqual(saved.read_bytes(), before)
        self.assertIsNone(self.export(None))  # the current one has just started
        self.assertIn('empty', self.box.showinfo.call_args.args[1])
        self.scan(first)
        self.scan(first, HIT.format(7))
        self.assertEqual(self.export(None), [('Pedra', 'damage', HIT.format(7))])

    def test_a_session_of_an_old_version(self):
        saved = self.d / 'sessions' / 'session_20260101_100000.sqlite3'
        saved.parent.mkdir(exist_ok=True)
        with sqlite3.connect(saved) as db:
            db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, timestamp REAL, source TEXT, kind TEXT, '
                       'amount INTEGER, ability TEXT, target TEXT, raw TEXT)')
            db.execute("INSERT INTO events VALUES (1, 5.0, 'Grolm', 'damage', 9, 'Hit', 'a cat', 'Grolm hits a cat')")
        db.close()
        party(Pedra='Spellblade').save(saved.with_suffix('.json'))
        self.assertEqual(self.export(saved), [('Grolm', 'damage', 'Grolm hits a cat')])
        saved.with_suffix('.json').unlink()
        self.assertIsNone(self.export(saved))
        self.assertTrue(self.box.showerror.called)

    def test_a_file_that_cannot_be_written(self):
        first = HIT.format(1)
        self.scan(first)
        self.scan(first, HIT.format(7))
        with mock.patch.object(self.app.filedialog, 'asksaveasfilename', return_value=str(self.d)):
            self.ui.export_csv()
        self.assertTrue(self.box.showerror.called)


if __name__ == '__main__':
    unittest.main()
