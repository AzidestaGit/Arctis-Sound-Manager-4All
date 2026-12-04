# SPDX-License-Identifier: GPL-3.0-or-later
"""Output priority editor: add, reorder, remove, and it survives a restart."""
from __future__ import annotations

import pytest

from arctis_sound_manager import output_priority as op
from arctis_sound_manager.gui import output_priority_editor as ed

SINKS = [("hs", "Arctis", True), ("pebble", "Pebble V3", False), ("tv", "TV", False)]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(op, "OUTPUT_PRIORITY_FILE", tmp_path / "p.json")
    monkeypatch.setattr(ed, "_apply_now", lambda: None)


def test_move_entry_edges():
    items = [{"sink": "a"}, {"sink": "b"}, {"sink": "c"}]
    assert ed.move_entry(items, 1, -1)[0]["sink"] == "b"
    assert ed.move_entry(items, 0, -1) == items
    assert ed.move_entry(items, 2, 1) == items


def test_add_move_remove_and_reload(qtbot):
    w = ed.OutputPriorityEditor(sinks_provider=lambda: SINKS)
    qtbot.addWidget(w)
    for _ in range(3):
        w._add()
    assert [e["sink"] for e in op.load_output_priority()] == ["hs", "pebble", "tv"]
    assert op.load_output_priority()[0]["arctis"] is True
    assert w.add_combo.count() == 0

    w.list.setCurrentRow(2)
    w._move(-1)
    assert [e["sink"] for e in op.load_output_priority()] == ["hs", "tv", "pebble"]

    w.list.setCurrentRow(0)
    w._remove()
    assert [e["sink"] for e in op.load_output_priority()] == ["tv", "pebble"]

    # "restart": a fresh editor reads the saved file
    again = ed.OutputPriorityEditor(sinks_provider=lambda: SINKS)
    qtbot.addWidget(again)
    assert again.list.count() == 2
    assert again.list.item(0).text() == "1. TV"
