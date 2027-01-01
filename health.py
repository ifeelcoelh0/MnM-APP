"""How well the reading goes: counters, delays and contained errors. No interface."""
from __future__ import annotations
from collections import Counter, deque
import logging
import time

from reconciler import Reconciler

log = logging.getLogger('mnm')
# States of a Reconciler after which some lines may have passed unseen.
LOST = 'uncertain-no-overlap', 'rebaseline-after-loss'


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


class Health:
    # Stored inside the session database, archive included.
    METRICS = ('frames', 'ocr_calls', 'skipped_unchanged', 'dropped_frames',
               'avg_ocr_ms', 'avg_capture_ms', 'avg_preparation_ms', 'avg_parse_ms', 'queue_wait_ms', 'error_count')

    def __init__(self):
        self.ocr_samples: deque[float] = deque(maxlen=300)
        self.outcomes = Counter()  # of the lines
        self.samples = deque(maxlen=150)  # lines not counted, with the reason
        self.readings = deque(maxlen=500)  # the last ones in full, only for a report the user asks for
        self.last_ocr_wall = None
        self.last_reconcile_state = 'baseline'
        self.windows: dict[str, dict] = {}
        self.clear()

    def clear(self):
        """A new session."""
        self.frames = self.ocr_calls = self.skipped_unchanged = self.dropped_frames = 0
        self.avg_ocr_ms = self.avg_capture_ms = self.avg_preparation_ms = self.avg_parse_ms = 0.0
        self.queue_wait_ms = self.last_frame_age_ms = 0.0
        self.pending_frames = self.error_count = 0
        self.last_drop_at, self.last_error = None, ''
        for kept in (self.ocr_samples, self.outcomes, self.samples, self.readings):
            kept.clear()

    def start(self):
        """The reading starts or goes on."""
        self.windows = {}
        self.last_ocr_wall, self.last_reconcile_state = None, 'baseline'

    def note_error(self, what: str, exc: BaseException):
        """Log and count a contained failure; repeated ones are logged once."""
        self.error_count += 1
        message = f'{what}: {type(exc).__name__}: {exc}'
        if message != self.last_error:
            log.error(message, exc_info=(type(exc), exc, exc.__traceback__))
        self.last_error = message

    def note(self, window, **values):
        """With two windows the indicators show the worse of them."""
        self.windows.setdefault(window, {}).update(values)
        both = self.windows.values()
        for name in values:
            seen = [h[name] for h in both if name in h]
            if name == 'last_reconcile_state':
                worse = next((v for v in seen if v.startswith(('uncertain', 'rebaseline', 'scrolled'))), values[name])
            else:
                worse = min(seen) if name == 'last_ocr_wall' else max(seen)
            setattr(self, name, worse)

    def drop(self, images: int):
        if images:
            self.dropped_frames += images
            self.last_drop_at = time.time()

    def captured(self, window, changed, capture_ms, dropped, pending):
        self.frames += 1
        self.drop(dropped)
        self.note(window, pending_frames=pending)
        self.avg_capture_ms += (capture_ms - self.avg_capture_ms) / self.frames
        if not changed:
            self.skipped_unchanged += 1
            if pending == 0 and self.last_ocr_wall:
                self.note(window, last_ocr_wall=time.time())  # nothing new on screen is not stale data

    def unchanged(self, window):
        self.note(window, last_ocr_wall=time.time(), last_frame_age_ms=0.0)

    def read(self, window, scan, timestamp, wait_ms):
        """One more reading, before it is interpreted."""
        self.queue_wait_ms += (wait_ms - self.queue_wait_ms) / (self.ocr_calls + 1)
        self.note(window, last_frame_age_ms=max(0.0, (time.time() - timestamp) * 1000), last_ocr_wall=time.time())
        self.ocr_calls += 1
        self.avg_ocr_ms += (scan.tesseract_ms - self.avg_ocr_ms) / self.ocr_calls
        self.avg_preparation_ms += (scan.preparation_ms - self.avg_preparation_ms) / self.ocr_calls
        self.ocr_samples.append(scan.tesseract_ms)

    def interpreted(self, duration_ms):
        self.avg_parse_ms += (duration_ms - self.avg_parse_ms) / self.ocr_calls

    def quality(self) -> tuple[str, bool]:
        """While reading: what to tell the user about it, and whether all is well."""
        if self.last_drop_at is not None and time.time() - self.last_drop_at < 5:
            return 'Some lines may be missing', False
        if self.pending_frames >= 3 or self.last_frame_age_ms > 3500:
            return 'Running behind', False
        if self.last_ocr_wall and time.time() - self.last_ocr_wall > 2.5:
            return 'Running behind', False
        if self.last_reconcile_state in LOST:
            return 'Some lines may be missing', False
        if self.last_reconcile_state == 'scrolled-back':
            return 'The chat is scrolled up', False
        return 'Tracking', True

    def of_window(self, window) -> tuple[str, bool]:
        """Short state of one window while reading."""
        health = self.windows.get(window, {})
        seen, state = health.get('last_ocr_wall'), health.get('last_reconcile_state')
        if seen is None:
            return 'Starting', True
        if health.get('pending_frames', 0) >= 3 or time.time() - seen > 2.5:
            return 'Behind', False
        if state in LOST:
            return 'Catching up', False
        if state == 'scrolled-back':
            return 'Scrolled up', False
        return 'Tracking', True

    @property
    def p95_ms(self) -> float:
        samples = sorted(self.ocr_samples)
        return samples[min(len(samples) - 1, int(len(samples) * 0.95))] if samples else 0

    def to_dict(self, personal: Reconciler, party: Reconciler) -> dict:
        return {**{name: getattr(self, name) for name in self.METRICS},
                **{name: getattr(personal, name) for name in Reconciler.COUNTERS},
                'party_window': {name: getattr(party, name) for name in Reconciler.COUNTERS},
                'parser_counts': dict(self.outcomes), 'ocr_samples_ms': [round(v, 1) for v in self.ocr_samples]}

    def load(self, stored, personal: Reconciler, party: Reconciler):
        """Continue the counters of the recovered session."""
        if not isinstance(stored, dict):
            return
        for owner, names, values in ((self, self.METRICS, stored), (personal, Reconciler.COUNTERS, stored),
                                     (party, Reconciler.COUNTERS, stored.get('party_window'))):
            for name in names:
                if isinstance(values, dict) and _number(values.get(name)):
                    setattr(owner, name, values[name])
        counts, samples = stored.get('parser_counts'), stored.get('ocr_samples_ms')
        if isinstance(counts, dict):
            self.outcomes.update({k: v for k, v in counts.items() if isinstance(v, int)})
        if isinstance(samples, list):
            self.ocr_samples.extend(v for v in samples if _number(v))
