"""Real v0.7 failure samples and v0.8 session-state regression tests."""
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from engine import PartyConfig, PartyStats, parse_line
from session_lifecycle import SessionClock, archive_and_rotate
from reconciler import Reconciler

CFG = PartyConfig('Tu', ['Brindelforas','Quero','Grolm','Dawnmere','Tolvaro'], pets={}, aliases={})

class RejectedCombatLines(unittest.TestCase):
    def check_event(self, original,kind,amount,ability=None,target=None):
        e=parse_line(original,CFG,100)
        self.assertEqual(len(e),1,original)
        self.assertEqual((e[0].kind,e[0].amount),(kind,amount))
        if ability: self.assertEqual(e[0].ability,ability)
        if target: self.assertEqual(e[0].target,target)
        self.assertEqual(e[0].raw,original)  # never destroy original OCR evidence

    def test_player_pierce_ocr(self):
        for n in (8,12,21,32):
            self.check_event(f'Brindelforas plerces a laughing gobling for {n} points of damage.',
                             'damage',n,'Pierce')
        self.check_event('You plerce a laughing gobling for 20 points of damage.', 'damage',20,'Pierce')

    def test_combat_suffixes(self):
        self.check_event('a laughing gobling hits Grolm for 56 points of damage (6 absorbed).',
                         'incoming',56,target='Grolm')
        self.check_event('a laughing gobling hits Grolm for 24 points of damage (3 absorbed). (Block 7)',
                         'incoming',24,target='Grolm')
        self.check_event('Grolm slashes a laughing gobling for 14 points of damage. (Critical)',
                         'damage',14,'Slash')
        self.check_event('a laughing gobling hits Tolvaro for 45 points of damage.',
                         'incoming',45,target='Tolvaro')

    def test_unique_target_ocr_and_no_ambiguity(self):
        self.check_event('a mystic gobling hits Gralm for 89 points of damage (10 absorbed),',
                         'incoming',89,target='Grolm')
        self.check_event('a mystic gobling hits Grulm for 62 points of damage (7 absorbed), (Block 18)',
                         'incoming',62,target='Grolm')
        c=PartyConfig('Tu', ['Grolm','Gralm'], pets={},aliases={})
        ev=parse_line('a mystic gobling hits Gralm for 89 points of damage.',c,100)
        self.assertEqual(ev[0].target,'Gralm')
        ambiguous=PartyConfig('Tu',['Grblm','Grulm'],pets={},aliases={})
        self.assertEqual(parse_line('a mystic gobling hits Grolm for 89 points of damage.',ambiguous,100),[])

    def test_apostrophe_and_leading_noise(self):
        self.check_event("Brindelforas'’s Arcane Detonation hits a mystic gobling for 135 points of Magic Damage,",
                         'damage',135,'Arcane Detonation')
        self.check_event('‘Grolm slashes a laughing gobling for 14 points of damage,',
                         'damage',14,'Slash')

    def test_rank_normalization_without_conflation(self):
        self.check_event("Brindelforas's Infused Slash 1V hits a laughing gobling for 54 points of damage.",
                         'damage',54,'Infused Slash IV')
        self.check_event("Tolvaro's Reckoning II] hits a laughing gobling for 528 points of Holy Damage.",
                         'damage',528,'Reckoning II')
        self.check_event("Grolm's Shield Bash DI hits a laughing gobling for 23 points of damage.",
                         'damage',23,'Shield Bash DI')  # ambiguous OCR rank is preserved

    def test_throw_and_ignored_system_text(self):
        self.check_event('You throw a rock at a gobling for 12 points of damage.',
                         'damage',12,'Throw')
        for line in ('Your spell fizzles.', 'You whistle an inspiring tune.',
                     'Brindelforas unleashes a flurry of strikes.',
                     'You try to pierce a laughing gobling, but miss!'):
            self.assertEqual(parse_line(line,CFG,100),[])

    def test_v07_rejected_numeric_corpus(self):
        # These 225 observed rejected lines come from the supplied combat session,
        # not synthetic examples. One value-bearing event is expected per line.
        import csv
        f=Path(__file__).parent/'fixtures'/'v07_rejected_lines.csv'
        if not f.exists():
            self.skipTest('Optional regression fixture not packaged')
        with f.open(encoding='utf-8-sig',newline='') as fd:
            rows=list(csv.DictReader(fd,delimiter=';'))
        self.assertEqual(len(rows),225)
        for row in rows:
            with self.subTest(row=row['ocr_line']):
                ev=parse_line(row['ocr_line'],CFG,100)
                self.assertEqual(len(ev),1)
                self.assertEqual(ev[0].amount,int(row['apparent_amount']))

class IncrementalScrollTests(unittest.TestCase):
    def test_roi_is_fail_closed_without_confirmed_visual_line_ids(self):
        r=Reconciler()
        r.feed(['old1', 'old2', 'old3'])
        baseline=r.previous.copy()
        rows,state=r.feed_delta(['old3','old3'],18)
        self.assertEqual(rows,[])
        self.assertEqual(state,'uncertain-incremental')
        self.assertEqual(r.previous,baseline)
        self.assertEqual(r.uncertain_frames,1)

    def test_missing_rows_are_not_fabricated(self):
        r=Reconciler(); r.feed(['old1','old2'])
        rows,state=r.feed_delta(['new1'],36)
        self.assertEqual(rows,[])
        self.assertEqual(state,'uncertain-incremental')
        self.assertEqual(r.uncertain_frames,1)

class SessionTransitions(unittest.TestCase):
    def test_archive_then_rotate_preserves_snapshot_and_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            datadir=Path(tmp)
            st=PartyStats(CFG,datadir/'active.sqlite3')
            st.add(parse_line('Brindelforas pierces a bat for 32 points of damage.',CFG,101)[0])
            archived=archive_and_rotate(st,CFG,datadir)
            self.assertTrue(archived.exists())
            self.assertTrue(archived.with_suffix('.json').exists())
            self.assertEqual(st.event_count,0)
            st.add(parse_line('You pierce a bat for 21 points of damage.',CFG,105)[0])
            old=PartyStats(CFG,archived)
            self.assertEqual(old.report(105)['totals']['Brindelforas']['damage'],32)
            self.assertEqual(old.report(105)['totals']['Tu']['damage'],0)
            self.assertEqual(st.report(105)['totals']['Tu']['damage'],21)
            old.close();st.close()

    def test_failed_archive_does_not_delete_active_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            st=PartyStats(CFG,Path(tmp)/'active.sqlite3')
            st.add(parse_line('You pierce a bat for 21 points of damage.',CFG,100)[0])
            with mock.patch.object(st,'archive',side_effect=OSError('storage full')):
                with self.assertRaises(OSError):
                    archive_and_rotate(st,CFG,Path(tmp))
            self.assertEqual(st.event_count,1)
            self.assertEqual(st.report(100)['totals']['Tu']['damage'],21)
            st.close()

    def test_pause_effective_duration(self):
        clk=SessionClock()
        self.assertEqual(clk.effective_duration(100,120),20)
        clk.pause(120)
        self.assertEqual(clk.effective_duration(100,220),20)
        clk.resume(220)
        self.assertEqual(clk.effective_duration(100,240),40)
        clk.reset()
        self.assertEqual(clk.effective_duration(100,240),140)

@unittest.skipUnless(os.name=='nt' or os.environ.get('DISPLAY'), 'Requires a graphical display')
class GraphicalSessionFlow(unittest.TestCase):
    def test_one_click_new_session_keeps_region_and_restarts(self):
        import tkinter as tk
        import app
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            with mock.patch.multiple(app, DATA=p,CONFIG_FILE=p/'config.json',
                                     UI_FILE=p/'ui.json',DB_FILE=p/'current.sqlite3',
                                     ROSTER_FILE=p/'players.json', ABILITY_FILE=p/'abilities.json', CATALOG_FILE=p/'importadas.json',
                                     CLOCK_FILE=p/'current_session.meta.json'):
                try:
                    root=tk.Tk()
                except tk.TclError:
                    self.skipTest('No available graphical display')
                try:
                    ui=app.App(root)
                    ui.region={'left':40,'top':50,'width':400,'height':200}
                    ui.stats.add(parse_line('You pierce a bat for 21 points of damage.',ui.config,100)[0])
                    ui.check_ocr=lambda:'test-version'
                    def fake_start(resume=True):
                        ui.capturing=True
                        return True
                    ui.start_live=fake_start
                    ui.new_session()
                    self.assertEqual(ui.stats.event_count,0)
                    self.assertEqual(ui.region['left'],40)
                    self.assertTrue(ui.capturing)
                    self.assertEqual(len(list((p/'sessions').glob('*.sqlite3'))),1)
                    ui.show_overlay();root.update();ui.lock_overlay(False);root.update()
                    self.assertEqual(set(ui.overlay.panels),{'timers','me','party'})
                    ui.close()
                finally:
                    try:
                        if root.winfo_exists(): root.destroy()
                    except tk.TclError:
                        pass


@unittest.skipUnless(os.name=='nt' or os.environ.get('DISPLAY'), 'Requires a graphical display')
class GraphicalRosterFlow(unittest.TestCase):
    def test_known_player_persists_without_becoming_automatic_party_member(self):
        import tkinter as tk
        import app
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            with mock.patch.multiple(app,DATA=p,CONFIG_FILE=p/'config.json',
                    UI_FILE=p/'ui.json',DB_FILE=p/'current.sqlite3',
                    ROSTER_FILE=p/'players.json',ABILITY_FILE=p/'abilities.json', CATALOG_FILE=p/'importadas.json',
                    CLOCK_FILE=p/'current_session.meta.json'):
                r=tk.Tk()
                try:
                    a=app.App(r)
                    a.player_choice.set('Jumel')
                    a.add_party_player()
                    self.assertIn('Jumel',a.config.members)
                    a.remove_party_player('Jumel')
                    self.assertNotIn('Jumel',a.config.members)
                    self.assertIn('Jumel',a.roster.names)
                    a.close()
                    other=app.App(tk.Tk())
                    self.assertIn('Jumel',other.roster.names)
                    self.assertNotIn('Jumel',other.config.members)
                    other.close()
                finally:
                    try:
                        if r.winfo_exists(): r.destroy()
                    except tk.TclError:
                        pass

if __name__=='__main__': unittest.main()
