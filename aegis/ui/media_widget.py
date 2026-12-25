"""Media-aware progress visualization widget with smooth red->amber->green sweep."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from ..models import MediaType

ASSETS_DIR = Path(__file__).resolve().parent.parent.parent / "assets"


def interpolate_progress_color(percent: float) -> QColor:
    """Smoothly interpolate Red (#EF4444) -> Amber (#F59E0B) -> Green (#22C55E)."""
    p = max(0.0, min(100.0, percent))
    if p <= 50.0:
        t = p / 50.0
        r = int(239 + t * (245 - 239))
        g = int(68 + t * (158 - 68))
        b = int(68 + t * (11 - 68))
    else:
        t = (p - 50.0) / 50.0
        r = int(245 + t * (34 - 245))
        g = int(158 + t * (197 - 158))
        b = int(11 + t * (94 - 11))
    return QColor(r, g, b)


def load_media_pixmap(media_type: MediaType, size: int = 200) -> QPixmap:
    """Load and scale the monochrome PNG artwork for a MediaType."""
    path = ASSETS_DIR / media_type.asset_filename
    if os.path.exists(path):
        pm = QPixmap(str(path))
        if not pm.isNull():
            return pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    # Fallback crisp neutral square if asset missing in stripped test env
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(210, 214, 220))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(int(size * 0.2), int(size * 0.12), int(size * 0.6), int(size * 0.76), 12, 12)
    p.end()
    return QPixmap.fromImage(img)


def _tint_pixmap(source: QPixmap, color: QColor) -> QPixmap:
    """Multiply-tint a grayscale RGBA pixmap preserving alpha and shading."""
    tinted = QPixmap(source.size())
    tinted.fill(Qt.GlobalColor.transparent)
    p = QPainter(tinted)
    p.drawPixmap(0, 0, source)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
    p.fillRect(tinted.rect(), color)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    p.drawPixmap(0, 0, source)
    p.end()
    return tinted


class MediaProgressWidget(QWidget):
    """Renders the target media artwork inside a crisp circular progress ring.

    As wipe progress advances from 0% -> 100%, both the outer ring and a
    bottom-to-top fill sweep across the hardware illustration transition
    smoothly from danger red through amber to verified emerald green.
    """

    def __init__(self, parent: QWidget | None = None, size: int = 228) -> None:
        super().__init__(parent)
        self._widget_size = size
        self.setFixedSize(size, size)

        self._media_type = MediaType.SD_CARD
        self._percent = 0.0
        self._indeterminate = False
        self._error_state = False
        self._spinner_angle = 0.0

        self._base_pixmap = QPixmap()
        self._red_pixmap = QPixmap()
        self._green_pixmap = QPixmap()
        self._cached_tint_step = -1
        self._tinted_pixmap = QPixmap()

        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._advance_spinner)

        self.set_media_type(MediaType.SD_CARD)

    @property
    def media_type(self) -> MediaType:
        return self._media_type

    @property
    def percent(self) -> float:
        return self._percent

    def set_media_type(self, media_type: MediaType) -> None:
        self._media_type = media_type
        art_size = int(self._widget_size * 0.68)
        self._base_pixmap = load_media_pixmap(media_type, size=art_size)
        self._red_pixmap = _tint_pixmap(self._base_pixmap, QColor(239, 92, 92))
        self._green_pixmap = _tint_pixmap(self._base_pixmap, QColor(42, 206, 108))
        self._cached_tint_step = -1
        self.update()

    def set_progress(
        self,
        percent: float,
        indeterminate: bool = False,
        error_state: bool = False,
    ) -> None:
        clamped = max(0.0, min(100.0, float(percent)))
        changed = (
            abs(clamped - self._percent) >= 0.1
            or indeterminate != self._indeterminate
            or error_state != self._error_state
        )
        self._percent = clamped
        self._indeterminate = indeterminate
        self._error_state = error_state

        if indeterminate and not self._timer.isActive():
            self._timer.start()
        elif not indeterminate and self._timer.isActive():
            self._timer.stop()

        if changed:
            self.update()

    def _advance_spinner(self) -> None:
        self._spinner_angle = (self._spinner_angle - 6.0) % 360.0
        self.update()

    def _current_tinted_pixmap(self) -> QPixmap:
        step = int(round(self._percent * 2))  # 0..200 cache granularity
        if step != self._cached_tint_step or self._tinted_pixmap.isNull():
            color = QColor("#EF4444") if self._error_state else interpolate_progress_color(self._percent)
            self._tinted_pixmap = _tint_pixmap(self._base_pixmap, color)
            self._cached_tint_step = step
        return self._tinted_pixmap

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        ring_width = 7.0
        pad = ring_width + 4.0
        ring_rect = QRectF(pad, pad, self.width() - 2 * pad, self.height() - 2 * pad)

        # Subtle circular dark backing
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#181C21"))
        painter.drawEllipse(ring_rect)

        # Track ring
        track_pen = QPen(QColor("#2A313B"), ring_width)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(ring_rect)

        # Active progress arc
        ring_color = QColor("#EF4444") if self._error_state else interpolate_progress_color(self._percent)
        if self._indeterminate:
            ring_color = QColor("#38BDF8")
            arc_pen = QPen(ring_color, ring_width)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            painter.drawArc(ring_rect, int(self._spinner_angle * 16), int(-95 * 16))
        elif self._percent > 0.0:
            arc_pen = QPen(ring_color, ring_width)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            span = -int((self._percent / 100.0) * 360.0 * 16)
            painter.drawArc(ring_rect, 90 * 16, span)

        # Draw centered media artwork with bottom-to-top wipe sweep
        if not self._base_pixmap.isNull():
            pw = self._base_pixmap.width()
            ph = self._base_pixmap.height()
            ox = (self.width() - pw) // 2
            oy = (self.height() - ph) // 2

            if self._error_state:
                painter.drawPixmap(ox, oy, self._red_pixmap)
            elif self._indeterminate:
                painter.drawPixmap(ox, oy, _tint_pixmap(self._base_pixmap, QColor("#94A3B8")))
            elif self._percent <= 0.1:
                painter.drawPixmap(ox, oy, self._red_pixmap)
            elif self._percent >= 99.9:
                painter.drawPixmap(ox, oy, self._green_pixmap)
            else:
                # Composite crisp red (unwiped) + emerald green (wiped) strictly inside media alpha
                comp = QPixmap(self._base_pixmap.size())
                comp.fill(Qt.GlobalColor.transparent)
                cp = QPainter(comp)
                cp.drawPixmap(0, 0, self._red_pixmap)
                fill_h = int(round(ph * (self._percent / 100.0)))
                if fill_h > 0:
                    fill_y = ph - fill_h
                    cp.save()
                    cp.setClipRect(0, fill_y, pw, fill_h)
                    cp.drawPixmap(0, 0, self._green_pixmap)
                    cp.restore()
                    cp.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
                    cp.fillRect(0, max(0, fill_y - 1), pw, 2, QColor(134, 239, 172, 220))
                cp.end()
                painter.drawPixmap(ox, oy, comp)

        painter.end()
