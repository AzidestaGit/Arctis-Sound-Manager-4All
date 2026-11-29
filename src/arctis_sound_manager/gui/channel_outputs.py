# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where each channel's application audio should physically play.

Shared between every GUI surface that lists or changes a channel's output
device — the Sonar/Equalizer page's per-channel selectors (#262) and, before
them, the Channels page's own combos. ``sonar_to_pipewire.py`` keeps its own
copy of the same path and reads it independently on the daemon side; it is
not imported from here to avoid a GUI module depending on daemon internals
(or the reverse), matching how ``scripts/video_router.py`` already does the
same thing as a third, independent reader.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

CHANNEL_OUTPUTS_FILE = Path.home() / ".config" / "arctis_manager" / "channel_output_devices.json"


def load_channel_outputs() -> dict:
    if CHANNEL_OUTPUTS_FILE.exists():
        try:
            return json.loads(CHANNEL_OUTPUTS_FILE.read_text())
        except Exception:
            pass
    return {}


def save_channel_outputs(data: dict) -> None:
    CHANNEL_OUTPUTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CHANNEL_OUTPUTS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(CHANNEL_OUTPUTS_FILE)


def set_channel_output(channel: str, sink_name: str | None) -> None:
    """Send *channel* to *sink_name* — by moving the channel, not its apps.

    This used to drag every application off the channel's virtual sink and
    onto the chosen device. The routing overrides then pulled them back on
    the next pass, so the selection undid itself within seconds and looked
    like it did nothing. Re-linking the channel's own output leaves every
    application exactly where the user put it, and there is nothing left to
    contest the change.
    """
    data = load_channel_outputs()
    if sink_name:
        data[channel] = sink_name
    else:
        data.pop(channel, None)
    save_channel_outputs(data)

    # Apply now rather than waiting for the daemon's next tick — a device
    # switch has to be immediate to feel like it worked. It has to go through
    # the daemon: the enforcement passes resolve the headset via
    # device_state, which is per-process and empty here, so running them in
    # the GUI resolves an empty target and links nothing.
    try:
        from arctis_sound_manager.gui.dbus_wrapper import DbusWrapper
        DbusWrapper.apply_channel_outputs()
    except Exception:
        logger.exception("could not retarget channel '%s'", channel)


def _apply_channel_outputs_dbus(action: str, channel: str) -> None:
    try:
        from arctis_sound_manager.gui.dbus_wrapper import DbusWrapper
        DbusWrapper.apply_channel_outputs()
    except Exception:
        logger.exception("could not %s on channel '%s'", action, channel)


def add_listening_device(channel: str, sink_name: str, surround: bool = False) -> bool:
    """Attach an extra output device to *channel* and apply links immediately."""
    from arctis_sound_manager import channel_listeners
    if channel_listeners.add_channel_listener(channel, sink_name, surround=surround):
        _apply_channel_outputs_dbus("add listening device", channel)
        return True
    return False


def remove_listening_device(channel: str, sink_name: str) -> bool:
    """Detach an extra listening device from *channel* and apply immediately."""
    from arctis_sound_manager import channel_listeners
    if channel_listeners.remove_channel_listener(channel, sink_name):
        _apply_channel_outputs_dbus("remove listening device", channel)
        return True
    return False


def set_listening_device_surround(channel: str, sink_name: str, surround: bool) -> bool:
    """Toggle Stereo vs. Surround for an attached listening device."""
    from arctis_sound_manager import channel_listeners
    if channel_listeners.set_listener_surround(channel, sink_name, surround):
        _apply_channel_outputs_dbus("update listening device surround", channel)
        return True
    return False


def channel_output_options(sinks) -> list[tuple[str, str]]:
    """(id, label) pairs for a "send this channel elsewhere" combo.

    Not "this channel's destination" like the Output channel's own selector:
    the empty first entry means "the headset, same as if nothing were
    chosen", and the headset itself is deliberately excluded from the
    explicit list — that is already what leaving it on "" means, and this
    combo has always been about sending a channel to something *other* than
    the headset ASM already feeds it.
    """
    from arctis_sound_manager.i18n import I18n
    from arctis_sound_manager.pw_utils import is_external_output_sink, sink_label, unstable_nicks

    unstable = unstable_nicks(sinks)

    def _label(sink) -> str:
        # pulsectl's own description before the node name. Both PipeWire
        # properties are optional and Bluetooth sinks routinely ship without
        # either, so a pair of earbuds was listed as
        # "bluez_output.30_96_10_49_54_E2.1" — a MAC address where a product
        # name belongs, which reads as a bug rather than a device.
        # build_sink_options() already ends its ladder this way for the
        # D-Bus pickers (#134 / #146); these combos never got it.
        # A nick the card's other outputs share ("USB Audio #2") gives way
        # to the full description (pw_utils.sink_label).
        return sink_label(sink, unstable) or sink.name

    physical = [s for s in sinks if is_external_output_sink(s)]
    # Name the headset rather than saying "Headset". The default entry is a
    # device like any other in this list, and calling it by a generic word
    # while every sibling shows a product name reads as a placeholder — worse
    # when a second headset is connected and neither row says which one this
    # is. Falls back to the generic label only when the headset is absent,
    # where there is no name to give.
    headset = next(
        (s for s in sinks
         if is_external_output_sink(s, allow_headset=True)
         and not is_external_output_sink(s)),
        None,
    )
    default_label = (_label(headset) if headset is not None
                     else I18n.translate("ui", "headset_output"))
    return [("", default_label)] + [(s.name, _label(s)) for s in physical]


_SPATIAL_CHANNELS = frozenset({"game", "media", "aux"})


def describe_channel_routing(
    channel: str,
    sinks_or_options: list,
    *,
    headset_online: bool = True,
) -> tuple[str, str]:
    """Return ``(short_label, tooltip)`` describing where *channel* is currently routed.

    Accepts either a list of ``pulsectl`` sink objects (from ``HomePage._poll_volumes``)
    or a list of ``(device_id, label)`` pairs (from ``ChannelOutputSelector._devices``).
    Runs completely in-memory with zero ``pw-dump`` subprocesses.
    """
    from arctis_sound_manager import channel_listeners, device_state, routing_rules
    from arctis_sound_manager.settings import GeneralSettings

    present_sinks: set[str] = set()
    label_map: dict[str, str] = {}
    alias_to_name: dict[str, str] = {}
    default_headset_label = ""
    detected_physical = ""

    if sinks_or_options and hasattr(sinks_or_options[0], "name"):
        for sink in sinks_or_options:
            sname = getattr(sink, "name", "") or ""
            if not sname:
                continue
            present_sinks.add(sname)
            props = getattr(sink, "proplist", None) or {}
            nick = str(props.get("node.nick", "") or "")
            desc = (
                getattr(sink, "description", "")
                or props.get("node.description", "")
                or nick
                or sname
            )
            label_map[sname] = desc
            if nick:
                alias_to_name.setdefault(nick, sname)
            if desc:
                alias_to_name.setdefault(desc, sname)
            if not detected_physical and (
                sname.startswith("alsa_output") or sname.startswith("bluez_output")
            ):
                if "SteelSeries" in sname or props.get("device.vendor.id") == "0x1038":
                    detected_physical = sname
        physical = (
            device_state.get_physical_out_chat()
            if channel == "chat"
            else device_state.get_physical_out_game()
        ) or detected_physical
    else:
        for dev_id, lbl in sinks_or_options or ():
            if dev_id:
                present_sinks.add(dev_id)
                label_map[dev_id] = lbl
                if lbl:
                    alias_to_name.setdefault(lbl, dev_id)
            elif lbl:
                default_headset_label = lbl
        physical = (
            device_state.get_physical_out_chat()
            if channel == "chat"
            else device_state.get_physical_out_game()
        ) or "__headset__"
        if default_headset_label:
            label_map.setdefault(physical, default_headset_label)

    def _resolve_target(ident: str) -> str:
        ident = (ident or "").strip()
        if not ident:
            return ""
        if ident in present_sinks:
            return ident
        if ident in alias_to_name:
            return alias_to_name[ident]
        # Substring fallback on label/nick when a D-Bus nick omits "Analog Stereo"
        low = ident.lower()
        for sname, lbl in label_map.items():
            if sname in present_sinks and low in lbl.lower():
                return sname
        return ""

    pw_nodes = [
        {
            "id": i + 1,
            "type": "PipeWire:Interface:Node",
            "info": {
                "props": {
                    "node.name": name,
                    "media.class": "Audio/Sink",
                    "node.description": label_map.get(name, name),
                }
            },
        }
        for i, name in enumerate(sorted(present_sinks))
    ]

    rule = routing_rules.evaluate_channel_rule(
        channel,
        data=pw_nodes,
        headset_online=headset_online,
        dac_connected=bool(physical and physical != "__headset__") or bool(default_headset_label),
    )

    dest = ""
    reason = "headset"
    fallback_surround = False

    if rule and rule.get("destination"):
        r_dest = str(rule["destination"])
        resolved_rule = r_dest if r_dest == physical else _resolve_target(r_dest)
        if resolved_rule:
            dest = resolved_rule
            reason = "rule"

    if not dest:
        chosen = load_channel_outputs().get(channel)
        if chosen and chosen != physical:
            resolved_chosen = _resolve_target(chosen)
            if resolved_chosen:
                dest = resolved_chosen
                reason = "override"

    if not dest and not headset_online:
        try:
            gs = GeneralSettings.read_from_file()
            redir_on = bool(getattr(gs, "redirect_audio_on_disconnect", False))
            redir_mode = int(getattr(gs, "redirect_disconnect_mode", 0) or 0)
            redir_dev = str(getattr(gs, "redirect_audio_on_disconnect_device", "") or "")
            if redir_on and redir_mode == 1:
                resolved_redir = _resolve_target(redir_dev) if redir_dev else next(
                    (
                        s for s in sorted(present_sinks)
                        if s != physical
                        and (s.startswith("alsa_output") or s.startswith("bluez_output"))
                        and "SteelSeries" not in s
                    ),
                    "",
                )
                if resolved_redir and resolved_redir != physical:
                    dest = resolved_redir
                    reason = "fallback"
                    fallback_surround = bool(getattr(gs, "redirect_disconnect_surround", False))
        except Exception:
            pass

    if not dest:
        dest = physical
        reason = "headset"

    dest_label = label_map.get(dest, "") or (
        default_headset_label if dest and dest == physical else (
            "Headset" if dest and dest == physical else dest
        )
    )
    if not dest_label:
        return "", ""

    configured_listeners: list[dict] = list(channel_listeners.get_channel_listeners(channel))
    if rule and rule.get("listeners"):
        seen_l = {e["sink"] for e in configured_listeners}
        for r_entry in rule["listeners"]:
            if r_entry.get("sink") and r_entry["sink"] not in seen_l:
                seen_l.add(r_entry["sink"])
                configured_listeners.append(r_entry)

    active_listeners: list[tuple[str, bool]] = []
    offline_listeners: list[tuple[str, bool]] = []
    for entry in configured_listeners:
        l_sink = str(entry.get("sink") or "")
        if not l_sink or l_sink == dest:
            continue
        l_surr = bool(entry.get("surround", False))
        if l_sink in present_sinks:
            active_listeners.append((l_sink, l_surr))
        else:
            offline_listeners.append((l_sink, l_surr))

    is_spatial = channel in _SPATIAL_CHANNELS
    mode_str = "Surround" if fallback_surround else "Stereo"

    if reason == "fallback":
        short = f"↳ {dest_label} ({mode_str})" if is_spatial else f"↳ {dest_label}"
    else:
        short = dest_label

    if len(active_listeners) == 1:
        l_sink, _ = active_listeners[0]
        short = f"{short} + {label_map.get(l_sink, l_sink)}"
    elif len(active_listeners) > 1:
        short = f"{short} +{len(active_listeners)}"

    if reason == "fallback":
        suffix = f"fallback while headset offline · {mode_str}" if is_spatial else "fallback while headset offline"
        tooltip_lines = [f"Primary output: {dest_label} ({suffix})"]
    else:
        tooltip_lines = [f"Primary output: {dest_label}"]

    if active_listeners or offline_listeners:
        parts: list[str] = []
        for l_sink, l_surr in active_listeners:
            l_name = label_map.get(l_sink, l_sink)
            if is_spatial:
                parts.append(f"{l_name} ({'Surround' if l_surr else 'Stereo'})")
            else:
                parts.append(l_name)
        for l_sink, _ in offline_listeners:
            parts.append(f"{label_map.get(l_sink, l_sink)} (offline)")
        tooltip_lines.append(f"Listening devices: {', '.join(parts)}")

    return short, "\n".join(tooltip_lines)
