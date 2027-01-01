import tempfile
import unittest
from pathlib import Path
from engine import PartyConfig, PartyStats, parse_line, score
from reconciler import Reconciler

C = PartyConfig('Player', ['Drovo', 'Mirra'], {'Tomomtil': 'Drovo'},
                {'Drovvo': 'Drovo', 'Drovvos': 'Drovo', 'Tamomtil': 'Tomomtil'})

class ParserTests(unittest.TestCase):
    def test_solo_damage_spell_damage_and_healing(self):
        cases = [
            ('You slash a sand tick for 21 points of damage.', 'Player', 'damage', 21, 'Slash'),
            ('Your Vengeful Smite hits a sand tick for 29 points of damage.', 'Player', 'damage', 29, 'Vengeful Smite'),
            ('Your Crusader Strike II hits a bloated sand tick for 19 points of damage.', 'Player', 'damage', 19, 'Crusader Strike II'),
            ("Your Marrineo's Tantara hits a shard bat for 76 points of Magic Damage.", 'Player', 'damage', 76, "Marrineo's Tantara"),
            ('Your Healing Touch heals you for 47 Health.', 'Player', 'healing', 47, 'Healing Touch'),
            ('Your Restorative Smite heals Jack for 40 Health.', 'Player', 'healing', 40, 'Restorative Smite'),
            ('Your Shield Slam hits a wayward knight for 0 points of damage.', 'Player', 'damage', 0, 'Shield Slam'),
        ]
        for line, who, kind, n, ability in cases:
            with self.subTest(line=line):
                ev = parse_line(line, C, 10)
                self.assertEqual(len(ev), 1)
                self.assertEqual((ev[0].source, ev[0].kind, ev[0].amount, ev[0].ability),
                                 (who, kind, n, ability))

    def test_party_lines(self):
        cases = [
            ("Drovvo's Swirling Shadows hits a wererat fanatic for 3 points of Corruption Damage.", 'Drovo', 'damage',3,'Swirling Shadows'),
            ("Mirra's Shadow Strike hits a wererat fanatic for 6 points of Corruption Damage.", 'Mirra','damage',6,'Shadow Strike'),
            ('Mirra slashes a wererat fanatic for 13 points of damage.', 'Mirra','damage',13,'Slash'),
            ("Tamomtil's Strike hits a wererat lancer for 3 points of damage.", 'Tomomtil','damage',3,'Strike'),
            ('Tomomtil hits a wererat lancer for 8 points of damage.', 'Tomomtil','damage',8,'Hit'),
            ("Drovvo's Noxious Deluge hits a wererat lancer for 2 points of Poison Damage.", 'Drovo','damage',2,'Noxious Deluge'),
            ('Your Minor Frostbite hits a wererat lancer for 2 points of Cold Damage.','Player','damage',2,'Minor Frostbite'),
            ('Your Touch of Nature heals Mirra for 13 Health.','Player','healing',13,'Touch of Nature'),
            ("Mirra's Vampirism heals them for 3 Health.", 'Mirra','healing',3,'Vampirism'),
            ("Drovvo's Life Drain heals them for 5 Health.", 'Drovo','healing',5,'Life Drain'),
        ]
        for line, who, kind, n, ability in cases:
            with self.subTest(line=line):
                events = parse_line(line,C,10)
                self.assertEqual(len(events),1)
                self.assertEqual((events[0].source,events[0].kind,events[0].amount,events[0].ability),
                                 (who,kind,n,ability))

    def test_incoming_and_ignored(self):
        for s, victim, amount in [
            ('a sand tick bites YOU for 16 points of damage.', 'Player', 16),
            ("a wererat stalker's Quick Shot hits YOU for 19 points of damage!",'Player',19),
            ('a wererat lancer pierces Mirra for 4 points of damage.', 'Mirra',4)
        ]:
            e = parse_line(s,C,10)
            self.assertEqual(len(e),1)
            self.assertEqual((e[0].kind,e[0].target,e[0].amount),('incoming',victim,amount))
        for line in ['Your spell fizzles.', 'Mirra begins casting Soulrend.',
                     'Stopped attacking.', 'Your casting is interrupted.',
                     'a wererat lancer tries to slash Mirra, but Mirra parries!',
                     'a wererat lancer hits another wererat for 5 points of damage.']:
            self.assertEqual(parse_line(line,C,10),[])

    def test_pronoun_and_raw_provenance(self):
        line="Drovvo's Life Drain heals them for 5 Health."
        e=parse_line(line,C,10)[0]
        self.assertEqual(e.target,'them')
        self.assertTrue(e.inferred_target)
        self.assertEqual(e.raw,line)

class StatsTests(unittest.TestCase):
    def test_pet_ownership_and_60s(self):
        m = PartyStats(C)
        m.add(parse_line("Drovvo's Noxious Deluge hits a wererat for 20 points of Poison Damage.", C, 100)[0])
        m.add(parse_line("Tamomtil's Strike hits a wererat for 10 points of damage.", C, 110)[0])
        m.add(parse_line('Your Touch of Nature heals Mirra for 12 Health.', C, 111)[0])
        rep = m.report(now=111, window=60)
        self.assertEqual(rep['totals']['Drovo']['damage'],30)
        self.assertEqual(rep['pets']['Tomomtil']['damage'],10)
        self.assertAlmostEqual(score(rep,'Drovo'),0.5)
        self.assertEqual(rep['totals']['Player']['healing'],12)
        self.assertEqual(rep['totals']['Mirra']['healing'],0)
        rep2=m.report(now=211)
        self.assertEqual(rep2['totals']['Drovo']['damage'],30)  # session survives downtime
        self.assertEqual(rep2['recent']['Drovo']['damage'],0)

    def test_remap_after_capture(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'test.sqlite3'
            m=PartyStats(C,path)
            m.add(parse_line("Tamomtil's Strike hits a wererat for 6 points of damage.",C,100)[0])
            self.assertEqual(m.report(100)['totals']['Drovo']['damage'],6)
            m.config=PartyConfig(player_name='Player',players=['Drovo','Mirra'],pets={'Tomomtil':'Mirra'})
            self.assertEqual(m.report(100)['totals']['Drovo']['damage'],6)  # a party change keeps the past
            m.correct_history(m.pending_corrections())
            self.assertEqual(m.report(100)['totals']['Mirra']['damage'],6)
            m.close()
            loaded=PartyStats(C,path)
            self.assertEqual(loaded.report(100)['totals']['Mirra']['damage'],6)
            loaded.close()

class ReconcileTests(unittest.TestCase):
    def test_new_identical_lines_with_anchor(self):
        r=Reconciler()
        self.assertEqual(r.feed(['A','B','C'])[0],[])
        self.assertEqual(r.feed(['B','C','C'])[0],['C'])
        self.assertEqual(r.feed(['C','C','D'])[0],['D'])

    def test_idle_and_no_overlap(self):
        r=Reconciler()
        r.feed(['a','b'])
        self.assertEqual(r.feed(['a','b'])[0],[])
        self.assertEqual(r.feed(['unrelated','new'])[0],[])
        self.assertEqual(r.uncertain_frames,1)

    def test_changed_value_not_merged(self):
        r=Reconciler()
        r.feed(['Mirra hits mob for 12 points of damage.'])
        self.assertEqual(r.feed(['Mirra hits mob for 13 points of damage.'])[0],[])
        self.assertEqual(r.uncertain_frames,1)

if __name__ == '__main__': unittest.main()

class RealWorldOcrRegressionTests(unittest.TestCase):
    def test_beetle_screenshot_variants(self):
        c = PartyConfig(player_name='Tu', players=[], pets={})
        examples = [
            ('Your Whisting Slash III hits a giant fire beetle for 5 points of damage.', 'damage', 5),
            ('You pierce a giant fire beetle for 30 points of damage,', 'damage', 30),
            ('You plerce a giant fire beetle for 21 points of damage.', 'damage', 21),
            ('a giant fire beetle bites YOU for 5 points of damage.', 'incoming', 5),
        ]
        for line, kind, amount in examples:
            with self.subTest(line=line):
                ev = parse_line(line, c, 100)
                self.assertEqual(len(ev), 1)
                self.assertEqual((ev[0].kind, ev[0].amount), (kind, amount))
        self.assertEqual(parse_line('a giant fire beetle tries to bite YOU, but misses!', c, 100), [])
