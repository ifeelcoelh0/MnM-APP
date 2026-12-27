"""Shared version, metric names and number formats for every view."""
APP_NAME = 'M&M Companion'
APP_VERSION = '0.9.0-beta5'
MODES = ['DPS 60s', 'HPS 60s', 'DPS sessão', 'HPS sessão', 'Dano total', 'Cura total', 'Dano recebido']


def mode_label(mode: str, window_s: int) -> str:
    """'60s' is the stored name of the recent window, whatever its length."""
    return {'DPS 60s': f'DPS, últimos {window_s} s', 'HPS 60s': f'Cura/s, últimos {window_s} s',
            'DPS sessão': 'DPS da sessão', 'HPS sessão': 'Cura/s da sessão'}.get(mode, mode)


def fmt_number(n):
    """1 234 or 12,5"""
    return f'{n:,.1f}'.replace(',', ' ').replace('.', ',') if isinstance(n, float) else f'{int(n):,}'.replace(',', ' ')


def fmt_clock(seconds: float) -> str:
    s = int(seconds)
    return f'{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}' if s >= 3600 else f'{s // 60}:{s % 60:02d}'
