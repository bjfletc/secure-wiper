"""Unit tests for format_engine: partition naming, OS labels, mkfs probe, label validation."""

from __future__ import annotations

import subprocess
import unittest

from aegis.format_engine import (
    FormatRunner,
    build_mkfs_command,
    partition_path,
    probe_filesystems,
    recommend_defaults,
    validate_volume_label,
)
from aegis.models import (
    DriveInfo,
    FormatError,
    FormatOptions,
    MediaType,
    PartitionScheme,
    SafetyStatus,
)


def _drive(path: str = "/dev/mmcblk0", size_bytes: int = 31_914_983_424) -> DriveInfo:
    return DriveInfo(
        name=path.rsplit("/", 1)[-1],
        path=path,
        size_bytes=size_bytes,
        model="SD Card",
        vendor="SanDisk",
        serial="S1",
        transport="mmc",
        removable=True,
        read_only=False,
        rotational=False,
        detected_media=MediaType.SD_CARD,
        mountpoints=(),
        has_luks=False,
        has_open_crypt=False,
        supports_discard=False,
        safety_status=SafetyStatus.READY,
        safety_reason="Ready",
    )


class TestFormatEngine(unittest.TestCase):
    def test_partition_path_all_device_families(self) -> None:
        self.assertEqual(partition_path("/dev/sdb"), "/dev/sdb1")
        self.assertEqual(partition_path("/dev/nvme0n1"), "/dev/nvme0n1p1")
        self.assertEqual(partition_path("/dev/mmcblk0"), "/dev/mmcblk0p1")
        self.assertEqual(partition_path("/dev/loop0", 2), "/dev/loop0p2")

    def test_probe_filesystems_os_labels_and_missing_tool(self) -> None:
        present = {"mkfs.exfat", "mkfs.vfat", "mkfs.ext4"}
        specs = probe_filesystems(which_fn=lambda b: f"/usr/bin/{b}" if b in present else None)
        by_fs = {s.fs_type: s for s in specs}

        self.assertEqual(by_fs["exfat"].os_badge, "All OS")
        self.assertIn("macOS", by_fs["exfat"].os_detail)
        self.assertTrue(by_fs["exfat"].available)

        self.assertEqual(by_fs["ext4"].os_badge, "Linux")
        self.assertEqual(by_fs["ntfs"].os_badge, "Windows")
        self.assertFalse(by_fs["ntfs"].available)
        self.assertEqual(by_fs["ntfs"].package_hint, "ntfsprogs")

    def test_recommend_defaults(self) -> None:
        all_avail = probe_filesystems(which_fn=lambda b: f"/usr/bin/{b}")
        scheme_sd, fs_sd = recommend_defaults(_drive(size_bytes=16 * 1024**3), MediaType.SD_CARD, all_avail)
        self.assertEqual((scheme_sd, fs_sd), (PartitionScheme.MBR, "vfat"))

        scheme_usb, fs_usb = recommend_defaults(_drive(size_bytes=128 * 1024**3), MediaType.USB_FLASH, all_avail)
        self.assertEqual((scheme_usb, fs_usb), (PartitionScheme.MBR, "exfat"))

        scheme_hdd, fs_hdd = recommend_defaults(_drive(size_bytes=1000 * 1024**3), MediaType.HDD, all_avail)
        self.assertEqual((scheme_hdd, fs_hdd), (PartitionScheme.GPT, "ext4"))

    def test_validate_volume_label(self) -> None:
        self.assertIsNone(validate_volume_label("", "vfat"))
        self.assertIsNone(validate_volume_label("SD_CARD_32G", "vfat"))
        self.assertIsNotNone(validate_volume_label("TOO_LONG_FAT_LABEL", "vfat"))
        self.assertIsNotNone(validate_volume_label("BAD/NAME", "vfat"))
        self.assertIsNone(validate_volume_label("My Backup Drive", "ntfs"))

    def test_build_mkfs_command_all_filesystems(self) -> None:
        w = lambda b: f"/usr/bin/{b}"
        self.assertEqual(
            build_mkfs_command("vfat", "/dev/mmcblk0p1", "cam_sd", which_fn=w),
            ["/usr/bin/mkfs.vfat", "-F", "32", "-n", "CAM_SD", "/dev/mmcblk0p1"],
        )
        self.assertEqual(
            build_mkfs_command("exfat", "/dev/sdb1", "MEDIA", which_fn=w),
            ["/usr/bin/mkfs.exfat", "-L", "MEDIA", "/dev/sdb1"],
        )
        self.assertEqual(
            build_mkfs_command("ext4", "/dev/sdc1", "DATA", which_fn=w),
            ["/usr/bin/mkfs.ext4", "-F", "-L", "DATA", "/dev/sdc1"],
        )
        self.assertEqual(
            build_mkfs_command("ntfs", "/dev/sdd1", "WIN_DRIVE", which_fn=w),
            ["/usr/bin/mkfs.ntfs", "-Q", "-F", "-L", "WIN_DRIVE", "/dev/sdd1"],
        )
        with self.assertRaises(FormatError):
            build_mkfs_command("ntfs", "/dev/sdd1", which_fn=lambda _: None)

    def test_format_runner_mmcblk_end_to_end(self) -> None:
        cmds: list[list[str]] = []

        def fake_run(cmd, **_kwargs):
            cmds.append(cmd)
            if any("udisksctl" in arg for arg in cmd):
                return subprocess.CompletedProcess(
                    cmd, 0, stdout="Mounted /dev/mmcblk0p1 at /run/media/user/MY_SD.\n", stderr=""
                )
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        runner = FormatRunner(
            drive=_drive("/dev/mmcblk0"),
            options=FormatOptions(PartitionScheme.MBR, "exfat", "MY_SD"),
            run_fn=fake_run,
            exists_fn=lambda p: p == "/dev/mmcblk0p1",
            which_fn=lambda b: f"/usr/bin/{b}",
            sleep_fn=lambda _: None,
        )
        part, mountpoint = runner.run()
        self.assertEqual(part, "/dev/mmcblk0p1")
        self.assertEqual(mountpoint, "/run/media/user/MY_SD")
        self.assertIn(["parted", "-s", "/dev/mmcblk0", "mklabel", "msdos"], cmds)
        self.assertIn(
            ["parted", "-a", "opt", "-s", "/dev/mmcblk0", "mkpart", "primary", "ntfs", "1MiB", "100%"],
            cmds,
        )
        self.assertIn(["/usr/bin/mkfs.exfat", "-L", "MY_SD", "/dev/mmcblk0p1"], cmds)
        self.assertIn(["sync"], cmds)
        self.assertIn(["udevadm", "trigger", "--action=change", "/dev/mmcblk0"], cmds)
        self.assertIn(["udevadm", "trigger", "--action=change", "/dev/mmcblk0p1"], cmds)


if __name__ == "__main__":
    unittest.main()
