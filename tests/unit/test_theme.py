"""llocal's colours: light, dark or as Windows is set, and an accent that stays readable on both backgrounds."""
import pytest
from hypothesis import given, strategies as strategy

from app.theme import BACKGROUNDS, contrast, readable, rgb, set_theme, theme


def test_without_a_choice_the_page_follows_windows_with_its_own_colors():
    assert theme() == {'mode': 'system', 'accent': None, 'colors': None}


def test_a_dark_green_stays_in_light_mode_and_turns_lighter_in_dark_mode_with_readable_button_text():
    chosen = set_theme(mode='dark', accent='#1F5C3A')
    assert chosen['mode'] == 'dark' and chosen['accent'] == '#1f5c3a'
    assert chosen['colors']['light'] == {'accent': '#1f5c3a', 'accentFg': '#ffffff', 'adjusted': False}
    dark = chosen['colors']['dark']
    assert dark['adjusted'] and dark['accentFg'] == '#ffffff'
    assert min(contrast(rgb(dark['accent']), rgb(background)) for background in BACKGROUNDS['dark']) >= 3
    assert theme() == chosen


def test_one_part_changes_and_the_other_stays_and_default_brings_back_llocals_own_accent():
    set_theme(mode='light', accent='#7b4fc9')
    assert set_theme(mode='system')['accent'] == '#7b4fc9'
    assert set_theme(accent='default') == {'mode': 'system', 'accent': None, 'colors': None}


def test_a_wrong_mode_or_colour_is_refused_with_one_sentence_and_changes_nothing():
    with pytest.raises(ValueError, match='^mode is system, light or dark.$'):
        set_theme(mode='green')
    with pytest.raises(ValueError, match=r'^accent is a colour as #rrggbb, like #1f5c3a for dark green, or "default".$'):
        set_theme(accent='dark green')
    assert theme()['accent'] is None


@given(strategy.from_regex(r'#[0-9a-f]{6}', fullmatch=True))
def test_every_accent_is_made_readable_on_both_backgrounds_of_each_mode(accent):
    for mode, backgrounds in BACKGROUNDS.items():
        colors = readable(accent, backgrounds)
        assert min(contrast(rgb(colors['accent']), rgb(background)) for background in backgrounds) >= 3, mode
