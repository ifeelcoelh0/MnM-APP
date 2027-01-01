"""The reading engine, without calling Tesseract or opening windows."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
from ocr_engine import Engine
from ocr_source import FrameChangeDetector, OCRReader
from engine import PartyConfig, PartyStats, parse_line
from reconciler import Reconciler


class ReaderTests(unittest.TestCase):
    def test_only_a_changed_image_is_worth_reading(self):
        a = Image.new('RGB', (480, 250), 'black')
        b = a.copy()
        ImageDraw.Draw(b).text((8, 190), 'You pierce a bat for 25 points of damage.', fill='white')
        detector = FrameChangeDetector()
        self.assertEqual([detector.check(image) for image in (a, a, b)], [True, False, True])

    def test_an_image_without_rows_is_always_read_whole(self):
        im = Image.new('RGB', (200, 100), 'black')
        reader = OCRReader()
        with patch.object(Engine, 'read', return_value=[(9, 'You slash a bat for 5 points of damage.')]) as mock:
            self.assertIsNotNone(reader.scan(im).lines)
            self.assertIsNotNone(reader.scan(im).lines)
            self.assertEqual(mock.call_count, 2)


class ContinuityTests(unittest.TestCase):
    def test_transient_corrupt_frame_does_not_erase_anchor(self):
        recon = Reconciler()
        recon.feed(['A', 'B', 'C'])
        self.assertEqual(recon.feed(['completely garbled'])[0], [])
        self.assertEqual(recon.feed(['B', 'C', 'D'])[0], ['D'])
        self.assertEqual(recon.uncertain_frames, 1)

    def test_resynchronizes_after_prolonged_discontinuity_without_guessing(self):
        recon = Reconciler()
        recon.feed(['A', 'B', 'C'])
        for _ in range(2):
            self.assertEqual(recon.feed(['X', 'Y', 'Z'])[0], [])
        self.assertEqual(recon.feed(['X', 'Y', 'Z'])[0], [])
        self.assertEqual(recon.feed(['Y', 'Z', 'new event'])[0], ['new event'])


class ParserIntegrityTests(unittest.TestCase):
    def test_screenshot_ocr_noise_without_value_guessing(self):
        cfg = PartyConfig('Tu', [], {})
        lines = [
            'Your Whistling Slash DI hits a giant fire beetle for 5 points of damage. 4',
            'You pierce a giant fire beetle for 30 points of damage.',
            'You pierce a giant fire beetle for 14 points of damage.',
            'You pierce a giant fire beetle for 26 points of damage.',
            'You pierce a giant fire beetle for 14 points of damage.',
            'You pierce a giant fire beetle for 13 points of damage, a',
            'a giant fire beetle bites YOU for 5 points of damage. 4',
            'You plerce a giant fire beetle for 30 points of damage.',
            'You plerce a giant fire beetle for 22 points of damage. Vv',
            'You pierce a giant fire beetle for 21 paints of damage, =',
        ]
        events = [ev for line in lines for ev in parse_line(line,cfg)]
        self.assertEqual(sum(e.amount for e in events if e.kind == 'damage'), 175)
        self.assertEqual(sum(e.amount for e in events if e.kind == 'incoming'), 5)
        self.assertEqual(len(events), 10)
        for line in [
            'You pierce a bat for XX points of damage.',
            'You pierce a bat for 15 points of damage and 9 points of extra damage.',
            'You try to pierce a bat, but a bat parries!',
        ]:
            self.assertEqual(parse_line(line,cfg), [], msg=line)

    def test_single_commit_for_batch_and_dynamic_pet_owner(self):
        cfg=PartyConfig('Tu',['Drovo','Mirra'],{'Tomomtil':'Drovo'})
        lines=["Tomomtil's Strike hits a rat for 3 points of damage.",
               'You slash a rat for 5 points of damage.']
        events = [e for line in lines for e in parse_line(line,cfg,100)]
        with tempfile.TemporaryDirectory() as temp:
            stats = PartyStats(cfg, Path(temp)/'events.sqlite3')
            stats.add_many(events)
            self.assertEqual(stats.report(now=100)['totals']['Drovo']['damage'],3)
            stats.config=PartyConfig('Tu',['Drovo','Mirra'],{'Tomomtil':'Mirra'})
            self.assertEqual(stats.report(now=100)['totals']['Drovo']['damage'],3)
            stats.correct_history(stats.pending_corrections())
            self.assertEqual(stats.report(now=100)['totals']['Mirra']['damage'],3)
            stats.close()


if __name__ == '__main__':
    unittest.main()
