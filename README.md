# M&M Companion

Damage, healing, timers and party DPS for **Monsters & Memories**, in a small bar over the game. For Windows 10 and 11.

It reads the combat chat from the screen. It does not touch the files or the memory of the game.

## Install

1. Download [**MnM_Companion_Setup.exe**](https://github.com/ifeelcoelh0/MnM-APP/releases/latest/download/MnM_Companion_Setup.exe) and open it.
2. If Windows shows "Windows protected your PC", choose **More info → Run anyway**. It appears because the app is not signed.

Nothing else is needed. When there is a new version, the app says so as it opens and **Update** installs it; your sessions and settings stay.

## Get started

The app guides you the first time you open it:

1. Write the name of your character and choose your class.
2. In the game, set up a chat window for yourself and, if you want, one for the party. In **Settings > Chat Settings > Chat Filters**, choose each window and turn on what **Show filters** lists in the app. Use a black background and leave room for about 12 lines.
3. In the app, press **Choose area** and drag a box around the text of each window.
4. Press **Start tracking** and play.

Play in a window or borderless window: in full screen the bar may not appear.

## The bar over the game

- Drag it anywhere except over the chat windows.
- **−** and **+** show less or more. **Ctrl+Alt+O** does the same.
- Pause, end the session (■) or start a new one (↻). Ending takes a second click, and the session is always saved.
- Right-click it to change what the ranking shows.

## Good to know

- Only what happens after you start counts.
- "Estimated" timers use the usual duration of the ability; the game does not confirm when they end.
- Something wrong? **Settings → Help → Save report...** makes a file you can send to whoever helps you. It has the text of your combat chat.

## Credits

A fan project, not connected to the makers of the game.

- Ability data: The Games Wiki, [CC BY-NC-SA 4.0](abilities/DATA_LICENCE.md), no commercial use.
- Reader of the game letters: adapted from Battleglass, with its author's permission.
- Fonts: changed copies of Jersey 10 and Jacquard 12, under the [SIL Open Font Licence](fonts/README.md).

## Development

- Python 3.12: `pip install -r requirements.txt` and `python app.py`. The data then stays in `data/`, beside the code.
- Reader of the game's letters, optional: `cargo build --release` in `letters/`. Without it, Tesseract reads everything.
- Tests: `python -m unittest discover -s tests`.
- Installer: `python3 build/build_windows.py`, on Linux. On GitHub, the **Windows** action builds it and tries it; to publish a version, change `APP_VERSION` and press **Run workflow** in **Actions → Windows**.
