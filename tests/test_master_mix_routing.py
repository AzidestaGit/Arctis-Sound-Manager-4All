# SPDX-License-Identifier: GPL-3.0-or-later
"""Master mix: every channel joins Arctis_Master, Master picks the device.

All PipeWire access is faked: these tests never touch real audio.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from arctis_sound_manager import device_state
from arctis_sound_manager import output_priority as op
from arctis_sound_manager import sonar_to_pipewire as s2p
from arctis_sound_manager.scripts import video_router

HEADSET = "alsa_output.usb-SteelSeries_Arctis_Pro_Wireless-00.analog-stereo"
CHAT_PCM = "alsa_output.usb-SteelSeries_Arctis_Pro_Wireless-00.mono-chat"
PEBBLE = "alsa_output.usb-ACTIONS_Pebble_V3-00.analog-stereo"
RECEIVER = "alsa_output.pci-0000_01_00.1.hdmi-surround71"
MASTER = s2p.MASTER_SINK


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(op, "OUTPUT_PRIORITY_FILE", tmp_path / "output_priority.json")
    monkeypatch.setattr(s2p, "CHANNEL_OUTPUTS_FILE", tmp_path / "channel_output_devices.json")
    monkeypatch.setattr(video_router, "CHANNEL_OUTPUTS_FILE", tmp_path / "channel_output_devices.json")
    yield
    device_state.set_headset_online(True)


@pytest.fixture
def master(monkeypatch):
    state = {"on": True}
    monkeypatch.setattr(s2p, "_master_mix_enabled", lambda: state["on"])
    return state


def _graph(present):
    return patch.multiple(
        "arctis_sound_manager.pw_utils",
        pw_node_exists=lambda name, data=None: name in present,
        resolve_sink_node_name=lambda name, data=None: "",
    )


def _dest(channel, present):
    with patch.object(s2p, "_get_physical_out_game", return_value=HEADSET), \
         patch.object(s2p, "_get_physical_out_chat", return_value=CHAT_PCM), \
         patch("arctis_sound_manager.routing_rules.evaluate_channel_rule", return_value=None), \
         _graph(present):
        return s2p.channel_destination(channel)


@pytest.mark.parametrize("channel", ["game", "chat", "media", "aux", "system"])
def test_every_member_joins_master(master, channel):
    assert _dest(channel, [HEADSET, CHAT_PCM, MASTER]) == MASTER


def test_output_channel_keeps_its_own_device(master):
    assert _dest("output", [HEADSET, MASTER]) == HEADSET


def test_off_is_the_old_routing(master):
    master["on"] = False
    assert _dest("game", [HEADSET, MASTER]) == HEADSET
    assert _dest("chat", [HEADSET, CHAT_PCM, MASTER]) == CHAT_PCM


def test_master_sink_missing_falls_back_to_old_routing(master):
    """Turning the setting on before the sink exists must not link to nothing."""
    assert _dest("game", [HEADSET]) == HEADSET


def test_master_goes_to_stereo_headset_not_mono_chat_pcm(master):
    assert _dest("master", [HEADSET, CHAT_PCM, MASTER]) == HEADSET


def test_master_follows_the_priority_list(master):
    op.save_output_priority([{"sink": HEADSET, "arctis": True},
                             {"sink": PEBBLE, "arctis": False}])
    assert _dest("master", [HEADSET, PEBBLE, MASTER]) == HEADSET
    device_state.set_headset_online(False)
    assert _dest("master", [HEADSET, PEBBLE, MASTER]) == PEBBLE


def test_member_listeners_still_mirror_before_master(master):
    with patch.object(s2p, "_get_physical_out_game", return_value=HEADSET), \
         patch.object(s2p, "_get_physical_out_chat", return_value=CHAT_PCM), \
         patch("arctis_sound_manager.channel_listeners.get_channel_listeners",
               return_value=[{"sink": PEBBLE, "surround": False}]), \
         patch("arctis_sound_manager.routing_rules.evaluate_channel_rule", return_value=None), \
         _graph([HEADSET, PEBBLE, MASTER]):
        assert s2p._channel_listeners_split("game", MASTER) == ([PEBBLE], [])


def _target(master_device, spatial):
    """Where the Game EQ goes while Game feeds Master and Master ends on *master_device*."""
    present = {MASTER, master_device, s2p._downmix_input_node("game"),
               s2p._hesuvi_input_node("game")}
    counts = {MASTER: 8, RECEIVER: 8, HEADSET: 2}
    with patch.object(s2p, "channel_destination",
                      side_effect=lambda ch, data=None: master_device if ch == "master" else MASTER), \
         patch("arctis_sound_manager.pw_utils.node_input_channel_count",
               side_effect=lambda name, data=None: counts.get(name)), \
         patch("arctis_sound_manager.pw_utils.pw_node_exists",
               side_effect=lambda name, data=None: name in present), \
         patch.object(s2p, "_passthrough_level_gains", return_value=None):
        return s2p._spatial_eq_target("game", spatial, MASTER, None)


def test_hesuvi_stays_before_master_on_a_headset():
    assert _target(HEADSET, spatial=True) == (s2p._hesuvi_input_node("game"), True)


def test_stereo_downmix_before_master_on_a_headset():
    assert _target(HEADSET, spatial=False) == (s2p._downmix_input_node("game"), False)


def test_seven_one_passes_through_master_to_a_receiver():
    assert _target(RECEIVER, spatial=True) == (MASTER, False)


def test_router_keeps_channels_alive_when_the_list_has_a_live_speaker():
    op.save_output_priority([{"sink": HEADSET, "arctis": True},
                             {"sink": PEBBLE, "arctis": False}])
    live = video_router.live_channel_sinks({HEADSET, PEBBLE, "Arctis_Game", MASTER})
    assert {"Arctis_Game", "Arctis_Chat", "Arctis_Media", MASTER} <= live


def test_router_list_with_nothing_on_adds_nothing():
    op.save_output_priority([{"sink": HEADSET, "arctis": True}])
    assert "Arctis_Game" not in video_router.live_channel_sinks({HEADSET})
