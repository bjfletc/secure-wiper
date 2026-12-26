"""Step 3: Live wipe progress with media artwork, 4-metric telemetry, and safe cancel."""

from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..models import DriveInfo, MediaType, WipeMethod, WipeTelemetry
from ..telemetry import format_bytes, format_duration, format_speed
from ..wipe_engine import WipeWorker
from .media_widget import MediaProgressWidget, interpolate_progress_color


class _MetricTile(QFrame):
    """Single monospace telemetry card inside the 4-column progress strip."""

    def __init__(self, label: str, initial: str = "—", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TelemetryCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(3)

        lbl = QLabel(label)
        lbl.setObjectName("SectionLabel")
        self.value = QLabel(initial)
        self.value.setObjectName("MonoValue")
        self.value.setStyleSheet("font-size: 14px; font-weight: 700; background: transparent;")
        layout.addWidget(lbl)
        layout.addWidget(self.value)

    def set_value(self, text: str) -> None:
        self.value.setText(text)


class WipePage(QWidget):
    """Step 3 screen: executes WipeWorker in a QThread and renders live physical telemetry."""

    continue_to_format = Signal()
    done_unallocated = Signal()
    wipe_active_changed = Signal(bool)

    def __init__(self, dry_run: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dry_run = dry_run
        self._thread: QThread | None = None
        self._worker: WipeWorker | None = None
        self._is_running = False
        self._drive: DriveInfo | None = None
        self._media_type = MediaType.SD_CARD
        self._method = WipeMethod.ZERO_FILL

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 20)
        root.setSpacing(14)

        # Header + I/O liveness pill
        top_row = QHBoxLayout()
        head_col = QVBoxLayout()
        head_col.setSpacing(2)
        self.phase_title = QLabel("Preparing Wipe...")
        self.phase_title.setObjectName("PageTitle")
        self.drive_subtitle = QLabel("")
        self.drive_subtitle.setObjectName("PageSubtitle")
        head_col.addWidget(self.phase_title)
        head_col.addWidget(self.drive_subtitle)
        top_row.addLayout(head_col, stretch=1)

        self.io_badge = QLabel("● Active I/O")
        self.io_badge.setProperty("badge", "info")
        top_row.addWidget(self.io_badge, alignment=Qt.AlignmentFlag.AlignTop)
        root.addLayout(top_row)

        # Error / Cancelled Banner
        self._alert_banner = QFrame()
        self._alert_banner.setObjectName("DangerBanner")
        ab_layout = QHBoxLayout(self._alert_banner)
        ab_layout.setContentsMargins(14, 10, 14, 10)
        self._alert_label = QLabel("")
        self._alert_label.setObjectName("ErrorText")
        self._alert_label.setWordWrap(True)
        ab_layout.addWidget(self._alert_label)
        self._alert_banner.setVisible(False)
        root.addWidget(self._alert_banner)

        # Centerpiece: Media artwork + tabular percentage
        center = QVBoxLayout()
        center.setSpacing(8)
        center.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.media_widget = MediaProgressWidget(size=220)
        center.addWidget(self.media_widget, alignment=Qt.AlignmentFlag.AlignCenter)

        self.percent_label = QLabel("0.0%")
        self.percent_label.setObjectName("MonoValue")
        self.percent_label.setStyleSheet("font-size: 32px; font-weight: 700; color: #EF4444; background: transparent;")
        center.addWidget(self.percent_label, alignment=Qt.AlignmentFlag.AlignCenter)
        root.addLayout(center)

        # Linear Progress Bar (WCAG non-color redundancy)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        root.addWidget(self.progress_bar)

        # 4-Column Telemetry Strip
        grid = QGridLayout()
        grid.setSpacing(10)
        self.speed_tile = _MetricTile("Write Speed", "—")
        self.written_tile = _MetricTile("Written", "0 B / 0 B")
        self.elapsed_tile = _MetricTile("Elapsed", "00:00")
        self.eta_tile = _MetricTile("Remaining ETA", "Calculating...")
        grid.addWidget(self.speed_tile, 0, 0)
        grid.addWidget(self.written_tile, 0, 1)
        grid.addWidget(self.elapsed_tile, 0, 2)
        grid.addWidget(self.eta_tile, 0, 3)
        root.addLayout(grid)

        root.addStretch()

        # Footer buttons
        footer = QHBoxLayout()
        self.cancel_btn = QPushButton("Cancel Wipe")
        self.cancel_btn.setProperty("variant", "danger")
        self.cancel_btn.clicked.connect(self._confirm_cancel)
        footer.addWidget(self.cancel_btn)

        self.retry_btn = QPushButton("Retry Wipe")
        self.retry_btn.setVisible(False)
        self.retry_btn.clicked.connect(self._retry_wipe)
        footer.addWidget(self.retry_btn)

        footer.addStretch()

        self.done_btn = QPushButton("Done (Leave Unallocated)")
        self.done_btn.setProperty("variant", "ghost")
        self.done_btn.setVisible(False)
        self.done_btn.clicked.connect(self.done_unallocated.emit)
        footer.addWidget(self.done_btn)

        self.continue_btn = QPushButton("Continue to Format →")
        self.continue_btn.setProperty("variant", "primary")
        self.continue_btn.setEnabled(False)
        self.continue_btn.clicked.connect(self.continue_to_format.emit)
        footer.addWidget(self.continue_btn)
        root.addLayout(footer)

    @property
    def is_running(self) -> bool:
        return self._is_running

    def start_wipe(self, drive: DriveInfo, media_type: MediaType, method: WipeMethod) -> None:
        self._drive = drive
        self._media_type = media_type
        self._method = method
        self._reset_ui(drive, media_type, method)

        self._is_running = True
        self.wipe_active_changed.emit(True)

        self._thread = QThread(self)
        self._worker = WipeWorker(drive=drive, method=method, dry_run=self._dry_run)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.telemetry_updated.connect(
            self.apply_telemetry,
            Qt.ConnectionType.QueuedConnection,
        )
        self._worker.phase_changed.connect(
            self._on_phase_changed,
            Qt.ConnectionType.QueuedConnection,
        )
        self._worker.finished_ok.connect(
            self._on_finished_ok,
            Qt.ConnectionType.QueuedConnection,
        )
        self._worker.cancelled.connect(
            self._on_cancelled,
            Qt.ConnectionType.QueuedConnection,
        )
        self._worker.failed.connect(
            self._on_failed,
            Qt.ConnectionType.QueuedConnection,
        )

        for sig in (self._worker.finished_ok, self._worker.cancelled, self._worker.failed):
            sig.connect(self._thread.quit)
        self._thread.finished.connect(self._cleanup_thread)
        self._thread.start()

    def _reset_ui(self, drive: DriveInfo, media_type: MediaType, method: WipeMethod) -> None:
        self._alert_banner.setVisible(False)
        self.media_widget.set_media_type(media_type)
        self.media_widget.set_progress(0.0, indeterminate=(method is WipeMethod.FLASH_DISCARD))
        self.phase_title.setText(f"Starting {method.title}...")
        self.drive_subtitle.setText(f"{drive.display_name} ({drive.path}) · {media_type.label}")
        self.percent_label.setText("TRIM..." if method is WipeMethod.FLASH_DISCARD else "0.0%")
        self.percent_label.setStyleSheet("font-size: 32px; font-weight: 700; color: #EF4444; background: transparent;")
        self.progress_bar.setRange(0, 0 if method is WipeMethod.FLASH_DISCARD else 1000)
        self.progress_bar.setValue(0)
        self.speed_tile.set_value("—")
        self.written_tile.set_value(f"0 B / {format_bytes(drive.size_bytes)}")
        self.elapsed_tile.set_value("00:00")
        self.eta_tile.set_value("Calculating...")
        self._set_io_badge("● Active I/O", "info")
        self.cancel_btn.setVisible(True)
        self.cancel_btn.setEnabled(True)
        self.retry_btn.setVisible(False)
        self.done_btn.setVisible(False)
        self.continue_btn.setEnabled(False)

    def _set_io_badge(self, text: str, kind: str) -> None:
        self.io_badge.setText(text)
        self.io_badge.setProperty("badge", kind)
        self.io_badge.style().unpolish(self.io_badge)
        self.io_badge.style().polish(self.io_badge)

    @Slot(str)
    def _on_phase_changed(self, phase: str) -> None:
        self.phase_title.setText(phase)

    @Slot(object)
    def apply_telemetry(self, telem: WipeTelemetry) -> None:
        self.phase_title.setText(telem.phase)
        self.media_widget.set_progress(telem.percent, indeterminate=telem.indeterminate)

        if telem.indeterminate:
            self.progress_bar.setRange(0, 0)
            self.percent_label.setText("TRIM...")
            self.percent_label.setStyleSheet(
                "font-size: 32px; font-weight: 700; color: #38BDF8; background: transparent;"
            )
            self.speed_tile.set_value("Hardware TRIM")
            self.written_tile.set_value(format_bytes(telem.total_bytes))
            self.eta_tile.set_value("Seconds")
        else:
            if self.progress_bar.maximum() == 0:
                self.progress_bar.setRange(0, 1000)
            self.progress_bar.setValue(int(round(telem.percent * 10)))
            color = interpolate_progress_color(telem.percent).name()
            self.progress_bar.setStyleSheet(
                f"QProgressBar::chunk {{ background-color: {color}; border-radius: 4px; }}"
            )
            self.percent_label.setText(f"{telem.percent:.1f}%")
            self.percent_label.setStyleSheet(
                f"font-size: 32px; font-weight: 700; color: {color}; background: transparent;"
            )
            self.speed_tile.set_value(format_speed(telem.speed_bps))
            self.written_tile.set_value(
                f"{format_bytes(telem.bytes_written)} / {format_bytes(telem.total_bytes)}"
            )
            self.eta_tile.set_value(format_duration(telem.eta_s))

        self.elapsed_tile.set_value(format_duration(telem.elapsed_s))

        if telem.percent >= 100.0:
            self._set_io_badge("✓ Verified Complete", "ready")
        elif telem.active_io:
            mode = "Direct I/O" if telem.using_direct_io else f"Syncing ({format_bytes(telem.dirty_bytes)} buffered)"
            self._set_io_badge(f"● {mode}", "info")
        else:
            self._set_io_badge("● Slow Device I/O", "warning")

    @Slot()
    def _on_finished_ok(self) -> None:
        self._is_running = False
        self.wipe_active_changed.emit(False)
        self.media_widget.set_progress(100.0, indeterminate=False)
        if self.progress_bar.maximum() == 0:
            self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(1000)
        self.progress_bar.setStyleSheet(
            "QProgressBar::chunk { background-color: #22C55E; border-radius: 4px; }"
        )
        self.percent_label.setText("100.0%")
        self.percent_label.setStyleSheet(
            "font-size: 32px; font-weight: 700; color: #22C55E; background: transparent;"
        )
        self.phase_title.setText("Wipe Complete")
        self._set_io_badge("✓ Verified Complete", "ready")
        self.cancel_btn.setVisible(False)
        self.done_btn.setVisible(True)
        self.continue_btn.setEnabled(True)

    @Slot()
    def _on_cancelled(self) -> None:
        self._is_running = False
        self.wipe_active_changed.emit(False)
        self.media_widget.set_progress(self.media_widget.percent, indeterminate=False, error_state=True)
        self.phase_title.setText("Wipe Cancelled")
        self._set_io_badge("✕ Cancelled", "warning")
        self._alert_label.setText(
            "Wipe was cancelled mid-operation. The drive is partially overwritten — re-wipe or reformat before using it."
        )
        self._alert_banner.setVisible(True)
        self.cancel_btn.setVisible(False)
        self.retry_btn.setVisible(True)
        self.done_btn.setText("Return to Drive Selection")
        self.done_btn.setVisible(True)
        self.continue_btn.setEnabled(False)

    @Slot(str)
    def _on_failed(self, error_message: str) -> None:
        self._is_running = False
        self.wipe_active_changed.emit(False)
        self.media_widget.set_progress(self.media_widget.percent, indeterminate=False, error_state=True)
        self.phase_title.setText("Wipe Failed")
        self._set_io_badge("✕ Error", "blocked")
        self._alert_label.setText(f"Wipe halted due to an error: {error_message}")
        self._alert_banner.setVisible(True)
        self.cancel_btn.setVisible(False)
        self.retry_btn.setVisible(True)
        self.done_btn.setText("Return to Drive Selection")
        self.done_btn.setVisible(True)
        self.continue_btn.setEnabled(False)

    def _confirm_cancel(self) -> None:
        if not self._is_running or self._worker is None:
            return
        reply = QMessageBox.question(
            self,
            "Cancel Wipe?",
            "Stopping now will leave the drive partially overwritten. Cancel the active wipe?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.cancel_btn.setEnabled(False)
            self.phase_title.setText("Cancelling wipe...")
            self._worker.cancel()

    def request_abort_now(self) -> None:
        """Abort running worker cleanly (used when closing window after confirmation)."""
        if self._worker is not None:
            self._worker.cancel()
        if self._thread is not None and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(4000)

    def _retry_wipe(self) -> None:
        if self._drive is not None:
            self.done_btn.setText("Done (Leave Unallocated)")
            self.start_wipe(self._drive, self._media_type, self._method)

    def _cleanup_thread(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        if self._thread is not None:
            self._thread.deleteLater()
            self._thread = None
