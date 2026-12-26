"""Step 1: Drive selection, safety inspection, media override, and wipe method picker."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..discovery import discover_drives, open_in_file_manager
from ..models import DriveInfo, MediaType, WipeMethod
from .drive_card import DriveCard


class SelectPage(QWidget):
    """Step 1 screen: pick an eligible drive and choose the wipe method."""

    proceed_requested = Signal(object, object, object)  # (DriveInfo, MediaType, WipeMethod)
    format_only_requested = Signal(object, object)  # (DriveInfo, MediaType)

    def __init__(self, dry_run: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dry_run = dry_run
        self._drives: list[DriveInfo] = []
        self._cards: list[DriveCard] = []
        self._selected_drive: DriveInfo | None = None
        self._media_overrides: dict[str, MediaType] = {}
        self._method = WipeMethod.ZERO_FILL

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        # Page header
        header_row = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Select Drive to Wipe")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "System and unlocked LUKS drives are locked automatically. "
            "Select an eligible drive to configure its wipe."
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header_row.addLayout(title_col, stretch=1)

        self.refresh_btn = QPushButton("↻ Refresh")
        self.refresh_btn.setToolTip("Rescan attached block devices (F5)")
        self.refresh_btn.clicked.connect(self.refresh_drives)
        header_row.addWidget(self.refresh_btn, alignment=Qt.AlignmentFlag.AlignTop)
        root.addLayout(header_row)

        QShortcut(QKeySequence(Qt.Key.Key_F5), self).activated.connect(self.refresh_drives)

        # Inline error banner (hidden unless discovery fails)
        self._error_banner = QFrame()
        self._error_banner.setObjectName("DangerBanner")
        eb_layout = QHBoxLayout(self._error_banner)
        eb_layout.setContentsMargins(12, 8, 12, 8)
        self._error_label = QLabel("")
        self._error_label.setObjectName("ErrorText")
        self._error_label.setWordWrap(True)
        eb_layout.addWidget(self._error_label)
        self._error_banner.setVisible(False)
        root.addWidget(self._error_banner)

        # Scrollable list of drive cards
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._list_container = QWidget()
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(0, 0, 4, 0)
        self._list_layout.setSpacing(10)
        self._scroll.setWidget(self._list_container)
        root.addWidget(self._scroll, stretch=1)

        # Wipe Method option card (cleanly exposed practical control)
        method_card = QFrame()
        method_card.setObjectName("SurfaceCard")
        mc_layout = QVBoxLayout(method_card)
        mc_layout.setContentsMargins(14, 12, 14, 12)
        mc_layout.setSpacing(8)

        mc_header = QHBoxLayout()
        mc_header.setSpacing(8)
        mc_title = QLabel("Wipe Method")
        mc_title.setObjectName("SectionLabel")
        self._method_badge = QLabel("")
        self._method_desc = QLabel(self._method.subtitle)
        self._method_desc.setObjectName("HelperText")
        self._method_desc.setWordWrap(True)
        mc_header.addWidget(mc_title)
        mc_header.addWidget(self._method_badge)
        mc_header.addWidget(self._method_desc, stretch=1)
        mc_layout.addLayout(mc_header)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._method_group = QButtonGroup(self)
        self._method_group.setExclusive(True)
        self._method_buttons: dict[WipeMethod, QPushButton] = {}

        for m in WipeMethod:
            btn = QPushButton(m.button_label)
            btn.setCheckable(True)
            btn.setProperty("segmented", True)
            btn.setToolTip(m.subtitle)
            if m is WipeMethod.ZERO_FILL:
                btn.setChecked(True)
            btn.clicked.connect(lambda _checked, method=m: self._select_method(method))
            self._method_group.addButton(btn)
            self._method_buttons[m] = btn
            btn_row.addWidget(btn, stretch=1)

        mc_layout.addLayout(btn_row)
        self._update_method_badge()
        root.addWidget(method_card)

        # Footer action bar
        footer = QHBoxLayout()
        self._selection_hint = QLabel("Select an eligible drive above to continue.")
        self._selection_hint.setObjectName("HelperText")
        footer.addWidget(self._selection_hint, stretch=1)

        self.format_only_btn = QPushButton("Format Only...")
        self.format_only_btn.setProperty("variant", "ghost")
        self.format_only_btn.setToolTip("Skip full sector wipe and jump straight to partitioning & formatting")
        self.format_only_btn.setEnabled(False)
        self.format_only_btn.clicked.connect(self._emit_format_only)
        footer.addWidget(self.format_only_btn)

        self.proceed_btn = QPushButton("Continue to Confirmation →")
        self.proceed_btn.setProperty("variant", "primary")
        self.proceed_btn.setEnabled(False)
        self.proceed_btn.clicked.connect(self._emit_proceed)
        footer.addWidget(self.proceed_btn)
        root.addLayout(footer)

    @property
    def selected_drive(self) -> DriveInfo | None:
        return self._selected_drive

    @property
    def selected_method(self) -> WipeMethod:
        return self._method

    def refresh_drives(self) -> None:
        self._error_banner.setVisible(False)
        try:
            drives = discover_drives(dry_run=self._dry_run)
        except Exception as exc:  # noqa: BLE001
            self._error_label.setText(f"Could not enumerate drives: {exc}")
            self._error_banner.setVisible(True)
            drives = []

        self.set_drives(drives)

    def set_drives(self, drives: list[DriveInfo]) -> None:
        """Populate drive cards (also callable directly in headless unit tests)."""
        self._drives = drives
        prev_path = self._selected_drive.path if self._selected_drive else None
        self._selected_drive = None
        self._cards.clear()

        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        if not drives:
            empty = QFrame()
            empty.setObjectName("SurfaceCard")
            el = QVBoxLayout(empty)
            el.setContentsMargins(24, 36, 24, 36)
            el.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl = QLabel("No storage drives detected")
            lbl.setStyleSheet("font-size: 15px; font-weight: 600; background: transparent;")
            sub = QLabel("Connect a removable drive or SD card and click Refresh (F5).")
            sub.setObjectName("HelperText")
            el.addWidget(lbl, alignment=Qt.AlignmentFlag.AlignCenter)
            el.addWidget(sub, alignment=Qt.AlignmentFlag.AlignCenter)
            self._list_layout.addWidget(empty)
            self._list_layout.addStretch()
            self._sync_controls()
            return

        restored: DriveInfo | None = None
        for drv in drives:
            card = DriveCard(drv)
            card.selected.connect(self._on_card_selected)
            card.media_changed.connect(self._on_media_changed)
            card.browse_requested.connect(self._on_browse_requested)
            self._list_layout.addWidget(card)
            self._cards.append(card)
            if prev_path and drv.path == prev_path and drv.is_selectable:
                restored = drv

        self._list_layout.addStretch()

        if restored is not None:
            self._on_card_selected(restored)
        else:
            self._sync_controls()

    def _on_card_selected(self, drive: DriveInfo) -> None:
        if not drive.is_selectable:
            return
        self._selected_drive = drive
        for card in self._cards:
            card.set_selected(card.drive.path == drive.path)
        self._sync_controls()

    def _on_media_changed(self, drive_path: str, media_type: MediaType) -> None:
        self._media_overrides[drive_path] = media_type

    def _on_browse_requested(self, mountpoint: str) -> None:
        try:
            msg = open_in_file_manager(mountpoint, dry_run=self._dry_run)
        except Exception as exc:  # noqa: BLE001
            self._error_label.setText(f"Could not open {mountpoint}: {exc}")
            self._error_banner.setVisible(True)
            return
        if self._dry_run:
            QMessageBox.information(self, "Open Folder (Dry Run)", msg)

    def _select_method(self, method: WipeMethod) -> None:
        self._method = method
        self._method_desc.setText(method.subtitle)
        self._update_method_badge()

    def _update_method_badge(self) -> None:
        badge_text, badge_kind = self._method.security_badge
        self._method_badge.setText(badge_text)
        self._method_badge.setProperty("badge", badge_kind)
        self._method_badge.style().unpolish(self._method_badge)
        self._method_badge.style().polish(self._method_badge)

    def _sync_controls(self) -> None:
        drv = self._selected_drive
        discard_btn = self._method_buttons[WipeMethod.FLASH_DISCARD]

        if drv is None:
            self.proceed_btn.setEnabled(False)
            self.format_only_btn.setEnabled(False)
            self._selection_hint.setText("Select an eligible drive above to continue.")
            discard_btn.setEnabled(False)
            discard_btn.setToolTip("Select a drive to check TRIM / Flash Discard support.")
            return

        self.proceed_btn.setEnabled(True)
        self.format_only_btn.setEnabled(True)
        self._selection_hint.setText(f"Target selected: {drv.display_name} ({drv.path})")

        if drv.supports_discard:
            discard_btn.setEnabled(True)
            discard_btn.setToolTip(WipeMethod.FLASH_DISCARD.subtitle)
        else:
            discard_btn.setEnabled(False)
            discard_btn.setToolTip("Not supported by this drive or USB bridge.")
            if self._method is WipeMethod.FLASH_DISCARD:
                self._method = WipeMethod.ZERO_FILL
                self._method_buttons[WipeMethod.ZERO_FILL].setChecked(True)
                self._method_desc.setText(self._method.subtitle)
                self._update_method_badge()

    def _emit_proceed(self) -> None:
        if self._selected_drive is None:
            return
        media = self._media_overrides.get(self._selected_drive.path, self._selected_drive.detected_media)
        self.proceed_requested.emit(self._selected_drive, media, self._method)

    def _emit_format_only(self) -> None:
        if self._selected_drive is None:
            return
        media = self._media_overrides.get(self._selected_drive.path, self._selected_drive.detected_media)
        self.format_only_requested.emit(self._selected_drive, media)
