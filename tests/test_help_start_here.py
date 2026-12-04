# SPDX-License-Identifier: GPL-3.0-or-later
"""The Help page opens with a short 'Start here' box, in plain words."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QLabel, QWidget  # noqa: E402

from arctis_sound_manager.gui import help_page as hp  # noqa: E402


def test_start_here_names_the_sidebar_pages_in_four_lines():
    lines = hp.START_HERE["en"]["lines"]
    assert len(lines) == 4
    text = " ".join(lines)
    for page in ("Channels", "Equalizer", "Headset", "Settings", "Help"):
        assert page in text


def test_start_here_is_the_first_card_in_every_language():
    QApplication.instance() or QApplication([])
    page = hp.HelpPage()
    for lang in hp.HELP_CONTENT:
        page._set_language(lang)
        first = page._content_layout.itemAt(0).widget()
        assert isinstance(first, QWidget) and first.objectName() == "helpStart"
        assert first.findChild(QLabel, "helpHeading").text()


def test_opening_text_has_no_jargon():
    body = hp.HELP_CONTENT["en"]["sections"][0]["body"] + hp.HELP_CONTENT["en"]["sections"][1]["body"]
    for word in ("D-Bus", "systemd", "HID", "asm-daemon", "terminal"):
        assert word not in body
