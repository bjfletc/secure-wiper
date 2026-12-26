"""Headless PySide6 UI tests verifying stepper, safety locks, confirmation, and format flow."""

from __future__ import annotations

import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QThread
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aegis.models import MediaType, WipeMethod, WipeTelemetry
from aegis.ui.confirm_page import CONFIRM_PHRASE
from aegis.ui.main_window import AegisMainWindow


class TestAegisUIFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.win = AegisMainWindow(dry_run=True)
        self.win.show()

    def tearDown(self) -> None:
        self.win.close()

    def test_blocked_drives_cannot_be_selected(self) -> None:
        select = self.win.select_page
        self.assertFalse(select.proceed_btn.isEnabled())

        # Click locked NVMe system drive card and open LUKS HDD card
        for card in select._cards:
            if card.drive.safety_status.is_blocked:
                QTest.mouseClick(card, Qt.MouseButton.LeftButton)
                self.assertIsNone(select.selected_drive)
                self.assertFalse(select.proceed_btn.isEnabled())

    def test_select_override_confirm_and_keyboard_navigation(self) -> None:
        select = self.win.select_page
        usb_card = next(c for c in select._cards if c.drive.path == "/dev/sdb")
        QTest.mouseClick(usb_card, Qt.MouseButton.LeftButton)
        self.assertTrue(select.proceed_btn.isEnabled())

        # Override detected USB Flash media to SD Card (simulating generic USB SD reader)
        sd_idx = list(MediaType).index(MediaType.SD_CARD)
        usb_card._media_combo.setCurrentIndex(sd_idx)
        self.assertEqual(usb_card.media_type, MediaType.SD_CARD)

        # Mounted card exposes Open Folder button; unmounted card does not
        self.assertIsNotNone(usb_card.browse_btn)
        sd_card = next(c for c in select._cards if c.drive.path == "/dev/mmcblk0")
        self.assertIsNone(sd_card.browse_btn)

        # Switching to Random Data updates security badge to Most Secure
        QTest.mouseClick(select._method_buttons[WipeMethod.RANDOM_FILL], Qt.MouseButton.LeftButton)
        self.assertIn("Most Secure", select._method_badge.text())
        QTest.mouseClick(select._method_buttons[WipeMethod.ZERO_FILL], Qt.MouseButton.LeftButton)

        # Proceed to Step 2
        QTest.mouseClick(select.proceed_btn, Qt.MouseButton.LeftButton)
        self.assertEqual(self.win.stepper.current_step, 1)
        self.assertEqual(self.win.stack.currentWidget(), self.win.confirm_page)
        self.assertEqual(self.win._selected_media, MediaType.SD_CARD)

        # Destroy button stays disabled on wrong phrase
        confirm = self.win.confirm_page
        self.assertFalse(confirm.destroy_btn.isEnabled())
        confirm.phrase_input.setText("yes i want to wipe this drive")
        self.assertFalse(confirm.destroy_btn.isEnabled())

        # Exact phrase unlocks Destroy button
        confirm.phrase_input.setText(CONFIRM_PHRASE)
        self.assertTrue(confirm.destroy_btn.isEnabled())

        # Esc returns to Step 1
        QTest.keyClick(confirm, Qt.Key.Key_Escape)
        self.assertEqual(self.win.stepper.current_step, 0)

    def test_wipe_page_telemetry_and_error_handling(self) -> None:
        drive = self.win.select_page._drives[0]
        wipe = self.win.wipe_page
        self.win.stack.setCurrentWidget(wipe)
        wipe._reset_ui(drive, MediaType.SD_CARD, WipeMethod.ZERO_FILL)
        self.assertFalse(wipe.continue_btn.isEnabled())

        wipe.apply_telemetry(
            WipeTelemetry(
                bytes_written=15_000_000_000,
                total_bytes=30_000_000_000,
                percent=50.0,
                speed_bps=280 * 1024,
                elapsed_s=120.0,
                eta_s=3600.0,
                phase="Writing zeros to /dev/mmcblk0...",
            )
        )
        self.assertEqual(wipe.percent_label.text(), "50.0%")
        self.assertEqual(wipe.progress_bar.value(), 500)
        self.assertIn("280.0 KiB/s", wipe.speed_tile.value.text())

        # Simulated failure must NOT enable Continue to Format
        wipe._on_failed("Input/output error")
        self.assertFalse(wipe.continue_btn.isEnabled())
        self.assertTrue(wipe._alert_banner.isVisible())

        # Verified completion enables Continue to Format
        wipe._on_finished_ok()
        self.assertTrue(wipe.continue_btn.isEnabled())
        self.assertEqual(wipe.percent_label.text(), "100.0%")

    def test_format_page_os_labels_validation_and_skip(self) -> None:
        drive = self.win.select_page._drives[0]
        fmt = self.win.format_page
        self.win.stack.setCurrentWidget(fmt)
        fmt.configure(drive, MediaType.SD_CARD)

        # Invalid overly long FAT32 label disables format button
        fmt._fs_radios["vfat"].setChecked(True)
        fmt.label_input.setText("WAY_TOO_LONG_VOLUME_LABEL")
        self.assertFalse(fmt.format_btn.isEnabled())
        self.assertTrue(fmt._label_error.isVisible())

        # Valid label re-enables format button
        fmt.label_input.setText("SD_MEDIA")
        self.assertTrue(fmt.format_btn.isEnabled())
        self.assertFalse(fmt._label_error.isVisible())

        # Skip Formatting marks complete and shows Wipe Another Drive
        QTest.mouseClick(fmt.skip_btn, Qt.MouseButton.LeftButton)
        self.assertTrue(fmt.wipe_another_btn.isVisible())
        self.assertTrue(fmt.close_btn.isVisible())

    def test_format_worker_runs_on_qthread_and_updates_gui_on_main_thread(self) -> None:
        """Regression test: FormatWorker status_changed/finished_ok must execute on GUI thread."""
        drive = self.win.select_page._drives[0]
        fmt = self.win.format_page
        self.win.stack.setCurrentWidget(fmt)
        fmt.configure(drive, MediaType.SD_CARD)

        main_thread = QApplication.instance().thread()
        observed_threads: list[QThread] = []
        orig_banner = fmt._show_banner

        def trace_banner(*args, **kwargs) -> None:
            observed_threads.append(QThread.currentThread())
            orig_banner(*args, **kwargs)

        fmt._show_banner = trace_banner  # type: ignore[method-assign]
        fmt._start_format()

        deadline = time.time() + 5.0
        while fmt.is_running and time.time() < deadline:
            QApplication.processEvents()
            time.sleep(0.02)
        if fmt._thread is not None:
            fmt._thread.wait(2000)
        QApplication.processEvents()

        self.assertFalse(fmt.is_running)
        self.assertGreaterEqual(len(observed_threads), 3)
        for t in observed_threads:
            self.assertEqual(t, main_thread)
        self.assertTrue(fmt.open_files_btn.isVisible())
        self.assertTrue(fmt.unmount_btn.isVisible())

        # Clicking Safely Unmount disables mount/unmount buttons and marks safe to remove
        QTest.mouseClick(fmt.unmount_btn, Qt.MouseButton.LeftButton)
        self.assertFalse(fmt.unmount_btn.isEnabled())
        self.assertIn("Safely unmounted", fmt._status_lbl.text())

    def test_format_only_shortcut_routes_confirm_to_format(self) -> None:
        select = self.win.select_page
        sd_card = select._cards[0]
        QTest.mouseClick(sd_card, Qt.MouseButton.LeftButton)
        QTest.mouseClick(select.format_only_btn, Qt.MouseButton.LeftButton)

        self.assertEqual(self.win.stepper.current_step, 1)
        confirm = self.win.confirm_page
        confirm.phrase_input.setText(CONFIRM_PHRASE)
        QTest.mouseClick(confirm.destroy_btn, Qt.MouseButton.LeftButton)

        self.assertEqual(self.win.stepper.current_step, 3)
        self.assertEqual(self.win.stack.currentWidget(), self.win.format_page)


if __name__ == "__main__":
    unittest.main()
