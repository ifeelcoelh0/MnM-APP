# History of M&M Companion (formerly M&M Party Meter)

## v0.9.0-beta18: Debuffs that count down

- **Kinetic Siphon, Kinetic Adherence and Arcane Frailty** count down from the first time: 60, 5 and 15 seconds.
- "Movements begin to slow" is now shown as Kinetic Siphon. It was taken for Kinetic Adherence, whose end never matched, so the countdown never came.
- An effect that repeats by itself renews its timer, instead of looking like a second enemy with the same name.
- Other unknown durations are learned after three uses that agree, and an enemy that died no longer spoils them.

## v0.9.0-beta17: Tidied up inside

Nothing new to learn: the same features, with these problems fixed.

- **Resists** covers the whole session. In long ones, the oldest resists used to leave the table.
- The name you are writing in Group is no longer replaced when somebody joins or leaves the party.
- If part of a session cannot be saved, the session stays open. Before, that part could end up in the next one.
- Less of a pause when a player joins in a long session, and none when you choose a class.
- DPS of the last seconds is right just after earlier results of a player are included.

## v0.9.0-beta16: Party members in another zone

- Members in another zone, whose frame is dark and shows no class, now join your group and stay in it.
- A player or merchant you select is no longer shown as an enemy in the overlay, and does not join your group when the area also covers the target.

## v0.9.0-beta15: Your party fills itself in

- With the **Party list** area chosen, your group follows the party in the game: players are added with their class, and taken out when they leave. Nothing to write or confirm. What you add or remove by hand is respected.
- Pets shown under their owner in the party list are added too, once they appear in the chat.
- Works with the party in a row or in a column, and nobody leaves the group for having low health.
- Choosing or removing the Target or Party list area no longer pauses the tracking, and Settings shows what is being read there.

## v0.9.0-beta14: The enemy you are fighting

- The overlay shows the enemy you are fighting and your debuffs on it, each with a symbol, its time and a bar. Mezzes on other enemies stay below.
- **Target and party (optional)** in the guide and in Settings: choose where the game shows your target and your party. The app then knows the enemy you selected, tells apart two with the same name when their health differs, and takes the names and classes of your party from the game. Without these areas everything works as before.
- When the duration of a debuff is not known, the app learns it from your chat after a few uses.
- Each class has its own icon in the lists.
- The guide is always at hand: in the side menu and on the start screen.

## v0.9.0-beta13: A start screen

- The app opens on a start screen: go on, or install the new version when there is one. Going on never waits for the internet.
- The guide says where the chat filters are in the game, and its list now includes the hits of the pets of other players.

## v0.9.0-beta12: Easier to start, simpler to read

- **Get started** opens the first time: your character, your chat windows and the filters to turn on in the game.
- Texts say what to do and what you get. Technical figures are out of the way.
- **Settings** has a **Help** section with the setup guide, problem reports and updates. Ability import, recordings, Tesseract and technical details are under **Show advanced settings**.
- Reading, counting and saved sessions are the same as before.

## v0.9.0-beta11: No more swapped amounts

- When several hits came at once, a new hit could take the amount of a similar one that was in the same place before. The app now reads a few of the known lines again each time the log moves, to be sure that they are the same.
- Lines read with the letters of the game are exact, so two different amounts are always two hits, and small ones are no longer marked as unusual.
- Correcting the capitals of a name also corrects it in the results already read.
- The session file now says how its lines were read.

## v0.9.0-beta10: Read with the letters of the game

- Lines are read by comparing them with the letters of the game itself, pixel by pixel. A line that this cannot explain in full goes to Tesseract, as before. It needs a black chat background and text that is not very small.
- Two to six times quicker to read, and names, commas and ranks come out exact.
- The size of the text is found by itself. **Settings → Diagnostic → Technical details** shows it, and how many lines were read each way.
- In a very small window, a line below the end of a split message could count twice in a burst. Fixed.

The reader is adapted from Battleglass, with its author's permission.

## v0.9.0-beta9: Every hit counts once

**Reading**
- **Bursts.** When a group heal or a big pull filled the window, the app lost track, waited two readings and left those lines out. It now follows a burst that leaves only one known line on screen, or none.
- **Scrolling the chat back** no longer counts old hits again. The app remembers the last 300 lines of each window, says *Chat scrolled back*, and goes on from the newest line when it is on screen again.
- **Another tab and back**: the lines that came in the meantime count once, if they are still on screen, and the old ones do not count again.

**Counting**
- Damage that *bleeds* or *burns* the target (`Barbed Wound bleeds a wolf for 12 points of Bleed Damage`) now counts. *Bleeds* was left out completely.
- `with their bow` and `with their offhand` are no longer part of the enemy's name. Off-hand blows of an enemy on somebody in the party now count as damage taken.

**Timers**
- Two enemies with the same name have a timer each: `a gnoll` and `a gnoll (2)`. An effect repeated with more than half of its time left is taken for a second enemy; later than that, for the same one renewed. Both are marked as estimated, because the game does not say which is which.

**Diagnostic**
- **Settings → Diagnostic → Record the images that are read**, off by default. It keeps the images of the chosen areas, and what was read in each, in a folder on this computer, up to 500 MB each time. Nothing is sent anywhere.

## v0.9.0-beta8: Every hit keeps its own amount, and the app knows who is in the party

Fixes what three long sessions in the game showed, and does more of the Group page by itself.

**Party**
- The app works out who is in the party, their classes and their pets from the combat windows, and asks in a bar at the top of the window. One click adds them, and what they had already done in the session counts. "No" is remembered until the session ends.
- A pet written differently from the game is corrected by itself, with everything it had done. For a player, and for a name that looks like a bad reading of another, the app asks first.
- Choosing a class with pets shows the field for the name of the pet right there.
- **Looks like Monk. Use it**: the class the app suspects is now a button. Sanctified Weapon no longer counts as a sign of a Cleric, because it shows under the name of whoever strikes with it.

**Reading**
- Similar hits no longer swap amounts. The rows of the game are not a whole number of pixels apart, and the app sometimes took a new hit for the one before it. That also made it read the same rows many more times than needed, which delayed the reading and dropped captures. Every row is still read at least twice.
- When the end of a split message was not read, the next message is no longer added to it.
- When the same few hits come twice in a row, the new ones are no longer taken for old ones.

**Names**
- `Grolms Holy Strike hits...`, with the apostrophe lost in the reading, or read as a quotation mark, counts for Grolm. It never applies when somebody in the group is really called Grolms.
- A rank read as `LIL`, `IL]` or `IIT` is III, when that player is known to have the ability at rank III.

**Sessions**
- **Export as CSV** exports the session selected in the list, and says so when there is nothing to export.
- The duration and mean DPS of a saved session no longer include its pauses.

**Found in a review of the whole code**
- When an error ends the reading, the overlay says so. It used to say "Paused".
- Comparing each reading with the one before takes about a fifth of the time, with the same result.
- Images left out because the rows could not be told apart are counted as dropped.
- The details of a crash are kept when the app is opened again.
- Two notes in the exported files were still in Portuguese.

## v0.9.0-beta7: A castle at night

A new look, in the style of the gothic games of the 16-bit consoles. What the app reads and counts is the same.

- Pixel art: a castle in front of the moon, stepped frames, bats, and bars made of segments. The icon is new too.
- Two new fonts, included in the app: blackletter for the titles and plain pixel letters for everything else, so that numbers and timers stay easy to read in the middle of a fight.
- Night violet, crimson and candle gold. In the ranking your name is golden and your bar is crimson; timers are golden and turn red when they are about to end.

## v0.9.0-beta6: New overlay, and everything in English

**Overlay**
- One overlay instead of three panels. A small bar is always clickable: drag it to move the overlay, and use its buttons to show less or more, pause or resume, end the session and restart. Everything under the bar lets the clicks through to the game. There is nothing to unlock any more.
- Three sizes. Minimized: your DPS, the time of the fight and the next timer to end. Normal: timers and party. Expanded: also your damage by ability, misses, resists and healing.
- Ending and restarting always save the session in the history. They ask for a second click on the same button, instead of opening a question over the game.
- The "Os meus números" (my numbers) panel is gone: the bar already has your DPS.
- Ctrl+Alt+O now goes through the three sizes. The overlay always stays inside the monitor, and its bar warns you when it covers a reading area.

**Language**
- The app, the installer and this repository are in English. Numbers are written as 1,234.5.
- Settings, sessions and ability files saved by the Portuguese versions still open. Notes already saved inside old sessions stay in Portuguese.

**Sessions**
- **End session** also exists in Combat. It saves the session and stops reading; the next start begins another one, with no question.

## v0.9.0-beta5: Installer and update button

- Windows installer: icon on the desktop and in the Start menu, with no black window. Python and Tesseract are included. It does not ask for administrator rights.
- **Update**: the app tells you when there is a new version and installs it. The file is only installed if it is exactly the one published. If something fails, the previous version stays.
- The data moves to `%LOCALAPPDATA%\MnM Companion\data`, outside the app's folder. The first time it opens, the app looks for old versions and offers to copy the history; the old folder is not changed.
- The reading is the same as in beta4.

## v0.9.0-beta4: Split messages and abilities

- Abilities seen in the game that now have a class: Electric Arc and Arcane Detonation (Spellblade), Reckoning and Righteous Strike (Cleric) and Ghostly Miasma (Shaman, 30 s).
- The class suggestion also counts names with Lesser, Minor or Greater.
- Sanctified Weapon counts for whoever lands the hit, not for the Cleric who gave the blessing, and does not suggest the Cleric class by itself. It already worked like this; now a test guarantees it.
- A split message counts even if only its first part is read (`... for 22 points of Magic`), and does not count again when the rest appears. Without a visible author, it does not count.
- Split messages of people outside the party are also joined, so that they can be recovered if the person is added.

## v0.9.0-beta3: First test in the game

Fixes what the first session on Windows showed.

**Overlay**
- The black panel: the option that lets clicks through was applied to the inner window, where the content is drawn, instead of the outer one.

**Processor**
- Lines are now recognised by the shape of the letters and not by the whole image. A textured, transparent or moving background no longer forces everything to be read again.
- Rereading stays: each line is read until two readings agree and, if it has a number and is not understood, up to six times. Only what is already confirmed is no longer reread.
- Tesseract stays loaded in one process per window, instead of starting for each reading. If that fails, the app goes back to `tesseract.exe`.
- The app and Tesseract run below normal priority: when the processor is full, the game goes first.
- If the lines cannot be separated, the reading rests for as long as it took.

**Counting**
- Messages that the game splits into two or three lines now count.
- Lines that vanish from the bottom because of a bad reading no longer count again when they return.
- An amount is only corrected by a reading of the same attack on the same target.
- `Darnage` is now read as `Damage`. `YOU` and `1 point` no longer appear as corrections.
- Fixed the error that happened when the reading area had no text.

**Game messages**
- Real formats: parry and dodge (they count as misses), absorbed attack, fizzled spell, end of an effect (`wears off of`), enemy killed by a party member.
- Arcane Frailty has a timer, which starts and ends with the game's messages. Its duration is not known yet, so it shows the time elapsed.
- The CSV includes misses, resists, casts, deaths and unrecognised lines.

## v0.9.0-beta2: Repeated readings that correct

Beta1 stopped reading a line after two equal readings, and that lost some difficult lines.

- A line is read at least twice, at different sizes, so as not to repeat the same mistake. If it is not understood, it is read up to six times.
- New: if most readings show another amount, the result already counted is corrected, instead of only being flagged. The line still counts only once.
- When the text stops, the screen is read two more times. Before, the last lines of a fight were read only once.
- `for71 points` is now read as `for 71 points`. Digits are never changed.

## v0.9.0-beta1: Companion

Joins the base of 0.9.0-dev2 to a new interface. **Not tested on Windows or in the game.**

**Pages**
- Four pages: Combat, Group, Sessions and Settings. The Personal page of dev2 moved into Combat.
- Combat adapts to the class: control (Enchanter, Bard), healing (Cleric, Druid, Shaman), magic (Wizard, Elementalist, Necromancer) and melee (the others). DPS, healing, damage taken and fight time are always there.
- New tables: hits and misses by attack, damage taken by enemy, healing by target and by ability, resists.
- The damage of pets appears in Sessions, under their owner.

**Overlay**
- Three independent panels: timers, my numbers and party DPS. Size, opacity and place are saved.
- Locked, clicks go through to the game. Unlocked, it can be dragged, and it warns if a panel covers a reading area.
- Option to hide the overlay when the game is not in front. Off at first.

**New settings**
- Alerts for a mez ending or broken, a resisted ability and a buff ending, with sound.
- DPS over 15, 30 or 60 seconds; a fight ends after 5, 10 or 20 seconds.
- Global shortcuts: lock or move the overlay (Ctrl+Alt+O), pause (Ctrl+Alt+P), new session (Ctrl+Alt+N).
- Test the reading: shows the image and the text read, without counting anything.

**Screen scale and performance**
- The app uses the real pixels of the screen, so that the chosen area and the area read match at a scale of 125% or 150%. **Choose the areas again if you used one of those scales.**
- Personal numbers are added up as they arrive; only the visible page is refreshed and only what changed is redrawn.

## v0.9.0-dev2: Ability list and personal mode (development)

Built on 0.8.4-rc1, which was not changed. **Not tested on Windows or in the game.**

**Ability list** (`catalog.py`)
- 18 classes, with category and, when the source gives them, duration and level. Community data, under CC BY-NC-SA (no commercial use).
- **Import abilities** takes CSV or JSON. What is imported stays in `data/` and wins over the list.
- Each character has a class. A misread name is corrected to the ability of the class, only when there is a single candidate. The amount never changes.
- A name outside the list is only learned after 3 readings in 2 sessions.
- Fixed: `Shield Bash MI` is no longer learned as an ability, and `Rending Cut IIT` no longer becomes `II`.

**Two windows** (`windows.py`)
- Separate areas for the personal window and the party window, read in parallel. With a single area, everything works as before.
- The damage of the user and their pets, and all healing, count only from the personal window; the damage dealt and taken by the others counts only from the party window.
- Tesseract now uses a single thread per reading. Without this, two simultaneous readings blocked each other until the 8 second limit.
- Warning when the overlay covers a window being read.

**Reading performance** (`ocr_source.py`)
- Only the new lines go to Tesseract. Those still on screen, identical to the pixel, reuse the text after two equal readings. If the lines cannot be separated (game background moving behind the text, scroll bar inside the area), the whole image is read, as before.

**Healing**
- Fixed: in `Your Heal heals Grolm`, the target became `heals Grolm`.

**Personal mode** (`moments.py`, `timers.py`)
- Misses, resists, immunities, interruptions, deaths and the start and end of effects are kept in the session and do not enter the totals.
- Timers for mezzes, debuffs and buffs, automatic or started by hand, with the reason when the end is estimated. No timers for debuffs on the user. They are lost when the app closes.
- Lines of the personal window that nothing recognises are kept and go in the JSON diagnostic.
- **Provisional:** the message formats had not been confirmed with real text from the game.

**Migration:** opening 0.8.4 data keeps a copy, `current_session.antes-0.9.sqlite3`. Version 0.8.4 does not open a migrated database.

## v0.8.4-rc1: Data integrity

**Resistance to errors**
- The app's cycle always schedules the next run. A line or reading with an error is recorded and the others go on.
- If SQLite refuses to save, the events stay in memory and saving is retried. A new session does not begin with unsaved events; closing asks for confirmation.
- A single failure of the OCR or the capture no longer ends the session. Tesseract has a limit of 8 seconds per reading.
- Technical log in `data/logs/app.log`.

**Numbers**
- A single validation (`parse_amount`): `3,5`, `1,2,3`, `,`, `035` and amounts above 10 million are rejected with the reason `invalid_number`.
- Amounts very far from the usual ones of the same ability count, but are marked `suspect_amount`.

**Double counting**
- Each visible line remembers whether it was counted. A rereading with another number does not count again and the event is marked `uncertain_amount`.
- An illegible line that becomes legible counts only once.
- Fixed the loss of an attack when there were several equal ones in a row at the top of the window.

**Party history**
- Each event keeps the player and the pet that were credited. Removing someone, changing the owner of a pet or changing a name no longer alters earlier results.
- Whoever left stays in the ranking, marked, and in the saved sessions.
- **Group → Correct current session** applies today's party to the saved results, with a summary, a confirmation and a copy made first.
- Changing the character's name also updates the owner of the pets.
- Attribution no longer repeats the correction of similar names.

**Files and start**
- Files are written in a single step, with a `.bak` of the last good version. A damaged file is set aside, the copy is restored and there is a notice.
- A damaged database is set aside and its legible events are recovered.
- Only one app open per data folder.
- The reading area returns when the original resolution returns; the overlay comes back on screen if the monitor is disconnected.

**Migration:** opening v0.8.3 data keeps a copy, `current_session.antes-0.8.4.sqlite3`. If the owner of a pet had already been removed in v0.8.3, the pet appears separately, because that version did not keep the owner.

**Session record**
- OCR counters, times and reasons for rejection are kept in the session database: they survive pauses and restarts, and go into the saved session.
- The last 20,000 lines with amounts that were not counted are kept with the reason and go into the JSON diagnostic.
- When someone is added to the party midway, the app finds their earlier actions and asks whether to include them.

**Sessions**
- When starting with an unfinished earlier session, you choose between continuing it and saving it.
- An interruption between saving and clearing no longer creates a repeated file.
- Pausing first reads the images already captured.

**Other fixes**
- Pets with spaces in their name are counted.
- A screen without new text no longer shows "data out of date".

**Not validated:** Windows, scales of 125% and 150%, several monitors and the game. Messages split into two lines are still not counted, but are recorded when the amount is legible.

## v0.8.3: Interface and organisation

- Main window reorganised into **Home, Group, Sessions and Settings**, with side navigation and scrolling on small screens.
- `ui/main_window.py` now holds the views, `ui/overlay.py` keeps the overlay separate and `ui/definitions.py` shares modes, colours and formats.
- Searchable library, party and pets with owner managed in different areas; **Forget player** isolated in its own window.
- New viewer of saved sessions (`session_history.py`), using SQLite in **read-only** mode and the configuration saved with each one; the current session is not changed.
- Critical actions stay in the same `App` controller the overlay already used; there is no second cycle of capture, session or export.
- **No changes** to the parser, OCR, reconciliation, statistics and formulas of v0.8.2.
- 70 automated tests with a virtual screen, including eight new ones for saved sessions and interface.

## v0.8.2: Context and reliability

**Architecture review:**

- Created `combat_context.py` (contextual normalisation, identities, catalogue) and `roster.py` (permanent list of players); the parser now returns a `ParseDecision` with the reason for accepting or rejecting.
- Unified the attribution of `source_raw`/`target_raw` in `PartyStats.attribute_event`, now also applied to victims corrected by OCR; CSV and ranking share the same resolution.
- `raw`, `normalized`, `corrections` and `confidence` are kept in SQLite and CSV, with automatic migration of earlier tables.
- Imperfect names and keywords are interpreted by their position in the event, keeping numeric amounts intact. An uncertain spell rank does not discard damage with a legible amount.
- The catalogue by character learns legible abilities and corrects damaged versions when there is a single candidate, without merging different valid ranks.
- New party selection from known players; the list is independent of the active party.
- The measuring clock and its pauses survive closing and reopening.
- `feed_delta` **no longer returns** events without proof that they are new; partial incremental OCR stays **off in live mode**.
- OCR queue from 12 to 3 screenshots, with delay metrics and an explicit count of dropped snapshots.
- `replay_diagnostic.py` for offline auditing without changing sessions.
- More regression and integration tests.

**Note:** full reading by Tesseract was not shown to be faster in this version. The review is about integrity, traceability and queue delay.

## v0.8.1: Stabilisation

Partial counting of the scroll turned off; CSV export shares the attribution of the ranking.

## v0.8: Reliability and usability

Simpler interface and overlay, automatic saving of sessions, one-click reset, saved OCR area and observed fixes to the combat grammar.
