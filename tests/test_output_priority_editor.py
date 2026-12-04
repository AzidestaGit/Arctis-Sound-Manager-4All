# SPDX-License-Identifier: GPL-3.0-or-later
"""Audio Routing editors: add, reorder, remove, reset, status, survives restart."""
from __future__ import annotations

import pytest

from arctis_sound_manager import app_lists
from arctis_sound_manager import output_priority as op
from arctis_sound_manager.gui import output_priority_editor as ed
from arctis_sound_manager.power_status import HeadsetPower

SINKS = [("hs", "Arctis", True), ("pebble", "Pebble V3", False), ("tv", "TV", False)]


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(op, "OUTPUT_PRIORITY_FILE", tmp_path / "p.json")
    monkeypatch.setattr(app_lists, "APP_LISTS_FILE", tmp_path / "apps.json")
    monkeypatch.setattr(ed, "_apply_now", lambda: None)


def _sinks():
    return [e["sink"] for e in op.load_output_priority()]


def test_move_entry_edges():
    items = [{"sink": "a"}, {"sink": "b"}, {"sink": "c"}]
    assert ed.move_entry(items, 1, -1)[0]["sink"] == "b"
    assert ed.move_entry(items, 0, -1) == items
    assert ed.move_entry(items, 2, 1) == items


def test_entry_status():
    hs = {"sink": "hs", "arctis": True}
    assert ed.entry_status(hs, {"hs"}, True) == "on"
    assert ed.entry_status(hs, {"hs"}, False) == "off"
    assert ed.entry_status(hs, set(), True) == "missing"
    assert ed.entry_status({"sink": "tv", "arctis": False}, {"tv"}, False) == "on"


def test_add_move_remove_reset_and_reload(qapp):
    w = ed.OutputPriorityEditor(sinks_provider=lambda: SINKS)
    assert w.empty_lbl.isHidden() is False
    for _ in range(3):
        w._add()
    assert _sinks() == ["hs", "pebble", "tv"]
    assert op.load_output_priority()[0]["arctis"] is True
    assert w.add_combo.count() == 0

    w.list.setCurrentRow(2)
    w._move(-1)
    assert _sinks() == ["hs", "tv", "pebble"]

    w.list.setCurrentRow(0)
    w._remove()
    assert _sinks() == ["tv", "pebble"]

    again = ed.OutputPriorityEditor(sinks_provider=lambda: SINKS)  # "restart"
    assert again.list.count() == 2
    assert again.list.item(0).text().startswith("1. TV")

    again._reset()
    assert _sinks() == []
    assert again.list.count() == 0


def test_rows_show_plain_status(qapp):
    op.save_output_priority([{"sink": "hs", "arctis": True},
                             {"sink": "pebble", "arctis": False},
                             {"sink": "gone", "arctis": False}])
    w = ed.OutputPriorityEditor(sinks_provider=lambda: SINKS)
    texts = [w.list.item(i).text() for i in range(3)]
    assert texts[0].endswith("On, playing now")
    assert texts[1].endswith("On")
    assert texts[2].endswith("Not found")

    w.set_headset_power(HeadsetPower.OFF)
    texts = [w.list.item(i).text() for i in range(3)]
    assert texts[0].endswith("Off")
    assert texts[1].endswith("On, playing now")


def test_app_list_editor_add_remove_reset(qapp):
    section = ed.AudioRoutingSection(sinks_provider=lambda: SINKS)
    media = section.media_apps
    media.name_edit.setText("My Player")
    media._add()
    assert "My Player" in app_lists.app_names("media")
    assert app_lists.is_media_app("my player")

    media.list.setCurrentRow(app_lists.app_names("media").index("Spotify"))
    media._remove()
    assert not app_lists.is_media_app("Spotify")

    media._reset()
    assert app_lists.is_media_app("Spotify")
    assert not app_lists.is_media_app("My Player")
