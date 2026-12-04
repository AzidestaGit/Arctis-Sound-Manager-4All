# SPDX-License-Identifier: GPL-3.0-or-later

"""Settings > Audio Routing: the output priority list and the app lists.

Output priority: add a device from the outputs the computer has right now,
remove it, move it up or down, or reset. Each row shows a plain status (On,
Off, Not found) and which device plays right now. An empty list is the
default: ASM picks on its own, the way it always has.

App lists: which app names go to Media and to Chat on their own. Add, remove,
reset to the built-in names.

Every change is saved at once, so it survives a restart.
"""
from __future__ import annotations

import logging

from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton,
    QVBoxLayout, QWidget,
)

from arctis_sound_manager import app_lists, output_priority
from arctis_sound_manager.gui.qt_widgets.q_toggle import QToggle
from arctis_sound_manager.i18n import I18n
from arctis_sound_manager.power_status import HeadsetPower

logger = logging.getLogger(__name__)


def _t(key: str) -> str:
    return I18n.translate("ui", key)


def move_entry(entries: list[dict], index: int, delta: int) -> list[dict]:
    """Return a copy of *entries* with the item at *index* moved by *delta* places."""
    target = index + delta
    if not (0 <= index < len(entries) and 0 <= target < len(entries)):
        return list(entries)
    out = list(entries)
    out[index], out[target] = out[target], out[index]
    return out


def entry_status(entry: dict, present: set[str], headset_on: bool) -> str:
    """"on", "off" or "missing" for one list row."""
    if entry["sink"] not in present:
        return "missing"
    if entry["arctis"] and not headset_on:
        return "off"
    return "on"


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
        self._sinks: list[tuple[str, str, bool]] = []
        # The GUI's own device_state is empty (it lives in the daemon), so the
        # headset's power comes from the daemon's status reports instead.
        # Unknown counts as on, the same as the daemon does.
        self._headset_on = True

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        layout.addWidget(QLabel(_t("output_priority")))
        hint = QLabel(_t("output_priority_hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.list = QListWidget()
        self.list.setMinimumHeight(90)
        layout.addWidget(self.list)
        self.empty_lbl = QLabel(_t("output_priority_empty"))
        self.empty_lbl.setWordWrap(True)
        layout.addWidget(self.empty_lbl)

        buttons = QHBoxLayout()
        self.up_btn = QPushButton(_t("output_priority_up"))
        self.down_btn = QPushButton(_t("output_priority_down"))
        self.remove_btn = QPushButton(_t("output_priority_remove"))
        self.reset_btn = QPushButton(_t("output_priority_reset"))
        for b in (self.up_btn, self.down_btn, self.remove_btn, self.reset_btn):
            buttons.addWidget(b)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        add_row = QHBoxLayout()
        self.add_combo = QComboBox()
        self.add_btn = QPushButton(_t("output_priority_add"))
        self.refresh_btn = QPushButton(_t("output_priority_refresh"))
        add_row.addWidget(self.add_combo, 1)
        add_row.addWidget(self.add_btn)
        add_row.addWidget(self.refresh_btn)
        layout.addLayout(add_row)

        self.up_btn.clicked.connect(lambda: self._move(-1))
        self.down_btn.clicked.connect(lambda: self._move(1))
        self.remove_btn.clicked.connect(self._remove)
        self.reset_btn.clicked.connect(self._reset)
        self.add_btn.clicked.connect(self._add)
        self.refresh_btn.clicked.connect(self.refresh)
        self.refresh()

    def set_headset_power(self, power: HeadsetPower) -> None:
        on = power != HeadsetPower.OFF
        if on != self._headset_on:
            self._headset_on = on
            self._render()

    def refresh(self) -> None:
        self._sinks = self._sinks_provider()
        self._render()

    def _render(self) -> None:
        labels = {name: label for name, label, _ in self._sinks}
        present = set(labels)
        entries = output_priority.load_output_priority()
        playing = output_priority.pick_output(entries, self._headset_on, present)
        row = self.list.currentRow()
        self.list.clear()
        for i, e in enumerate(entries, 1):
            status = _t(f"output_priority_status_{entry_status(e, present, self._headset_on)}")
            if e["sink"] == playing:
                status = _t("output_priority_status_playing")
            self.list.addItem(f"{i}. {labels.get(e['sink'], e['sink'])}  —  {status}")
        if 0 <= row < self.list.count():
            self.list.setCurrentRow(row)
        self.list.setVisible(bool(entries))
        self.empty_lbl.setVisible(not entries)
        listed = {e["sink"] for e in entries}
        self.add_combo.clear()
        for name, label, arctis in self._sinks:
            if name not in listed:
                self.add_combo.addItem(label, (name, arctis))
        self.add_btn.setEnabled(self.add_combo.count() > 0)
        self.reset_btn.setEnabled(bool(entries))

    def _save(self, entries: list[dict], select: int | None = None) -> None:
        output_priority.save_output_priority(entries)
        _apply_now()
        self._render()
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
            self._save(entries, select=min(row, len(entries) - 1))

    def _reset(self) -> None:
        self._save([])

    def _add(self) -> None:
        data = self.add_combo.currentData()
        if not data:
            return
        name, arctis = data
        entries = output_priority.load_output_priority()
        entries.append({"sink": name, "arctis": bool(arctis)})
        self._save(entries, select=len(entries) - 1)


class AppListEditor(QWidget):
    """Names of apps that go to one channel ("media" or "chat") on their own."""

    def __init__(self, kind: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._kind = kind
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.addWidget(QLabel(_t(f"app_list_{kind}")))
        hint = QLabel(_t("app_list_hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.list = QListWidget()
        self.list.setMinimumHeight(90)
        layout.addWidget(self.list)

        row = QHBoxLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText(_t("app_list_placeholder"))
        self.add_btn = QPushButton(_t("app_list_add"))
        self.remove_btn = QPushButton(_t("output_priority_remove"))
        self.reset_btn = QPushButton(_t("app_list_reset"))
        row.addWidget(self.name_edit, 1)
        for b in (self.add_btn, self.remove_btn, self.reset_btn):
            row.addWidget(b)
        layout.addLayout(row)

        self.add_btn.clicked.connect(self._add)
        self.name_edit.returnPressed.connect(self._add)
        self.remove_btn.clicked.connect(self._remove)
        self.reset_btn.clicked.connect(self._reset)
        self.refresh()

    def refresh(self) -> None:
        self.list.clear()
        self.list.addItems(app_lists.app_names(self._kind))

    def _add(self) -> None:
        if app_lists.add_app(self._kind, self.name_edit.text()):
            self.name_edit.clear()
            self._changed()

    def _remove(self) -> None:
        item = self.list.currentItem()
        if item is not None and app_lists.remove_app(self._kind, item.text()):
            self._changed()

    def _reset(self) -> None:
        app_lists.reset_app_lists(self._kind)
        self._changed()

    def _changed(self) -> None:
        # The other list on the page may have changed too (a name moved).
        parent = self.parentWidget()
        for sib in (parent.findChildren(AppListEditor) if parent else [self]):
            sib.refresh()


def set_routing_flag(name: str, on: bool) -> None:
    """Save an on/off routing setting and tell the daemon, like the Aux toggle.

    Both writes: the file so the choice survives a restart even with the
    daemon down, the D-Bus call so the daemon rebuilds the sinks now.
    """
    try:
        from arctis_sound_manager.settings import GeneralSettings
        gs = GeneralSettings.read_from_file()
        setattr(gs, name, bool(on))
        gs.write_to_file()
    except Exception:
        logger.warning("could not save %s", name, exc_info=True)
    try:
        from arctis_sound_manager.gui.dbus_wrapper import DbusWrapper
        DbusWrapper.change_setting(name, bool(on))
    except Exception:
        logger.debug("could not tell the daemon about %s", name, exc_info=True)


def _read_flag(name: str) -> bool:
    try:
        from arctis_sound_manager.settings import GeneralSettings
        return bool(getattr(GeneralSettings.read_from_file(), name, False))
    except Exception:
        return False


class RoutingToggle(QWidget):
    """An on/off switch with a one-line plain hint under it."""

    def __init__(self, setting: str, label_key: str, hint_key: str,
                 parent: QWidget | None = None, on_changed=None):
        super().__init__(parent)
        self._setting = setting
        self._on_changed = on_changed
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        self.box = QToggle(is_checkbox=True, text=_t(label_key))
        self.box.setChecked(_read_flag(setting))
        hint = QLabel(_t(hint_key))
        hint.setWordWrap(True)
        layout.addWidget(self.box)
        layout.addWidget(hint)
        self.box.toggled.connect(self._toggled)

    def _toggled(self, on: bool) -> None:
        set_routing_flag(self._setting, on)
        if self._on_changed is not None:
            self._on_changed()


class AudioRoutingSection(QWidget):
    """Everything in the Audio Routing card."""

    def __init__(self, parent: QWidget | None = None, sinks_provider=current_sinks,
                 on_channels_changed=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.priority = OutputPriorityEditor(self, sinks_provider=sinks_provider)
        self.master_toggle = RoutingToggle(
            "master_mix_enabled", "master_mix_toggle", "master_mix_toggle_hint",
            self, on_channels_changed)
        self.system_toggle = RoutingToggle(
            "system_channel_enabled", "system_sounds_toggle", "system_sounds_toggle_hint",
            self, on_channels_changed)
        self.media_apps = AppListEditor("media", self)
        self.chat_apps = AppListEditor("chat", self)
        self.system_apps = AppListEditor("system", self)
        for w in (self.priority, self.master_toggle, self.system_toggle,
                  self.media_apps, self.chat_apps, self.system_apps):
            layout.addWidget(w)
