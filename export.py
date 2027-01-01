"""What the user can take out of the app: the results as CSV, and a technical report."""
from __future__ import annotations
import csv

from reconciler import Reconciler
from windows import TITLES

COLUMNS = ('timestamp_utc_epoch', 'source', 'owner', 'kind', 'amount', 'ability', 'target', 'school', 'inferred_target',
           'raw', 'source_raw', 'target_raw', 'confidence', 'normalized', 'corrections', 'pet', 'attribution', 'window')


def write_csv(path, stats, events, moments, rejected):
    """One session: its results, then what has no amount but helps to check the reading against the game."""
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, COLUMNS, restval='', delimiter=';')
        writer.writeheader()
        for e in events:
            # The same credit as in the ranking, old sessions and pets included.
            owner, pet = stats.attribute_event(e)
            writer.writerow({'timestamp_utc_epoch': e.timestamp, 'owner': owner or '', 'pet': pet or '',
                             **{name: getattr(e, name) for name in COLUMNS if name not in ('timestamp_utc_epoch', 'owner', 'pet')}})
        for m in moments:
            writer.writerow({'timestamp_utc_epoch': m.timestamp, 'source': m.actor, 'kind': m.kind, 'ability': m.ability,
                             'target': m.target, 'raw': m.raw, 'confidence': m.certainty, 'window': m.window})
        for _, at, line, reason, window in rejected:
            writer.writerow({'timestamp_utc_epoch': at, 'kind': 'unread', 'raw': line, 'confidence': reason, 'window': window})


def read_by(windows: dict) -> dict:
    """How much of each window was read with the letters of the game, since the reading started."""
    return {TITLES[window]: dict(zip(('letters', 'tesseract', 'size'), counts)) for window, counts in windows.items()}


def report(tracker, totals: dict, version: str, windows: dict, regions: dict) -> dict:
    """Everything that helps to find why something was not counted. Saved only when the user asks."""
    health, stats = tracker.health, tracker.stats
    return {
        'version': version, 'ocr_strategy': 'letters of the game, then Tesseract', 'read_by': read_by(windows), 'totals': totals,
        'metrics': {'screenshots': health.frames, 'ocr_calls': health.ocr_calls, 'dropped': health.dropped_frames,
                    'uncertain': tracker.reconciler.uncertain_frames},
        'rereads_ignored': tracker.reconciler.rereads_ignored,
        'errors': {'count': health.error_count, 'last': health.last_error},
        'parser_counts': dict(health.outcomes),
        'rejected_lines': [{'timestamp': at, 'line': line, 'reason': reason, 'window': window}
                           for _, at, line, reason, window in stats.rejected()],
        'moments': [{k: v for k, v in vars(m).items() if k != 'alternatives'} for m in stats.moments()],
        'windows': regions,
        'party_window': {name: getattr(tracker.party_reconciler, name) for name in Reconciler.COUNTERS},
        'parser_rejected_samples': list(health.samples), 'frames': list(health.readings)}


def details(tracker, windows: dict, state: str, session) -> str:
    """The same in short, for the technical part of Settings."""
    health, stats = tracker.health, tracker.stats
    parts = [f'{TITLES[window]} {letters} of {letters + tesseract} (size {size:.2f})' if size else
             f'{TITLES[window]} none of {tesseract}' for window, (letters, tesseract, size) in sorted(windows.items())]
    return (f'Events: {stats.event_count} | Captures: {health.frames} | Readings: {health.ocr_calls} | '
            f'Unchanged: {health.skipped_unchanged}\n'
            f'Reading mean/p95: {health.avg_ocr_ms:.0f}/{health.p95_ms:.0f} ms | '
            f'Capture: {health.avg_capture_ms:.1f} ms | Preparation: {health.avg_preparation_ms:.1f} ms\n'
            f'Rows read with the letters of the game: {", ".join(parts) or "not started"}\n'
            f'Lost continuity: {tracker.reconciler.uncertain_frames}, party {tracker.party_reconciler.uncertain_frames} | '
            f'Queue: {health.pending_frames} | Captures dropped: {health.dropped_frames} | '
            f'Wait in queue: {health.queue_wait_ms:.0f} ms\n'
            f'Interpret and save: {health.avg_parse_ms:.1f} ms | State: {state} | '
            f'Delay to the screen: {health.last_frame_age_ms:.0f} ms\n'
            f'Outcomes: {dict(health.outcomes)}\n'
            f'Rereadings ignored: {tracker.reconciler.rereads_ignored} | Contained errors: {health.error_count}'
            f'{" | Last: " + health.last_error[:120] if health.last_error else ""}\n'
            f'Session: {session}\n'
            f'Combat lines not recognised: {len(stats.invalid)}\n'
            + '\n'.join('  ? ' + line[:135] for line in [*stats.invalid[-3:], *list(tracker.unread_lines)[-5:]]))
