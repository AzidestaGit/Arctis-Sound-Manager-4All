# SPDX-License-Identifier: GPL-3.0-or-later
"""Equalizer Simple view: presets map onto the macro sliders; advanced stuff is folded."""
from __future__ import annotations

import configparser
from pathlib import Path

import pytest

from arctis_sound_manager.gui.eq_simple import SIMPLE_PRESETS, matching_preset
from arctis_sound_manager.lang_sanitize import sanitize_ini_text

EN = Path(__file__).parent.parent / "src" / "arctis_sound_manager" / "lang" / "en.ini"


def test_every_preset_is_found_by_its_own_numbers():
    for key, (_n, _h, vals) in SIMPLE_PRESETS.items():
        assert matching_preset(*vals) == key


def test_unknown_numbers_match_nothing():
    assert matching_preset(1.3, -2.0, 0.4) is None


def test_presets_stay_inside_the_macro_slider_range():
    for _n, _h, vals in SIMPLE_PRESETS.values():
        assert all(-12.0 <= v <= 12.0 for v in vals)


def test_en_ini_has_every_simple_view_key():
    p = configparser.RawConfigParser(strict=True)
    p.read_string(sanitize_ini_text(EN.read_text(encoding="utf-8")))
    for key in SIMPLE_PRESETS:
        assert p.get("ui", f"eq_simple_{key}")
        assert p.get("ui", f"eq_simple_{key}_hint")
    for key in ("eq_simple_title", "eq_simple_intro", "eq_more"):
        assert p.get("ui", key)


@pytest.fixture()
def channel_widget(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from arctis_sound_manager.gui import sonar_page
    monkeypatch.setattr(sonar_page, "_CFG", tmp_path)
    w = sonar_page.SonarChannelWidget("game")
    monkeypatch.setattr(w, "_schedule_apply", lambda *a, **k: None)
    return w


def test_more_fold_starts_closed_and_opens(channel_widget):
    w = channel_widget
    assert not w._more_btn.isChecked()
    assert w._more_body.isHidden()
    w._more_btn.setChecked(True)
    assert not w._more_body.isHidden()
    # nothing removed: the old controls still exist inside the fold
    assert w._more_body.isAncestorOf(w._eq_widget)
    assert w._more_body.isAncestorOf(w._preset_bar)


def test_clicking_a_style_moves_the_sliders(channel_widget):
    w = channel_widget
    w._simple_btns["bass"].click()
    assert w._macros.get_values() == SIMPLE_PRESETS["bass"][2]
    assert w._simple_btns["bass"].isChecked()
    w._simple_btns["natural"].click()
    assert w._macros.get_values() == (0.0, 0.0, 0.0)
    assert not w._simple_btns["bass"].isChecked()
