"""Accessible selectable drive card with metadata, safety badges, and media override."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..models import DriveInfo, MediaType, SafetyStatus
from ..telemetry import format_bytes
from .media_widget import _tint_pixmap, load_media_pixmap


class DriveCard(QFrame):
    """Displays a physical drive with safety indicators and optional media override."""

    selected = Signal(object)  # DriveInfo
    media_changed = Signal(str, object)  # (drive_path, MediaType)
    browse_requested = Signal(str)  # mountpoint path

    def __init__(self, drive: DriveInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.drive = drive
        self._media_type = drive.detected_media
        self._is_selected = False

        self.setObjectName("DriveCard")
        self.setProperty("selectable", drive.is_selectable)
        self.setProperty("selected", False)
        self.setProperty("blocked", drive.safety_status.is_blocked)

        if drive.is_selectable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        else:
            self.setCursor(Qt.CursorShape.ForbiddenCursor)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setToolTip(drive.safety_reason)

        self.setAccessibleName(
            f"{drive.display_name}, {drive.path}, {format_bytes(drive.size_bytes)}, {drive.safety_status.badge_text}"
        )

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(14)

        # Media artwork thumbnail
        self._icon_label = QLabel()
        self._icon_label.setFixedSize(46, 46)
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_label.setStyleSheet("background: transparent;")
        root.addWidget(self._icon_label)

        # Center metadata column
        info_col = QVBoxLayout()
        info_col.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        title = QLabel(drive.display_name)
        title_color = "#6B7280" if drive.safety_status.is_blocked else "#F1F5F9"
        title.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {title_color}; background: transparent;")
        top_row.addWidget(title)

        path_pill = QLabel(drive.path)
        path_pill.setObjectName("MonoMuted")
        path_pill.setProperty("badge", "neutral")
        top_row.addWidget(path_pill)

        tran_pill = QLabel(drive.transport.upper())
        tran_pill.setProperty("badge", "neutral")
        top_row.addWidget(tran_pill)

        if drive.removable and not drive.safety_status.is_blocked:
            rm_pill = QLabel("Removable")
            rm_pill.setProperty("badge", "info")
            top_row.addWidget(rm_pill)

        if drive.has_home_dir and drive.has_os_root:
            home_pill = QLabel("🏠 OS & Home (/home)")
            home_pill.setProperty("badge", "blocked")
            top_row.addWidget(home_pill)
        elif drive.has_home_dir:
            home_pill = QLabel("🏠 Home Directory (/home)")
            home_pill.setProperty("badge", "blocked")
            top_row.addWidget(home_pill)
        elif drive.has_os_root:
            os_pill = QLabel("OS Root (/)")
            os_pill.setProperty("badge", "blocked")
            top_row.addWidget(os_pill)

        if drive.volume_labels:
            vol_pill = QLabel(f'"{drive.volume_labels[0]}"')
            vol_pill.setProperty("badge", "neutral")
            top_row.addWidget(vol_pill)

        top_row.addStretch()
        info_col.addLayout(top_row)

        # Subtitle row: capacity + used space, serial, mountpoints, or block reason
        if drive.used_bytes is not None and drive.size_bytes > 0:
            used_pct = min(100, int(round((drive.used_bytes / drive.size_bytes) * 100)))
            cap_text = f"{format_bytes(drive.used_bytes)} used of {format_bytes(drive.size_bytes)} ({used_pct}%)"
        else:
            cap_text = f"{format_bytes(drive.size_bytes)} · Unmounted"

        sub_parts = [cap_text]
        if drive.serial:
            sub_parts.append(f"S/N {drive.serial}")
        if drive.safety_status.is_blocked or drive.safety_status is SafetyStatus.MOUNTED_WARNING:
            sub_parts.append(drive.safety_reason)
        elif drive.supports_discard:
            sub_parts.append("TRIM/Discard supported")

        subtitle = QLabel(" · ".join(sub_parts))
        subtitle.setWordWrap(True)
        sub_color = "#64748B" if drive.safety_status.is_blocked else "#94A3B8"
        subtitle.setStyleSheet(f"font-size: 12px; color: {sub_color}; background: transparent;")
        info_col.addWidget(subtitle)

        root.addLayout(info_col, stretch=1)

        # Right status + media-type override column
        right_col = QVBoxLayout()
        right_col.setSpacing(6)
        right_col.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        badge_kind = {
            SafetyStatus.READY: "ready",
            SafetyStatus.MOUNTED_WARNING: "warning",
            SafetyStatus.BLOCKED_SYSTEM: "blocked",
            SafetyStatus.BLOCKED_LUKS_OPEN: "blocked",
            SafetyStatus.BLOCKED_READ_ONLY: "blocked",
        }[drive.safety_status]
        prefix = "🔒 " if drive.safety_status.is_blocked else ("⚠ " if drive.safety_status is SafetyStatus.MOUNTED_WARNING else "● ")
        status_badge = QLabel(f"{prefix}{drive.safety_status.badge_text}")
        status_badge.setProperty("badge", badge_kind)
        right_col.addWidget(status_badge, alignment=Qt.AlignmentFlag.AlignRight)

        # Action row under badge: Browse button (for mounted drives) + Media override (when selected)
        action_row = QHBoxLayout()
        action_row.setSpacing(6)
        action_row.setAlignment(Qt.AlignmentFlag.AlignRight)

        self.browse_btn: QPushButton | None = None
        if drive.browsable_mountpoint:
            mp = drive.browsable_mountpoint
            self.browse_btn = QPushButton("📂 Open Folder")
            self.browse_btn.setProperty("variant", "ghost")
            self.browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.browse_btn.setToolTip(f"Open {mp} in your file manager to double-check its contents")
            self.browse_btn.setStyleSheet("padding: 4px 10px; font-size: 11px; min-height: 16px;")
            self.browse_btn.clicked.connect(lambda _checked=False, path=mp: self.browse_requested.emit(path))
            action_row.addWidget(self.browse_btn)

        # Inline media-type selector (visible when selected so USB SD readers can pick SD Card in 1 click)
        self._media_combo = QComboBox()
        self._media_combo.setToolTip("Override detected media artwork (useful for generic USB SD card readers)")
        self._media_combo.setFixedWidth(124)
        for mt in MediaType:
            self._media_combo.addItem(mt.label, mt)
        self._media_combo.setCurrentIndex(list(MediaType).index(self._media_type))
        self._media_combo.currentIndexChanged.connect(self._on_media_combo_changed)
        self._media_combo.setVisible(False)
        action_row.addWidget(self._media_combo)

        right_col.addLayout(action_row)

        root.addLayout(right_col)
        self._refresh_icon()

    @property
    def media_type(self) -> MediaType:
        return self._media_type

    def _refresh_icon(self) -> None:
        base = load_media_pixmap(self._media_type, size=42)
        if self.drive.safety_status.is_blocked:
            tint = QColor("#525A66")
        elif self._is_selected:
            tint = QColor("#60A5FA")
        else:
            tint = QColor("#CBD5E1")
        self._icon_label.setPixmap(_tint_pixmap(base, tint))

    def set_selected(self, value: bool) -> None:
        if not self.drive.is_selectable:
            value = False
        self._is_selected = value
        self.setProperty("selected", value)
        self._media_combo.setVisible(value)
        self._refresh_icon()
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def _on_media_combo_changed(self, idx: int) -> None:
        mt = self._media_combo.itemData(idx)
        if isinstance(mt, MediaType):
            self._media_type = mt
            self._refresh_icon()
            self.media_changed.emit(self.drive.path, mt)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.drive.is_selectable and event.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(self.drive)
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if self.drive.is_selectable and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.selected.emit(self.drive)
            return
        super().keyPressEvent(event)
