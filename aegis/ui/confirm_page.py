"""Step 2: Explicit destructive confirmation with summary card and keyboard flow."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..models import DriveInfo, MediaType, WipeMethod
from ..telemetry import format_bytes
from .media_widget import _tint_pixmap, load_media_pixmap

CONFIRM_PHRASE = "YES I WANT TO WIPE THIS DRIVE"


class ConfirmPage(QWidget):
    """Step 2 screen: verify exact drive identity and require typed authorization."""

    confirmed = Signal()
    back_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._drive: DriveInfo | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        title = QLabel("Confirm Permanent Data Destruction")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Verify every hardware detail below before erasing all data on this drive.")
        subtitle.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # Target Summary Card
        summary = QFrame()
        summary.setObjectName("SurfaceCard")
        s_row = QHBoxLayout(summary)
        s_row.setContentsMargins(16, 16, 16, 16)
        s_row.setSpacing(16)

        self._media_icon = QLabel()
        self._media_icon.setFixedSize(72, 72)
        self._media_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._media_icon.setStyleSheet("background: transparent;")
        s_row.addWidget(self._media_icon)

        meta = QVBoxLayout()
        meta.setSpacing(4)
        self._drive_title = QLabel("")
        self._drive_title.setStyleSheet("font-size: 16px; font-weight: 700; background: transparent;")
        self._drive_path_meta = QLabel("")
        self._drive_path_meta.setObjectName("MonoMuted")
        self._method_meta = QLabel("")
        self._method_meta.setObjectName("HelperText")
        meta.addWidget(self._drive_title)
        meta.addWidget(self._drive_path_meta)
        meta.addWidget(self._method_meta)
        s_row.addLayout(meta, stretch=1)
        root.addWidget(summary)

        # Danger Callout Banner
        warn = QFrame()
        warn.setObjectName("DangerBanner")
        w_layout = QVBoxLayout(warn)
        w_layout.setContentsMargins(14, 12, 14, 12)
        w_layout.setSpacing(4)

        w_head = QLabel("⚠  This operation cannot be undone")
        w_head.setStyleSheet("font-size: 13px; font-weight: 700; color: #FCA5A5; background: transparent;")
        self._warn_body = QLabel(
            "All partitions, filesystems, and data on the target device will be permanently destroyed."
        )
        self._warn_body.setWordWrap(True)
        self._warn_body.setStyleSheet("font-size: 12px; color: #FECACA; background: transparent;")
        w_layout.addWidget(w_head)
        w_layout.addWidget(self._warn_body)
        root.addWidget(warn)

        # Typed confirmation card
        input_card = QFrame()
        input_card.setObjectName("SurfaceCard")
        ic = QVBoxLayout(input_card)
        ic.setContentsMargins(16, 16, 16, 16)
        ic.setSpacing(10)

        prompt_row = QHBoxLayout()
        prompt_lbl = QLabel("Type the exact confirmation phrase to unlock destruction:")
        prompt_lbl.setStyleSheet("font-weight: 600; background: transparent;")
        self._match_badge = QLabel("Waiting for confirmation")
        self._match_badge.setProperty("badge", "neutral")
        prompt_row.addWidget(prompt_lbl)
        prompt_row.addStretch()
        prompt_row.addWidget(self._match_badge)
        ic.addLayout(prompt_row)

        phrase_box = QLabel(CONFIRM_PHRASE)
        phrase_box.setObjectName("MonoValue")
        phrase_box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        phrase_box.setStyleSheet(
            "background-color: #121417; border: 1px solid #2C333D; "
            "border-radius: 6px; padding: 8px 12px; font-size: 13px; font-weight: 700; color: #FCA5A5;"
        )
        ic.addWidget(phrase_box)

        self.phrase_input = QLineEdit()
        self.phrase_input.setPlaceholderText(CONFIRM_PHRASE)
        self.phrase_input.setAccessibleName("Confirmation phrase")
        self.phrase_input.textChanged.connect(self._on_text_changed)
        self.phrase_input.returnPressed.connect(self._on_return_pressed)
        ic.addWidget(self.phrase_input)

        root.addWidget(input_card)
        root.addStretch()

        # Footer
        footer = QHBoxLayout()
        self.back_btn = QPushButton("← Back")
        self.back_btn.setProperty("variant", "ghost")
        self.back_btn.clicked.connect(self.back_requested.emit)
        footer.addWidget(self.back_btn)

        footer.addStretch()

        self.destroy_btn = QPushButton("Destroy All Data")
        self.destroy_btn.setProperty("variant", "danger")
        self.destroy_btn.setEnabled(False)
        self.destroy_btn.clicked.connect(self.confirmed.emit)
        footer.addWidget(self.destroy_btn)
        root.addLayout(footer)

    def configure(
        self,
        drive: DriveInfo,
        media_type: MediaType,
        method: WipeMethod,
        format_only: bool = False,
    ) -> None:
        self._drive = drive
        base = load_media_pixmap(media_type, size=64)
        self._media_icon.setPixmap(_tint_pixmap(base, QColor("#EF4444")))

        self._drive_title.setText(f"{drive.display_name}  ({format_bytes(drive.size_bytes)})")
        sn = f" · S/N {drive.serial}" if drive.serial else ""
        self._drive_path_meta.setText(f"{drive.path} · {drive.transport.upper()} · {media_type.label}{sn}")
        if format_only:
            self._method_meta.setText("Action: Format Only — Skips full sector wipe and replaces partition table & filesystem")
            self.destroy_btn.setText("Proceed to Format")
        else:
            self._method_meta.setText(f"Wipe Method: {method.title} — {method.subtitle}")
            self.destroy_btn.setText("Destroy All Data")

        if drive.mountpoints:
            mps = ", ".join(drive.mountpoints)
            self._warn_body.setText(
                f"Active mountpoints ({mps}) will be unmounted automatically before all sectors on {drive.path} are permanently overwritten."
            )
        else:
            self._warn_body.setText(
                f"All partitions, filesystems, and data on {drive.path} will be permanently overwritten and cannot be recovered."
            )

        self.phrase_input.clear()
        self._on_text_changed("")
        self.phrase_input.setFocus()

    def _on_text_changed(self, text: str) -> None:
        matched = text == CONFIRM_PHRASE
        self.destroy_btn.setEnabled(matched)
        if matched:
            self._match_badge.setText("✓ Confirmed")
            self._match_badge.setProperty("badge", "ready")
        else:
            self._match_badge.setText("Exact match required")
            self._match_badge.setProperty("badge", "neutral")
        self._match_badge.style().unpolish(self._match_badge)
        self._match_badge.style().polish(self._match_badge)

    def _on_return_pressed(self) -> None:
        if self.destroy_btn.isEnabled():
            self.confirmed.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.back_requested.emit()
            return
        super().keyPressEvent(event)
