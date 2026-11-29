# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""Output device picker for a Sonar channel tab (Game/Chat/Media/Aux, #262).

The Channels page used to be the only place to send a channel's audio
somewhere other than the headset — a control that had nothing to do with EQ
sitting on the mixer instead of with the rest of that channel's settings.
This puts the same picker in the Equalizer tab, next to the EQ it already
lets you tune, and the Channels page combo is retired once every channel has
one here.

Deliberately simpler than :class:`~arctis_sound_manager.gui.output_selector.
OutputSelector`: no preference memory, no automatic fallback ladder. Those
exist there because the Output channel *is* its destination — losing it
means silence with nothing else to point at. These four channels already
have a destination (the headset) the moment their chosen device disappears,
so a plain "send it here, or here by default" picker is enough.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

import arctis_sound_manager.gui.theme as _theme
from arctis_sound_manager import channel_listeners, device_state
from arctis_sound_manager.gui.qt_widgets.no_wheel_combo import NoWheelComboBox
from arctis_sound_manager.gui.channel_outputs import (
    add_listening_device, channel_output_options, describe_channel_routing,
    load_channel_outputs, remove_listening_device, set_channel_output,
    set_listening_device_surround,
)
from arctis_sound_manager.i18n import I18n

logger = logging.getLogger("ChannelOutputSelector")


def _tr(key: str, fallback: str) -> str:
    try:
        value = I18n.translate("ui", key)
    except Exception:
        return fallback
    return fallback if not value or value == key else value


class ChannelOutputSelector(QWidget):
    """Output device picker plus optional per-channel listening devices."""

    target_changed = Signal(str)
    listeners_changed = Signal()

    def __init__(self, channel: str, parent=None):
        super().__init__(parent)
        self._channel = channel
        self._devices: list[tuple[str, str]] = []
        self._current = ""
        self._listeners: list[dict] = []
        self._suppress = False

        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        self._label = QLabel(_tr("output_device", "Output device:"))
        self._label.setStyleSheet(
            f"color: {_theme.c('TEXT_SECONDARY')}; background: transparent;")
        row.addWidget(self._label)

        self._combo = NoWheelComboBox()
        self._combo.setMinimumWidth(240)
        self._combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._combo.activated.connect(self._on_picked)
        row.addWidget(self._combo)
        row.addStretch(1)
        outer.addLayout(row)

        listeners_row = QHBoxLayout()
        listeners_row.setContentsMargins(0, 0, 0, 0)
        listeners_row.setSpacing(6)

        self._listeners_label = QLabel(_tr("listening_devices", "Listening devices:"))
        self._listeners_label.setStyleSheet(
            f"color: {_theme.c('TEXT_SECONDARY')}; background: transparent;")
        listeners_row.addWidget(self._listeners_label)

        self._listeners_box = QHBoxLayout()
        self._listeners_box.setContentsMargins(0, 0, 0, 0)
        self._listeners_box.setSpacing(6)
        listeners_row.addLayout(self._listeners_box)

        self._add_listener_btn = QPushButton(_tr("add_listening_device", "+ Add listening device"))
        self._add_listener_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_listener_btn.clicked.connect(self._on_add_listener_clicked)
        listeners_row.addWidget(self._add_listener_btn)
        listeners_row.addStretch(1)
        outer.addLayout(listeners_row)

        self._live_route_lbl = QLabel("")
        self._live_route_lbl.setStyleSheet(
            f"color: {_theme.c('TEXT_SECONDARY')}; font-size: 8.5pt; background: transparent;")
        self._live_route_lbl.hide()
        outer.addWidget(self._live_route_lbl)
        self._style_listener_button()

        # Devices appear and vanish without warning — earbuds go in a case, a
        # dock is unplugged — so the list is re-read on a timer rather than
        # only when the page is built. Same cadence as OutputSelector.
        self._timer = QTimer(self)
        self._timer.setInterval(5000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()

        self.refresh()

    def _style_listener_button(self) -> None:
        self._add_listener_btn.setStyleSheet(
            f"QPushButton {{ background-color: {_theme.c('BG_BUTTON')}; "
            f"color: {_theme.c('TEXT_PRIMARY')}; border: 1px solid {_theme.c('BORDER')}; "
            f"border-radius: 6px; padding: 3px 10px; font-size: 9pt; }}"
            f"QPushButton:hover {{ border-color: {_theme.c('ACCENT')}; }}"
        )

    def _device_label(self, sink_id: str) -> str:
        for dev_id, label in self._devices:
            if dev_id == sink_id:
                return label
        return sink_id

    def _rebuild_listeners_ui(self) -> None:
        while self._listeners_box.count():
            item = self._listeners_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

        stereo_lbl = _tr("listener_stereo", "Stereo")
        surround_lbl = _tr("listener_surround", "Surround")
        supports_surround = self._channel != "chat"

        for entry in self._listeners:
            sink = entry["sink"]
            surround = bool(entry.get("surround", False))
            chip = QWidget()
            chip_l = QHBoxLayout(chip)
            chip_l.setContentsMargins(6, 2, 6, 2)
            chip_l.setSpacing(4)
            chip.setStyleSheet(
                f"QWidget {{ background-color: {_theme.c('BG_CARD')}; "
                f"border: 1px solid {_theme.c('BORDER')}; border-radius: 6px; }}"
            )
            lbl = QLabel(self._device_label(sink))
            lbl.setStyleSheet(
                f"border: none; color: {_theme.c('TEXT_PRIMARY')}; font-size: 9pt;"
            )
            chip_l.addWidget(lbl)

            if supports_surround:
                mode_btn = QPushButton(surround_lbl if surround else stereo_lbl)
                mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                mode_btn.setToolTip("Stereo is recommended for speakers; Surround enables HeSuVi.")
                mode_btn.setStyleSheet(
                    f"QPushButton {{ border: none; border-radius: 4px; padding: 1px 6px; "
                    f"font-size: 8.5pt; background-color: {_theme.c('ACCENT') if surround else _theme.c('BG_BUTTON')}; "
                    f"color: {_theme.c('TEXT_PRIMARY')}; }}"
                )
                mode_btn.clicked.connect(
                    lambda _=False, s=sink, nxt=(not surround): self._on_toggle_listener_surround(s, nxt)
                )
                chip_l.addWidget(mode_btn)

            rm_btn = QPushButton("×")
            rm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            rm_btn.setFixedWidth(18)
            rm_btn.setStyleSheet(
                f"QPushButton {{ border: none; color: {_theme.c('TEXT_SECONDARY')}; font-weight: bold; }}"
                f"QPushButton:hover {{ color: {_theme.c('TEXT_PRIMARY')}; }}"
            )
            rm_btn.clicked.connect(lambda _=False, s=sink: self._on_remove_listener(s))
            chip_l.addWidget(rm_btn)
            self._listeners_box.addWidget(chip)

    def _available_listener_options(self) -> list[tuple[str, str]]:
        active = {e["sink"] for e in self._listeners}
        return [
            (dev_id, label)
            for dev_id, label in self._devices
            if dev_id and dev_id != self._current and dev_id not in active
        ]

    def _on_add_listener_clicked(self) -> None:
        choices = self._available_listener_options()
        if not choices:
            return
        menu = QMenu(self)
        for dev_id, label in choices:
            act = menu.addAction(label)
            act.triggered.connect(lambda _=False, s=dev_id: self._on_add_listener(s))
        menu.exec(self._add_listener_btn.mapToGlobal(self._add_listener_btn.rect().bottomLeft()))

    def _on_add_listener(self, sink: str) -> None:
        if add_listening_device(self._channel, sink, surround=False):
            self.refresh()
            self.listeners_changed.emit()

    def _on_remove_listener(self, sink: str) -> None:
        if remove_listening_device(self._channel, sink):
            self.refresh()
            self.listeners_changed.emit()

    def _on_toggle_listener_surround(self, sink: str, surround: bool) -> None:
        if set_listening_device_surround(self._channel, sink, surround):
            self.refresh()
            self.listeners_changed.emit()

    def _available(self) -> list[tuple[str, str]]:
        try:
            import pulsectl
        except ImportError:
            return []
        try:
            with pulsectl.Pulse("asm-channel-output-selector") as pulse:
                return channel_output_options(pulse.sink_list())
        except Exception as exc:
            logger.debug("could not list outputs: %s", exc)
            return []

    def refresh(self) -> None:
        devices = self._available()
        devices_changed = devices != self._devices
        if devices_changed:
            self._devices = devices
            self._rebuild_combo()

        current = load_channel_outputs().get(self._channel, "")
        if current != self._current:
            self._current = current
            self._select(current)

        listeners = channel_listeners.get_channel_listeners(self._channel)
        if listeners != self._listeners or devices_changed:
            self._listeners = listeners
            self._rebuild_listeners_ui()
        self._add_listener_btn.setEnabled(bool(self._available_listener_options()))
        self._refresh_live_route_note()

    def _refresh_live_route_note(self) -> None:
        try:
            short, tip = describe_channel_routing(
                self._channel,
                self._devices,
                headset_online=device_state.is_headset_online(),
            )
        except Exception:
            self._live_route_lbl.hide()
            return
        if short and (bool(self._listeners) or short != self._combo.currentText()):
            prefix = _tr("live_route_prefix", "Active route: {route}")
            self._live_route_lbl.setText(prefix.format(route=short))
            self._live_route_lbl.setToolTip(tip)
            self._live_route_lbl.show()
        else:
            self._live_route_lbl.hide()

    def _rebuild_combo(self) -> None:
        self._suppress = True
        try:
            self._combo.clear()
            for device_id, label in self._devices:
                self._combo.addItem(label, device_id)
        finally:
            self._suppress = False
        self._select(self._current)

    def _select(self, device_id: str) -> None:
        self._suppress = True
        try:
            index = self._combo.findData(device_id)
            if index >= 0:
                self._combo.setCurrentIndex(index)
        finally:
            self._suppress = False

    def _on_picked(self, index: int) -> None:
        if self._suppress:
            return
        device_id = self._combo.itemData(index) or ""
        self._current = device_id
        set_channel_output(self._channel, device_id or None)
        self._refresh_live_route_note()
        self.target_changed.emit(device_id)

    # ── API for the Channels page card button ─────────────────────────────────

    def options(self) -> list[tuple[str, str]]:
        """(device id, label) pairs this picker offers right now."""
        self.refresh()
        return list(self._devices)

    def current_id(self) -> str | None:
        return self._current

    def current_label(self) -> str:
        """Name of the device currently selected, as the combo shows it."""
        return self._combo.currentText()

    def pick(self, device_id: str) -> None:
        """Choose *device_id* exactly as if it were picked in the combo."""
        index = self._combo.findData(device_id)
        if index < 0:
            return
        self._select(device_id)
        self._on_picked(index)

    def apply_theme(self, t=None) -> None:
        self._label.setStyleSheet(
            f"color: {_theme.c('TEXT_SECONDARY')}; background: transparent;")
        self._listeners_label.setStyleSheet(
            f"color: {_theme.c('TEXT_SECONDARY')}; background: transparent;")
        self._live_route_lbl.setStyleSheet(
            f"color: {_theme.c('TEXT_SECONDARY')}; font-size: 8.5pt; background: transparent;")
        self._style_listener_button()
        self._rebuild_listeners_ui()

    def shutdown(self) -> None:
        self._timer.stop()
