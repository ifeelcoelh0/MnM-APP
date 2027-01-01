"""Combat text without an amount: misses, resists, interruptions and effects.

The patterns marked 'seen' come from a real session (2026-12-27) and those
marked 'documented' from public examples of the game log. The ones marked
'assumed' are guesses. A line that fits nothing is kept as it was read, so the
real formats can be collected.
"""
from __future__ import annotations
import re

from engine import TIME_PREFIX, WEAPON, Moment, normalize_combat_text

KINDS = {'miss': 'Missed', 'absorb': 'Absorbed', 'fizzle': 'Fizzled', 'resist': 'Resisted', 'immune': 'Immune',
         'interrupt': 'Interrupted', 'cast': 'Cast', 'effect_start': 'Effect began', 'effect_end': 'Effect ended',
         'awaken': 'Awoke', 'death': 'Death'}

ENDS_WITH_MARK = re.compile(r'\b(?:slain|resists your) .*\w$', re.I)  # the game always ends these with '!'
_ACTOR = r"(?P<actor>your|.+?['’]s)"
PATTERNS = [(kind, certainty, re.compile(pattern, re.I)) for kind, certainty, pattern in (
    ('miss', 'seen', r'(?P<actor>.+?) (?:tries|try) to (?P<ability>[a-z]+) (?P<target>.+?),? but miss(?:es)?'),
    ('miss', 'seen', r'(?P<actor>.+?) (?:tries|try) to (?P<ability>[a-z]+) (?P<target>.+?),? but .+? '
                     r'(?:parry|parries|dodges?|blocks?|ripostes?)'),
    ('absorb', 'seen', r'(?P<actor>you|.+) (?P<ability>[a-z]+?)(?:e?s)? (?P<target>(?:an? |the )?\S.*?),? '
                       r'but they absorb the attack'),
    ('fizzle', 'seen', _ACTOR + r' spell fizzles'),
    ('effect_end', 'seen', _ACTOR + r' (?P<ability>.+?) wears off of (?P<target>.+)'),
    ('interrupt', 'seen', _ACTOR + r' casting is interrupted'),
    ('awaken', 'documented', r'(?P<target>.+?) awakens'),
    ('death', 'documented', r'(?P<target>.+?) (?:has|have) been slain by (?P<actor>.+)'),
    ('death', 'seen', r'(?P<actor>you) have slain (?P<target>.+)'),
    ('death', 'seen', r'your party member (?P<actor>.+?) has slain (?P<target>.+)'),
    ('resist', 'seen', r'(?P<target>.+?) resist(?:s|ed) ' + _ACTOR + r' (?P<ability>.+)'),
    ('resist', 'assumed', _ACTOR + r' (?P<ability>.+?) (?:is|was) resisted by (?P<target>.+)'),
    ('immune', 'assumed', r'(?P<target>.+?) (?:is|are) immune to ' + _ACTOR + r' (?P<ability>.+)'),
    ('cast', 'seen', r'(?P<actor>.+?) begins? (?:casting|to cast) (?P<ability>.+)'),
)]
# Read well and of no use here; other unread lines are kept to learn from.
CHATTER = re.compile('|'.join((
    'you unleash a flurry of strikes', 'starting to attack', 'stopped attacking', 'you try to attack, but you .+',
    'the warmth of the campfire leaves you', 'you must face your target to use that ability',
    'your target is too far away to use that ability', 'you regain your concentration and continue casting',
    '.+ looks angry at .+')), re.I)


def is_chatter(line: str) -> bool:
    text = re.sub(r'\s+', ' ', TIME_PREFIX.sub('', line)).strip(' .,!|')
    return bool(CHATTER.fullmatch(text))


class MomentReader:
    def __init__(self, config, catalog):
        self.config = config
        self.effects = []
        for ability in catalog.with_messages():
            for kind, messages in (('effect_start', ability.start), ('effect_end', ability.end)):
                for message in messages:
                    pattern = '(?P<target>.+?)'.join(re.escape(p) for p in message.rstrip('.! ').split('{target}'))
                    self.effects.append((kind, re.compile(pattern, re.I), ability))

    def _person(self, text: str) -> str:
        name = re.sub(r"['’]s$", '', text.strip())
        return self.config.resolve_ocr(name) or name

    def read(self, line: str, timestamp: float, window: str = '', abilities=None) -> Moment | None:
        text = normalize_combat_text(re.sub(r'\s+', ' ', TIME_PREFIX.sub('', line)).strip().replace('’', "'"))
        text = re.sub(r'(?<=\w)[lI1]$', '', text) if ENDS_WITH_MARK.search(text) else text  # 'legionaryl': the '!'
        text = re.sub(r'[\s.,!|~—–]+$', '', text)
        if not text or re.search(r'\bfor\s+\S*\d', text, re.I):
            return None  # an amount belongs to the damage and healing reader
        player = self.config.player_name
        own = self.config.class_of(player)
        found = [(kind, m, ability) for kind, pattern, ability in self.effects if (m := pattern.fullmatch(text))
                 and (ability.status != 'uncertain' or ability.class_name == own)]  # others may share its message
        if found:
            mine = [f for f in found if f[2].class_name == own] or found
            # Several spells share a message: the shortest never promises too much.
            kind, m, ability = min(mine, key=lambda f: (f[2].duration_s is None, f[2].duration_s or 0, f[2].name))
            names = tuple(sorted({f[2].name for f in mine if f[0] == kind}))
            target = m.groupdict().get('target') or player
            return Moment(timestamp, kind, '', ability.name, self._person(target), line.strip(),
                          'documented' if len(names) == 1 else 'assumed', window, names)
        for kind, certainty, pattern in PATTERNS:
            if m := pattern.fullmatch(text):
                parts = m.groupdict()
                actor = self._person(parts.get('actor') or '')
                ability = (parts.get('ability') or '').strip()
                if kind in ('miss', 'absorb'):
                    ability = ability.capitalize()
                elif abilities and ability:
                    ability = abilities.normalize(actor, ability)[0]
                return Moment(timestamp, kind, actor, ability, self._person(WEAPON.sub('', parts.get('target') or '')),
                              line.strip(), certainty, window)
        return None


class Resists:
    """Per ability of the player: attempts, resisted and percentage, for the whole session.

    The percentage exists only when successful attempts can also be seen.
    """
    def __init__(self, player: str):
        self.player = player
        self._seen: dict[str, dict] = {}

    def add(self, m: Moment):
        if not m.ability or not (m.actor == self.player or (m.kind == 'effect_start' and not m.actor)):
            return
        row = self._seen.setdefault(m.ability, {'cast': 0, 'effect_start': 0, 'resist': 0, 'immune': 0})
        if m.kind in row:
            row[m.kind] += 1

    def rows(self) -> list[dict]:
        table = []
        for ability, n in self._seen.items():
            if not n['resist'] and not n['immune']:
                continue
            attempts = max(n['cast'], n['effect_start'] + n['resist'] + n['immune'])
            seen = n['cast'] or n['effect_start']
            table.append({'ability': ability, 'attempts': attempts if seen else None, 'resisted': n['resist'],
                          'immune': n['immune'], 'percent': 100 * n['resist'] / attempts if seen else None})
        return sorted(table, key=lambda r: (-r['resisted'], r['ability']))
