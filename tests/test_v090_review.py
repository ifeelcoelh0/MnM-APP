"""What the code review of 0.9.0-beta8 found (2026-12-28)."""
import queue
import threading
import unittest
from unittest import mock

from ocr_source import OCRResult
import places
import start
from session_history import inspect_archive
from session_lifecycle import SessionClock, archive_and_rotate
from engine import Event, PartyConfig, PartyStats
from tests_support import GRAPHICAL, AppCase, Folder
from ui import theme


class SavedSession(Folder):
    def archive(self, clock):
        config = PartyConfig('Pedra', [], {}, {})
        stats = PartyStats(config, self.d / 'current.sqlite3')
        self.addCleanup(stats.close)
        for at in (100.0, 200.0):
            stats.add(Event(at, 'Pedra', 'damage', 10, 'Hit', 'a cat', raw='You hit a cat'))
        return archive_and_rotate(stats, config, self.d, clock=clock)

    def test_the_pauses_are_not_part_of_its_duration(self):
        clock = SessionClock()
        clock.pause(50.0)
        clock.resume(110.0)  # before and after the first result
        clock.pause(130.0)
        clock.resume(160.0)
        clock.pause(230.0)  # closed after the last one
        saved = self.archive(clock)
        self.assertEqual(inspect_archive(saved).duration, 60)
        saved.with_suffix('.meta.json').write_text('{"pause_periods": [[1]]}')
        self.assertEqual(inspect_archive(saved).duration, 100)

    def test_an_old_one_without_pauses(self):
        self.assertEqual(inspect_archive(self.archive(None)).duration, 100)


class Crash(Folder):
    def test_opening_again_keeps_the_last_crash(self):
        dialog = mock.Mock()
        with mock.patch.object(places, 'UPDATES', self.d / 'updates'), \
                mock.patch.object(start.ctypes, 'windll', dialog, create=True), \
                mock.patch.object(start.faulthandler, 'enable', lambda file: None), \
                mock.patch.object(start.runpy, 'run_path', side_effect=[RuntimeError('first'), None, None]):
            with self.assertRaises(SystemExit):
                start.main()
            start.main()
            start.main()
        self.assertIn('first', (self.d / 'crash_before.txt').read_text('utf-8'))


@GRAPHICAL
class ReadingStopped(AppCase):
    def test_an_error_is_not_shown_as_a_pause(self):
        ui = self.open()
        ui.capturing = True
        ui.show_overlay()
        ui.msg_queue.put(('error', 'OCR: broken', ui.generation))
        ui.drain_messages()
        ui.render()
        self.assertEqual(ui.capture_quality(), ('Reading stopped by an error', False))
        self.assertEqual(ui.overlay.line(), ('Reading stopped by an error', theme.WARN))
        ui.close_session('End')
        self.assertEqual(ui.capture_quality()[0], 'Not reading')

    def test_images_left_out_on_purpose_are_counted(self):
        ui = self.open()
        frames, stop = queue.Queue(), threading.Event()
        for _ in range(4):
            frames.put((None, 0.0, 0.0, 0.0, 1.0, 0.0))

        class Reader:
            memory = mock.Mock(whole=True)
            def __init__(self, *args, **kwargs): ...
            def close(self): ...
            def scan(self, image, capture_ms):
                if frames.empty():
                    stop.set()
                return OCRResult(None)
        with mock.patch.object(self.app, 'OCRReader', Reader):
            ui.live_ocr_loop(stop, ui.generation, '', '', frames, False)
        ui.drain_messages()
        self.assertEqual(ui.dropped_frames, 2)  # four taken, the first and the last were read


if __name__ == '__main__':
    unittest.main()
