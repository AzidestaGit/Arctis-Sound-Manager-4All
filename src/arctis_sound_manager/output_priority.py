# SPDX-License-Identifier: GPL-3.0-or-later

"""Ordered output priority list for the Master output.

The first device on the list that is "on" gets the sound; when it goes away the
next one takes over. An Arctis entry is on only when the headset itself reports
it is linked (the base-station radio status), not just because its USB sound
card is plugged in. Any other entry is on when its PipeWire sink exists.

An empty list means "off": callers keep their old behaviour.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Iterable

logger = logging.getLogger(__name__)

OUTPUT_PRIORITY_FILE = Path.home() / ".config" / "arctis_manager" / "output_priority.json"


def _normalize_entries(raw_list) -> list[dict]:
    """Clean a raw list into ``[{"sink": str, "arctis": bool}, ...]`` (order kept, no repeats)."""
    if not isinstance(raw_list, list):
        return []
    seen: set[str] = set()
    entries: list[dict] = []
    for item in raw_list:
        if isinstance(item, str):
            sink, arctis = item.strip(), False
        elif isinstance(item, dict):
            sink = str(item.get("sink") or "").strip()
            arctis = bool(item.get("arctis", False))
        else:
            continue
        if not sink or sink in seen:
            continue
        seen.add(sink)
        entries.append({"sink": sink, "arctis": arctis})
    return entries


def load_output_priority() -> list[dict]:
    if not OUTPUT_PRIORITY_FILE.exists():
        return []
    try:
        return _normalize_entries(json.loads(OUTPUT_PRIORITY_FILE.read_text()))
    except Exception:
        return []


def save_output_priority(entries: list[dict]) -> None:
    OUTPUT_PRIORITY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUTPUT_PRIORITY_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(_normalize_entries(entries), indent=2))
    tmp.replace(OUTPUT_PRIORITY_FILE)


def pick_output(
    entries: list[dict], headset_online: bool, present_sinks: Iterable[str],
) -> str | None:
    """Return the sink of the first entry that is on, or ``None`` when none is.

    Arctis entry: on only when *headset_online* is true AND its sink exists.
    Other entry: on when its sink is in *present_sinks*.
    """
    present = set(present_sinks)
    for entry in _normalize_entries(entries):
        if entry["sink"] not in present:
            continue
        if entry["arctis"] and not headset_online:
            continue
        return entry["sink"]
    return None
