# SPDX-License-Identifier: GPL-3.0-or-later
"""The plain-language labels in en.ini. Only display text changed; keys did not."""
from __future__ import annotations

import configparser
from pathlib import Path

import pytest

from arctis_sound_manager.lang_sanitize import sanitize_ini_text

EN = Path(__file__).parent.parent / "src" / "arctis_sound_manager" / "lang" / "en.ini"


@pytest.fixture(scope="module")
def en():
    p = configparser.RawConfigParser(strict=True)
    p.read_string(sanitize_ini_text(EN.read_text(encoding="utf-8")))
    return p


@pytest.mark.parametrize("section,key,text", [
    ("ui", "devices", "Headset"),
    ("ui", "master", "Headset volume"),
    ("ui", "output", "Speakers / HDMI"),
    ("ui", "listening_devices", "Also play on:"),
    ("settings", "sonar_enabled", "Smart sound (Sonar)"),
])
def test_label_text(en, section, key, text):
    assert en.get(section, key) == text


def test_hint_keys_exist_for_each_channel(en):
    for ch in ("master", "game", "chat", "media", "aux", "output"):
        assert en.get("ui", f"hint_{ch}").strip()


def test_channel_hint_falls_back_to_english_when_key_missing():
    from arctis_sound_manager.gui.home_page import channel_hint
    assert channel_hint("media")  # never empty for a known channel
    assert channel_hint("nope") == ""


def test_offline_card_is_greyed_and_says_offline_then_recovers():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from arctis_sound_manager.gui.home_page import AudioCard
    card = AudioCard("Game", "#ffffff")
    card.set_volume(40)
    card.set_disconnected()
    assert card.is_offline()
    assert card._pct_label.text() == "Offline"
    assert not card._slider.isEnabled()
    card.set_connected()
    assert not card.is_offline()
    assert card._pct_label.text() == "40%"
    assert card._slider.isEnabled()
