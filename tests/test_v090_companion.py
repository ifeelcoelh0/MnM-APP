"""v0.9: ability base, two in-game windows, moments and timers."""
import json
from pathlib import Path
import sqlite3
import time
import unittest

from PIL import Image, ImageDraw

from catalog import CATEGORIES, CLASSES, SHIPPED_FILE, Catalog, read_import
from combat_context import AbilityBook
from engine import Event, PartyConfig, PartyStats, interpret_line
from moments import MomentReader, Resists
from ocr_source import Ink, OCRResult, RowMemory
from safe_store import write_json
from session_history import inspect_archive
from tests_support import GRAPHICAL, AppCase, Folder
import timers
from timers import TimerBoard
from windows import COMBINED, PARTY, PERSONAL, counts_here, covered

BASE = Catalog.load()


def party(**classes):
    return PartyConfig('Pedra', ['Grolm', 'Dawnmere'], {'Kobo': 'Pedra', 'Rato': 'Grolm'}, {}, classes)


class ShippedBase(unittest.TestCase):
    def test_every_class_is_present_and_the_licence_travels_with_the_data(self):
        self.assertEqual({a.class_name for a in BASE.abilities} - {''}, set(CLASSES))
        self.assertTrue(all(a.category in CATEGORIES for a in BASE.abilities))
        raw = json.loads(SHIPPED_FILE.read_text(encoding='utf-8'))
        self.assertIn('BY-NC-SA', raw['sources'][raw['default_source']]['licence'])
        self.assertTrue(all(a.source in raw['sources'] for a in BASE.abilities))
        self.assertTrue((SHIPPED_FILE.parent / 'DATA_LICENCE.md').exists())

    def test_missing_or_damaged_base_only_warns(self):
        notices = []
        empty = Catalog.load(notices=notices, shipped=Path('missing.json'))
        self.assertEqual((empty.abilities, len(notices)), ([], 1))
        book = AbilityBook(catalog=empty)
        event = interpret_line("Grolm's Rend IV hits a bat for 9 points of damage.", party(), 1.0, book).events[0]
        self.assertEqual((event.amount, event.ability), (9, 'Rend IV'))

    def test_abilities_of_the_first_real_session_have_a_class(self):
        for name, class_name in {'Electric Arc': 'Spellblade', 'Lesser Arcane Volley': 'Wizard', 'Reckoning II': 'Cleric',
                                 'Righteous Strike': 'Cleric', 'Ghostly Miasma': 'Shaman'}.items():
            self.assertEqual({a.class_name for a in BASE.find(name)}, {class_name}, name)
        # Sanctified Weapon is a Cleric's blessing that also shows on the others.
        self.assertEqual(BASE.suggest_class(['Infused Slash IV', 'Phase Strike', 'Arcane Spear III',
                                             'Sanctified Weapon']), 'Spellblade')
        self.assertEqual(BASE.suggest_class(['Censuring Strike III', 'Purifying Blow II', 'Psychic Choke',
                                             'Sanctified Weapon']), 'Inquisitor')
        self.assertEqual(BASE.suggest_class(['Holy Strike', 'Sanctified Weapon', 'Reckoning II']), 'Cleric')
        self.assertEqual(BASE.suggest_class(['Iceblast', 'Lesser Arcane Volley']), 'Wizard')

    def test_rank_duration(self):
        omen = BASE.find('Omen of Lethargy V')[0]
        self.assertEqual((omen.duration('II'), omen.duration('V')), (60, 90))

    def test_class_suggestion_needs_two_exclusive_abilities(self):
        self.assertEqual(BASE.suggest_class(['Rend IV', 'Feint II', 'Kick']), 'Fighter')
        self.assertEqual(BASE.suggest_class(['Rend IV', 'Kick']), '')
        self.assertEqual(BASE.suggest_class(['Rend I', 'Rend II', 'Rend III']), '')


class ReadingWithTheBase(Folder):
    def test_correction_never_touches_the_amount(self):
        book = AbilityBook(catalog=BASE)
        for text, name, confidence in (('Rending Cot III', 'Rending Cut III', 'corrected'),
                                       ('Rend 1V', 'Rend IV', 'corrected'),
                                       ('Shield Bash MI', 'Shield Bash MI', 'uncertain_ability')):
            e = interpret_line(f"Grolm's {text} hits a bat for 135 points of damage.", party(), 1.0, book).events[0]
            self.assertEqual((e.amount, e.ability, e.confidence), (135, name, confidence))

    def test_three_strokes_are_not_a_known_rank_two(self):
        book = AbilityBook(catalog=BASE)
        book.observe('Dawnmere', 'Rending Cut II')
        self.assertEqual(book.normalize('Dawnmere', 'Rending Cut IIT'), ('Rending Cut IIT', 'uncertain rank or name'))
        book.observe('Dawnmere', 'Reave III')
        self.assertEqual(book.normalize('Dawnmere', 'Reave IIT')[0], 'Reave III')

    def test_class_decides_between_similar_names(self):
        classes = {'Fogo': 'Elementalist'}
        book = AbilityBook(catalog=BASE, class_of=lambda n: classes.get(n, ''))
        self.assertEqual(book.normalize('Fogo', 'Hammer of Lght')[0], 'Hammer of Lght')
        self.assertEqual(book.normalize('Outro', 'Hammer of Lght')[0], 'Hammer of Light')
        self.assertEqual(book.normalize('Outro', 'Elemental Blash')[0], 'Elemental Blash')  # Blast or Flash

    def test_unlisted_name_needs_three_readings_in_two_sessions(self):
        path = self.d / 'a.json'
        book = AbilityBook(path, catalog=BASE)
        for _ in range(5):
            book.observe('Grolm', 'Golpe Novo')
        self.assertNotIn('Golpe Novo', book.known['Grolm'])
        book.save()
        again = AbilityBook(path, catalog=BASE)
        again.session = 'outra'
        again.observe('Grolm', 'Golpe Novo')
        self.assertIn('Golpe Novo', again.known['Grolm'])
        self.assertEqual(again.pending['Grolm'], {})

    def test_damaged_ranks_learned_before_are_dropped(self):
        path = self.d / 'a.json'
        write_json(path, {'version': 1, 'players': {'Grolm': ['Shield Bash MI', 'Shield Bash II', 'Slash']}})
        self.assertEqual(AbilityBook(path, catalog=BASE).known['Grolm'], {'Shield Bash II', 'Slash'})


class Import(Folder):
    def test_csv_with_messages_survives_a_restart_and_wins(self):
        source = self.d / 'novas.csv'  # with the column names of the Portuguese versions
        source.write_text('classe;habilidade;categoria;duracao_s;mensagem_inicio;mensagem_fim\n'
                          'Enchanter;Mesmerize;Mezz;45;{target} dorme profundamente.;{target} deixou de dormir.\n'
                          'Druida;Coisa;Buff;10;;\nBard;Nova Canção;Buff;10;;\nBard;Nova Cancao;Buff;1,5;;\n',
                          encoding='utf-8-sig')
        accepted, refused = read_import(source)
        self.assertEqual((len(accepted), len(refused)), (1, 3))
        catalog = Catalog(BASE.abilities, self.d / 'c.json')
        catalog.add(accepted)
        again = Catalog(BASE.abilities, self.d / 'c.json')
        self.assertEqual(again.find('Mesmerize', 'Enchanter')[0].duration_s, 45)
        self.assertEqual(again.find('Mesmerize', 'Inquisitor')[0].duration_s, 30)
        m = MomentReader(party(Pedra='Enchanter'), again).read('a bat dorme profundamente.', 1.0)
        self.assertEqual((m.kind, m.ability, m.target), ('effect_start', 'Mesmerize', 'a bat'))

    def test_wrong_file_is_explained(self):
        (self.d / 'x.csv').write_text('a,b\n1,2\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'class'):
            read_import(self.d / 'x.csv')

    def test_the_example_is_accepted(self):
        accepted, refused = read_import(SHIPPED_FILE.with_name('import_example.csv'))
        self.assertEqual(([(a.category, a.duration_s, a.breaks_on_damage) for a in accepted], refused),
                         ([('mez', 30, True), ('debuff', 60, False)], []))


class TwoWindows(Folder):
    def test_each_result_belongs_to_exactly_one_window(self):
        for owner in ('Pedra', 'Grolm'):
            for kind in ('damage', 'incoming', 'healing'):
                self.assertTrue(counts_here(COMBINED, owner, kind, 'Pedra'))
                self.assertEqual(sum(counts_here(w, owner, kind, 'Pedra') for w in (PERSONAL, PARTY)), 1)
        self.assertTrue(counts_here(PERSONAL, 'Pedra', 'damage', 'Pedra'))
        self.assertTrue(counts_here(PARTY, 'Grolm', 'damage', 'Pedra'))

    def test_overlay_over_a_window(self):
        regions = {PERSONAL: dict(left=0, top=0, width=100, height=50), PARTY: dict(left=0, top=60, width=100, height=50)}
        self.assertEqual(covered((90, 40, 50, 15), regions), [PERSONAL])
        self.assertEqual(covered((100, 0, 50, 200), regions), [])

    def test_084_session_is_migrated_with_a_copy(self):
        path = self.d / 'current.sqlite3'
        stats = PartyStats(party(), path)
        stats.add(Event(100.0, 'Grolm', 'damage', 7, 'Rend', 'a bat'))
        for statement in ('ALTER TABLE events DROP COLUMN window', 'ALTER TABLE rejected_lines DROP COLUMN window',
                          'DROP TABLE moments', 'PRAGMA user_version=3'):
            stats.db.execute(statement)
        stats.db.commit()
        stats.close()
        stats = PartyStats(party(), path)
        self.addCleanup(stats.close)
        self.assertEqual(stats.report(now=101)['totals']['Grolm']['damage'], 7)
        self.assertEqual(next(stats.iter_events()).window, '')
        copy = sqlite3.connect(self.d / 'current.before-0.9.sqlite3')
        self.addCleanup(copy.close)
        self.assertEqual(copy.execute('PRAGMA user_version').fetchone()[0], 3)

    def test_late_member_is_recovered_only_from_the_party_window(self):
        with_db = PartyStats(PartyConfig('Pedra', ['Novo'], {}, {}), self.d / 's.sqlite3')
        self.addCleanup(with_db.close)
        line = 'Novo hits a bat for 5 points of damage.'
        with_db.add_rejected([(1.0, line, 'unconfigured_actor', PERSONAL), (1.0, line, 'unconfigured_actor', PARTY)])
        with_db.recover(with_db.recoverable(['Novo']))
        self.assertEqual([(e.amount, e.window) for e in with_db.iter_events()], [(5, PARTY)])


class Moments(unittest.TestCase):
    def setUp(self):
        self.reader = MomentReader(party(Pedra='Enchanter'), BASE)

    def read(self, line):
        m = self.reader.read(line, 1.0)
        return m and (m.kind, m.actor, m.ability, m.target)

    def test_lines_without_amount(self):
        for line, expected in {
            'Grolm tries to hit a bat, but misses!': ('miss', 'Grolm', 'Hit', 'a bat'),
            "a dunes madman's casting is interrupted.": ('interrupt', 'a dunes madman', '', ''),
            'Your casting is interrupted.': ('interrupt', 'Pedra', '', ''),
            'a bat awakens.': ('awaken', '', '', 'a bat'),
            'a bat has been slain by Grolm!': ('death', 'Grolm', '', 'a bat'),
            'a bat has been mesmerized.': ('effect_start', '', 'Mesmerize', 'a bat'),
            'a bat is no longer mesmerized.': ('effect_end', '', 'Mesmerize', 'a bat'),
            'a bat resisted your Exhaustion II.': ('resist', 'Pedra', 'Exhaustion II', 'a bat'),
        }.items():
            self.assertEqual(self.read(line), expected, line)

    def test_amounts_and_prose_are_not_moments(self):
        for line in ('You hit a bat for 5 points of damage.', 'Welcome to the game', '', '...'):
            self.assertIsNone(self.read(line))

    def test_percentage_needs_successful_attempts(self):
        lines = ['a bat resisted your Exhaustion.', 'a bat resisted your Mesmerize.',
                 'a bat has been mesmerized.', 'a rat has been mesmerized.', 'a cat has been mesmerized.']
        seen = Resists('Pedra')
        for line in lines:
            seen.add(self.reader.read(line, 1.0))
        table = {r['ability']: r for r in seen.rows()}
        self.assertEqual((table['Mesmerize']['attempts'], table['Mesmerize']['percent']), (4, 25))
        self.assertIsNone(table['Exhaustion']['percent'])


class Timers(unittest.TestCase):
    def setUp(self):
        self.config = party(Pedra='Enchanter')
        self.reader = MomentReader(self.config, BASE)
        self.board = TimerBoard(self.config, BASE)

    def say(self, line, at):
        self.board.on_moment(self.reader.read(line, at))

    def test_mez_counts_down_from_the_capture_time_and_ends(self):
        self.say('Lord Bat has been mesmerized.', 100.0)
        view = self.board.active(112.0)[0].view(112.0)
        self.assertEqual((view['group'], view['remaining'], view['duration'], view['estimated'], view['warning']),
                         ('mez', 18, 30, False, False))
        self.assertTrue(self.board.active(126.0)[0].warning(126.0))
        self.say('Lord Bat is no longer mesmerized.', 127.0)
        self.assertEqual(self.board.active(127.0), [])

    def test_damage_marks_a_mez_but_does_not_end_it(self):
        self.say('Lord Bat has been mesmerized.', 100.0)
        self.board.on_damage('Lord Bat', 99.0)  # the other window is read later
        self.assertFalse(self.board.active(101.0)[0].estimated)
        self.board.on_damage('lord bat', 105.0)
        self.assertEqual(self.board.active(106.0)[0].reasons, [timers.MAY_HAVE_BROKEN])
        self.say('Lord Bat awakens.', 107.0)
        self.assertEqual(self.board.active(107.0), [])

    def test_same_name_and_death_are_estimates_for_common_monsters(self):
        self.say('a bat has been mesmerized.', 100.0)
        self.say('a bat has been mesmerized.', 110.0)
        first, second = self.board.active(110.0)
        self.assertEqual([(t.remaining(110.0), t.label, t.reasons) for t in (first, second)],
                         [(20, 'a bat', [timers.SAME_NAME]), (30, 'a bat (2)', [timers.SAME_NAME])])
        self.say('a bat awakens.', 110.5)
        self.assertEqual([t.label for t in self.board.active(110.5)], ['a bat (2)'])
        self.say('a bat has been mesmerized.', 130.0)  # repeated near its end: the same one
        timer, = self.board.active(130.0)
        self.assertEqual((timer.remaining(130.0), timer.label), (30, 'a bat (2)'))
        self.board.clear()
        self.say('a bat has been mesmerized.', 110.0)
        self.say('a bat has been slain by Grolm.', 111.0)
        self.assertIn(timers.MAY_HAVE_DIED, self.board.active(112.0)[0].reasons)
        self.say('Lord Bat has been mesmerized.', 112.0)
        self.say('Lord Bat has been slain by Grolm.', 113.0)
        self.assertEqual([t.target for t in self.board.active(114.0)], ['a bat'])

    def test_order_expiry_and_reading_gap(self):
        self.board.start_by_hand("Vespyra's Veil", 'Pedra', 100.0)
        self.board.start_by_hand('Exhaustion II', 'a bat', 100.0)
        self.board.start_by_hand('Mesmerize', 'a rat', 101.0)
        self.assertEqual([t.group for t in self.board.active(102.0)], ['mez', 'debuff', 'buff'])
        self.assertEqual([t.group for t in self.board.active(140.0)], ['debuff', 'buff'])
        self.board.on_reading_gap()
        self.assertTrue(all(timers.READING_GAP in t.reasons for t in self.board.active(141.0)))

    def test_what_gets_no_timer(self):
        self.assertIsNone(self.board.start_by_hand('Gate', 'Pedra', 1.0))
        self.assertIsNone(self.board.start_by_hand('Nada Disto', 'a bat', 1.0))
        self.assertIsNone(self.board.start('Exhaustion', 'Pedra', 1.0))  # debuffs on the user

    def test_unknown_duration_shows_elapsed_time(self):
        self.board.start_by_hand('Root', 'a bat', 100.0)
        view = self.board.active(107.0)[0].view(107.0)
        self.assertEqual((view['remaining'], view['elapsed'], view['estimated']), (None, 7, True))
        self.assertEqual(self.board.active(100.0 + timers.FORGET_UNKNOWN_S + 1), [])


class RowReuse(unittest.TestCase):
    """Rows are drawn as bars; the length of each bar is its 'text'."""
    def setUp(self):
        self.fresh()
        self.wrong = {}

    def fresh(self, **kw):
        self.memory, self.asked = RowMemory(**kw), []
        self.memory.REREAD_S = 0

    def screen(self, *lengths, border=False, noise=False):
        image = Image.new('RGB', (200, 100), (10, 10, 10))
        d = ImageDraw.Draw(image)
        for i, n in enumerate(lengths):
            d.rectangle((5, 5 + 15 * i, 5 + n, 13 + 15 * i), fill=(240, 240, 240))
        if border:
            d.rectangle((0, 0, 199, 99), outline=(120, 120, 120))
        if noise:
            d.line((190, 0, 199, 99), fill=(200, 0, 0))
        return image

    def recognise(self, image):
        lines = []
        for top, bottom in Ink(image).bands:
            row = image.crop((0, top + 2, 200, top + 3)).convert('L').point(lambda v: 255 * (v > 200))
            n = row.getbbox()[2] - row.getbbox()[0] - 1
            lines.append(((top + bottom) / 2, str(self.wrong.pop(n, n))))
        self.asked.append(len(lines))
        return lines

    def read(self, *lengths, **kw):
        return self.memory.read(self.screen(*lengths, **kw), self.recognise)

    def test_only_new_rows_are_read_and_every_row_twice(self):
        for border in (False, True):
            self.fresh()
            self.assertEqual(self.read(20, 30, 40, 50, border=border), ['20', '30', '40', '50'])
            self.assertEqual(self.read(30, 40, 50, 60, border=border), ['30', '40', '50', '60'])
            self.assertEqual(self.read(40, 50, 60, 70, border=border), ['40', '50', '60', '70'])
            self.assertEqual(self.read(40, 50, 60, 70, border=border), ['40', '50', '60', '70'])
            self.assertIsNone(self.read(40, 50, 60, 70, border=border))
            self.assertEqual(self.read(50, 60, 70, 70, border=border), ['50', '60', '70', '70'])
            self.assertEqual(self.asked, [4, 4, 2, 1, 1])  # every row twice, none a third time

    def test_a_reading_is_reused_only_after_two_agree(self):
        self.wrong = {60: 99}
        self.read(20, 30, 40, 60)
        self.assertEqual(self.read(20, 30, 40, 60)[-1], '60')
        self.assertEqual(self.read(20, 30, 40, 60)[-1], '60')
        self.assertIsNone(self.read(20, 30, 40, 60))  # nothing new to say
        self.assertEqual(self.asked, [4, 4, 1])

    def test_a_line_nobody_understands_gets_more_readings(self):
        self.fresh(legible=lambda text: text != '60')
        for _ in range(9):
            self.read(20, 30, 40, 60)
        self.assertEqual(self.asked, [4, 4, 1, 1, 1, 1])

    def test_rows_that_cannot_be_separated_are_read_whole(self):
        whole, bright = [], Image.new('RGB', (200, 100), (240, 240, 240))
        lines = self.memory.read(bright, lambda im: whole.append(im.size) or [(5, 'a'), (20, 'b')])
        self.assertEqual((lines, whole, self.memory.rows), (['a', 'b'], [(200, 100)], []))
        self.assertTrue(self.memory.whole)

    def test_rows_are_known_over_a_moving_background(self):
        def read(shift):
            image = self.screen(20, 30, 40, 60)
            ground = Image.linear_gradient('L').resize((200, 100)).point(lambda v: 20 + (v + shift) % 60)
            ink = image.convert('L').point(lambda v: 255 * (v > 200))
            return self.memory.read(Image.composite(image, Image.merge('RGB', [ground] * 3), ink), self.recognise)
        for shift in (0, 9, 23, 31):
            read(shift)
        self.assertEqual(self.asked, [4, 4])

    def test_another_reading_waits_a_little(self):
        self.memory.REREAD_S = 60
        self.read(20, 30)
        self.assertIsNone(self.read(20, 30))
        self.assertTrue(self.memory.pending)
        self.assertEqual(self.read(20, 30, 40), ['20', '30', '40'])  # a new row takes the others along
        self.assertEqual(self.asked, [2, 3])


@GRAPHICAL
class CompanionApp(AppCase):
    def setUp(self):
        super().setUp()
        party(Pedra='Enchanter').save(self.d / 'config.json')
        region = dict(left=0, top=0, width=300, height=200)
        self.ui = self.open()
        self.ui.region, self.ui.party_region = region, dict(region, top=300)

    def scan(self, window, *lines, at=100.0):
        self.ui.tracker.read(OCRResult(list(lines)), at, 0.0, window)

    def test_same_hit_in_both_windows_counts_once(self):
        old = ['Grolm hits a cat for 1 points of damage.', 'Grolm hits a cat for 2 points of damage.']
        mine = ['You hit a bat for 10 points of damage.', "Kobo hits a bat for 4 points of damage."]
        other = ['Grolm hits a bat for 20 points of damage.', "Rato hits a bat for 3 points of damage."]
        for window in (PERSONAL, PARTY):
            self.scan(window, *old)
            self.scan(window, *old, *mine, *other, at=101.0)
        totals = self.ui.stats.report(now=102)['totals']
        self.assertEqual((totals['Pedra']['damage'], totals['Grolm']['damage']), (14, 23))
        self.assertEqual({(e.owner, e.window) for e in self.ui.stats.iter_events()},
                         {('Pedra', PERSONAL), ('Grolm', PARTY)})
        self.assertEqual(self.ui.health.outcomes['other_window'], 4)

    def test_one_window_still_counts_everything(self):
        self.ui.party_region = None
        self.assertEqual(list(self.ui.regions()), [COMBINED])
        self.scan(COMBINED, 'Grolm hits a cat for 1 points of damage.')
        self.scan(COMBINED, 'Grolm hits a cat for 1 points of damage.', 'You hit a bat for 10 points of damage.',
                  'Grolm hits a bat for 20 points of damage.')
        self.assertEqual(self.ui.stats.event_count, 2)

    def test_personal_window_feeds_timers_and_keeps_unknown_text(self):
        now = time.time()
        first = 'You hit a cat for 1 points of damage.'
        self.scan(PERSONAL, first, at=now)
        self.scan(PERSONAL, first, 'a bat has been mesmerized.', 'a bat resisted your Exhaustion.',
                  'Something never seen before.', at=now)
        self.scan(PERSONAL, first, 'a bat has been mesmerized.', 'a bat resisted your Exhaustion.',
                  'Something never seen before.', at=now + 1)
        self.assertEqual([t.ability for t in self.ui.timers.active(now)], ['Mesmerize'])
        self.assertEqual([m.kind for m in self.ui.stats.moments()], ['effect_start', 'resist'])
        self.assertEqual([r[2:] for r in self.ui.stats.rejected()] or
                         [r[1:] for r in self.ui.tracker.unsaved_rejected], [('Something never seen before.', 'unread', PERSONAL)])
        self.scan(PARTY, 'Grolm hits a cat for 1 points of damage.', at=now + 1)
        self.scan(PARTY, 'Grolm hits a cat for 1 points of damage.', 'Grolm hits a bat for 2 points of damage.', at=now + 2)
        self.assertEqual(self.ui.timers.active(now + 2)[0].reasons, [timers.MAY_HAVE_BROKEN])
        self.ui.main_ui.show_page('combat')
        self.ui.render()
        page = self.ui.main_ui.pages['combat']
        self.assertEqual([row[1:3] for row in page.blocks['mez'][0]._data], [('a bat', 'Mesmerize')])
        self.assertEqual(page.blocks['resists']._shown, [('Exhaustion', '–', '1', '–')])

    def test_personal_numbers_have_only_the_user(self):
        old = 'You hit a cat for 1 points of damage.'
        self.scan(PERSONAL, old)
        self.scan(PERSONAL, old, 'You hit a bat for 10 points of damage.', 'You try to hit a bat, but miss!',
                  "Your Heal heals Grolm for 7 Health.", 'a bat resisted your Exhaustion.', at=101.0)
        self.scan(PARTY, 'Grolm hits a cat for 1 points of damage.')
        self.scan(PARTY, 'Grolm hits a cat for 1 points of damage.', 'Grolm hits a bat for 20 points of damage.', at=101.0)
        mine = self.ui.personal
        self.assertEqual(mine.damage_rows(), [('Hit', 1, 1, 50.0, 10)])
        self.assertEqual((mine.ordered(mine.heal_target), mine.ordered(mine.heal_ability)),
                         ([('Grolm', 1, 7)], [('Heal', 1, 7)]))
        self.assertEqual((mine.last_resist.timestamp, mine.last_resist.target), (101.0, 'a bat'))
        def numbers():
            return {**vars(mine), 'version': 0, 'last_resist': None, 'resists': mine.resists.rows()}
        live = numbers()
        self.ui.tracker.save_events(); self.ui.tracker.save_moments(); self.ui.tracker.rebuild_personal()
        self.assertEqual(live, numbers())

    def test_session_with_only_moments_is_archived(self):
        self.scan(PERSONAL, 'a')
        self.scan(PERSONAL, 'a', 'a bat has been mesmerized.')
        self.ui.check_ocr = lambda: True
        self.ui.start_live = lambda resume=True: True
        self.ui.new_session()
        archive, = (self.d / 'sessions').glob('session_*.sqlite3')
        self.assertEqual(inspect_archive(archive).error, '')
        self.assertEqual(self.ui.stats.moments(), [])

    def test_class_is_saved_and_follows_a_rename(self):
        self.ui.group.set_class('Grolm', 'Fighter')
        self.ui.group.set_my_name('Marinha')
        saved = PartyConfig.load(self.d / 'config.json')
        self.assertEqual(saved.classes, {'Grolm': 'Fighter', 'Marinha': 'Enchanter'})
        self.assertIs(self.ui.timers.config, self.ui.config)

    def test_both_regions_are_saved_and_the_worse_window_is_shown(self):
        self.ui.save_preferences()
        saved = json.loads((self.d / 'ui.json').read_text(encoding='utf-8'))
        self.assertEqual(saved['party_region']['top'], 300)
        self.ui.health.note(PERSONAL, pending_frames=0, last_reconcile_state='matched', last_ocr_wall=50.0)
        self.ui.health.note(PARTY, pending_frames=3, last_reconcile_state='uncertain-no-overlap', last_ocr_wall=10.0)
        self.ui.health.note(PERSONAL, last_reconcile_state='matched', last_ocr_wall=60.0)
        self.assertEqual((self.ui.health.pending_frames, self.ui.health.last_reconcile_state, self.ui.health.last_ocr_wall),
                         (3, 'uncertain-no-overlap', 10.0))

    def test_capture_ends_only_when_both_windows_have_stopped(self):
        self.ui.capturing = True
        self.ui.capture.running = {PERSONAL, PARTY}
        self.ui.capture.messages.put(('stopped', PERSONAL, self.ui.capture.generation))
        self.ui.drain_messages()
        self.assertTrue(self.ui.capturing)
        self.ui.capture.messages.put(('stopped', PARTY, self.ui.capture.generation))
        self.ui.drain_messages()
        self.assertFalse(self.ui.capturing)


if __name__ == '__main__':
    unittest.main()
