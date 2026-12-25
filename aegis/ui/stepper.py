"""Persistent 4-stage wizard stepper widget."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from .theme import COLORS

STEPS = ("Select Drive", "Confirm", "Wipe", "Format")


class StepperWidget(QWidget):
    """Displays current position across the 4-stage Aegis workflow."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current = 0
        self._badges: list[QLabel] = []
        self._labels: list[QLabel] = []
        self._connectors: list[QFrame] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        for idx, title in enumerate(STEPS):
            badge = QLabel(str(idx + 1))
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFixedSize(22, 22)

            label = QLabel(title)
            label.setStyleSheet("background: transparent;")

            layout.addWidget(badge)
            layout.addWidget(label)
            self._badges.append(badge)
            self._labels.append(label)

            if idx < len(STEPS) - 1:
                line = QFrame()
                line.setFixedHeight(2)
                line.setFixedWidth(22)
                layout.addWidget(line)
                self._connectors.append(line)

        self.set_step(0)

    @property
    def current_step(self) -> int:
        return self._current

    def set_step(self, step_index: int) -> None:
        self._current = max(0, min(len(STEPS) - 1, step_index))
        c = COLORS

        for idx in range(len(STEPS)):
            badge = self._badges[idx]
            label = self._labels[idx]

            if idx < self._current:
                badge.setText("✓")
                badge.setStyleSheet(
                    f"background-color: {c['accent_success_bg']};"
                    f"color: {c['accent_success']};"
                    f"border: 1px solid {c['accent_success']};"
                    "border-radius: 11px; font-size: 11px; font-weight: 700;"
                )
                label.setStyleSheet(
                    f"color: {c['text_secondary']}; font-size: 12px; font-weight: 500; background: transparent;"
                )
            elif idx == self._current:
                badge.setText(str(idx + 1))
                badge.setStyleSheet(
                    f"background-color: {c['accent_primary']};"
                    "color: #FFFFFF;"
                    f"border: 1px solid {c['accent_primary']};"
                    "border-radius: 11px; font-size: 11px; font-weight: 700;"
                )
                label.setStyleSheet(
                    f"color: {c['text_primary']}; font-size: 12px; font-weight: 700; background: transparent;"
                )
            else:
                badge.setText(str(idx + 1))
                badge.setStyleSheet(
                    f"background-color: {c['bg_elevated']};"
                    f"color: {c['text_muted']};"
                    f"border: 1px solid {c['border_subtle']};"
                    "border-radius: 11px; font-size: 11px; font-weight: 600;"
                )
                label.setStyleSheet(
                    f"color: {c['text_muted']}; font-size: 12px; font-weight: 500; background: transparent;"
                )

        for idx, line in enumerate(self._connectors):
            color = c["accent_success"] if idx < self._current else c["border_subtle"]
            line.setStyleSheet(f"background-color: {color}; border: none;")
