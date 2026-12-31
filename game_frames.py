"""Reads two windows of the game itself, when the user shows where they are.

TARGET is the window with the selected enemy and MEMBERS the list of the
party. Both draw a red bar of health for each character, with the name on the
left and, for players, the class and level on the right ("CLR 12"). The bars
are found by their colour, so the windows can be anywhere, in rows or columns.
"""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re

from PIL import Image, ImageChops, ImageOps

from combat_context import edit_distance
from windows import MEMBERS, TARGET

SHORTEST = 60  # pixels of a full bar
LOWEST = 9  # rows
AGREE = 3  # equal readings before a name of the party is used
MOST_LOOKS = 30  # then this drawing of a name is given up
ENLARGED = 4, 3, 5  # readings of one text differ in this, so that a mistake is not repeated
# As the game writes them. Seen: SPB, INQ, PAL, DRU, SHM, WIZ, CLR. The others are the usual ones.
CODES = {'SPB': 'Spellblade', 'INQ': 'Inquisitor', 'PAL': 'Paladin', 'DRU': 'Druid', 'SHM': 'Shaman', 'WIZ': 'Wizard',
         'CLR': 'Cleric', 'ARC': 'Archer', 'BRD': 'Bard', 'BST': 'Beastmaster', 'ELE': 'Elementalist', 'ENC': 'Enchanter',
         'FTR': 'Fighter', 'FGT': 'Fighter', 'FIG': 'Fighter', 'MNK': 'Monk', 'NEC': 'Necromancer', 'RNG': 'Ranger',
         'ROG': 'Rogue', 'SHD': 'Shadow Knight', 'SHK': 'Shadow Knight'}
_PLAYER = re.compile(r"(?P<name>[A-Za-z][A-Za-z' ]*?)\W*\s(?P<code>[A-Za-z0-9$?]{3})\W+(?P<level>[\dA-Za-z]{1,2})\W*$")
_ARTICLE = re.compile(r'(?:an?|the)\s', re.I)


@dataclass(frozen=True)
class Bar:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self):
        return self.right - self.left + 1

    @property
    def height(self):
        return self.bottom - self.top + 1

    def beside(self, other) -> bool:
        """The same place on the screen, whatever the health."""
        return abs(self.left - other.left) <= 4 and abs(self.top - other.top) <= 4


@dataclass
class PartyList:
    names: dict[str, str] = field(default_factory=dict)  # player -> class or ''
    unread: int = 0  # frames that are there and could not be read yet
    pets: dict[str, list[str]] = field(default_factory=dict)  # owner -> rough readings of the name of the pet


def red_bars(image: Image.Image, shortest=SHORTEST, thin=False) -> list[Bar]:
    """Solid red bars, from the top and the left; `thin` ones too, like that of a pet."""
    r, g, b = image.convert('RGB').split()
    joined = _bars(_strong(r, g, b, 3, 71), shortest)
    if thin:
        return [b for b in joined if b.height >= LOWEST // 2]
    bars = [b for b in joined if b.height >= LOWEST]
    tallest = max((b.height for b in bars), default=0)
    return [b for b in bars if b.height >= 0.7 * tallest]  # the target of the target is smaller


def dark_bars(image: Image.Image) -> list[Bar]:
    """The health of party members in another zone: both bars are dark, without class or level. Walls have
    such a red too, so it only counts right above a dark blue bar of mana, as wide as that one."""
    r, g, b = image.convert('RGB').split()
    red, found = _strong(r, g, b, 1.35, 38), []
    for mana in _bars(_strong(b, r, g, 1.6, 38), SHORTEST):
        if mana.height < LOWEST // 2:
            continue
        top = max(0, mana.top - 3 * mana.height - 1)
        above = _bars(red.crop((mana.left, top, mana.right + 1, mana.top)), int(0.8 * mana.width))
        health = max(above, key=lambda a: a.height, default=None)
        if health and health.height >= max(LOWEST, mana.height):
            found.append(Bar(mana.left, top + health.top, mana.right, top + health.bottom))
    return found


def _strong(colour, other, another, times: float, least: int) -> Image.Image:
    """White where a colour is that many times stronger than the other two."""
    others = ImageChops.lighter(other, another).point([min(255, int(times * v)) for v in range(256)])
    return ImageChops.multiply(ImageChops.subtract(colour, others).point([0] + [255] * 255),
                               colour.point([0] * least + [255] * (256 - least)))


def _bars(mask: Image.Image, shortest: int) -> list[Bar]:
    data, width = mask.tobytes(), mask.width
    found: list[list[int]] = []
    run = re.compile(rb'\xff(?:\x00{0,3}\xff)*')

    def goes_on(left, right, top, bottom) -> bool:
        """Rows with letters are; the bar of mana between two bars of health is not."""
        return all(data.count(b'\xff', y * width + left, y * width + right + 1) >= 0.15 * (right - left) for y in range(top, bottom))

    for y in range(mask.height):
        for m in run.finditer(data, y * width, (y + 1) * width):
            left, right = m.start() - y * width, m.end() - 1 - y * width
            if right - left + 1 < shortest:
                continue
            bar = next((f for f in found if abs(f[0] - left) <= 8 and abs(f[2] - right) <= 8 and y - f[3] <= 22
                        and goes_on(left, right, f[3] + 1, y)), None)
            if bar:
                bar[0], bar[2], bar[3] = min(bar[0], left), max(bar[2], right), y
            else:
                found.append([left, y, right, y])
    joined: list[list[int]] = []
    for bar in found:  # letters and the shine can cut one bar in two
        near = next((j for j in joined if bar[1] - j[3] <= 6 and min(bar[2], j[2]) - max(bar[0], j[0]) > 0.7 *
                     min(bar[2] - bar[0], j[2] - j[0])), None)
        if near:
            near[0], near[2], near[3] = min(near[0], bar[0]), max(near[2], bar[2]), max(near[3], bar[3])
        else:
            joined.append(bar)
    return [Bar(*j) for j in joined]


def letters_of(image: Image.Image, bar: Bar, width: int) -> tuple[Image.Image, Image.Image] | None:
    """(the text of a bar, where its ink is). White letters stand out in green and blue, whatever the health."""
    # The shine is above the letters.
    area = image.crop((bar.left, bar.top + bar.height * 3 // 10, min(image.width, bar.left + width), bar.bottom + 1)).convert('RGB')
    _, g, b = area.split()
    light = ImageChops.darker(g, b)
    strongest = light.getextrema()[1]
    if strongest < 90:
        return None
    ink = light.point([255 if v > 0.5 * strongest else 0 for v in range(256)])
    box = ink.getbbox()
    if not box or box[3] - box[1] < 5:
        return None
    margin = 2
    box = max(0, box[0] - margin), max(0, box[1] - margin), min(area.width, box[2] + margin), min(area.height, box[3] + margin)
    return light.crop(box), ink.crop(box)


def prepared(light: Image.Image, times: int) -> Image.Image:
    """Large black letters on white, for Tesseract."""
    light = light.resize((light.width * times, light.height * times), Image.Resampling.BICUBIC)
    return ImageOps.expand(ImageOps.invert(ImageOps.autocontrast(light, cutoff=(20, 0.5))), 25, 255)


def same_ink(a: Image.Image, b: Image.Image) -> bool:
    if a.size != b.size:
        return False
    changed = ImageChops.difference(a, b).histogram()[255]
    return changed <= 0.05 * max(1, a.histogram()[255])


def class_of(code: str) -> str:
    """The class of a code, also with one letter misread if only one fits."""
    code = code.upper().replace('$', 'S')
    if code in CODES:
        return CODES[code]
    near = {name for known, name in CODES.items() if edit_distance(code, known, 1) <= 1}
    return near.pop() if len(near) == 1 else ''


def split_player(text: str) -> tuple[str, str] | None:
    """('GREYHAT CLR 12') -> ('Greyhat', 'Cleric'); None for an enemy."""
    found = _PLAYER.search(text.strip())
    if not found or not any(c.isdigit() for c in found['level'] + found['code']):
        return None
    name = max(found['name'].split(), key=len)  # the leader has a crown before the name
    return name.capitalize(), class_of(found['code'])


def split_member(text: str) -> tuple[str, str] | None:
    """The same in the party list, where a narrow frame can leave out the level, or the class too."""
    player = split_player(text)
    if player:
        return player
    words = re.findall(r"[A-Za-z$?]+", text)
    class_name = CODES.get(words[-1].upper().replace('$', 'S'), '') if len(words) > 1 else ''
    words = [w for w in (words[:-1] if class_name else words) if len(w) >= 3]
    return (words[0].capitalize(), class_name) if len(words) == 1 and words[0].isalpha() else None


class Text:
    """One name on the screen and its readings."""
    def __init__(self, ink):
        self.ink, self.readings, self.looks = ink, Counter(), 0

    def read(self, light, engine):
        text = ' '.join(line for _, line in engine.read(prepared(light, ENLARGED[self.looks % len(ENLARGED)]))).strip()
        self.looks += 1
        if text:
            self.readings[text] += 1

    @property
    def player(self) -> tuple[str, str] | None:
        """(name, class or '') once enough readings agree; name and class each have their own."""
        names, classes = Counter(), {}
        for reading, times in self.readings.items():
            player = split_member(reading)
            if player and len(player[0]) >= 3:
                names[player[0]] += times
                classes.setdefault(player[0], Counter())[player[1]] += times
        if not names or names.most_common(1)[0][1] < AGREE:
            return None
        name = names.most_common(1)[0][0]
        return name, max(classes[name].items(), key=lambda kv: (bool(kv[0]), kv[1]))[0]

    @property
    def best(self) -> str:
        return self.readings.most_common(1)[0][0] if self.readings else ''


class Frames:
    """Follows one of the two windows through its images. `engine`: something with read(image)."""
    def __init__(self, kind: str, engine):
        self.kind, self.engine = kind, engine
        self.width = 0  # of a full bar: the longest one seen
        self.place: Bar | None = None
        self.places: list[Bar] = []  # of the party, kept while the health of somebody is low
        self.texts: list[Text] = []
        self.pets: dict[str, tuple[Image.Image, list[str]]] = {}  # owner -> ink and readings

    def _text(self, image, bar) -> Text | None:
        found = letters_of(image, bar, self.width + 3)
        if not found:
            return None
        light, ink = found
        text = next((t for t in self.texts if same_ink(t.ink, ink)), None)
        if text is None:
            text = Text(ink)
            self.texts = [*self.texts[-19:], text]
        if self.kind == TARGET:
            while text.looks < len(ENLARGED):
                text.read(light, self.engine)
        elif text.looks < MOST_LOOKS and not text.player:
            text.read(light, self.engine)
        return text

    def target(self, image) -> tuple[str, float, bool]:
        """(name as the game draws it, health in %, whether the scale changed). No name: nobody, or a player."""
        bars = red_bars(image, 4)
        bar = next((b for b in bars if self.place and b.beside(self.place)), None) or next(
            (b for b in bars if b.width >= SHORTEST), None)
        if not bar:
            return '', 0.0, False
        self.place, scaled = bar, bar.width > self.width + 1 and self.width > 0
        self.width = max(self.width, bar.width)
        text = self._text(image, bar)
        name = re.sub(r"[^A-Za-z' `-]", '', text.best).strip() if text and not split_player(text.best) else ''
        return (name if len(name) >= 3 else ''), 100 * bar.width / self.width, scaled

    def members(self, image) -> PartyList:
        bars, thin = red_bars(image, 4), red_bars(image, 20, thin=True)
        dark = [b for b in dark_bars(image) if not any(b.beside(o) for o in bars)]
        bars += dark
        full = [b for b in bars if b.width >= SHORTEST]
        self.width = max([self.width] + [b.width for b in full])
        self.places = [p for p in self.places if not any(b.beside(p) for b in full)] + full
        self.places = self.places[-20:]
        found, unread, pets = {}, 0, {}
        for place in self.places:
            bar = next((b for b in bars if b.beside(place)), None)
            if bar:
                text = self._text(image, place)
            else:  # no health at all, or no frame there any more: only a name already known counts
                ink = letters_of(image, place, self.width + 3)
                text = ink and next((t for t in self.texts if t.player and same_ink(t.ink, ink[1])), None)
                if not text:
                    continue
            if text and (_ARTICLE.match(text.best) or bar not in dark and re.fullmatch(r'\W*[A-Za-z]+\W*', text.best)):
                continue  # not of the party, whose members have a class unless they are far: the area also covers the target
            if text and text.player:
                found[text.player[0]] = text.player[1] or found.get(text.player[0], '')
                under = next((b for b in thin if abs(b.left - place.left) <= 6 and b.height <= 0.6 * place.height
                              and 0 < b.top - place.bottom <= 1.6 * place.height), None)
                if under:
                    pets[text.player[0]] = self._pet(image, text.player[0], under)
            else:
                unread += 1
        unread += sum(b.width >= 15 and not any(b.beside(p) for p in self.places) for b in bars)  # first seen almost dead
        return PartyList(found, unread, pets)

    def _pet(self, image, owner, bar) -> list[str]:
        """The letters are too small to be read well: enough to tell it from the other names in the chat."""
        light = image.crop((bar.left - 3, bar.top + 1, bar.left + self.width, bar.bottom + 1)).convert('RGB').split()
        light = ImageChops.darker(light[1], light[2])
        ink = light.point([255 if v > 110 else 0 for v in range(256)])
        end = (ink.getbbox() or (0, 0, 0, 0))[2]
        if end < 8:
            return []
        light, ink = (x.crop((0, 0, min(x.width, end + 8), x.height)) for x in (light, ink))
        before = self.pets.get(owner)
        if before and same_ink(before[0], ink):
            return before[1]
        texts = [' '.join(line for _, line in self.engine.read(prepared(light, times))) for times in (8, 9, 10)]
        self.pets[owner] = ink, [t for t in texts if t.strip()]
        return self.pets[owner][1]


def drawn(name: str) -> str:
    """Names that look the same in small capitals become equal: the letters touch, and IR is like M."""
    return re.sub('rn|ri|ir|in|ni', 'm', name.casefold()).replace('vv', 'w').replace('l', 'i')


def likeness(readings: list[str], name: str) -> float:
    """From 0 to 1, for the rough readings of the name of a pet."""
    words = [w for r in readings for w in re.findall(r'[a-z]{3,}', r.casefold())]
    return max((SequenceMatcher(None, w, name.casefold()).ratio() for w in words), default=0.0)


def spelled(name: str, known=()) -> str:
    """The name of an enemy as the chat writes it: the window draws only capitals."""
    exact = next((k for k in known if k.casefold() == name.casefold()), None)
    if exact:
        return exact
    limit = 1 if len(name) < 8 else 2
    near = sorted((d, k) for k in known if (d := edit_distance(name, k, limit)) <= limit)
    if near and (len(near) == 1 or near[1][0] > near[0][0]):
        return near[0][1]
    return name.lower() if _ARTICLE.match(name) else name.title()
