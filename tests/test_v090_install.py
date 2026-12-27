"""v0.9.0-beta5: installed copy, history carried over and updates."""
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import time
import unittest
from unittest import mock

import old_data
import places
from safe_store import InstanceLock
from tests_support import GRAPHICAL, AppCase, Folder
import updates
from updates import Release, UpdateError

URL = 'https://example.org/'


def published(content=b'installer', **changes):
    return {'version': '99.0.0', 'url': URL + 'i.exe', 'size': len(content),
            'sha256': hashlib.sha256(content).hexdigest(), **changes}


def serving(content):
    return lambda _url, _timeout: io.BytesIO(content if isinstance(content, bytes) else json.dumps(content).encode())


class Versions(unittest.TestCase):
    def test_order(self):
        order = ['0.8.4', '0.9.0-dev2', '0.9.0-beta4', '0.9.0-beta10', '0.9.0-rc1', '0.9.0', '0.10.0-beta1']
        self.assertEqual(sorted(reversed(order), key=updates.version_key), order)
        for text in ('', '1.0', '0.9.0-beta', '0.9.0 beta4', '../0.9.0'):
            self.assertRaises(ValueError, updates.version_key, text)

    def test_only_a_newer_version_is_offered(self):
        self.assertEqual(updates.check('0.9.0', URL, serving(published())).version, '99.0.0')
        self.assertIsNone(updates.check('99.0.0', URL, serving(published())))
        self.assertIsNone(updates.check('99.0.1-beta1', URL, serving(published())))

    def test_unusable_information_is_refused(self):
        for bad in (b'<html>', [], {}, published(version='abc'), published(url='http://example.org/i.exe'),
                    published(url='file:///c:/i.exe'), published(size=0), published(size='9'), published(sha256='00')):
            with self.assertRaises(UpdateError):
                updates.check('0.9.0', URL, serving(bad))

    def test_no_network_is_explained(self):
        def broken(_url, _timeout):
            raise OSError('sem rede')
        with self.assertLogs('mnm'), self.assertRaisesRegex(UpdateError, 'internet'):
            updates.check('0.9.0', URL, broken)

    def test_the_shipped_source_is_usable(self):
        self.assertTrue(updates.source_url().startswith('https://github.com/'))


class Download(Folder):
    def release(self, **changes):
        return Release(**{'notes': '', **published(**changes)})

    def test_the_exact_file_is_kept(self):
        seen = []
        path = updates.download(self.release(), self.d / 'updates', seen.append, serving(b'installer'))
        self.assertEqual((path.read_bytes(), seen[-1]), (b'installer', 1.0))

    def test_anything_else_is_deleted(self):
        for content in (b'install', b'installeR', b'installer and more'):
            with self.assertRaises(UpdateError):
                updates.download(self.release(), self.d, opener=serving(content))
            self.assertEqual(list(self.d.iterdir()), [])

    def test_the_outcome_is_told_once(self):
        self.assertEqual(updates.result(self.d, '2.0.0'), '')
        for wanted, outcome in (('2.0.0', 'done'), ('3.0.0', 'failed')):
            updates.expect(self.d, wanted)
            self.assertEqual([updates.result(self.d, '2.0.0') for _ in range(2)], [outcome, ''])


class OldHistory(Folder):
    def old(self, name='MnM_Companion_v0.9.0-beta4_Windows/MnM', sessions=2):
        data = self.d / 'Downloads' / name / 'data'
        (data / 'sessions').mkdir(parents=True)
        with sqlite3.connect(data / 'current_session.sqlite3') as db:
            db.execute('CREATE TABLE t (a)')
        db.close()
        (data / 'ui.json').write_text('{}')
        (data / 'app.lock').write_text('')
        for i in range(sessions):
            (data / 'sessions' / f'session_{i}.sqlite3').write_bytes(b'x' * i)
        return data

    def test_it_is_found_and_copied_and_the_original_stays(self):
        data = self.old()
        other = self.d / 'Downloads' / 'outro' / 'data'
        other.mkdir(parents=True)
        (other / 'config.json').write_text('{}')  # another program's
        found = old_data.search([self.d / 'Downloads'])
        self.assertEqual([(f.folder, f.sessions) for f in found], [(data, 2)])
        target = self.d / 'perfil' / 'data'
        old_data.bring(data, target)
        self.assertTrue(old_data.has_data(target))
        self.assertEqual(len(list((target / 'sessions').iterdir())), 2)
        self.assertFalse((target / 'app.lock').exists())
        self.assertTrue(old_data.has_data(data))
        self.assertEqual([p.name for p in target.parent.iterdir()], ['data'])

    def test_existing_history_is_never_replaced(self):
        data = self.old()
        with self.assertRaises(OSError):
            old_data.bring(data, data)

    def test_an_open_old_version_is_refused(self):
        data = self.old()
        lock = InstanceLock(data / 'app.lock')
        self.assertTrue(lock.acquire())
        self.addCleanup(lock.release)
        with self.assertRaisesRegex(OSError, 'aberta'):
            old_data.bring(data, self.d / 'data')
        self.assertFalse((self.d / 'data').exists())

    def test_an_interrupted_copy_leaves_nothing(self):
        data = self.old()
        with mock.patch('old_data._files', side_effect=[{'a': 1}, {}]), self.assertRaises(OSError):
            old_data.bring(data, self.d / 'data')
        self.assertEqual([p.name for p in self.d.iterdir()], ['Downloads'])

    def test_the_app_folder_or_its_data_folder_may_be_chosen(self):
        data = self.old()
        self.assertEqual(old_data.inspect(data).folder, old_data.inspect(data.parent).folder)
        self.assertIsNone(old_data.inspect(self.d))


class ShippedTesseract(Folder):
    def test_a_choice_that_works_is_kept(self):
        shipped, own = self.d / 'tesseract.exe', self.d / 'meu.exe'
        shipped.touch(); own.touch()
        with mock.patch.object(places, 'SHIPPED_TESSERACT', shipped):
            for saved in (None, '', places.OLD_TESSERACT, str(self.d / 'apagado.exe')):
                self.assertEqual(places.tesseract_path(saved), str(shipped))
            self.assertEqual(places.tesseract_path(str(own)), str(own))
        with mock.patch.object(places, 'SHIPPED_TESSERACT', None):
            self.assertEqual(places.tesseract_path(None), places.OLD_TESSERACT)
            self.assertEqual(places.tesseract_path(r'D:\t.exe'), r'D:\t.exe')


@GRAPHICAL
class Button(AppCase):
    def open_installed(self, answer):
        with mock.patch.multiple(places, INSTALLED=True, UPDATES=self.d / 'updates'), \
                mock.patch.object(updates, 'check', answer):
            ui = self.open()
            self.settle(ui)
        return ui

    def settle(self, ui):
        until = time.time() + 5
        while (ui.updater.busy or not ui.updater.answers.empty()) and time.time() < until and not ui._closing:
            ui.updater.poll()
            time.sleep(0.01)

    def test_from_a_folder_there_is_nothing_to_update(self):
        ui = self.open()
        self.assertFalse(ui.updater.usable)
        ui.updater.press()
        self.assertFalse(ui.updater.busy)

    def test_no_network_changes_nothing_but_the_text(self):
        ui = self.open_installed(mock.Mock(side_effect=UpdateError('sem rede')))
        self.assertEqual((ui.updater.release, ui.updater.text), (None, 'sem rede'))
        self.assertFalse(ui.main_ui.update_button.winfo_manager())

    def test_press_downloads_closes_and_hands_over(self):
        release = Release(notes='', **published())
        ui = self.open_installed(mock.Mock(return_value=release))
        self.assertEqual(ui.main_ui.update_button.cget('text'), 'Atualizar para 99.0.0')
        self.assertTrue(ui.main_ui.update_button.winfo_manager())
        installer = self.d / 'i.exe'
        with mock.patch('ui.updating.messagebox') as box, mock.patch.object(updates, 'download', return_value=installer) as get:
            box.askyesno.return_value = False
            ui.updater.press()
            get.assert_not_called()
            box.askyesno.return_value = True
            ui.updater.press()
            self.settle(ui)
        self.assertTrue(ui._closing)
        (self.d / 'updates').mkdir()
        with mock.patch.object(updates, 'start_installer') as start:
            ui.updater.hand_over()
        start.assert_called_once_with(installer)
        self.assertEqual(updates.result(self.d / 'updates', '99.0.0'), 'done')

    def test_staying_open_cancels_the_installation(self):
        ui = self.open_installed(mock.Mock(return_value=Release(notes='', **published())))
        with mock.patch('ui.updating.messagebox'), mock.patch.object(updates, 'download', return_value=self.d / 'i.exe'), \
                mock.patch.object(ui, 'close'):  # the user chose not to lose unsaved events
            ui.updater.press()
            self.settle(ui)
        with mock.patch.object(updates, 'start_installer') as start:
            ui.updater.hand_over()
        start.assert_not_called()


if __name__ == '__main__':
    unittest.main()
