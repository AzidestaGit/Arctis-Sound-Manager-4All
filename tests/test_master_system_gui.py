# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings toggles and mixer cards for System sounds and the Master mix."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication

from arctis_sound_manager import app_lists
from arctis_sound_manager import output_priority as op
from arctis_sound_manager.gui import output_priority_editor as ed
from arctis_sound_manager.settings import GeneralSettings


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(op, "OUTPUT_PRIORITY_FILE", tmp_path / "p.json")
    monkeypatch.setattr(app_lists, "APP_LISTS_FILE", tmp_path / "apps.json")
    monkeypatch.setattr(ed, "_apply_now", lambda: None)
    sent = []
    from arctis_sound_manager.gui import dbus_wrapper
    monkeypatch.setattr(dbus_wrapper.DbusWrapper, "change_setting",
                        staticmethod(lambda name, value: sent.append((name, value))))
    yield sent
    for name in ("master_mix_enabled", "system_channel_enabled"):
        ed.set_routing_flag(name, False)


def test_toggles_start_off_and_save_and_undo(isolated):
    calls = []
    section = ed.AudioRoutingSection(sinks_provider=lambda: [],
                                     on_channels_changed=lambda: calls.append(1))
    assert section.master_toggle.box.isChecked() is False
    assert section.system_toggle.box.isChecked() is False

    section.master_toggle.box.setChecked(True)
    assert GeneralSettings.read_from_file().master_mix_enabled is True
    assert ("master_mix_enabled", True) in isolated
    section.master_toggle.box.setChecked(False)
    assert GeneralSettings.read_from_file().master_mix_enabled is False
    assert calls == [1, 1]

    section.system_toggle.box.setChecked(True)
    assert GeneralSettings.read_from_file().system_channel_enabled is True
    again = ed.AudioRoutingSection(sinks_provider=lambda: [])  # survives a restart
    assert again.system_toggle.box.isChecked() is True


def test_system_list_editor_has_defaults_and_its_own_reset():
    section = ed.AudioRoutingSection(sinks_provider=lambda: [])
    names = [section.system_apps.list.item(i).text()
             for i in range(section.system_apps.list.count())]
    assert "plasmashell" in names and "gsound" in names
    section.system_apps.name_edit.setText("My Notifier")
    section.system_apps._add()
    section.media_apps.name_edit.setText("My Player")
    section.media_apps._add()
    section.system_apps._reset()
    assert not app_lists.is_system_app("My Notifier")
    assert app_lists.is_media_app("My Player")


@pytest.fixture
def page():
    from arctis_sound_manager.gui.home_page import HomePage
    widget = HomePage()
    yield widget
    widget.deleteLater()


def test_cards_hidden_by_default_and_follow_the_settings(page):
    assert page._system_card.isHidden() and page._mix_card.isHidden()
    ed.set_routing_flag("system_channel_enabled", True)
    ed.set_routing_flag("master_mix_enabled", True)
    page.apply_optional_cards_visibility()
    assert not page._system_card.isHidden()
    assert not page._mix_card.isHidden()
    ed.set_routing_flag("master_mix_enabled", False)
    page.apply_optional_cards_visibility()
    assert page._mix_card.isHidden()


def test_mix_readout_names_the_device():
    from arctis_sound_manager.gui.home_page import master_mix_readout
    pebble = SimpleNamespace(index=4, name="alsa_output.pebble", description="Pebble V3")
    out = SimpleNamespace(sink=4, proplist={"node.name": "Arctis_Master_sink_out"})
    assert master_mix_readout([pebble], [out], True)[0] == "→ Pebble V3"
    assert master_mix_readout([pebble], [], True)[0] == "Not playing anywhere yet"
    assert master_mix_readout([pebble], [out], False)[0] == "Starting…"
