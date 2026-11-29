# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for Arctis-Sound-Manager-4All endpoint-swap, multi-listener, meter-path,
and Jinja2 routing features."""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from arctis_sound_manager import channel_listeners as cl
from arctis_sound_manager import device_state, routing_rules
from arctis_sound_manager import pw_utils
from arctis_sound_manager import sonar_to_pipewire as s2p
from arctis_sound_manager.scripts import video_router
from arctis_sound_manager.settings import GeneralSettings


def _pw_node(nid: int, name: str, mclass: str = "Audio/Sink", desc: str = "") -> dict:
    return {
        "id": nid,
        "type": "PipeWire:Interface:Node",
        "info": {"props": {"node.name": name, "media.class": mclass, "node.description": desc or name}},
    }


def _pw_port(pid: int, nid: int, direction: str, name: str, channel: str) -> dict:
    return {
        "id": pid,
        "type": "PipeWire:Interface:Port",
        "info": {
            "props": {
                "node.id": nid,
                "port.direction": direction,
                "port.name": name,
                "audio.channel": channel,
            }
        },
    }


def _pw_link(lid: int, out_node: int, out_port: int, in_node: int, in_port: int) -> dict:
    return {
        "id": lid,
        "type": "PipeWire:Interface:Link",
        "info": {
            "props": {
                "link.output.node": out_node,
                "link.output.port": out_port,
                "link.input.node": in_node,
                "link.input.port": in_port,
            }
        },
    }


def _ok_proc():
    return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")


# ── 1 & 2. pw_utils.ensure_loopback_link: extra_targets & meters ─────────────


def test_ensure_loopback_link_supports_extra_targets_and_deletes_unknown_stray(monkeypatch):
    data = [
        _pw_node(1, "src_node"),
        _pw_port(10, 1, "out", "output_FL", "FL"),
        _pw_port(11, 1, "out", "output_FR", "FR"),
        _pw_node(2, "primary_sink"),
        _pw_port(20, 2, "in", "playback_FL", "FL"),
        _pw_port(21, 2, "in", "playback_FR", "FR"),
        _pw_node(3, "listener_sink"),
        _pw_port(30, 3, "in", "playback_FL", "FL"),
        _pw_port(31, 3, "in", "playback_FR", "FR"),
        _pw_node(4, "stray_sink"),
        _pw_port(40, 4, "in", "playback_FL", "FL"),
        _pw_link(100, 1, 10, 4, 40),  # unknown stray link
    ]
    calls = []

    def fake_pw_link(out_port, in_port, delete=False):
        calls.append((out_port, in_port, delete))
        return _ok_proc()

    monkeypatch.setattr(pw_utils, "_pw_link", fake_pw_link)

    assert pw_utils.ensure_loopback_link("src_node", "primary_sink", data=data, extra_targets=("listener_sink",))
    assert (10, 40, True) in calls
    assert (10, 20, False) in calls
    assert (11, 21, False) in calls
    assert (10, 30, False) in calls
    assert (11, 31, False) in calls


def test_ensure_loopback_link_preserves_meters_and_skips_duplicate_direct_link(monkeypatch):
    data = [
        _pw_node(1, "src_node"),
        _pw_port(10, 1, "out", "output_FL", "FL"),
        _pw_port(11, 1, "out", "output_FR", "FR"),
        _pw_node(2, "Meter (2 ch)", mclass=""),
        _pw_port(20, 2, "in", "input_0", "FL"),
        _pw_port(21, 2, "in", "input_1", "FR"),
        _pw_port(22, 2, "out", "output_0", "FL"),
        _pw_port(23, 2, "out", "output_1", "FR"),
        _pw_node(3, "dst_sink"),
        _pw_port(30, 3, "in", "playback_FL", "FL"),
        _pw_port(31, 3, "in", "playback_FR", "FR"),
        _pw_link(100, 1, 10, 2, 20),
        _pw_link(101, 1, 11, 2, 21),
        _pw_link(102, 2, 22, 3, 30),
        _pw_link(103, 2, 23, 3, 31),
    ]
    calls = []
    monkeypatch.setattr(pw_utils, "_pw_link", lambda o, i, delete=False: calls.append((o, i, delete)) or _ok_proc())
    outcome = {}

    ok = pw_utils.ensure_loopback_link("src_node", "dst_sink", data=data, outcome=outcome)
    assert ok is True
    assert calls == [], "Must not delete meter links or add duplicate direct links"
    assert outcome == {"created": 0, "total": 2, "denied": 0}


# ── 3. channel_listeners persistence ─────────────────────────────────────────


def test_channel_listeners_crud(tmp_path, monkeypatch):
    monkeypatch.setattr(cl, "CHANNEL_LISTENERS_FILE", tmp_path / "channel_listeners.json")

    assert cl.get_channel_listeners("game") == []
    assert cl.add_channel_listener("game", "pebble", surround=False) is True
    assert cl.add_channel_listener("game", "pebble", surround=False) is False  # duplicate guard
    assert cl.get_channel_listeners("game") == [{"sink": "pebble", "surround": False}]

    assert cl.set_listener_surround("game", "pebble", True) is True
    assert cl.get_channel_listeners("game") == [{"sink": "pebble", "surround": True}]

    assert cl.remove_channel_listener("game", "pebble") is True
    assert cl.load_channel_listeners() == {}

    (tmp_path / "channel_listeners.json").write_text("{corrupt")
    assert cl.load_channel_listeners() == {}


# ── 4. sonar_to_pipewire endpoint-swap & multi-listener routing ──────────────


@pytest.fixture
def routing_env(tmp_path, monkeypatch):
    monkeypatch.setattr(s2p, "CHANNEL_OUTPUTS_FILE", tmp_path / "channel_output_devices.json")
    monkeypatch.setattr(cl, "CHANNEL_LISTENERS_FILE", tmp_path / "channel_listeners.json")
    monkeypatch.setattr(routing_rules, "ROUTING_RULES_FILE", tmp_path / "routing_rules.j2")
    monkeypatch.setattr(s2p, "_get_physical_out_game", lambda: "headset_game")
    monkeypatch.setattr(s2p, "_get_physical_out_chat", lambda: "headset_chat")
    monkeypatch.setattr(s2p, "_spatial_enabled", lambda ch: True)
    monkeypatch.setattr(s2p, "_spatial_mode", lambda ch: "headphones")
    monkeypatch.setattr(s2p, "_spatial_auto", lambda ch: False)
    monkeypatch.setattr(pw_utils, "pw_node_exists", lambda name, data=None: True)
    monkeypatch.setattr(pw_utils, "node_input_channel_count", lambda name, data=None: 2)
    monkeypatch.setattr(pw_utils, "sink_has_multichannel_stream", lambda name, data=None: False)
    device_state.set_headset_online(True)
    yield
    device_state.set_headset_online(True)


def test_endpoint_swap_on_disconnect_stereo_vs_surround(routing_env, monkeypatch):
    state = {"redir": True, "mode": 1, "dev": "pebble", "surr": False}
    monkeypatch.setattr(
        s2p, "_read_disconnect_routing_settings",
        lambda: (state["redir"], state["mode"], state["dev"], state["surr"]),
    )

    eq_calls = []
    out_calls = []
    multi_calls = []
    monkeypatch.setattr(
        pw_utils, "ensure_loopback_link",
        lambda src, dst, data=None, outcome=None, extra_targets=(): out_calls.append((src, dst, tuple(extra_targets))) or True,
    )
    monkeypatch.setattr(
        pw_utils, "ensure_multi_output_links",
        lambda src, dsts, data=None: multi_calls.append((src, tuple(dsts))) or True,
    )

    # Headset ON -> destination is headset, HeSuVi feeds headset
    device_state.set_headset_online(True)
    assert s2p.channel_destination("game") == "headset_game"
    s2p.ensure_spatial_eq_links(("game",), data=[])
    assert out_calls[-1] == ("effect_output.sonar-game-eq", "effect_input.virtual-surround-7.1-hesuvi", ())

    # Headset OFF + mode 1 + surround=False -> destination is Pebble, Stereo Downmix, HeSuVi unlinked
    out_calls.clear()
    eq_calls.clear()
    multi_calls.clear()
    device_state.set_headset_online(False)
    assert s2p.channel_destination("game") == "pebble"
    assert s2p.channel_destination("chat") == "pebble"
    s2p.ensure_spatial_eq_links(("game",), data=[])
    assert out_calls[-1] == ("effect_output.sonar-game-eq", "effect_input.sonar-game-downmix", ())
    s2p.ensure_physical_output_links(data=[])
    assert ("effect_output.virtual-surround-7.1-hesuvi", ()) in multi_calls
    assert ("effect_output.sonar-game-downmix", "pebble", ()) in out_calls

    # Headset OFF + mode 1 + surround=True -> HeSuVi feeds Pebble
    out_calls.clear()
    multi_calls.clear()
    state["surr"] = True
    s2p.ensure_spatial_eq_links(("game",), data=[])
    assert out_calls[-1] == ("effect_output.sonar-game-eq", "effect_input.virtual-surround-7.1-hesuvi", ())
    s2p.ensure_physical_output_links(data=[])
    assert ("effect_output.virtual-surround-7.1-hesuvi", "pebble", ()) in out_calls
    assert ("effect_output.sonar-game-downmix", ()) in multi_calls


def test_headset_on_with_stereo_listener_avoids_double_summing(routing_env, monkeypatch):
    monkeypatch.setattr(s2p, "_read_disconnect_routing_settings", lambda: (False, 0, "", False))
    cl.add_channel_listener("game", "pebble", surround=False)

    calls = []
    monkeypatch.setattr(
        pw_utils, "ensure_loopback_link",
        lambda src, dst, data=None, outcome=None, extra_targets=(): calls.append((src, dst, tuple(extra_targets))) or True,
    )
    monkeypatch.setattr(pw_utils, "ensure_multi_output_links", lambda *a, **k: True)

    device_state.set_headset_online(True)
    s2p.ensure_spatial_eq_links(("game",), data=[])
    assert calls[-1] == (
        "effect_output.sonar-game-eq",
        "effect_input.virtual-surround-7.1-hesuvi",
        ("effect_input.sonar-game-downmix",),
    )

    calls.clear()
    s2p.ensure_physical_output_links(data=[])
    assert ("effect_output.virtual-surround-7.1-hesuvi", "headset_game", ()) in calls
    assert ("effect_output.sonar-game-downmix", "pebble", ()) in calls


def test_headset_on_with_surround_listener_shares_hesuvi(routing_env, monkeypatch):
    monkeypatch.setattr(s2p, "_read_disconnect_routing_settings", lambda: (False, 0, "", False))
    cl.add_channel_listener("game", "second_headset", surround=True)

    calls = []
    monkeypatch.setattr(
        pw_utils, "ensure_loopback_link",
        lambda src, dst, data=None, outcome=None, extra_targets=(): calls.append((src, dst, tuple(extra_targets))) or True,
    )
    monkeypatch.setattr(pw_utils, "ensure_multi_output_links", lambda *a, **k: True)

    s2p.ensure_physical_output_links(data=[])
    assert ("effect_output.virtual-surround-7.1-hesuvi", "headset_game", ("second_headset",)) in calls


# ── 5. video_router.live_channel_sinks ───────────────────────────────────────


def test_video_router_keeps_all_channels_live_in_endpoint_swap_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(video_router, "CHANNEL_OUTPUTS_FILE", tmp_path / "channel_output_devices.json")
    monkeypatch.setattr(
        GeneralSettings, "read_from_file",
        staticmethod(lambda: SimpleNamespace(
            redirect_audio_on_disconnect=True,
            redirect_disconnect_mode=1,
            redirect_audio_on_disconnect_device="pebble",
        )),
    )

    live = video_router.live_channel_sinks({"pebble", "Arctis_Game", "Arctis_Chat", "Arctis_Media"})
    assert live == {"Arctis_Game", "Arctis_Chat", "Arctis_Media"}

    # If disconnect target isn't in graph, endpoint-swap channels are not live
    assert video_router.live_channel_sinks({"Arctis_Game"}) == set()


# ── 6. pactl.redirect_audio(..., move_streams=False) ─────────────────────────


def test_redirect_audio_move_streams_false_skips_sink_input_move(monkeypatch):
    from arctis_sound_manager.pactl import PulseAudioManager

    pa = PulseAudioManager.__new__(PulseAudioManager)
    pa.logger = MagicMock()
    pa.pulse = MagicMock()
    pebble = SimpleNamespace(name="pebble", index=10, proplist={"node.name": "pebble", "node.nick": "Pebble"})
    pa.sink_list_wrapper = MagicMock(return_value=[pebble])
    monkeypatch.setattr("shutil.which", lambda _: None)

    pa.redirect_audio("pebble", move_streams=False)

    pa.pulse.default_set.assert_called_once_with(pebble)
    pa.pulse.sink_input_list.assert_not_called()
    pa.pulse.sink_input_move.assert_not_called()


# ── 7. routing_rules Jinja2 evaluation ───────────────────────────────────────


def test_routing_rules_missing_file_returns_none(tmp_path, monkeypatch):
    monkeypatch.setattr(routing_rules, "ROUTING_RULES_FILE", tmp_path / "missing.j2")
    assert routing_rules.evaluate_channel_rule("game", data=[]) is None


def test_routing_rules_evaluates_jinja2_template(tmp_path, monkeypatch):
    rules_path = tmp_path / "routing_rules.j2"
    rules_path.write_text(
        "{% if not headset_online and channel == 'game' %}\n"
        "destination: {{ find_sink('pebble') }}\n"
        "surround: false\n"
        "listener_surround: {{ find_sink('hdmi') }}\n"
        "{% endif %}\n"
    )
    monkeypatch.setattr(routing_rules, "ROUTING_RULES_FILE", rules_path)

    # Provide lightweight jinja2 if not installed in dev venv, or use real jinja2 when present
    try:
        import jinja2  # noqa: F401
    except ImportError:
        class _FakeTpl:
            def __init__(self, src):
                self.src = src

            def render(self, **kw):
                if not kw["headset_online"] and kw["channel"] == "game":
                    return f"destination: {kw['find_sink']('pebble')}\nsurround: false\nlistener_surround: {kw['find_sink']('hdmi')}\n"
                return ""

        fake_j2 = SimpleNamespace(
            Environment=lambda **kw: SimpleNamespace(from_string=lambda s: _FakeTpl(s)),
            StrictUndefined=object,
        )
        monkeypatch.setitem(sys.modules, "jinja2", fake_j2)

    dump = [
        _pw_node(1, "alsa_output.usb-Pebble", desc="Pebble V3"),
        _pw_node(2, "alsa_output.hdmi-tv", desc="Hisense HDMI"),
    ]
    res = routing_rules.evaluate_channel_rule("game", data=dump, headset_online=False, dac_connected=True)
    assert res == {
        "destination": "alsa_output.usb-Pebble",
        "surround": False,
        "listeners": [{"sink": "alsa_output.hdmi-tv", "surround": True}],
    }
    assert routing_rules.evaluate_channel_rule("media", data=dump, headset_online=False, dac_connected=True) is None


# ── 8. Non-Sonar (sonar=False) direct loopback routing & listeners ───────────


def test_direct_loopback_targets_sonar_vs_simple_mode(routing_env, monkeypatch):
    from arctis_sound_manager.core import _resolve_direct_loopback_targets
    from arctis_sound_manager.loopback_manager import LoopbackSpec

    monkeypatch.setattr(
        s2p, "_read_disconnect_routing_settings",
        lambda: (True, 1, "pebble", False),
    )
    cl.add_channel_listener("game", "pebble", surround=False)

    sonar_spec = LoopbackSpec(
        channel="game",
        capture_name="Arctis_Game",
        playback_name="Arctis_Game_sink_out",
        target="effect_input.sonar-game-eq",
        description="Game",
        surround=True,
    )
    simple_spec = LoopbackSpec(
        channel="game",
        capture_name="Arctis_Game",
        playback_name="Arctis_Game_sink_out",
        target="headset_game",
        description="Game",
        surround=False,
    )

    # Sonar spec always feeds its fixed EQ input node regardless of headset state
    device_state.set_headset_online(False)
    assert _resolve_direct_loopback_targets(sonar_spec, data=[]) == ("effect_input.sonar-game-eq", ())

    # Simple mode + headset online -> headset primary + pebble listener
    device_state.set_headset_online(True)
    assert _resolve_direct_loopback_targets(simple_spec, data=[]) == ("headset_game", ("pebble",))

    # Simple mode + headset offline + endpoint-swap -> pebble primary, deduplicated from listeners
    device_state.set_headset_online(False)
    assert _resolve_direct_loopback_targets(simple_spec, data=[]) == ("pebble", ())


def test_reconcile_channel_links_updates_non_sonar_loopbacks_and_listeners(routing_env, monkeypatch):
    from arctis_sound_manager.core import CoreEngine
    from arctis_sound_manager.loopback_manager import LoopbackSpec

    monkeypatch.setattr(
        s2p, "_read_disconnect_routing_settings",
        lambda: (True, 1, "pebble", False),
    )
    cl.add_channel_listener("media", "hdmi_tv", surround=False)

    specs = {
        "game": LoopbackSpec("game", "Arctis_Game", "Arctis_Game_sink_out", "headset_game", "Game"),
        "chat": LoopbackSpec("chat", "Arctis_Chat", "Arctis_Chat_sink_out", "headset_chat", "Chat"),
        "media": LoopbackSpec("media", "Arctis_Media", "Arctis_Media_sink_out", "headset_game", "Media"),
    }

    class _FakeLM:
        def specs(self):
            return specs

        def is_running(self, ch):
            return ch in specs

    engine = CoreEngine.__new__(CoreEngine)
    engine.loopback_manager = _FakeLM()

    calls = []
    monkeypatch.setattr(
        pw_utils, "ensure_loopback_link",
        lambda src, dst, data=None, outcome=None, extra_targets=(): calls.append((src, dst, tuple(extra_targets))) or True,
    )
    monkeypatch.setattr(s2p, "ensure_spatial_eq_links", lambda data=None: {})
    monkeypatch.setattr(s2p, "ensure_physical_output_links", lambda data=None: {})

    device_state.set_headset_online(False)
    engine.reconcile_channel_links(data=[])

    assert ("Arctis_Game_sink_out", "pebble", ()) in calls
    assert ("Arctis_Chat_sink_out", "pebble", ()) in calls
    assert ("Arctis_Media_sink_out", "pebble", ("hdmi_tv",)) in calls


# ── 9. node.nick resolution (e.g. "Pebble V3" in general_settings.yaml) ──────


def test_disconnect_device_resolves_node_nick_in_engine_and_video_router(tmp_path, monkeypatch):
    monkeypatch.setattr(s2p, "CHANNEL_OUTPUTS_FILE", tmp_path / "channel_output_devices.json")
    monkeypatch.setattr(cl, "CHANNEL_LISTENERS_FILE", tmp_path / "channel_listeners.json")
    monkeypatch.setattr(routing_rules, "ROUTING_RULES_FILE", tmp_path / "routing_rules.j2")
    monkeypatch.setattr(video_router, "CHANNEL_OUTPUTS_FILE", tmp_path / "channel_output_devices.json")
    monkeypatch.setattr(s2p, "_get_physical_out_game", lambda: "alsa_output.usb-SteelSeries-00")
    monkeypatch.setattr(s2p, "_get_physical_out_chat", lambda: "alsa_output.usb-SteelSeries-00")
    monkeypatch.setattr(
        GeneralSettings, "read_from_file",
        staticmethod(lambda: SimpleNamespace(
            redirect_audio_on_disconnect=True,
            redirect_disconnect_mode=1,
            redirect_audio_on_disconnect_device="Pebble V3",
            redirect_disconnect_surround=False,
        )),
    )

    pebble_node_name = "alsa_output.usb-ACTIONS_Pebble_V3-00.analog-stereo"
    dump = [
        {
            "id": 42,
            "type": "PipeWire:Interface:Node",
            "info": {
                "props": {
                    "node.name": pebble_node_name,
                    "node.nick": "Pebble V3",
                    "node.description": "Pebble V3 Analog Stereo",
                    "media.class": "Audio/Sink",
                }
            },
        },
        "sentinel-non-dict",
    ]

    assert pw_utils.resolve_sink_node_name("Pebble V3", dump) == pebble_node_name
    assert pw_utils.resolve_sink_node_name("Pebble V3 Analog Stereo", dump) == pebble_node_name

    device_state.set_headset_online(False)
    try:
        assert s2p.channel_destination("game", data=dump) == pebble_node_name
        pebble_sink = SimpleNamespace(
            name=pebble_node_name,
            description="Pebble V3 Analog Stereo",
            proplist={"node.nick": "Pebble V3", "node.description": "Pebble V3 Analog Stereo"},
        )
        live = video_router.live_channel_sinks({pebble_node_name}, sinks=[pebble_sink])
        assert live == {"Arctis_Game", "Arctis_Chat", "Arctis_Media"}
    finally:
        device_state.set_headset_online(True)


# ── 10. Profile persistence of channel_listeners ─────────────────────────────


def test_profile_round_trips_channel_listeners_and_backward_compat(tmp_path, monkeypatch):
    from arctis_sound_manager import profile_manager as pm

    monkeypatch.setattr(pm, "_PROFILES_DIR", tmp_path)
    p = pm.Profile(
        name="Desk Mix",
        presets={},
        macros={},
        spatial_audio={},
        volumes={},
        channel_listeners={"game": [{"sink": "pebble", "surround": False}]},
    )
    p.save()
    loaded = pm.Profile.load(tmp_path / "desk_mix.json")
    assert loaded.channel_listeners == {"game": [{"sink": "pebble", "surround": False}]}

    # Old profile JSON without channel_listeners still loads cleanly
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({
        "name": "Legacy",
        "presets": {},
        "macros": {},
        "spatial_audio": {},
        "volumes": {},
    }))
    assert pm.Profile.load(legacy).channel_listeners == {}


# ── 11. Endpoint-swap default, already-external default sink, and offline startup ──


def test_redirect_disconnect_mode_defaults_to_endpoint_swap():
    gs = GeneralSettings()
    assert gs.redirect_disconnect_mode == 1
    cfg = next(c for c in GeneralSettings.settings_config if c.name == "redirect_disconnect_mode")
    assert cfg.default_value == 1


def test_disconnect_reconciles_channel_links_even_when_default_sink_already_external():
    from arctis_sound_manager.core import CoreEngine

    engine = CoreEngine.__new__(CoreEngine)
    engine.logger = MagicMock()
    engine.general_settings = SimpleNamespace(
        redirect_audio_on_disconnect=True,
        redirect_audio_on_disconnect_device="Pebble V3",
        redirect_disconnect_mode=1,
    )
    engine.pa_audio_manager = MagicMock()
    engine.pa_audio_manager.get_default_device.return_value = SimpleNamespace(
        name="alsa_output.usb-ACTIONS_Pebble_V3-00.analog-stereo",
        proplist={"node.nick": "Pebble V3", "device.vendor.id": "0x10d6"},
    )
    engine.reconcile_channel_links = MagicMock()

    device_state.set_headset_online(True)
    try:
        engine.redirect_audio_on_disconnect()
        assert device_state.is_headset_online() is False
        engine.reconcile_channel_links.assert_called_once()
        engine.pa_audio_manager.redirect_audio.assert_not_called()
    finally:
        device_state.set_headset_online(True)


def test_startup_already_offline_reconciles_endpoint_swap_links():
    from arctis_sound_manager.core import CoreEngine

    engine = CoreEngine.__new__(CoreEngine)
    engine.logger = MagicMock()
    engine.is_device_online = MagicMock(return_value=False)
    engine.general_settings = SimpleNamespace(
        redirect_audio_on_connect=False,
        redirect_audio_on_disconnect=True,
        redirect_audio_on_disconnect_device="Pebble V3",
        redirect_disconnect_mode=1,
    )
    engine.pa_audio_manager = MagicMock()
    engine.reconcile_channel_links = MagicMock()

    device_state.set_headset_online(True)
    try:
        engine.redirect_to_media_sink()
        assert device_state.is_headset_online() is False
        engine.reconcile_channel_links.assert_called_once()
        engine.pa_audio_manager.redirect_audio.assert_not_called()
    finally:
        device_state.set_headset_online(True)
