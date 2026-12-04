# SPDX-License-Identifier: GPL-3.0-or-later
from arctis_sound_manager import output_priority as op

DAC = "alsa_output.usb-SteelSeries_Arctis_Pro_Wireless-00.analog-stereo"
PEBBLE = "alsa_output.usb-ACTIONS_Pebble_V3-00.analog-stereo"
TV = "alsa_output.pci-0000_01_00.1.hdmi-stereo"

LIST = [
    {"sink": DAC, "arctis": True},
    {"sink": PEBBLE, "arctis": False},
    {"sink": TV, "arctis": False},
]


def test_first_online_wins():
    assert op.pick_output(LIST, True, {DAC, PEBBLE, TV}) == DAC


def test_first_offline_falls_to_second():
    assert op.pick_output(LIST, True, {PEBBLE, TV}) == PEBBLE


def test_second_offline_falls_to_third():
    assert op.pick_output(LIST, True, {TV}) == TV


def test_all_offline_is_none():
    assert op.pick_output(LIST, False, set()) is None


def test_empty_list_is_none():
    assert op.pick_output([], True, {DAC}) is None


def test_arctis_entry_offline_while_dac_sink_exists():
    assert op.pick_output(LIST, False, {DAC, PEBBLE}) == PEBBLE
    assert op.pick_output(LIST[:1], False, {DAC}) is None


def test_non_arctis_ignores_headset_flag():
    assert op.pick_output(LIST[1:], False, {PEBBLE}) == PEBBLE


def test_save_load_roundtrip_and_cleaning(tmp_path, monkeypatch):
    monkeypatch.setattr(op, "OUTPUT_PRIORITY_FILE", tmp_path / "p.json")
    assert op.load_output_priority() == []
    op.save_output_priority(LIST + [{"sink": PEBBLE}, "", 5, TV])
    assert op.load_output_priority() == LIST


def test_corrupt_file_is_empty(tmp_path, monkeypatch):
    f = tmp_path / "p.json"
    f.write_text("{nope")
    monkeypatch.setattr(op, "OUTPUT_PRIORITY_FILE", f)
    assert op.load_output_priority() == []
