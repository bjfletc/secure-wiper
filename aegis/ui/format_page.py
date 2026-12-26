"""Step 4: Partitioning & formatting with OS-compatibility labels and skip option."""

from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ..discovery import open_in_file_manager
from ..format_engine import (
    FormatWorker,
    probe_filesystems,
    recommend_defaults,
    unmount_partition,
    validate_volume_label,
)
from ..models import (
    DriveInfo,
    FilesystemSpec,
    FormatOptions,
    MediaType,
    PartitionScheme,
)
from ..telemetry import format_bytes
from .media_widget import _tint_pixmap, load_media_pixmap


class FormatPage(QWidget):
    """Step 4 screen: configure partition table, OS-labeled filesystem, label, or skip."""

    wipe_another_requested = Signal()
    close_requested = Signal()
    format_active_changed = Signal(bool)

    def __init__(self, dry_run: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dry_run = dry_run
        self._drive: DriveInfo | None = None
        self._media_type = MediaType.SD_CARD
        self._scheme = PartitionScheme.GPT
        self._selected_fs = "exfat"
        self._fs_specs: list[FilesystemSpec] = []
        self._fs_radios: dict[str, QRadioButton] = {}
        self._thread: QThread | None = None
        self._worker: FormatWorker | None = None
        self._is_running = False
        self._formatted_part: str = ""
        self._formatted_mountpoint: str = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 20)
        root.setSpacing(14)

        title = QLabel("Partition & Format Drive")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Prepare the sanitized drive for reuse, or skip formatting to leave it completely blank."
        )
        subtitle.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # Target banner
        target_card = QFrame()
        target_card.setObjectName("SurfaceCard")
        tc = QHBoxLayout(target_card)
        tc.setContentsMargins(14, 10, 14, 10)
        tc.setSpacing(12)
        self._icon_lbl = QLabel()
        self._icon_lbl.setFixedSize(40, 40)
        self._icon_lbl.setStyleSheet("background: transparent;")
        tc.addWidget(self._icon_lbl)
        self._target_lbl = QLabel("")
        self._target_lbl.setStyleSheet("font-weight: 600; background: transparent;")
        tc.addWidget(self._target_lbl, stretch=1)
        root.addWidget(target_card)

        # Partition Table Selector
        scheme_card = QFrame()
        scheme_card.setObjectName("SurfaceCard")
        sc = QVBoxLayout(scheme_card)
        sc.setContentsMargins(14, 12, 14, 12)
        sc.setSpacing(8)
        sc_lbl = QLabel("Partition Table")
        sc_lbl.setObjectName("SectionLabel")
        sc.addWidget(sc_lbl)

        s_row = QHBoxLayout()
        s_row.setSpacing(8)
        self._scheme_group = QButtonGroup(self)
        self._scheme_group.setExclusive(True)
        self._scheme_btns: dict[PartitionScheme, QPushButton] = {}
        for sch in (PartitionScheme.GPT, PartitionScheme.MBR):
            btn = QPushButton(sch.display_name)
            btn.setCheckable(True)
            btn.setProperty("segmented", True)
            btn.clicked.connect(lambda _c, s=sch: self._set_scheme(s))
            self._scheme_group.addButton(btn)
            self._scheme_btns[sch] = btn
            s_row.addWidget(btn, stretch=1)
        sc.addLayout(s_row)
        root.addWidget(scheme_card)

        # Filesystem Selector with OS-Compatibility Labels
        fs_card = QFrame()
        fs_card.setObjectName("SurfaceCard")
        self._fs_layout = QVBoxLayout(fs_card)
        self._fs_layout.setContentsMargins(14, 12, 14, 12)
        self._fs_layout.setSpacing(8)
        fs_lbl = QLabel("Filesystem & OS Compatibility")
        fs_lbl.setObjectName("SectionLabel")
        self._fs_layout.addWidget(fs_lbl)

        self._fs_group = QButtonGroup(self)
        self._fs_group.setExclusive(True)
        self._fs_rows_container = QVBoxLayout()
        self._fs_rows_container.setSpacing(6)
        self._fs_layout.addLayout(self._fs_rows_container)
        root.addWidget(fs_card)

        # Volume Label Input
        lbl_card = QFrame()
        lbl_card.setObjectName("SurfaceCard")
        lc = QVBoxLayout(lbl_card)
        lc.setContentsMargins(14, 10, 14, 10)
        lc.setSpacing(6)
        l_head = QHBoxLayout()
        l_title = QLabel("Volume Label (Optional)")
        l_title.setObjectName("SectionLabel")
        self._label_hint = QLabel("")
        self._label_hint.setObjectName("HelperText")
        l_head.addWidget(l_title)
        l_head.addStretch()
        l_head.addWidget(self._label_hint)
        lc.addLayout(l_head)

        self.label_input = QLineEdit()
        self.label_input.setPlaceholderText("e.g., SD_MEDIA or BACKUP_DRIVE")
        self.label_input.textChanged.connect(self._validate_form)
        lc.addWidget(self.label_input)

        self._label_error = QLabel("")
        self._label_error.setObjectName("ErrorText")
        self._label_error.setVisible(False)
        lc.addWidget(self._label_error)
        root.addWidget(lbl_card)

        # Status / Completion Banner
        self._status_banner = QFrame()
        self._status_banner.setObjectName("SurfaceCard")
        sb_l = QHBoxLayout(self._status_banner)
        sb_l.setContentsMargins(14, 10, 14, 10)
        self._status_lbl = QLabel("")
        self._status_lbl.setWordWrap(True)
        self._status_lbl.setStyleSheet("background: transparent; font-weight: 600;")
        sb_l.addWidget(self._status_lbl)
        self._status_banner.setVisible(False)
        root.addWidget(self._status_banner)

        root.addStretch()

        # Footer Actions
        footer = QHBoxLayout()
        self.skip_btn = QPushButton("Skip Formatting (Done)")
        self.skip_btn.setProperty("variant", "ghost")
        self.skip_btn.clicked.connect(self._on_skip_formatting)
        footer.addWidget(self.skip_btn)

        self.wipe_another_btn = QPushButton("Wipe Another Drive")
        self.wipe_another_btn.setVisible(False)
        self.wipe_another_btn.clicked.connect(self.wipe_another_requested.emit)
        footer.addWidget(self.wipe_another_btn)

        self.open_files_btn = QPushButton("📂 Open in Files")
        self.open_files_btn.setProperty("variant", "ghost")
        self.open_files_btn.setVisible(False)
        self.open_files_btn.clicked.connect(self._on_open_formatted)
        footer.addWidget(self.open_files_btn)

        self.unmount_btn = QPushButton("⏏ Safely Unmount")
        self.unmount_btn.setProperty("variant", "ghost")
        self.unmount_btn.setVisible(False)
        self.unmount_btn.clicked.connect(self._on_unmount_formatted)
        footer.addWidget(self.unmount_btn)

        footer.addStretch()

        self.close_btn = QPushButton("Close")
        self.close_btn.setProperty("variant", "primary")
        self.close_btn.setVisible(False)
        self.close_btn.clicked.connect(self.close_requested.emit)
        footer.addWidget(self.close_btn)

        self.format_btn = QPushButton("Partition && Format")
        self.format_btn.setProperty("variant", "primary")
        self.format_btn.clicked.connect(self._start_format)
        footer.addWidget(self.format_btn)
        root.addLayout(footer)

        self.populate_filesystems(probe_filesystems())

    @property
    def is_running(self) -> bool:
        return self._is_running

    def populate_filesystems(self, specs: list[FilesystemSpec]) -> None:
        """Render filesystem rows with OS compatibility badges and tool availability."""
        self._fs_specs = specs
        self._fs_radios.clear()

        while self._fs_rows_container.count():
            item = self._fs_rows_container.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        for spec in specs:
            row_frame = QFrame()
            row_frame.setStyleSheet("background: transparent;")
            rl = QHBoxLayout(row_frame)
            rl.setContentsMargins(2, 2, 2, 2)
            rl.setSpacing(10)

            radio = QRadioButton(spec.display_name)
            radio.setFixedWidth(124)
            radio.setStyleSheet("font-weight: 600; background: transparent;")
            radio.setEnabled(spec.available)
            radio.toggled.connect(lambda checked, fs=spec.fs_type: self._on_fs_selected(fs) if checked else None)
            self._fs_group.addButton(radio)
            self._fs_radios[spec.fs_type] = radio
            rl.addWidget(radio)

            os_badge = QLabel(spec.os_badge)
            os_badge.setFixedWidth(116)
            os_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            os_badge.setProperty("badge", "info" if spec.available else "neutral")
            rl.addWidget(os_badge)

            detail = QLabel(spec.os_detail)
            detail.setObjectName("HelperText")
            rl.addWidget(detail, stretch=1)

            if not spec.available:
                missing_badge = QLabel(f"Install {spec.package_hint}")
                missing_badge.setProperty("badge", "warning")
                missing_badge.setToolTip(f"Run: sudo pacman -S {spec.package_hint}")
                rl.addWidget(missing_badge)

            self._fs_rows_container.addWidget(row_frame)

    def configure(self, drive: DriveInfo, media_type: MediaType) -> None:
        self._drive = drive
        self._media_type = media_type
        self.populate_filesystems(probe_filesystems())

        base = load_media_pixmap(media_type, size=36)
        self._icon_lbl.setPixmap(_tint_pixmap(base, QColor("#22C55E")))
        self._target_lbl.setText(
            f"Sanitized Target: {drive.display_name} ({drive.path}) · {format_bytes(drive.size_bytes)} · {media_type.label}"
        )

        scheme, fs = recommend_defaults(drive, media_type, filesystems=self._fs_specs)
        self._set_scheme(scheme)
        if fs in self._fs_radios and self._fs_radios[fs].isEnabled():
            self._fs_radios[fs].setChecked(True)
            self._selected_fs = fs
        else:
            for spec in self._fs_specs:
                if spec.available and spec.fs_type in self._fs_radios:
                    self._fs_radios[spec.fs_type].setChecked(True)
                    self._selected_fs = spec.fs_type
                    break

        self._formatted_part = ""
        self._formatted_mountpoint = ""
        self.label_input.clear()
        self._status_banner.setVisible(False)
        self.skip_btn.setVisible(True)
        self.skip_btn.setEnabled(True)
        self.format_btn.setVisible(True)
        self.wipe_another_btn.setVisible(False)
        self.open_files_btn.setVisible(False)
        self.unmount_btn.setVisible(False)
        self.close_btn.setVisible(False)
        self._set_inputs_enabled(True)
        self._validate_form()

    def _set_scheme(self, scheme: PartitionScheme) -> None:
        self._scheme = scheme
        for s, btn in self._scheme_btns.items():
            btn.setChecked(s is scheme)

    def _on_fs_selected(self, fs_type: str) -> None:
        self._selected_fs = fs_type
        self._validate_form()

    def _validate_form(self) -> None:
        spec = next((s for s in self._fs_specs if s.fs_type == self._selected_fs), None)
        if spec:
            self._label_hint.setText(f"Max {spec.max_label_len} chars for {spec.display_name}")

        label = self.label_input.text().strip()
        err = validate_volume_label(label, self._selected_fs)
        if err:
            self._label_error.setText(err)
            self._label_error.setVisible(True)
            self.format_btn.setEnabled(False)
        else:
            self._label_error.setVisible(False)
            fs_ok = bool(spec and spec.available)
            self.format_btn.setEnabled(fs_ok and not self._is_running)

    def _set_inputs_enabled(self, enabled: bool) -> None:
        for btn in self._scheme_btns.values():
            btn.setEnabled(enabled)
        for spec in self._fs_specs:
            radio = self._fs_radios.get(spec.fs_type)
            if radio is not None:
                radio.setEnabled(enabled and spec.available)
        self.label_input.setEnabled(enabled)

    def _show_banner(self, text: str, object_name: str, text_color: str) -> None:
        self._status_banner.setObjectName(object_name)
        self._status_banner.style().unpolish(self._status_banner)
        self._status_banner.style().polish(self._status_banner)
        self._status_lbl.setText(text)
        self._status_lbl.setStyleSheet(f"background: transparent; font-weight: 600; color: {text_color};")
        self._status_banner.setVisible(True)

    def _on_skip_formatting(self) -> None:
        if self._drive is None:
            return
        self._set_inputs_enabled(False)
        self._show_banner(
            f"✓ {self._drive.path} wiped clean and left unallocated. Safe to remove.",
            "SuccessBanner",
            "#86EFAC",
        )
        self.skip_btn.setVisible(False)
        self.format_btn.setVisible(False)
        self.wipe_another_btn.setVisible(True)
        self.close_btn.setVisible(True)

    def _start_format(self) -> None:
        if self._drive is None or self._is_running:
            return
        options = FormatOptions(
            scheme=self._scheme,
            filesystem=self._selected_fs,
            volume_label=self.label_input.text().strip(),
        )
        self._is_running = True
        self.format_active_changed.emit(True)
        self._set_inputs_enabled(False)
        self.format_btn.setEnabled(False)
        self.skip_btn.setEnabled(False)
        self._show_banner("Partitioning and formatting drive...", "SurfaceCard", "#94A3B8")

        self._thread = QThread(self)
        self._worker = FormatWorker(drive=self._drive, options=options, dry_run=self._dry_run)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.status_changed.connect(
            self._on_status_changed,
            Qt.ConnectionType.QueuedConnection,
        )
        self._worker.finished_ok.connect(
            self._on_finished_ok,
            Qt.ConnectionType.QueuedConnection,
        )
        self._worker.failed.connect(
            self._on_failed,
            Qt.ConnectionType.QueuedConnection,
        )
        self._worker.finished_ok.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._cleanup_thread)
        self._thread.start()

    @Slot(str)
    def _on_status_changed(self, msg: str) -> None:
        self._show_banner(msg, "SurfaceCard", "#CBD5E1")

    @Slot(str, str)
    def _on_finished_ok(self, part_path: str, mountpoint: str) -> None:
        self._is_running = False
        self._formatted_part = part_path
        self._formatted_mountpoint = mountpoint
        self.format_active_changed.emit(False)
        spec = next((s for s in self._fs_specs if s.fs_type == self._selected_fs), None)
        fs_name = spec.display_name if spec else self._selected_fs
        if mountpoint:
            msg = f"✓ Formatted {part_path} as {fs_name} ({self._scheme.name}) — Mounted at {mountpoint}."
        else:
            msg = f"✓ Successfully formatted {part_path} as {fs_name} ({self._scheme.name}). Safe to remove."
        self._show_banner(msg, "SuccessBanner", "#86EFAC")
        self.skip_btn.setVisible(False)
        self.format_btn.setVisible(False)
        self.wipe_another_btn.setVisible(True)
        self.open_files_btn.setVisible(bool(mountpoint))
        self.open_files_btn.setEnabled(bool(mountpoint))
        self.unmount_btn.setVisible(bool(mountpoint))
        self.unmount_btn.setEnabled(bool(mountpoint))
        self.close_btn.setVisible(True)

    def _on_open_formatted(self) -> None:
        if not self._formatted_mountpoint:
            return
        try:
            msg = open_in_file_manager(self._formatted_mountpoint, dry_run=self._dry_run)
        except Exception as exc:  # noqa: BLE001
            self._show_banner(f"✕ Could not open folder: {exc}", "DangerBanner", "#FCA5A5")
            return
        if self._dry_run:
            QMessageBox.information(self, "Open in Files (Dry Run)", msg)

    def _on_unmount_formatted(self) -> None:
        if not self._formatted_part:
            return
        try:
            unmount_partition(self._formatted_part, dry_run=self._dry_run)
        except Exception as exc:  # noqa: BLE001
            self._show_banner(f"✕ Could not unmount {self._formatted_part}: {exc}", "DangerBanner", "#FCA5A5")
            return
        self._formatted_mountpoint = ""
        self.open_files_btn.setEnabled(False)
        self.unmount_btn.setEnabled(False)
        self._show_banner(
            f"✓ Safely unmounted {self._formatted_part}. You can now physically remove the drive.",
            "SuccessBanner",
            "#86EFAC",
        )

    @Slot(str)
    def _on_failed(self, err: str) -> None:
        self._is_running = False
        self.format_active_changed.emit(False)
        self._set_inputs_enabled(True)
        self.skip_btn.setEnabled(True)
        self._validate_form()
        self._show_banner(f"✕ Format failed: {err}", "DangerBanner", "#FCA5A5")

    def _cleanup_thread(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        if self._thread is not None:
            self._thread.deleteLater()
            self._thread = None
