# SPDX-License-Identifier: GPL-3.0-or-later

"""Which apps go to the Media and Chat channels by name.

Built-in defaults live here. The user can add names (or hide a built-in one)
in ``~/.config/arctis_manager/app_lists.json``::

    {"media": ["My Player"], "chat": ["Zoom"], "remove": ["Signal"]}

Names are compared ignoring upper/lower case. A bad or missing file means
"defaults only". The file is re-read only when it changes on disk.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

APP_LISTS_FILE = Path.home() / ".config" / "arctis_manager" / "app_lists.json"

DEFAULT_MEDIA_APPS = (
    # browsers
    "Firefox", "Chromium", "Google Chrome", "Brave", "Vivaldi",
    "Opera", "Microsoft Edge", "Zen Browser", "LibreWolf",
    "Waterfox", "Tor Browser", "Floorp", "Mullvad Browser",
    "Thorium", "Chrome", "Ungoogled Chromium",
    # music and video players
    "Spotify", "VLC", "VLC media player", "mpv", "mpv Media Player",
    "Rhythmbox", "Strawberry", "Clementine", "Audacious", "Lollypop",
    "Tidal", "tidal-hifi", "YouTube Music", "Youtube Music Desktop App",
    "Elisa", "Amberol", "Celluloid", "Haruna", "Totem", "Kodi",
    "Deezer", "Plexamp", "Amarok", "Quod Libet",
)

DEFAULT_CHAT_APPS = (
    "WEBRTC VoiceEngine", "Discord", "TeamSpeak", "Mumble", "Element", "Signal",
)

_cache: dict = {"mtime": None, "media": None, "chat": None}


def _names(raw) -> set[str]:
    if not isinstance(raw, list):
        return set()
    return {n.strip().casefold() for n in raw if isinstance(n, str) and n.strip()}


def _load() -> tuple[frozenset[str], frozenset[str]]:
    try:
        mtime = APP_LISTS_FILE.stat().st_mtime_ns
    except OSError:
        mtime = None
    if _cache["media"] is not None and _cache["mtime"] == mtime:
        return _cache["media"], _cache["chat"]

    user: dict = {}
    if mtime is not None:
        try:
            raw = json.loads(APP_LISTS_FILE.read_text())
            user = raw if isinstance(raw, dict) else {}
        except Exception as exc:
            logger.warning("ignoring unreadable %s: %r", APP_LISTS_FILE, exc)
    removed = _names(user.get("remove"))
    media = frozenset((_names(list(DEFAULT_MEDIA_APPS)) | _names(user.get("media"))) - removed)
    chat = frozenset((_names(list(DEFAULT_CHAT_APPS)) | _names(user.get("chat"))) - removed)
    _cache.update(mtime=mtime, media=media, chat=chat)
    return media, chat


def is_media_app(*names: str) -> bool:
    media, _ = _load()
    return any(n.casefold() in media for n in names if n)


def is_chat_app(*names: str) -> bool:
    _, chat = _load()
    return any(n.casefold() in chat for n in names if n)
