# SPDX-License-Identifier: GPL-3.0-or-later
"""Every on/off switch shows the word On or Off beside it; behaviour is unchanged."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QCheckBox  # noqa: E402

from arctis_sound_manager.gui.qt_widgets.q_dual_state import QDualState  # noqa: E402
from arctis_sound_manager.gui.qt_widgets.q_toggle import QToggle  # noqa: E402


@pytest.fixture(autouse=True)
def _app():
    QApplication.instance() or QApplication([])


def test_on_off_switch_shows_its_word_and_is_wider_than_the_track():
    t = QToggle(is_checkbox=True)
    assert t.show_word
    assert t.width() > 60


def test_neutral_switch_and_dual_state_do_not_double_the_words():
    assert not QToggle().show_word
    d = QDualState(off_text="Off", on_text="On", init_state="left", accent=True)
    assert not d.toggle.show_word
    assert d.status_label.text() == "Off"


def test_caption_toggle_keeps_the_checkbox_api():
    t = QToggle(is_checkbox=True, text="Capture automatically")
    assert isinstance(t, QCheckBox)
    seen = []
    t.toggled.connect(seen.append)
    t.setChecked(True)
    assert seen == [True] and t.isChecked()
    assert t.sizeHint().width() > t._track_w + t._word_w()


def test_knob_rests_inside_the_track_whatever_the_caption():
    t = QToggle(is_checkbox=True, text="A long caption here")
    assert t._rest_position(False) == 3
    assert t._rest_position(True) == 60 - 3 - 22
    t.setCheckState(Qt.CheckState.Checked)
    assert t.circle_position == t._rest_position(True)
