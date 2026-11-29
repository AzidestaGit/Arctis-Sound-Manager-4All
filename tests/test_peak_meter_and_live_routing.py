# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for passive stereo peak meters and live channel routing readouts."""
from __future__ import annotations

import math
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from arctis_sound_manager import channel_listeners as cl
from arctis_sound_manager import device_state, pw_utils, routing_rules
from arctis_sound_manager.gui import channel_outputs as co
from arctis_sound_manager.gui import home_page
from arctis_sound_manager.gui.peak_meter import (
    PeakLevelMonitor,
    StereoLevelMeter,
    level_to_meter_fraction,
)
from arctis_sound_manager.settings import GeneralSettings


def _app():
    return QApplication.instance() or QApplication([])


def _sink(name: str, index: int, desc: str = "", vol: float = 0.8, **props):
    return SimpleNamespace(
        name=name,
        index=index,
        description=desc or name,
        state="running",
        monitor_source_name=f"{name}.monitor",
        monitor_source=index + 100,
        volume=SimpleNamespace(value_flat=vol, values=[vol, vol]),
        proplist={"node.name": name, "node.description": desc or name, **props},
    )


def _source(name: str, index: int, desc: str = "", vol: float = 0.7):
    return SimpleNamespace(
        name=name,
        index=index,
        description=desc or name,
        volume=SimpleNamespace(value_flat=vol, values=[vol]),
        proplist={"node.name": name, "node.description": desc or name},
    )


# ── 1. Perceptual dBFS curve ──────────────────────────────────────────────────


def test_level_to_meter_fraction_dbfs_curve():
    assert level_to_meter_fraction(0.0) == 0.0
    assert level_to_meter_fraction(-0.5) == 0.0
    assert level_to_meter_fraction(float("nan")) == 0.0
    assert level_to_meter_fraction(10 ** (-48.0 / 20.0)) == 0.0
    assert level_to_meter_fraction(10 ** (-24.0 / 20.0)) == pytest.approx(0.5, abs=0.01)
    assert level_to_meter_fraction(1.0) == 1.0
    assert level_to_meter_fraction(2.5) == 1.0


# ── 2. StereoLevelMeter ballistics & paint ────────────────────────────────────


def test_stereo_level_meter_attack_decay_hold_reset_and_paint():
    _app()
    meter = StereoLevelMeter("#04C5A8")
    meter.resize(12, 140)

    # Instant attack
    meter.set_levels(0.5, 0.25)
    fl, fr = meter.levels_fraction()
    assert fl == pytest.approx(level_to_meter_fraction(0.5), abs=1e-4)
    assert fr == pytest.approx(level_to_meter_fraction(0.25), abs=1e-4)
    assert meter.hold_fraction() == (fl, fr)

    # Offscreen paint smoke test with active bars & peak-hold caps
    pix = meter.grab()
    assert not pix.isNull()
    assert pix.width() == 12

    # Smooth decay on silence while peak-hold holds for _HOLD_TICKS frames
    meter.set_levels(0.0, 0.0)
    fl2, fr2 = meter.levels_fraction()
    assert 0.0 < fl2 < fl
    assert meter.hold_fraction()[0] == pytest.approx(fl, abs=1e-4)

    # Advance past hold window so both bars and holds decay to zero
    for _ in range(60):
        meter.set_levels(0.0, 0.0)
    assert meter.levels_fraction() == (0.0, 0.0)
    assert meter.hold_fraction() == (0.0, 0.0)

    # Reset zeroes immediately
    meter.set_levels(1.0, 1.0)
    assert meter.levels_fraction() == (1.0, 1.0)
    meter.reset()
    assert meter.levels_fraction() == (0.0, 0.0)
    assert meter.hold_fraction() == (0.0, 0.0)
    meter.deleteLater()


# ── 3. PeakLevelMonitor sample latch, suspend decay, stop ─────────────────────


def test_peak_level_monitor_latch_and_suspend_decay():
    mon = PeakLevelMonitor()
    mon.set_targets({"game": ("Arctis_Game.monitor", 101)})

    mon.record_sample("game", 0.3, 0.2, now=10.00)
    mon.record_sample("game", 0.8, 0.4, now=10.02)
    # First read returns latched peak across callbacks
    assert mon.levels(now=10.03)["game"] == (0.8, 0.4)

    # Within 80 ms of last callback, holds steady without premature drop
    assert mon.levels(now=10.09)["game"] == (0.8, 0.4)

    # After 80 ms with no callbacks (e.g. PipeWire auto-suspend), decays smoothly to 0
    decayed = mon.levels(now=10.25)["game"]
    assert 0.0 < decayed[0] < 0.8
    assert mon.levels(now=11.0)["game"] == (0.0, 0.0)

    # stop() clears readings and is safe to call repeatedly
    mon.stop()
    mon.stop()
    assert mon.levels() == {}
    assert not mon.is_running()


# ── 4. Internal stream classification ─────────────────────────────────────────


def test_peak_meter_streams_are_classified_as_internal():
    assert pw_utils.is_asm_internal_stream("asm-peak-game") is True
    assert pw_utils.is_asm_internal_stream("asm-peak-mic") is True
    assert home_page.HomePage._is_asm_internal_node("asm-peak-media") is True


# ── 5. device_state.clear() resets _headset_online ────────────────────────────


def test_device_state_clear_resets_headset_online():
    try:
        device_state.set_headset_online(False)
        assert device_state.is_headset_online() is False
        device_state.clear()
        assert device_state.is_headset_online() is True
    finally:
        device_state.set_headset_online(True)


# ── 6. describe_channel_routing ───────────────────────────────────────────────


@pytest.fixture
def routing_files(tmp_path, monkeypatch):
    monkeypatch.setattr(co, "CHANNEL_OUTPUTS_FILE", tmp_path / "channel_output_devices.json")
    monkeypatch.setattr(cl, "CHANNEL_LISTENERS_FILE", tmp_path / "channel_listeners.json")
    monkeypatch.setattr(routing_rules, "ROUTING_RULES_FILE", tmp_path / "routing_rules.j2")
    device_state.clear()
    yield tmp_path
    device_state.clear()


def test_describe_channel_routing_online_fallback_and_listeners(routing_files, monkeypatch):
    headset = _sink(
        "alsa_output.usb-SteelSeries_Arctis_Nova_Pro_Wireless-00.analog-stereo",
        1,
        desc="Arctis Nova Pro Wireless",
        **{"device.vendor.id": "0x1038"},
    )
    pebble = _sink(
        "alsa_output.usb-ACTIONS_Pebble_V3-00.analog-stereo",
        2,
        desc="Pebble V3 Analog Stereo",
    )
    sinks = [headset, pebble]

    monkeypatch.setattr(
        GeneralSettings,
        "read_from_file",
        staticmethod(lambda: SimpleNamespace(
            redirect_audio_on_disconnect=True,
            redirect_disconnect_mode=1,
            redirect_audio_on_disconnect_device=pebble.name,
            redirect_disconnect_surround=False,
        )),
    )

    # Headset online, default routing
    short, tip = co.describe_channel_routing("game", sinks, headset_online=True)
    assert short == "Arctis Nova Pro Wireless"
    assert "Primary output: Arctis Nova Pro Wireless" in tip

    # Headset offline + Endpoint-Swap (Stereo on game, no spatial tag on chat)
    short_off, tip_off = co.describe_channel_routing("game", sinks, headset_online=False)
    assert short_off == "↳ Pebble V3 Analog Stereo (Stereo)"
    assert "fallback while headset offline" in tip_off
    assert "Stereo" in tip_off

    short_chat, _ = co.describe_channel_routing("chat", sinks, headset_online=False)
    assert short_chat == "↳ Pebble V3 Analog Stereo"

    # Headset online + active stereo listener + offline listener
    cl.add_channel_listener("game", pebble.name, surround=False)
    cl.add_channel_listener("game", "bluez_output.unplugged", surround=True)
    short_l, tip_l = co.describe_channel_routing("game", sinks, headset_online=True)
    assert short_l == "Arctis Nova Pro Wireless + Pebble V3 Analog Stereo"
    assert "Pebble V3 Analog Stereo (Stereo)" in tip_l
    assert "bluez_output.unplugged (offline)" in tip_l


# ── 7. HomePage integration ───────────────────────────────────────────────────


def test_home_page_poll_updates_live_routing_and_meter_targets(routing_files, monkeypatch):
    _app()
    headset = _sink(
        "alsa_output.usb-SteelSeries_Arctis_Nova_Pro_Wireless-00.analog-stereo",
        1,
        desc="Arctis Nova Pro Wireless",
        **{"device.vendor.id": "0x1038"},
    )
    pebble = _sink(
        "alsa_output.usb-ACTIONS_Pebble_V3-00.analog-stereo",
        2,
        desc="Pebble V3 Analog Stereo",
    )
    game = _sink("Arctis_Game", 10, desc="Arctis Game")
    chat = _sink("Arctis_Chat", 11, desc="Arctis Chat")
    media = _sink("Arctis_Media", 12, desc="Arctis Media")
    mic = _source("effect_output.sonar-micro-eq", 20, desc="Sonar Mic")

    class _FakePulse:
        def sink_list(self):
            return [headset, pebble, game, chat, media]

        def sink_input_list(self):
            return []

        def source_list(self):
            return [mic]

        def source_output_list(self):
            return []

        def server_info(self):
            return SimpleNamespace(default_source_name=mic.name)

    monkeypatch.setattr(home_page, "get_native_streams", lambda: [])
    monkeypatch.setattr(home_page, "mix_stream_levels", lambda pulse: {})
    monkeypatch.setattr(
        GeneralSettings,
        "read_from_file",
        staticmethod(lambda: SimpleNamespace(
            redirect_audio_on_disconnect=True,
            redirect_disconnect_mode=1,
            redirect_audio_on_disconnect_device=pebble.name,
            redirect_disconnect_surround=False,
            aux_enabled=False,
            output_channel_visible=True,
            streamer_mode=False,
            hidden_channels=[],
            chatmix_channels_or_default=lambda: ["game"],
        )),
    )

    page = home_page.HomePage()
    try:
        assert not page._peak_monitor.is_running()
        page._pulse = _FakePulse()
        page._headset_online = False
        page._poll_volumes()

        assert not page._game_card._output_lbl.isHidden()
        assert page._game_card._output_lbl._full == "↳ Pebble V3 Analog Stereo (Stereo)"
        assert page._chat_card._output_lbl._full == "↳ Pebble V3 Analog Stereo"

        targets = page._peak_monitor.targets()
        assert targets["game"][0] == "Arctis_Game.monitor"
        assert targets["chat"][0] == "Arctis_Chat.monitor"
        assert targets["media"][0] == "Arctis_Media.monitor"
        assert targets["master"][0] == f"{headset.name}.monitor"
        assert targets["mic"][0] == "effect_output.sonar-micro-eq"
        assert not page._peak_monitor.is_running()

        page._peak_monitor.record_sample("game", 0.5, 0.5)
        page._tick_meters()
        assert page._game_card._level_meter.levels_fraction()[0] > 0.5

        page.shutdown()
        assert page._game_card._level_meter.levels_fraction() == (0.0, 0.0)
    finally:
        page.shutdown()
        page.deleteLater()


def test_describe_channel_routing_resolves_node_nick_fallback(routing_files, monkeypatch):
    headset = _sink(
        "alsa_output.usb-SteelSeries_Arctis_Nova_Pro_Wireless-00.analog-stereo",
        1,
        desc="Arctis Nova Pro Wireless",
        **{"device.vendor.id": "0x1038", "node.nick": "Arctis Nova Pro Wireless"},
    )
    pebble = _sink(
        "alsa_output.usb-ACTIONS_Pebble_V3-00.analog-stereo",
        2,
        desc="Pebble V3 Analog Stereo",
        **{"node.nick": "Pebble V3"},
    )
    monkeypatch.setattr(
        GeneralSettings,
        "read_from_file",
        staticmethod(lambda: SimpleNamespace(
            redirect_audio_on_disconnect=True,
            redirect_disconnect_mode=1,
            redirect_audio_on_disconnect_device="Pebble V3",  # saved as node.nick!
            redirect_disconnect_surround=False,
        )),
    )

    short, tip = co.describe_channel_routing("game", [headset, pebble], headset_online=False)
    assert short == "↳ Pebble V3 Analog Stereo (Stereo)"
    assert "fallback while headset offline" in tip


def test_audio_card_direct_listeners_menu_add_toggle_and_remove(routing_files, monkeypatch):
    _app()
    dbus_calls = []
    import sys
    monkeypatch.setitem(
        sys.modules,
        "arctis_sound_manager.gui.dbus_wrapper",
        SimpleNamespace(
            DbusWrapper=SimpleNamespace(apply_channel_outputs=lambda: dbus_calls.append(True))
        ),
    )

    pebble_id = "alsa_output.usb-ACTIONS_Pebble_V3-00.analog-stereo"
    changed = []
    card = home_page.AudioCard("Game", "#04C5A8")
    try:
        card.enable_listeners(
            "game",
            lambda: [("", "Arctis Nova Pro Wireless"), (pebble_id, "Pebble V3 Analog Stereo")],
            lambda ch: changed.append(ch),
        )
        assert not card._listeners_btn.isHidden()
        assert card._listeners_btn.text() == "+"
        assert "padding: 0px" in card._listeners_btn.styleSheet()

        # Add listener via menu
        menu = card._build_listeners_menu()
        add_act = next(a for a in menu.actions() if a.text() == "Pebble V3 Analog Stereo")
        add_act.trigger()
        assert cl.get_channel_listeners("game") == [{"sink": pebble_id, "surround": False}]
        assert card._listeners_btn.text() == "+1"
        assert len(dbus_calls) == 1

        # Toggle Stereo -> Surround via submenu
        menu2 = card._build_listeners_menu()
        sub = next(a.menu() for a in menu2.actions() if a.menu() is not None)
        toggle_act = next(a for a in sub.actions() if "Surround" in a.text())
        toggle_act.trigger()
        assert cl.get_channel_listeners("game") == [{"sink": pebble_id, "surround": True}]

        # Remove via submenu
        menu3 = card._build_listeners_menu()
        sub3 = next(a.menu() for a in menu3.actions() if a.menu() is not None)
        rm_act = next(a for a in sub3.actions() if a.text() == "Remove")
        rm_act.trigger()
        assert cl.get_channel_listeners("game") == []
        assert card._listeners_btn.text() == "+"
        assert changed == ["game", "game", "game"]
    finally:
        card.deleteLater()
