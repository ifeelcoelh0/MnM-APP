"""Shared fixtures: a temporary data folder and an App bound to it."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock


class Folder(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)


GRAPHICAL = unittest.skipUnless(os.name == 'nt' or os.environ.get('DISPLAY'), 'Needs graphical environment')


class AppCase(Folder):
    def setUp(self):
        super().setUp()
        import app
        self.app = app
        d = self.d
        p = mock.patch.multiple(app, DATA=d, CONFIG_FILE=d/'config.json', UI_FILE=d/'ui.json',
            DB_FILE=d/'current.sqlite3', ROSTER_FILE=d/'players.json', ABILITY_FILE=d/'abilities.json', CATALOG_FILE=d/'importadas.json',
            CLOCK_FILE=d/'clock.json')
        p.start()
        self.addCleanup(p.stop)
        app.log.disabled = True
        self.addCleanup(setattr, app.log, 'disabled', False)
        self.box = mock.patch.object(app, 'messagebox').start()
        self.addCleanup(mock.patch.stopall)

    def open(self):
        import tkinter as tk
        ui = self.app.App(tk.Tk())
        self.addCleanup(lambda: ui._closing or ui.close())
        return ui
