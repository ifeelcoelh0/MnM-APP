"""Reading with the letters of the game. The image was drawn with them, and its names are invented."""
import os
from pathlib import Path
import unittest

from PIL import Image, ImageDraw

from letters import Letters, find_program
from ocr_source import RowMemory
from reconciler import Reconciler

IMAGE = Image.open(Path(__file__).parent / 'fixtures/game_letters.png').convert('RGB')
LINES = ["Grolm's Holy Strike hits a tundra wolf for 157 points of Holy Damage.",
         'You slash a tundra wolf for 8,319 points of damage.',
         'a tundra wolf hits YOU for 60 points of damage.',
         "Skelo's Rot Soul IV hits a tundra wolf for 474 points of Disease Damage.",
         'Dawnmere heals Pedra for 208 Health.']
BUILT = unittest.skipUnless(find_program() or os.environ.get('CI'), 'Needs: cargo build --release, in letters')


class ReadingWithLetters(unittest.TestCase):
    def setUp(self):
        self.letters = Letters()
        self.addCleanup(self.letters.close)
        self.memory = RowMemory(letters=self.letters)
        self.sent = []  # images for Tesseract

    def tesseract(self, image):
        self.sent.append(image)
        return [(image.height / 2, 'from Tesseract')]

    @BUILT
    def test_every_line_exactly_and_the_size(self):
        self.assertEqual(self.memory.read(IMAGE, self.tesseract), LINES)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.memory.read_by[:2], (5, 0))
        self.assertAlmostEqual(self.letters.size, 0.8364, delta=0.002)

    @BUILT
    def test_a_line_that_is_not_explained_goes_to_tesseract_alone(self):
        image = IMAGE.copy()
        top, bottom = 23, 40  # the second line
        ImageDraw.Draw(image).line((60, top + 6, 90, bottom - 6), (255, 255, 0), 2)
        lines = self.memory.read(image, self.tesseract)
        self.assertEqual(lines, [LINES[0], 'from Tesseract', *LINES[2:]])
        self.assertEqual(len(self.sent), 1)
        self.assertLess(self.sent[0].height, 45)

    @BUILT
    def test_a_program_that_dies_is_started_again_once(self):
        for failures in (1, 2):
            self.letters.read(IMAGE.convert('L'), [(0, 20, False)])
            self.letters._process.kill()
            self.letters._process.wait()
            self.assertEqual(self.letters.read(IMAGE.convert('L'), [(0, 20, False)]), [None])
            self.letters.failures = failures
        self.assertFalse(self.letters.usable)

    @BUILT
    def test_a_similar_hit_in_the_same_place_is_a_new_one(self):
        amounts = Image.open(Path(__file__).parent / 'fixtures/similar_hits.png').convert('RGB')
        half = amounts.height // 2
        before, after = (amounts.crop((0, top, amounts.width, top + half)) for top in (0, half))
        hit = 'You slash a tundra wolf for {} points of damage.'.format
        self.assertEqual(self.memory.read(before, self.tesseract), [hit(74), hit(20), hit(46)])
        self.assertEqual(self.memory.read(after, self.tesseract), [hit(34), hit(26), hit(46)])

    def test_without_the_program_tesseract_reads_everything(self):
        self.letters.program = Path('not there')
        for _ in range(3):
            self.memory.rows = []
            self.assertEqual(self.memory.read(IMAGE, self.tesseract), ['from Tesseract'])
        self.assertFalse(self.letters.usable)


class ExactReadings(unittest.TestCase):
    def test_another_amount_is_another_hit(self):
        hit = 'You slash a tundra wolf for {} points of damage.'.format
        r = Reconciler(lambda line: ' for ' in line)
        r.feed([hit(5), hit(74)], exact=True)
        self.assertEqual(r.feed([hit(74), hit(13)], exact=True)[0], [hit(13)])
        self.assertEqual(r.feed([hit(13), hit(18)], exact=True)[0], [hit(18)])
        self.assertEqual((r.conflicts, r.corrections), ([], []))


class EndOfAMessageAtTheTop(unittest.TestCase):
    def test_the_line_after_it_is_not_counted_again(self):
        r = Reconciler(lambda line: ' for ' in line)
        r.feed(['a', 'b', 'Grolm hits a bat for 9 points of damage.', "Grolm's Holy Strike hits a bat for 30 points of Holy Damage.",
                'Grolm hits a bat for 17 points of damage.'])
        new = ['Skelo hits a bat for 5 points of damage.', "Skelo's Rot Soul hits a bat for 74 points of Disease Damage."]
        lines, state = r.feed(['Holy Damage.', 'Grolm hits a bat for 17 points of damage.', *new])
        self.assertEqual((lines, state), (new, 'burst'))


if __name__ == '__main__':
    unittest.main()
