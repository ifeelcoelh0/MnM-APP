"""v0.8.2 acceptance tests: context, persistence, attribution and safety."""
from __future__ import annotations
import csv
import sqlite3
import tempfile
import unittest
from pathlib import Path

from combat_context import AbilityBook
from engine import Event, PartyConfig, PartyStats, interpret_line, parse_line
from reconciler import Reconciler
from roster import PlayerRoster
from session_lifecycle import SessionClock

CFG = PartyConfig('Tu', ['Grolm','Quero','Dawnmere','Tolvaro'],pets={},aliases={})

class ContextualInterpretation(unittest.TestCase):
    def test_actor_and_grammar_combined(self):
        s='Gralm slashes a trusted oathkeeper for 35 points af damage.'
        decision=interpret_line(s, CFG,100)
        self.assertEqual(decision.reason, 'accepted')
        self.assertEqual(len(decision.events),1)
        e=decision.events[0]
        self.assertEqual((e.source,e.kind,e.amount,e.ability),('Grolm','damage',35,'Slash'))
        self.assertEqual(e.source_raw,'Gralm')
        self.assertEqual(e.raw,s)
        self.assertEqual(e.confidence,'corrected')
        self.assertIn('identidade do autor',e.corrections)
        self.assertIn('gramática',e.corrections)

    def test_grammar_generalizes_without_specific_word_mapping(self):
        for s in [
            'Quero\'s Greater Arcane Volley hits a bat for 65 points af Magic Damage,',
            'Quero\'s Greater Arcane Volley hits a bat for 65 pounts of Magic Damage.',
            'Quero\'s Greater Arcane Volley hits a bat for 65 points of Magic Damige.',
            'Quero\'s Greater Arcane Volley hits a bat for 65 paints of Magic damage.']:
            with self.subTest(s=s):
                ev=parse_line(s,CFG,100)
                self.assertEqual(len(ev),1)
                self.assertEqual(ev[0].amount,65)
                self.assertEqual(ev[0].source,'Quero')

    def test_numbers_are_never_invented(self):
        for s in ('Grolm slashes a bat for ?5 points of damage.',
                  'Grolm slashes a bat for 3O points of damage.',
                  'Grolm slashes a bat for points af damage.',
                  'Grolm slashes a bat for  points of damage.'):
            self.assertEqual(parse_line(s,CFG),[],s)

    def test_unknown_character_is_not_fuzzy_imported_from_friend_list(self):
        s='Jumel pierces a bat for 34 points of damage.'
        self.assertEqual(interpret_line(s,CFG).reason,'unconfigured_actor')
        c=PartyConfig('Tu',CFG.players+['Jumel'],pets={},aliases={})
        self.assertEqual(parse_line(s,c)[0].amount,34)
        self.assertEqual(parse_line('Jumel dances a bat for 34 points of damage.',c),[])

    def test_ambiguity_rejected_and_exact_name_precedence(self):
        c=PartyConfig('Tu',['Grblm','Grulm'],pets={},aliases={})
        self.assertEqual(parse_line('Grolm slashes a bat for 35 points of damage.',c),[])
        c=PartyConfig('Tu',['Grolm','Gralm'],pets={},aliases={})
        self.assertEqual(parse_line('Gralm slashes a bat for 35 points of damage.',c)[0].source,'Gralm')

    def test_ocr_attack_verb_and_offhand(self):
        c=PartyConfig('Tu',['Jumel'],pets={},aliases={})
        ev=parse_line('Jumel plerces a bat for 29 points of damage.',c)
        self.assertEqual((ev[0].source,ev[0].amount,ev[0].ability),('Jumel',29,'Pierce'))
        ev=parse_line('Jumel slashes a bat with their offhand for 28 points of damage.',c)
        self.assertEqual((ev[0].source,ev[0].amount),('Jumel',28))
        self.assertEqual(ev[0].target,'a bat with their offhand')  # current field retains full target phrase

    def test_unambiguous_target_resolves_incoming_and_healing(self):
        incoming=parse_line('a trusted oathkeeper hits Gralm for 79 points of damage (9 absorbed).',CFG,100)[0]
        self.assertEqual((incoming.target,incoming.target_raw),('Grolm','Gralm'))
        healing=parse_line("Grolm's Second Wind heals Grulm for 37 Health.",CFG,101)[0]
        self.assertEqual((healing.target,healing.target_raw),('Grolm','Grulm'))

class AbilityCatalogue(unittest.TestCase):
    def test_learn_and_restore_exact_ability(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'spells.json'
            book=AbilityBook(path)
            first=parse_line('Your Whistling Slash III hits a bat for 42 points of damage.',CFG,100,book)[0]
            self.assertEqual(first.ability,'Whistling Slash III')
            second=parse_line('Your Whistling Slash Dll hits a bat for 42 points of damage.',CFG,101,book)[0]
            self.assertEqual(second.ability,'Whistling Slash III')
            self.assertEqual(second.confidence,'corrected')
            book.save()
            recovered=AbilityBook(path)
            self.assertEqual(recovered.normalize('Tu','Whistling Slash Dll')[0],'Whistling Slash III')

    def test_valid_rank_is_not_merged_or_invented(self):
        book=AbilityBook()
        book.observe('Tu','Whistling Slash III')
        self.assertEqual(book.normalize('Tu','Whistling Slash II')[0],'Whistling Slash II')
        book.observe('Tu','Whistling Slash II')
        self.assertEqual(book.normalize('Tu','Whistling Slash Dll')[0],'Whistling Slash Dll')
        # Uncertain ability still contributes unambiguous 42 damage.
        ev=parse_line('Your Whistling Slash Dll hits a bat for 42 points of damage.',CFG,100,book)[0]
        self.assertEqual(ev.amount,42)
        self.assertEqual(ev.confidence,'uncertain_ability')

    def test_obvious_rank_cannot_be_misclassified_by_catalogue(self):
        book=AbilityBook()
        book.observe('Tu','Whistling Slash III')
        normalized, reason=book.normalize('Tu','Whistling Slash 1V')
        self.assertEqual(normalized,'Whistling Slash IV')
        self.assertNotEqual(normalized,'Whistling Slash III')

    def test_never_learns_malformed_rank_as_canonical(self):
        book=AbilityBook()
        book.observe('Grolm','Shield Bash [V')
        self.assertEqual(book.known, {})

class PersistenceAndAttribution(unittest.TestCase):
    def test_sqlite_metadata_and_single_owner_path(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'events.sqlite3'
            st=PartyStats(CFG,path)
            s='Gralm slashes a bat for 35 points af damage.'
            i=parse_line(s,CFG,100)[0]
            j=parse_line('a bat hits Gralm for 79 points of damage.',CFG,101)[0]
            st.add_many([i,j])
            self.assertEqual(st.report(101)['totals']['Grolm']['damage'],35)
            self.assertEqual(st.report(101)['totals']['Grolm']['incoming'],79)
            self.assertEqual(st.attribute_event(j)[0],'Grolm')
            st.close()
            recovered=PartyStats(CFG,path)
            values=list(recovered.iter_events())
            self.assertEqual(len(values),2)
            self.assertEqual(values[0].source_raw,'Gralm')
            self.assertEqual(values[0].raw,s)
            self.assertEqual(values[0].confidence,'corrected')
            self.assertIn('gramática',values[0].corrections)
            self.assertEqual(recovered.attribute_event(values[0])[0],'Grolm')
            self.assertEqual(recovered.attribute_event(values[1])[0],'Grolm')
            recovered.close()

    def test_legacy_sqlite_migration_adds_provenance_without_data_loss(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'old.sqlite3'
            c=sqlite3.connect(db)
            c.execute('''CREATE TABLE events(id INTEGER PRIMARY KEY,timestamp REAL,
                source TEXT,kind TEXT,amount INTEGER,ability TEXT,target TEXT,
                school TEXT,raw TEXT,inferred_target INTEGER,
                source_raw TEXT DEFAULT '',target_raw TEXT DEFAULT '')''')
            c.execute('''INSERT INTO events(timestamp,source,kind,amount,ability,
                target,school,raw,inferred_target,source_raw,target_raw)
                VALUES(100,'Grolm','damage',35,'Slash','a bat','','Grolm slashes a bat for 35 points of damage.',0,'Grolm','a bat')''')
            c.commit();c.close()
            st=PartyStats(CFG,db)
            self.assertEqual(st.report(101)['totals']['Grolm']['damage'],35)
            ev=parse_line('Gralm slashes a bat for 20 points af damage.',CFG,110)[0]
            st.add(ev)
            self.assertEqual(st.report(110)['totals']['Grolm']['damage'],55)
            names={x[1] for x in st.db.execute('PRAGMA table_info(events)')}
            self.assertTrue({'confidence','normalized','corrections'}.issubset(names))
            st.close()

    def test_roster_separate_from_party_and_persistent(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'players.json'
            r=PlayerRoster(path)
            self.assertTrue(r.add('Jumel'))
            self.assertTrue(r.add('Brindelforas'))
            self.assertFalse(r.add('jumel'))
            self.assertFalse(r.add('Someone Else'))
            saved=PlayerRoster(path)
            self.assertEqual(saved.names,['Brindelforas','Jumel'])
            self.assertTrue(saved.remove('JUMEL'))
            self.assertEqual(PlayerRoster(path).names,['Brindelforas'])

    def test_restart_clock_excludes_downtime(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'clock.json'
            c=SessionClock()
            c.pause(120)
            c.save(path)
            restored=SessionClock.load(path)
            self.assertAlmostEqual(restored.effective_duration(100,300),20)
            restored.resume(300)
            self.assertAlmostEqual(restored.effective_duration(100,320),40)
            restored.save(path)
            self.assertAlmostEqual(SessionClock.load(path).effective_duration(100,320),40)

class ReconciliationSafety(unittest.TestCase):
    def test_uncertain_delta_never_advances_baseline(self):
        r=Reconciler()
        old=['Skello slashes a bat for 11 points of damage.',
             'Grolm slashes a bat for 22 points of damage.',
             'Tu pierce a bat for 33 points of damage.']
        self.assertEqual(r.feed(old)[1],'baseline')
        checkpoint=r.previous.copy()
        delta,state=r.feed_delta([old[-1]],18)
        self.assertEqual(delta,[])
        self.assertEqual(r.previous,checkpoint)
        new=old+['Grolm slashes a bat for 35 points of damage.']
        accepted,state=r.feed(new)
        self.assertEqual(accepted,['Grolm slashes a bat for 35 points of damage.'])

if __name__=='__main__':
    unittest.main()
