import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from engine import Event, PartyConfig, PartyStats, parse_line


class IdentityTests(unittest.TestCase):
    def test_exact_member_takes_priority_over_alias(self):
        c = PartyConfig('Tu', ['Skello', 'Vanna'], {'Ropoptil': 'Skello'})
        self.assertEqual(c.resolve('Skello'), 'Skello')
        events = parse_line("Skello's Life Drain heals them for 5 Health.", c, 100)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].source, 'Skello')
        self.assertEqual(events[0].source_raw, 'Skello')
        self.assertEqual(events[0].target, 'them')
        self.assertTrue(events[0].inferred_target)
        st = PartyStats(c)
        st.add_many(events)
        self.assertEqual(st.report(100)['totals']['Skello']['healing'], 5)

    def test_raw_identity_survives_reassignment(self):
        c = PartyConfig('Tu', ['Skelo'], {'Ropoptil': 'Skelo'})
        st = PartyStats(c)
        ev = parse_line("Skello's Life Drain heals them for 5 Health.", c, 100)[0]
        self.assertEqual(ev.source_raw, 'Skello')
        st.add(ev)
        self.assertEqual(st.report(100)['totals']['Skelo']['healing'], 5)
        st.config = PartyConfig('Tu', ['Skello'], {'Ropoptil': 'Skello'})
        self.assertEqual(st.report(100)['totals']['Skelo']['healing'], 5)
        st.correct_history(st.pending_corrections())
        self.assertEqual(st.report(100)['totals']['Skello']['healing'], 5)

    def test_unknown_self_heal_target_not_assumed(self):
        c = PartyConfig('Tu', ['Vanna'], {})
        ev = parse_line("Vanna's Vampirism heals them for 3 Health.", c, 100)[0]
        self.assertEqual(ev.target, 'them')
        self.assertEqual(ev.target_raw, 'them')
        self.assertTrue(ev.inferred_target)


class IncrementalStatsTests(unittest.TestCase):
    def test_different_effects_one_ability(self):
        c = PartyConfig('Tu', [], {})
        st = PartyStats(c)
        st.add(Event(100, 'Tu', 'damage', 100, 'Vampirism', 'mob'))
        st.add(Event(101, 'Tu', 'healing', 20, 'Vampirism', 'Tu'))
        r = st.report(101)
        self.assertEqual(r['abilities']['Tu']['Vampirism'], {'damage': 100, 'healing': 20, 'incoming': 0})
        self.assertEqual(r['totals']['Tu']['damage'], 100)
        self.assertEqual(r['totals']['Tu']['healing'], 20)
        self.assertEqual(st.report(162)['recent']['Tu']['damage'], 0)

    def test_rebuild_after_changes_sqlite_backup_and_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'old.sqlite3'
            with sqlite3.connect(db) as connection:
                connection.execute('''CREATE TABLE events (id INTEGER PRIMARY KEY, timestamp REAL, source TEXT,
                    kind TEXT, amount INTEGER, ability TEXT, target TEXT, school TEXT, raw TEXT, inferred_target INTEGER)''')
                connection.execute("INSERT INTO events VALUES (1,100,'Ropoptil','damage',17,'Strike','bat','','',0)")
            connection.close()
            cfg = PartyConfig('Tu',['Skelo'],{'Ropoptil':'Skelo'})
            stats = PartyStats(cfg,db)
            self.assertEqual(stats.report(100)['totals']['Skelo']['damage'],17)
            stats.config = PartyConfig('Tu',['Vanna'],{'Ropoptil':'Vanna'})
            self.assertEqual(stats.report(100)['totals']['Skelo']['damage'],17)
            stats.correct_history(stats.pending_corrections())
            self.assertEqual(stats.report(100)['totals']['Vanna']['damage'],17)
            backup = Path(tmp)/'archive.sqlite3'
            stats.archive(backup)
            self.assertTrue(backup.exists())
            stats.close()
            restored = PartyStats(PartyConfig('Tu',['Vanna'],{'Ropoptil':'Vanna'}), backup)
            self.assertEqual(restored.report(100)['totals']['Vanna']['damage'],17)
            restored.close()

    def test_large_session_report_cost_not_linear_in_number_of_events(self):
        c = PartyConfig('Tu', [], {})
        with tempfile.TemporaryDirectory() as tmp:
            st = PartyStats(c, Path(tmp)/'perf.sqlite3')
            for _ in range(10):
                st.add_many([Event(100+i, 'Tu','damage',1,'Pierce','bat') for i in range(2000)])
            self.assertEqual(st.report(211)['totals']['Tu']['damage'],20_000)
            t0 = time.perf_counter()
            for _ in range(200):
                st.report(now=212)
            seconds = time.perf_counter()-t0
            self.assertLess(seconds, 0.5)
            st.close()


if __name__ == '__main__':
    unittest.main()

class LegacyAttributionTests(unittest.TestCase):
    def test_legacy_your_spell_recovered_after_player_rename(self):
        c = PartyConfig('Tu', [], {})
        stats = PartyStats(c)
        stats.add(Event(100,'Player','damage',49,'Cacophonic Vocalization','rattlesnake',
                        raw='Your Cacophonic Vocalization hits a rattlesnake for 49 points of Magic Damage.'))
        self.assertEqual(stats.report(100)['totals']['Tu']['damage'],49)

    def test_legacy_possessive_raw_name_recovered(self):
        c=PartyConfig('Tu',['Skello'],{})
        stats=PartyStats(c)
        stats.add(Event(100,'Skelo','healing',5,'Life Drain','Skelo',
                        raw="Skello's Life Drain heals them for 5 Health."))
        self.assertEqual(stats.report(100)['totals']['Skello']['healing'],5)
