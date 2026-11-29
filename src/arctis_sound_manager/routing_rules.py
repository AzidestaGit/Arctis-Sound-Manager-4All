# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""Optional Jinja2 custom routing rules (``routing_rules.j2``).

Fast-paths to ``None`` when ``ROUTING_RULES_FILE`` does not exist so standard
ASM installs pay zero overhead and do not require ``jinja2`` at runtime.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from types import SimpleNamespace

logger = logging.getLogger(__name__)

ROUTING_RULES_FILE = Path.home() / ".config" / "arctis_manager" / "routing_rules.j2"


def _sinks_from_pw_dump(data: list | None) -> list[SimpleNamespace]:
    if not data:
        return []
    sinks: list[SimpleNamespace] = []
    for obj in data:
        if not isinstance(obj, dict) or obj.get("type") != "PipeWire:Interface:Node":
            continue
        props = (obj.get("info") or {}).get("props") or {}
        if props.get("media.class") != "Audio/Sink":
            continue
        name = str(props.get("node.name", "") or "")
        if not name:
            continue
        nick = str(props.get("node.nick", "") or "")
        desc = str(props.get("node.description", "") or nick or name)
        sinks.append(SimpleNamespace(name=name, nick=nick, description=desc))
    return sinks


def evaluate_channel_rule(
    channel: str,
    data: list | None = None,
    *,
    headset_online: bool | None = None,
    dac_connected: bool | None = None,
) -> dict | None:
    """Evaluate ``ROUTING_RULES_FILE`` for *channel*, or return ``None``."""
    if not ROUTING_RULES_FILE.exists():
        return None
    try:
        from jinja2 import Environment, StrictUndefined
    except ImportError:
        logger.debug("jinja2 is not installed; skipping routing_rules.j2")
        return None

    from arctis_sound_manager import device_state

    if headset_online is None:
        headset_online = device_state.is_headset_online()
    if dac_connected is None:
        dac_connected = device_state.is_device_set()

    if data is None:
        from arctis_sound_manager.pw_utils import _pw_dump
        data = _pw_dump()

    sinks = _sinks_from_pw_dump(data)

    def find_sink(query: str) -> str:
        q = (query or "").strip().lower()
        if not q:
            return ""
        for s in sinks:
            if s.name.lower() == q or getattr(s, "nick", "").lower() == q:
                return s.name
        for s in sinks:
            if q in s.name.lower() or q in s.description.lower() or q in getattr(s, "nick", "").lower():
                return s.name
        return ""

    def has_sink(query: str) -> bool:
        return bool(find_sink(query))

    try:
        env = Environment(trim_blocks=True, lstrip_blocks=True, undefined=StrictUndefined)
        rendered = env.from_string(ROUTING_RULES_FILE.read_text()).render(
            channel=channel,
            headset_online=bool(headset_online),
            dac_connected=bool(dac_connected),
            sinks=sinks,
            find_sink=find_sink,
            has_sink=has_sink,
        )
    except Exception as exc:
        logger.warning("routing_rules.j2 failed for channel '%s': %s", channel, exc)
        return None

    destination: str | None = None
    surround: bool | None = None
    listeners: list[dict] = []
    seen_listeners: set[str] = set()

    for raw_line in rendered.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, val = (part.strip() for part in line.split(":", 1))
        key = key.lower()
        if key == "destination" and val:
            destination = find_sink(val) or val
        elif key == "surround" and val:
            low = val.lower()
            if low in ("true", "1", "yes", "on"):
                surround = True
            elif low in ("false", "0", "no", "off"):
                surround = False
        elif key in ("listener", "listener_surround") and val:
            resolved = find_sink(val) or val
            if resolved and resolved not in seen_listeners:
                seen_listeners.add(resolved)
                listeners.append({
                    "sink": resolved,
                    "surround": (key == "listener_surround"),
                })

    if destination is None and surround is None and not listeners:
        return None
    return {
        "destination": destination,
        "surround": surround,
        "listeners": listeners,
    }


def _main() -> int:
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Dry-run ASM Jinja2 routing rules.")
    parser.add_argument("--test", action="store_true", help="Print evaluated rules per channel")
    args = parser.parse_args()
    if not args.test:
        parser.print_help()
        return 0
    if not ROUTING_RULES_FILE.exists():
        print(f"No rules file at {ROUTING_RULES_FILE}")
        return 0
    results = {ch: evaluate_channel_rule(ch) for ch in ("game", "chat", "media", "aux")}
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
