"""Unit tests for block telemetry, EMA speed, ETA, and human formatters."""

from __future__ import annotations

import os
import tempfile
import unittest

from aegis.telemetry import (
    TelemetryTracker,
    format_bytes,
    format_duration,
    format_speed,
    read_block_sectors_written,
    read_meminfo_dirty_bytes,
)


class TestTelemetry(unittest.TestCase):
    def test_read_block_sectors_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dev_dir = os.path.join(tmp, "sdb")
            os.makedirs(dev_dir)
            with open(os.path.join(dev_dir, "stat"), "w", encoding="utf-8") as fh:
                fh.write("73 1 3272 178 194017 5626261 46561760 151006091 2 78636042 151006270\n")
            self.assertEqual(read_block_sectors_written("sdb", sys_root=tmp), 46561760)
            self.assertIsNone(read_block_sectors_written("missing", sys_root=tmp))

    def test_read_meminfo_dirty_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mem = os.path.join(tmp, "meminfo")
            with open(mem, "w", encoding="utf-8") as fh:
                fh.write("MemTotal:       32000000 kB\nDirty:             1024 kB\nWriteback:          512 kB\n")
            self.assertEqual(read_meminfo_dirty_bytes(mem), 1536 * 1024)

    def test_tracker_physical_sector_progress_and_slow_sd_eta(self) -> None:
        total = 10 * 1024 * 1024  # 10 MiB
        tracker = TelemetryTracker(total_bytes=total, start_sectors=1000, start_time=100.0)

        # Write 280 KiB (560 sectors) in 1 second -> 280 KiB/s
        snap1 = tracker.update(now=101.0, phase="Writing...", current_sectors=1560, dd_bytes=total)
        # Should trust physical sectors (280 KiB), NOT inflated page-cache dd_bytes (10 MiB)!
        self.assertEqual(snap1.bytes_written, 560 * 512)
        self.assertAlmostEqual(snap1.percent, (560 * 512 / total) * 100.0, places=2)
        self.assertAlmostEqual(snap1.speed_bps, 560 * 512, delta=10.0)
        self.assertIsNotNone(snap1.eta_s)
        assert snap1.eta_s is not None
        self.assertGreater(snap1.eta_s, 30.0)
        self.assertTrue(snap1.active_io)

    def test_formatters(self) -> None:
        self.assertEqual(format_bytes(512), "512 B")
        self.assertEqual(format_bytes(280 * 1024), "280.0 KiB")
        self.assertEqual(format_speed(0), "—")
        self.assertEqual(format_speed(2 * 1024 * 1024), "2.00 MiB/s")
        self.assertEqual(format_duration(None), "Calculating...")
        self.assertEqual(format_duration(65), "01:05")
        self.assertEqual(format_duration(3665), "01:01:05")


if __name__ == "__main__":
    unittest.main()
