# Architecture

```text
capture.py   one pair of threads per chat window: screenshot, what changed, text (ocr_source, letters, ocr_engine)
   ↓ queue, ten times a second, to the thread of the interface
tracker.py   which lines are new (reconciler) → what each one says (engine.interpret_line, moments)
   ↓         → results in SQLite (engine.PartyStats), personal numbers, timers, target
app.py       the session: start, pause, end, areas, settings
   ↓
ui/          only shows; see INTERFACE.md
```

| File | Responsibility |
| --- | --- |
| `app.py` | Joins the parts and runs the session. The only controller |
| `capture.py` | Images and reading, in threads. Knows nothing about combat |
| `tracker.py` | From lines to results. No threads, no interface |
| `group.py` | The party. Every change, by hand or from the game, goes through `Group.change` |
| `health.py` | Counters, delays and contained errors |
| `export.py` | CSV and report |

## Rules that must hold

1. **Never guess numbers.** Only amounts that can be read count.
2. **Only the configured party and its pets** are credited. The other lines are kept, so that they can be recovered if the player joins.
3. **Keep the evidence.** Each event keeps the text that was read and what was corrected in it.
4. **One attribution.** `PartyStats.attribute_event` decides the owner for the ranking, the pets and the CSV.
5. **A line is new only below the newest one.** A view higher in the log counts nothing; a view with nothing in common is a burst and counts, unless it looks misread.
6. **Nothing is cleared before it is saved.** A session is archived first; if anything cannot be written, it stays open.
7. **The choices of the user win** over what the app works out.
