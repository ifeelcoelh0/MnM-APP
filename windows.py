"""The in-game combat windows being read, and which one each result comes from.

PERSONAL shows everything about the user; PARTY shows the damage of the others.
COMBINED is a single window with everything, as in the versions before 0.9.
"""
COMBINED, PERSONAL, PARTY = '', 'personal', 'party'
TARGET, MEMBERS = 'target', 'members'  # not chat: see game_frames.py
TITLES = {COMBINED: 'Combat window', PERSONAL: 'Personal window', PARTY: 'Party window', TARGET: 'Target', MEMBERS: 'Party list'}


def valid_region(region) -> bool:
    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    return (isinstance(region, dict) and all(number(region.get(k)) for k in ('left', 'top', 'width', 'height'))
            and region['width'] > 0 and region['height'] > 0)


def counts_here(window: str, owner: str, kind: str, player: str) -> bool:
    """Whether this window is the one that counts this result.

    With two windows the same hit may be visible in both. Everything about the
    user, and all healing, counts only from the personal window; what the
    others deal and take counts only from the party window.
    """
    if window == COMBINED:
        return True
    personal = owner == player or kind == 'healing'
    return personal if window == PERSONAL else not personal


def covered(rect: tuple[int, int, int, int], regions: dict[str, dict]) -> list[str]:
    """Windows whose reading area is under `rect` (left, top, width, height)."""
    left, top, width, height = rect
    return [name for name, r in regions.items() if r
            and left < r['left'] + r['width'] and r['left'] < left + width
            and top < r['top'] + r['height'] and r['top'] < top + height]
