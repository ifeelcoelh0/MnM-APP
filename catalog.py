"""Classes and abilities of the game: names, categories, durations and messages.

The shipped base comes from community pages and is neither official nor
complete. It helps to read *labels* and to start timers. It never decides who
did the damage and never changes a number.
"""
from __future__ import annotations
from collections import defaultdict
import csv
from dataclasses import dataclass, fields
import json
from pathlib import Path
import re
from combat_context import VALID_RANK, edit_distance, split_rank
from safe_store import read_json, write_json

CLASSES = ('Archer', 'Bard', 'Beastmaster', 'Cleric', 'Druid', 'Elementalist', 'Enchanter', 'Fighter',
           'Inquisitor', 'Monk', 'Necromancer', 'Paladin', 'Ranger', 'Rogue', 'Shadow Knight', 'Shaman',
           'Spellblade', 'Wizard')
CATEGORIES = {'damage': 'Damage', 'dot': 'Damage over time', 'heal': 'Heal', 'buff': 'Buff',
              'debuff': 'Debuff', 'slow': 'Attack slow', 'snare': 'Snare', 'root': 'Root',
              'mez': 'Mez', 'stun': 'Stun', 'fear': 'Fear', 'charm': 'Charm', 'pet': 'Pet',
              'stance': 'Stance', 'utility': 'Utility', 'unknown': 'Unclassified'}
# As the Portuguese versions called them, in files the user may already have.
OLD_CATEGORIES = {'dano': 'damage', 'dano ao longo do tempo': 'dot', 'cura': 'heal', 'abrandar ataque': 'slow',
                  'abrandar movimento': 'snare', 'prender': 'root', 'mezz': 'mez', 'medo': 'fear',
                  'postura': 'stance', 'utilidade': 'utility', 'por classificar': 'unknown'}
STATUSES = ('listed', 'uncertain', 'removed', 'imported')
SHIPPED_FILE = Path(__file__).resolve().parent / 'abilities' / 'abilities.json'
_PREFIX = re.compile(r'^(?:Minor|Lesser|Greater) (?=.)', re.I)
MAX_DURATION_S = 24 * 3600


@dataclass(frozen=True)
class Ability:
    name: str
    class_name: str = ''  # '' while the class is not known
    category: str = 'unknown'
    level: int | None = None
    duration_s: int | None = None
    rank_durations: tuple[tuple[str, int], ...] = ()
    breaks_on_damage: bool = False
    proc: bool = False  # comes by itself with the hits, so it may repeat at any moment
    start: tuple[str, ...] = ()  # messages, with {target}
    end: tuple[str, ...] = ()
    status: str = 'listed'
    source: str = ''

    def duration(self, rank: str = '') -> int | None:
        return dict(self.rank_durations).get(rank.upper(), self.duration_s)


def parse_ability(row: dict, default_source='') -> Ability:
    """Strict: raises ValueError with the reason."""
    if not isinstance(row, dict):
        raise ValueError('invalid structure')
    name, class_name = row.get('name'), row.get('class', '')
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z':,\- ]{1,59}", name.strip()):
        raise ValueError('invalid ability name')
    known = {c.casefold(): c for c in CLASSES}
    if class_name and str(class_name).strip().casefold() not in known:
        raise ValueError(f'unknown class: {class_name}')
    category = row.get('category') or 'unknown'
    if category not in CATEGORIES:
        raise ValueError(f'unknown category: {category}')
    status = row.get('status') or 'listed'
    if status not in STATUSES:
        raise ValueError(f'unknown status: {status}')

    def whole(value, label, top):
        if value is None:
            return None
        if not isinstance(value, int) or isinstance(value, bool) or not 0 < value <= top:
            raise ValueError(f'invalid {label}: {value}')
        return value

    def messages(key):
        found = row.get(key) or []
        if not isinstance(found, list) or not all(isinstance(m, str) and len(m.strip()) >= 8 for m in found):
            raise ValueError(f'invalid message: {found}')
        if any(m.count('{target}') > 1 for m in found):
            raise ValueError('a message can only have one {target}')
        return tuple(m.strip() for m in found)

    ranks = row.get('rank_durations') or {}
    if not isinstance(ranks, dict) or not all(VALID_RANK.fullmatch(str(r)) for r in ranks):
        raise ValueError('invalid duration by rank')
    return Ability(name.strip(), known.get(str(class_name).strip().casefold(), ''), category,
                   whole(row.get('level'), 'level', 200), whole(row.get('duration_s'), 'duration', MAX_DURATION_S),
                   tuple(sorted((r.upper(), whole(d, 'duration', MAX_DURATION_S)) for r, d in ranks.items())),
                   row.get('breaks_on_damage') is True, row.get('proc') is True, messages('start'), messages('end'), status,
                   str(row.get('source') or default_source))


def ability_to_dict(a: Ability) -> dict:
    row = {'class' if f.name == 'class_name' else f.name: getattr(a, f.name) for f in fields(a)}
    row['rank_durations'] = dict(a.rank_durations)
    row['start'], row['end'] = list(a.start), list(a.end)
    return {k: v for k, v in row.items() if v not in (None, False, [], {}) or k == 'class'}


def parse_document(data) -> list[Ability]:
    if not isinstance(data, dict) or not isinstance(data.get('abilities'), list):
        raise ValueError('invalid structure')
    return [parse_ability(row, data.get('default_source', '')) for row in data['abilities']]


CSV_COLUMNS = {'class': 'class', 'ability': 'name', 'category': 'category', 'level': 'level',
               'duration_s': 'duration_s', 'breaks_on_damage': 'breaks_on_damage',
               'start_message': 'start', 'end_message': 'end'}
OLD_COLUMNS = {'classe': 'class', 'habilidade': 'ability', 'categoria': 'category', 'nivel': 'level',
               'duracao_s': 'duration_s', 'quebra_com_dano': 'breaks_on_damage',
               'mensagem_inicio': 'start_message', 'mensagem_fim': 'end_message'}


def read_import(path: Path) -> tuple[list[Ability], list[str]]:
    """Abilities from a CSV or JSON file, and the rows refused with the reason."""
    path = Path(path)
    text = path.read_bytes().decode('utf-8-sig')
    if path.suffix.lower() == '.json':
        data = json.loads(text)
        rows = data.get('abilities') if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise ValueError('The JSON file has no list of abilities.')
        numbered = list(enumerate(rows, 1))
    else:
        lines = text.splitlines()
        delimiter = ';' if lines and lines[0].count(';') >= lines[0].count(',') else ','
        reader = csv.DictReader(lines, delimiter=delimiter)
        header = {(h or '').strip().casefold(): h for h in reader.fieldnames or []}
        header = {OLD_COLUMNS.get(name, name): h for name, h in header.items()}
        if not {'class', 'ability'} <= header.keys():
            raise ValueError('The CSV needs the columns "class" and "ability".')
        numbered = []
        for raw in reader:
            row = {}
            for column, key in CSV_COLUMNS.items():
                value = (raw.get(header[column]) or '').strip() if column in header else ''
                if value:
                    row[key] = value
            if 'category' in row:
                labels = OLD_CATEGORIES | {label.casefold(): key for key, label in CATEGORIES.items()}
                row['category'] = labels.get(row['category'].casefold(), row['category'].casefold())
            for key in ('level', 'duration_s'):
                if row.get(key, '').isdecimal():
                    row[key] = int(row[key])
            for key in ('start', 'end'):
                if key in row:
                    row[key] = [row[key]]
            row['breaks_on_damage'] = row.get('breaks_on_damage', '').casefold() in ('yes', 'y', '1', 'true', 'sim', 's')
            numbered.append((reader.line_num, row))
    accepted, refused = [], []
    for number, row in numbered:
        try:
            accepted.append(parse_ability({'status': 'imported', **row} if isinstance(row, dict) else row,
                                          'imported'))
        except ValueError as exc:
            refused.append(f'row {number}: {exc}')
    return accepted, refused


class Catalog:
    """Shipped abilities plus the user's own; the user's entry wins."""
    def __init__(self, abilities=(), custom_file: Path | None = None, notices: list[str] | None = None):
        self.custom_file = Path(custom_file) if custom_file else None
        self._shipped = list(abilities)
        self._custom = (read_json(self.custom_file, parse_document, notices) if self.custom_file else None) or []
        self._index()

    @classmethod
    def load(cls, custom_file: Path | None = None, notices: list[str] | None = None, shipped=SHIPPED_FILE):
        """The app still counts damage when the shipped file is missing or damaged."""
        try:
            abilities = parse_document(json.loads(Path(shipped).read_text(encoding='utf-8')))
        except (OSError, ValueError) as exc:
            abilities = []
            if notices is not None:
                notices.append(f'The ability list did not open and has no effect: {exc}')
        return cls(abilities, custom_file, notices)

    def _index(self):
        merged = {(a.class_name, a.name.casefold()): a for a in self._shipped + self._custom}
        self.abilities = sorted(merged.values(), key=lambda a: (a.class_name, a.name))
        self._by_name = defaultdict(list)
        for a in self.abilities:
            self._by_name[a.name.casefold()].append(a)

    def add(self, abilities: list[Ability]):
        merged = {(a.class_name, a.name.casefold()): a for a in self._custom + abilities}
        if self.custom_file:
            write_json(self.custom_file, {'format': 1, 'abilities': [ability_to_dict(a) for a in merged.values()]})
        self._custom = list(merged.values())
        self._index()

    def of_class(self, class_name: str) -> list[Ability]:
        return [a for a in self.abilities if a.class_name == class_name]

    def find(self, name: str, class_name: str = '') -> list[Ability]:
        """Exact name, without rank. The class only narrows a shared name."""
        base = split_rank(name)[0].casefold()
        found = self._by_name.get(base) or self._by_name.get(_PREFIX.sub('', base)) or []
        return [a for a in found if a.class_name == class_name] or list(found)

    def official(self, name: str, class_name: str = '') -> str | None:
        """Catalogue spelling of a name without rank, or None.

        A misread name is corrected only towards one single candidate: first in
        the player's class, and in the whole game when the class is not known.
        """
        found = self._by_name.get(name.casefold())
        if found:
            return found[0].name
        prefix = _PREFIX.match(name)
        if prefix:
            inner = self.official(name[prefix.end():], class_name)
            return prefix.group(0).capitalize() + inner if inner else None
        if len(name) < 6:
            return None  # one letter separates many short words
        limit = 2 if len(name) >= 12 else 1
        names = {a.name for a in self.abilities if not class_name or a.class_name == class_name}
        near = sorted((d, n) for n in names if (d := edit_distance(name, n, limit)) <= limit)
        if near and (len(near) == 1 or near[1][0] > near[0][0]):
            return near[0][1]
        return None

    # Blessings that show under the name of whoever strikes with them.
    SHARED = {'Sanctified Weapon', 'Damage Shield'}

    @property
    def pet_classes(self) -> set[str]:
        """Classes with an ability to call or strengthen a pet of their own."""
        return {a.class_name for a in self.abilities if a.category == 'pet' and a.class_name}

    def suggest_class(self, names) -> str:
        """Class that explains the names, when two of them exist in no other."""
        votes = defaultdict(int)
        for name, entries in {found[0].name: found for n in names if (found := self.find(n))}.items():
            classes = {a.class_name for a in entries if a.class_name and a.status != 'removed'}
            if len(classes) == 1 and name not in self.SHARED:
                votes[classes.pop()] += 1
        ranked = sorted(votes.items(), key=lambda kv: -kv[1])
        if ranked and ranked[0][1] >= 2 and (len(ranked) == 1 or ranked[1][1] * 3 <= ranked[0][1]):
            return ranked[0][0]
        return ''

    def with_messages(self) -> list[Ability]:
        return [a for a in self.abilities if a.start or a.end]
