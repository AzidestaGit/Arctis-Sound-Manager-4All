# SPDX-License-Identifier: GPL-3.0-or-later

"""Which apps go to the Media, Chat and System sounds channels by name.

Built-in defaults live here. The user can add names (or hide a built-in one)
in ``~/.config/arctis_manager/app_lists.json``::

    {"media": ["My Player"], "chat": ["Zoom"], "system": ["my-notifier"],
     "remove": ["Signal"]}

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

# Sound-effect libraries and notification daemons. Streams that carry
# media.role=event are caught too, whatever their name.
DEFAULT_SYSTEM_APPS = (
    "canberra", "libcanberra", "canberra-gtk-play", "gsound", "plasmashell",
    "KDE Notifications", "knotify", "gnome-shell", "GNOME Shell",
    "dunst", "mako", "swaync", "xfce4-notifyd", "notify-osd",
    "notification-daemon", "mate-notification-daemon", "cinnamon",
)

KINDS = ("media", "chat", "system")
_DEFAULTS = {"media": DEFAULT_MEDIA_APPS, "chat": DEFAULT_CHAT_APPS,
             "system": DEFAULT_SYSTEM_APPS}

_cache: dict = {"mtime": None, "lists": None}


def _names(raw) -> set[str]:
    if not isinstance(raw, list):
        return set()
    return {n.strip().casefold() for n in raw if isinstance(n, str) and n.strip()}


def _resolve(user: dict) -> dict[str, frozenset[str]]:
    removed = _names(user.get("remove"))
    mine = {k: _names(user.get(k)) for k in KINDS}
    out = {}
    for kind in KINDS:
        # A name the user put in one list leaves the other lists' defaults.
        elsewhere = set().union(*(mine[k] for k in KINDS if k != kind))
        out[kind] = frozenset((_names(list(_DEFAULTS[kind])) - removed - elsewhere) | mine[kind])
    return out


def _load() -> dict[str, frozenset[str]]:
    try:
        mtime = APP_LISTS_FILE.stat().st_mtime_ns
    except OSError:
        mtime = None
    if _cache["lists"] is not None and _cache["mtime"] == mtime:
        return _cache["lists"]
    user: dict = {}
    if mtime is not None:
        try:
            raw = json.loads(APP_LISTS_FILE.read_text())
            user = raw if isinstance(raw, dict) else {}
        except Exception as exc:
            logger.warning("ignoring unreadable %s: %r", APP_LISTS_FILE, exc)
    lists = _resolve(user)
    _cache.update(mtime=mtime, lists=lists)
    return lists


def _is(kind: str, names) -> bool:
    lists = _load()[kind]
    return any(n.casefold() in lists for n in names if n)


def is_media_app(*names: str) -> bool:
    return _is("media", names)


def is_chat_app(*names: str) -> bool:
    return _is("chat", names)


def is_system_app(*names: str) -> bool:
    return _is("system", names)


# ── Editing (used by the Settings page) ───────────────────────────────────────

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


def _strs(raw) -> list[str]:
    return [n for n in raw or [] if isinstance(n, str)]


def app_names(kind: str) -> list[str]:
    """Names in the *kind* list as shown to the user, sorted."""
    user = _read_user()
    hidden = _names(user.get("remove")).union(
        *(_names(user.get(k)) for k in KINDS if k != kind))
    names: dict[str, str] = {}
    for n in _DEFAULTS[kind]:
        if n.casefold() not in hidden:
            names.setdefault(n.casefold(), n)
    for n in _strs(user.get(kind)):
        if n.strip():
            names.setdefault(n.strip().casefold(), n.strip())
    return sorted(names.values(), key=str.casefold)


def add_app(kind: str, name: str) -> bool:
    name = (name or "").strip()
    if not name:
        return False
    user = _read_user()
    key = name.casefold()
    user["remove"] = [n for n in _strs(user.get("remove")) if n.casefold() != key]
    for other in KINDS:
        if other != kind:
            user[other] = [n for n in _strs(user.get(other)) if n.casefold() != key]
    current = _strs(user.get(kind))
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
    user[kind] = [n for n in _strs(user.get(kind)) if n.casefold() != key]
    if key in _names(list(_DEFAULTS[kind])):
        removed = _strs(user.get("remove"))
        if key not in {n.casefold() for n in removed}:
            removed.append(name.strip())
        user["remove"] = removed
    _write_user(user)
    return True


def reset_app_lists(kind: str | None = None) -> None:
    """Back to the built-in names: one list (*kind*), or all of them."""
    if kind is None:
        try:
            APP_LISTS_FILE.unlink()
        except FileNotFoundError:
            pass
        return
    user = _read_user()
    defaults = _names(list(_DEFAULTS[kind]))
    user.pop(kind, None)
    user["remove"] = [n for n in _strs(user.get("remove")) if n.casefold() not in defaults]
    # Its built-in names that were moved to another list come back too.
    for other in KINDS:
        if other != kind:
            user[other] = [n for n in _strs(user.get(other)) if n.casefold() not in defaults]
    _write_user(user)
