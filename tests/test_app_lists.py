# SPDX-License-Identifier: GPL-3.0-or-later
import json

import pytest

from arctis_sound_manager import app_lists
from arctis_sound_manager.scripts.video_router import _auto_route


@pytest.fixture(autouse=True)
def user_file(tmp_path, monkeypatch):
    f = tmp_path / "app_lists.json"
    monkeypatch.setattr(app_lists, "APP_LISTS_FILE", f)
    app_lists._cache.update(mtime=None, media=None, chat=None)
    yield f
    app_lists._cache.update(mtime=None, media=None, chat=None)


@pytest.mark.parametrize("app", ["Spotify", "VLC media player", "mpv", "Rhythmbox",
                                 "Strawberry", "Clementine", "Audacious", "Lollypop",
                                 "Tidal", "YouTube Music", "Firefox"])
def test_default_media_apps_go_to_media(app):
    assert _auto_route(app, {}) == "Arctis_Media"


def test_binary_name_matches_and_case_is_ignored():
    assert _auto_route("Some Player", {"application.process.binary": "spotify"}) == "Arctis_Media"


def test_chat_default_still_works():
    assert _auto_route("Discord", {}) == "Arctis_Chat"


def test_unknown_app_is_not_routed():
    assert _auto_route("Mystery", {}) is None


def test_user_file_adds_and_removes(user_file):
    user_file.write_text(json.dumps({"media": ["My Player"], "chat": ["Zoom"], "remove": ["Signal", "VLC"]}))
    assert _auto_route("my player", {}) == "Arctis_Media"
    assert _auto_route("Zoom", {}) == "Arctis_Chat"
    assert _auto_route("Signal", {}) is None
    assert _auto_route("VLC", {}) is None
    assert _auto_route("Spotify", {}) == "Arctis_Media"


def test_edit_is_picked_up_without_restart(user_file):
    assert _auto_route("My Player", {}) is None
    user_file.write_text(json.dumps({"media": ["My Player"]}))
    assert _auto_route("My Player", {}) == "Arctis_Media"


def test_bad_file_means_defaults(user_file):
    user_file.write_text("{nope")
    assert _auto_route("Spotify", {}) == "Arctis_Media"


def test_moving_a_default_to_the_other_list():
    app_lists.add_app("chat", "Firefox")
    assert _auto_route("Firefox", {}) == "Arctis_Chat"
    assert "Firefox" not in app_lists.app_names("media")
    assert "Firefox" in app_lists.app_names("chat")


def test_remove_then_reset_brings_defaults_back():
    app_lists.remove_app("media", "Spotify")
    assert _auto_route("Spotify", {}) is None
    app_lists.reset_app_lists()
    assert _auto_route("Spotify", {}) == "Arctis_Media"


def test_no_length_cap():
    for i in range(500):
        app_lists.add_app("media", f"App {i}")
    assert _auto_route("App 499", {}) == "Arctis_Media"
