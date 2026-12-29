# Architecture of v0.8.2: invariants and decisions

## A single flow of data

```text
MSS (pixels of the saved area)
  → FrameChangeDetector → queue of snapshots (3, observable overflow)
  → OCRReader (Tesseract, automatic scale, whole area)
  → Reconciler.feed (confirmed new lines, or uncertain continuity)
  → interpret_line (contextual combat + AbilityBook + PartyConfig)
  → immutable Event + provenance → PartyStats / SQLite
  → attribute_event (same attribution for ranking, pets, CSV)
  → overlay and diagnostic
```

`combat_context.py` does **not** use remote AI. It is a deterministic, contextual interpreter: it downloads no models, needs no internet and infers no numbers. A real-time LLM would add latency and events that are plausible but false.

## Reliability invariants

1. **Never guess numbers.** Only amounts that are explicitly legible enter the statistics. Symbols or letters in place of digits cause a rejection.
2. **Limit authorship to the configured party and pets.** The list of friends is not a list of authorised sources.
3. **Keep the evidence.** `Event.raw` and `source_raw`/`target_raw` keep the observed OCR. `normalized` and `corrections` explain the interpretation.
4. **Ability ≠ damage.** A doubtful rank may stay in the report as `uncertain_ability` without excluding an event whose author, kind and amount are clear enough.
5. **Do not merge valid ranks.** `II` and `III` are different. A wrong variant (`Dll`) is only converted when a single rank of the same family is known; otherwise it stays uncertain.
6. **One attribution for everything.** `PartyStats.attribute_event()` interprets the provenance for the engine and the exports, so the CSV never differs from the ranking.
7. **Do not count unverified scroll lines.** The partial path `feed_delta` is *fail-closed*: it returns no lines and keeps the baseline. Improving it depends on real tracking per line and on specific tests for identical repeated attacks.
8. **A line is new only below the newest one.** `Reconciler` keeps the lines that left the screen (300 per window, and the last 4 other tabs or stretches). A view found higher in that log is *scrolled-back* and counts nothing. A view with nothing in common is a *burst* and counts, unless it looks like a bad reading of the same lines or most of it is not combat. Its limit: the first look at another tab with combat lines cannot be told from a burst.
9. **Suggest, never add.** `PartyFinder` reads the lines of unknown names and asks. Only the spelling of a pet, or the capitals of a name, change without a question, after 10 equal readings in which the configured spelling never appeared.
10. **Keep old sessions.** SQLite backups come before a reset; interface, library and metadata are separate from the counting.

## Reading states and diagnostic

- `accepted`: one or more events recognised.
- `noncombat`: messages without a combat amount, casts, misses, etc.
- `unconfigured_actor`: a plausible damage line whose author is not a configured member or pet; it may be an NPC or another player.
- `syntax`: there are numeric signs of damage, but the full grammar was not validated.
- `numeric_or_syntax`: amount or structure not good enough to count without inventing digits.
- `unattributed`: valid numeric damage without a safe target or author.

In the CSV the extra fields are `confidence`, `normalized` and `corrections`; `confidence` is currently `confirmed`, `corrected` or `uncertain_ability`. **This value is qualitative, not a calibrated probability**.

## Ability catalogue

`AbilityBook` is a local index of legible names by character. It learns during the session and saves `data/abilities.json` on pauses, on session changes and periodically. Names with illegible ranks are not learned as canonical; they may still be accepted as damage events with an unconfirmed ability. The catalogue changes neither the author nor the amount.

## Persistence

The columns `confidence`, `normalized` and `corrections` are added automatically to an existing SQLite database, without deleting old events. Older data appears with default values. `SessionClock` uses `data/current_session.meta.json` and recovers the pauses; when an old session has no metadata, the app marks a pause from the last stored event, so that the hours it was closed do not count.

## Performance and limits

The queue of 3 frames prevents huge delays in processing old screenshots, but drops intermediate frames under load. It trades latency for continuity, and the counter of dropped captures shows it. There was no verified algorithm for tracking lines by position that allowed safe partial OCR in this version, so production used **full OCR**.

## Validation

- Tests of the parser, SQLite, identity, interface on a virtual screen, backup, pauses, ambiguous names and OCR.
- Regression of the 225 numeric lines seen in the v0.7 diagnostic.
- Replay of **only** the decisions kept in the v0.8 diagnostic of the session of 21 October: 1,884 lines examined, of which 55 previously rejected are now recognised (with Jumel outside the configured party). None of the 1,063 events accepted before in that sample stopped being recognised or changed author, kind or amount. The results are **only a comparison of the parser**: deduplication was not run again, and the 55 readings may not be 55 different attacks.
- Windows, Tesseract and Monsters & Memories running for real had not been validated in this version.
