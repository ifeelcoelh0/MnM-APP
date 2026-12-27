"""OCR de texto do combat log, sem acesso ao processo do jogo.

Uma única interface para vídeo e captura ao vivo: a diferença é que a fonte ao
vivo pode saltar imagens sem alterações visíveis. Os números de dano NUNCA são
adivinhados com correções fuzzy.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from time import perf_counter
from PIL import Image, ImageChops, ImageOps, ImageStat

from ocr_engine import Engine

# Two windows are read at the same time. With its default of several threads
# each, two Tesseract processes fight for the processor and both time out; one
# thread each is as fast for these small images. Inherited by the processes.
os.environ['OMP_THREAD_LIMIT'] = '1'

# 2x is noticeably faster than the legacy 3x; the fallback Quality reproduces
# the old image scale when small text requires it.
PROFILES = ('Equilibrado (2x)', 'Rápido (1.5x)', 'Qualidade (3x)')
AUTO_PROFILE = 'Automático'
SCALES = {2.0: (2.0, 3.0, 2.5), 1.5: (1.5, 2.0)}  # large regions get cheaper ones
OCR_TIMEOUT_S = 8  # a hung Tesseract must never block pausing or closing

@dataclass
class OCRResult:
    lines: list[str] | None  # None: visual frame unchanged, no OCR necessary
    capture_ms: float = 0.0
    check_ms: float = 0.0
    preparation_ms: float = 0.0
    tesseract_ms: float = 0.0
    changed_pixels: float = 0.0
    is_delta: bool = False
    scroll_px: int = 0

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

    def difference(self, band, old: Ink, shift: int) -> int:
        """Different pixels between a row here and `shift` lines lower in `old`."""
        top, bottom = band
        if top + shift < 0 or bottom + shift > len(old.lines) or old.width != self.width:
            return 10 ** 9
        return sum((a ^ b).bit_count() for a, b in zip(self.lines[top:bottom], old.lines[top + shift:bottom + shift]))


MIN_ROW, MAX_ROW = 6, 45  # height of a row of text, in pixels


class RowMemory:
    """Text of the rows that are still on screen.

    The log only scrolls, as one block: finding how far it moved tells which
    rows were already read, so Tesseract gets only the others. Each row is read
    again, at another scale, until two readings agree; a row with a number that
    `legible` does not accept gets MAX_READINGS, because its amount matters.
    When rows cannot be told apart, the whole image is read every time.
    """
    GAP = 10
    MAX_READINGS = 6
    REREAD_S = 0.4  # another reading waits for a new row, or for this time
    REVIEW_S = 30  # now and then every row is read again, with the next new one

    def __init__(self, legible=None):
        self.legible = legible or (lambda text: True)
        self.rows: list[ScreenRow] = []
        self.ink: Ink | None = None
        self.new_rows = 0  # in the last screenshot
        self.whole = False  # the last screenshot had to be read whole
        self.pending = False  # some row still wants another reading
        self._reviewed = self._read_at = 0.0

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
        shifts = {row.top - top for row in self.rows for top, _ in bands} | {0}
        tried = {}
        for shift in shifts:
            seen = [ink.difference(band, old, shift) for band in bands]
            fits = [d for d, limit in zip(seen, limits) if d <= limit]
            if fits:
                tried[shift] = seen, len(fits), sum(fits)
        if not tried:
            return [None] * len(bands)
        # A row without a match costs a little more than a noisy match. A wrong
        # shift shows different digits in most rows and ends up more expensive.
        usual = min(total / n for _, n, total in tried.values())
        shift = min(tried, key=lambda s: (tried[s][2] + (len(bands) - tried[s][1]) * (usual + 40), abs(s)))
        found, used = [], set()
        for band, limit, moved in zip(bands, limits, tried[shift][0]):
            row = None
            # Buttons and icons inside the region do not scroll with the text.
            for by, d in ((shift, moved), (0, ink.difference(band, old, 0))):
                middle = (band[0] + band[1]) / 2 + by
                near = next((r for r in self.rows if r.top <= middle <= r.bottom and id(r) not in used), None)
                if near and d <= limit:
                    row = near
                    used.add(id(near))
                    break
            found.append(row)
        return found

    def read(self, image: Image.Image, recognise) -> list[str] | None:
        """Every line on screen, or None when nothing new was read."""
        image = image.convert('RGB')
        ink = Ink(image, self.ink.level if self.ink else None)
        if not ink.bands:
            self.rows, self.ink, self.new_rows, self.whole, self.pending = [], None, 0, True, False
            return [text for _, text in recognise(image)]
        self.whole = False
        known = self._known(ink)
        now = perf_counter()
        wanted = [i for i, row in enumerate(known) if row is None or not row.confirmed]
        self.new_rows = known.count(None)
        if not self.new_rows and now - self._read_at < self.REREAD_S:
            wanted = []
        if wanted and now - self._reviewed > self.REVIEW_S and self.new_rows:
            wanted, self._reviewed = list(range(len(known))), now
        rows = [ScreenRow(top, bottom, row.readings if row else [], bool(row and row.confirmed))
                for (top, bottom), row in zip(ink.bands, known)]
        if wanted:
            self._read_at = now
            strip, places = self._strip(image, [ink.bands[i] for i in wanted])
            texts = [''] * len(wanted)
            for middle, text in recognise(strip):
                n = min(range(len(places)), key=lambda k: abs(places[k] - middle))
                texts[n] = f'{texts[n]} {text}'.strip()
            for i, text in zip(wanted, texts):
                row = rows[i]
                row.readings = (row.readings + [text])[-self.MAX_READINGS:]
                row.confirmed = self._confirmed(row.readings)
                if row.confirmed:  # the most frequent legible reading; the latest wins a tie
                    seen = row.readings
                    row.readings = seen + [max(reversed(seen), key=lambda r: (self.legible(r), seen.count(r)))]
        self.rows, self.ink = rows, ink
        self.pending = not all(row.confirmed for row in rows)
        return [row.readings[-1] for row in rows if row.readings[-1]] if wanted else None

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
                 incremental: bool = False, reuse_rows: bool = False, legible=None):
        self.memory = RowMemory(legible) if reuse_rows else None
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
        else:
            lines = [text for _, text in recognise(input_image)]
        return OCRResult(lines, capture_ms=capture_ms,
                         check_ms=check_ms, preparation_ms=preparation_ms,
                         tesseract_ms=tesseract_ms, changed_pixels=changed_ratio,
                         is_delta=is_delta, scroll_px=scroll_px)


def recognize(pil_image, executable: str = '', profile: str = PROFILES[0]) -> tuple[list[str], float]:
    """Convenience wrapper for MP4 and standalone tests: OCR every frame."""
    reader = OCRReader(executable, profile, detect_unchanged=False)
    result = reader.scan(pil_image)
    reader.close()
    return result.lines or [], result.preparation_ms + result.tesseract_ms
