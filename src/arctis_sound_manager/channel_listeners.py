# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""Per-channel additional listening devices (multi-output mirroring).

Lets any ASM channel (Game, Chat, Media, Aux) mirror audio to one or more extra
non-ASM output devices simultaneously without enabling Stream Mix mode or using
an external patchbay. Each listener defaults to clean stereo (``surround: False``)
and can optionally opt into virtual surround (``surround: True``).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

CHANNEL_LISTENERS_FILE = Path.home() / ".config" / "arctis_manager" / "channel_listeners.json"


def _normalize_entries(raw_list) -> list[dict]:
    if not isinstance(raw_list, list):
        return []
    seen: set[str] = set()
    entries: list[dict] = []
    for item in raw_list:
        if isinstance(item, str):
            sink = item.strip()
            surround = False
        elif isinstance(item, dict):
            sink = str(item.get("sink") or "").strip()
            surround = bool(item.get("surround", False))
        else:
            continue
        if not sink or sink in seen:
            continue
        seen.add(sink)
        entries.append({"sink": sink, "surround": surround})
    return entries


def load_channel_listeners() -> dict[str, list[dict]]:
    """Return ``{channel: [{"sink": str, "surround": bool}, ...]}``."""
    if not CHANNEL_LISTENERS_FILE.exists():
        return {}
    try:
        raw = json.loads(CHANNEL_LISTENERS_FILE.read_text())
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    return {
        str(ch): _normalize_entries(entries)
        for ch, entries in raw.items()
        if _normalize_entries(entries)
    }


def save_channel_listeners(data: dict[str, list[dict]]) -> None:
    CHANNEL_LISTENERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    cleaned = {
        str(ch): _normalize_entries(entries)
        for ch, entries in (data or {}).items()
        if _normalize_entries(entries)
    }
    tmp = CHANNEL_LISTENERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cleaned, indent=2))
    tmp.replace(CHANNEL_LISTENERS_FILE)


def get_channel_listeners(channel: str) -> list[dict]:
    return list(load_channel_listeners().get(channel, []))


def add_channel_listener(channel: str, sink: str, surround: bool = False) -> bool:
    sink = (sink or "").strip()
    if not sink:
        return False
    data = load_channel_listeners()
    entries = data.get(channel, [])
    if any(e["sink"] == sink for e in entries):
        return False
    entries.append({"sink": sink, "surround": bool(surround)})
    data[channel] = entries
    save_channel_listeners(data)
    return True


def remove_channel_listener(channel: str, sink: str) -> bool:
    data = load_channel_listeners()
    entries = data.get(channel, [])
    filtered = [e for e in entries if e["sink"] != sink]
    if len(filtered) == len(entries):
        return False
    if filtered:
        data[channel] = filtered
    else:
        data.pop(channel, None)
    save_channel_listeners(data)
    return True


def set_listener_surround(channel: str, sink: str, surround: bool) -> bool:
    data = load_channel_listeners()
    entries = data.get(channel, [])
    updated = False
    for entry in entries:
        if entry["sink"] == sink:
            if entry["surround"] != bool(surround):
                entry["surround"] = bool(surround)
                updated = True
            break
    if updated:
        save_channel_listeners(data)
    return updated
