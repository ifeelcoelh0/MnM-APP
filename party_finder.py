"""Who is in the party, from the combat text alone. It only suggests.

Nothing here counts damage or changes the party: every suggestion is a question
that the user answers with one click. The evidence, from the strongest:

- The game's own list of the party, when the user lets the app read it. The
  group then follows it without questions (App.follow_members).
- "Your party member Grolm has slain a wolf!" proves that Grolm is in the party.
- Somebody with a name of their own keeps hitting monsters. They are near, and
  probably in the party, but another party can be fighting beside this one.
- The abilities tell the class, and that somebody is a pet and not a player.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from dataclasses import dataclass
import re

from combat_context import edit_distance, repair_action_verb, split_rank
from engine import normalize_combat_text, normalize_ability, repair_damage_grammar

MAX_PARTY = 6
NEAR_RESULTS = 10  # without the proof above, results before somebody is suggested
OWNERLESS_RESULTS = 150  # before asking about a pet whose owner cannot be guessed yet
PET_RESULTS = 15  # with nothing but plain blows, before somebody looks like a pet
SPELLING_RESULTS = 10  # equal readings before the configured spelling is doubted
PLAIN = {'Hit', 'Strike', 'Bash', 'Bite', 'Kick', 'Claw'}  # what a pet without spells does
_NAME = r"(?P<name>[A-Z][a-z][A-Za-z'-]*?)"
_BY_ABILITY = re.compile(_NAME + r"'s (?P<ability>.+?) (?P<verb>hits?|heals?|bleeds|burns) (?P<target>.+?) for \d")
_BY_HAND = re.compile(_NAME + r' (?P<verb>[a-z]+) (?P<target>.+?) for \d')
_SLAIN = re.compile(r"your party member (?P<name>[A-Z][A-Za-z'-]+) has slain ", re.I)
_MONSTER = re.compile(r'(?:an?|the) ')
_NOT_NAMES = {'You', 'Your', 'The', 'An'}


@dataclass(frozen=True)
class Suggestion:
    kind: str  # player, pet, same (a misread name) or spelling (a name written wrongly in Group)
    name: str
    other: str = ''  # the class of a player, the owner of a pet, or the name in Group
    results: int = 0
    certain: bool = False  # proved by the game, or a spelling that needs no question

    @property
    def key(self):
        return self.kind, self.name.casefold()


class PartyFinder:
    def __init__(self, catalog):
        self.catalog = catalog
        self.reset()

    def reset(self):
        """Another session can have another party."""
        self.results = Counter()
        self.slain = Counter()
        self.abilities = defaultdict(Counter)
        self.enemies = set()
        self.spellings = defaultdict(Counter)  # name in Group -> how the game writes it
        self.listed = {}  # name in the party list of the game -> class or ''
        self.with_pet = frozenset()  # players with a pet in the party list
        self.dismissed = set()
        self.version = 0

    def add_line(self, line: str):
        """A result of somebody who is not in Group."""
        text = repair_damage_grammar(normalize_combat_text(re.sub(r'\s+', ' ', line).strip().replace('’', "'")))[0]
        found = _BY_ABILITY.match(text)
        if found:
            ability = normalize_ability(found['ability'])
        else:
            found = _BY_HAND.match(text)
            verb = found and repair_action_verb(found['verb'])
            if not verb:
                return
            ability = 'Hit' if verb in ('hit', 'hits') else ''  # the weapon says nothing about the class
        name = found['name']
        if name in _NOT_NAMES:
            return
        if not found['verb'].startswith('heal') and not _MONSTER.match(found['target']):
            if found['target'].casefold() in ('you', 'yourself'):
                self.enemies.add(name)
            return
        self.results[name] += 1
        self.abilities[name][ability] += 1
        self.version += 1

    def add_slain(self, line: str):
        found = _SLAIN.match(line.strip())
        if found:
            self.slain[found['name']] += 1
            self.version += 1

    def set_listed(self, players: dict[str, str], with_pet=()):
        if (players, set(with_pet)) != (self.listed, self.with_pet):
            self.listed, self.with_pet = dict(players), frozenset(with_pet)
            self.version += 1

    def add_spelling(self, configured: str, read: str):
        self.spellings[configured][read] += 1
        self.version += 1

    def dismiss(self, suggestion: Suggestion):
        self.dismissed.add(suggestion.key)
        self.version += 1

    def class_of(self, name: str) -> str:
        return self.listed.get(name) or self.catalog.suggest_class(self.abilities[name])

    def is_pet(self, name: str) -> bool:
        used = {split_rank(a)[0] for a in self.abilities[name]}
        if name in self.listed or self.slain[name] or self.class_of(name):
            return False
        if any(a.category == 'pet' for ability in used for a in self.catalog.find(ability)):
            return True
        return self.results[name] >= PET_RESULTS and used <= PLAIN | self.catalog.SHARED

    def pet_class(self, name: str) -> str:
        """The class that a pet's spells give away, or ''."""
        classes = {a.class_name for ability in self.abilities[name] for a in self.catalog.find(ability)
                   if a.category == 'pet'}
        return classes.pop() if len(classes) == 1 else ''

    def _owner(self, name: str, config) -> str:
        """The only member of the party who can have this pet, or ''."""
        classes = {self.pet_class(name)} - {''} or self.catalog.pet_classes
        free = [m for m in config.members if config.class_of(m) in classes and m not in config.pets.values()]
        free = [m for m in free if m in self.with_pet] or free
        return free[0] if len(free) == 1 else ''

    def suggestions(self, config) -> list[Suggestion]:
        found, taken = [], [*config.members, *config.pets]
        for configured, read in self.spellings.items():
            (name, count), total = read.most_common(1)[0], sum(read.values())
            if configured not in taken or name == configured or name in taken or count < max(SPELLING_RESULTS, 0.8 * total):
                continue
            capitals = name.casefold() == configured.casefold()
            if capitals or not any(r.casefold() == configured.casefold() for r in read):
                found.append(Suggestion('spelling', name, configured, count, capitals or configured in config.pets or configured in self.listed))
        places = MAX_PARTY - len(config.members)
        seen = []
        for name in sorted(set(self.results) | set(self.slain) | set(self.listed),
                           key=lambda n: (n not in self.listed, -self.slain[n], -self.results[n], n)):
            if name in self.enemies or config.resolve_ocr_actor(name) or config.lost_apostrophe(name):
                continue
            if any(alike(name, other) for other in seen):
                continue  # a bad reading of somebody already suggested
            results = self.results[name]
            certain = name in self.listed or self.slain[name] > 0 and results + self.slain[name] >= 3
            close = next((n for n in taken if alike(name, n)), None)
            if close and ('same', name.casefold()) not in self.dismissed:
                if results < 2:
                    continue
                found.append(Suggestion('same', name, close, results))
            elif self.is_pet(name):
                owner = self._owner(name, config)
                if not owner and results < OWNERLESS_RESULTS:
                    continue
                found.append(Suggestion('pet', name, owner, results))
            elif places > 0 and (certain or results >= NEAR_RESULTS):
                found.append(Suggestion('player', name, self.class_of(name), results, certain))
                places -= 1
            else:
                continue
            seen.append(name)
        order = {'spelling': 0, 'same': 1, 'player': 2, 'pet': 3}
        return sorted((s for s in found if s.key not in self.dismissed), key=lambda s: (order[s.kind], not s.certain))


def alike(a: str, b: str) -> bool:
    """Close enough to ask whether they are the same name."""
    limit = max(1, min(len(a), len(b)) // 3)
    return edit_distance(a, b, limit) <= limit
