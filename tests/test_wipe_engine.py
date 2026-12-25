"""Unit tests for wipe_engine: safety guards, dd commands, fallback, error checks, cancel."""

from __future__ import annotations

import json
import subprocess
import threading
import unittest
from unittest.mock import MagicMock

from aegis.models import (
    DriveInfo,
    MediaType,
    SafetyStatus,
    UnsafeDriveError,
    WipeCancelled,
    WipeError,
    WipeMethod,
)
from aegis.wipe_engine import (
    DEFAULT_BLOCK_SIZE,
    WipeRunner,
    assert_drive_wipeable,
    build_dd_commands,
    unmount_drive_partitions,
)


def _sample_drive(
    safety: SafetyStatus = SafetyStatus.READY,
    size_bytes: int = DEFAULT_BLOCK_SIZE * 2 + 1024,
    supports_discard: bool = False,
) -> DriveInfo:
    return DriveInfo(
        name="sdb",
        path="/dev/sdb",
        size_bytes=size_bytes,
        model="Test SD",
        vendor="SanDisk",
        serial="12345",
        transport="usb",
        removable=True,
        read_only=(safety is SafetyStatus.BLOCKED_READ_ONLY),
        rotational=False,
        detected_media=MediaType.SD_CARD,
        mountpoints=(),
        has_luks=False,
        has_open_crypt=(safety is SafetyStatus.BLOCKED_LUKS_OPEN),
        supports_discard=supports_discard,
        safety_status=safety,
        safety_reason="test",
    )


class TestWipeEngine(unittest.TestCase):
    def test_assert_drive_wipeable_blocks_protected_drives(self) -> None:
        for status in (
            SafetyStatus.BLOCKED_SYSTEM,
            SafetyStatus.BLOCKED_LUKS_OPEN,
            SafetyStatus.BLOCKED_READ_ONLY,
        ):
            with self.assertRaises(UnsafeDriveError):
                assert_drive_wipeable(_sample_drive(safety=status))

        bad_path = DriveInfo(**{**_sample_drive().__dict__, "path": "/tmp/not_a_dev"})
        with self.assertRaises(UnsafeDriveError):
            assert_drive_wipeable(bad_path)

    def test_build_dd_commands_exact_blocks_plus_remainder(self) -> None:
        size = DEFAULT_BLOCK_SIZE * 3 + 2048
        cmds = build_dd_commands("/dev/sdb", size, "/dev/zero", direct_io=True)
        self.assertEqual(len(cmds), 2)
        self.assertIn("count=3", cmds[0])
        self.assertIn("oflag=direct", cmds[0])
        self.assertIn("bs=512", cmds[1])
        self.assertIn("count=4", cmds[1])
        self.assertIn(f"seek={(3 * DEFAULT_BLOCK_SIZE) // 512}", cmds[1])

    def test_unmount_drive_partitions_deepest_first(self) -> None:
        lsblk_out = json.dumps(
            {
                "blockdevices": [
                    {
                        "path": "/dev/sdb",
                        "mountpoints": [],
                        "children": [
                            {"path": "/dev/sdb1", "mountpoints": ["/run/media/u/CARD"]},
                            {"path": "/dev/sdb2", "mountpoints": ["/run/media/u/BOOT"]},
                        ],
                    }
                ]
            }
        )
        calls: list[list[str]] = []

        def fake_run(cmd, **_kwargs):
            calls.append(cmd)
            if cmd[0] == "lsblk":
                return subprocess.CompletedProcess(cmd, 0, stdout=lsblk_out, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        unmounted = unmount_drive_partitions("/dev/sdb", run_fn=fake_run)
        self.assertEqual(unmounted, ["/run/media/u/CARD", "/run/media/u/BOOT"])
        self.assertIn(["umount", "/run/media/u/CARD"], calls)
        self.assertIn(["umount", "/run/media/u/BOOT"], calls)

    def test_dd_nonzero_exit_raises_wipe_error(self) -> None:
        proc = MagicMock()
        proc.stderr.fileno.side_effect = OSError("mock pipe")
        proc.stderr.read.side_effect = [b"dd: error writing '/dev/sdb': Input/output error\n", b"", b""]
        proc.poll.side_effect = [None, 1]
        proc.wait.return_value = 1

        runner = WipeRunner(
            drive=_sample_drive(size_bytes=DEFAULT_BLOCK_SIZE),
            method=WipeMethod.ZERO_FILL,
            popen_fn=lambda *_a, **_kw: proc,
            run_fn=lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, stdout="", stderr=""),
            sectors_fn=lambda _: None,
            sleep_fn=lambda _: None,
        )
        with self.assertRaises(WipeError) as ctx:
            runner.run()
        self.assertIn("Input/output error", str(ctx.exception))

    def test_dd_odirect_einval_falls_back_to_conv_fsync(self) -> None:
        issued_cmds: list[list[str]] = []
        sector_seq = iter([100, 100, 4196, 8292])

        def fake_popen(cmd, **_kwargs):
            issued_cmds.append(cmd)
            proc = MagicMock()
            proc.stderr.fileno.side_effect = OSError("mock")
            if "oflag=direct" in cmd:
                proc.stderr.read.side_effect = [b"dd: failed to open '/dev/sdb': Invalid argument\n", b"", b""]
                proc.poll.side_effect = [None, 1]
                proc.wait.return_value = 1
            else:
                proc.stderr.read.side_effect = [b"4194304 bytes copied\r", b"", b""]
                proc.poll.side_effect = [None, 0]
                proc.wait.return_value = 0
            return proc

        updates = []
        runner = WipeRunner(
            drive=_sample_drive(size_bytes=DEFAULT_BLOCK_SIZE),
            method=WipeMethod.ZERO_FILL,
            on_telemetry=updates.append,
            popen_fn=fake_popen,
            run_fn=lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, stdout="", stderr=""),
            sectors_fn=lambda _: next(sector_seq, 8292),
            dirty_fn=lambda: 0,
            sleep_fn=lambda _: None,
        )
        runner.run()
        self.assertEqual(len(issued_cmds), 2)
        self.assertIn("oflag=direct", issued_cmds[0])
        self.assertIn("conv=fsync", issued_cmds[1])
        self.assertEqual(updates[-1].percent, 100.0)

    def test_flash_discard_runs_blkdiscard(self) -> None:
        proc = MagicMock()
        proc.poll.side_effect = [None, 0]
        proc.communicate.return_value = ("", "")
        proc.returncode = 0

        seen_cmd = []

        def fake_popen(cmd, **_kwargs):
            seen_cmd.extend(cmd)
            return proc

        runner = WipeRunner(
            drive=_sample_drive(supports_discard=True),
            method=WipeMethod.FLASH_DISCARD,
            popen_fn=fake_popen,
            run_fn=lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, stdout="", stderr=""),
            sleep_fn=lambda _: None,
        )
        runner.run()
        self.assertEqual(seen_cmd, ["blkdiscard", "-v", "/dev/sdb"])

    def test_dry_run_cancel_raises_wipe_cancelled(self) -> None:
        ev = threading.Event()
        ev.set()
        runner = WipeRunner(
            drive=_sample_drive(),
            method=WipeMethod.ZERO_FILL,
            dry_run=True,
            cancel_event=ev,
            sleep_fn=lambda _: None,
        )
        with self.assertRaises(WipeCancelled):
            runner.run()


if __name__ == "__main__":
    unittest.main()
