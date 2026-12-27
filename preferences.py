"""What the user can choose in Definições. Validated here, stored in ui.json."""
from __future__ import annotations

CHOICES = {  # key: (allowed values, default)
    'overlay_size': (('Pequeno', 'Médio', 'Grande'), 'Médio'),
    'dps_window': ((15, 30, 60), 60),
    'fight_idle': ((5, 10, 20), 10),
    'warn_seconds': ((3, 5, 10), 5),
}
SWITCHES = {
    'show_timers': True, 'show_me': True, 'show_party': True,
    'overlay_locked': True, 'only_with_game': False,
    'sound': True, 'alert_mez': True, 'alert_resist': True, 'alert_buff': False, 'show_estimated': True,
    'check_updates': True,
}
SHORTCUTS = {'lock': 'Ctrl+Alt+O', 'pause': 'Ctrl+Alt+P', 'new_session': 'Ctrl+Alt+N'}
PANELS = ('timers', 'me', 'party')


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load(data: dict) -> dict:
    """Every usable choice; anything invalid falls back to its default."""
    found = {}
    for key, (allowed, default) in CHOICES.items():
        value = data.get(key)
        found[key] = value if type(value) is type(default) and value in allowed else default
    for key, default in SWITCHES.items():
        found[key] = data[key] if isinstance(data.get(key), bool) else default
    keys = data.get('shortcuts') if isinstance(data.get('shortcuts'), dict) else {}
    found['shortcuts'] = {a: keys[a] if isinstance(keys.get(a), str) and parse_shortcut(keys[a]) else default
                          for a, default in SHORTCUTS.items()}
    places = data.get('panels') if isinstance(data.get('panels'), dict) else {}
    found['panels'] = {name: [int(v) for v in places[name]] for name in PANELS
                       if isinstance(places.get(name), list) and len(places[name]) == 2
                       and all(_number(v) for v in places[name])}
    found['game_exe'] = data['game_exe'] if isinstance(data.get('game_exe'), str) else ''
    return found


MODIFIERS = {'Ctrl': 0x2, 'Alt': 0x1, 'Shift': 0x4}


def parse_shortcut(text: str) -> tuple[int, int] | None:
    """'Ctrl+Alt+O' -> (Windows modifiers, virtual key), or None.

    One modifier is required, so that a shortcut never takes a key from the game.
    """
    *mods, key = text.split('+')
    if not mods or any(m not in MODIFIERS for m in mods) or mods == ['Shift']:
        return None
    if len(key) == 1 and key.isascii() and key.isalnum():
        code = ord(key.upper())
    elif key[:1] == 'F' and key[1:].isdecimal() and 1 <= int(key[1:]) <= 12:
        code = 0x6F + int(key[1:])
    else:
        return None
    return sum(MODIFIERS[m] for m in set(mods)), code
