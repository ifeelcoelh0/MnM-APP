"""What the user can choose in Settings. Validated here, stored in ui.json."""
from __future__ import annotations

from ui.definitions import MODES, OLD_MODES
from windows import valid_region

CHOICES = {  # key: (allowed values, default)
    'overlay_size': (('Small', 'Medium', 'Large'), 'Medium'),
    'overlay_level': (('minimized', 'normal', 'expanded'), 'normal'),
    'dps_window': ((15, 30, 60), 60),
    'fight_idle': ((5, 10, 20), 10),
    'warn_seconds': ((3, 5, 10), 5),
}
SWITCHES = {
    'show_timers': True, 'show_party': True, 'only_with_game': False,
    'sound': True, 'alert_mez': True, 'alert_resist': True, 'alert_buff': False, 'show_estimated': True,
    'check_updates': True, 'record_images': False, 'technical': False,
}
SHORTCUTS = {'size': 'Ctrl+Alt+O', 'pause': 'Ctrl+Alt+P', 'new_session': 'Ctrl+Alt+N'}
OLD_SIZES = {'Pequeno': 'Small', 'Médio': 'Medium', 'Grande': 'Large'}


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _place(value) -> list[int] | None:
    usable = isinstance(value, list) and len(value) == 2 and all(_number(v) for v in value)
    return [int(v) for v in value] if usable else None


def _from_before(data: dict) -> dict:
    """Choices saved up to 0.9.0-beta5: in Portuguese, and with three separate panels."""
    data = {**data, 'overlay_size': OLD_SIZES.get(str(data.get('overlay_size')), data.get('overlay_size'))}
    panels, keys = data.get('panels'), data.get('shortcuts')
    if 'overlay_at' not in data and isinstance(panels, dict):
        data['overlay_at'] = panels.get('party')
    if isinstance(keys, dict) and 'size' not in keys and 'lock' in keys:
        data['shortcuts'] = {**keys, 'size': keys['lock']}  # the overlay no longer has to be unlocked
    return data


def load(data: dict) -> dict:
    """Every usable choice; anything invalid falls back to its default."""
    data, found = _from_before(data), {}
    for key, (allowed, default) in CHOICES.items():
        value = data.get(key)
        found[key] = value if type(value) is type(default) and value in allowed else default
    for key, default in SWITCHES.items():
        found[key] = data[key] if isinstance(data.get(key), bool) else default
    keys = data.get('shortcuts') if isinstance(data.get('shortcuts'), dict) else {}
    found['shortcuts'] = {a: keys[a] if isinstance(keys.get(a), str) and parse_shortcut(keys[a]) else default
                          for a, default in SHORTCUTS.items()}
    found['overlay_at'] = _place(data.get('overlay_at'))  # None until it is dragged
    found['game_exe'] = data['game_exe'] if isinstance(data.get('game_exe'), str) else ''
    return found


def valid_preferences(data) -> dict:
    """What ui.json keeps. Every usable value stays; one bad field must not cost the others."""
    if not isinstance(data, dict):
        raise ValueError('invalid structure')
    data = {**data, 'mode': OLD_MODES.get(str(data.get('mode')), data.get('mode'))}
    checks = {
        **{key: valid_region(data.get(key)) for key in ('region', 'party_region', 'target_region', 'members_region')},
        'screen': _place(data.get('screen')) is not None,
        'mode': data.get('mode') in MODES,
        'tesseract': isinstance(data.get('tesseract'), str),
        'opacity': _number(data.get('opacity')) and 0.3 <= data['opacity'] <= 1,
        'overlay_x': _number(data.get('overlay_x')),
        'overlay_y': _number(data.get('overlay_y')),
    }
    if not isinstance(data.get('panels'), dict) and checks['overlay_x'] and checks['overlay_y']:
        data = {**data, 'panels': {'party': [data['overlay_x'], data['overlay_y']]}}  # single overlay before 0.9
    return {**load(data), **{key: data[key] for key, usable in checks.items() if usable}}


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
