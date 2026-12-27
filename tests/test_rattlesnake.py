"""Regressions from the user's October rattlesnake combat screenshot."""
import unittest
from engine import PartyConfig, PartyStats, parse_line
from ocr_source import FrameChangeDetector
from PIL import Image, ImageDraw

class RattlesnakeRegression(unittest.TestCase):
    def test_rattlesnake_dps_incoming_and_spell(self):
        cfg = PartyConfig('Tu', [], {})
        lines = [
            'Your Cacophonic Vocalization hits a rattlesnake for 49 points of Magic Damage.',
            'You pierce a rattlesnake for 26 points of damage.',
            'You pierce a rattlesnake for 28 points of damage.',
            'a rattlesnake bites YOU for 1 point of damage.',
            "a rattlesnake's Kick hits YOU for 2 points of damage!",
            'You plerce a rattlesnake for 28 points of damage.',
            'You pierce a rattlesnake for 15 points of damage.',
            'You plerce a rattlesnake for 23 points of damage.',
        ]
        evs = [ev for s in lines for ev in parse_line(s, cfg, 100)]
        stats=PartyStats(cfg)
        stats.add_many(evs)
        rep=stats.report(now=101)
        self.assertEqual(rep['totals']['Tu']['damage'],169)
        self.assertEqual(rep['totals']['Tu']['incoming'],3)
        self.assertEqual(rep['events'],8)
        self.assertEqual([e.ability for e in evs if e.kind == 'incoming'], ['Bite', 'Kick'])

    def test_incoming_spells_dont_count_for_dps(self):
        c=PartyConfig('Tu',[],{})
        for line in ["a rattlesnake's Kick hits YOU for 2 points of damage!",
                     "a wererat stalker's Quick Shot hits YOU for 19 points of damage!", 
                     "a rattlesnake's Slash hits a rat for 18 points of damage!"]:
            results=parse_line(line,c)
            self.assertTrue(len(results)==1 and results[0].kind=='incoming' if 'YOU' in line else results==[])

    def test_visual_detector_independent(self):
        d=FrameChangeDetector()
        a=Image.new('RGB',(480,250),'black')
        self.assertTrue(d.check(a)[0])
        self.assertFalse(d.check(a)[0])
        ImageDraw.Draw(a).rectangle((1,2,350,35),fill='white')
        self.assertTrue(d.check(a)[0])

if __name__ == '__main__': unittest.main()
