# Validation of v0.9.0-beta11

One session in the game with beta10 (14 minutes, 2,233 results) still had 61 hits with a doubtful amount, all in the personal window. Drawn again with the hits of each moment appearing together, in windows of 4 to 12 lines:

| 4,246 results | Beta10 | Beta11 |
| --- | ---: | ---: |
| Wrong amount | 20 | 0 |
| Missing | 66 | 54 |

What is still missing is almost all in windows of 4 to 6 lines, where more lines came at once than the window shows. **Beta11 was not tried in the game.**

---

# Validation of v0.9.0-beta10

**Not tried in the game.** Checked on Linux:

- Real images of the chat, from the author of Battleglass: 34 of 34 lines exact at three sizes (Tesseract: 19 of 34), and all 24 unaltered lines of four more. Lines with names pasted in another font were refused, none was misread.
- 720 drawn lines at six sizes: 719 exact, one sent to Tesseract, no wrong number. Ten lines take 40 to 115 ms; with Tesseract, 220 to 275 ms.
- Three real sessions drawn again, 8 parts of 4 minutes: 1,200 of 1,200 results. The letters drawn are the ones the reader knows, so this proves the tracking and not the reading.
- Text smaller than 0.72 of the usual size is left to Tesseract.

---

# Validation of v0.9.0-beta9

What changed is which lines are taken for new, so that is what was measured. **It was not tried in the game.**

**Things done to the log.** The messages of three real sessions (text only) went through simulated windows of 8, 12 and 18 lines, with 82,914 results in each test:

| | Beta8, missing | Beta8, repeated | Beta9, missing | Beta9, repeated |
| --- | ---: | ---: | ---: | ---: |
| Nothing special | 5 | 0 | 0 | 0 |
| Bursts of about a whole window, 1 in 20 images | 24,567 | 1 | 623 | 0 |
| Scrolling back and down again | 1,365 | 10,011 | 4 | 0 |
| Another tab and back | 8,636 | 1 | 26 | 0 |
| Scrolling and tabs together | 6,936 | 8,024 | 32 | 94 |
| One line in 50 misread | 84 | 0 | 68 | 11 |

These are far more bursts and scrolling than in a real session. Part of what is still missing in the bursts was never on screen in any image. The last row is the price: a misread line repeats a result about once in 7,500.

**Recordings of another meter.** Three recordings of real fights, shared privately by its author, with the totals known: 20,868 of 20,868 damage, the same for each player. Beta8 counted 20,174. Beta9 was corrected while looking at them, so they are not independent proof.

**With Tesseract**, on drawings of the same sessions, in 9 parts of 4 minutes with small windows (6 or 8 lines): no result was lost or repeated that beta8 had right, and one burst that beta8 missed lost 10 results instead of 16.

The limits of the drawings are those described for beta8, below.

---

# Validation of v0.9.0-beta8

The messages of three real sessions in the game (128 minutes, two windows) were drawn again in a simulated window that scrolls, and read with the code of the app and real Tesseract 5.3.4 on Linux. The rows are 17.4 pixels apart and the background moves. The time each reading takes was set so that beta7 behaves as it did in the third session.

| | Beta7 in the third session | Beta7, simulated | Beta8, simulated |
| --- | ---: | ---: | ---: |
| Time per reading | 393 ms | 424 ms | 133 ms |
| Wait before a reading | 430 ms | 303 ms | 9 ms |

The same 14 parts of 5 minutes with both versions, about a quarter of the sessions:

| | Beta7 | Beta8 |
| --- | ---: | ---: |
| Hits with the wrong amount | 27 | 0 |
| Hits missing | 50 | 3 |
| Hits too many | 5 | 2 |
| Damage, healing and damage taken, of the total | 97.8% | 99.96% |
| Captures dropped | 96 | 0 |

With beta8 the three whole sessions have 10,617 hits: none with a wrong amount, 15 missing and 9 too many, and some of these are messages that beta7 had already recorded joined together.

The party was also worked out again from the text of the three sessions, starting only from the name of the user. The app suggested every player and pet that had been set up by hand, and one player who had been forgotten, and nobody else. After accepting them, no result of the original sessions was missing. In most cases the owner of a pet still has to be chosen.

259 tests, on Linux and on Windows.

**What this does not prove.** The sessions keep the text that beta7 recognised, not images, so hits that it never recorded are not in the comparison. The font, the background and the distance between rows of the real game are guesses; a very bright moving background is still harder. It has to be confirmed in the game: *Captures dropped* in Sessions should be close to 0.

---

# Validation of v0.9.0-beta6

The reading is the same as in beta5; the overlay, the language and the session buttons are new. **It was not tried with the game.**

- Automatic tests on Linux and on Windows, including settings, sessions and ability files saved by the Portuguese versions.
- On a clean Windows from GitHub, with a pretend game in full window behind the overlay: the published beta5 updates to this version and keeps its settings; the bar can be clicked and dragged, the body lets clicks through, the game keeps the keyboard, and ending a session from the bar saves it.

---

# Validation of v0.9.0-beta5

Only installing and updating changed. The automatic tests run on Linux and on Windows with every change, and the installer is tried on a clean Windows from GitHub: install, bring the history, open, read a line with the included Tesseract, update and uninstall. Once published, an old version updates itself with the button and the real download. **It was not tried with the game.**

---

# Validation of v0.9.0-beta4

200/200 tests on Linux. Not run on Windows or in the game. The measurements of beta3, below, still apply.

- Record of the first real session: the same 213 and 226 results as beta3.
- Full app with split messages, 2 sequences with a moving background: exact totals.

---

# Validation of v0.9.0-beta3

194/194 automatic tests passed on Linux. **Beta3 was not run on a real Windows or in the game.** The app was also opened with the Windows Python and Tesseract on Wine, which imitates Windows on Linux.

## With the record of the first real session

The last 500 readings exported by beta2, counted again with the rules of beta3. The text is what beta2 read, so this measures the counting and not the reading.

| | beta2 | beta3 |
| --- | ---: | ---: |
| Results in the party window | 131 | 213 |
| Results in the personal window | 228 | 226 |
| Wrong corrections of an amount | 1 | 0 |

The 82 extra ones are messages split into two lines. The 2 fewer are attacks that beta2 counted twice.

## Load

Full app for 34 seconds, two windows with a stone background, on the same 4-core machine.

| Processor time | beta2 | beta3 |
| --- | ---: | ---: |
| Reading, still background | 38.8 s | 13.7 s |
| Reading, moving background | 39.2 s | 12.3 s |
| Mean reading | 456 to 569 ms | 98 to 111 ms |

## Accuracy

- Simulated readings, 8 difficult looks with 3 sequences each: 1,681 of 1,689 results right, 6 with a wrong amount, 2 lost, none repeated.
- Stone background, the same 6 sequences in both versions: 415 of 422 right in beta2, 416 in beta3.
- Full app, 5 sequences: 4 exact; in the other, an attack of 113 became 115.
- On Wine, with a font without smoothing, 2 of 48 attacks were not counted: Tesseract read `15?` instead of 157. The app does not guess digits.

## Overlay

The black panel was not reproduced on Wine. The cause was confirmed there: in beta2 the styles were on the inner window of each panel; in beta3 they are only on the outer one, the content appears and clicks go through. It was later confirmed on the user's Windows, with beta5.

---

# Validation of v0.9.0-beta2

Done on Linux, with invented text. **Nothing was run on Windows or in Monsters & Memories.** 178/178 tests passed.

## Repeated reading against reading only the new lines

602 results per column: two simulated fights, each in four difficult looks. "Stone background" uses the texture of the game's menus.

| Right results | beta1, only new lines | beta1, always everything | beta2 |
| --- | ---: | ---: | ---: |
| Stone background, font 13 | 143 of 149 | 143 of 149 | 148 of 149 |
| Plain background, font 12 | 140 of 149 | 139 of 149 | 149 of 149 |
| Very small serif font | 126 of 152 | 124 of 152 | 149 of 152 |
| Small blurred font | 109 of 152 | 117 of 152 | 132 of 152 |
| **Total** | **518 (86%)** | **523 (87%)** | **578 (96%)** |
| Wrong amounts | 11 | 11 | 3 |

Mean time per image, over the four looks: 182 ms, 287 ms and 222 ms.

Full app, two windows with a stone background: beta1 read 2,500 too much damage for one player; beta2 read 16,843 of 16,843, with 2 amounts corrected and 0 captures dropped.

With a textured background the lines cannot be separated, and the whole image is always read.

---

# Validation of v0.9.0-beta1

Everything below was done on Linux, with a virtual screen. **Nothing was run on Windows or in Monsters & Memories.** What only exists on Windows was still to be tried: clicks through the overlay, global shortcuts, sounds, screen scale and recognising the game in front.

## Tests

- 170/170 tests passed with Python 3.12: the 160 of dev2, adapted to the new pages, and 10 new ones (`test_v090_interface.py`).
- The four pages and the Combat page of the 18 classes were opened in two window sizes, confirming that the window always finishes redrawing.
- A session saved with 0.8.4-rc1 opened with the same totals.

## Two windows, end to end

25 seconds of combat in two windows with scrolling text, real MSS and Tesseract, interface and overlay open. Invented sentences, clean text.

- Damage read: 16,843 of 16,843, for the three players. Healing: 442 of 442. Misses, mez and resist all read.
- 0 captures dropped. The window never froze for more than 18 ms.

## Performance of the interface

Session with 50,000 results and the overlay open, on the same machine.

| | 0.9.0-dev2 | 0.9.0-beta1 |
| --- | ---: | ---: |
| Two new lines until they are on screen | 4.8 ms | 4.0 ms |
| Refresh with nothing new | 3.2 ms | 0.2 ms |
| Idle processor, with overlay | 3.5% of a core | 3.3% of a core |
| Opening the app | 0.7 s | 0.8 s |

Beta1 shows more at the same time: three panels and the tables of Combat.

---

# Validation of the base, v0.9.0-dev2

### Tests

- **160/160 tests passed** on Linux, Python 3.12, with a virtual screen: 125 of 0.8.4-rc1 and 35 new ones (`test_v090_companion.py`).
- Five earlier tests were adjusted: the internal message now says which window it came from, and there are a new page and a new data file. They check the same as before.

### Two windows, end to end

The full app captured two windows with scrolling text at the same time, with real MSS and Tesseract 5.3.4, on a 4-core computer. Part of the user's attacks appeared in both windows. Each trial has 20 seconds of combat; the sequence is the same before and after.

| Pace | Attacks read | Damage read | Median delay personal / party | Processor in 31 s | Captures dropped |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 lines/s, whole image | 32 of 32 | 29,710 of 29,710 | 0.38 s / 0.38 s | 16.1 s | 0 |
| 2 lines/s, only new lines | 32 of 32 | 29,710 of 29,710 | 0.16 s / 0.19 s | 7.0 s | 0 |
| 5 lines/s, whole image | 86 of 86 | 76,294 of 76,294 | 0.91 s / 0.57 s | 39.1 s | 6 |
| 5 lines/s, only new lines | 86 of 86 | 76,294 of 76,294 | 0.16 s / 0.18 s | 15.0 s | 0 |

Attacks repeated in the other window did not count twice. Mezzes, resists and misses were all read.

Direct comparison of the two ways of reading, in 9 combinations of font size and background (1,512 lines): reading only the new lines was never less accurate. It took less than half the time with a plain background and the same with a noisy one, where the whole image is read.

The text is clean, with sentences **invented or taken from public examples**. It proves the reading of the two windows, not the accuracy in the game.

### Problem found and fixed

With the normal settings of Tesseract, two simultaneous readings all failed after 8 seconds. With one thread per reading, they take about 0.32 s each, the same as a single reading.

### To be confirmed

- Real formats of the messages of the personal window.
- Whether the "Detriment Other" filters also show the user's own abilities (if they do, they are already ignored) and in which filter party pets appear.
- Whether the background of the game's windows is opaque. With a transparent one, the performance gain is lost and accuracy drops.
- Delay and processor use on the user's computer.
