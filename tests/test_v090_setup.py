"""v0.9.0-beta12: the first steps, and technical text only when asked for."""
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
        self.assertEqual((nav.winfo_manager(), str(self.page.go.cget('state'))), ('', 'normal'))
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
