"""The party: the user, the other players, their classes and pets. The only place that changes it.

Every change, by hand, from a suggestion or from the party list of the game,
ends in `change`, which makes the results, the saved file and the screens agree.
"""
from __future__ import annotations
from collections import Counter
from datetime import datetime
from pathlib import Path
import sqlite3
import time

from catalog import CLASSES
from combat_context import unique_name_match
from engine import OLD_PLACEHOLDER, PLACEHOLDER, PartyConfig
from game_frames import PartyList, drawn, likeness
from party_finder import MAX_PARTY, PartyFinder, Suggestion
from roster import PlayerRoster
from tracker import Tracker

LEFT_PARTY_S = 10  # out of the party list for this long
PET_LIKENESS = 0.5  # between its tiny letters and a name in the chat


def has(names, name: str) -> bool:
    return name.casefold() in {n.casefold() for n in names}


def without(names, name: str) -> list[str]:
    return [n for n in names if n.casefold() != name.casefold()]


class Group:
    """`screen` shows what changes and asks the user: group_changed(), suggest(found), say(text),
    warn(title, text) and ask(title, text) -> bool."""
    def __init__(self, tracker: Tracker, finder: PartyFinder, roster: PlayerRoster, path: Path, screen):
        self.tracker, self.finder, self.roster, self.path, self.screen = tracker, finder, roster, path, screen
        self.suggestions: list[Suggestion] = []
        self._suggested_at = None  # (version of the finder, configuration, time)
        self.list_state = 0, 0  # names read in the party list, and frames not read yet
        self.absent: dict[str, float] = {}  # players out of the party list, since when
        self.kept_out: set[str] = set()  # removed by the user while still in the list
        self.added_by_hand: set[str] = set()
        self.pets_filled: set[str] = set()
        self.pets_away: dict[str, dict[str, str]] = {}  # of players who left, in case they return
        for name in self.config.members:
            roster.add(name)

    @property
    def config(self) -> PartyConfig:
        return self.tracker.config

    def new_session(self):
        """Another session can have another party."""
        self.finder.reset()
        self.absent.clear()
        self._suggested_at = None

    # Every change
    def change(self, joined=(), ask=False, done='Group saved.', renamed=None, corrected=None, **parts):
        """Use and save the group with other `parts` (player_name, players, pets, aliases, classes).

        `joined`: players and pets whose earlier lines count too; `ask` first when the user has not said so.
        `done`: what the user is told once it is saved.
        `renamed`, `corrected`: (old, new) name of the user or of anybody, whose results follow it.
        """
        new = PartyConfig.from_dict({**self.config.to_dict(), **parts})
        self.tracker.use_config(new)
        if renamed:
            self.tracker.stats.rename_owner(*renamed)
        if corrected:
            self.tracker.stats.rename_member(*corrected)
            self.tracker.abilities.rename(*corrected)
        if not (joined and self._recover(joined, ask)) and (renamed or corrected):
            self.tracker.rebuild_personal()
        for name in new.members:
            self.roster.add(name)
        try:
            new.save(self.path)
        except OSError as exc:
            self.tracker.health.note_error('Configuration not saved', exc)
            done = 'The group changed, but it could not be saved.'
        self.screen.group_changed()
        if done:
            self.screen.say(done)

    def _recover(self, joined, ask) -> bool:
        """Somebody joined the party late: their earlier lines were kept."""
        tracker = self.tracker
        try:
            tracker.save_rejected()
            found = tracker.stats.recoverable(joined)
            if not found or ask and not self._wanted(joined, [e for _, events in found for e in events]):
                return False
            tracker.stats.recover(found)
            tracker.rebuild_personal()
            return True
        except sqlite3.Error as exc:
            tracker.health.note_error('Recovering earlier lines', exc)
            return False
        finally:
            # Those same lines may still be on screen; never count them again.
            tracker.settle_visible()

    def _wanted(self, joined, events) -> bool:
        since = datetime.fromtimestamp(min(e.timestamp for e in events)).strftime('%H:%M')
        totals = Counter()
        for e in events:
            totals[e.kind] += e.amount
        return self.screen.ask('Earlier results',
                               f'This session has {len(events)} actions by {", ".join(joined)}, since {since}, '
                               f'read before they joined the party:\n\nDamage {totals["damage"]:,}  ·  '
                               f'Healing {totals["healing"]:,}  ·  Taken {totals["incoming"]:,}'
                               '\n\nInclude them in the results?')

    # By hand
    def add(self, name: str) -> bool:
        name, config = name.strip(), self.config
        # Already known is fine; invalid names are not.
        if not self.roster.add(name) and not has(self.roster.names, name):
            self.screen.warn('Player', 'Enter a valid character name.')
            return False
        if has(config.members, name):
            return True
        if len(config.members) >= MAX_PARTY:
            self.screen.warn('Party', f'At most {MAX_PARTY} characters, including yours.')
            return False
        self.added_by_hand.add(name)
        self.kept_out.discard(name.casefold())
        self.change([name], ask=True, players=[*config.players, name])
        return True

    def remove(self, name: str):
        self.added_by_hand.discard(name)
        if name in self.finder.listed:
            self.kept_out.add(name.casefold())
            self.finder.dismiss(Suggestion('player', name))
        self.change(players=without(self.config.players, name),
                    pets={pet: owner for pet, owner in self.config.pets.items() if owner.casefold() != name.casefold()})

    def forget(self, name: str) -> bool:
        """Out of the list of players the user has played with."""
        if has(self.config.members, name):
            self.screen.warn('Forget player', 'Remove this player from the party first.')
            return False
        if not self.screen.ask('Forget player', f'Remove {name} from the list of players you have played with?'):
            return False
        self.roster.remove(name)
        self.screen.group_changed()
        return True

    def set_my_name(self, name: str):
        """The same character written in another way, or another character."""
        name, config = name.strip() or PLACEHOLDER, self.config
        old = config.player_name
        if name == old:
            return
        if has(config.players, name):
            self.screen.warn('Party', f'{name} is already in your party. Each name can be there only once.')
            return
        # The placeholder of a first run is always the same person.
        same = name.casefold() == old.casefold() or old in (PLACEHOLDER, OLD_PLACEHOLDER) or (
            not self.tracker.stats.event_count) or self.screen.ask(
            'Character name', f'Is {name} the same character as {old}, with the name corrected?\n\n'
            f'Yes: the results of this session and the pets move to {name}.\n'
            f'No: the results of {old} stay separate.')
        pets, classes = dict(config.pets), dict(config.classes)
        if same:
            pets = {pet: name if owner.casefold() == old.casefold() else owner for pet, owner in pets.items()}
            if old in classes:
                classes.setdefault(name, classes.pop(old))
        else:
            pets = {pet: owner for pet, owner in pets.items() if owner.casefold() != old.casefold()}
        joined = [] if has([*config.members, *config.pets], name) else [name]
        self.change(joined, ask=True, renamed=(old, name) if same else None, player_name=name, pets=pets, classes=classes)

    def set_class(self, player: str, class_name: str):
        """A class belongs to the character and stays when they leave the party."""
        classes = {k: v for k, v in self.config.classes.items() if k != player}
        if class_name in CLASSES:
            classes[player] = class_name
        self.change(classes=classes, done='')

    def set_pet(self, pet: str, owner: str) -> bool:
        pet, config = pet.strip(), self.config
        if not pet or len(pet) > 50 or not all(c.isalnum() or c in " '-" for c in pet):
            self.screen.warn('Pet', 'Enter a valid pet name.')
            return False
        if owner not in config.members or has(config.members, pet):
            self.screen.warn('Pet', 'Choose an owner from the party. A pet cannot have the name of a player.')
            return False
        self.change([] if has(config.pets, pet) else [pet], ask=True,
                    pets={**{k: v for k, v in config.pets.items() if k.casefold() != pet.casefold()}, pet: owner})
        return True

    def remove_pet(self, pet: str):
        self.change(pets={k: v for k, v in self.config.pets.items() if k != pet})

    # Names
    def correct_spelling(self, old: str, new: str, recover=False):
        """The same player or pet, as the game writes the name."""
        if not self.tracker.save_events():
            return
        c = self.config

        def fix(name):
            return new if name == old else name
        aliases = {k: fix(v) for k, v in c.aliases.items() if k.casefold() != new.casefold()}
        if old.casefold() != new.casefold():
            aliases[old] = new
        if old in self.roster.names:
            self.roster.remove(old)
            self.roster.add(new)
        self.change([new] if recover else [], corrected=(old, new), player_name=fix(c.player_name),
                    players=[fix(p) for p in c.players], aliases=aliases,
                    pets={fix(pet): fix(owner) for pet, owner in c.pets.items()},
                    classes={fix(p): v for p, v in c.classes.items()},
                    done=f'{old} is now {new} in Group, as the game writes it.')

    def class_guess(self, player: str) -> str:
        return self.finder.listed.get(player) or self.tracker.catalog.suggest_class(
            self.tracker.abilities.known.get(player, ()))

    # Suggestions, from the combat text
    def look(self):
        """Names that need no question are corrected; the others become suggestions."""
        state, now = (self.finder.version, self.config), time.time()
        if self._suggested_at:
            version, config, at = self._suggested_at
            if (version, config) == state or config is self.config and now - at < 1:
                return
        found = self.finder.suggestions(self.config)
        for s in found:
            if s.kind == 'spelling' and s.certain:
                self.finder.dismiss(s)  # once: undoing it by hand is respected
                self.correct_spelling(s.other, s.name)
                return  # the rest is looked at again with the new names
        self._suggested_at = *state, now
        self.suggestions = found
        self.screen.suggest(found)

    def answer(self, s: Suggestion, yes: bool, owner: str = ''):
        """The user's answer. 'No' is remembered until the end of the session."""
        config = self.config
        if not yes:
            self.finder.dismiss(s)
        elif s.kind == 'spelling':
            self.correct_spelling(s.other, s.name)
        elif s.kind == 'same':
            self._join([s.other], aliases={**config.aliases, s.name: s.other})
        elif s.kind == 'player' and len(config.members) < MAX_PARTY:
            self.added_by_hand.add(s.name)
            self._join([s.name], players=[*config.players, s.name],
                       classes={s.name: s.other, **config.classes} if s.other else config.classes)
        elif s.kind == 'pet' and owner in config.members:
            found = self.finder.pet_class(s.name)
            self._join([s.name], pets={**config.pets, s.name: owner},
                       classes={owner: found, **config.classes} if found else config.classes)
        self._suggested_at = None
        self.look()

    def add_all_suggested(self):
        """Everybody the game itself called a party member, at once."""
        for s in [s for s in self.suggestions if s.kind == 'player' and s.certain]:
            self.answer(s, True)

    def _join(self, joined: list[str], **parts):
        """A change that needs no more questions."""
        self.change(joined, done=f'Group updated: {", ".join(joined)}.', **parts)

    # The party list of the game: who joins, who leaves and who is swapped
    def follow_list(self, seen: PartyList, at: float):
        names, spelling, unread = {}, {}, seen.unread
        for read, class_name in seen.names.items():
            name = self.config.resolve(read) or read
            better = self._name_in_chat(name)
            if better != name and name in self.config.players and better not in self.config.members:
                self.correct_spelling(name, better, recover=True)
            spelling[read] = better
            names[better] = class_name or self.finder.listed.get(better, '')
        if (len(names), unread) != self.list_state:
            self.list_state = len(names), unread
            self.screen.group_changed()
        if not names:
            self.absent.clear()  # another program in front, a loading screen, or no party: nothing to go by
            return
        self.kept_out &= {n.casefold() for n in names}
        self.added_by_hand -= set(names)  # from now on the list decides
        if unread:
            self.absent.clear()  # the one missing can be the one not read
        else:
            self.absent = {p: self.absent.get(p, at) for p in self.config.players if p not in names}
        pets = {spelling[owner]: readings for owner, readings in seen.pets.items()}
        self.finder.set_listed(names, pets)
        if self.config.player_name not in (PLACEHOLDER, OLD_PLACEHOLDER):
            self._fill_players(names, at)  # otherwise one of the names is the user's, and it is not known which
        self._fill_pets(pets)

    def forget_list(self):
        """The party list is no longer read, or is somewhere else."""
        self.absent.clear()
        self.list_state = 0, 0
        self.finder.set_listed({})

    def _name_in_chat(self, name: str) -> str:
        """The chat writes names exactly; in the party list some letters touch each other."""
        finder = self.finder
        if finder.spellings.get(name, {}).get(name) or finder.results[name]:
            return name
        heard = {n for n, times in finder.results.items() if times >= 2} | set(finder.slain) | set(self.config.members)
        for known in (heard, set(self.roster.names)):
            same = [n for n in known if n != name and drawn(n) == drawn(name)]
            if len(same) == 1:
                return same[0]
        return unique_name_match(name, [n for n in heard if n != name]) or name

    def _fill_players(self, names: dict[str, str], at: float):
        config = self.config
        joined, gone = self._who_changed(names, at)
        classes = {**{n: c for n, c in names.items() if c and (n in joined or n in config.members)}, **config.classes}
        if not joined and not gone and classes == config.classes:
            return
        for p in gone:
            self.pets_away[p] = {pet: owner for pet, owner in config.pets.items() if owner == p}
        pets = {pet: owner for pet, owner in config.pets.items() if owner not in gone}
        for p in joined:
            pets = {**self.pets_away.pop(p, {}), **pets}
        changes = [f'{", ".join(who)} {what}' for who, what in ((joined, 'joined'), (gone, 'left')) if who]
        self.change(joined, done=f'Party: {"; ".join(changes)}.' if changes else '',
                    players=[*(p for p in config.players if p not in gone), *joined], pets=pets, classes=classes)

    def _who_changed(self, names, at) -> tuple[list[str], list[str]]:
        """(who joined, who left)"""
        config = self.config
        known = {n.casefold() for n in (*config.members, *config.pets)} | self.kept_out
        joined = [n for n in names if n.casefold() not in known]
        gone = [p for p, since in self.absent.items() if at - since >= LEFT_PARTY_S and p not in self.added_by_hand]
        stay = [p for p in config.players if p not in gone]
        if joined:  # a full party: the places are of those in the list
            too_many = len(stay) + 1 + len(joined) - MAX_PARTY
            out = [p for p in stay if p not in names][:max(0, too_many)]
            gone += out
            joined = joined[:MAX_PARTY - 1 - (len(stay) - len(out))]
        return joined, gone

    def _fill_pets(self, pets: dict[str, list[str]]):
        """A pet under its owner in the party list is the name in the chat that looks most like it."""
        config, finder = self.config, self.finder
        for owner, readings in pets.items():
            if owner not in config.members or any(
                    likeness(readings, p) >= PET_LIKENESS for p, o in config.pets.items() if o == owner):
                continue
            free = [n for n, times in finder.results.items() if times >= 2 and n not in finder.listed
                    and not finder.slain[n] and not config.resolve(n) and n not in self.pets_filled]
            likely = sorted(((likeness(readings, n), n) for n in free), reverse=True)
            if likely and likely[0][0] >= PET_LIKENESS and (len(likely) == 1 or likely[0][0] - likely[1][0] >= 0.15):
                pet = likely[0][1]
                self.pets_filled.add(pet)  # once: removing it by hand is respected
                self._join([pet], pets={**config.pets, pet: owner})
                return  # the others with the new group, next time
