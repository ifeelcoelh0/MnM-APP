import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw, ImageFont
from ocr_source import OCRReader, PROFILES
from visual_scroll import estimate_scroll
from reconciler import Reconciler


def make_frames():
    width, height = 450, 260
    a = Image.new('RGB', (width, height), '#120C0B')
    drawer = ImageDraw.Draw(a)
    font=ImageFont.load_default(14)  # the same on every system
    for i in range(10):
        drawer.text((7, 28 + 18*i), f'Your spell number {15+i} hits monster {i} for {15+i*i} points.', fill='white',font=font)
    b = Image.new('RGB', (width, height), '#120C0B')
    b.paste(a.crop((0,18,width,height)),(0,0))
    ImageDraw.Draw(b).text((7,height-20),'You pierce a giant beetle for 25 points of damage.',fill='white',font=font)
    return a,b


class VisualDeltaTests(unittest.TestCase):
    def test_shift_recognized_and_unchanged_rejected(self):
        a,b=make_frames()
        self.assertIsNone(estimate_scroll(a,a))
        scroll=estimate_scroll(a,b)
        self.assertIsNotNone(scroll)
        self.assertAlmostEqual(scroll[0],18,delta=2)

    def test_fallback_to_full_and_incremental_delta(self):
        a,b=make_frames()
        r=OCRReader(profile=PROFILES[1],detect_unchanged=False,incremental=True)
        with patch('ocr_engine.Engine.read', side_effect=[[(9,'first line')],[(9,'second line')]]) as mock:
            first=r.scan(a)
            second=r.scan(b)
        self.assertFalse(first.is_delta)
        self.assertTrue(second.is_delta)
        self.assertEqual(mock.call_count,2)
        self.assertEqual(second.lines,['second line'])

    def test_delta_keeps_identical_consecutive_events_distinct(self):
        recon=Reconciler()
        recon.feed(['You slash a bat for 12 points of damage.','B'])
        new,state=recon.feed_delta(['You slash a bat for 12 points of damage.'],18)
        self.assertEqual(new,[])  # no unverified event may be counted
        self.assertEqual(state,'uncertain-incremental')

if __name__=='__main__': unittest.main()
