# Interface

`App` (`app.py`) is the only controller. The views only call its public methods, or those of `app.group`, and receive a finished `View`. The other parts are in [ARCHITECTURE.md](ARCHITECTURE.md).

| File | Responsibility |
| --- | --- |
| `ui/view.py` | Turns the state into text and rows; `LAYOUTS` decides the blocks of Combat by class |
| `ui/main_window.py` | The four pages and the first steps; only the visible one is refreshed |
| `ui/start_screen.py` | What opens first, over the main window: go on or update |
| `ui/overlay.py` | The clickable bar and the click-through body under it: place, size, session buttons, covered-area warning |
| `ui/area_picker.py` | The box dragged on the screen around what to read |
| `ui/widgets.py`, `ui/theme.py` | Parts and colours. Sizes are pixels at 100%, multiplied by the scale of the screen |
| `ui/ornaments.py` | Frames, rules, bar segments, the castle and the app icon, all drawn by code |
| `fonts/` | The two pixel fonts; `native.add_fonts` loads them only for the app |
| `personal.py` | The user's numbers, added up as they arrive |
| `party_finder.py` | Who seems to be in the party, their classes, pets and spelling. It only suggests; `group.py` changes the party |
| `game_frames.py` | Reads the target and party frames of the game, in areas the user may choose |
| `targets.py`, `durations.py` | The enemy being fought; debuff durations learned from the chat |
| `ui/icons.py`, `ui/class_picker.py` | The small drawings, as text; the class list that shows them |
| `alerts.py` | When to warn |
| `preferences.py` | Settings, accepted values and defaults; also converts what the Portuguese versions saved |
| `native.py` | What only exists on Windows; does nothing on other systems |

Look:

- Blackletter only in titles (`widgets.title`). Everything that is read during a fight uses `theme.font`.
- Decoration stays in the margins and never goes behind text. It is drawn again only when a size changes.
- The fonts are sharpest at whole multiples of their grid, so `theme.font` prefers those sizes. They have one weight: emphasis is a colour, not bold.

Texts are for players: what to do and what they get, never how the app works inside. Technical figures appear only with **Technical details** on, in the advanced settings.

Rules:

- The 100 ms cycle (`App.poll`) only touches the countdowns. The rest is refreshed when there are new results or once a second.
- Text that wraps uses `wrap_to_width`, with `fill='x'`. Without it, the window may keep resizing itself for ever.
- Click-through belongs to a whole window on Windows, so the overlay is two windows. Its styles go only on the outer window (`wm_frame()`), never on `winfo_id()`.
- The overlay never opens a question over the game: ending and restarting take two clicks instead.
- `attempts` and `percent` of the resists are `None` when the casts are not seen; the page shows "–".

## Reading the windows

`ocr_source.Ink` separates the lines by the shape of the letters; `RowMemory` decides which lines still need reading; `letters.Letters` reads them with the program in `letters/`, one per window, and leaves the rest to Tesseract; `ocr_engine.Engine` talks to `ocr_worker.py`, one process per window with Tesseract loaded, and falls back to `tesseract.exe` if it fails. `reconciler.join_wrapped` joins the messages that the game splits into several lines.
