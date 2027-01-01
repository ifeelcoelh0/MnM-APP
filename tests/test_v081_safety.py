"""Guardrails for the stabilization release."""
import csv
import tempfile
import unittest
from pathlib import Path
from export import write_csv
from engine import PartyConfig, PartyStats, Event

class StabilizationTests(unittest.TestCase):
    def test_real_identity_attribution_shared_by_export(self):
        cfg=PartyConfig('Tu',['Drovvo'],pets={},aliases={'Drovvo':'Drovo'})
        stats=PartyStats(cfg)
        e=Event(1.0,'Drovo','damage',35,'Life Drain','a bat','',
                'Drovvo\'s Life Drain hits a bat for 35 points of damage.',False,
                'Drovvo','a bat')
        self.assertEqual(stats._attributed(e)[0],'Drovvo')
        with tempfile.TemporaryDirectory() as tmp:
            write_csv(Path(tmp)/'e.csv',stats,[e],[],[])
            with open(Path(tmp)/'e.csv',encoding='utf-8-sig',newline='') as f:
                row,=csv.DictReader(f,delimiter=';')
        self.assertEqual((row['owner'],row['source'],row['amount']),('Drovvo','Drovo','35'))

if __name__=='__main__': unittest.main()
