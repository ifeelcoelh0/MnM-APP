"""The enemy being fought, its debuffs, the windows of the game, and the pictures."""
import time
import unittest
from unittest import mock

from PIL import Image, ImageDraw, ImageFont

from catalog import CLASSES, Catalog
from durations import DurationBook
from engine import PartyConfig
from game_frames import CODES, Frames, PartyList, class_of, drawn, likeness, red_bars, spelled, split_player
from moments import MomentReader
import places
from targets import Targets
from tests_support import GRAPHICAL, AppCase, Folder
import timers
from windows import COMBINED, MEMBERS, TARGET

BASE = Catalog.load()
FONT = ImageFont.truetype(str(places.FONTS / 'CompanionPixel.ttf'), 16)


def screen(*bars, size=(900, 400)):
    """A game screen with (left, top, text, health in %); health 'far': the dark frame of another zone."""
    image = Image.new('RGB', size, (96, 72, 58))
    d = ImageDraw.Draw(image)
    for left, top, text, health in bars:
        d.rectangle((left - 3, top - 3, left + 163, top + 50), fill=(40, 40, 42))
        far, health = health == 'far', 100 if health == 'far' else health
        if health:
            d.rectangle((left, top, left + round(1.6 * health) - 1, top + 29), fill=(55, 20, 21) if far else (150, 18, 18))
        d.rectangle((left, top + 36, left + 159, top + 46), fill=(17, 18, 51) if far else (20, 20, 220))
        d.text((left + 4, top + 11), text, font=FONT, fill=(245, 240, 235))
    return image


class Reader:
    """Stands for Tesseract: the answers in order, the last one for ever."""
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), 0

    def read(self, _):
        self.asked += 1
        return [(1.0, self.answers.pop(0) if len(self.answers) > 1 else self.answers[0])]


class GameWindows(unittest.TestCase):
    def test_bars_are_found_in_rows_and_in_columns(self):
        for places_ in ([(20, 30), (20, 100), (20, 170)], [(20, 30), (200, 30), (380, 30), (560, 30)]):
            image = screen(*[(x, y, 'GROLM  CLR 12', 100) for x, y in places_])
            self.assertEqual([(b.left, b.top, b.width) for b in red_bars(image)], [(x, y, 160) for x, y in places_])
        self.assertEqual(red_bars(screen()), [])

    def test_target_and_health(self):
        reader = Reader('A WERERAT')
        frames = Frames(TARGET, reader)
        self.assertEqual(frames.target(screen()), ('', 0.0, False))
        seen = [frames.target(screen((40, 30, 'A WERERAT', health))) for health in (100, 60, 20, 5)]
        self.assertEqual([(name, round(health)) for name, health, _ in seen],
                         [('A WERERAT', 100), ('A WERERAT', 60), ('A WERERAT', 20), ('A WERERAT', 5)])
        self.assertEqual(reader.asked, 3)  # the same letters are not read again
        self.assertEqual(frames.target(screen((40, 30, 'A WERERAT', 0)))[0], '')

    def test_a_selected_player_is_not_an_enemy(self):
        self.assertEqual(Frames(TARGET, Reader('GROLM CLR 12')).target(screen((40, 30, 'GROLM  CLR 12', 100)))[0], '')

    def test_party_names_need_equal_readings(self):
        frames = Frames(MEMBERS, Reader('GR0LM CLR 12', 'GROLM CLR 12', 'GRDLM CLR 12', 'GROLM CLR 12', 'GROLM CLR 12'))
        image = screen((40, 30, 'GROLM  CLR 12', 100))
        self.assertEqual([frames.members(image) for _ in range(5)],
                         [PartyList({}, 1)] * 4 + [PartyList({'Grolm': 'Cleric'})])

    def test_an_enemy_in_the_area_does_not_join(self):
        frames = Frames(MEMBERS, Reader('A WERERAT'))
        self.assertEqual([frames.members(screen((40, 30, 'A WERERAT', 100))) for _ in range(4)][-1], PartyList())

    def test_the_pet_is_under_its_owner(self):
        image = screen((40, 30, 'GROLM  CLR 12', 100), (240, 30, 'DROVO WIZ 9', 100))
        ImageDraw.Draw(image).rectangle((240, 81, 399, 92), fill=(150, 18, 18))
        ImageDraw.Draw(image).text((242, 80), 'BRAMBLE', font=FONT, fill=(245, 240, 235))
        frames = Frames(MEMBERS, Reader('GROLM CLR 12', 'DROVO WIZ 9', 'GROLM CLR 12', 'DROVO WIZ 9', 'GROLM CLR 12', 'DROVO WIZ 9', 'BRAMBIE'))
        for _ in range(4):
            found = frames.members(image)
        self.assertEqual(found, PartyList({'Grolm': 'Cleric', 'Drovo': 'Wizard'}, 0, {'Drovo': ['BRAMBIE'] * 3}))
        self.assertGreater(likeness(['BRAMBIE'], 'Bramble'), 0.7)
        self.assertEqual(drawn('Virs'), drawn('Vms'))

    def test_a_party_in_a_row(self):
        """Side by side; low health and a dead player do not take anybody out, an empty place does."""
        texts = ['GROLM  CLR 12', 'DROVO SHM 9', 'MIRRA WIZ']
        def row(*healths):
            return screen(*((20 + 200 * i, 30, text, health) for i, (text, health) in enumerate(zip(texts, healths)) if health is not None))
        frames, everybody = Frames(MEMBERS, None), {'Grolm': 'Cleric', 'Drovo': 'Shaman', 'Mirra': 'Wizard'}
        for i, text in enumerate(texts):
            frames.engine = Reader(text)
            for _ in range(3):
                frames.members(row(*(100 if j == i else None for j in range(3))))
        frames.engine = Reader('NOT ASKED AGAIN 9')
        for healths, expected in (((100, 100, 100), everybody), ((100, 20, 100), everybody), ((100, 0, 60), everybody),
                                  ((100, None, 100), {'Grolm': 'Cleric', 'Mirra': 'Wizard'})):
            self.assertEqual(frames.members(row(*healths)), PartyList(expected), healths)
        self.assertEqual(frames.engine.asked, 0)

    def test_a_member_in_another_zone_and_a_selected_player(self):
        """Neither has a class; only the member has a dark frame."""
        frames = Frames(MEMBERS, Reader(''))
        image = screen((40, 30, 'GROLM  CLR 12', 100), (240, 30, 'DROVO', 'far'), (240, 130, 'MIRRA', 100))
        frames.engine.read = lambda picture, answers=iter(['* GROLM CLR 12', 'MIRRA', 'DROVO'] * 9): [(0, next(answers))]
        for _ in range(3):
            found = frames.members(image)
        self.assertEqual(found, PartyList({'Grolm': 'Cleric', 'Drovo': ''}))
        self.assertEqual(frames.members(screen((40, 30, 'GROLM  CLR 12', 10), (240, 30, 'DROVO', 'far'))), PartyList({'Grolm': 'Cleric', 'Drovo': ''}))
        self.assertEqual(Frames(MEMBERS, Reader('X')).members(screen((40, 30, 'GROLM  CLR 12', 20))).unread, 1)

    def test_names_and_codes(self):
        self.assertEqual(split_player('& DROVO PAL 14'), ('Drovo', 'Paladin'))
        self.assertEqual(split_player('DAWNMERE $PB 37'), ('Dawnmere', 'Spellblade'))
        self.assertIsNone(split_player('A WERERAT'))
        self.assertIsNone(split_player('LORD OF THE BAT'))
        self.assertEqual((class_of('CLB'), class_of('SHN'), class_of('XYZ')), ('Cleric', '', ''))
        self.assertEqual(set(CODES.values()), set(CLASSES))
        self.assertEqual(spelled('A WERERAT'), 'a wererat')
        self.assertEqual(spelled('A WERERAL', ['a wererat', 'a bat']), 'a wererat')
        self.assertEqual(spelled('LORD BAT'), 'Lord Bat')


class WhichEnemy(unittest.TestCase):
    def setUp(self):
        self.targets = Targets()

    def look(self, *healths, start=100.0, name='a bat'):
        return [(self.targets.look(name, h, start + i / 4), self.targets.current(start + i / 4)[1])[1]
                for i, h in enumerate(healths)]

    def test_without_the_window_it_is_the_last_one_attacked(self):
        self.targets.attack('a bat', 100.0)
        self.assertEqual((self.targets.current(110.0), self.targets.current(140.0)), (('a bat', None), ('', None)))
        self.targets.attack('a rat', 111.0)
        self.assertEqual(self.targets.died('a rat'), (True, None))
        self.assertEqual(self.targets.current(112.0), ('', None))

    def test_the_window_wins_and_the_chat_returns_when_it_is_silent(self):
        self.targets.attack('a bat', 100.0)
        self.targets.look('a rat', 100, 100.5)
        self.assertEqual(self.targets.current(101.0)[0], 'a rat')
        self.targets.look('', 0, 101.0)
        self.assertEqual(self.targets.current(101.0), ('', None))
        self.assertEqual(self.targets.current(110.0), ('a bat', None))

    def test_health_going_up_is_another_enemy_and_going_back_is_the_first(self):
        first, *same, second, still, back = self.look(100, 80, 55, 54, 100, 97, 54)
        self.assertEqual((set(same), second != first, still, back), ({first}, True, second, first))

    def test_a_hard_blow_and_a_small_heal_stay_on_the_same_enemy(self):
        self.assertEqual(len(set(self.look(100, 40, 44, 10))), 1)

    def test_who_died(self):
        first, second = self.look(100, 60)[-1], None
        second = self.look(100, 12, start=101.0)[-1]
        self.assertNotEqual(first, second)
        self.assertEqual(self.targets.died('a bat'), (True, second))
        self.assertEqual(self.targets.number_at('a bat', 100.3), first)


class Measured(Folder):
    def fights(self, book, *lengths, at=1000.0):
        for length in lengths:
            book.started('Arcane Frailty', 'a bat', at)
            book.ended('Arcane Frailty', 'a bat', at + length)
            at += 100

    def test_agreement_is_needed(self):
        book = DurationBook()
        self.fights(book, 14.8, 15.2, 0.5)
        self.assertIsNone(book.of('Arcane Frailty'))
        self.fights(book, 15.1, 14.9)
        self.assertEqual(book.of('arcane frailty'), 15)
        self.fights(book, 3, 40, 90, 60)
        self.assertIsNone(book.of('Arcane Frailty'))

    def test_a_gap_in_the_reading_measures_nothing(self):
        book = DurationBook()
        book.started('Arcane Frailty', 'a bat', 1.0)
        book.forget_running()
        book.ended('Arcane Frailty', 'a bat', 16.0)
        self.assertEqual(dict(book.samples), {})

    def test_it_is_kept_and_a_damaged_file_is_not_fatal(self):
        path, notices = self.d / 'durations.json', []
        book = DurationBook(path)
        self.fights(book, 15, 15, 15, 15)
        book.save()
        self.assertEqual(DurationBook(path).of('Arcane Frailty'), 15)
        path.write_text('[]')
        path.with_name(path.name + '.bak').unlink(missing_ok=True)
        self.assertIsNone(DurationBook(path, notices).of('Arcane Frailty'))
        self.assertEqual(len(notices), 1)

    def test_an_end_after_a_death_is_of_another_enemy(self):
        book = DurationBook()
        book.started('Arcane Frailty', 'a bat', 1.0)
        book.started('Arcane Frailty', 'a rat', 1.0)
        book.died('A bat')
        book.ended('Arcane Frailty', 'a bat', 80.0)
        book.ended('Arcane Frailty', 'a rat', 16.0)
        self.assertEqual({k: list(v) for k, v in book.samples.items()}, {'arcane frailty': [15.0]})

    def test_only_unknown_durations_are_measured(self):
        config = PartyConfig('Pedra', [], {}, {}, {'Pedra': 'Spellblade'})
        board = timers.TimerBoard(config, BASE, lambda ability: 40)
        timer = board.start('Implosion', 'a bat', 100.0)
        self.assertEqual((timer.duration, timer.reasons), (40, [timers.MEASURED]))
        self.assertEqual(board.start('Arcane Frailty', 'a bat', 100.0).duration, 15)
        self.assertEqual(board.start_by_hand('Mesmerize', 'a bat', 100.0).duration, 30)

    def test_a_shared_message_only_counts_for_its_class(self):
        line = "a bat's movements begin to slow."
        for class_name, found in (('Spellblade', 'Kinetic Siphon'), ('Druid', None)):
            moment = MomentReader(PartyConfig('Pedra', [], {}, {}, {'Pedra': class_name}), BASE).read(line, 1.0)
            self.assertEqual(moment and moment.ability, found)


class SameName(unittest.TestCase):
    def setUp(self):
        self.board = timers.TimerBoard(PartyConfig('Pedra', [], {}, {}, {'Pedra': 'Spellblade'}), BASE, lambda ability: 15)

    def test_the_window_tells_them_apart(self):
        first = self.board.start('Arcane Frailty', 'a bat', 100.0, mob=1)
        second = self.board.start('Arcane Frailty', 'a bat', 101.0, mob=2)
        again = self.board.start('Arcane Frailty', 'a bat', 102.0, mob=1)  # early, but surely the same one
        self.assertEqual(self.board.active(103.0), [second, again])
        self.assertEqual((first.label, second.label, again.label), ('a bat', 'a bat (2)', 'a bat'))
        self.assertNotIn(timers.SAME_NAME, second.reasons + again.reasons)

    def test_a_proc_that_repeats_renews_its_timer(self):
        self.board.start('Kinetic Siphon', 'a bat', 100.0)
        again = self.board.start('Kinetic Siphon', 'a bat', 105.0)
        self.assertEqual((self.board.active(106.0), again.label, again.remaining(106.0)), ([again], 'a bat', 59.0))

    def test_a_death_takes_the_debuffs_of_that_one(self):
        self.board.start('Arcane Frailty', 'a bat', 100.0)
        self.board.on_target_death('a bat', 101.0)
        self.assertEqual(self.board.active(101.0), [])
        self.board.start('Arcane Frailty', 'a bat', 102.0, mob=1)
        self.board.start('Arcane Frailty', 'a bat', 103.0, mob=2)
        self.board.on_target_death('a bat', 104.0)  # which of the two is not known
        self.assertEqual(len(self.board.active(104.0)), 2)


@GRAPHICAL
class InTheApp(AppCase):
    def setUp(self):
        super().setUp()
        PartyConfig('Pedra', ['Grolm'], {}, {}, {'Pedra': 'Spellblade'}).save(self.d / 'config.json')
        self.ui = self.open()

    def say(self, *lines, at=None):
        self.ui.tracker.ingest_lines(list(lines), at or time.time())
        self.ui.render()
        return self.ui.view

    def test_debuffs_follow_the_enemy(self):
        view = self.say('You hit a bat for 5 points of damage.', "a bat's arcane defenses weaken.")
        self.assertEqual((view.target, [row[:2] for row in view.on_target], view.elsewhere),
                         ('a bat', [('weaken', 'Arcane Frailty')], []))
        view = self.say('You hit a rat for 5 points of damage.')
        self.assertEqual((view.target, view.on_target, [row[1] for row in view.elsewhere]), ('a rat', [], ['Arcane Frailty: a bat']))
        view = self.say('You hit a bat for 5 points of damage.', 'You have slain a bat!')
        self.assertEqual((view.target, view.on_target, view.elsewhere), ('', [], []))

    def test_known_debuffs_count_down_at_once(self):
        now = time.time()
        view = self.say('You hit a bat for 5 points of damage.', "a bat's movements begin to slow.",
                        'a bat adheres to the ground.', at=now)
        self.assertEqual({row[1]: row[2] for row in view.on_target}, {'Kinetic Siphon': '60 s', 'Kinetic Adherence': '5 s'})
        view = self.say('Your Kinetic Adherence wears off of a bat.', at=now + 0.1)
        self.assertEqual([row[1] for row in view.on_target], ['Kinetic Siphon'])

    def test_hits_of_others_and_damage_shields_do_not_choose_it(self):
        view = self.say('You hit a bat for 5 points of damage.', 'Grolm hits a rat for 5 points of damage.',
                        'Your Damage Shield hits a cat for 5 points of damage.')
        self.assertEqual(view.target, 'a bat')

    def test_the_target_window_and_the_party_list(self):
        now = time.time()
        for item in ((TARGET, ('A BAT', 100.0, False), now, self.ui.capture.generation),
                     (MEMBERS, PartyList({'Grolm': 'Cleric', 'Drovo': 'Wizard'}), now, self.ui.capture.generation)):
            self.ui.capture.messages.put(item)
        self.ui.drain_messages()
        self.ui.group.look()
        self.assertEqual(self.say().target, 'a bat')
        self.assertEqual(self.ui.group.suggestions, [])  # nothing to ask: the game says so
        self.assertEqual((self.ui.config.players, self.ui.config.class_of('Drovo')), (['Grolm', 'Drovo'], 'Wizard'))
        self.ui.tracker.follow_target(('GROLM', 100.0, False), now + 1)  # a friend
        self.assertEqual(self.ui.targets.current(now + 1)[0], '')

    def seen(self, at, unread=0, pets=None, **names):
        self.ui.group.follow_list(PartyList(names, unread, pets or {}), at)
        return self.ui.config.players

    def test_the_group_follows_the_party_list(self):
        ui = self.ui
        ui.group.change(**PartyConfig('Pedra', ['Oldone'], {'Bramble': 'Oldone'}, {}).to_dict())
        self.assertEqual(self.seen(100, Pedra='Spellblade', Grolm='Cleric', Drovo='Wizard'), ['Oldone', 'Grolm', 'Drovo'])
        self.assertEqual((ui.config.class_of('Pedra'), ui.config.class_of('Grolm')), ('Spellblade', 'Cleric'))
        self.seen(105, unread=1, Grolm='Cleric')  # the ones missing can be the one not read
        self.assertEqual(self.seen(111, Grolm='Cleric', Drovo='Wizard'), ['Oldone', 'Grolm', 'Drovo'])
        self.assertEqual(self.seen(121, Grolm='Cleric', Drovo='Wizard'), ['Grolm', 'Drovo'])
        self.assertEqual(ui.config.pets, {})
        self.assertEqual(self.seen(130), ['Grolm', 'Drovo'])  # a loading screen
        self.seen(200, Grolm='Cleric', Oldone='Druid')  # a swap
        self.assertEqual(self.seen(210, Grolm='Cleric', Oldone='Druid'), ['Grolm', 'Oldone'])
        self.assertEqual(ui.config.pets, {'Bramble': 'Oldone'})

    def test_what_the_user_does_by_hand_wins(self):
        ui = self.ui
        ui.group.change(**PartyConfig('Pedra', [], {}, {}).to_dict())
        self.seen(100, Grolm='Cleric', Drovo='Wizard')
        ui.group.remove('Drovo')
        ui.group.add('Mirra')
        self.seen(110, Grolm='Cleric', Drovo='Wizard')
        self.assertEqual(self.seen(130, Grolm='Cleric', Drovo='Wizard'), ['Grolm', 'Mirra'])
        self.seen(140, Grolm='Cleric')
        self.assertEqual(self.seen(150, Grolm='Cleric', Drovo='Wizard'), ['Grolm', 'Mirra', 'Drovo'])  # left and came back

    def test_the_chat_corrects_the_spelling_and_names_the_pets(self):
        ui = self.ui
        ui.group.change(**PartyConfig('Pedra', [], {}, {}).to_dict())
        self.assertEqual(self.seen(100, Vms='Elementalist', Drovo='Wizard'), ['Vms', 'Drovo'])  # VIRS, as it looks
        ui.tracker.ingest_lines(['Virs slashes a bat for 10 points of damage.', 'Virs slashes a bat for 12 points of damage.',
                         'Dorndrak crushes a bat for 20 points of damage.', 'Dorndrak crushes a bat for 21 points of damage.'], 101)
        for at in (103, 105):
            self.seen(at, pets={'Vms': ['"RORNORAK ai', 'aoe Ee']}, Vms='Elementalist', Drovo='Wizard')
        self.assertEqual((ui.config.players, ui.config.pets), (['Virs', 'Drovo'], {'Dorndrak': 'Virs'}))
        self.assertEqual({p: r['damage'] for p, r in ui.get_report()['totals'].items() if r['damage']}, {'Virs': 63})
        ui.group.remove_pet('Dorndrak')
        self.seen(107, pets={'Vms': ['"RORNORAK ai']}, Vms='Elementalist', Drovo='Wizard')
        self.assertEqual(ui.config.pets, {})

    def test_a_full_new_party_takes_the_places_of_the_old_one(self):
        self.ui.group.change(**PartyConfig('Pedra', ['Aaaaron', 'Bbbbert', 'Ccccil', 'Ddddora', 'Eeeevan'], {}, {}).to_dict())
        self.assertEqual(self.seen(100, unread=1, Grolm='', Drovo='', Mirra='', Tormund='', Wilhelm=''),
                         ['Grolm', 'Drovo', 'Mirra', 'Tormund', 'Wilhelm'])

    def test_a_selected_player_shows_only_once_it_is_fought(self):
        now = time.time()
        for name, shown in (('TORMUND', ''), ('LORD GOR', 'Lord Gor'), ('A BAT', 'a bat')):
            self.ui.tracker.follow_target((name, 100.0, False), now)
            self.assertEqual(self.ui.targets.current(now)[0], shown)
        self.say('You hit Tormund for 10 points of damage.', at=now)
        self.ui.tracker.follow_target(('TORMUND', 90.0, False), now)
        self.assertEqual(self.ui.targets.current(now)[0], 'Tormund')

    def test_the_areas_are_optional_and_kept(self):
        area = {'left': 0, 'top': 0, 'width': 300, 'height': 60}
        rows = self.ui.main_ui.pages['settings'].frames
        self.assertEqual((self.ui.areas(), rows.lines[TARGET][0].cget('text')), ({}, 'Not chosen'))
        self.ui.region, self.ui.frame_regions = dict(area), {TARGET: dict(area)}
        self.ui.show_regions()
        self.assertEqual((set(self.ui.areas()), list(self.ui.regions())), ({COMBINED, TARGET}, [COMBINED]))
        self.assertEqual(rows.lines[TARGET][0].cget('text'), 'Ready')
        self.ui.save_preferences()
        self.ui.close()
        self.ui = self.open()
        self.assertEqual(self.ui.frame_regions, {TARGET: area})
        self.ui.clear_frame_region(TARGET)
        self.assertEqual(self.ui.frame_regions, {})

    def test_a_failure_there_never_stops_the_counting(self):
        import threading
        stop = threading.Event()
        with mock.patch('mss.mss', side_effect=OSError('no screen')), mock.patch('capture.MAX_CAPTURE_FAILURES', 2):
            self.ui.capture.frames_loop(stop, self.ui.capture.generation, '', {TARGET: {}})
        self.ui.capturing = True
        self.ui.drain_messages()
        self.assertTrue(self.ui.capturing)
        self.assertEqual(self.ui.health.error_count, 2)
        self.ui.capturing = False

    def test_choosing_a_class_from_the_list(self):
        page = self.ui.main_ui.pages['group']
        self.ui.main_ui.show_page('group')
        self.ui.root.update()
        picker = page.my_class
        picker.open()
        self.ui.root.update()
        self.assertEqual([value for value, _ in picker.opened.cells], [*CLASSES, ''])
        picker.opened.mark(CLASSES.index('Druid'))
        picker.opened.event_generate('<Return>')
        self.ui.root.update()
        self.assertEqual((self.ui.config.class_of('Pedra'), picker.get(), picker.opened), ('Druid', 'Druid', None))
        picker.open()
        self.ui.root.update()
        picker.opened.event_generate('<Escape>')
        self.assertIsNone(picker.opened)

    def test_every_class_has_a_picture(self):
        from ui.icons import ART, KINDS, draw
        self.assertLessEqual({*CLASSES, 'pet', *KINDS.values()}, set(ART))
        self.assertLessEqual(set(timers.GROUP), set(KINDS))
        for name in ART:
            self.assertEqual(draw(name, 2).size, (32, 32))
            self.assertEqual([len(row) in (8, 16) for row in ART[name].split()], [True] * 16, name)
