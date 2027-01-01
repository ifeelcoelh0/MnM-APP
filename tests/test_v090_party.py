"""Who is in the party, their classes and pets, from the combat text (2026-12-28)."""
import time
import unittest

from catalog import Catalog
from engine import PartyConfig
from ocr_source import OCRResult
from party_finder import MAX_PARTY, OWNERLESS_RESULTS, PartyFinder
from test_v090_companion import GRAPHICAL, PARTY, PERSONAL, AppCase

BASE = Catalog.load()
KICK = "{}'s Round Kick hits a wolf for {} points of damage."
SOUL = "{}'s Celestial Strike hits a wolf for {} points of Holy Damage."
STRIKE = "{}'s Strike hits a wolf for {} points of damage."
BLESSED = "{}'s Sanctified Weapon hits a wolf for {} points of Holy Damage."
PACT = "{}'s Pact of Vampirism hits a wolf for {} points of Corruption Damage."
SLAIN = 'Your party member {} has slain a wolf!'


def group(*players, pets=None, **classes):
    return PartyConfig('Pedra', list(players), pets or {}, {}, classes)


class Finder(unittest.TestCase):
    def setUp(self):
        self.finder = PartyFinder(BASE)

    def add(self, line, name, times=10):
        for n in range(times):
            self.finder.add_line(line.format(name, n + 1))

    def found(self, config=None):
        return [(s.kind, s.name, s.other, s.certain) for s in self.finder.suggestions(config or group())]

    def test_the_game_names_a_party_member(self):
        self.add(KICK, 'Grolm', 2)
        self.assertEqual(self.found(), [])
        self.finder.add_slain(SLAIN.format('Grolm'))
        self.assertEqual(self.found(), [('player', 'Grolm', '', True)])
        self.add(SOUL, 'Grolm', 1)
        self.assertEqual(self.found(), [('player', 'Grolm', 'Monk', True)])
        self.assertEqual(self.found(group('Grolm')), [])

    def test_somebody_near_is_only_a_question_and_a_monster_is_nothing(self):
        self.add(KICK, 'Grolm', 9)
        self.finder.add_line('a wolf hits Grolm for 5 points of damage.')
        self.assertEqual(self.found(), [])
        self.finder.add_line('Grolm slashes a wolf for 5 points of damage.')
        self.assertEqual(self.found(), [('player', 'Grolm', '', False)])
        self.add('{} hits YOU for {} points of damage.', 'Vordrak', 1)
        self.add(KICK, 'Vordrak', 20)
        self.add('a bear hits a wolf for {1} points of damage.', '', 20)
        self.assertEqual(self.found(), [('player', 'Grolm', '', False)])

    def test_a_blessing_does_not_give_the_class(self):
        self.add(BLESSED, 'Grolm')
        self.add("{}'s Righteous Strike hits a wolf for {} points of Holy Damage.", 'Grolm')
        self.assertEqual(self.finder.class_of('Grolm'), '')
        self.add("{}'s Reckoning hits a wolf for {} points of Holy Damage.", 'Grolm')
        self.assertEqual(self.finder.class_of('Grolm'), 'Cleric')

    def test_a_pet_and_its_owner(self):
        self.add(PACT, 'Kobo', 20)
        self.assertEqual(self.found(group('Grolm')), [])  # nobody to give it to yet
        self.assertEqual(self.found(group('Grolm', Grolm='Necromancer')), [('pet', 'Kobo', 'Grolm', False)])
        taken = group('Grolm', pets={'Rato': 'Grolm'}, Grolm='Necromancer')
        self.assertEqual(self.found(taken), [])
        self.add(PACT, 'Kobo', OWNERLESS_RESULTS)
        self.assertEqual(self.found(group('Grolm')), [('pet', 'Kobo', '', False)])

    def test_only_plain_blows_look_like_a_pet_unless_the_game_says_otherwise(self):
        self.add(STRIKE, 'Kobo', 20)
        self.add(BLESSED, 'Kobo', 5)
        config = group('Grolm', Grolm='Enchanter')
        self.assertEqual(self.found(config), [('pet', 'Kobo', 'Grolm', False)])
        self.finder.add_slain(SLAIN.format('Kobo'))
        self.assertEqual(self.found(config), [('player', 'Kobo', '', True)])

    def test_a_name_close_to_a_known_one_is_asked_first(self):
        self.add(KICK, 'Downmera', 12)
        config = group('Dawnmere')
        self.assertEqual(self.found(config), [('same', 'Downmera', 'Dawnmere', False)])
        self.finder.dismiss(self.finder.suggestions(config)[0])
        self.assertEqual(self.found(config), [('player', 'Downmera', '', False)])

    def test_the_spelling_of_the_game(self):
        config = group('Dawnmera', 'grolm', pets={'Cobo': 'grolm'})
        for name, read in (('Dawnmera', 'Dawnmere'), ('grolm', 'Grolm'), ('Cobo', 'Kobo')):
            for _ in range(9):
                self.finder.add_spelling(name, read)
        self.assertEqual(self.found(config), [])
        for name, read in (('Dawnmera', 'Dawnmere'), ('grolm', 'Grolm'), ('Cobo', 'Kobo')):
            self.finder.add_spelling(name, read)
        self.assertEqual(self.found(config), [('spelling', 'Grolm', 'grolm', True), ('spelling', 'Kobo', 'Cobo', True),
                                              ('spelling', 'Dawnmere', 'Dawnmera', False)])
        # The configured name was also read: which of the two is right is not known.
        self.finder.add_spelling('Dawnmera', 'Dawnmera')
        self.assertNotIn('Dawnmere', [s.name for s in self.finder.suggestions(config)])

    def test_never_more_players_than_a_party(self):
        names = ['Grolm', 'Dawnmere', 'Zuvix', 'Haltorn', 'Quillby', 'Ferrusk', 'Obwyn']
        for name in names:
            self.add(KICK, name, 12)
        self.assertEqual(len(self.found()), MAX_PARTY - 1)
        self.assertEqual(self.found(group(*names[:5])), [])


@GRAPHICAL
class Suggested(AppCase):
    def start(self, config=None):
        (config or group()).save(self.d / 'config.json')
        self.ui = self.open()
        self.ui.region = dict(left=0, top=0, width=300, height=200)
        self.ui.party_region = dict(self.ui.region, top=300)
        self.log = {PERSONAL: ['You feel strong.'], PARTY: ['The wind blows.']}
        for window in self.log:
            self.scan(window)
        return self.ui

    def scan(self, window, *lines):
        self.log[window] = [*self.log[window], *lines][-12:]
        self.ui.tracker.read(OCRResult(self.log[window]), time.time(), 0.0, window)

    def hits(self, line, name, *amounts):
        for n in amounts:
            self.scan(PARTY, line.format(name, n))
        self.look()

    def look(self):
        self.ui.group._suggested_at = None
        self.ui.group.look()

    def shown(self):
        return [(s.kind, s.name, s.other) for s in self.ui.group.suggestions]

    def damage(self):
        return {k: v['damage'] for k, v in self.ui.get_report()['totals'].items() if v['damage']}

    def test_adding_a_player_counts_what_was_already_read_once(self):
        ui = self.start()
        self.hits(KICK, 'Grolm', 1, 2, 3)
        self.hits(SOUL, 'Grolm', 4)
        self.scan(PARTY, SLAIN.format('Grolm'))
        self.look()
        self.assertEqual(self.shown(), [('player', 'Grolm', 'Monk')])
        self.assertTrue(ui.main_ui.suggestion.winfo_manager())
        ui.main_ui.suggestion.yes.invoke()
        self.assertFalse(ui.main_ui.suggestion.winfo_manager())
        self.assertEqual((ui.config.players, ui.config.class_of('Grolm')), (['Grolm'], 'Monk'))
        self.assertEqual(self.damage(), {'Grolm': 10})
        self.hits(KICK, 'Grolm', 5)
        self.assertEqual(self.damage(), {'Grolm': 15})
        self.assertEqual(PartyConfig.load(self.d / 'config.json').players, ['Grolm'])
        self.assertFalse(self.box.askyesno.called)

    def test_no_is_kept_until_the_session_ends(self):
        ui = self.start()
        self.hits(KICK, 'Grolm', *range(1, 13))
        ui.main_ui.suggestion.no.invoke()
        self.hits(KICK, 'Grolm', 20, 21)
        self.assertEqual((self.shown(), ui.config.players), ([], []))
        ui.close_session('End')
        self.look()
        self.hits(KICK, 'Grolm', *range(30, 42))
        self.assertEqual(self.shown(), [('player', 'Grolm', '')])

    def test_everybody_the_game_named_at_once(self):
        ui = self.start()
        for name in ('Grolm', 'Dawnmere'):
            self.hits(KICK, name, 1, 2, 3)
            self.scan(PARTY, SLAIN.format(name))
        self.hits(KICK, 'Haltorn', *range(1, 12))
        ui.group.add_all_suggested()
        self.assertEqual(sorted(ui.config.players), ['Dawnmere', 'Grolm'])
        self.assertEqual(self.shown(), [('player', 'Haltorn', '')])

    def test_a_pet_needs_an_owner(self):
        ui = self.start(group('Grolm', Grolm='Necromancer', Pedra='Necromancer'))
        self.hits(PACT, 'Kobo', *range(1, OWNERLESS_RESULTS + 1))
        self.assertEqual(self.shown(), [('pet', 'Kobo', '')])
        bar = ui.main_ui.suggestion
        bar.yes.invoke()
        self.assertEqual(ui.config.pets, {})
        bar.owner.set('Grolm')
        bar.yes.invoke()
        self.assertEqual(ui.config.pets, {'Kobo': 'Grolm'})
        self.assertEqual(self.damage(), {'Grolm': sum(range(1, OWNERLESS_RESULTS + 1))})

    def test_a_misread_name_becomes_another_way_to_write_it(self):
        ui = self.start(group('Dawnmere'))
        self.hits(KICK, 'Dawnmere', 1)
        self.hits(KICK, 'Dawnrnere', 2, 3)
        self.assertEqual(self.shown(), [('same', 'Dawnrnere', 'Dawnmere')])
        ui.main_ui.suggestion.yes.invoke()
        self.assertEqual(self.damage(), {'Dawnmere': 6})
        self.hits(KICK, 'Dawnrnere', 4)
        self.assertEqual((self.damage(), ui.config.players), ({'Dawnmere': 10}, ['Dawnmere']))

    def test_a_pet_written_wrongly_is_corrected_alone_and_only_once(self):
        ui = self.start(group('Grolm', pets={'Skelic': 'Grolm'}, Grolm='Necromancer'))
        self.hits(STRIKE, 'Skelik', *range(1, 12))
        self.assertEqual((ui.config.pets, self.shown()), ({'Skelik': 'Grolm'}, []))
        self.assertEqual({(e.owner, e.pet) for e in ui.stats.iter_events()}, {('Grolm', 'Skelik')})
        self.assertEqual(self.damage(), {'Grolm': sum(range(1, 12))})
        # The user puts the old name back: it is theirs to decide.
        ui.group.change(**group('Grolm', pets={'Skelic': 'Grolm'}).to_dict())
        self.hits(STRIKE, 'Skelik', *range(20, 32))
        self.assertEqual(ui.config.pets, {'Skelic': 'Grolm'})

    def test_a_player_written_wrongly_keeps_class_pets_and_results(self):
        ui = self.start(group('Dawnmera', pets={'Kobo': 'Dawnmera'}, Dawnmera='Necromancer'))
        self.hits(KICK, 'Dawnmere', *range(1, 12))
        self.assertEqual(self.shown(), [('spelling', 'Dawnmere', 'Dawnmera')])
        ui.main_ui.suggestion.yes.invoke()
        self.assertEqual((ui.config.players, ui.config.pets, ui.config.class_of('Dawnmere')),
                         (['Dawnmere'], {'Kobo': 'Dawnmere'}, 'Necromancer'))
        self.assertEqual(self.damage(), {'Dawnmere': 66})
        self.assertIn('Dawnmere', ui.roster.names)
        self.assertNotIn('Dawnmera', ui.roster.names)

    def test_opening_the_app_again_keeps_the_evidence(self):
        ui = self.start()
        self.hits(KICK, 'Grolm', *range(1, 13))
        self.assertEqual(self.shown(), [('player', 'Grolm', '')])
        ui.close()
        self.ui = self.open()
        self.look()
        self.assertEqual(self.shown(), [('player', 'Grolm', '')])

    def test_the_class_of_a_pet_owner_asks_for_the_name(self):
        ui = self.start(group('Grolm', 'Dawnmere'))
        page = ui.main_ui.pages['group']
        ui.main_ui.show_page('group')
        self.assertEqual(page.pet_fields, {})
        page.pick_class('Grolm', 'Necromancer')
        page.pick_class('Pedra', 'Beastmaster')
        page.pick_class('Dawnmere', 'Cleric')
        self.assertEqual(set(page.pet_fields), {'Grolm', 'Pedra'})
        page.pet_fields['Grolm'].insert(0, 'Kobo')
        page.pick_class('Dawnmere', 'Enchanter')  # draws the page again
        self.assertEqual(page.pet_fields['Grolm'].get(), 'Kobo')
        self.assertTrue(ui.group.set_pet('Kobo', 'Grolm'))
        self.assertEqual(ui.config.pets, {'Kobo': 'Grolm'})
        self.assertEqual(set(page.pet_fields), {'Pedra', 'Dawnmere'})


if __name__ == '__main__':
    unittest.main()
