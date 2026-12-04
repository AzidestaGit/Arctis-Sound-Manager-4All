# SPDX-License-Identifier: GPL-3.0-or-later
"""Where a hover tip goes: above the pointer, or below at the top edge."""
from arctis_sound_manager.gui.tooltip_above import GAP, place_tip_above

SCREEN = (0, 0, 1920, 1080)


def test_tip_sits_above_the_pointer():
    x, y, above = place_tip_above((500, 500), (100, 40), SCREEN)
    assert above
    assert y + 40 + GAP == 500          # bottom of tip is GAP above pointer
    assert x == 450                     # centred on the pointer


def test_tip_flips_below_at_top_edge():
    x, y, above = place_tip_above((500, 20), (100, 40), SCREEN)
    assert not above
    assert y > 20


def test_tip_stays_inside_left_and_right_edges():
    assert place_tip_above((5, 500), (100, 40), SCREEN)[0] == 0
    assert place_tip_above((1915, 500), (100, 40), SCREEN)[0] == 1820


def test_tip_exactly_fitting_stays_above():
    _, y, above = place_tip_above((500, 40 + GAP), (100, 40), SCREEN)
    assert above and y == 0
