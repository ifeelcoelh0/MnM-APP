"""Offline audit of previously reconciled OCR decisions. Never changes session data.

Usage:
    py -3.12 replay_diagnostic.py mnm_diagnostic.json --me You \
        --players Quero Grolm Dawnmere Tolvaro

The diagnostic stores only the last 500 scans, not all screenshots. Re-parsing
these new_lines is NOT proof of total missed damage or of actual OCR recall.
"""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path

from combat_context import AbilityBook
from engine import PartyConfig, interpret_line


def audit(path: Path, config: PartyConfig) -> dict:
    obj=json.loads(path.read_text(encoding='utf-8'))
    book=AbilityBook()
    counters=Counter()
    new_damage=Counter()
    examples=[]
    for frame in obj.get('frames', []):
        for item in frame.get('decisions', []):
            recorded=item.get('events') or []
            decision=interpret_line(item['line'],config,frame.get('timestamp'),book)
            counters['lines_reviewed']+=1
            counters['new_' + decision.reason]+=1
            if recorded and not decision.events:
                counters['previously_accepted_now_missing']+=1
                examples.append({'kind':'regression','line':item['line']})
            if not recorded and decision.events:
                counters['newly_recognized_lines']+=1
                for event in decision.events:
                    if event.kind == 'damage' and config.owner(event.source):
                        new_damage[config.owner(event.source)]+=event.amount
                    # Not a correction to the exported historical totals.
                if len(examples)<15:
                    examples.append({'kind':'new_interpretation', 'line':item['line'],
                                     'events':[{'source':e.source,'amount':e.amount,'kind':e.kind}
                                               for e in decision.events]})
    return {'source_diagnostic_version':obj.get('version'),
            'scope':'Only the last frames retained by the diagnostic; no dedup re-run',
            'counters':dict(counters),
            'apparent_new_damage_not_for_adding_to_the_old_session':dict(new_damage),
            'examples':examples}


def main():
    p=argparse.ArgumentParser(description='Audit old OCR decisions without modifying any session.')
    p.add_argument('diagnostic',type=Path)
    p.add_argument('--me',default='You')
    p.add_argument('--players',nargs='*',default=[])
    args=p.parse_args()
    cfg=PartyConfig(args.me,args.players,pets={},aliases={})
    print(json.dumps(audit(args.diagnostic,cfg),ensure_ascii=False,indent=2))

if __name__=='__main__':main()
