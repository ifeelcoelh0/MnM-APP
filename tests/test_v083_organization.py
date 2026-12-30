"""v0.8.3: read-only archive viewer + view/controller boundaries."""
from __future__ import annotations
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from engine import PartyConfig, PartyStats, parse_line
from session_lifecycle import archive_and_rotate
from session_history import enumerate_archives, inspect_archive


class ArchiveViewerTests(unittest.TestCase):
    def test_archive_readonly_and_snapshot_identities(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            cfg = PartyConfig('Tu', ['Jumel','Grolm'], pets={'Skeleton':'Jumel'}, aliases={})
            st = PartyStats(cfg, folder/'current_session.sqlite3')
            e1=parse_line('Jumel pierces a bat for 45 points of damage.',cfg,100)[0]
            e2=parse_line('a bat hits Gralm for 17 points of damage.',cfg,101)[0]
            e3=parse_line('Skeleton pierces a bat for 15 points of damage.',cfg,102)[0]
            st.add_many([e1,e2,e3])
            path=archive_and_rotate(st,cfg,folder)
            self.assertIsNotNone(path)
            st.close()
            before=path.read_bytes()
            record=inspect_archive(path)
            self.assertEqual(record.events,3)
            self.assertEqual(record.totals['Jumel']['damage'],60)
            self.assertEqual(record.totals['Grolm']['incoming'],17)
            self.assertEqual(record.total_damage,60)
            self.assertEqual(record.duration,2)
            self.assertFalse(record.error)
            self.assertEqual(before,path.read_bytes())
            self.assertEqual(enumerate_archives(folder/'sessions'),[path])

    def test_no_history_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'missing'
            self.assertEqual(enumerate_archives(path),[])
            self.assertFalse(path.exists())

    def test_missing_config_shows_error_without_modifying_db(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'session_20260101.sqlite3'
            c=sqlite3.connect(p)
            c.execute('create table events (id integer primary key, timestamp real, source text, kind text, amount integer, ability text, target text)')
            c.commit(); c.close()
            saved=p.read_bytes()
            s=inspect_archive(p)
            self.assertTrue(s.error)
            self.assertEqual(p.read_bytes(),saved)

    def test_read_legacy_schema_with_missing_optional_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'session_20260101.sqlite3'
            cfg=PartyConfig('Tu',['Skello'],pets={},aliases={})
            cfg.save(path.with_suffix('.json'))
            conn=sqlite3.connect(path)
            conn.execute('create table events(id integer primary key, timestamp real,source text,kind text,amount integer,ability text,target text)')
            conn.execute("insert into events(timestamp,source,kind,amount,ability,target) values(100,'Skello','damage',22,'Slash','bat')")
            conn.commit();conn.close()
            result=inspect_archive(path)
            self.assertFalse(result.error)
            self.assertEqual(result.totals['Skello']['damage'],22)
            self.assertEqual(result.events,1)

    def test_corrupt_archive_yields_error_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'session_20260101.sqlite3'
            path.write_bytes(b'not a real sqlite database')
            PartyConfig('Tu',[],pets={},aliases={}).save(path.with_suffix('.json'))
            self.assertTrue(inspect_archive(path).error)


@unittest.skipUnless(os.name == 'nt' or os.environ.get('DISPLAY'), 'Needs graphical environment')
class MainWindowTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import app
        self.tdir=tempfile.TemporaryDirectory()
        self.folder=Path(self.tdir.name)
        self.appmod=app
        self.patch=mock.patch.multiple(app, DATA=self.folder,
             CONFIG_FILE=self.folder/'config.json', UI_FILE=self.folder/'ui.json',
             DB_FILE=self.folder/'current_session.sqlite3',
             ROSTER_FILE=self.folder/'players.json',ABILITY_FILE=self.folder/'abilities.json', CATALOG_FILE=self.folder/'importadas.json',
             CLOCK_FILE=self.folder/'clock.json')
        self.patch.start()
        self.root=tk.Tk()
        self.ui=app.App(self.root)
        self.root.update()

    def tearDown(self):
        try:
            if self.root.winfo_exists():
                self.ui.close()
        finally:
            self.patch.stop()
            self.tdir.cleanup()

    def test_four_pages_and_overlay_share_controller_actions(self):
        from ui.main_window import CombatPage, GroupPage, SessionsPage, SettingsPage
        pages=self.ui.main_ui.pages
        self.assertEqual(set(pages), {'setup','combat','group','sessions','settings'})
        self.assertIsInstance(pages['combat'],CombatPage)
        self.assertIsInstance(pages['group'],GroupPage)
        self.assertIsInstance(pages['sessions'],SessionsPage)
        self.assertIsInstance(pages['settings'],SettingsPage)
        for target in pages:
            self.ui.main_ui.show_page(target)
            self.root.update()
            self.assertEqual(self.ui.main_ui.selected_page,target)
        self.ui.show_settings()
        self.assertEqual(self.ui.main_ui.selected_page,'settings')
        # Assert the original button is wired to the controller without
        # starting real OCR (which would open a modal Tesseract warning).
        self.assertIn('toggle_run', str(self.ui.live_button.cget('command')))

    def test_group_add_remove_friend_and_pet_without_confusing_library(self):
        group=self.ui.main_ui.pages['group']
        self.ui.player_choice.set('Jumel')
        self.ui.add_party_player()
        self.assertIn('Jumel',self.ui.config.members)
        group.refresh()
        group.pet_name.set('Skeleton')
        group.pet_owner.set('Jumel')
        group.add_pet()
        self.assertEqual(self.ui.config.pets['Skeleton'],'Jumel')
        self.assertIn('Jumel',self.ui.roster.names)
        group.refresh()
        self.ui.remove_party_player('Jumel')
        self.assertNotIn('Jumel',self.ui.config.members)
        self.assertNotIn('Skeleton',self.ui.config.pets)
        self.assertIn('Jumel',self.ui.roster.names)

    def test_archive_preview_ignores_current_party_and_preserves_active(self):
        self.ui.player_choice.set('Jumel')
        self.ui.add_party_player()
        self.ui.stats.add(parse_line('Jumel pierces a bat for 24 points of damage.',self.ui.config,100)[0])
        archive=archive_and_rotate(self.ui.stats,self.ui.config,self.folder)
        self.ui.other.set('')
        self.ui.apply_config()
        self.ui.stats.add(parse_line('You pierce a bat for 4 points of damage.',self.ui.config,110)[0])
        page=self.ui.main_ui.pages['sessions']
        self.ui.main_ui.show_page('sessions')
        self.assertEqual(page.items,[archive])
        self.assertEqual(self.ui.stats.event_count,1)
        page.select(archive)
        self.assertEqual(page.totals._shown[0][:2],('Jumel','24'))
        self.assertEqual(self.ui.stats.report(110)['totals']['You']['damage'],4)


if __name__=='__main__': unittest.main()
