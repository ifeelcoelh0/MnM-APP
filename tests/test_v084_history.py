"""v0.8.4: party changes keep the past; damaged files never cost data."""
from __future__ import annotations
import csv
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest import mock

from engine import Event, NewerDatabase, PartyConfig, PartyStats, parse_line, ranking
from safe_store import InstanceLock, backup_path, read_json, write_json
from session_history import inspect_archive
from session_lifecycle import archive_and_rotate
from tests_support import AppCase, Folder, GRAPHICAL

FULL = PartyConfig('Tu', ['Gralm', 'Grolm'], {'Skeleton': 'Gralm'}, {})
LINES = ['Gralm slashes a bat for 40 points of damage.',
         'Skeleton hits a bat for 7 points of damage.',
         'Grolm slashes a bat for 5 points of damage.',
         'a bat bites Gralm for 9 points of damage.',
         'You pierce a bat for 3 points of damage.']


def events(cfg=FULL):
    return [parse_line(line, cfg, 100 + i)[0] for i, line in enumerate(LINES)]


def old_database(path, rows):
    """Exactly the 0.8.3 schema."""
    c = sqlite3.connect(path)
    c.execute("""CREATE TABLE events (id INTEGER PRIMARY KEY, timestamp REAL, source TEXT, kind TEXT,
        amount INTEGER, ability TEXT, target TEXT, school TEXT, raw TEXT, inferred_target INTEGER,
        source_raw TEXT DEFAULT '', target_raw TEXT DEFAULT '', confidence TEXT DEFAULT 'confirmed',
        normalized TEXT DEFAULT '', corrections TEXT DEFAULT '')""")
    c.executemany('INSERT INTO events VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        [(e.timestamp, e.source, e.kind, e.amount, e.ability, e.target, e.school, e.raw, 0,
          e.source_raw, e.target_raw, e.confidence, e.normalized, e.corrections) for e in rows])
    c.commit()
    c.close()


class PlayerHistory(Folder):
    def check_past(self, st):
        totals = st.report(110)['totals']
        self.assertEqual((totals['Gralm']['damage'], totals['Gralm']['incoming']), (47, 9))
        self.assertEqual(totals['Grolm']['damage'], 5)  # similar name receives nothing

    def test_removed_player_keeps_results_in_ranking_restart_and_archive(self):
        db = self.d / 'a.sqlite3'
        st = PartyStats(FULL, db)
        st.add_many(events())
        after = PartyConfig('Tu', ['Grolm'], {}, {})
        st.config = after
        self.check_past(st)
        rows = ranking(st.report(110), after.members, 'Total damage')
        self.assertEqual(rows[0], ('Gralm', 47, False))
        # Gone from the 60 s view once inactive, still in the totals.
        self.assertNotIn('Gralm', [r[0] for r in ranking(st.report(500), after.members, 'DPS 60s')])
        st.close()
        st = PartyStats(after, db)
        self.check_past(st)
        record = inspect_archive(archive_and_rotate(st, after, self.d))
        st.close()
        self.assertEqual((record.totals['Gralm']['damage'], record.unattributed), (47, 0))

    def test_readding_a_player_joins_both_parts(self):
        st = PartyStats(FULL)
        st.add_many(events())
        st.config = PartyConfig('Tu', [], {}, {})
        st.config = PartyConfig('Tu', ['gralm'], {}, {})
        st.add(parse_line('Gralm slashes a bat for 1 points of damage.', st.config, 109)[0])
        self.assertEqual(st.report(110)['totals']['gralm']['damage'], 48)

    def test_pet_owner_change_applies_from_then_on(self):
        st = PartyStats(FULL)
        st.add_many(events())
        st.config = PartyConfig('Tu', ['Gralm', 'Grolm'], {'Skeleton': 'Grolm'}, {})
        st.add(parse_line(LINES[1], st.config, 109)[0])
        r = st.report(110)
        self.assertEqual((r['totals']['Gralm']['damage'], r['totals']['Grolm']['damage']), (47, 12))
        self.assertEqual(r['pets_by_owner']['Grolm']['Skeleton']['damage'], 7)

    def test_explicit_correction_moves_only_what_the_party_explains(self):
        for db in (None, self.d / 'a.sqlite3'):
            st = PartyStats(FULL, db)
            st.add_many(events())
            self.assertEqual(st.pending_corrections(), [])
            st.config = PartyConfig('Tu', ['Grolm'], {'Skeleton': 'Grolm'}, {})
            st.correct_history(st.pending_corrections())
            t = st.report(110)['totals']
            self.assertEqual((t['Gralm']['damage'], t['Grolm']['damage']), (40, 12))
            self.assertEqual([e.attribution for e in st.iter_events()].count('corrected'), 1)
            st.close()

    def test_rename_moves_the_total_unchanged(self):
        st = PartyStats(FULL, self.d / 'a.sqlite3')
        st.add_many(events())
        st.config = PartyConfig('Mario', FULL.players, FULL.pets, {})
        st.rename_owner('Tu', 'Mario')
        t = st.report(110)['totals']
        self.assertEqual(t['Mario']['damage'], 3)
        self.assertNotIn('Tu', t)
        st.close()


class Migration(Folder):
    def test_083_database_keeps_events_totals_and_a_copy(self):
        db = self.d / 'current.sqlite3'
        old_database(db, events())
        st = PartyStats(FULL, db)
        t = st.report(110)['totals']
        self.assertEqual([t[n]['damage'] for n in ('Tu', 'Gralm', 'Grolm')], [3, 47, 5])
        self.assertEqual({e.attribution for e in st.iter_events()}, {'migrated'})
        self.assertEqual([e.raw for e in st.iter_events()], LINES)
        st.close()
        copy = sqlite3.connect(self.d / 'current.before-0.8.4.sqlite3')
        self.assertEqual(copy.execute('SELECT COUNT(*) FROM events').fetchone()[0], 5)
        self.assertNotIn('owner', [r[1] for r in copy.execute('PRAGMA table_info(events)')])
        copy.close()

    def test_player_already_removed_in_083_comes_back(self):
        db = self.d / 'current.sqlite3'
        old_database(db, events())
        st = PartyStats(PartyConfig('Tu', ['Grolm'], {}, {}), db)
        t = st.report(110)['totals']
        self.assertEqual((t['Gralm']['damage'], t['Grolm']['damage']), (40, 5))
        self.assertEqual(t['Skeleton']['damage'], 7)  # its owner was not recorded by 0.8.3
        st.close()

    def test_old_archive_shows_removed_player_and_is_not_modified(self):
        path = self.d / 'session_1.sqlite3'
        old_database(path, events())
        PartyConfig('Tu', ['Grolm'], {}, {}).save(path.with_suffix('.json'))
        before = path.read_bytes()
        self.assertEqual(inspect_archive(path).totals['Gralm']['damage'], 40)
        self.assertEqual(path.read_bytes(), before)

    def test_interrupted_migration_changes_nothing(self):
        db = self.d / 'current.sqlite3'
        old_database(db, events())
        with mock.patch.object(PartyStats, '_attributed', side_effect=RuntimeError('interrompida')):
            with self.assertRaises(RuntimeError):
                PartyStats(FULL, db)
        c = sqlite3.connect(db)
        self.assertNotIn('owner', [r[1] for r in c.execute('PRAGMA table_info(events)')])
        c.close()
        st = PartyStats(FULL, db)
        self.assertEqual(st.event_count, 5)
        st.close()

    def test_newer_database_is_refused(self):
        c = sqlite3.connect(self.d / 'x.sqlite3')
        c.execute('PRAGMA user_version=99')
        c.close()
        with self.assertRaises(NewerDatabase):
            PartyStats(FULL, self.d / 'x.sqlite3')


class PortugueseSessions(Folder):
    def test_a_player_without_a_name_keeps_the_results(self):
        db = self.d / 'e.sqlite3'
        old = PartyStats(PartyConfig('Tu', [], {}, {}), db)
        old.add_many([Event(100, 'Tu', 'damage', 7, 'Hit', 'bat', raw='x'), Event(101, '', 'incoming', 2, '', '', owner='Desconhecido')])
        old.close()
        PartyConfig('Tu', [], {}, {}).save(self.d / 'config.json')
        st = PartyStats(PartyConfig.load(self.d / 'config.json'), db)
        self.addCleanup(st.close)
        totals = st.report(110)['totals']
        self.assertEqual((totals['Tu']['damage'], totals['Unknown']['incoming']), (7, 2))


class SafeFiles(Folder):
    def test_damaged_file_restores_last_good_copy_and_keeps_original(self):
        path = self.d / 'config.json'
        FULL.save(path)
        PartyConfig('Tu', ['Outro'], {}, {}).save(path)  # the copy is now FULL
        for damage in (b'', b'{"player_name": "T', b'[]', b'{"players": "Gralm"}', b'\xff\xfe\x00'):
            with self.subTest(damage=damage):
                path.write_bytes(damage)
                notices = []
                self.assertEqual(PartyConfig.load(path, notices).players, FULL.players)
                self.assertEqual(len(notices), 1)
                self.assertTrue(any(p.read_bytes() == damage for p in self.d.glob('config.damaged-*')))
                self.assertEqual(json.loads(path.read_bytes())['players'], FULL.players)

    def test_no_copy_means_neutral_party_never_example_names(self):
        path = self.d / 'config.json'
        path.write_text('lixo')
        self.assertEqual(PartyConfig.load(path).to_dict(),
                         dict(player_name='You', players=[], pets={}, aliases={}))

    def test_failed_write_leaves_previous_file(self):
        path = self.d / 'a.json'
        write_json(path, {'v': 1})
        with mock.patch('safe_store.os.fsync', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                write_json(path, {'v': 2})
        self.assertEqual(read_json(path, dict), {'v': 1})

    def test_damaged_file_never_replaces_the_good_copy(self):
        path = self.d / 'a.json'
        write_json(path, {'v': 1}); write_json(path, {'v': 2})
        path.write_text('lixo')
        write_json(path, {'v': 3})
        self.assertEqual(json.loads(backup_path(path).read_text()), {'v': 1})

    def test_lock_excludes_a_second_process_and_is_released(self):
        lock = InstanceLock(self.d / 'app.lock')
        self.assertTrue(lock.acquire())
        code = ('import sys; sys.path.insert(0, sys.argv[1]); from safe_store import InstanceLock; '
                'print(InstanceLock(sys.argv[2]).acquire())')
        def other():
            return subprocess.run([sys.executable, '-c', code, str(Path(__file__).parents[1]),
                                   str(self.d / 'app.lock')], capture_output=True, text=True).stdout.strip()
        self.assertEqual(other(), 'False')
        lock.release()
        self.assertEqual(other(), 'True')


@GRAPHICAL
class AppFlow(AppCase):
    def party(self, ui):
        ui.other.set('Gralm, Grolm')
        ui.pet_map.set('Skeleton=Gralm')
        ui.apply_config()
        ui.stats.add_many(events())

    def test_remove_player_through_the_interface(self):
        ui = self.open()
        self.party(ui)
        ui.remove_party_player('Gralm')
        self.assertEqual(ui.config.players, ['Grolm'])
        ui.mode.set('Total damage')
        self.assertIn(('Gralm (left)', '47'), [row[:2] for row in ui.view.ranking])
        ui.main_ui.show_page('sessions')
        self.assertIn(('   Skeleton (pet)', '7'), [row[:2] for row in ui.main_ui.pages['sessions'].totals._shown])
        ui.show_overlay()
        ui.root.update()
        target = self.d / 'e.csv'
        with mock.patch.object(self.app.filedialog, 'asksaveasfilename', return_value=str(target)):
            ui.export_csv()
        with target.open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f, delimiter=';'))
        self.assertEqual(sum(int(r['amount']) for r in rows if r['owner'] == 'Gralm' and r['kind'] == 'damage'), 47)

    def test_rename_same_or_other_character(self):
        ui = self.open()
        self.party(ui)
        ui.me.set('Mario'); ui.apply_config()            # placeholder: no question
        self.box.askyesno.assert_not_called()
        ui.pet_map.set('Lobo=Mario'); ui.apply_config()
        self.box.askyesno.return_value = True
        ui.me.set('Pedra'); ui.apply_config()
        self.assertEqual(ui.config.pets, {'Lobo': 'Pedra'})
        self.assertEqual(ui.stats.report(110)['totals']['Pedra']['damage'], 3)
        self.box.askyesno.return_value = False
        ui.me.set('Outro'); ui.apply_config()
        self.assertEqual(ui.config.pets, {})
        t = ui.stats.report(110)['totals']
        self.assertEqual((t['Pedra']['damage'], t['Outro']['damage']), (3, 0))

    def test_correction_asks_first_and_keeps_a_copy(self):
        ui = self.open()
        self.party(ui)
        ui.pet_map.set('Skeleton=Grolm'); ui.apply_config()
        self.box.askyesno.return_value = False
        ui.correct_history()
        self.assertEqual(ui.stats.report(110)['totals']['Gralm']['damage'], 47)
        self.box.askyesno.return_value = True
        ui.correct_history()
        self.assertEqual(ui.stats.report(110)['totals']['Grolm']['damage'], 12)
        self.assertTrue((self.d / 'current.before-correction.sqlite3').exists())

    def test_every_state_file_damaged_still_opens_with_a_notice(self):
        for damage in ('[]', 'lixo', 'null', '5', '{"players": 5, "completed_pauses": 5}'):
            with self.subTest(damage=damage):
                for name in ('config', 'ui', 'players', 'abilities', 'clock'):
                    (self.d / f'{name}.json').write_text(damage)
                    (self.d / f'{name}.json.bak').write_text(damage)
                ui = self.open()
                self.assertGreaterEqual(len(ui.notices), 4)
                ui.close()

    def test_damaged_database_is_salvaged_and_set_aside(self):
        ui = self.open()
        self.party(ui)
        ui.stats.add_many([Event(200.0 + i, 'Tu', 'damage', 1, 'Pierce', 'bat', raw='x' * 80) for i in range(3000)])
        ui.close()
        db = self.d / 'current.sqlite3'
        raw = bytearray(db.read_bytes())
        raw[len(raw) // 2:len(raw) // 2 + 8192] = b'\xff' * 8192
        db.write_bytes(raw)
        ui = self.open()
        self.assertGreater(ui.stats.event_count, 500)
        self.assertEqual(ui.stats.report(110)['totals']['Gralm']['damage'], 47)
        self.assertEqual(len(list(self.d.glob('current.damaged-*'))), 1)
        ui.close()
        db.write_bytes(b'lixo' * 500)
        ui = self.open()
        self.assertEqual(ui.stats.event_count, 0)
        self.assertIn('0 events', ui.notices[0])

    def test_lost_clock_does_not_count_closed_hours(self):
        ui = self.open()
        self.party(ui)
        ui.close()
        for p in self.d.glob('clock.json*'):
            p.unlink()
        ui = self.open()
        self.assertEqual(ui.get_report()['duration'], 4)

    def test_region_returns_with_the_original_resolution(self):
        region = {'left': 1, 'top': 2, 'width': 300, 'height': 200}
        write_json(self.d / 'ui.json', {'region': region, 'screen': [1, 1], 'opacity': 'x', 'mode': 'Total damage'})
        ui = self.open()
        self.assertIsNone(ui.region)
        self.assertEqual((ui.mode.get(), ui.opacity.get()), ('Total damage', 0.89))
        ui.close()
        saved = json.loads((self.d / 'ui.json').read_text())
        self.assertEqual((saved['region'], saved['screen']), (region, [1, 1]))


if __name__ == '__main__':
    unittest.main()
