# M&M Companion

An **experimental** app for Windows 10/11. It reads the text of the Monsters & Memories combat windows from the screen (OCR) and shows your numbers, your timers and how the DPS of the party compares. It only reads the pixels of the areas you choose; it does not access the game's files or memory.

A fan project, not connected to the makers of the game. The formats of some messages are still guesses. See `VALIDATION.md`.

## Install

1. Download **MnM_Companion_Setup.exe** from the [latest version](https://github.com/ifeelcoelh0/MnM-APP/releases/latest).
2. Open it. If Windows shows "Windows protected your PC", choose **More info → Run anyway**: the app has no paid signature.
3. The first time it opens, choose whether to bring the history of an old version. Close that version first.

You do not need to install Python or Tesseract.

## Update

When there is a new version, an **Update** button appears in the menu. You can also look for one in **Settings → Updates**. The app closes, updates and opens again.

Your history and settings are in `%LOCALAPPDATA%\MnM Companion\data`. Neither updating nor uninstalling deletes them.

## First use

1. **Group**: write the name of your character, choose the class, and add the party and its pets. You can also leave the party to the app: while it reads, a bar at the top suggests who is in it, their classes and pets, and one click adds them.
2. **Settings → Game windows**: choose the area of the personal window and of the party window. Include only the text, without the scroll bar.
3. **Test the reading**: check that the text matches the image.
4. **Start reading**. Text that was already on screen does not count. The overlay appears.

The game must run in a window or in a borderless window. In exclusive full screen the overlay may not appear.

## Overlay

A small bar that you can always click. Everything under it lets your clicks through to the game.

- **Move**: drag the bar. Do not place the overlay over a reading area; the bar warns you if you do.
- **− and +**: minimized (your DPS, the time of the fight and the next timer to end), normal (timers and party) or expanded (also your damage by ability, misses, resists and healing). Ctrl+Alt+O goes through the three.
- **Pause / resume** the reading.
- **End session** (■) and **restart** (↻) ask for a second click and always save the session in the history. Restart opens another one at once.
- Right-click the bar to choose the metric of the ranking, open the settings or hide the overlay.

## Pages

| Page | What it has |
| --- | --- |
| **Combat** | DPS, healing, damage taken, timers, resists, damage by attack and party ranking. The order depends on the class |
| **Group** | Character, party, classes, pets and correction of the current session |
| **Sessions** | Current and saved sessions; **Export as CSV** exports the one selected |
| **Settings** | Areas, overlay, alerts, counting, shortcuts, abilities and diagnostic |

## What counts from each window

- **Personal**: your damage and that of your pets, the damage you take, all healing, misses, resists and timers.
- **Party**: the damage dealt and taken by the other players.
- The information window (XP, loot, coin) is not read yet.

## Timers

They start when the game shows the message of the effect, or by hand in **Combat → Start by hand**. "Estimated" means that the duration comes from the ability list and the game does not confirm the end. Timers are lost when the app closes.

## Fonts

The two pixel fonts are changed copies of Jersey 10 and Jacquard 12, under the SIL Open Font Licence. Details in `fonts/README.md`.

## Letters of the game

The reader in `letters/` is adapted from Battleglass, with its author's permission.

## Ability list

18 classes, with community data. It may have mistakes or be out of date, and many abilities have no duration. **Settings → Abilities → Import** takes CSV or JSON; there is an example in `abilities/import_example.csv`. The licence (CC BY-NC-SA 4.0, no commercial use) is in `abilities/DATA_LICENCE.md` and must travel with the data.

## If something goes wrong

Export the diagnostic in **Settings → Diagnostic**: it includes the lines the app did not recognise. Errors are recorded in `%LOCALAPPDATA%\MnM Companion\data\logs\app.log`.

## Development

- Python 3.12: `pip install -r requirements.txt` and `python app.py`. The data then stays in `data/`, beside the code.
- Reader of the game's letters, optional: `cargo build --release` in `letters/`. Without it, Tesseract reads everything.
- Tests: `python -m unittest discover -s tests`.
- Installer: `python3 build/build_windows.py`, on Linux. On GitHub, the **Windows** action builds it and tries it; to publish a version, change `APP_VERSION` and press **Run workflow** in **Actions → Windows**.
