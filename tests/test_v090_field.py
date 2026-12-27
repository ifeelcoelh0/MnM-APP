"""What the first session on Windows, in the game, showed (2026-12-27)."""
import csv
import time
import unittest
from pathlib import Path
from unittest import mock

import native
import ocr_engine
from catalog import Catalog
from engine import PartyConfig, interpret_line
from moments import MomentReader, is_chatter
from ocr_source import OCRResult
from reconciler import Reconciler, join_wrapped
from test_v090_companion import GRAPHICAL, PARTY, PERSONAL, AppCase, party

VOLLEY = "Dawnmere's Lesser Arcane Volley hits a tundra wolf for {} points of Magic"


class WrappedLines(unittest.TestCase):
    def setUp(self):
        config = PartyConfig('Tu', ['Dawnmere'])
        self.countable = lambda line: bool(interpret_line(line, config, 0.0).events)

    def join(self, *rows):
        return join_wrapped(list(rows), self.countable)

    def test_two_and_three_rows_are_one_message(self):
        whole = VOLLEY.format(22) + ' Damage.'
        self.assertEqual(self.join(VOLLEY.format(22), 'Damage.', 'Stopped attacking.'), [whole, 'Stopped attacking.'])
        self.assertEqual(self.join("Dawnmere's Lesser Arcane Volley hits a", 'tundra wolf for 22 points of Magic',
                                   'Damage.'), [whole])

    def test_complete_messages_are_never_joined(self):
        rows = ['Damage.', 'You hit a cat for 5 points of damage.', 'You feel strong.', 'You hit a cat for 6 points of damage.']
        self.assertEqual(self.join(*rows), rows)

    def test_a_badly_read_message_is_not_glued_to_the_next(self):
        rows = ['Dawnmere hits a wolf for 15] points of damage.', VOLLEY.format(22), 'Damage.']
        self.assertEqual(self.join(*rows), [rows[0], VOLLEY.format(22) + ' Damage.'])

    def test_only_the_first_part_is_visible(self):
        whole = VOLLEY.format(22) + ' Damage.'
        self.assertEqual(self.join(VOLLEY.format(22)), [whole])
        self.assertEqual(self.join(VOLLEY.format(22), 'You hit a cat for 5 points of damage.')[0], whole)
        # Without the author, or when it can still be healing, nothing is assumed.
        for rows in (['22 points of Magic Damage.'], ['Damage.'], [VOLLEY.format(22).rsplit(' ', 1)[0]]):
            self.assertEqual(self.join(*rows), rows)

    def test_a_part_that_appears_later_does_not_count_again(self):
        r, old = Reconciler(self.countable), ['You hit a cat for 1 points of damage.', 'You hit a dog for 2 points of damage.']
        counted = []
        for rows in (old, [*old, VOLLEY.format(22)], [*old, VOLLEY.format(22), 'Damage.'],
                     [old[1], VOLLEY.format(22), 'Damage.', VOLLEY.format(22), 'Damage.'],
                     ['Damage.', VOLLEY.format(22), 'Damage.', 'You hit a cat for 3 points of damage.']):
            counted += r.feed(self.join(*rows))[0]
        self.assertEqual(counted, [VOLLEY.format(22) + ' Damage.'] * 2 + ['You hit a cat for 3 points of damage.'])


class RealMessages(unittest.TestCase):
    def setUp(self):
        self.reader = MomentReader(PartyConfig('Tu', ['Grolm']), Catalog.load())

    def test_formats_seen_in_the_game(self):
        for line, expected in {
            'You slash a wolf but they absorb the attack,': ('absorb', 'Tu', 'Slash', 'a wolf'),
            'You try to slash a wolf, but a wolf parries!': ('miss', 'Tu', 'Slash', 'a wolf'),
            'You try to slash a wolf, but a wolf dodges!': ('miss', 'Tu', 'Slash', 'a wolf'),
            'a wolf tries to hit YOU, but misses!': ('miss', 'a wolf', 'Hit', 'Tu'),
            'Your Arcane Frailty wears off of a wolf.': ('effect_end', 'Tu', 'Arcane Frailty', 'a wolf'),
            'a wolf’s arcane defenses weaken.': ('effect_start', '', 'Arcane Frailty', 'a wolf'),
            'Your party member Grolm has slain a wolf!': ('death', 'Grolm', '', 'a wolf'),
            'You have slain a sacramirl': ('death', 'Tu', '', 'a sacramir'),
            'You have slain a ghoul!': ('death', 'Tu', '', 'a ghoul'),
            'a wolf resists your Arcane Infusion Procl': ('resist', 'Tu', 'Arcane Infusion Proc', 'a wolf'),
            'Your spell fizzles!': ('fizzle', 'Tu', '', ''),
        }.items():
            m = self.reader.read(line, 0.0)
            self.assertEqual(m and (m.kind, m.actor, m.ability, m.target), expected, line)

    def test_chatter_is_told_from_what_is_still_unknown(self):
        self.assertTrue(is_chatter('You unleash a flurry of strikes,'))
        self.assertFalse(is_chatter("a wolf's movements begin to slow."))

    def test_you_and_one_point_are_not_corrections(self):
        config = PartyConfig('Tu')
        for line in ('a wolf hits YOU for 9 points of damage.', 'You slash a wolf for 1 point of damage.'):
            event = interpret_line(line, config, 0.0).events[0]
            self.assertEqual((event.confidence, event.corrections), ('confirmed', ''), line)

    def test_rn_read_instead_of_m(self):
        event = interpret_line('You slash a wolf for 89 points of Magic Darnage.', PartyConfig('Tu'), 0.0).events[0]
        self.assertEqual((event.amount, event.confidence), (89, 'corrected'))


class Corrections(unittest.TestCase):
    def test_another_ability_never_changes_an_amount(self):
        r = Reconciler()
        old = ['You hit a cat for 1 points of damage.', 'You hit a dog for 2 points of damage.']
        r.feed(old)
        infusion = 'Your Arcane Infusion hits a tundra wolf for 29 points of Magic Damage.'
        strike = 'Your Phase Strike hits a tundra wolf for 32 points of Magic Damage.'
        self.assertEqual(r.feed([*old, infusion])[0], [infusion])
        for _ in range(3):
            r.feed([*old, strike])
            self.assertEqual(r.corrections, [])

    def test_lines_missing_from_the_bottom_are_not_counted_again(self):
        """In the game, three rows were read as one and then came back."""
        r, hit = Reconciler(), 'You slash a tundra wolf for {} points of damage.'.format
        old = [hit(n) for n in (47, 71, 23, 34)]
        r.feed(old)
        self.assertEqual(r.feed([*old, hit(27), hit(59)])[0], [hit(27), hit(59)])
        self.assertEqual(r.feed(old), ([], 'unclear'))
        self.assertEqual(r.feed([*old, hit(27), hit(59), hit(6)])[0], [hit(6)])

    def test_two_equal_attacks_in_a_row_are_two(self):
        r, hit = Reconciler(), 'You slash a tundra wolf for {} points of damage.'.format
        old = [hit(1), hit(2), hit(3)]
        r.feed(old)
        self.assertEqual(r.feed([*old, hit(71), hit(71)])[0], [hit(71)] * 2)
        self.assertEqual(r.feed([*old, hit(71), hit(71)])[0], [])
        self.assertEqual(r.feed([*old[1:], hit(71), hit(71), hit(71)])[0], [hit(71)])


class EngineCase(unittest.TestCase):
    TSV = ('level\tpage\n5\t1\t1\t1\t1\t1\t0\t10\t9\t10\t96\tYou\n5\t1\t1\t1\t1\t2\t0\t10\t9\t10\t96\thit\n'
           '5\t1\t1\t1\t2\t1\t0\t40\t9\t10\t96\tDamage.\n')

    def test_words_become_lines_with_their_place(self):
        self.assertEqual(ocr_engine.lines_of(self.TSV), [(15, 'You hit'), (45, 'Damage.')])

    def test_the_program_is_used_when_the_library_fails(self):
        from PIL import Image
        engine = ocr_engine.Engine('', 5)
        with mock.patch.object(ocr_engine, 'WORKER', Path('does-not-exist.py')), \
                mock.patch('pytesseract.image_to_data', return_value=self.TSV) as program, self.assertLogs('mnm'):
            for _ in range(3):
                self.assertEqual(len(engine.read(Image.new('L', (20, 20)))), 2)
        self.assertEqual((program.call_count, engine.failures), (3, 2))


class ClickThrough(unittest.TestCase):
    def test_the_inner_window_is_never_changed(self):
        for outer, changed in (('0x10', False), ('0x0', False), ('0x20', True)):
            window = mock.Mock(**{'winfo_id.return_value': 0x10, 'wm_frame.return_value': outer})
            user32 = mock.Mock(**{'GetWindowLongPtrW.return_value': 0})
            with mock.patch.object(native, 'WINDOWS', True), mock.patch.object(native, '_user32', return_value=user32):
                native.set_click_through(window, True)
            self.assertEqual([c.args[0] for c in user32.SetWindowLongPtrW.call_args_list], [0x20] if changed else [])


@GRAPHICAL
class FieldApp(AppCase):
    def setUp(self):
        super().setUp()
        party(Pedra='Spellblade').save(self.d / 'config.json')
        self.ui = self.open()
        self.ui.region = dict(left=0, top=0, width=300, height=200)
        self.ui.party_region = dict(self.ui.region, top=300)

    def scan(self, window, *lines):
        self.ui.process_scan(OCRResult(list(lines)), time.time(), 0.0, window)

    def test_a_wrapped_line_counts_once(self):
        old = 'Grolm hits a cat for 1 points of damage.'
        self.scan(PARTY, old)
        for _ in range(3):
            self.scan(PARTY, old, "Grolm's Lesser Arcane Volley hits a tundra wolf for 22 points of Magic", 'Damage.')
        self.assertEqual(self.ui.get_report()['totals']['Grolm']['damage'], 22)

    def test_a_name_read_well_later_still_counts(self):
        old = 'You hit a cat for 1 points of damage.'
        self.scan(PERSONAL, old)
        self.scan(PERSONAL, old, 'Yuur Heal heals Grolm for 12 Health.')
        self.scan(PERSONAL, old, 'Your Heal heals Grolm for 12 Health.')
        self.assertEqual(sum(n for _, n in self.ui.personal.heal_target.values()), 12)

    def test_a_blessing_counts_for_who_strikes_with_it(self):
        old = 'Grolm hits a cat for 1 points of damage.'
        self.scan(PERSONAL, old)
        self.scan(PARTY, old)
        self.scan(PERSONAL, old, 'Your Sanctified Weapon hits a cat for 22 points of Holy Damage.')
        self.scan(PARTY, old, "Grolm's Sanctified Weapon hits a cat for 31 points of Holy Damage.")
        totals = self.ui.get_report()['totals']
        self.assertEqual((totals['Pedra']['damage'], totals['Grolm']['damage']), (22, 31))
        self.assertEqual(self.ui.config.class_of('Pedra'), 'Spellblade')
        self.assertEqual(self.ui.catalog.suggest_class(['Sanctified Weapon', 'Sanctified Weapon II']), '')

    def test_the_csv_has_the_moments_and_what_was_not_understood(self):
        old = 'You hit a cat for 1 points of damage.'
        self.scan(PERSONAL, old)
        self.scan(PERSONAL, old, 'You hit a cat for 5 points of damage.', 'a cat resists your Phase Strike!',
                  'You feel strong.', 'Stopped attacking.')
        path = self.d / 'out.csv'
        with mock.patch.object(self.app.filedialog, 'asksaveasfilename', return_value=str(path)):
            self.ui.export_csv()
        rows = list(csv.DictReader(path.read_text(encoding='utf-8-sig').splitlines(), delimiter=';'))
        self.assertEqual([(r['kind'], r['raw'], r['window']) for r in rows], [
            ('damage', 'You hit a cat for 5 points of damage.', PERSONAL),
            ('resist', 'a cat resists your Phase Strike!', PERSONAL), ('unread', 'You feel strong.', PERSONAL)])


if __name__ == '__main__':
    unittest.main()
