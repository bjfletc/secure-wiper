"""Top-level AegisMainWindow coordinating the 4-stage stepper, pages, and close guard."""

from __future__ import annotations

from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..models import DriveInfo, MediaType, WipeMethod
from .confirm_page import ConfirmPage
from .format_page import FormatPage
from .select_page import SelectPage
from .stepper import StepperWidget
from .theme import build_stylesheet
from .wipe_page import WipePage


class AegisMainWindow(QMainWindow):
    """Main application window for Aegis Drive Wiper v2."""

    def __init__(self, dry_run: bool = False) -> None:
        super().__init__()
        self.dry_run = dry_run
        self._selected_drive: DriveInfo | None = None
        self._selected_media: MediaType = MediaType.SD_CARD
        self._selected_method: WipeMethod = WipeMethod.ZERO_FILL
        self._format_only = False

        self.setWindowTitle("Aegis Drive Wiper — DRY RUN" if dry_run else "Aegis Drive Wiper")
        self.resize(940, 700)
        self.setMinimumSize(780, 580)
        self.setStyleSheet(build_stylesheet())

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Persistent Header Bar
        header = QFrame()
        header.setObjectName("HeaderBar")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 14, 20, 14)
        hl.setSpacing(12)

        app_title = QLabel("Aegis Drive Wiper")
        app_title.setObjectName("AppTitle")
        hl.addWidget(app_title)

        if dry_run:
            pill = QLabel("DRY RUN — NO WRITES")
            pill.setObjectName("DryRunPill")
            hl.addWidget(pill)

        hl.addStretch()

        self.stepper = StepperWidget()
        hl.addWidget(self.stepper)
        root.addWidget(header)

        # Stacked Wizard Pages
        self.stack = QStackedWidget()
        self.select_page = SelectPage(dry_run=dry_run)
        self.confirm_page = ConfirmPage()
        self.wipe_page = WipePage(dry_run=dry_run)
        self.format_page = FormatPage(dry_run=dry_run)

        for page in (self.select_page, self.confirm_page, self.wipe_page, self.format_page):
            self.stack.addWidget(page)
        root.addWidget(self.stack, stretch=1)

        # Wire navigation signals
        self.select_page.proceed_requested.connect(self._go_to_confirm)
        self.select_page.format_only_requested.connect(self._go_to_confirm_format_only)
        self.confirm_page.back_requested.connect(self._go_to_select)
        self.confirm_page.confirmed.connect(self._on_confirmed)
        self.wipe_page.continue_to_format.connect(self._go_to_format)
        self.wipe_page.done_unallocated.connect(self._go_to_select)
        self.format_page.wipe_another_requested.connect(self._go_to_select)
        self.format_page.close_requested.connect(self.close)

        self._go_to_select()

    def _go_to_select(self) -> None:
        self.stepper.set_step(0)
        self.stack.setCurrentWidget(self.select_page)
        self.select_page.refresh_drives()

    def _go_to_confirm(self, drive: DriveInfo, media: MediaType, method: WipeMethod) -> None:
        self._selected_drive = drive
        self._selected_media = media
        self._selected_method = method
        self._format_only = False
        self.confirm_page.configure(drive, media, method, format_only=False)
        self.stepper.set_step(1)
        self.stack.setCurrentWidget(self.confirm_page)

    def _go_to_confirm_format_only(self, drive: DriveInfo, media: MediaType) -> None:
        self._selected_drive = drive
        self._selected_media = media
        self._format_only = True
        self.confirm_page.configure(drive, media, self._selected_method, format_only=True)
        self.stepper.set_step(1)
        self.stack.setCurrentWidget(self.confirm_page)

    def _on_confirmed(self) -> None:
        if self._format_only:
            self._go_to_format()
        else:
            self._go_to_wipe()

    def _go_to_wipe(self) -> None:
        if self._selected_drive is None:
            return
        self.stepper.set_step(2)
        self.stack.setCurrentWidget(self.wipe_page)
        self.wipe_page.start_wipe(self._selected_drive, self._selected_media, self._selected_method)

    def _go_to_format(self) -> None:
        if self._selected_drive is None:
            return
        self.format_page.configure(self._selected_drive, self._selected_media)
        self.stepper.set_step(3)
        self.stack.setCurrentWidget(self.format_page)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.wipe_page.is_running:
            reply = QMessageBox.warning(
                self,
                "Wipe In Progress",
                "A drive wipe is currently running. Closing now will abort the wipe and leave the drive partially overwritten.\n\nAbort wipe and exit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.wipe_page.request_abort_now()
        elif self.format_page.is_running:
            QMessageBox.information(
                self,
                "Formatting In Progress",
                "Please wait a few seconds for drive formatting to finish before closing.",
            )
            event.ignore()
            return

        event.accept()
