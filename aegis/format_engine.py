"""Partitioning, filesystem probing, OS-compatibility metadata, and formatting engine."""

from __future__ import annotations

import os
import pwd
import re
import shutil
import subprocess
import time
from typing import Callable

from PySide6.QtCore import QObject, Signal, Slot

from .models import (
    DriveInfo,
    FilesystemSpec,
    FormatError,
    FormatOptions,
    MediaType,
    PartitionScheme,
)
from .wipe_engine import assert_drive_wipeable, unmount_drive_partitions

_THIRTY_TWO_GIB = 32 * 1024 * 1024 * 1024
_TWO_TIB = 2 * 1024 * 1024 * 1024 * 1024

_FAT_INVALID_RE = re.compile(r'[*?.,;:/\\|+=<>\[\]"\x00-\x1f]')
_EXFAT_INVALID_RE = re.compile(r'[*?:/\\|<>"\x00-\x1f]')

_FILESYSTEM_DEFINITIONS: tuple[dict, ...] = (
    {
        "fs_type": "exfat",
        "display_name": "exFAT",
        "os_badge": "All OS",
        "os_detail": "Preferred for Windows, macOS & Linux · Best for drives > 32 GB",
        "package_hint": "exfatprogs",
        "max_label_len": 15,
        "binaries": ("mkfs.exfat",),
    },
    {
        "fs_type": "vfat",
        "display_name": "FAT32 (vfat)",
        "os_badge": "All OS & Devices",
        "os_detail": "Preferred for Windows, macOS, Linux, cameras & embedded · Max 4 GB/file",
        "package_hint": "dosfstools",
        "max_label_len": 11,
        "binaries": ("mkfs.vfat", "mkfs.fat"),
    },
    {
        "fs_type": "ext4",
        "display_name": "ext4",
        "os_badge": "Linux",
        "os_detail": "Preferred for Linux · Native journaling & POSIX permissions",
        "package_hint": "e2fsprogs",
        "max_label_len": 16,
        "binaries": ("mkfs.ext4",),
    },
    {
        "fs_type": "ntfs",
        "display_name": "NTFS",
        "os_badge": "Windows",
        "os_detail": "Preferred for Windows · Linux read/write, macOS read-only by default",
        "package_hint": "ntfsprogs",
        "max_label_len": 32,
        "binaries": ("mkfs.ntfs", "mkntfs"),
    },
)


_PARTED_FS_HINT: dict[str, str] = {
    "exfat": "ntfs",
    "ntfs": "ntfs",
    "vfat": "fat32",
    "ext4": "ext4",
}


def partition_path(drive_path: str, partition_number: int = 1) -> str:
    """Return kernel partition node for sd*, nvme*n*, mmcblk*, loop*, etc."""
    if not drive_path:
        raise ValueError("drive_path must not be empty")
    sep = "p" if drive_path[-1].isdigit() else ""
    return f"{drive_path}{sep}{partition_number}"


def _find_mkfs_binary(
    fs_type: str,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> str | None:
    for entry in _FILESYSTEM_DEFINITIONS:
        if entry["fs_type"] == fs_type:
            for binary in entry["binaries"]:
                found = which_fn(binary)
                if found:
                    return found
            return None
    return which_fn(f"mkfs.{fs_type}")


def probe_filesystems(
    which_fn: Callable[[str], str | None] = shutil.which,
) -> list[FilesystemSpec]:
    """Return supported filesystems annotated with OS-compatibility labels & live availability."""
    specs: list[FilesystemSpec] = []
    for entry in _FILESYSTEM_DEFINITIONS:
        available = _find_mkfs_binary(entry["fs_type"], which_fn=which_fn) is not None
        specs.append(
            FilesystemSpec(
                fs_type=entry["fs_type"],
                display_name=entry["display_name"],
                os_badge=entry["os_badge"],
                os_detail=entry["os_detail"],
                package_hint=entry["package_hint"],
                max_label_len=entry["max_label_len"],
                available=available,
            )
        )
    return specs


def recommend_defaults(
    drive: DriveInfo,
    media_type: MediaType,
    filesystems: list[FilesystemSpec] | None = None,
) -> tuple[PartitionScheme, str]:
    """Choose sensible partition table and filesystem defaults for the media type."""
    avail_list = filesystems if filesystems is not None else probe_filesystems()
    available_types = {spec.fs_type for spec in avail_list if spec.available}

    is_portable = media_type in (MediaType.SD_CARD, MediaType.USB_FLASH)
    if is_portable and drive.size_bytes <= _THIRTY_TWO_GIB:
        scheme = PartitionScheme.MBR
        preferred = ("vfat", "exfat", "ext4", "ntfs")
    elif is_portable:
        scheme = PartitionScheme.GPT if drive.size_bytes > _TWO_TIB else PartitionScheme.MBR
        preferred = ("exfat", "vfat", "ntfs", "ext4")
    else:
        scheme = PartitionScheme.GPT
        preferred = ("ext4", "exfat", "ntfs", "vfat")

    for fs in preferred:
        if fs in available_types:
            return scheme, fs
    return scheme, preferred[0]


def validate_volume_label(label: str, fs_type: str) -> str | None:
    """Validate optional volume label; returns error message or None if valid."""
    if not label:
        return None

    spec_map = {d["fs_type"]: d for d in _FILESYSTEM_DEFINITIONS}
    if fs_type not in spec_map:
        return f"Unsupported filesystem: {fs_type}"

    max_len = spec_map[fs_type]["max_label_len"]
    if len(label) > max_len:
        return f"Label must be at most {max_len} characters for {spec_map[fs_type]['display_name']}."

    if fs_type == "vfat":
        if not label.isascii() or _FAT_INVALID_RE.search(label):
            return "FAT32 labels must use plain ASCII letters, numbers, spaces, hyphens, or underscores."
    elif fs_type == "exfat":
        if _EXFAT_INVALID_RE.search(label):
            return 'exFAT labels cannot include * ? : / \\ | < > " or control characters.'
    elif fs_type == "ext4":
        if len(label.encode("utf-8")) > max_len:
            return f"ext4 label exceeds {max_len} UTF-8 bytes."

    return None


def build_mkfs_command(
    fs_type: str,
    part_path: str,
    volume_label: str = "",
    which_fn: Callable[[str], str | None] = shutil.which,
) -> list[str]:
    """Construct the exact mkfs command with non-interactive force & label flags."""
    binary = _find_mkfs_binary(fs_type, which_fn=which_fn)
    if not binary:
        hint = next(
            (d["package_hint"] for d in _FILESYSTEM_DEFINITIONS if d["fs_type"] == fs_type),
            fs_type,
        )
        raise FormatError(f"Formatting tool for {fs_type} is not installed (install {hint}).")

    label = volume_label.strip()
    err = validate_volume_label(label, fs_type)
    if err:
        raise FormatError(err)

    if fs_type == "ext4":
        cmd = [binary, "-F"]
        if label:
            cmd.extend(["-L", label])
        cmd.append(part_path)
        return cmd

    if fs_type == "exfat":
        cmd = [binary]
        if label:
            cmd.extend(["-L", label])
        cmd.append(part_path)
        return cmd

    if fs_type == "vfat":
        cmd = [binary, "-F", "32"]
        if label:
            cmd.extend(["-n", label.upper()])
        cmd.append(part_path)
        return cmd

    if fs_type == "ntfs":
        cmd = [binary, "-Q", "-F"]
        if label:
            cmd.extend(["-L", label])
        cmd.append(part_path)
        return cmd

    raise FormatError(f"Unsupported filesystem: {fs_type}")


def _desktop_user_env_prefix() -> list[str]:
    """Build `sudo -u <SUDO_USER> env ...` prefix when running elevated under sudo/pkexec."""
    sudo_user = os.environ.get("SUDO_USER", "").strip()
    if os.geteuid() == 0 and sudo_user and sudo_user != "root":
        pw = pwd.getpwnam(sudo_user)
        runtime_dir = f"/run/user/{pw.pw_uid}"
        env_args = [
            f"HOME={pw.pw_dir}",
            f"XDG_RUNTIME_DIR={runtime_dir}",
            f"DBUS_SESSION_BUS_ADDRESS=unix:path={runtime_dir}/bus",
        ]
        for key in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"):
            val = os.environ.get(key)
            if val:
                env_args.append(f"{key}={val}")
        return ["sudo", "-u", sudo_user, "env", *env_args]
    return []


def mount_partition_for_user(
    part_path: str,
    dry_run: bool = False,
    run_fn: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> str | None:
    """Mount a newly formatted partition via udisksctl so desktop file explorers show it.

    Returns the mountpoint path if mounted, or None if udisksctl is unavailable/declined.
    """
    if dry_run:
        return f"/run/media/user/{part_path.rsplit('/', 1)[-1]}"
    udisksctl = which_fn("udisksctl")
    if not udisksctl:
        return None
    cmd = [*_desktop_user_env_prefix(), udisksctl, "mount", "-b", part_path, "--no-user-interaction"]
    res = run_fn(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return None
    # Typical output: "Mounted /dev/sdb1 at /run/media/user/LABEL."
    match = re.search(r"\bat\s+(/\S+?)\.?\s*$", res.stdout.strip())
    return match.group(1) if match else None


def unmount_partition(
    part_path: str,
    dry_run: bool = False,
    run_fn: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> None:
    """Safely unmount a partition via udisksctl (with umount fallback) and flush buffers."""
    if dry_run:
        return
    udisksctl = which_fn("udisksctl")
    if udisksctl:
        cmd = [*_desktop_user_env_prefix(), udisksctl, "unmount", "-b", part_path, "--no-user-interaction"]
        res = run_fn(cmd, capture_output=True, text=True, check=False)
        if res.returncode == 0:
            run_fn(["sync"], capture_output=True, check=False)
            return
    res = run_fn(["umount", part_path], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        err = res.stderr.strip() or res.stdout.strip() or f"Could not unmount {part_path}"
        raise FormatError(err)
    run_fn(["sync"], capture_output=True, check=False)


class FormatRunner:
    """Partitions and formats a wiped block device cleanly with udev synchronization."""

    def __init__(
        self,
        drive: DriveInfo,
        options: FormatOptions,
        dry_run: bool = False,
        on_status: Callable[[str], None] | None = None,
        run_fn: Callable[..., subprocess.CompletedProcess] = subprocess.run,
        exists_fn: Callable[[str], bool] = os.path.exists,
        which_fn: Callable[[str], str | None] = shutil.which,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.drive = drive
        self.options = options
        self.dry_run = dry_run
        self.on_status = on_status or (lambda _s: None)
        self.run_fn = run_fn
        self.exists_fn = exists_fn
        self.which_fn = which_fn
        self.sleep_fn = sleep_fn

    def run(self) -> tuple[str, str | None]:
        """Partition and format the drive; returns (partition_path, mountpoint_or_none)."""
        assert_drive_wipeable(self.drive)
        label_err = validate_volume_label(self.options.volume_label.strip(), self.options.filesystem)
        if label_err:
            raise FormatError(label_err)

        part = partition_path(self.drive.path, 1)

        if self.dry_run:
            steps = (
                f"[DRY RUN] Clearing signatures on {self.drive.path}...",
                f"[DRY RUN] Creating {self.options.scheme.parted_label.upper()} partition table...",
                f"[DRY RUN] Creating primary partition {part}...",
                f"[DRY RUN] Formatting {part} as {self.options.filesystem}...",
                f"[DRY RUN] Mounting {part} for file explorer...",
            )
            for msg in steps:
                self.on_status(msg)
                self.sleep_fn(0.25)
            mp = mount_partition_for_user(part, dry_run=True)
            return part, mp

        mkfs_cmd = build_mkfs_command(
            fs_type=self.options.filesystem,
            part_path=part,
            volume_label=self.options.volume_label,
            which_fn=self.which_fn,
        )

        self.on_status("Unmounting any active partitions...")
        unmount_drive_partitions(self.drive.path, run_fn=self.run_fn)

        if self.which_fn("wipefs"):
            self.on_status("Clearing residual partition signatures...")
            self.run_fn(["wipefs", "-a", self.drive.path], capture_output=True, text=True, check=False)

        self.run_fn(["partprobe", self.drive.path], capture_output=True, check=False)
        self.run_fn(["udevadm", "settle"], capture_output=True, check=False)

        self.on_status(f"Creating {self.options.scheme.parted_label.upper()} partition table...")
        res_label = self._run_with_retry(
            ["parted", "-s", self.drive.path, "mklabel", self.options.scheme.parted_label],
            attempts=2,
        )
        if res_label.returncode != 0:
            raise FormatError(res_label.stderr.strip() or res_label.stdout.strip() or "parted mklabel failed")

        self.run_fn(["udevadm", "settle"], capture_output=True, check=False)

        self.on_status("Creating aligned primary partition (1MiB–100%)...")
        parted_fs = _PARTED_FS_HINT.get(self.options.filesystem, "ext4")
        res_part = self._run_with_retry(
            [
                "parted",
                "-a",
                "opt",
                "-s",
                self.drive.path,
                "mkpart",
                "primary",
                parted_fs,
                "1MiB",
                "100%",
            ],
            attempts=2,
        )
        if res_part.returncode != 0:
            raise FormatError(res_part.stderr.strip() or res_part.stdout.strip() or "parted mkpart failed")

        self.run_fn(["partprobe", self.drive.path], capture_output=True, check=False)
        self.run_fn(["udevadm", "settle"], capture_output=True, check=False)

        # Wait up to 5 seconds for udev to expose the partition node
        for _ in range(10):
            if self.exists_fn(part):
                break
            self.sleep_fn(0.5)

        if not self.exists_fn(part):
            raise FormatError(f"Partition node {part} did not appear after partitioning.")

        self.on_status(f"Formatting {part} as {self.options.filesystem}...")
        res_fs = self._run_with_retry(mkfs_cmd, attempts=3)
        if res_fs.returncode != 0:
            raise FormatError(res_fs.stderr.strip() or res_fs.stdout.strip() or f"mkfs.{self.options.filesystem} failed")

        self.run_fn(["sync"], capture_output=True, check=False)
        # Notify udev/udisks2 for BOTH parent disk and new partition so GNOME Files sees it immediately
        self.run_fn(["udevadm", "trigger", "--action=change", self.drive.path], capture_output=True, check=False)
        self.run_fn(["udevadm", "trigger", "--action=change", part], capture_output=True, check=False)
        self.run_fn(["udevadm", "settle"], capture_output=True, check=False)

        self.on_status(f"Mounting {part} for desktop file explorer...")
        mountpoint = mount_partition_for_user(
            part,
            dry_run=False,
            run_fn=self.run_fn,
            which_fn=self.which_fn,
        )
        return part, mountpoint

    def _run_with_retry(self, cmd: list[str], attempts: int = 2) -> subprocess.CompletedProcess:
        res: subprocess.CompletedProcess | None = None
        for idx in range(attempts):
            res = self.run_fn(cmd, capture_output=True, text=True, check=False)
            if res.returncode == 0:
                return res
            if idx < attempts - 1:
                self.sleep_fn(1.0)
        assert res is not None
        return res


class FormatWorker(QObject):
    """Qt worker wrapper executing FormatRunner inside a QThread."""

    status_changed = Signal(str)
    finished_ok = Signal(str, str)  # (partition_path, mountpoint_or_empty)
    failed = Signal(str)

    def __init__(self, drive: DriveInfo, options: FormatOptions, dry_run: bool = False) -> None:
        super().__init__()
        self._runner = FormatRunner(
            drive=drive,
            options=options,
            dry_run=dry_run,
            on_status=self.status_changed.emit,
        )

    @Slot()
    def run(self) -> None:
        try:
            part, mountpoint = self._runner.run()
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
        else:
            self.finished_ok.emit(part, mountpoint or "")
