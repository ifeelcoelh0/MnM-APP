"""Contextual interpretation of combat text, and durable statistics.

No inferred numerical damage: Event keeps raw OCR, normalized reading and
provenance so a session can be audited without losing its original evidence.
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
import json
import re
import sqlite3
import time
from dataclasses import replace
from safe_store import read_json, write_json
from windows import counts_here
from combat_context import AbilityBook, repair_damage_grammar, repair_action_verb, unique_name_match

TIME_PREFIX = re.compile(r'^\s*(?:\[\d{1,2}:\d{2}(?::\d{2})?\]\s*|\d{1,2}:\d{2}:\d{2}\s*)')
NUMBER = r'(?P<amount>[0-9,]+)'
_PLAIN_AMOUNT = re.compile(r'[0-9]+')
_GROUPED_AMOUNT = re.compile(r'[1-9][0-9]{0,2}(?:,[0-9]{3})+')
ANY_AMOUNT = re.compile(r'\bfor\s*[0-9][0-9,]*', re.I)
MAX_AMOUNT = 10_000_000  # far above any observed hit; protects totals and SQLite


def parse_amount(text: str) -> tuple[int | None, str]:
    """Single gate for combat numbers: (value, '') or (None, reason).

    Never repairs digits. '1,234' is a number; '3,5', ',' and '1,2,3' are not.
    """
    token = (text or '').strip()
    if not any(c in '0123456789' for c in token):
        return None, 'no digits'
    if ',' in token:
        if not _GROUPED_AMOUNT.fullmatch(token):
            return None, 'invalid separator'
    elif not _PLAIN_AMOUNT.fullmatch(token):
        return None, 'invalid format'
    elif len(token) > 1 and token[0] == '0':
        return None, 'leading zero'
    digits = token.replace(',', '')
    if len(digits) > len(str(MAX_AMOUNT)) or int(digits) > MAX_AMOUNT:
        return None, 'above the limit'
    return int(digits), ''


# Matching a complete amount and a full suffix is important: spells are not damage unless they hit.
# OCR may append 1-3 stray glyphs after a final punctuation mark and
# sometimes confuses 'points' with 'paints'. The grammar still requires a full
# amount, complete damage keyword, and known combat actor.
# Combat suffixes can contain optional punctuation and gameplay metadata.
# The numerical amount captured by TAIL_DAMAGE is never modified by OCR repair.
TERMINATOR = (r'(?:[.!?,;:]\s*[|~=+\w-]{0,3})?'
              r'(?:\s*\((?:\d+\s+absorbed|Block\s+\d+|Critical)\)'
              r'\s*[.!?,;:]?)*\s*')
TAIL_DAMAGE = re.compile(r'^(.+?) for ' + NUMBER +
                         r' p(?:oints?|aints?) of (?:(?P<school>[A-Za-z ]+?) )?[Dd]amage' +
                         TERMINATOR + r'$', re.I)
TAIL_SHORT = re.compile(r'^(.+?) for ' + NUMBER + r'\s*(?:dmg|damage)' + TERMINATOR + r'$', re.I)
TAIL_HEAL = re.compile(r'^(.+?) for ' + NUMBER + r'\s*(?:Health|HP|points? of health)' + TERMINATOR + r'$', re.I)
# Greedy: in 'Your Heal heals Grolm' the last one is the verb.
HEAL_HEAD = re.compile(r'^(?P<actor>.+)\s+heals?\s+(?P<target>.+)$', re.I)
ACTION = r'hits?|bleeds?|slash(?:es)?|stabs?|pierces?|throws?|shoots?|bites?|strikes?|kicks?|punches?|smashes?|burns?|claws?|bashes?|crushes?|rends?|mauls?|whacks?|smacks?|slashes?|slices?|gouges?|blasts?|attacks?|drains?'
# 'slashes a wolf with their offhand': the weapon is not part of the name.
WEAPON = re.compile(r'\s+with (?:their|your|his|her|its) [a-z]+$', re.I)
ACTION_RE = re.compile(r'^(?P<actor>.+)\s+(?P<verb>' + ACTION + r')\s+(?P<target>.+)$', re.I)
VERB_NORMALIZE = {'slashes': 'Slash', 'slash': 'Slash', 'pierces': 'Pierce', 'pierce': 'Pierce',
                  'hits': 'Hit', 'hit': 'Hit', 'bites': 'Bite', 'bite': 'Bite',
                  'throws': 'Throw', 'throw': 'Throw', 'stabs': 'Stab', 'stab': 'Stab', 'strikes': 'Strike', 'strike': 'Strike'}


@dataclass(frozen=True)
class Event:
    timestamp: float
    source: str
    kind: str  # damage, healing, incoming
    amount: int
    ability: str
    target: str
    school: str = ''
    raw: str = ''
    inferred_target: bool = False
    source_raw: str = ""  # observed actor token; never overwritten by aliases
    target_raw: str = ""  # observed target/pronoun; may remain unresolved
    # confirmed, corrected, uncertain_ability, suspect_amount (atypical value),
    # uncertain_amount (a second OCR reading showed another number)
    confidence: str = 'confirmed'
    normalized: str = ''  # interpreted OCR text; raw remains immutable
    corrections: str = ''  # concise repair provenance
    # Credited player (and pet), fixed when the event is stored. Later party
    # changes never move it; only an explicit correction does.
    owner: str = ''
    pet: str = ''
    attribution: str = ''  # live, migrated, corrected, recovered
    window: str = ''  # in-game window it was read from; '' is a single one


@dataclass(frozen=True)
class Moment:
    """Combat text without an amount (see moments.py). Never enters the totals."""
    timestamp: float
    kind: str
    actor: str = ''
    ability: str = ''
    target: str = ''
    raw: str = ''
    certainty: str = 'documented'
    window: str = ''
    # Other abilities that show the same message. Not stored.
    alternatives: tuple[str, ...] = ()


PLACEHOLDER, OLD_PLACEHOLDER = 'You', 'Tu'  # until the user writes a name; the old one stays in saved sessions
OLD_UNKNOWN = 'Desconhecido'


class PartyConfig:
    def __init__(self, player_name: str = PLACEHOLDER, players: list[str] | None = None,
                 pets: dict[str, str] | None = None, aliases: dict[str, str] | None = None,
                 classes: dict[str, str] | None = None):
        self.classes = classes if classes is not None else {}  # character -> class
        self.player_name = player_name.strip() or PLACEHOLDER
        self.players = players if players is not None else []
        self.pets = pets if pets is not None else {}
        self.aliases = aliases if aliases is not None else {}  # a misread name -> the right one

    @property
    def members(self):
        return list(dict.fromkeys([self.player_name] + [x for x in self.players if x.strip()]))

    def resolve(self, name: str) -> str | None:
        token = (name or '').strip().strip('.,!')
        if token.casefold() in ('you', 'your', 'yourself', 'tu'):
            return self.player_name
        # Exact configured names always win over aliases.
        entities = self.members + list(self.pets)
        by_name = {n.casefold(): n for n in entities}
        exact = by_name.get(token.casefold())
        if exact:
            return exact
        alias_map = {k.casefold(): v for k, v in self.aliases.items()}
        mapped = alias_map.get(token.casefold())
        return by_name.get(mapped.casefold()) if mapped else None

    def resolve_ocr(self, name: str) -> str | None:
        """Also a misread name, when it can only be one of the party and its pets."""
        return self.resolve(name) or unique_name_match(name, self.members + list(self.pets))

    def lost_apostrophe(self, token: str) -> str | None:
        """'Grolms' for 'Grolm's': a configured name with an 's' too many."""
        if token[-1:].casefold() != 's' or self.resolve(token):
            return None  # somebody can really be called Grolms
        by_name = {n.casefold(): n for n in self.members + list(self.pets)}
        return by_name.get(token[:-1].casefold())

    def owner(self, actor: str) -> str | None:
        canonical = self.resolve_ocr(actor)
        if canonical is None:
            return None
        if canonical in self.pets:
            return self.resolve_ocr(self.pets[canonical])
        return canonical if canonical in self.members else None

    def class_of(self, name: str) -> str:
        return self.classes.get(name, '')

    def to_dict(self):
        return dict(player_name=self.player_name, players=self.players, pets=self.pets, aliases=self.aliases,
                    **({'classes': self.classes} if self.classes else {}))

    @classmethod
    def neutral(cls):
        """First run or nothing recoverable: nobody else's names, ever."""
        return cls()

    @classmethod
    def from_dict(cls, data):
        """Strict: a wrong structure raises ValueError instead of guessing."""
        if not isinstance(data, dict):
            raise ValueError('invalid structure')
        name = data.get('player_name', PLACEHOLDER)
        players = data.get('players', [])
        maps = [data.get('pets', {}), data.get('aliases', {}), data.get('classes', {})]
        if (not isinstance(name, str) or not isinstance(players, list) or
                not all(isinstance(p, str) for p in players) or
                not all(isinstance(m, dict) and all(isinstance(v, str) for v in m.values()) for m in maps)):
            raise ValueError('invalid structure')
        return cls(name, players, *maps)

    @classmethod
    def load(cls, path: Path, notices: list[str] | None = None):
        return read_json(path, cls.from_dict, notices) or cls.neutral()

    def save(self, path: Path):
        write_json(path, self.to_dict())


def _identity_and_ability(subject: str, config: PartyConfig):
    subject = subject.strip()
    if subject.casefold().startswith('your '):
        return config.player_name, subject[5:].strip(), 'You'
    if subject.casefold() == 'you':
        return config.player_name, '', 'You'
    m = re.match(r"^(.+?)[’']s\s+(.+)$", subject)
    if m:
        actor = config.resolve_ocr(m.group(1))
        if actor:
            return actor, m.group(2).strip(), m.group(1)
    first, _, ability = subject.partition(' ')
    if ability and (actor := config.lost_apostrophe(first)):
        return actor, ability.strip(), first
    actor = config.resolve_ocr(subject)
    return (actor, '', subject) if actor else (None, '', '')


def _action_head(head: str, config: PartyConfig):
    """Resolve the source against party context, then validate the action.

    Unknown monster/stranger names never become credited outgoing damage. A
    1-character OCR typo in a *configured* actor can be corrected safely.
    """
    head = head.strip()
    actor_raw = ''
    actor = None
    spell = False
    remainder = ''
    if head.casefold().startswith('your '):
        actor, actor_raw, spell, remainder = config.player_name, 'You', True, head[5:]
    elif head.casefold().startswith('you '):
        actor, actor_raw, remainder = config.player_name, 'You', head[4:]
    else:
        m = next((m for name in sorted([*config.members, *config.pets], key=len, reverse=True) if ' ' in name
                  if (m := re.match(rf"({re.escape(name)})(?:(['’]s)\s+|\s+)(.+)$", head, re.I))), None)
        if m:  # names with spaces need the configured spelling; one-word names follow
            actor_raw, spell, remainder = m.group(1), bool(m.group(2)), m.group(3)
        elif m := re.match(r"^([A-Za-z][A-Za-z'-]*)['’]s\s+(.+)$", head):
            actor_raw, remainder, spell = m.group(1), m.group(2), True
        else:
            m = re.match(r"^([A-Za-z][A-Za-z'-]*)\s+(.+)$", head)
            if not m:
                return None
            actor_raw, remainder = m.group(1), m.group(2)
            # 'Grolms Holy Strike hits a cat': an ability between name and verb.
            if re.match(r'(?!(?:hits?|bleeds|burns)\s)\S.*?\s(?:hits?|bleeds|burns)\s', remainder, re.I):
                actor = config.lost_apostrophe(actor_raw)
                spell = actor is not None
        actor = actor or config.resolve_ocr(actor_raw)
    if not actor:
        return None
    if spell:
        tokens = remainder.split(' ')
        # Spell names often *contain* action verbs (Shadow Strike, Shield Bash,
        # Slash etc.). Prefer the explicit hit clause over a word in the name.
        # Damage over time bleeds or burns the target instead.
        for verbs in (('hits', 'hit'), ('bleeds', 'burns')):
            i = next((i for i in range(1, len(tokens) - 1) if tokens[i].casefold() in verbs), None)
            if i:
                return actor, ' '.join(tokens[:i]).strip(), ' '.join(tokens[i+1:]).strip(), actor_raw
        return None
    tokens = remainder.split(' ', 1)
    if len(tokens) < 2:
        return None
    verb = repair_action_verb(tokens[0])
    if verb is None:
        return None
    return actor, VERB_NORMALIZE.get(verb, verb.capitalize()), tokens[1].strip(), actor_raw


def _victim_in_head(head: str, config: PartyConfig):
    """Detect enemy melee or named spell incoming without requiring an enemy roster.

    Parse the target after the attack verb first; when the origin contains a
    possessive, keep the spell name. Unlike outgoing damage, monsters need no
    preconfigured name. Never count hits against non-party targets.
    """
    match = ACTION_RE.fullmatch(head)
    if not match:
        # A monster may have the same OCR confusion as a party member. Only
        # retry when the *entire* actor/verb/victim head follows that grammar.
        typo = re.fullmatch(r'(.+?)\s+plerces?\s+(.+)',head,re.I)
        if typo:
            match = ACTION_RE.fullmatch(f'{typo.group(1)} pierces {typo.group(2)}')
        if not match:
            return None
    target = config.resolve_ocr(match['target'])
    if not target or target not in config.members and target not in config.pets:
        return None
    origin = match['actor'].strip()
    possessive = re.fullmatch(r"(?P<monster>.+?)[’']s\s+(?P<ability>.+)", origin, flags=re.I)
    if possessive:
        return possessive['monster'].strip(), possessive['ability'].strip(), target, match['target']
    verb = match['verb'].lower()
    return origin, VERB_NORMALIZE.get(verb, verb.capitalize()), target, match['target']


# Restricted, context-sensitive OCR repairs. Known physical verbs can be repaired
# only when the entire combat grammar also matches (no fuzzy correction of numbers).
ABILITY_RANK_REPAIRS = (
    (re.compile(r"(?i)\b(Infused Slash)\s+1[Vv]$"), r"\1 IV"),
    (re.compile(r"(?i)\b(Reckoning|Discharge)\s+II]$"), r"\1 II"),
    (re.compile(r"(?i)\b(Leading Shot)\s+\[V$"), r"\1 IV"),
)

def normalize_ability(name: str) -> str:
    """Only normalize empirically observed, unambiguous rank glyph errors."""
    for pattern, replacement in ABILITY_RANK_REPAIRS:
        name = pattern.sub(replacement, name)
    return name

def normalize_combat_text(text: str) -> str:
    """Strip leading OCR border artifacts, without inventing event content.

    Generic grammar and context-dependent verb repair live in combat_context,
    not in one-off 'plerces' substitutions here.
    """
    text = re.sub(r'(?<=[a-z])\.(?=[a-z])', ' ', text)  # 'hits.a wolf': a speck of the background
    text = re.sub(r'\bfor(?=[0-9][0-9,]*\s+[A-Za-z])', 'for ', text)  # 'for71 points': only the space is missing
    text = re.sub(r'(?<=[A-Za-z])["“”‘`´](?=s\s)', "'", text)  # 'Grolm"s Rend'
    return re.sub(r"^[|«‘\s]+(?=(?:You\b|Your\b|[A-Za-z][\w'-]+\b))", "", text)


@dataclass
class ParseDecision:
    events: list[Event]
    reason: str
    normalized: str
    corrections: list[str]


def interpret_line(line: str, config: PartyConfig, timestamp: float | None = None,
                   abilities: AbilityBook | None = None) -> ParseDecision:
    """Single entrypoint for parser, GUI diagnostics and replay validation.

    A confirmed amount can be credited even when only its ability label is
    uncertain. OCR correction never modifies numeric tokens.
    """
    now = time.time() if timestamp is None else timestamp
    events: list[Event] = []
    all_fixes: list[str] = []
    status = 'noncombat'
    normalized_parts = []
    for part in re.split(r'\s*;\s*', line):
        s = TIME_PREFIX.sub('', part).strip()
        if not s:
            continue
        s = normalize_combat_text(re.sub(r'\s+', ' ', s).replace('’', "'"))
        s = re.sub(r"'{2,}(?=s\b)", "'", s, flags=re.I)
        s = re.sub(r'\s*[|—–]+\s*$', '', s).strip()
        s, grammar_fixes = repair_damage_grammar(s)
        all_fixes.extend(grammar_fixes)
        normalized_parts.append(s)
        heal = TAIL_HEAL.fullmatch(s)
        if heal:
            head = heal.group(1)
            amount, problem = parse_amount(heal['amount'])
            if amount is None:
                status = 'invalid_number'
                all_fixes.append(f'rejected amount: {problem}')
                continue
            m = HEAL_HEAD.fullmatch(head)
            if m:
                source, ability, actor_raw = _identity_and_ability(m['actor'], config)
                if source:
                    target_raw = m['target'].strip()
                    target = (config.resolve_ocr(target_raw) or target_raw)
                    inferred = target_raw.lower() in ('them', 'themselves')
                    if target_raw.lower() in ('you', 'yourself'):
                        target = config.player_name
                    ability = normalize_ability(ability or 'Heal')
                    correction = list(grammar_fixes)
                    if actor_raw.casefold() != source.casefold() and actor_raw.casefold() != 'you':
                        correction.append('identity of the author')
                    if abilities:
                        resolved, reason = abilities.normalize(source, ability)
                        if reason == 'corrected by the catalogue':
                            correction.append('ability from the catalogue')
                        ability = resolved
                        if reason == 'new ability':
                            abilities.observe(source, ability)
                    confidence = 'corrected' if correction else 'confirmed'
                    events.append(Event(now, source, 'healing', amount, ability, target,
                        raw=line.strip(), inferred_target=inferred, source_raw=actor_raw,
                        target_raw=target_raw, confidence=confidence, normalized=s,
                        corrections='; '.join(correction)))
                    status = 'accepted'
                else:
                    status = 'unconfigured_actor'
            else:
                status = 'syntax'
            continue
        damage = TAIL_DAMAGE.fullmatch(s) or TAIL_SHORT.fullmatch(s)
        if not damage:
            if re.search(r'\bfor\s+[\d,]+\b', s, re.I) and re.search(r'\bdam[a-z]+\b', s, re.I):
                status = 'syntax'
            elif re.search(r'\bfor\s+[^ ]+\s+(?:points|paints|pounts)', s, re.I):
                status = 'numeric_or_syntax'
            continue
        head = WEAPON.sub('', damage.group(1))
        amount, problem = parse_amount(damage['amount'])
        if amount is None:
            status = 'invalid_number'
            all_fixes.append(f'rejected amount: {problem}')
            continue
        school = (damage.groupdict().get('school') or '').strip()
        outgoing = _action_head(head, config)
        if outgoing:
            actor, ability, target, actor_raw = outgoing
            ability = normalize_ability(ability)
            correction = list(grammar_fixes)
            if actor_raw.casefold() not in (actor.casefold(), 'you'):
                correction.append('identity of the author')
            if abilities:
                resolved, reason = abilities.normalize(actor, ability)
                if reason == 'corrected by the catalogue':
                    correction.append('ability from the catalogue')
                ability = resolved
                if reason == 'new ability':
                    abilities.observe(actor, ability)
                if reason == 'uncertain rank or name':
                    correction.append('unconfirmed ability')
            confidence = ('uncertain_ability' if 'unconfirmed ability' in correction else
                          'corrected' if correction else 'confirmed')
            events.append(Event(now, actor, 'damage', amount, ability, target, school,
                 line.strip(), False, actor_raw, target, confidence, s, '; '.join(correction)))
            status = 'accepted'
            continue
        incoming = _victim_in_head(head, config)
        if incoming:
            monster, ability, victim, victim_raw = incoming
            correction = list(grammar_fixes)
            if victim_raw.casefold() not in (victim.casefold(), 'you'):
                correction.append('identity of the target')
            events.append(Event(now, monster, 'incoming', amount, normalize_ability(ability),
                 victim, school, line.strip(), False, monster, victim_raw,
                 'corrected' if correction else 'confirmed', s, '; '.join(correction)))
            status = 'accepted'
        else:
            # Numeric combat statement that is outside the current party is
            # not necessarily OCR failure; its author simply is not configured.
            if re.match(r"^([A-Za-z][A-Za-z'-]*)[\s’']", head):
                status = 'unconfigured_actor'
            else:
                status = 'unattributed'
    return ParseDecision(events, status, ' ; '.join(normalized_parts), all_fixes)


def parse_line(line: str, config: PartyConfig, timestamp: float | None = None,
               abilities: AbilityBook | None = None) -> list[Event]:
    return interpret_line(line, config, timestamp, abilities).events


class _EventLogView:
    """Count events without keeping the complete SQLite history in memory."""
    def __init__(self, stats):
        self._stats = stats

    def __len__(self):
        return self._stats.event_count

    def __bool__(self):
        return self._stats.event_count > 0

    def __iter__(self):
        return self._stats.iter_events()


SCHEMA_VERSION = 4
MAX_REJECTED = 20_000  # oldest go first; several hours of dense combat


class NewerDatabase(RuntimeError):
    """The database belongs to a later app version; do not touch it."""


class PartyStats:
    """O(1) ordinary reports; immutable observations remain in SQLite.

    A party change performs an explicit full rebuild ONCE, never on each UI
    refresh, and does not change who was credited for past events. A deque of the last `window_s` seconds is
    advanced as time passes. SQLite is the authority for the full history. Without a database the in-memory fallback is used in tests.
    """
    def __init__(self, config: PartyConfig, db_file: Path | None = None):
        self._config = config
        self._memory = []
        self._memory_info = {}
        self._memory_rejected = []
        self._memory_moments = []
        self.window_s = 60  # length of the recent DPS and healing
        self.db_file = db_file
        self.db = None
        self.invalid: list[str] = []
        self.events = _EventLogView(self)
        if db_file:
            db_file.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(str(db_file))
            try:
                self._prepare_schema()
                self.rebuild()
            except BaseException:
                self.close()  # Windows cannot rename a file that is still open
                raise
        else:
            self.rebuild()

    def _prepare_schema(self):
        version = self.db.execute('PRAGMA user_version').fetchone()[0]
        if version > SCHEMA_VERSION:
            raise NewerDatabase('The database was created by a newer version of the app.')
        self.db.execute("""CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY, timestamp REAL, source TEXT, kind TEXT,
            amount INTEGER, ability TEXT, target TEXT, school TEXT, raw TEXT,
            inferred_target INTEGER, source_raw TEXT DEFAULT '',
            target_raw TEXT DEFAULT '', confidence TEXT DEFAULT 'confirmed',
            normalized TEXT DEFAULT '', corrections TEXT DEFAULT '',
            owner TEXT, pet TEXT, attribution TEXT, window TEXT DEFAULT '')""")
        cols = {r[1] for r in self.db.execute('PRAGMA table_info(events)')}
        column_defaults = {'source_raw': "TEXT DEFAULT ''", 'target_raw': "TEXT DEFAULT ''",
                           'confidence': "TEXT DEFAULT 'confirmed'", 'normalized': "TEXT DEFAULT ''",
                           'corrections': "TEXT DEFAULT ''", 'owner': 'TEXT', 'pet': 'TEXT',
                           'attribution': 'TEXT', 'window': "TEXT DEFAULT ''"}
        if 'owner' not in cols and self.db.execute('SELECT 1 FROM events LIMIT 1').fetchone():
            # Kept beside the database: the state exactly as 0.8.3 left it.
            self.archive(self.db_file.with_name(self.db_file.stem + '.before-0.8.4.sqlite3'))
        elif 0 < version < SCHEMA_VERSION and self.db.execute('SELECT 1 FROM events LIMIT 1').fetchone():
            # Older versions refuse a migrated database: this copy lets them open it.
            self.archive(self.db_file.with_name(self.db_file.stem + '.before-0.9.sqlite3'))
        self.db.execute('BEGIN')
        for field, definition in column_defaults.items():
            if field not in cols:
                self.db.execute(f'ALTER TABLE events ADD COLUMN {field} {definition}')
        self.db.execute('CREATE TABLE IF NOT EXISTS session_info (key TEXT PRIMARY KEY, value TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS rejected_lines '
                        "(id INTEGER PRIMARY KEY, timestamp REAL, line TEXT, reason TEXT, window TEXT DEFAULT '')")
        if 'window' not in {r[1] for r in self.db.execute('PRAGMA table_info(rejected_lines)')}:
            self.db.execute("ALTER TABLE rejected_lines ADD COLUMN window TEXT DEFAULT ''")
        self.db.execute('CREATE TABLE IF NOT EXISTS moments (id INTEGER PRIMARY KEY, timestamp REAL, kind TEXT, '
                        'actor TEXT, ability TEXT, target TEXT, raw TEXT, certainty TEXT, window TEXT)')
        self.db.execute('CREATE INDEX IF NOT EXISTS idx_event_timestamp ON events(timestamp)')
        pending = [(event_id, *self._attributed(e)) for event_id, e in self._numbered('owner IS NULL')]
        self.db.executemany("UPDATE events SET owner=?, pet=?, attribution='migrated' WHERE id=?",
                            [(owner, pet or '', event_id) for event_id, owner, pet in pending])
        self.db.execute(f'PRAGMA user_version={SCHEMA_VERSION}')
        self.db.commit()

    @property
    def config(self):
        return self._config

    @config.setter
    def config(self, new):
        members, self._config = self._config.members, new
        if new.members != members:  # every event keeps its own owner; only the list of players can change
            self.rebuild()

    _COLUMNS = ('timestamp,source,kind,amount,ability,target,school,raw,inferred_target,source_raw,'
                'target_raw,confidence,normalized,corrections,owner,pet,attribution,window')

    def _numbered(self, where='1', args=()):
        """(row id, Event) in arrival order."""
        for r in self.db.execute(f'SELECT id,{self._COLUMNS} FROM events WHERE {where} ORDER BY id', args):
            yield r[0], Event(*r[1:9], bool(r[9]), r[10] or '', r[11] or '', r[12] or 'confirmed',
                              *(v or '' for v in r[13:]))

    def iter_events(self, since=None, until=None):
        if self.db:
            predicates, args = ['1'], []
            if since is not None:
                predicates.append('timestamp >= ?')
                args.append(since)
            if until is not None:
                predicates.append('timestamp <= ?')
                args.append(until)
            for _, e in self._numbered(' AND '.join(predicates), args):
                yield e
        else:
            for e in self._memory:
                if (since is None or e.timestamp >= since) and (until is None or e.timestamp <= until):
                    yield e

    @staticmethod
    def _empty_counts():
        return {'damage': 0, 'healing': 0, 'incoming': 0}

    @staticmethod
    def _legacy_identity(e):
        """Best-effort provenance recovery from v0.6 raw log lines.

        Legacy databases only stored normalized source/target. We can safely
        recover clear `Your` / `YOU` pronouns and possessive authors; anything
        ambiguous remains attributed to the legacy normalized identity.
        """
        s = (e.raw or '').strip().replace('’', "'")
        if e.kind == 'incoming':
            if re.search(r'\bYOU\b\s+for\s+[\d,]+', s, flags=re.I):
                return 'You'
            return e.target
        if re.match(r'^(?:Your|You)\s+', s, flags=re.I):
            return 'You'
        possessive = re.match(r"^(.+?)'s\s+.+?\s+(?:hits?|heals?|" + ACTION + r")\s+", s, flags=re.I)
        if possessive:
            return possessive.group(1)
        normal = re.match(r'^(.+?)\s+(?:' + ACTION + r')\s+', s, flags=re.I)
        return normal.group(1) if normal else e.source

    def attribute_event(self, e):
        """Authoritative attribution for rankings, CSV and third-party reports."""
        if e.owner:
            return self._member_spelling(e.owner), e.pet or None
        return self._attributed(e)

    def _member_spelling(self, owner):
        if owner == OLD_UNKNOWN:
            return 'Unknown'
        return next((m for m in self.config.members if m.casefold() == owner.casefold()), owner)

    def _attributed(self, e):
        """Who is credited under the current party. Exact names only.

        OCR name repair already happened once, against the party of that moment,
        and its result is `source`/`target`. Repeating it against another party
        would hand one player's damage to a similarly named one. Someone no
        longer configured keeps the credit under their own name.
        """
        incoming = e.kind == 'incoming'
        raw = (e.target_raw if incoming else e.source_raw) or self._legacy_identity(e)
        then = e.target if incoming else e.source
        name = self.config.resolve(raw) or self.config.resolve(then) or then or 'Unknown'
        if name in self.config.pets:
            owner = self.config.pets[name]
            return self.config.resolve(owner) or owner, None if incoming else name
        return name, None

    def pending_corrections(self) -> list[tuple[int, str, str, str]]:
        """(row id, credited now, new owner, new pet) if today's party had always applied.

        Events of people who are not in the party stay exactly as they are.
        """
        changes = []
        numbered = self._numbered() if self.db else enumerate(self._memory)
        for event_id, e in numbered:
            owner, pet = self._attributed(e)
            if owner in self.config.members and (owner, pet or '') != (e.owner, e.pet):
                changes.append((event_id, e.owner, owner, pet or ''))
        return changes

    def correct_history(self, changes):
        """Explicitly rewrite past credit. Never called by a party change."""
        if self.db:
            with self.db:
                self.db.executemany("UPDATE events SET owner=?, pet=?, attribution='corrected' WHERE id=?",
                                    [(owner, pet, event_id) for event_id, _, owner, pet in changes])
        else:
            for i, _, owner, pet in changes:
                self._memory[i] = replace(self._memory[i], owner=owner, pet=pet, attribution='corrected')
        self.rebuild()

    def rename_owner(self, old: str, new: str):
        """The same character under a new name: totals follow it, unchanged."""
        if self.db:
            with self.db:
                self.db.execute('UPDATE events SET owner=? WHERE owner=?', (new, old))
        else:
            self._memory = [replace(e, owner=new) if e.owner == old else e for e in self._memory]
        self.rebuild()

    def rename_member(self, old: str, new: str):
        """A player or a pet written wrongly in Group: every result follows the name."""
        same = old.casefold()
        if self.db:
            with self.db:
                for column in ('owner', 'pet', 'source'):
                    self.db.execute(f'UPDATE events SET {column}=? WHERE {column}=? COLLATE NOCASE', (new, old))
        else:
            self._memory = [replace(e, owner=new if e.owner.casefold() == same else e.owner,
                                    source=new if e.source.casefold() == same else e.source,
                                    pet=new if e.pet.casefold() == same else e.pet) for e in self._memory]
        self.rebuild()

    def _fold(self, e):
        owner, pet = self.attribute_event(e)
        self._totals[owner][e.kind] += e.amount
        if pet is not None:
            self._pets[pet][e.kind] += e.amount
            self._pets_by_owner[owner][pet][e.kind] += e.amount
        if e.kind in ('damage', 'healing'):
            self._abilities[owner][e.ability][e.kind] += e.amount

    def _fold_recent_event(self, e):
        owner, _ = self.attribute_event(e)
        self._recent[owner][e.kind] += e.amount
        self._window.append((e.timestamp, owner, e.kind, e.amount))

    def _per_player(self):
        return defaultdict(self._empty_counts, {p: self._empty_counts() for p in self.config.members})

    def rebuild(self):
        """Explicit O(N) operation only at load or party/alias correction."""
        self._totals = self._per_player()
        self._recent = self._per_player()
        self._pets = defaultdict(self._empty_counts)
        self._pets_by_owner = defaultdict(lambda: defaultdict(self._empty_counts))
        self._abilities = defaultdict(lambda: defaultdict(self._empty_counts))
        self._window = deque()
        self._window_at = self._window_len = None
        self.event_count = 0
        self.first_timestamp = None
        self.last_timestamp = None
        for e in self.iter_events():
            self._count(e)

    def _count(self, e):
        self.event_count += 1
        self.first_timestamp = e.timestamp if self.first_timestamp is None else min(self.first_timestamp, e.timestamp)
        self.last_timestamp = e.timestamp if self.last_timestamp is None else max(self.last_timestamp, e.timestamp)
        self._fold(e)

    def _refresh_window(self, now, window):
        if self._window_at is None or now < self._window_at or window != self._window_len:
            self._recent = self._per_player()
            self._window.clear()
            # Uses an indexed timestamp range on disk, not all historical events. By time, because
            # they leave in this order and recovered events were stored after later ones.
            for e in sorted(self.iter_events(since=now-window, until=now), key=lambda e: e.timestamp):
                self._fold_recent_event(e)
        else:
            # Events may have arrived after the last report. They are appended
            # during add_many(); only stale entries require eviction.
            cutoff = now - window
            while self._window and self._window[0][0] < cutoff:
                _, owner, kind, amount = self._window.popleft()
                self._recent[owner][kind] -= amount
        self._window_at, self._window_len = now, window

    def _insert(self, events):
        self.db.executemany(f"INSERT INTO events ({self._COLUMNS}) VALUES ({','.join('?' * 18)})",
            [(e.timestamp, e.source, e.kind, e.amount, e.ability, e.target, e.school, e.raw,
              int(e.inferred_target), e.source_raw, e.target_raw, e.confidence, e.normalized,
              e.corrections, e.owner, e.pet, e.attribution, e.window) for e in events])

    def add(self, e: Event):
        self.add_many([e])

    def add_many(self, events: list[Event]):
        if not events:
            return
        credited = []
        for e in events:
            if not e.owner:
                owner, pet = self._attributed(e)
                e = replace(e, owner=owner, pet=pet or '', attribution='live')
            credited.append(e)
        events = credited
        if self.db:
            # All or nothing: a failed batch must not leave rows waiting for a
            # later commit that the in-memory totals would know nothing about.
            with self.db:
                self._insert(events)
        else:
            self._memory.extend(events)
        for e in events:
            self._count(e)
            if self._window_at is not None:
                if e.timestamp < self._window_at - self._window_len or e.timestamp > self._window_at + 120:
                    # e.g. replaying an old MP4 after a live session
                    self._window_at = None
                else:
                    self._fold_recent_event(e)

    def flag_amount(self, raw: str, other_reading: str) -> bool:
        """Mark the latest event from `raw` as disputed. Its value is kept."""
        note = f'another reading: {other_reading}'
        if self.db:
            row = self.db.execute('SELECT id, corrections FROM events WHERE raw=? ORDER BY id DESC LIMIT 1',
                                  (raw,)).fetchone()
            if row is None:
                return False
            with self.db:
                self.db.execute("UPDATE events SET confidence='uncertain_amount', corrections=? WHERE id=?",
                                ('; '.join(x for x in (row[1], note) if x), row[0]))
            return True
        for i in range(len(self._memory) - 1, -1, -1):
            e = self._memory[i]
            if e.raw == raw:
                self._memory[i] = replace(e, confidence='uncertain_amount',
                    corrections='; '.join(x for x in (e.corrections, note) if x))
                return True
        return False

    def correct_amount(self, raw: str, amount: int, better: str) -> Event | None:
        """Later readings outvoted the amount that was counted: change that one
        result, on disk and in the totals. Returns it as it was before."""
        if self.db:
            found = self.db.execute('SELECT id FROM events WHERE raw=? ORDER BY id DESC LIMIT 1', (raw,)).fetchone()
            place, e = list(self._numbered('id=?', found))[0] if found else (None, None)
        else:
            place = next((i for i in range(len(self._memory) - 1, -1, -1) if self._memory[i].raw == raw), None)
            e = None if place is None else self._memory[place]
        if e is None or e.amount == amount:
            return None
        note = '; '.join(x for x in (e.corrections, f'amount corrected by rereading: {e.amount} to {amount}') if x)
        if self.db:
            with self.db:
                self.db.execute("UPDATE events SET amount=?, raw=?, confidence='corrected', corrections=? WHERE id=?",
                                (amount, better, note, place))
        else:
            self._memory[place] = replace(e, amount=amount, raw=better, confidence='corrected', corrections=note)
        self._fold(replace(e, amount=amount - e.amount))
        self._window_at = None  # the recent seconds are read again on the next report
        return e

    def set_info(self, key: str, value):
        """Session facts that travel with the database into the archive."""
        if not self.db:
            self._memory_info[key] = value
            return
        with self.db:
            self.db.execute('DELETE FROM session_info WHERE key=?', (key,))
            if value is not None:
                self.db.execute('INSERT INTO session_info VALUES (?,?)', (key, json.dumps(value, ensure_ascii=False)))

    def get_info(self, key: str):
        if not self.db:
            return self._memory_info.get(key)
        row = self.db.execute('SELECT value FROM session_info WHERE key=?', (key,)).fetchone()
        try:
            return json.loads(row[0]) if row else None
        except (ValueError, TypeError):
            return None

    def counts(self, e: Event) -> bool:
        """False for a hit that the other in-game window is counting."""
        return counts_here(e.window, self._attributed(e)[0], e.kind, self.config.player_name)

    def add_moments(self, moments: list[Moment]):
        rows = [(m.timestamp, m.kind, m.actor, m.ability, m.target, m.raw, m.certainty, m.window) for m in moments]
        if not self.db:
            self._memory_moments.extend(Moment(*row) for row in rows)
            return
        with self.db:
            self.db.executemany('INSERT INTO moments (timestamp,kind,actor,ability,target,raw,certainty,window) '
                                'VALUES (?,?,?,?,?,?,?,?)', rows)

    def moments(self) -> list[Moment]:
        if not self.db:
            return list(self._memory_moments)
        return [Moment(*row) for row in self.db.execute(
            'SELECT timestamp,kind,actor,ability,target,raw,certainty,window FROM moments ORDER BY id')]

    def add_rejected(self, rows: list[tuple[float, str, str, str]]):
        """Keep (timestamp, line, reason, window) of combat text that was not counted."""
        rows = [(*row, '')[:4] for row in rows]
        if not self.db:
            self._memory_rejected.extend(rows)
            return
        with self.db:
            self.db.executemany('INSERT INTO rejected_lines (timestamp,line,reason,window) VALUES (?,?,?,?)', rows)
            self.db.execute('DELETE FROM rejected_lines WHERE id <= '
                            '(SELECT MAX(id) FROM rejected_lines) - ?', (MAX_REJECTED,))

    def rejected(self) -> list[tuple[int, float, str, str, str]]:
        if not self.db:
            return [(i, *row) for i, row in enumerate(self._memory_rejected)]
        return self.db.execute('SELECT id,timestamp,line,reason,window FROM rejected_lines ORDER BY id').fetchall()

    def recoverable(self, names) -> list[tuple[int, list[Event]]]:
        """Rejected lines that today's party explains and that involve `names`."""
        wanted = {n.casefold() for n in names}

        def involved(text, timestamp=0.0):
            return [e for e in interpret_line(text, self.config, timestamp).events
                    if (e.target if e.kind == 'incoming' else e.source).casefold() in wanted]

        # Most lines differ only in the amount, so who is in them is found out once for each sentence.
        sentences, found = {}, []
        for row_id, timestamp, line, _, window in self.rejected():
            sentence = ANY_AMOUNT.sub('for 7', line)
            if sentence not in sentences:
                sentences[sentence] = bool(involved(sentence))
            if not sentences[sentence]:
                continue
            events = [replace(e, window=window) for e in involved(line, timestamp)]
            events = [e for e in events if self.counts(e)]
            if events:
                found.append((row_id, events))
        return found

    def recover(self, found):
        """Count them with their original time; each line can be recovered once."""
        ids = [(row_id,) for row_id, _ in found]
        events = []
        for _, group in found:
            for e in group:
                owner, pet = self._attributed(e)
                events.append(replace(e, owner=owner, pet=pet or '', attribution='recovered'))
        if self.db:
            with self.db:
                self._insert(events)
                self.db.executemany('DELETE FROM rejected_lines WHERE id=?', ids)
        else:
            self._memory.extend(events)
            gone = {row_id for (row_id,) in ids}
            self._memory_rejected = [r for i, r in enumerate(self._memory_rejected) if i not in gone]
        for e in events:
            self._count(e)
        self._window_at = None  # they are older than events already counted

    def unknown(self, s: str):
        if len(self.invalid) < 300 and s not in self.invalid:
            self.invalid.append(s)

    def archive(self, path: Path):
        """Non-destructive backup. Does not delete or switch the active session."""
        if not self.db:
            raise RuntimeError('Archiving requires a SQLite database')
        path.parent.mkdir(parents=True, exist_ok=True)
        target = sqlite3.connect(str(path))
        try:
            self.db.backup(target)
        finally:
            target.close()
        return path

    def reset(self):
        if self.db:
            with self.db:  # one step: never an empty session with old metrics
                for table in ('events', 'session_info', 'rejected_lines', 'moments'):
                    self.db.execute(f'DELETE FROM {table}')
        else:
            self._memory.clear()
            self._memory_info.clear()
            self._memory_rejected.clear()
            self._memory_moments.clear()
        self.invalid.clear()
        self.rebuild()

    def close(self):
        if self.db:
            self.db.close()
            self.db = None

    def report(self, now: float | None = None, window: float | None = None) -> dict:
        window = window or self.window_s
        now = now if now is not None else time.time()
        self._refresh_window(now, window)
        elapsed = max(1.0, now - (self.first_timestamp if self.first_timestamp is not None else now))
        return {'totals': {p: dict(v) for p, v in self._totals.items()},
                'recent': {p: dict(v) for p, v in self._recent.items()},
                'pets': {p: dict(v) for p, v in self._pets.items()},
                'pets_by_owner': {o: {p: dict(v) for p, v in pets.items()}
                                  for o, pets in self._pets_by_owner.items()},
                'abilities': {p: {a: dict(c) for a, c in spells.items()}
                              for p, spells in self._abilities.items()},
                'duration': elapsed, 'events': self.event_count, 'now': now, 'window': window}


def ranking(report: dict, members: list[str], mode: str) -> list[tuple[str, float, bool]]:
    """(name, value, still in the party), best first. People who left stay
    visible while they have a value in the chosen metric."""
    rows = [(p, score(report, p, mode), True) for p in members]
    rows += [(p, value, False) for p in report['totals'] if p not in members
             if (value := score(report, p, mode)) > 0]
    return sorted(rows, key=lambda row: row[1], reverse=True)


def score(report: dict, player: str, mode: str = 'DPS 60s') -> float:
    if mode.endswith('60s') and player not in report['recent']:
        return 0.0
    if mode == 'DPS 60s':
        return report['recent'][player]['damage'] / report.get('window', 60)
    if mode == 'HPS 60s':
        return report['recent'][player]['healing'] / report.get('window', 60)
    if mode == 'Session DPS':
        return report['totals'][player]['damage'] / report['duration']
    if mode == 'Session HPS':
        return report['totals'][player]['healing'] / report['duration']
    if mode == 'Total damage':
        return report['totals'][player]['damage']
    if mode == 'Total healing':
        return report['totals'][player]['healing']
    return report['totals'][player]['incoming']
