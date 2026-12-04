# Copyright (C) 2022 Giacomo Furlan (elegos) — original work
# Copyright (C) 2026 loteran — modifications
# SPDX-License-Identifier: GPL-3.0-or-later

"""The one on/off switch used on every page.

Look: [optional caption]  [track with knob]  On / Off

The "On"/"Off" word sits right beside the track so nobody has to guess which
side of the knob means on. QDualState, which writes its own words (Low/High,
Speed/Range), turns the built-in word off.
"""

from PySide6.QtCore import (Property, QAbstractAnimation, QEasingCurve, QPoint,
                            QPropertyAnimation, QRect, QSize, Qt)
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPaintEvent
from PySide6.QtWidgets import QCheckBox, QWidget

import arctis_sound_manager.gui.theme as _theme

LEFT_MARGIN = 3
_HEIGHT = 28
_KNOB = 22
_GAP = 8          # between caption / track / word


def state_words() -> tuple[str, str]:
    """('Off', 'On') in the user's language, English if missing."""
    try:
        from arctis_sound_manager.i18n import I18n
        off = I18n.translate('settings_values', 'off')
        on = I18n.translate('settings_values', 'on')
    except Exception:  # noqa: BLE001 — no language loaded (tests, early start)
        off, on = 'off', 'on'
    return (off if off and off != 'off' else 'Off',
            on if on and on != 'on' else 'On')


class QToggle(QCheckBox):
    def __init__(self, parent: QWidget|None = None, width: int = 60, is_checkbox: bool = False,
                 show_word: bool|None = None, text: str = ""):
        '''
        Args:
            parent: The parent widget
            width: The width of the track (the pill), not the whole widget
            is_checkbox: If the toggle is a checkbox, then it will use an accent color when enabled
            show_word: paint "On"/"Off" beside the track. Defaults to is_checkbox
                (a plain on/off switch); QDualState passes False, it has its own words.
            text: optional caption shown to the left of the track
        '''
        super().__init__(text, parent)
        self._track_w = width
        self.is_checkbox = is_checkbox
        self.show_word = is_checkbox if show_word is None else show_word
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._resize_to_content()

        self._circle_position = LEFT_MARGIN
        self.animation = QPropertyAnimation(self, b'circle_position', self)
        self.animation.setEasingCurve(QEasingCurve.Type.OutExpo)
        self.animation.setDuration(500)

        self.checkStateChanged.connect(self.start_animation_transition)

    # ── Size ─────────────────────────────────────────────────────────────────

    def _caption_w(self) -> int:
        return QFontMetrics(self.font()).horizontalAdvance(self.text()) + _GAP if self.text() else 0

    def _word_w(self) -> int:
        if not self.show_word:
            return 0
        fm = QFontMetrics(self.font())
        return _GAP + max(fm.horizontalAdvance(w) for w in state_words())

    def _content_w(self) -> int:
        return self._caption_w() + self._track_w + self._word_w()

    def _resize_to_content(self) -> None:
        if self.text():
            # A caption can be any length: let the layout size it.
            self.setMinimumSize(self._content_w(), _HEIGHT)
            self.setMaximumSize(16777215, _HEIGHT)
        else:
            self.setFixedSize(self._content_w(), _HEIGHT)
        self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._content_w(), _HEIGHT)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        if hasattr(self, '_track_w'):
            self._resize_to_content()

    def changeEvent(self, event):
        super().changeEvent(event)
        if hasattr(self, '_track_w') and event.type() == event.Type.FontChange:
            self._resize_to_content()

    # ── Knob ─────────────────────────────────────────────────────────────────

    def start_animation_transition(self, value: bool):
        self.animation.stop()
        if not self.isVisible():
            # Being created with its value, or updated on a page not on
            # screen: nothing to watch, so no slide. A switch made "on" used to
            # slide over from "off" the first time its page was looked at.
            self._circle_position = self._rest_position(value == Qt.CheckState.Checked)
            self.update()
            return

        self.animation.setEndValue(self._rest_position(value == Qt.CheckState.Checked))

        self.animation.start()

    @Property(float)
    def circle_position(self) -> float:
        return self._circle_position

    @circle_position.setter
    def circle_position(self, value: float):
        self._circle_position = value
        self.update()

    def _rest_position(self, checked: bool) -> float:
        """Knob x inside the track (0 = track's left edge)."""
        return self._track_w - LEFT_MARGIN - _KNOB if checked else LEFT_MARGIN

    def hitButton(self, pos: QPoint) -> bool:
        return self.contentsRect().contains(pos)

    # ── Paint ────────────────────────────────────────────────────────────────

    def paintEvent(self, event: QPaintEvent):
        # setChecked() under blockSignals() never starts the animation: snap
        # the knob to the real state instead of leaving it on the wrong side
        if self.animation.state() != QAbstractAnimation.State.Running:
            self._circle_position = self._rest_position(self.isChecked())

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.45)
        text_colour = QColor(_theme.c("TEXT_PRIMARY"))

        x = 0
        if self.text():
            cap_w = self.width() - self._track_w - self._word_w()
            painter.setPen(text_colour)
            painter.drawText(QRect(0, 0, cap_w - _GAP, _HEIGHT),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                             self.text())
            x = cap_w

        # Background: theme colours, read at paint time so a theme switch or the
        # editor's live preview recolours the switch on its next repaint
        painter.setPen(Qt.PenStyle.NoPen)
        on = self.is_checkbox and self.isChecked()
        painter.setBrush(QColor(_theme.c("TOGGLE_ON" if on else "TOGGLE_OFF")))
        painter.drawRoundedRect(x, 0, self._track_w, _HEIGHT, _HEIGHT / 2, _HEIGHT / 2)

        # Status circle
        painter.setBrush(self.palette().buttonText())
        painter.drawEllipse(x + self._circle_position, 3, _KNOB, _KNOB)

        if self.show_word:
            off, on_word = state_words()
            painter.setPen(text_colour)
            painter.drawText(QRect(x + self._track_w + _GAP, 0, self._word_w(), _HEIGHT),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                             on_word if self.isChecked() else off)

        painter.end()
