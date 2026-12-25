"""Unit tests for lsblk JSON parsing, safety classification, and media inference."""

from __future__ import annotations

import json
import unittest

from aegis.discovery import open_in_file_manager, parse_lsblk_json
from aegis.models import MediaType, SafetyStatus


REAL_ARCH_TOPOLOGY = {
    "blockdevices": [
        {
            "name": "sda",
            "path": "/dev/sda",
            "size": 10000831348736,
            "type": "disk",
            "tran": "sata",
            "rm": False,
            "ro": False,
            "rota": True,
            "model": "WDC WD102FZBX-00CCNA0",
            "vendor": "ATA     ",
            "serial": "WD-BC07N2HJ",
            "mountpoints": [],
            "fstype": None,
            "subsystems": "block:scsi:pci",
            "children": [
                {
                    "name": "sda1",
                    "path": "/dev/sda1",
                    "size": 10000829251584,
                    "type": "part",
                    "fstype": "crypto_LUKS",
                    "mountpoints": [],
                    "children": [
                        {
                            "name": "encrypted-external-hdd",
                            "path": "/dev/mapper/encrypted-external-hdd",
                            "type": "crypt",
                            "fstype": "btrfs",
                            "label": "MyExternalEncryptedDrive",
                            "fsused": 975028068352,
                            "mountpoints": ["/mnt/encrypted-external-hdd"],
                        }
                    ],
                }
            ],
        },
        {
            "name": "sdb",
            "path": "/dev/sdb",
            "size": 31914983424,
            "type": "disk",
            "tran": "usb",
            "rm": True,
            "ro": False,
            "rota": True,
            "model": "Storage Device",
            "vendor": "Mass    ",
            "serial": "121220160204",
            "mountpoints": [],
            "fstype": None,
            "subsystems": "block:scsi:usb:pci",
        },
        {
            "name": "nvme0n1",
            "path": "/dev/nvme0n1",
            "size": 2000398934016,
            "type": "disk",
            "tran": "nvme",
            "rm": False,
            "ro": False,
            "rota": False,
            "model": "Corsair MP700 ELITE",
            "vendor": None,
            "serial": "AA0DB518005GDT",
            "mountpoints": [],
            "fstype": None,
            "subsystems": "block:nvme:pci",
            "children": [
                {"name": "nvme0n1p1", "type": "part", "mountpoints": ["/boot"], "fstype": "vfat", "fsused": 89772032},
                {"name": "nvme0n1p2", "type": "part", "mountpoints": ["[SWAP]"], "fstype": "swap"},
                {
                    "name": "nvme0n1p3",
                    "type": "part",
                    "fstype": "crypto_LUKS",
                    "mountpoints": [],
                    "children": [
                        {
                            "name": "root",
                            "type": "crypt",
                            "fstype": "btrfs",
                            "fsused": 268275322880,
                            "mountpoints": ["/home", "/"],
                        }
                    ],
                },
            ],
        },
    ]
}


class TestDiscovery(unittest.TestCase):
    def test_real_arch_topology_safety_and_sorting(self) -> None:
        drives = parse_lsblk_json(json.dumps(REAL_ARCH_TOPOLOGY), discard_checker=lambda _: False)
        self.assertEqual(len(drives), 3)

        # Removable selectable drive sorted first; blocked drives last
        self.assertEqual(drives[0].name, "sdb")
        self.assertEqual(drives[0].safety_status, SafetyStatus.READY)
        self.assertTrue(drives[0].is_selectable)
        self.assertEqual(drives[0].detected_media, MediaType.USB_FLASH)

        by_name = {d.name: d for d in drives}
        # System NVMe root drive hard-blocked
        nvme = by_name["nvme0n1"]
        self.assertEqual(nvme.safety_status, SafetyStatus.BLOCKED_SYSTEM)
        self.assertFalse(nvme.is_selectable)
        self.assertEqual(nvme.detected_media, MediaType.NVME_SSD)
        self.assertIn("/", nvme.mountpoints)
        self.assertTrue(nvme.has_home_dir)
        self.assertTrue(nvme.has_os_root)
        self.assertEqual(nvme.browsable_mountpoint, "/home")
        self.assertEqual(nvme.used_bytes, 89772032 + 268275322880)

        # Open LUKS external HDD hard-blocked
        sda = by_name["sda"]
        self.assertEqual(sda.safety_status, SafetyStatus.BLOCKED_LUKS_OPEN)
        self.assertFalse(sda.is_selectable)
        self.assertTrue(sda.has_luks)
        self.assertTrue(sda.has_open_crypt)
        self.assertEqual(sda.detected_media, MediaType.HDD)
        self.assertEqual(sda.volume_labels, ("MyExternalEncryptedDrive",))
        self.assertEqual(sda.used_bytes, 975028068352)
        self.assertEqual(sda.browsable_mountpoint, "/mnt/encrypted-external-hdd")

    def test_open_in_file_manager_dry_run_and_validation(self) -> None:
        msg = open_in_file_manager("/run/media/user/USB64", dry_run=True)
        self.assertIn("/run/media/user/USB64", msg)
        with self.assertRaises(ValueError):
            open_in_file_manager("[SWAP]", dry_run=True)

    def test_internal_sd_card_and_write_protect(self) -> None:
        payload = {
            "blockdevices": [
                {
                    "name": "mmcblk0",
                    "path": "/dev/mmcblk0",
                    "size": 63864569856,
                    "type": "disk",
                    "tran": "mmc",
                    "rm": True,
                    "ro": True,
                    "rota": False,
                    "model": "SD64G",
                    "vendor": "",
                    "serial": "0x1234",
                    "mountpoints": [],
                    "subsystems": "block:mmc:pci",
                },
                {
                    "name": "sdc",
                    "path": "/dev/sdc",
                    "size": 32000000000,
                    "type": "disk",
                    "tran": "usb",
                    "rm": True,
                    "ro": False,
                    "rota": False,
                    "model": "USB3.0 SD Card Reader",
                    "vendor": "Generic",
                    "serial": "999",
                    "mountpoints": [],
                    "subsystems": "block:scsi:usb:pci",
                    "children": [
                        {"name": "sdc1", "type": "part", "mountpoints": ["/run/media/u/CAM"]}
                    ],
                },
            ]
        }
        drives = parse_lsblk_json(json.dumps(payload), discard_checker=lambda n: n == "sdc")
        by_name = {d.name: d for d in drives}

        self.assertEqual(by_name["mmcblk0"].detected_media, MediaType.SD_CARD)
        self.assertEqual(by_name["mmcblk0"].safety_status, SafetyStatus.BLOCKED_READ_ONLY)
        self.assertFalse(by_name["mmcblk0"].is_selectable)

        self.assertEqual(by_name["sdc"].detected_media, MediaType.SD_CARD)
        self.assertEqual(by_name["sdc"].safety_status, SafetyStatus.MOUNTED_WARNING)
        self.assertTrue(by_name["sdc"].is_selectable)
        self.assertTrue(by_name["sdc"].supports_discard)

    def test_empty_input(self) -> None:
        self.assertEqual(parse_lsblk_json("{}"), [])
        self.assertEqual(parse_lsblk_json(""), [])


if __name__ == "__main__":
    unittest.main()
