# SPDX-License-Identifier: GPL-3.0-or-later
"""The priority list decides channel_destination() and the disconnect fallback."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from arctis_sound_manager import device_state
from arctis_sound_manager import output_priority as op
from arctis_sound_manager import sonar_to_pipewire as s2p

HEADSET = "alsa_output.usb-SteelSeries_Arctis_Pro_Wireless-00.analog-stereo"
CHAT_PCM = "alsa_output.usb-SteelSeries_Arctis_Pro_Wireless-00.mono-chat"
PEBBLE = "alsa_output.usb-ACTIONS_Pebble_V3-00.analog-stereo"
TV = "alsa_output.pci-0000_01_00.1.hdmi-stereo"

LIST = [
    {"sink": HEADSET, "arctis": True},
    {"sink": PEBBLE, "arctis": False},
    {"sink": TV, "arctis": False},
]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(op, "OUTPUT_PRIORITY_FILE", tmp_path / "output_priority.json")
    monkeypatch.setattr(s2p, "CHANNEL_OUTPUTS_FILE", tmp_path / "channel_output_devices.json")
    yield
    device_state.set_headset_online(True)


def _resolve(channel, present):
    with patch.object(s2p, "_get_physical_out_game", return_value=HEADSET), \
         patch.object(s2p, "_get_physical_out_chat", return_value=CHAT_PCM), \
         patch("arctis_sound_manager.pw_utils.pw_node_exists",
               side_effect=lambda name, data=None: name in present), \
         patch("arctis_sound_manager.pw_utils.resolve_sink_node_name", return_value=""):
        return s2p.channel_destination(channel)


def test_empty_list_keeps_old_behaviour():
    assert _resolve("game", [HEADSET, PEBBLE]) == HEADSET


def test_headset_first_when_online():
    op.save_output_priority(LIST)
    device_state.set_headset_online(True)
    assert _resolve("game", [HEADSET, PEBBLE, TV]) == HEADSET


def test_chat_uses_its_own_pcm_for_the_headset_entry():
    op.save_output_priority(LIST)
    assert _resolve("chat", [HEADSET, PEBBLE]) == CHAT_PCM


def test_headset_off_goes_to_second_even_though_dac_sink_exists():
    op.save_output_priority(LIST)
    device_state.set_headset_online(False)
    assert _resolve("game", [HEADSET, PEBBLE, TV]) == PEBBLE


def test_second_missing_goes_to_third():
    op.save_output_priority(LIST)
    device_state.set_headset_online(False)
    assert _resolve("media", [HEADSET, TV]) == TV


def test_nothing_on_falls_back_to_old_behaviour():
    op.save_output_priority(LIST)
    device_state.set_headset_online(False)
    assert _resolve("game", [HEADSET]) == HEADSET


def test_per_channel_choice_still_wins(tmp_path):
    op.save_output_priority(LIST)
    (tmp_path / "channel_output_devices.json").write_text(json.dumps({"game": TV}))
    assert _resolve("game", [HEADSET, PEBBLE, TV]) == TV


def _fake_core(sink_names):
    from arctis_sound_manager.core import CoreEngine
    core = SimpleNamespace(
        pa_audio_manager=SimpleNamespace(sink_list_wrapper=lambda: [
            SimpleNamespace(name=n, proplist={"device.priority": "1", "device.vendor.id": "0x1038" if "SteelSeries" in n else "0"})
            for n in sink_names]),
        _ARCTIS_OWNED_SINK_NAMES=set(),
        logger=SimpleNamespace(warning=lambda *a, **k: None),
    )
    return lambda: CoreEngine._fallback_disconnect_sink(core)


def test_disconnect_fallback_uses_the_list():
    op.save_output_priority(LIST)
    device_state.set_headset_online(False)
    assert _fake_core([HEADSET, TV, PEBBLE])() == PEBBLE


def test_disconnect_fallback_without_list_is_old_behaviour():
    device_state.set_headset_online(False)
    assert _fake_core([HEADSET, TV])() == TV


def _listeners(present, listeners):
    with patch.object(s2p, "_get_physical_out_game", return_value=HEADSET), \
         patch.object(s2p, "_get_physical_out_chat", return_value=CHAT_PCM), \
         patch("arctis_sound_manager.channel_listeners.get_channel_listeners",
               return_value=listeners), \
         patch("arctis_sound_manager.routing_rules.evaluate_channel_rule", return_value=None), \
         patch("arctis_sound_manager.pw_utils.pw_node_exists",
               side_effect=lambda name, data=None: name in present):
        return s2p._channel_listeners_split("media", TV)


def test_arctis_listener_skipped_while_headset_off_but_dac_present():
    device_state.set_headset_online(False)
    entries = [{"sink": HEADSET, "surround": False}, {"sink": PEBBLE, "surround": False}]
    assert _listeners([HEADSET, PEBBLE], entries) == ([PEBBLE], [])


def test_arctis_listener_kept_while_headset_on():
    device_state.set_headset_online(True)
    entries = [{"sink": HEADSET, "surround": False}, {"sink": PEBBLE, "surround": False}]
    assert _listeners([HEADSET, PEBBLE], entries) == ([HEADSET, PEBBLE], [])
