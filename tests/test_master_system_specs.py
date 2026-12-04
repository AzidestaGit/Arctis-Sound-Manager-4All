# SPDX-License-Identifier: GPL-3.0-or-later
"""The opt-in System and Master channels: built only when asked for."""
from types import SimpleNamespace

from arctis_sound_manager.core import CoreEngine
from arctis_sound_manager.loopback_manager import make_specs
from arctis_sound_manager.settings import GeneralSettings

GAME = "alsa_output.usb-SteelSeries_Arctis-00.pro-output-1"
CHAT = "alsa_output.usb-SteelSeries_Arctis-00.pro-output-0"


def _channels(**kw):
    return [s.channel for s in make_specs(True, GAME, CHAT, **kw)]


def test_defaults_build_exactly_the_old_channels():
    assert _channels() == ["game", "chat", "media"]
    assert GeneralSettings().master_mix_enabled is False
    assert GeneralSettings().system_channel_enabled is False


def test_system_and_master_when_asked():
    assert _channels(system=True) == ["game", "chat", "media", "system"]
    assert _channels(aux=True, system=True, master=True) == [
        "game", "chat", "media", "aux", "system", "master"]


def test_new_channels_target_a_device_not_an_eq():
    for sonar in (True, False):
        specs = {s.channel: s for s in make_specs(sonar, GAME, CHAT, system=True, master=True)}
        assert specs["system"].target == GAME
        assert specs["master"].target == GAME
        assert specs["system"].capture_name == "Arctis_System"
        assert specs["master"].capture_name == "Arctis_Master"
        assert specs["system"].surround is False
        assert specs["master"].surround is sonar


def test_engine_flags_follow_settings():
    gs = SimpleNamespace(aux_enabled=False, system_channel_enabled=True, master_mix_enabled=True)
    flags = CoreEngine._optional_channel_flags(SimpleNamespace(general_settings=gs))
    assert flags == {"aux": False, "system": True, "master": True}
    assert CoreEngine._optional_channel_flags(SimpleNamespace()) == {
        "aux": False, "system": False, "master": False}
