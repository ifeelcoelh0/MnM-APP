"""Takes the images and reads them, in threads. No interface and no counting here.

Everything found goes to `messages`, in order; the last item of each one is the
`generation` it belongs to, so that what a stopped reading still says is ignored.
"""
from __future__ import annotations
import queue
import threading
import time

from game_frames import Frames, PartyList
from letters import Letters
from ocr_engine import Engine
from ocr_source import OCR_TIMEOUT_S, FrameChangeDetector, OCRReader
from windows import COMBINED, TARGET

MAX_REREADS, REREAD_EVERY_S = 8, 0.5  # of a screen that stopped changing
MAX_OCR_FAILURES = 5       # consecutive; one bad scan must not end the session
MAX_CAPTURE_FAILURES = 20  # about 10 s, e.g. lock screen or resolution change
TARGET_EVERY_S, MEMBERS_EVERY_S = 0.25, 2.0


def grab(capture, region):
    from PIL import Image
    shot = capture.grab(region)
    return Image.frombytes('RGB', shot.size, shot.bgra, 'raw', 'BGRX')


def look_at(kind: str, region: dict, executable: str):
    """What can be read in the target or the party list now."""
    from mss import mss
    engine = Engine(executable, OCR_TIMEOUT_S)
    try:
        with mss() as capture:
            image = grab(capture, region)
        frames = Frames(kind, engine)
        if kind == TARGET:
            return frames.target(image)
        found = PartyList()
        for _ in range(9):  # a few names are read at a time
            found = frames.members(image)
        return found
    finally:
        engine.close()


class Capture:
    """One capture and one OCR thread per chat window, so a burst in the party
    window never delays the personal one. Within a window, order is kept."""
    def __init__(self):
        self.messages: queue.Queue = queue.Queue()
        self.generation = 0
        self.running: set[str] = set()  # chat windows whose reading has not ended
        self.recorder = None
        self.read_by = {}  # window: rows read with the letters of the game, rows by Tesseract, size of the text
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._queues: list[queue.Queue] = []

    def start(self, regions: dict[str, dict], frame_regions: dict[str, dict], executable: str, legible):
        """After `stop`. `legible`: whether a row of text is understood."""
        self._stop = threading.Event()
        for window, region in regions.items():
            # Keep OCR close to live capture instead of processing a long stale queue.
            # Any overflow is observable; skipped screenshots are not equated with lost attacks.
            frames = queue.Queue(maxsize=3)
            self._queues.append(frames)
            self.running.add(window)
            self._threads += [
                threading.Thread(target=self.capture_loop, daemon=True,
                                 args=(self._stop, self.generation, dict(region), frames, window)),
                threading.Thread(target=self.ocr_loop, daemon=True,
                                 args=(self._stop, self.generation, executable, frames, legible, window))]
        if frame_regions:
            self._threads.append(threading.Thread(target=self.frames_loop, daemon=True, args=(
                self._stop, self.generation, executable, {k: dict(r) for k, r in frame_regions.items()})))
        for thread in self._threads:
            thread.start()

    def ask_to_stop(self):
        self._stop.set()

    def stop(self, finish) -> int | None:
        """Images left unread, or None while a thread is still busy.

        `finish` gets the readings that were completed and not used yet."""
        self._stop.set()
        for thread in self._threads:
            if thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=OCR_TIMEOUT_S + 2)
        if any(t.is_alive() for t in self._threads):
            return None
        while True:
            try:
                item = self.messages.get_nowait()
            except queue.Empty:
                break
            if item[-1] == self.generation and item[0] == 'scan':
                finish(item)
        # Normally empty: the OCR thread finishes its queue before stopping.
        left = sum(frames.qsize() for frames in self._queues)
        self._queues, self._threads = [], []
        self.running.clear()
        self.generation += 1
        self.stop_recording()
        return left

    def record_with(self, recorder):
        self.stop_recording()
        self.recorder = recorder

    def stop_recording(self):
        if self.recorder:
            self.recorder.close()
            self.recorder = None

    def capture_loop(self, stop, generation, region, frames, window=COMBINED):
        """Capture independently of Tesseract, preserving changed frames in order.

        The 8 Hz capture does not mean OCR can process 8 images/sec. Overflow
        is reported explicitly; it must not silently invent event completeness.
        """
        try:
            from mss import mss
            detector = FrameChangeDetector()
            failures = 0
            while not stop.is_set():
                try:
                    # A new MSS handle after each failure: screen handles become
                    # invalid after a lock screen or a resolution change.
                    with mss() as capture:
                        while not stop.is_set():
                            start = time.perf_counter()
                            image = grab(capture, region)
                            failures = 0
                            capture_ms = (time.perf_counter() - start) * 1000
                            self.queue_frame(image, capture_ms, detector, frames, generation, window)
                            stop.wait(max(0.02, 0.125 - (time.perf_counter() - start)))
                except Exception as exc:
                    failures += 1
                    if failures >= MAX_CAPTURE_FAILURES:
                        raise
                    if failures == 1:
                        self.messages.put(('worker_warning', 'Screen capture failed', exc, generation))
                    stop.wait(0.5)
        except Exception as exc:
            self.messages.put(('error', f'Capture: {exc}', generation))

    def queue_frame(self, image, capture_ms, detector, frames, generation, window=COMBINED):
        changed = detector.check(image)
        dropped = 0
        # A line that stops moving would be read only once. More looks at the same
        # screen, spaced out, let it be confirmed or corrected. They cost nothing
        # once every row is confirmed.
        now = time.perf_counter()
        if changed:
            detector.rereads, detector.reread_at = MAX_REREADS, now + REREAD_EVERY_S
        again = not changed and detector.rereads > 0 and now >= detector.reread_at and frames.empty()
        if again:
            detector.rereads -= 1
            detector.reread_at = now + REREAD_EVERY_S
        if changed or again:
            item = image, time.time(), changed, time.perf_counter()
            try:
                frames.put_nowait(item)
            except queue.Full:
                # Prefer the most recent visual states, but report the lost one.
                try:
                    frames.get_nowait()
                    dropped = 1
                except queue.Empty:
                    pass  # the OCR thread has just made room
                frames.put_nowait(item)
        self.messages.put(('capture', changed, capture_ms, dropped, frames.qsize(), window, generation))

    def ocr_loop(self, stop, generation, executable, frames, legible, window=COMBINED):
        """Single OCR consumer per window, so frames are interpreted in capture order."""
        reader = None
        try:
            reader = OCRReader(executable, legible, Letters())
            failures = 0
            # After a stop, finish the last screenshots already taken: they hold
            # the final attacks before the pause.
            while not (stop.is_set() and frames.empty()):
                try:
                    image, timestamp, changed, queued_at = frames.get(timeout=0.2)
                except queue.Empty:
                    continue
                wait_ms = (time.perf_counter() - queued_at) * 1000
                try:
                    result = reader.scan(image)
                except Exception as exc:
                    failures += 1
                    if failures >= MAX_OCR_FAILURES:
                        raise
                    if stop.is_set():
                        break  # do not make a pause wait for a hung Tesseract
                    self.messages.put(('worker_warning', 'A reading failed', exc, generation))
                    continue
                failures = 0
                if reader.memory.whole:
                    # Rows cannot be told apart, so every look costs a full reading:
                    # rest as long as it took and go on with the latest screenshot.
                    stop.wait(min(2.0, result.tesseract_ms / 1000))
                    skipped = 0
                    while frames.qsize() > 1:
                        frames.get_nowait()
                        skipped += 1
                    if skipped:
                        self.messages.put(('skipped', skipped, generation))
                recorder = self.recorder
                if recorder:
                    recorder.add(window, timestamp, image if changed else None, result.lines)
                if result.lines is None:
                    self.messages.put(('unchanged', window, generation))
                    continue
                self.read_by[window] = reader.memory.read_by
                self.messages.put(('scan', result, timestamp, wait_ms, window, generation))
        except Exception as exc:
            self.messages.put(('error', f'OCR: {exc}', generation))
        finally:
            if reader is not None:
                reader.close()
            self.messages.put(('stopped', window, generation))

    def frames_loop(self, stop, generation, executable, regions):
        """The target and the party list. They are an extra: a failure here never stops the counting."""
        engine = Engine(executable, OCR_TIMEOUT_S)
        frames, due, failures = {kind: Frames(kind, engine) for kind in regions}, dict.fromkeys(regions, 0.0), 0
        try:
            from mss import mss
            while not stop.is_set() and failures < MAX_CAPTURE_FAILURES:
                try:
                    with mss() as capture:
                        while not stop.is_set():
                            for kind, region in regions.items():
                                if time.monotonic() < due[kind]:
                                    continue
                                due[kind] = time.monotonic() + (TARGET_EVERY_S if kind == TARGET else MEMBERS_EVERY_S)
                                at, image = time.time(), grab(capture, region)
                                found = frames[kind].target(image) if kind == TARGET else frames[kind].members(image)
                                self.messages.put((kind, found, at, generation))
                            failures = 0
                            stop.wait(0.05 if TARGET in regions else 0.25)
                except Exception as exc:
                    failures += 1
                    if failures in (1, MAX_CAPTURE_FAILURES):
                        self.messages.put(('worker_warning', 'Target or party list not read', exc, generation))
                    stop.wait(0.5)
        except Exception as exc:
            self.messages.put(('worker_warning', 'Target or party list not read', exc, generation))
        finally:
            engine.close()
