"""Reusable, conservative OCR context. No ML/network, no guessed damage values.

The scorer only edits *words* in a validated combat context, and a unique
configured actor/target may be resolved from a minor OCR typo. A real Roman
rank (II vs III) is never silently changed into a different valid rank.
"""
from __future__ import annotations
from collections import defaultdict, deque
from functools import lru_cache
from pathlib import Path
import re
import time
from safe_store import read_json, write_json


@lru_cache(maxsize=20_000)  # the same few words come in every line
def edit_distance(a: str, b: str, limit: int = 3) -> int:
    a, b = a.casefold(), b.casefold()
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous = list(range(len(b) + 1))
    for i, char in enumerate(a, 1):
        current = [i]
        for j, other in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j-1] + (char != other)))
        if min(current) > limit:
            return limit + 1
        previous = current
    return previous[-1]


def unique_name_match(token: str, candidates: list[str] | tuple[str, ...]) -> str | None:
    """Resolve *only* an unambiguous party name, never arbitrary world text."""
    token = token.strip().strip(".,!'\" ‘’")
    if len(token) < 4:
        return None
    exact = [n for n in candidates if n.casefold() == token.casefold()]
    if len(exact) == 1:
        return exact[0]
    allowance = 1 if len(token) <= 6 else 2
    distances = sorted((edit_distance(token, n, allowance), n) for n in candidates)
    if not distances or distances[0][0] > allowance:
        return None
    if len(distances) > 1 and distances[1][0] <= distances[0][0]:
        return None
    # Two edits on long names are acceptable only with a clear second-best gap.
    if distances[0][0] == 2 and len(distances) > 1 and distances[1][0] < 4:
        return None
    return distances[0][1]


# A complete number + context is required; neither digits nor commas are edited.
# Restrict corrections to known combat grammar positions, not global synonyms.
_DAMAGE_TAIL = re.compile(
    r'\bfor\s+(?P<amount>\d[\d,]*)\s+(?P<unit>[A-Za-z]{4,9})\s+'
    r'(?P<link>[A-Za-z0-9]{2,3})\s+'
    r'(?P<school>(?:[A-Za-z]+\s+){0,3}?)'
    r'(?P<damage>[Dd][A-Za-z]{4,8})(?=\s|[.,!;:(]|$)', re.I)


def repair_damage_grammar(s: str) -> tuple[str, list[str]]:
    """Repair grammatical glyphs *only* if the terminal combat pattern fits.

    Numeric amount remains byte-for-byte identical. This deliberately refuses
    heavily corrupted numbers, incomplete lines, and uncertain verbs.
    """
    fixes: list[str] = []
    def replace(m):
        unit, link = m['unit'], m['link']
        keyword = m['damage'].casefold().replace('rn', 'm')  # 'Darnage': the two look the same
        if (edit_distance(unit, 'points', 2) > 2 or
            edit_distance(link, 'of', 1) > 1 or
            edit_distance(keyword, 'damage', 1) > 1):
            return m.group(0)
        points = unit if unit.casefold() == 'point' else 'points'  # 'for 1 point of damage'
        parts = [m['amount'], points, 'of', m['school'] or '', 'damage']
        fixed = 'for ' + ' '.join(x for x in parts if x).replace('  ', ' ')
        if fixed.casefold() != m.group(0).casefold():
            fixes.append('damage grammar')
        return fixed
    return _DAMAGE_TAIL.sub(replace, s), fixes


VERBS = ('hits', 'hit', 'bleeds', 'bleed', 'slashes', 'slash', 'stabs', 'stab', 'pierces', 'pierce',
         'throws', 'throw', 'shoots', 'shoot', 'bites', 'bite', 'strikes', 'strike',
         'kicks', 'kick', 'punches', 'punch', 'smashes', 'smash', 'burns', 'burn',
         'claws', 'claw', 'bashes', 'bash', 'crushes', 'crush', 'rends', 'rend',
         'mauls', 'maul', 'whacks', 'whack', 'smacks', 'smack', 'slices', 'slice',
         'gouges', 'gouge', 'blasts', 'blast', 'attacks', 'attack', 'drains', 'drain')


def repair_action_verb(word: str) -> str | None:
    token = word.casefold()
    if token in VERBS:
        return token
    # 'plerces' => 'pierces', 'pterces' => 'pierces' but not arbitrary prose.
    options = sorted((edit_distance(token, v, 2), v) for v in VERBS)
    if not options or options[0][0] > 2:
        return None
    best_dist = options[0][0]
    closest = [v for d, v in options if d == best_dist]
    # Distinct verb families cannot be confused (e.g. hit vs bite).
    stems = {v.rstrip('s') for v in closest}
    if len(stems) != 1:
        return None
    return closest[0]


VALID_RANK = re.compile(r'^(?:I|II|III|IV|V|VI|VII|VIII|IX|X)$', re.I)
_CLEAN_ABILITY = re.compile(r"^[A-Za-z][A-Za-z':,\- ]*?(?: (?:I|II|III|IV|V|VI|VII|VIII|IX|X))?$", re.I)
_RANK_LIKE = re.compile(r'[IVX1\[\]LTlDi!¥]{1,5}')
_SPOILED_RANK = re.compile(r'[A-Z1l\[\]|!]{1,4}')  # only after a name the catalogue knows
_STROKES = str.maketrans(dict.fromkeys('1lLTi![]|', 'I'))
LEARN_READINGS, LEARN_SESSIONS = 3, 2


def split_rank(ability: str) -> tuple[str, str]:
    """('Rend', 'IV'). The suffix may be a badly read rank."""
    base, _, last = ability.strip().rpartition(' ')
    if not base or not _RANK_LIKE.fullmatch(last):
        return ability.strip(), ''
    return base, last.upper()


class AbilityBook:
    """Known abilities per actor. A label resolver, never a condition for
    damage attribution: an unknown name still contributes a valid amount.

    With a catalogue, a listed name is recognised at once and corrected towards
    the player's class. A name that is not listed is learned only after
    LEARN_READINGS equal readings in LEARN_SESSIONS sessions.
    """
    def __init__(self, path: Path | None = None, notices: list[str] | None = None, catalog=None,
                 class_of=lambda actor: ''):
        self.path = Path(path) if path is not None else None
        self.catalog, self.class_of = catalog, class_of
        self.dirty = False
        self.known: dict[str, set[str]]
        self.pending: dict[str, dict[str, dict]]
        self.known, self.pending = (read_json(self.path, self._parse, notices) if self.path else None) or ({}, {})
        self.begin_session()
        if catalog:
            # Older versions learned a damaged rank such as 'Shield Bash MI'.
            for actor, names in self.known.items():
                spoiled = {n for n in names if (r := self._split(n)[1]) and not VALID_RANK.fullmatch(r)}
                names -= spoiled
                self.dirty |= bool(spoiled)

    def begin_session(self):
        self.session = f'{time.time():.3f}'

    @staticmethod
    def _parse(data):
        known = {actor: {n for n in names if isinstance(n, str)}
                 for actor, names in data.get('players', {}).items() if isinstance(names, list)}
        pending = {}
        for actor, names in data.get('pending', {}).items():
            pending[actor] = {name: {'readings': int(seen['readings']), 'sessions': [str(x) for x in seen['sessions']]}
                              for name, seen in names.items()}
        return known, pending

    def _split(self, ability: str) -> tuple[str, str]:
        base, rank = split_rank(ability)
        if rank or not self.catalog:
            return base, rank
        head, _, last = ability.strip().rpartition(' ')
        if head and _SPOILED_RANK.fullmatch(last) and self.catalog.find(head) and not self.catalog.find(ability):
            return head, last.upper()
        return base, rank

    def _repair_rank(self, base: str, suffix: str, candidates) -> str | None:
        """A complete name for a badly read rank, or None when it is ambiguous."""
        # Glyphs with a direct, unambiguous Roman reading must not be
        # redirected to a different known rank (1V is IV, never III).
        obvious = suffix.replace('1', 'I').replace('[', 'I').rstrip(']')
        if VALID_RANK.fullmatch(obvious) and obvious != suffix:
            return f'{base} {obvious}'
        # A badly OCR-ed rank (e.g. Dll) is only safe to replace when
        # exactly one learned rank exists for the exact spell family.
        family = [c for c in candidates if split_rank(c)[0].casefold() == base.casefold() and split_rank(c)[1]]
        strokes = suffix.translate(_STROKES)
        if strokes == 'III':  # 'LIL', 'IL]': no other rank has three strokes
            third = [c for c in family if split_rank(c)[1] == strokes]
            if third:
                return third[0]
        if len(family) == 1 and len(suffix) <= 4 and (
                not VALID_RANK.fullmatch(strokes) or split_rank(family[0])[1] == strokes):
            return family[0]  # but IIT has three strokes: it is not a known II
        return None

    def normalize(self, actor: str, ability: str) -> tuple[str, str]:
        ability = ability.strip()
        if not actor or not ability:
            return ability, 'no catalogue'
        candidates = self.known.get(actor, set())
        exact = [candidate for candidate in candidates if candidate.casefold() == ability.casefold()]
        if exact:
            return exact[0], 'exact'
        base, suffix = self._split(ability)
        valid_rank = bool(VALID_RANK.fullmatch(suffix))
        official = self.catalog.official(base, self.class_of(actor)) if self.catalog else None
        if suffix and not valid_rank:
            repaired = self._repair_rank(official or base, suffix, candidates)
            if repaired:
                return repaired, 'corrected by the catalogue'
        if official:
            name = f'{official} {suffix}'.strip()
            if suffix and not valid_rank:
                return name, 'uncertain rank or name'
            return name, 'new ability' if name.casefold() == ability.casefold() else 'corrected by the catalogue'
        matches = []
        for c in candidates:
            cb, cr = split_rank(c)
            if valid_rank and cr != suffix:
                continue  # never silently merge valid ranks II and III
            if suffix and not cr:
                continue
            # In corrupted ranks, only allow the same ability family.
            if suffix and cr and edit_distance(base, cb, 1) > 1:
                continue
            if not suffix and cr:
                continue
            threshold = 2 if len(ability) >= 14 else 1
            dist = edit_distance(ability, c, threshold + 1)
            if dist <= threshold and (not suffix or valid_rank or edit_distance(suffix, cr, 2) <= 2):
                matches.append((dist, c))
        matches.sort()
        if matches and (len(matches) == 1 or matches[1][0] > matches[0][0]):
            return matches[0][1], 'corrected by the catalogue'
        return ability, ('uncertain rank or name' if suffix and not valid_rank else 'new ability')

    def observe(self, actor: str, ability: str):
        # Do not learn OCR garbage as the next session's truth.
        rank = self._split(ability)[1]
        if rank and not VALID_RANK.fullmatch(rank):
            return
        if not _CLEAN_ABILITY.fullmatch(ability):
            return
        entries = self.known.setdefault(actor, set())
        if ability in entries:
            return
        self.dirty = True
        if self.catalog and not self.catalog.find(ability):
            seen = self.pending.setdefault(actor, {}).setdefault(ability, {'readings': 0, 'sessions': []})
            seen['readings'] += 1
            if self.session not in seen['sessions']:
                seen['sessions'].append(self.session)
            if seen['readings'] < LEARN_READINGS or len(seen['sessions']) < LEARN_SESSIONS:
                return
            del self.pending[actor][ability]
        entries.add(ability)

    def rename(self, old: str, new: str):
        """What was learned about a character stays with the corrected name."""
        if old in self.known:
            self.known.setdefault(new, set()).update(self.known.pop(old))
            self.dirty = True
        if old in self.pending:
            self.pending[new] = {**self.pending.pop(old), **self.pending.get(new, {})}
            self.dirty = True

    def save(self):
        if not self.path or not self.dirty:
            return
        write_json(self.path, {'version': 1, 'players': {
            name: sorted(abilities) for name, abilities in sorted(self.known.items())},
            'pending': {name: seen for name, seen in sorted(self.pending.items()) if seen}})
        self.dirty = False


class AmountMonitor:
    """Flags values far from the recent history of the same ability.

    A lost digit (135 read as 35) is a valid number, so it cannot be rejected
    from one line. It is only *marked*; the amount itself is never changed.
    """
    MIN_SAMPLES = 15

    def __init__(self):
        self._recent = defaultdict(lambda: deque(maxlen=50))

    def is_atypical(self, kind: str, source: str, ability: str, amount: int) -> bool:
        """Compare with earlier values, then learn this one."""
        if amount <= 0:
            return False  # fully absorbed hits are legitimate
        history = self._recent[(kind, source, ability)]
        atypical = False
        if len(history) >= self.MIN_SAMPLES:
            ordered = sorted(history)
            low = ordered[len(ordered) // 10]
            high = ordered[-1 - len(ordered) // 10]
            atypical = amount < low * 0.5 or amount > high * 3
        history.append(amount)
        return atypical
