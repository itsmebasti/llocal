"""The page's colours: light, dark or as Windows is set, and an accent colour kept readable on both backgrounds."""
import colorsys
import re

from .config import read_settings, write_settings

# Note: these are --panel and --bg of each mode in web/app.css.
BACKGROUNDS = {'light': ('#ffffff', '#f4f5f2'), 'dark': ('#1d2120', '#151817')}
TEXT_COLORS = ('#ffffff', '#102019')
MODES = ('system', 'light', 'dark')
LEAST_CONTRAST = 3


def theme():
    chosen = read_settings().get('theme', {})
    accent = chosen.get('accent')
    return {'mode': chosen.get('mode', 'system'), 'accent': accent,
            'colors': {mode: readable(accent, backgrounds) for mode, backgrounds in BACKGROUNDS.items()} if accent else None}


def set_theme(mode=None, accent=None):
    if mode is not None and mode not in MODES:
        raise ValueError('mode is system, light or dark.')
    if accent is not None and accent != 'default' and not re.fullmatch(r'#[0-9a-fA-F]{6}', accent):
        raise ValueError('accent is a colour as #rrggbb, like #1f5c3a for dark green, or "default".')
    settings = read_settings()
    chosen = {**settings.get('theme', {}), **({'mode': mode} if mode else {})}
    if accent == 'default':
        chosen.pop('accent', None)
    elif accent:
        chosen['accent'] = accent.lower()
    write_settings({**settings, 'theme': chosen})
    return theme()


def readable(accent, backgrounds):
    """The accent with its hue and saturation, darker or lighter until it stands out from both backgrounds, and the text colour for buttons in it."""
    hue, lightness, saturation = colorsys.rgb_to_hls(*rgb(accent))
    step = -0.02 if luminance(rgb(backgrounds[0])) > 0.5 else 0.02
    color = rgb(accent)
    while min(contrast(color, rgb(background)) for background in backgrounds) < LEAST_CONTRAST and 0 <= lightness + step <= 1:
        lightness += step
        color = rgb(hex_color(colorsys.hls_to_rgb(hue, lightness, saturation)))
    text = max(TEXT_COLORS, key=lambda candidate: contrast(color, rgb(candidate)))
    return {'accent': hex_color(color), 'accentFg': text, 'adjusted': hex_color(color) != accent.lower()}


def rgb(color):
    return tuple(int(color[index:index + 2], 16) / 255 for index in (1, 3, 5))


def hex_color(color):
    return '#' + ''.join(f'{round(part * 255):02x}' for part in color)


def contrast(first, second):
    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def luminance(color):
    linear = [part / 12.92 if part <= 0.03928 else ((part + 0.055) / 1.055) ** 2.4 for part in color]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
