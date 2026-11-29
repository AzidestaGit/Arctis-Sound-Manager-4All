# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""Passive read-only stereo peak level monitoring and VU meter widget.

Uses PulseAudio/PipeWire's ``PA_STREAM_PEAK_DETECT`` capture streams with
``PA_STREAM_DONT_INHIBIT_AUTO_SUSPEND``, ``PA_STREAM_DONT_MOVE``, and
``stream.monitor=true``. Because each stream taps a sink's ``.monitor``
(or a source) read-only at 25 Hz, it can never alter routing, inhibit idle
suspend, trigger desktop mic-in-use indicators, or double/triple audio.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QSizePolicy, QWidget

import arctis_sound_manager.gui.theme as _theme

logger = logging.getLogger("PeakMeter")


def level_to_meter_fraction(peak: float, floor_db: float = -48.0) -> float:
    """Map linear peak amplitude in ``[0.0, 1.0]`` to a perceptual ``[0.0, 1.0]`` bar height."""
    if not isinstance(peak, (int, float)) or not math.isfinite(peak) or peak <= 0.0:
        return 0.0
    if peak >= 1.0:
        return 1.0
    db = 20.0 * math.log10(peak)
    if db <= floor_db:
        return 0.0
    return max(0.0, min(1.0, (db - floor_db) / (-floor_db)))


@dataclass
class _ChannelReading:
    latch_l: float = 0.0
    latch_r: float = 0.0
    last_l: float = 0.0
    last_r: float = 0.0
    has_latch: bool = False
    updated_at: float = 0.0


@dataclass
class _StreamEntry:
    stream: Any
    read_cb: Any  # Keep strong reference until AFTER stream_unref!
    source_name: str
    source_token: int


class PeakLevelMonitor:
    """Background worker maintaining persistent passive ``PA_STREAM_PEAK_DETECT`` taps.

    Never connects to PulseAudio or spawns a thread in ``__init__``; call
    :meth:`start` when the mixer becomes visible and :meth:`stop` on hide/exit.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._targets: dict[str, tuple[str, int]] = {}
        self._readings: dict[str, _ChannelReading] = {}

    def start(self) -> None:
        """Start the background monitor thread if not already running."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run,
                name="asm-peak-monitor",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        """Stop the monitor thread and clear all readings."""
        self._stop_event.set()
        with self._lock:
            thread = self._thread
            self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=0.5)
        with self._lock:
            self._readings.clear()

    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def set_targets(self, targets: dict[str, tuple[str, int]]) -> None:
        """Update the map of ``card_key -> (source_name, source_token)``."""
        with self._lock:
            self._targets = dict(targets)
            stale = [k for k in self._readings if k not in self._targets]
            for k in stale:
                del self._readings[k]

    def targets(self) -> dict[str, tuple[str, int]]:
        with self._lock:
            return dict(self._targets)

    def record_sample(
        self, key: str, left: float, right: float, now: float | None = None,
    ) -> None:
        """Record a stereo peak sample in ``[0.0, 1.0]`` for *key*."""
        ts = time.monotonic() if now is None else now
        l_val = max(0.0, min(1.0, float(left)))
        r_val = max(0.0, min(1.0, float(right)))
        with self._lock:
            rec = self._readings.get(key)
            if rec is None:
                self._readings[key] = _ChannelReading(
                    latch_l=l_val,
                    latch_r=r_val,
                    last_l=l_val,
                    last_r=r_val,
                    has_latch=True,
                    updated_at=ts,
                )
            else:
                if rec.has_latch:
                    rec.latch_l = max(rec.latch_l, l_val)
                    rec.latch_r = max(rec.latch_r, r_val)
                else:
                    rec.latch_l = l_val
                    rec.latch_r = r_val
                    rec.has_latch = True
                rec.last_l = l_val
                rec.last_r = r_val
                rec.updated_at = ts

    def levels(self, now: float | None = None) -> dict[str, tuple[float, float]]:
        """Return ``{key: (left, right)}`` linear peaks, decaying idle/suspended streams."""
        ts = time.monotonic() if now is None else now
        out: dict[str, tuple[float, float]] = {}
        with self._lock:
            for key, rec in self._readings.items():
                if rec.has_latch:
                    out[key] = (rec.latch_l, rec.latch_r)
                    rec.has_latch = False
                    continue
                dt = max(0.0, ts - rec.updated_at)
                if dt <= 0.08:
                    out[key] = (rec.last_l, rec.last_r)
                else:
                    factor = 0.15 ** ((dt - 0.08) / 0.15)
                    l_val = rec.last_l * factor
                    r_val = rec.last_r * factor
                    out[key] = (
                        0.0 if l_val < 0.002 else l_val,
                        0.0 if r_val < 0.002 else r_val,
                    )
        return out

    def _open_stream(
        self, c: Any, pulse: Any, key: str, source_name: str, source_token: int,
    ) -> _StreamEntry | None:
        proplist_str = (
            "application.id=org.PulseAudio.pavucontrol "
            "stream.monitor=true "
            f"node.name=asm-peak-{key}"
        )
        proplist = c.pa.proplist_from_string(proplist_str)
        try:
            ss = c.PA_SAMPLE_SPEC(format=c.PA_SAMPLE_FLOAT32NE, rate=25, channels=2)
            stream = c.pa.stream_new_with_proplist(
                pulse._ctx, f"asm-peak-{key}", c.byref(ss), None, proplist,
            )
        finally:
            c.pa.proplist_free(proplist)

        @c.PA_STREAM_REQUEST_CB_T
        def read_cb(st, bs, ud):
            buff, nbytes = c.c_void_p(), c.c_int(bs)
            try:
                c.pa.stream_peek(st, buff, c.byref(nbytes))
            except Exception:
                return
            try:
                if buff and nbytes.value >= 8:
                    nf = nbytes.value // 4
                    arr = c.cast(buff, c.POINTER(c.c_float * nf)).contents
                    l_peak = max(abs(arr[i]) for i in range(0, nf - 1, 2))
                    r_peak = max(abs(arr[i]) for i in range(1, nf, 2))
                    self.record_sample(key, l_peak, r_peak)
                elif buff and nbytes.value >= 4:
                    val = abs(c.cast(buff, c.POINTER(c.c_float))[0])
                    self.record_sample(key, val, val)
            finally:
                if nbytes.value:
                    try:
                        c.pa.stream_drop(st)
                    except Exception:
                        pass

        try:
            c.pa.stream_set_read_callback(stream, read_cb, None)
            c.pa.stream_connect_record(
                stream,
                source_name.encode("utf-8"),
                c.PA_BUFFER_ATTR(fragsize=8, maxlength=2**32 - 1),
                c.PA_STREAM_DONT_MOVE
                | c.PA_STREAM_PEAK_DETECT
                | c.PA_STREAM_ADJUST_LATENCY
                | c.PA_STREAM_DONT_INHIBIT_AUTO_SUSPEND,
            )
        except Exception as exc:
            logger.debug("peak stream open failed for %s (%s): %s", key, source_name, exc)
            try:
                c.pa.stream_set_read_callback(stream, c.PA_STREAM_REQUEST_CB_T(), None)
            except Exception:
                pass
            try:
                c.pa.stream_unref(stream)
            except Exception:
                pass
            return None

        return _StreamEntry(
            stream=stream,
            read_cb=read_cb,
            source_name=source_name,
            source_token=source_token,
        )

    @staticmethod
    def _close_stream(c: Any, entry: _StreamEntry) -> None:
        try:
            c.pa.stream_set_read_callback(entry.stream, c.PA_STREAM_REQUEST_CB_T(), None)
        except Exception:
            pass
        try:
            c.pa.stream_disconnect(entry.stream)
        except Exception:
            pass
        try:
            c.pa.stream_unref(entry.stream)
        except Exception:
            pass

    def _run(self) -> None:
        try:
            import pulsectl
            import pulsectl._pulsectl as c
        except Exception as exc:
            logger.debug("pulsectl unavailable for peak meters: %s", exc)
            return

        while not self._stop_event.is_set():
            pulse = None
            active: dict[str, _StreamEntry] = {}
            try:
                pulse = pulsectl.Pulse("asm-peak-monitor", threading_lock=False)
                while not self._stop_event.is_set():
                    desired = self.targets()
                    for key in list(active.keys()):
                        cur = active[key]
                        want = desired.get(key)
                        if want is None or (cur.source_name, cur.source_token) != want:
                            self._close_stream(c, active.pop(key))
                    for key, (src_name, src_tok) in desired.items():
                        if key not in active and src_name:
                            entry = self._open_stream(c, pulse, key, src_name, src_tok)
                            if entry is not None:
                                active[key] = entry
                    pulse._pulse_poll(0.04)
            except Exception as exc:
                logger.debug("peak monitor loop reset: %s", exc)
            finally:
                for entry in active.values():
                    self._close_stream(c, entry)
                active.clear()
                if pulse is not None:
                    try:
                        pulse.close()
                    except Exception:
                        pass
            if not self._stop_event.is_set():
                self._stop_event.wait(0.5)


class StereoLevelMeter(QWidget):
    """Compact vertical dual-bar L/R VU meter with smooth decay and peak hold."""

    _DECAY_PER_TICK = 0.055
    _HOLD_TICKS = 12
    _HOLD_DECAY = 0.03

    def __init__(self, accent_color: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._accent = accent_color
        self._display_l = 0.0
        self._display_r = 0.0
        self._hold_l = 0.0
        self._hold_r = 0.0
        self._hold_ticks_l = 0
        self._hold_ticks_r = 0
        self.setFixedWidth(12)
        self.setMinimumHeight(140)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.setStyleSheet("background: transparent;")

    def sizeHint(self) -> QSize:
        return QSize(12, 140)

    def set_accent(self, color: str) -> None:
        if color != self._accent:
            self._accent = color
            self.update()

    def levels_fraction(self) -> tuple[float, float]:
        """Current displayed bar heights in ``[0.0, 1.0]`` (for tests/inspection)."""
        return (self._display_l, self._display_r)

    def hold_fraction(self) -> tuple[float, float]:
        """Current peak-hold heights in ``[0.0, 1.0]``."""
        return (self._hold_l, self._hold_r)

    def _step_channel(
        self, target: float, display: float, hold: float, hold_ticks: int,
    ) -> tuple[float, float, int]:
        if target >= display:
            nxt_display = target
        else:
            nxt_display = max(target, display - self._DECAY_PER_TICK)
            if nxt_display < 0.005:
                nxt_display = 0.0

        if nxt_display >= hold and nxt_display > 0.0:
            nxt_hold = nxt_display
            nxt_ticks = self._HOLD_TICKS
        elif hold_ticks > 0:
            nxt_hold = hold
            nxt_ticks = hold_ticks - 1
        else:
            nxt_hold = max(nxt_display, hold - self._HOLD_DECAY)
            if nxt_hold < 0.005:
                nxt_hold = 0.0
            nxt_ticks = 0

        return nxt_display, nxt_hold, nxt_ticks

    def set_levels(self, left: float, right: float) -> None:
        """Advance meter ballistics by one tick using linear peaks in ``[0.0, 1.0]``."""
        fl = level_to_meter_fraction(left)
        fr = level_to_meter_fraction(right)
        prev = (self._display_l, self._display_r, self._hold_l, self._hold_r)
        self._display_l, self._hold_l, self._hold_ticks_l = self._step_channel(
            fl, self._display_l, self._hold_l, self._hold_ticks_l,
        )
        self._display_r, self._hold_r, self._hold_ticks_r = self._step_channel(
            fr, self._display_r, self._hold_r, self._hold_ticks_r,
        )
        if (self._display_l, self._display_r, self._hold_l, self._hold_r) != prev:
            self.update()

    def reset(self) -> None:
        """Immediately zero both bars and peak holds."""
        had_signal = any((self._display_l, self._display_r, self._hold_l, self._hold_r))
        self._display_l = 0.0
        self._display_r = 0.0
        self._hold_l = 0.0
        self._hold_r = 0.0
        self._hold_ticks_l = 0
        self._hold_ticks_r = 0
        if had_signal:
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        h = float(self.height())
        if h <= 2.0:
            painter.end()
            return

        track_bg = QColor(_theme.c("BG_BUTTON"))
        hold_normal = QColor(_theme.c("TEXT_PRIMARY"))
        hold_clip = QColor("#EF4444")

        grad = QLinearGradient(0.0, h, 0.0, 0.0)
        grad.setColorAt(0.0, QColor(self._accent))
        grad.setColorAt(0.75, QColor(self._accent))
        grad.setColorAt(0.90, QColor("#F59E0B"))
        grad.setColorAt(1.0, QColor("#EF4444"))

        painter.setPen(Qt.PenStyle.NoPen)
        for x, frac, hold in (
            (0.0, self._display_l, self._hold_l),
            (8.0, self._display_r, self._hold_r),
        ):
            track_rect = QRectF(x, 0.0, 4.0, h)
            track_path = QPainterPath()
            track_path.addRoundedRect(track_rect, 2.0, 2.0)

            painter.setBrush(track_bg)
            painter.drawPath(track_path)

            if frac > 0.0:
                fill_h = max(2.0, h * frac)
                fill_rect = QRectF(x, h - fill_h, 4.0, fill_h)
                painter.save()
                painter.setClipPath(track_path)
                painter.setBrush(grad)
                painter.drawRoundedRect(fill_rect, 2.0, 2.0)
                painter.restore()

            if hold > 0.02:
                cap_y = max(0.0, min(h - 2.0, h * (1.0 - hold)))
                painter.setBrush(hold_clip if hold >= 0.92 else hold_normal)
                painter.drawRoundedRect(QRectF(x, cap_y, 4.0, 2.0), 1.0, 1.0)

        painter.end()
