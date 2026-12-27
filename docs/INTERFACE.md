# Interface

`App` (`app.py`) is the only controller. The views only call its public methods and receive a finished `View`.

| File | Responsibility |
| --- | --- |
| `ui/view.py` | Turns the state into text and rows; `LAYOUTS` decides the blocks of Combat by class |
| `ui/main_window.py` | The four pages; only the visible one is refreshed |
| `ui/overlay.py` | The clickable bar and the click-through body under it: place, size, session buttons, covered-area warning |
| `ui/widgets.py`, `ui/theme.py` | Parts and colours. Sizes are pixels at 100%, multiplied by the scale of the screen |
| `personal.py` | The user's numbers, added up as they arrive |
| `alerts.py` | When to warn |
| `preferences.py` | Settings, accepted values and defaults; also converts what the Portuguese versions saved |
| `native.py` | What only exists on Windows; does nothing on other systems |

Rules:

- The 100 ms cycle (`App.poll`) only touches the countdowns. The rest is refreshed when there are new results or once a second.
- Text that wraps uses `wrap_to_width`, with `fill='x'`. Without it, the window may keep resizing itself for ever.
- Click-through belongs to a whole window on Windows, so the overlay is two windows. Its styles go only on the outer window (`wm_frame()`), never on `winfo_id()`.
- The overlay never opens a question over the game: ending and restarting take two clicks instead.
- `attempts` and `percent` of the resists are `None` when the casts are not seen; the page shows "?".

## Reading the windows

`ocr_source.Ink` separates the lines by the shape of the letters; `RowMemory` decides which lines still need reading; `ocr_engine.Engine` talks to `ocr_worker.py`, one process per window with Tesseract loaded, and falls back to `tesseract.exe` if it fails. `reconciler.join_wrapped` joins the messages that the game splits into several lines.
