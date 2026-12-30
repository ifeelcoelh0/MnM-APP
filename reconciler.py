"""Ordered line reconciliation for consecutive scrolling OCR screenshots.

LCS anchors tolerate OCR junk rows, one or two corrupt lines, and small line
readout changes. Lines that left the screen are remembered for a while, which
tells old history (the log scrolled back, another tab and back) from a burst of
new lines that filled the window. When neither is clear, nothing is counted.

Every visible row carries its own state between screenshots. A row that was
already counted is never counted again, even when OCR reads another number on
the next screenshot; a row that was illegible can still be counted once, when
it finally becomes readable. Each reading of a counted row is a vote: when
another amount gets more votes than the counted one, it is reported as a
correction of that same result.
"""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
import re
from difflib import SequenceMatcher

REREAD_SIMILARITY = 0.80
SAME_RESULT = 0.90  # to correct an amount: below this it can be another ability or target


# The same rows are compared on every reading, so the answers are kept.
@lru_cache(maxsize=4096)
def normalize(s):
    s = re.sub(r'\s+', ' ', s.strip().casefold().replace('’', "'"))
    s = re.sub(r'[|—–~\s]+$', '', s)
    return s.rstrip('.! ')


@lru_cache(maxsize=32768)
def compatible(a, b):
    a, b = normalize(a), normalize(b)
    if a == b:
        return True
    # Do not align two attacks with different amounts: they can be distinct events.
    if re.findall(r'\d+', a) != re.findall(r'\d+', b):
        return False
    if min(len(a), len(b)) < 28:
        return False
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.945


@lru_cache(maxsize=8192)
def similarity_without_digits(a, b):
    """How alike two readings are when their numbers are ignored (0 to 1)."""
    a, b = (re.sub(r'[\d,]+', '#', normalize(s)) for s in (a, b))
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def shown_amount(s):
    """The number after 'for'; ranks and '(9 absorbed)' are not the amount."""
    found = re.search(r'\bfor\s*([\d,]+)', s, re.I)
    return found.group(1).replace(',', '') if found else re.findall(r'\d+', s)


# A row that ends like this is a whole message, even when it was badly read.
# The amount and the kind are there; only the last word of the message is missing.
ONLY_DAMAGE_MISSING = re.compile(r"\bfor \d[\d,]* points? of (?!health$)[a-z]{3,}$", re.I)
STARTS = re.compile(r"\W*(?:You\b|Your\b|an?\s|[A-Z])")
COMPLETE = re.compile(r"[.!?]\W*$|\bdamage\W*$", re.I)


def join_wrapped(rows, countable, known=None):
    """One line per message: the game breaks a long one into two or three rows.

    Rows are joined only when none of them says anything alone and together
    they are a combat result. When 'Damage.' was not read, or is not on screen,
    the first row still has everything and counts the same.
    """
    known = known or countable
    lines, i = [], 0
    while i < len(rows):
        size = 1
        if not known(rows[i]):
            for n in (2, 3):
                part = rows[i:i + n]
                if len(part) < n or known(part[-1]) or COMPLETE.search(part[-2]):
                    break
                if any(STARTS.match(part[k]) and countable(' '.join(part[k:])) for k in range(1, n)):
                    break  # the rows below are another message; the end of this one was not read
                if countable(' '.join(part)):
                    size = n
                    break
        line = ' '.join(rows[i:i + size])
        if size == 1 and ONLY_DAMAGE_MISSING.search(line) and countable(f'{line} Damage.'):
            line += ' Damage.'
        lines.append(line)
        i += size
    return lines


def ordered_anchors(old, new):
    """Longest compatible subsequence; skips OCR noise/reordered occasional rows.

    Repeated identical attacks allow several equally long answers. The log moves
    as one block, so the answer that agrees with the dominant scroll wins.
    """
    n, m = len(old), len(new)
    matches = [[compatible(old[i], new[j]) for j in range(m)] for i in range(n)]
    shifts = [sum(matches[j + s][j] for j in range(min(m, n - s))) for s in range(n)]
    scroll = max(range(n), key=lambda s: (shifts[s], s), default=0)
    unit = n + m + 1  # one more anchor always outweighs any scroll agreement

    def value(i, j):
        return unit + (i - j == scroll)

    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            dp[i][j] = max(dp[i + 1][j], dp[i][j + 1])
            if matches[i][j]:
                dp[i][j] = max(dp[i][j], value(i, j) + dp[i + 1][j + 1])
    pairs = []
    i = j = 0
    while i < n and j < m:
        if dp[i][j] == dp[i + 1][j]:
            i += 1  # rows leave the screen from the top
        elif matches[i][j] and dp[i][j] == value(i, j) + dp[i + 1][j + 1]:
            pairs.append((i, j))
            i += 1
            j += 1
        else:
            j += 1
    return pairs


def moved_together(pairs):
    """The log scrolls as one block. Alike lines here and there among new ones
    are not the same lines; one or two rows of noise between them are fine."""
    shifts = Counter(i - j for i, j in pairs)
    return 2 * max(shifts[s] + shifts[s + 1] for s in shifts) > pairs[-1][1]


def whole_scroll(old, new):
    """Pairs of the smallest scroll that keeps the end of `old`, row by row, at
    the top of `new`; at least two rows. Empty when there is none. Only the
    end of the first one may be left, when its message takes several rows."""
    for gone in range(1, len(old) - 1):
        rest = old[gone:]
        if (len(rest) <= len(new) and all(map(compatible, rest[1:], new[1:])) and
                (compatible(rest[0], new[0]) or normalize(rest[0]).endswith(' ' + normalize(new[0])))):
            return [(gone + j, j) for j in range(len(rest))]
    return []


KEEP_ROWS = 300  # lines above the screen that are remembered
KEEP_STRETCHES = 4  # other tabs, or the log before the reading lost it


def same_line(a, b):
    """The same line, even if some letters were read in another way."""
    return compatible(a, b) or (shown_amount(a) == shown_amount(b) and
                                similarity_without_digits(a, b) >= REREAD_SIMILARITY)


def overlap(log, current, least=2):
    """How many lines at the top of `current` are exactly the last ones of `log`."""
    for size in range(min(len(log), len(current)), least - 1, -1):
        if all(map(compatible, log[-size:], current)):
            return size
    return 0


def place_in(log, current, same=same_line):
    """Where in `log` the view starts, and how many of its lines are there.

    Negative when the view starts above the oldest line that is known.
    """
    where = {}
    for i, text in enumerate(log):
        where.setdefault(normalize(text), []).append(i)
    starts = Counter(i - j for j, text in enumerate(current) for i in where.get(normalize(text), ()))
    best = (0, 0)
    for start, _ in sorted(starts.items(), key=lambda s: (-s[1], -s[0]))[:4]:
        seen = sum(same(log[start + j], text) for j, text in enumerate(current) if 0 <= start + j < len(log))
        best = max(best, (seen, start))
    return best[1], best[0]


@dataclass
class Row:
    text: str
    settled: bool = False  # already counted, or old history that must not count
    counted: str = ''      # the exact reading that was counted, if any
    disputed: bool = False  # a later reading showed a different number
    votes: dict = field(default_factory=dict)  # amount -> number of readings


class Reconciler:
    """`countable(line)` says whether a reading yields a combat event."""
    def __init__(self, countable=None):
        self.countable = countable or (lambda line: True)
        self._rows: list[Row] = []  # the newest lines, as they were last seen
        self._above: list[Row] = []  # the lines that left the screen before them
        self._others: list[list[Row]] = []  # other tabs, and the log before a loss
        self._beyond = 0  # images in a row from above the oldest line that is known
        self._scrolled_to = None  # where the view was in the last image, if scrolled back
        self.initialized = False
        self._exact = False
        self._same = same_line
        self.uncertain_frames = 0
        self.matched_frames = 0
        self.baselines = 0
        self.rereads_ignored = 0
        self.conflicts: list[tuple[str, str]] = []  # (counted, new reading), last feed only
        self.corrections: list[tuple[str, str]] = []  # (counted, better reading), last feed only
        self._consecutive_uncertain = self._consecutive_unclear = 0

    @property
    def previous(self) -> list[str]:
        return [row.text for row in self._rows]

    COUNTERS = ('uncertain_frames', 'matched_frames', 'baselines', 'rereads_ignored')

    def settle_visible(self):
        """Whatever is on screen now was already dealt with elsewhere."""
        for row in (*self._rows, *self._above, *(row for rows in self._others for row in rows)):
            row.settled = True

    def restart(self):
        """Resume after a pause: new reference, same session counters."""
        self._rows, self._above, self._others = [], [], []
        self._beyond, self._scrolled_to = 0, None
        self.initialized = False
        self.conflicts = []
        self._consecutive_uncertain = self._consecutive_unclear = 0

    def reset(self):
        self.restart()
        self.uncertain_frames = 0
        self.matched_frames = 0
        self.baselines = 0
        self.rereads_ignored = 0

    def feed_delta(self, current: list[str], pixel_scroll: int) -> tuple[list[str], str]:
        """Fail closed until visual line-ID tracking is independently validated.

        A cropped OCR strip and a pixel distance alone cannot tell old anchors
        from repeated new attacks. This API MUST NOT return countable lines or
        mutate the last confirmed baseline. Live capture uses full-frame OCR.
        """
        self.conflicts = []
        self.uncertain_frames += 1
        return [], 'uncertain-incremental'

    def _leave(self):
        """Another part of the log begins; the one until now may come back."""
        self._others = [rows for rows in (*self._others, (self._above + self._rows)[-KEEP_ROWS:]) if rows]
        self._others = self._others[-KEEP_STRETCHES:]
        self._above, self._rows = [], []

    def _baseline(self, current):
        self._leave()
        self._rows = [Row(text, settled=True) for text in current]
        self.baselines += 1

    def _pair_gap(self, old_ids, new_ids, current, from_end=False):
        """Match unanchored old rows with their rereads, in screen order.

        1. Readings that agree once numbers are ignored; the earliest wins ties,
           because known rows always stand above new ones.
        2. What is left over between those, by position: the same screen row
           read as garbage. Two *valid but different* events are never paired.
        """
        old, new = self._rows, current
        if self._same is compatible:
            return []  # nothing was misread, so another text is another line
        n, m = len(old_ids), len(new_ids)
        if not n or not m:
            return []
        alike = [[any(similarity_without_digits(known, new[j]) >= REREAD_SIMILARITY
                      for known in {old[i].text, old[i].counted} if known)
                  for j in new_ids] for i in old_ids]
        best = [[0] * (m + 1) for _ in range(n + 1)]
        for a in range(n - 1, -1, -1):
            for b in range(m - 1, -1, -1):
                best[a][b] = max(best[a + 1][b], best[a][b + 1])
                if alike[a][b]:
                    best[a][b] = max(best[a][b], 1 + best[a + 1][b + 1])
        similar = []
        a = b = 0
        while a < n and b < m:
            if alike[a][b] and best[a][b] == 1 + best[a + 1][b + 1]:
                similar.append((a, b))
                a += 1
                b += 1
            elif best[a][b] == best[a + 1][b]:
                a += 1
            else:
                b += 1
        pairs = [(old_ids[a], new_ids[b]) for a, b in similar]
        start_a = start_b = 0
        for a, b in similar + [(n, m)]:
            left, right = old_ids[start_a:a], new_ids[start_b:b]
            if from_end:
                left, right = left[::-1], right[::-1]
            for i, j in zip(left, right):
                if not (old[i].counted and self.countable(new[j])):
                    pairs.append((i, j))
            start_a, start_b = a + 1, b + 1
        return pairs

    def _link(self, anchors, current) -> dict[int, int]:
        """New row -> the same row in the last screenshot."""
        links = dict((j, i) for i, j in anchors)
        bounds = [(-1, -1)] + anchors + [(len(self._rows), len(current))]
        for number, ((i0, j0), (i1, j1)) in enumerate(zip(bounds, bounds[1:])):
            for i, j in self._pair_gap(list(range(i0 + 1, i1)), list(range(j0 + 1, j1)),
                                       current, from_end=(number == 0)):
                links[j] = i
        return links

    def _lost_below(self, anchors, links) -> bool:
        """A counted row, newer than the last one found, is not on screen."""
        kept = set(links.values())
        return any(row.counted and i not in kept for i, row in enumerate(self._rows) if i > anchors[-1][0])

    def _mistaken(self, anchors, current) -> bool:
        """Only lines like the old ones: a damage shield repeats the same few."""
        if not moved_together(anchors):
            return True
        shift = Counter(i - j for i, j in anchors).most_common(1)[0][0]
        # Lower than before, and without the newest line: the log never does that.
        return shift < 0 and self._lost_below(anchors, self._link(anchors, current))

    def _advance(self, anchors, links, current):
        """Carry row state into the new screenshot; return lines to interpret."""
        last_anchor = anchors[-1][1] if anchors else -1
        rows, fresh = [], []
        for j, text in enumerate(current):
            if j in links:
                before = self._rows[links[j]]
                row = Row(text, before.settled, before.counted, before.disputed, before.votes)
                if not row.settled and self.countable(text):
                    # Illegible until now, never counted: count it exactly once.
                    row.settled, row.counted = True, text
                    fresh.append(text)
                elif j > last_anchor and row.settled:
                    self.rereads_ignored += 1
                # Another ability or target: the row was not matched well, so it
                # says nothing about the amount that was counted.
                if (row.counted and self.countable(text) and
                        similarity_without_digits(text, row.counted) >= SAME_RESULT):
                    if not row.disputed and shown_amount(text) != shown_amount(row.counted):
                        row.disputed = True
                        self.conflicts.append((row.counted, text))
                    self._vote(row, text)
            elif j > last_anchor:
                fresh.append(text)
                counts = self.countable(text)
                row = Row(text, counts, text if counts else '')
                if counts:
                    self._vote(row, text)
            else:
                # Appeared between known rows: cannot prove it was never counted.
                row = Row(text, settled=True)
            rows.append(row)
        gone = min(links.values(), default=len(self._rows))
        self._above = (self._above + self._rows[:gone])[-KEEP_ROWS:]
        self._rows = rows
        return fresh

    def _vote(self, row, text):
        """Two readings, and more than the counted amount got, change it."""
        seen, counted = shown_amount(text), shown_amount(row.counted)
        if not (isinstance(seen, str) and isinstance(counted, str)):
            return  # a miss, a resist...: there is no amount to correct
        row.votes[seen] = row.votes.get(seen, 0) + 1
        if row.votes[seen] >= 2 and row.votes[seen] > row.votes.get(counted, 0) and seen != counted:
            self.corrections.append((row.counted, text))
            row.counted = text

    def _scrolled_back(self, current, certain=False) -> bool:
        """The view is higher in the log, and its newest line is out of sight.

        Everything there was dealt with, so nothing counts until the newest
        line is back on screen. `certain`: only if every line says so, because
        the view could also be the end of the log with new lines below.
        """
        log = [row.text for row in self._above + self._rows]
        start, seen = place_in(log, current, self._same)
        end = start + len(current)
        known = current[max(0, -start):]
        if certain and (seen < len(current) or end >= len(log)):
            return False
        if end < len(log) and seen >= 0.7 * len(known) and len({normalize(t) for t in known}) >= 3 and seen >= 3:
            if not self._same(log[end - 1], current[-1]) and self._consecutive_unclear < 4:
                self._consecutive_unclear += 1  # a new line in the place of another, or a bad reading
                return True
            if self._same(log[end - 1], current[-1]):
                self._scrolled_to, self._beyond = start, 0
                return True
        elif self._scrolled_to is not None and self._scrolled_to <= 0 and (not seen or start < 0) and self._beyond < 12:
            self._beyond += 1  # higher still, above everything that is known
            return True
        return False

    def _back_to_known(self, current):
        """The end of another tab, or of the log before a loss, is at the top.

        Lines that came at the same moment can come back in another order.
        Returns the lines to interpret, or None when it is not that.
        """
        view = [normalize(text) for text in current]
        for number in range(len(self._others) - 1, -1, -1):
            log = self._others[number]
            texts = [row.text for row in log]
            tail = [normalize(text) for text in texts[-len(view):]]
            size = next((k for k in range(len(tail), 1, -1) if sorted(tail[-k:]) == sorted(view[:k])), 0)
            size = size or overlap(texts, current)
            if not size:
                start, seen = place_in(texts, current, self._same)
                if seen >= 3 and seen >= 0.7 * len(current) and start >= 0 and start + len(current) <= len(log):
                    return []  # that tab, scrolled back
                continue
            rest, now = current[size:], self._above + self._rows
            if rest and len(rest) <= len(now) and all(self._same(a.text, b) for a, b in zip(now, rest)):
                # The two parts are the same log, and the view is where they meet.
                del self._others[number]
                self._above = (log + self._above)[-KEEP_ROWS:]
                return []
            del self._others[number]
            self._leave()
            cut = len(log) - min(len(log), len(current))
            self._above, self._rows = log[:cut], log[cut:]
            first = len(self._rows) - size
            links, free = {}, list(range(first, len(self._rows)))
            for j in range(size):
                links[j] = next((i for i in free if normalize(self._rows[i].text) == view[j]), free[0])
                free.remove(links[j])
            return self._advance([(len(self._rows) - 1, size - 1)], links, current)
        return None

    def _burst(self, current):
        """More new lines than the window holds, or all but one or two.

        Only when the image has nothing else in common with the last one: a bad
        reading of the same lines must not count them again.
        """
        old = self.previous
        if 2 * len(current) < len(old) or 2 * sum(map(self.countable, current)) < len(current):
            return None
        size = overlap(old, current, least=1)
        rest = overlap(old, current[1:], least=1)
        if not size and rest < len(old) and normalize(old[-rest - 1]).endswith(' ' + normalize(current[0])):
            size = rest + 1  # of the first message, only its last row is still on screen
        if not size:
            if min(len(old), len(current)) < 4:
                return None  # too few lines to tell
            for shift in range(1 - len(current), len(old)):
                pairs = [(old[shift + j], text) for j, text in enumerate(current) if 0 <= shift + j < len(old)]
                alike = sum(self._same(a, b) for a, b in pairs)
                newest = len(old) - 1 - shift  # it cannot leave the screen from below
                if alike >= 3 and 2 * alike >= len(pairs) and (
                        shift >= 0 or newest < len(current) and self._same(old[-1], current[newest])):
                    return None
            links = {}
        else:
            links = {j: len(old) - size + j for j in range(size)}
        return self._advance([(i, j) for j, i in links.items()], links, current)

    def feed(self, current: list[str], exact=False) -> tuple[list[str], str]:
        """`exact`: every row was read with the letters of the game, without mistakes."""
        self._same = compatible if exact and self._exact else same_line
        self._exact = exact
        self.conflicts, self.corrections = [], []
        current = [x.strip() for x in current if x.strip()]
        if not current:
            return [], 'empty'
        if not self.initialized or not self._rows:
            self.initialized = True
            self._baseline(current)
            return [], 'baseline'
        old = self.previous
        size = overlap(old, current)
        if self._scrolled_back(current, certain=size > 0):
            self._consecutive_uncertain = 0
            return [], 'scrolled-back'
        self._scrolled_to, self._beyond = None, 0
        pairs = ordered_anchors(old, current)
        threshold = 1 if min(len(old), len(current)) <= 3 else max(2, int(min(len(old), len(current)) * 0.30))
        together = max(Counter(i - j for i, j in pairs if i >= j).values(), default=0)  # the log only moves up
        if size >= max(1, together):
            # The end of the last image is at the top of this one, line by line.
            pairs = [(len(old) - size + j, j) for j in range(size)]
        elif len(pairs) < threshold or pairs[-1][0] < len(old) - 5 or self._mistaken(pairs, current):
            fresh, state = self._back_to_known(current), 'returned'
            if fresh is None:
                fresh, state = self._burst(current), 'burst'
            if fresh is not None:
                self._consecutive_uncertain = self._consecutive_unclear = 0
                self.matched_frames += 1
                return fresh, state
            self.uncertain_frames += 1
            self._consecutive_uncertain += 1
            # Preserve the last CONFIRMED frame for two more attempts. One
            # malformed OCR scan should not replace the tracking baseline.
            if self._consecutive_uncertain >= 3:
                self._baseline(current)
                self._consecutive_uncertain = 0
                return [], 'rebaseline-after-loss'
            return [], 'uncertain-no-overlap'
        self._consecutive_uncertain = 0
        links = self._link(pairs, current)
        if self._lost_below(pairs, {}):
            # The same few hits can come twice in a row. The place where every
            # row down to the newest one still follows is the right one.
            whole = whole_scroll(old, current)
            if whole:
                pairs, links = whole, {j: i for i, j in whole}
        if self._consecutive_unclear < 2 and self._lost_below(pairs, links):
            # The newest lines cannot leave the bottom of the log: they were
            # badly separated in this image. Forgetting them would count them twice.
            self._consecutive_unclear += 1
            return [], 'unclear'
        self._consecutive_unclear = 0
        self.matched_frames += 1
        return self._advance(pairs, links, current), 'matched'
