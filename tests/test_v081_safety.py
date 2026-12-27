"""Guardrails for the stabilization release."""
import inspect
import unittest
from pathlib import Path
from engine import PartyConfig, PartyStats, Event

class StabilizationTests(unittest.TestCase):
    def test_real_identity_attribution_shared_by_export(self):
        cfg=PartyConfig('Tu',['Skello'],pets={},aliases={'Skello':'Skelo'})
        stats=PartyStats(cfg)
        e=Event(1.0,'Skelo','damage',35,'Life Drain','a bat','',
                'Skello\'s Life Drain hits a bat for 35 points of damage.',False,
                'Skello','a bat')
        self.assertEqual(stats._attributed(e)[0],'Skello')
        self.assertIn('self.stats.attribute_event(e)',(Path(__file__).parents[1]/'app.py').read_text())

    def test_live_ocr_does_not_use_unverified_delta(self):
        src=(Path(__file__).parents[1]/'app.py').read_text()
        self.assertIn('AUTO_PROFILE,frames,False,window)',src)

if __name__=='__main__': unittest.main()
