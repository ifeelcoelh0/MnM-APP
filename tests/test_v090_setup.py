"""The start screen, the first steps, and technical text only when asked for."""
from types import SimpleNamespace
from unittest import mock

from tests_support import GRAPHICAL, AppCase

AREA = {'left': 0, 'top': 0, 'width': 300, 'height': 200}


@GRAPHICAL
class FirstSteps(AppCase):
    def setUp(self):
        super().setUp()
        self.ui = self.open()
        self.main, self.page = self.ui.main_ui, self.ui.main_ui.pages['setup']

    def test_opens_on_the_first_steps_until_there_is_an_area(self):
        nav = self.main.nav_buttons['setup']
        self.assertEqual((self.main.selected_page, nav.winfo_manager(), self.page.name.get()), ('setup', 'pack', ''))
        self.assertEqual(str(self.page.go.cget('state')), 'disabled')
        self.ui.region = dict(AREA)
        self.ui.show_regions()
        self.assertEqual((nav.winfo_manager(), str(self.page.go.cget('state'))), ('pack', 'normal'))  # always at hand
        self.ui.save_preferences()
        self.ui.close()
        self.assertEqual(self.open().main_ui.selected_page, 'combat')

    def test_a_typed_name_is_kept_without_a_save_button(self):
        self.page.name.set('Pedra')
        self.ui.show_regions()  # an area was chosen meanwhile
        self.assertEqual(self.page.name.get(), 'Pedra')
        self.page.pick_class('Enchanter')
        self.assertEqual((self.ui.config.player_name, self.ui.config.class_of('Pedra')), ('Pedra', 'Enchanter'))
        self.page.name.set('Grolm')
        self.main.show_page('combat')
        self.assertEqual((self.ui.config.player_name, self.ui.config.class_of('Grolm')), ('Grolm', 'Enchanter'))

    def test_starting_without_an_area_leads_to_the_first_steps(self):
        self.main.show_page('combat')
        self.ui.toggle_run()
        self.assertEqual((self.main.selected_page, self.ui.capturing), ('setup', False))
        self.assertIn('personal window', self.ui.status.get())
        self.box.showinfo.assert_not_called()

    def test_start_goes_to_combat(self):
        self.ui.region = dict(AREA)
        with mock.patch.object(self.ui, 'toggle_run', side_effect=lambda: setattr(self.ui, 'capturing', True)):
            self.page.start()
        self.ui.capturing = False
        self.assertEqual(self.main.selected_page, 'combat')

    def test_advanced_settings_and_technical_details_are_hidden_at_first(self):
        page = self.main.pages['settings']
        self.main.show_page('settings')
        self.assertEqual((page.advanced.winfo_manager(), page.details.winfo_manager()), ('', ''))
        page.toggle_advanced()
        page.show_technical(True)
        self.assertIn('Rows read with the letters of the game', page.details.cget('text'))
        page.toggle_advanced()
        self.assertEqual(page.advanced.winfo_manager(), '')


@GRAPHICAL
class StartScreen(AppCase):
    def setUp(self):
        super().setUp()
        self.ui = self.open()
        self.main, self.screen, self.updater = self.ui.main_ui, self.ui.main_ui.start_screen, self.ui.updater

    def buttons(self):
        return [(b.cget('text'), str(b.cget('state'))) for b in (self.screen.update_button, self.screen.go_on)]

    def test_going_on_works_while_it_checks(self):
        self.updater.usable = self.updater.busy = True
        self.updater.text = 'Checking for updates...'
        self.main.show_update(self.updater)
        self.assertEqual(self.buttons(), [('Check for updates', 'disabled'), ('Get started', 'normal')])
        self.assertEqual(self.screen.state.cget('text'), 'Checking for updates...')
        self.screen.go_on.invoke()
        self.assertEqual((self.main.start_screen, self.main.selected_page), (None, 'setup'))
        self.main.show_update(self.updater)  # the answer comes later

    def test_a_new_version_is_announced_and_installs_without_another_question(self):
        self.updater.usable, self.updater.release = True, SimpleNamespace(version='9.9.9', notes='')
        self.updater.text = self.updater.available
        self.main.show_update(self.updater)
        self.assertEqual(self.buttons(), [('Update', 'normal'), ('Get started', 'normal')])
        self.assertEqual((self.screen.news.cget('text'), self.screen.box.winfo_manager()), ('Version 9.9.9 is available', 'pack'))
        with mock.patch.object(self.updater, '_run') as run, mock.patch('ui.updating.messagebox') as box:
            self.screen.update_button.invoke()
        run.assert_called_once()
        box.askyesno.assert_not_called()

    def test_going_to_a_page_leaves_it(self):
        self.ui.show_settings()
        self.assertIsNone(self.main.start_screen)

    def test_the_guide_is_one_click_away_once_set_up(self):
        self.assertEqual(self.screen.guide.winfo_manager(), '')  # 'Get started' already opens it
        self.ui.region = dict(AREA)
        self.ui.save_preferences()
        self.ui.close()
        main = self.open().main_ui
        self.assertEqual(main.start_screen.guide.winfo_manager(), 'pack')
        main.start_screen.guide.invoke()
        self.assertEqual((main.start_screen, main.selected_page), (None, 'setup'))
