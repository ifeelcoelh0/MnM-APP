"""Reads the text of the combat log, without access to the game's process.

One interface for video and live capture; the live one may skip images without
visible changes. Damage numbers are NEVER guessed with fuzzy corrections.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import os
from time import perf_counter
from PIL import Image, ImageChops, ImageOps, ImageStat

from letters import Letters
from ocr_engine import Engine

# Two windows are read at the same time. With its default of several threads
# each, two Tesseract processes fight for the processor and both time out; one
# thread each is as fast for these small images. Inherited by the processes.
os.environ['OMP_THREAD_LIMIT'] = '1'

# 2x is noticeably faster than the legacy 3x; the fallback Quality reproduces
# the old image scale when small text requires it.
PROFILES = ('Balanced (2x)', 'Fast (1.5x)', 'Quality (3x)')
AUTO_PROFILE = 'Automatic'
SCALES = {2.0: (2.0, 3.0, 2.5), 1.5: (1.5, 2.0)}  # large regions get cheaper ones
OCR_TIMEOUT_S = 8  # a hung Tesseract must never block pausing or closing

@dataclass
class OCRResult:
    lines: list[str] | None  # None: visual frame unchanged, no OCR necessary
    capture_ms: float = 0.0
    check_ms: float = 0.0
    preparation_ms: float = 0.0
    tesseract_ms: float = 0.0  # reading: Tesseract and the letters of the game
    changed_pixels: float = 0.0
    is_delta: bool = False
    scroll_px: int = 0
    exact: bool = False  # all of it was read with the letters of the game

    @property
    def total_ms(self):
        return self.capture_ms + self.check_ms + self.preparation_ms + self.tesseract_ms


def _prepare(image: Image.Image, profile: str, factor: float = 0) -> Image.Image:
    """`factor` changes only the scale: a second reading at another size makes
    other mistakes, while the same size would repeat the same ones."""
    image = image.convert('RGB')
    if profile == PROFILES[2]:
        # High quality: grayscale + 3x, for the smallest fonts.
        base = ImageOps.invert(ImageOps.autocontrast(ImageOps.grayscale(image)))
        factor = factor or 3.0
    else:
        # Max RGB preserves bright red, green and yellow damage/healing text.
        red, green, blue = image.split()
        base = ImageOps.invert(ImageOps.autocontrast(ImageChops.lighter(ImageChops.lighter(red, green), blue)))
        factor = factor or (1.5 if profile == PROFILES[1] else 2.0)
    scaled = (round(base.width * factor), round(base.height * factor))
    return base.resize(scaled, Image.Resampling.BICUBIC)


@dataclass
class ScreenRow:
    top: int
    bottom: int
    readings: list[str]
    confirmed: bool = False
    exact: bool = False  # the last reading came from the letters of the game


class Ink:
    """The text of a screenshot as bits, one integer per line of pixels.

    The background can be a texture, or the game itself through a transparent
    window. Text is brighter, so the first brightness that gives rows with the
    height of text is used.
    """
    def __init__(self, image: Image.Image, usual: int | None = None):
        red, green, blue = image.split()
        light = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        background = ImageStat.Stat(light).median[0]
        self.width, self.level, self.lines, self.bands = image.width, 0, [], []
        best = 0
        for level in dict.fromkeys([usual or background + 40, background + 40, 130, 160, 190]):
            if not background + 25 <= level < 250:
                continue
            lines, bands = self._rows(light, level)
            tall = sum(bottom - top for top, bottom in bands if bottom - top > MAX_ROW)
            score = len(bands) * (1 - tall / image.height) if tall < image.height * 0.3 else 0
            if score > best * 1.15:
                best, self.level, self.lines, self.bands = score, level, lines, bands
            if best and level == usual and not tall:
                break  # still good: no need to try the others

    @staticmethod
    def _rows(light, level):
        ink = light.point([255 if v > level else 0 for v in range(256)])
        # The border of a window or a scroll bar would join every row into one.
        columns = ink.resize((ink.width, 1), Image.Resampling.BOX).tobytes()
        for x, value in enumerate(columns):
            if value > 0.7 * 255:
                ink.paste(0, (x, 0, x + 1, ink.height))
        bits, stride = ink.convert('1', dither=Image.Dither.NONE).tobytes(), (ink.width + 7) // 8
        lines = [int.from_bytes(bits[i:i + stride]) for i in range(0, len(bits), stride)]
        bands, top = [], None
        for y, line in enumerate(lines + [0]):
            if line.bit_count() >= 2:
                top = y if top is None else top
            elif top is not None:
                if y - top >= MIN_ROW:  # a loose speck or a horizontal border is not text
                    bands.append((top, y))
                top = None
        # Bright spots of the background can fill the space between two rows.
        heights = sorted(bottom - top for top, bottom in bands)
        usual = min(MAX_ROW, 1.6 * heights[len(heights) // 2]) if len(heights) > 2 else MAX_ROW
        return lines, [part for band in bands for part in Ink._split(lines, band, usual)]

    @staticmethod
    def _split(lines, band, usual):
        top, bottom = band
        if bottom - top <= usual:
            return [band]
        counts = [line.bit_count() for line in lines[top:bottom]]
        for level in (4, 7, 11, 16):
            parts, start = [], None
            for y, count in enumerate(counts + [0], top):
                if count >= level:
                    start = y if start is None else start
                elif start is not None:
                    if y - start >= MIN_ROW - 1:
                        parts.append((max(top, start - 1), min(bottom, y + 1)))
                    start = None
            if len(parts) > 1 and all(b - a <= usual for a, b in parts):
                return parts
        return [band]

    def amount(self, band) -> int:
        return sum(line.bit_count() for line in self.lines[band[0]:band[1]])

    @cached_property
    def thick(self) -> list[int]:
        """Each line of pixels together with the ones above and below it."""
        lines = [0, *self.lines, 0]
        return [a | b | c for a, b, c in zip(lines, lines[1:], lines[2:])]

    def difference(self, band, old: Ink, shift: int) -> int:
        """Different pixels between a row here and `shift` lines lower in `old`.

        The rows of the game are not a whole number of pixels apart, so the same
        row is drawn up to one pixel higher or lower, with other edges, after it
        moves. That is not a difference; another digit is.
        """
        top, bottom = band
        if top + shift < 0 or bottom + shift > len(old.lines) or old.width != self.width:
            return 10 ** 9
        there = slice(top + shift, bottom + shift)
        return sum((a & ~near_b).bit_count() + (b & ~near_a).bit_count() for a, near_a, b, near_b in zip(
            self.lines[top:bottom], self.thick[top:bottom], old.lines[there], old.thick[there]))


MIN_ROW, MAX_ROW = 6, 45  # height of a row of text, in pixels
NEW_ROW = 12  # different pixels that one more new row is worth, when looking for the scroll


class RowMemory:
    """Text of the rows that are still on screen.

    The log only scrolls, as one block: finding how far it moved tells which
    rows were already read, so only the others are read: with the letters of the
    game and, those it cannot read, with Tesseract. Each row is read again, by
    Tesseract at another scale, until two readings agree; a row with a number that
    `legible` does not accept gets MAX_READINGS, because its amount matters.
    When rows cannot be told apart, the whole image is read every time.
    """
    GAP = 10
    MAX_READINGS = 6
    REREAD_S = 0.4  # another reading waits for a new row, or for this time
    REVIEW_S = 30  # now and then every row is read again, with the next new one

    def __init__(self, legible=None, letters: Letters | None = None):
        self.legible = legible or (lambda text: True)
        self.letters = letters  # reads what it can; Tesseract gets the rest
        self.by_letters = self.by_tesseract = 0  # rows, since the reading started
        self.letters_ms = 0.0  # in the last screenshot
        self.rows: list[ScreenRow] = []
        self.ink: Ink | None = None
        self.new_rows = 0  # in the last screenshot
        self.whole = False  # the last screenshot had to be read whole
        self.pending = False  # some row still wants another reading
        self._reviewed = self._read_at = 0.0

    @property
    def read_by(self) -> tuple[int, int, float]:
        return self.by_letters, self.by_tesseract, self.letters.size if self.letters else 0.0

    def _confirmed(self, readings: list[str]) -> bool:
        last = readings[-1]
        fine = self.legible(last) or not any(c.isdigit() for c in last)
        return fine and readings.count(last) >= 2 or len(readings) >= self.MAX_READINGS

    def _known(self, ink: Ink) -> list[ScreenRow | None]:
        """For each row of the new screenshot, the same row in the last one."""
        old, bands = self.ink, ink.bands
        if old is None or not self.rows:
            return [None] * len(bands)
        limits = [max(8, ink.amount(band) // 4) for band in bands]
        middles = [(top + bottom) / 2 for top, bottom in bands]
        tried = {}
        for shift in {row.top - top for row in self.rows for top, _ in bands} | {0}:
            places = [next((r for r in self.rows if r.top <= y + shift <= r.bottom), None) for y in middles]
            seen = [ink.difference(band, old, shift) if row else None for band, row in zip(bands, places)]
            if any(d is not None and d <= limit for d, limit in zip(seen, limits)):
                tried[shift] = places, seen, [min(d, limit) for d, limit in zip(seen, limits) if d is not None]
        if not tried:
            return [None] * len(bands)
        # A row that should be there and is not speaks against a shift far more
        # than one that has just come in from outside, which costs a little more
        # than a row that is there behind this much noise.
        noise = min(sum(costs) / len(costs) for _, _, costs in tried.values())
        shift = min(tried, key=lambda s: (
            sum(tried[s][2]) + (len(bands) - len(tried[s][2])) * (noise + NEW_ROW), abs(s)))
        found, used = [], set()
        for band, limit, middle, place, moved in zip(bands, limits, middles, *tried[shift][:2]):
            row = place if place and moved <= limit else None
            if row is None and shift:
                # Buttons and icons inside the region do not scroll with the text.
                # Never a row with a number: a new hit looks like the one before it.
                row = next((r for r in self.rows if r.top <= middle <= r.bottom), None)
                if row and (any(c.isdigit() for text in row.readings for c in text)
                            or ink.difference(band, old, 0) > limit // 3):
                    row = None
            if row is None or id(row) in used:
                found.append(None)
                continue
            used.add(id(row))
            found.append(row)
        return found

    def read(self, image: Image.Image, recognise) -> list[str] | None:
        """Every line on screen, or None when nothing new was read."""
        self.letters_ms = 0.0
        image = image.convert('RGB')
        ink = Ink(image, self.ink.level if self.ink else None)
        if not ink.bands:
            self.rows, self.ink, self.new_rows, self.whole, self.pending = [], None, 0, True, False
            return [text for _, text in recognise(image)]
        self.whole = False
        known = self._known(ink)
        known = self._checked(image, ink, known)
        now = perf_counter()
        wanted = [i for i, row in enumerate(known) if row is None or not row.confirmed]
        self.new_rows = known.count(None)
        if not self.new_rows and now - self._read_at < self.REREAD_S:
            wanted = []
        if wanted and now - self._reviewed > self.REVIEW_S and self.new_rows:
            wanted, self._reviewed = list(range(len(known))), now
        rows = [ScreenRow(top, bottom, row.readings if row else [], bool(row and row.confirmed), bool(row and row.exact))
                for (top, bottom), row in zip(ink.bands, known)]
        if wanted:
            self._read_at = now
            bands = [ink.bands[i] for i in wanted]
            texts = self._by_letters(image, bands)
            exact = [text is not None for text in texts]
            rest = [n for n, text in enumerate(texts) if text is None]
            if rest:
                strip, places = self._strip(image, [bands[n] for n in rest])
                for n in rest:
                    texts[n] = ''
                for middle, text in recognise(strip):
                    n = rest[min(range(len(places)), key=lambda k: abs(places[k] - middle))]
                    texts[n] = f'{texts[n]} {text}'.strip()
            for i, text, row_exact in zip(wanted, texts, exact):
                row = rows[i]
                row.exact = row_exact
                row.readings = (row.readings + [text])[-self.MAX_READINGS:]
                row.confirmed = self._confirmed(row.readings)
                if row.confirmed:  # the most frequent legible reading; the latest wins a tie
                    seen = row.readings
                    row.readings = seen + [max(reversed(seen), key=lambda r: (self.legible(r), seen.count(r)))]
        self.rows, self.ink = rows, ink
        self.pending = not all(row.confirmed for row in rows)
        return [row.readings[-1] for row in rows if row.readings[-1]] if wanted else None

    CHECKS = 3

    def _checked(self, image, ink, known) -> list[ScreenRow | None]:
        """Another amount in the same sentence changes fewer pixels than moving it does, so a wrong
        scroll can look right. All rows move together: a few read again prove it, or everything is new."""
        if self.ink is None or ink.lines == self.ink.lines:
            return known
        texts = [row.readings[-1] if row and row.exact else '' for row in known]
        sure = [i for i, text in enumerate(texts) if any(map(str.isdigit, text))]
        sure = sorted(sure, key=lambda i: (texts.count(texts[i]), -i))[:self.CHECKS]
        if not sure:
            return known
        again = self._by_letters(image, [ink.bands[i] for i in sure])
        wrong = any(text is not None and text != texts[i] for i, text in zip(sure, again))
        return [None] * len(known) if wrong else known

    def _by_letters(self, image, bands) -> list[str | None]:
        if not self.letters or not self.letters.usable:
            texts = [None] * len(bands)
        else:
            start = perf_counter()
            red, green, blue = image.split()
            light = ImageChops.lighter(ImageChops.lighter(red, green), blue)
            # The border of the window or a scroll bar, however faint, is not part of a line.
            lit = light.point([255 if v > 16 else 0 for v in range(256)])
            for x, value in enumerate(lit.resize((light.width, 1), Image.Resampling.BOX).tobytes()):
                if value > 0.7 * 255:
                    light.paste(0, (x, 0, x + 1, light.height))
            texts = self.letters.read(light, [(top, bottom, top == 0 or bottom == image.height) for top, bottom in bands])
            self.letters_ms += (perf_counter() - start) * 1000
        self.by_tesseract += texts.count(None)
        self.by_letters += len(texts) - texts.count(None)
        return texts

    def _strip(self, image, bands) -> tuple[Image.Image, list[float]]:
        """The wanted rows one below the other, and the middle of each one."""
        pad = 2
        height = sum(bottom - top + 2 * pad + self.GAP for top, bottom in bands) + self.GAP
        strip = Image.new('RGB', (image.width, height), image.getpixel((0, max(0, bands[0][0] - 1))))
        places, y = [], self.GAP
        for top, bottom in bands:
            strip.paste(image.crop((0, top - pad, image.width, bottom + pad)), (0, y))
            places.append(y + (bottom - top) / 2 + pad)
            y += bottom - top + 2 * pad + self.GAP
        return strip, places


class FrameChangeDetector:
    """Cheap visual gate, independent of the slower OCR execution.

    A change means OCR should be ATTEMPTED, not that a combat event exists.
    """
    def __init__(self, threshold: float = 0.003):
        self.threshold = threshold
        self.previous_thumbnail = None
        self.rereads = 0  # extra readings still wanted of a screen that stopped changing
        self.reread_at = 0.0

    def check(self, image: Image.Image) -> tuple[bool, float, float]:
        t0 = perf_counter()
        small = ImageOps.grayscale(image).resize(
            (max(64, image.width // 3), max(32, image.height // 3)),
            Image.Resampling.BILINEAR)
        changed_ratio = 1.0
        if self.previous_thumbnail is not None:
            delta = ImageChops.difference(small, self.previous_thumbnail)
            changed_ratio = sum(delta.histogram()[25:]) / (small.width * small.height)
        self.previous_thumbnail = small
        return changed_ratio >= self.threshold, (perf_counter() - t0) * 1000, changed_ratio


class OCRReader:
    def __init__(self, executable: str = '', profile: str = PROFILES[0],
                 detect_unchanged: bool = True, threshold: float = 0.003,
                 incremental: bool = False, reuse_rows: bool = False, legible=None, letters: Letters | None = None):
        self.letters = letters
        self.memory = RowMemory(legible, letters) if reuse_rows else None
        self._scans = 0
        self.executable = executable.strip().strip('"')
        self.engine = Engine(self.executable, OCR_TIMEOUT_S)
        self.profile = profile if profile in PROFILES or profile == AUTO_PROFILE else AUTO_PROFILE
        self.detect_unchanged = detect_unchanged
        self.threshold = threshold
        self.detector = FrameChangeDetector(threshold)
        self.incremental = incremental
        self._prev_processed = None
        self._since_full = 0

    def close(self):
        self.engine.close()
        if self.letters:
            self.letters.close()

    def reset(self):
        self.detector = FrameChangeDetector(self.threshold)
        self._prev_processed = None
        self._since_full = 0

    def _factor(self, picture, profile) -> float:
        """Scale of this reading. Rows on screen are read several times, and
        alternating the scale keeps one mistake from being repeated."""
        if self.memory is None or self.profile != AUTO_PROFILE:
            return 0
        usual = 1.5 if profile == PROFILES[1] else 2.0
        return SCALES[usual][self._scans % len(SCALES[usual])]

    def scan(self, image: Image.Image, capture_ms: float = 0.0) -> OCRResult:
        check_ms = 0.0
        changed_ratio = 1.0
        if self.detect_unchanged:
            t0 = perf_counter()
            changed, check_ms, changed_ratio = self.detector.check(image)
            if not changed:
                return OCRResult(None, capture_ms=capture_ms, check_ms=check_ms,
                                 changed_pixels=changed_ratio)
        is_delta = False
        scroll_px = 0
        input_image = image
        if self.incremental and self._prev_processed is not None and self._since_full < 7:
            from visual_scroll import estimate_scroll
            scroll = estimate_scroll(self._prev_processed, image)
            if scroll is not None:
                scroll_px = scroll[0]
                # Extra glyph margin was benchmarked against the group recording.
                crop_h = min(image.height, scroll_px + 7)
                if crop_h >= 21 and crop_h < image.height // 2:
                    input_image = image.crop((0,image.height-crop_h,image.width,image.height))
                    is_delta = True
        self._prev_processed = image.copy()
        self._since_full = self._since_full + 1 if is_delta else 0
        preparation_ms = tesseract_ms = 0.0

        def recognise(picture: Image.Image) -> list[tuple[float, str]]:
            nonlocal preparation_ms, tesseract_ms
            start = perf_counter()
            # Small or short combat windows benefit from 2x; large regions use 1.5x
            # to reduce OCR time. Changes are strictly algorithmic, never user profiles.
            profile = ((PROFILES[1] if picture.height >= 270 else PROFILES[0])
                       if self.profile == AUTO_PROFILE else self.profile)
            prepared = _prepare(picture, profile, self._factor(picture, profile))
            preparation_ms += (perf_counter() - start) * 1000
            start = perf_counter()
            found = self.engine.read(prepared)
            tesseract_ms += (perf_counter() - start) * 1000
            scale = prepared.height / picture.height
            return [(y / scale, text) for y, text in found]

        if self.memory:
            lines = self.memory.read(input_image, recognise)
            self._scans += lines is not None
            tesseract_ms += self.memory.letters_ms
        else:
            lines = [text for _, text in recognise(input_image)]
        return OCRResult(lines, capture_ms=capture_ms,
                         check_ms=check_ms, preparation_ms=preparation_ms,
                         tesseract_ms=tesseract_ms, changed_pixels=changed_ratio,
                         is_delta=is_delta, scroll_px=scroll_px,
                         exact=bool(self.memory and self.memory.rows and all(row.exact for row in self.memory.rows)))


def recognize(pil_image, executable: str = '', profile: str = PROFILES[0]) -> tuple[list[str], float]:
    """Convenience wrapper for MP4 and standalone tests: OCR every frame."""
    reader = OCRReader(executable, profile, detect_unchanged=False)
    result = reader.scan(pil_image)
    reader.close()
    return result.lines or [], result.preparation_ms + result.tesseract_ms
