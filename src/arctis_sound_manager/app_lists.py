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
    user_media, user_chat = _names(user.get("media")), _names(user.get("chat"))
    # A name the user put in one list leaves the other list's defaults.
    media = frozenset((_names(list(DEFAULT_MEDIA_APPS)) - removed - user_chat) | user_media)
    chat = frozenset((_names(list(DEFAULT_CHAT_APPS)) - removed - user_media) | user_chat)
    _cache.update(mtime=mtime, media=media, chat=chat)
    return media, chat


def is_media_app(*names: str) -> bool:
    media, _ = _load()
    return any(n.casefold() in media for n in names if n)


def is_chat_app(*names: str) -> bool:
    _, chat = _load()
    return any(n.casefold() in chat for n in names if n)


# ── Editing (used by the Settings page) ───────────────────────────────────────

_DEFAULTS = {"media": DEFAULT_MEDIA_APPS, "chat": DEFAULT_CHAT_APPS}


def _read_user() -> dict:
    try:
        raw = json.loads(APP_LISTS_FILE.read_text())
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _write_user(data: dict) -> None:
    APP_LISTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = APP_LISTS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(APP_LISTS_FILE)


def app_names(kind: str) -> list[str]:
    """Names in the *kind* list ("media" or "chat") as shown to the user, sorted."""
    user = _read_user()
    other = "chat" if kind == "media" else "media"
    hidden = _names(user.get("remove")) | _names(user.get(other))
    names: dict[str, str] = {}
    for n in _DEFAULTS[kind]:
        if n.casefold() not in hidden:
            names.setdefault(n.casefold(), n)
    for n in user.get(kind) or []:
        if isinstance(n, str) and n.strip():
            names.setdefault(n.strip().casefold(), n.strip())
    return sorted(names.values(), key=str.casefold)


def add_app(kind: str, name: str) -> bool:
    name = (name or "").strip()
    if not name:
        return False
    user = _read_user()
    key = name.casefold()
    user["remove"] = [n for n in user.get("remove") or [] if isinstance(n, str) and n.casefold() != key]
    other = "chat" if kind == "media" else "media"
    user[other] = [n for n in user.get(other) or [] if isinstance(n, str) and n.casefold() != key]
    current = [n for n in user.get(kind) or [] if isinstance(n, str)]
    if key not in {n.casefold() for n in current} and key not in _names(list(_DEFAULTS[kind])):
        current.append(name)
    user[kind] = current
    _write_user(user)
    return True


def remove_app(kind: str, name: str) -> bool:
    key = (name or "").strip().casefold()
    if not key:
        return False
    user = _read_user()
    user[kind] = [n for n in user.get(kind) or [] if isinstance(n, str) and n.casefold() != key]
    if key in _names(list(_DEFAULTS[kind])):
        removed = [n for n in user.get("remove") or [] if isinstance(n, str)]
        if key not in {n.casefold() for n in removed}:
            removed.append(name.strip())
        user["remove"] = removed
    _write_user(user)
    return True


def reset_app_lists() -> None:
    """Back to the built-in lists: the user's file is removed."""
    try:
        APP_LISTS_FILE.unlink()
    except FileNotFoundError:
        pass
