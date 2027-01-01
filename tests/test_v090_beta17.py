"""What beta16 got wrong: old resists, a name being typed, moments that cannot be saved, and a slow join."""
from dataclasses import replace
import random
import sqlite3
import time
import unittest
from unittest import mock

from engine import PartyConfig, PartyStats, interpret_line
from game_frames import PartyList
from moments import Moment
from personal import PersonalStats
from tests_support import GRAPHICAL, AppCase


class Totals(unittest.TestCase):
    def test_resists_cover_the_whole_session(self):
        mine = PersonalStats('Pedra')
        for i in range(10):
            mine.add_moment(Moment(float(i), 'resist', actor='Pedra', ability='Exhaustion', target='a bat', raw=''))
        for i in range(3000):
            mine.add_moment(Moment(10.0 + i, 'miss', actor='Pedra', ability='Slash', target='a bat', raw=''))
        self.assertEqual([(r['ability'], r['resisted']) for r in mine.resists.rows()], [('Exhaustion', 10)])

    def test_earlier_lines_of_who_joins(self):
        pick = random.Random(7)
        sentences = ('{} slashes a bat for {} points of damage.', "{}'s Soul Ablation II hits a bat for {} points of Magic Damage.",
                     '{} hits a bat for{} points of damage.', "a bat's Kick hits {} for {} points of damage!",
                     "{}'s Healing Touch heals Dawnmere for {} Health.", '{} slashes a bat for {} points of darnage.')
        amounts = '7', '12', '1,204', '1O', '4S', '1,2O4', '0', '12,34', '99999999'
        lines = [(float(i), pick.choice(sentences).format(pick.choice(('Grolm', 'Dawnmere', 'Tormund')), pick.choice(amounts)),
                  'unconfigured_actor', '') for i in range(600)]
        stats = PartyStats(PartyConfig('Pedra', ['Dawnmere']))
        stats.add_rejected(lines)
        stats.config = PartyConfig('Pedra', ['Dawnmere', 'Grolm'])
        one_by_one = []
        for row, at, line, _, window in stats.rejected():
            found = [replace(e, window=window) for e in interpret_line(line, stats.config, at).events
                     if (e.target if e.kind == 'incoming' else e.source) == 'Grolm']
            if found:
                one_by_one.append((row, found))
        self.assertGreater(len(one_by_one), 50)
        self.assertEqual(stats.recoverable(['Grolm']), one_by_one)

    def test_a_recovered_result_leaves_the_recent_window_in_time(self):
        stats = PartyStats(PartyConfig('Pedra', ['Grolm']))
        stats.add_rejected([(100.0, 'Tormund hits a bat for 50 points of damage.', 'unconfigured_actor', '')])
        stats.add_many(interpret_line('You hit a bat for 5 points of damage.', stats.config, 130.0).events)
        stats.config = PartyConfig('Pedra', ['Grolm', 'Tormund'])
        stats.recover(stats.recoverable(['Tormund']))
        recent = [stats.report(now, 60)['recent'] for now in (140.0, 170.0)]
        self.assertEqual([(r['Tormund']['damage'], r['Pedra']['damage']) for r in recent], [(50, 5), (0, 5)])

    def test_a_class_or_a_pet_adds_nothing_up_again(self):
        stats = PartyStats(PartyConfig('Pedra', ['Grolm']))
        with mock.patch.object(stats, 'rebuild') as rebuild:
            stats.config = PartyConfig('Pedra', ['Grolm'], {'Kobo': 'Grolm'}, {}, {'Grolm': 'Necromancer'})
            rebuild.assert_not_called()
            stats.config = PartyConfig('Pedra', ['Grolm', 'Dawnmere'])
            rebuild.assert_called_once()


@GRAPHICAL
class InTheApp(AppCase):
    def setUp(self):
        super().setUp()
        PartyConfig('Pedra', ['Grolm']).save(self.d / 'config.json')
        self.ui = self.open()

    def test_a_name_being_typed_stays_when_the_group_changes(self):
        page = self.ui.main_ui.pages['group']
        page.name.set('Marin')
        self.ui.group.follow_list(PartyList({'Grolm': 'Cleric', 'Tormund': 'Wizard'}), 100)
        self.assertEqual(self.ui.config.players, ['Grolm', 'Tormund'])
        self.assertEqual((page.name.get(), self.ui.config.player_name), ('Marin', 'Pedra'))
        page.save_name()
        self.assertEqual(self.ui.config.player_name, 'Marin')

    def test_a_refused_name_goes_back(self):
        page = self.ui.main_ui.pages['group']
        page.name.set('grolm')
        page.save_name()
        self.assertEqual((page.name.get(), self.ui.config.player_name), ('Pedra', 'Pedra'))
        self.box.showwarning.assert_called_once()

    def test_a_group_that_cannot_be_written_is_told(self):
        with mock.patch.object(PartyConfig, 'save', side_effect=OSError('disk full')):
            self.ui.group.add('Tormund')
        self.assertEqual(self.ui.config.players, ['Grolm', 'Tormund'])
        self.assertIn('could not be saved', self.ui.status.get())

    def test_the_session_stays_open_while_moments_cannot_be_saved(self):
        ui = self.ui
        with mock.patch.object(ui.stats, 'add_moments', side_effect=sqlite3.OperationalError('locked')):
            ui.tracker.ingest_lines(['You hit a bat for 5 points of damage.', 'You try to hit a bat, but miss!'], time.time())
            ui.end_session()
            self.assertEqual((ui.stats.event_count, list((self.d / 'sessions').glob('*.sqlite3'))), (1, []))
            self.box.showerror.assert_called_once()
        ui.end_session()
        self.assertEqual((ui.stats.event_count, ui.tracker.unsaved_moments, ui.stats.moments()), (0, [], []))
        self.assertEqual(len(list((self.d / 'sessions').glob('*.sqlite3'))), 1)


if __name__ == '__main__':
    unittest.main()
