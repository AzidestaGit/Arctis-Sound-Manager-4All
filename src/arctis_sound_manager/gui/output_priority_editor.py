# SPDX-License-Identifier: GPL-3.0-or-later

"""Editor for the output priority list (Settings > Audio Routing).

Add a device from the sinks PipeWire has right now, remove it, move it up or
down. Every change is written to ``output_priority.json`` at once and the
daemon is told to re-apply, so the list survives a restart.
"""
from __future__ import annotations

import logging

from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QListWidget, QPushButton, QVBoxLayout, QWidget,
)

from arctis_sound_manager import output_priority
from arctis_sound_manager.i18n import I18n

logger = logging.getLogger(__name__)


def move_entry(entries: list[dict], index: int, delta: int) -> list[dict]:
    """Return a copy of *entries* with the item at *index* moved by *delta* places."""
    target = index + delta
    if not (0 <= index < len(entries) and 0 <= target < len(entries)):
        return list(entries)
    out = list(entries)
    out[index], out[target] = out[target], out[index]
    return out


def _is_arctis(sink) -> bool:
    props = getattr(sink, "proplist", None) or {}
    return "SteelSeries" in (sink.name or "") or str(props.get("device.vendor.id", "")) == "0x1038"


def current_sinks() -> list[tuple[str, str, bool]]:
    """``(node_name, label, is_arctis)`` for every real output now (read-only)."""
    try:
        import pulsectl
        from arctis_sound_manager.pw_utils import (
            is_external_output_sink, sink_label, unstable_nicks,
        )
        with pulsectl.Pulse("asm-output-priority") as pulse:
            sinks = pulse.sink_list()
        unstable = unstable_nicks(sinks)
        return [(s.name, sink_label(s, unstable) or s.name, _is_arctis(s))
                for s in sinks if is_external_output_sink(s, allow_headset=True)]
    except Exception as exc:
        logger.debug("could not list outputs: %s", exc)
        return []


def _apply_now() -> None:
    try:
        from arctis_sound_manager.gui.dbus_wrapper import DbusWrapper
        DbusWrapper.apply_channel_outputs()
    except Exception:
        logger.exception("could not apply the output priority list")


class OutputPriorityEditor(QWidget):
    def __init__(self, parent: QWidget | None = None, sinks_provider=current_sinks):
        super().__init__(parent)
        self._sinks_provider = sinks_provider
        self._labels: dict[str, str] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        title = QLabel(I18n.translate("ui", "output_priority"))
        hint = QLabel(I18n.translate("ui", "output_priority_hint"))
        hint.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(hint)

        self.list = QListWidget()
        self.list.setMaximumHeight(130)
        layout.addWidget(self.list)

        buttons = QHBoxLayout()
        self.up_btn = QPushButton(I18n.translate("ui", "output_priority_up"))
        self.down_btn = QPushButton(I18n.translate("ui", "output_priority_down"))
        self.remove_btn = QPushButton(I18n.translate("ui", "output_priority_remove"))
        for b in (self.up_btn, self.down_btn, self.remove_btn):
            buttons.addWidget(b)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        add_row = QHBoxLayout()
        self.add_combo = QComboBox()
        self.add_btn = QPushButton(I18n.translate("ui", "output_priority_add"))
        add_row.addWidget(self.add_combo, 1)
        add_row.addWidget(self.add_btn)
        layout.addLayout(add_row)

        self.up_btn.clicked.connect(lambda: self._move(-1))
        self.down_btn.clicked.connect(lambda: self._move(1))
        self.remove_btn.clicked.connect(self._remove)
        self.add_btn.clicked.connect(self._add)
        self.refresh()

    def refresh(self) -> None:
        sinks = self._sinks_provider()
        self._labels = {name: label for name, label, _ in sinks}
        entries = output_priority.load_output_priority()
        self.list.clear()
        for i, e in enumerate(entries, 1):
            self.list.addItem(f"{i}. {self._labels.get(e['sink'], e['sink'])}")
        listed = {e["sink"] for e in entries}
        self.add_combo.clear()
        for name, label, arctis in sinks:
            if name not in listed:
                self.add_combo.addItem(label, (name, arctis))

    def _save(self, entries: list[dict], select: int | None = None) -> None:
        output_priority.save_output_priority(entries)
        _apply_now()
        self.refresh()
        if select is not None and 0 <= select < self.list.count():
            self.list.setCurrentRow(select)

    def _move(self, delta: int) -> None:
        row = self.list.currentRow()
        if row < 0:
            return
        entries = output_priority.load_output_priority()
        moved = move_entry(entries, row, delta)
        if moved != entries:
            self._save(moved, select=row + delta)

    def _remove(self) -> None:
        row = self.list.currentRow()
        entries = output_priority.load_output_priority()
        if 0 <= row < len(entries):
            del entries[row]
            self._save(entries)

    def _add(self) -> None:
        data = self.add_combo.currentData()
        if not data:
            return
        name, arctis = data
        entries = output_priority.load_output_priority()
        entries.append({"sink": name, "arctis": bool(arctis)})
        self._save(entries, select=len(entries) - 1)
