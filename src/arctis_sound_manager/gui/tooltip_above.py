# SPDX-License-Identifier: GPL-3.0-or-later
"""Hover tips that open ABOVE the mouse pointer.

Qt draws a tooltip below the cursor and gives us no setting to change that.
So one filter, installed once on the whole app, catches the "show a tip" event,
works out where the tip should sit, and shows it there itself.

The sums live in `place_tip_above` so they can be tested without a window.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt
from PySide6.QtGui import QFontMetrics, QTextDocument
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

# Qt puts a tip at (pointer + 2, pointer + 16) on its own. We pass a point that
# cancels this, so the tip lands where we want.
_QT_OFFSET_X = 2
_QT_OFFSET_Y = 16
# Space between the tip and the pointer.
GAP = 12
# Padding from the QToolTip style rule in theme.py (6px / 8px) plus border.
_PAD_X = 18
_PAD_Y = 14
# Plain text tips never wrap; keep very long ones from running off screen.
_MAX_WIDTH = 480


def place_tip_above(cursor: tuple[int, int], size: tuple[int, int],
                    screen: tuple[int, int, int, int], gap: int = GAP) -> tuple[int, int, bool]:
    """Return (x, y, above) for the top-left corner of a tip.

    cursor: pointer position. size: (width, height) of the whole tip.
    screen: (left, top, right, bottom) of the usable screen area.
    If the tip would poke out of the top of the screen, it goes below the
    pointer instead (above=False). It is also kept inside the left and right edges.
    """
    cx, cy = cursor
    w, h = size
    left, top, right, _bottom = screen
    y = cy - h - gap
    above = y >= top
    if not above:
        y = cy + _QT_OFFSET_Y  # same spot Qt would use
    x = cx - w // 2
    x = max(left, min(x, right - w))
    return x, y, above


def _tip_size(text: str) -> tuple[int, int]:
    font = QToolTip.font()
    if Qt.mightBeRichText(text):
        doc = QTextDocument()
        doc.setDefaultFont(font)
        doc.setHtml(text)
        doc.setTextWidth(_MAX_WIDTH)
        w = int(doc.idealWidth())
        h = int(doc.size().height())
    else:
        r = QFontMetrics(font).boundingRect(QRect(0, 0, _MAX_WIDTH, 10000), 0, text)
        w, h = r.width(), r.height()
    return w + _PAD_X, h + _PAD_Y


class TooltipAboveFilter(QObject):
    """Install with `app.installEventFilter(TooltipAboveFilter(app))`."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._last: tuple[int, str] | None = None

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        t = event.type()
        if t == QEvent.Type.ToolTip and isinstance(obj, QWidget):
            text = obj.toolTip()
            if not text:
                return False  # let Qt handle it (menus, actions, ...)
            key = (id(obj), text)
            if self._last == key and QToolTip.isVisible():
                return True  # already showing: do not flicker on tiny moves
            try:
                gp = event.globalPos()
                screen = obj.screen() or QApplication.primaryScreen()
                g = screen.availableGeometry()
                w, h = _tip_size(text)
                x, y, _ = place_tip_above((gp.x(), gp.y()), (w, h),
                                          (g.left(), g.top(), g.right() + 1, g.bottom() + 1))
                QToolTip.showText(QPoint(x - _QT_OFFSET_X, y - _QT_OFFSET_Y), text, obj)
            except Exception:  # never break the app over a tip
                return False
            self._last = key
            return True
        if t in (QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.MouseButtonPress):
            self._last = None
        return False


def install(app: QApplication) -> TooltipAboveFilter:
    flt = TooltipAboveFilter(app)
    app.installEventFilter(flt)
    return flt
