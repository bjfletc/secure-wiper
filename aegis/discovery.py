"""Block device discovery, safety classification, and media-type inference."""

from __future__ import annotations

import json
import os
import pwd
import re
import shutil
import subprocess
from typing import Any, Callable

from .models import DriveInfo, MediaType, SafetyStatus

SYSTEM_MOUNTPOINTS = frozenset(
    {
        "/",
        "/boot",
        "/boot/efi",
        "/efi",
        "/home",
        "/usr",
        "/var",
        "/etc",
        "/opt",
        "/root",
        "[SWAP]",
    }
)

SYSTEM_MOUNT_PREFIXES = ("/boot/", "/usr/", "/var/", "/etc/")

_SD_KEYWORDS_RE = re.compile(
    r"\b(sd|sdhc|sdxc|mmc|microsd|transflash|card\s*reader|sd/mmc)\b",
    re.IGNORECASE,
)

LSBLK_CMD = [
    "lsblk",
    "-J",
    "-b",
    "-o",
    "NAME,PATH,SIZE,TYPE,TRAN,RM,RO,ROTA,MODEL,VENDOR,SERIAL,MOUNTPOINTS,FSTYPE,LABEL,FSUSED,SUBSYSTEMS",
    "-e",
    "7,11,252",
]


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return False


def _as_int(value: Any) -> int:
    try:
        return int(value) if value is not None else 0
    except (TypeError, ValueError):
        return 0


def _collect_descendants(
    node: dict[str, Any],
) -> tuple[list[str], bool, bool, int | None, list[str]]:
    """Recursively collect (mountpoints, has_luks, has_open_crypt, used_bytes, labels)."""
    mountpoints: list[str] = []
    labels: list[str] = []
    has_luks = False
    has_open_crypt = False
    used_total = 0
    saw_used = False

    def _walk(item: dict[str, Any], is_root: bool) -> None:
        nonlocal has_luks, has_open_crypt, used_total, saw_used

        mps = item.get("mountpoints")
        if isinstance(mps, list):
            for mp in mps:
                if mp and isinstance(mp, str) and mp not in mountpoints:
                    mountpoints.append(mp)
        else:
            single_mp = item.get("mountpoint")
            if single_mp and isinstance(single_mp, str) and single_mp not in mountpoints:
                mountpoints.append(single_mp)

        lbl = (item.get("label") or "").strip()
        if lbl and lbl not in labels:
            labels.append(lbl)

        fsused_raw = item.get("fsused")
        if fsused_raw is not None and str(fsused_raw).strip() != "":
            val = _as_int(fsused_raw)
            if val >= 0:
                used_total += val
                saw_used = True

        fstype = (item.get("fstype") or "").strip()
        if fstype == "crypto_LUKS":
            has_luks = True

        dev_type = (item.get("type") or "").strip().lower()
        if not is_root and dev_type == "crypt":
            has_open_crypt = True

        for child in item.get("children") or []:
            if isinstance(child, dict):
                _walk(child, is_root=False)

    _walk(node, is_root=True)
    return mountpoints, has_luks, has_open_crypt, (used_total if saw_used else None), labels


def _is_system_mountpoint(mp: str) -> bool:
    if mp in SYSTEM_MOUNTPOINTS:
        return True
    return any(mp.startswith(prefix) for prefix in SYSTEM_MOUNT_PREFIXES)


def classify_safety(
    mountpoints: tuple[str, ...],
    has_open_crypt: bool,
    read_only: bool,
) -> tuple[SafetyStatus, str]:
    """Determine safety tier and human-readable explanation for a drive."""
    sys_mps = [mp for mp in mountpoints if _is_system_mountpoint(mp)]
    if sys_mps:
        joined = ", ".join(sys_mps)
        return (
            SafetyStatus.BLOCKED_SYSTEM,
            f"Contains system mountpoint ({joined}) — cannot be wiped.",
        )

    if has_open_crypt:
        return (
            SafetyStatus.BLOCKED_LUKS_OPEN,
            "Active unlocked LUKS volume detected — unmount and close it first.",
        )

    if read_only:
        return (
            SafetyStatus.BLOCKED_READ_ONLY,
            "Drive is read-only — check any physical write-protect switch.",
        )

    if mountpoints:
        joined = ", ".join(mountpoints)
        return (
            SafetyStatus.MOUNTED_WARNING,
            f"Currently mounted at {joined} — partitions will be unmounted before wiping.",
        )

    return SafetyStatus.READY, "Unmounted and ready to wipe."


def infer_media_type(
    name: str,
    transport: str,
    removable: bool,
    rotational: bool,
    model: str,
    vendor: str,
    subsystems: str,
) -> MediaType:
    """Best-effort physical media classification from lsblk metadata."""
    low_name = name.lower()
    low_tran = transport.lower()
    low_sub = subsystems.lower()
    descriptor = f"{vendor} {model}".strip()

    if low_name.startswith("mmcblk") or "mmc" in low_sub or _SD_KEYWORDS_RE.search(descriptor):
        return MediaType.SD_CARD
    if low_tran == "nvme" or low_name.startswith("nvme"):
        return MediaType.NVME_SSD
    if low_tran == "usb" and removable:
        return MediaType.USB_FLASH
    if not rotational:
        return MediaType.SSD
    return MediaType.HDD


def probe_discard_support(device_name: str, sys_root: str = "/sys/block") -> bool:
    """Return True if the Linux kernel reports hardware discard/TRIM support."""
    path = os.path.join(sys_root, device_name, "queue", "discard_max_bytes")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return int(fh.read().strip()) > 0
    except (OSError, ValueError):
        return False


def parse_lsblk_json(
    raw_json: str,
    discard_checker: Callable[[str], bool] = probe_discard_support,
) -> list[DriveInfo]:
    """Parse `lsblk -J` output into sorted DriveInfo entries."""
    payload = json.loads(raw_json) if raw_json.strip() else {}
    devices = payload.get("blockdevices") or []
    result: list[DriveInfo] = []

    for dev in devices:
        if not isinstance(dev, dict):
            continue
        if (dev.get("type") or "").strip().lower() != "disk":
            continue

        name = (dev.get("name") or "").strip()
        if not name:
            continue
        path = (dev.get("path") or f"/dev/{name}").strip()
        size_bytes = _as_int(dev.get("size"))
        model = (dev.get("model") or "").strip()
        vendor = (dev.get("vendor") or "").strip()
        serial = (dev.get("serial") or "").strip()
        transport = (dev.get("tran") or "").strip().lower()
        removable = _as_bool(dev.get("rm"))
        read_only = _as_bool(dev.get("ro"))
        rotational = _as_bool(dev.get("rota"))
        subsystems = (dev.get("subsystems") or "").strip()

        mps_list, has_luks, has_open_crypt, used_bytes, labels_list = _collect_descendants(dev)
        mountpoints = tuple(mps_list)
        volume_labels = tuple(labels_list)
        safety_status, safety_reason = classify_safety(
            mountpoints=mountpoints,
            has_open_crypt=has_open_crypt,
            read_only=read_only,
        )
        detected_media = infer_media_type(
            name=name,
            transport=transport,
            removable=removable,
            rotational=rotational,
            model=model,
            vendor=vendor,
            subsystems=subsystems,
        )
        supports_discard = discard_checker(name) if not safety_status.is_blocked else False

        result.append(
            DriveInfo(
                name=name,
                path=path,
                size_bytes=size_bytes,
                model=model,
                vendor=vendor,
                serial=serial,
                transport=transport or "unknown",
                removable=removable,
                read_only=read_only,
                rotational=rotational,
                detected_media=detected_media,
                mountpoints=mountpoints,
                has_luks=has_luks,
                has_open_crypt=has_open_crypt,
                supports_discard=supports_discard,
                safety_status=safety_status,
                safety_reason=safety_reason,
                used_bytes=used_bytes,
                volume_labels=volume_labels,
            )
        )

    def _sort_key(d: DriveInfo) -> tuple[int, str]:
        if d.safety_status.is_blocked:
            group = 2
        elif d.removable:
            group = 0
        else:
            group = 1
        return (group, d.name)

    result.sort(key=_sort_key)
    return result


def mock_drives() -> list[DriveInfo]:
    """Representative mock drives for --dry-run testing across all media types & safety states."""
    return [
        DriveInfo(
            name="mmcblk0",
            path="/dev/mmcblk0",
            size_bytes=31_914_983_424,
            model="SanDisk Ultra SDXC",
            vendor="SanDisk",
            serial="SD-982341A",
            transport="mmc",
            removable=True,
            read_only=False,
            rotational=False,
            detected_media=MediaType.SD_CARD,
            mountpoints=(),
            has_luks=False,
            has_open_crypt=False,
            supports_discard=True,
            safety_status=SafetyStatus.READY,
            safety_reason="Unmounted and ready to wipe.",
        ),
        DriveInfo(
            name="sdb",
            path="/dev/sdb",
            size_bytes=64_021_856_256,
            model="DataTraveler Kyson",
            vendor="Kingston",
            serial="KT-00419283",
            transport="usb",
            removable=True,
            read_only=False,
            rotational=False,
            detected_media=MediaType.USB_FLASH,
            mountpoints=("/run/media/user/USB64",),
            has_luks=False,
            has_open_crypt=False,
            supports_discard=False,
            safety_status=SafetyStatus.MOUNTED_WARNING,
            safety_reason="Currently mounted at /run/media/user/USB64 — partitions will be unmounted before wiping.",
            used_bytes=19_756_849_562,
            volume_labels=("USB64",),
        ),
        DriveInfo(
            name="sdc",
            path="/dev/sdc",
            size_bytes=512_110_190_592,
            model="Samsung SSD 870 EVO",
            vendor="ATA",
            serial="S625NJ0R4120",
            transport="sata",
            removable=False,
            read_only=False,
            rotational=False,
            detected_media=MediaType.SSD,
            mountpoints=(),
            has_luks=False,
            has_open_crypt=False,
            supports_discard=True,
            safety_status=SafetyStatus.READY,
            safety_reason="Unmounted and ready to wipe.",
        ),
        DriveInfo(
            name="sdd",
            path="/dev/sdd",
            size_bytes=1_000_204_886_016,
            model="WD Blue 1TB HDD",
            vendor="WDC",
            serial="WD-WCC6Y3KP",
            transport="sata",
            removable=False,
            read_only=False,
            rotational=True,
            detected_media=MediaType.HDD,
            mountpoints=(),
            has_luks=False,
            has_open_crypt=False,
            supports_discard=False,
            safety_status=SafetyStatus.READY,
            safety_reason="Unmounted and ready to wipe.",
        ),
        DriveInfo(
            name="sda",
            path="/dev/sda",
            size_bytes=10_000_831_348_736,
            model="WDC WD102FZBX-00CCNA0",
            vendor="ATA",
            serial="WD-BC07N2HJ",
            transport="sata",
            removable=False,
            read_only=False,
            rotational=True,
            detected_media=MediaType.HDD,
            mountpoints=("/mnt/encrypted-external-hdd",),
            has_luks=True,
            has_open_crypt=True,
            supports_discard=False,
            safety_status=SafetyStatus.BLOCKED_LUKS_OPEN,
            safety_reason="Active unlocked LUKS volume detected — unmount and close it first.",
            used_bytes=975_028_068_352,
            volume_labels=("MyExternalEncryptedDrive",),
        ),
        DriveInfo(
            name="nvme0n1",
            path="/dev/nvme0n1",
            size_bytes=2_000_398_934_016,
            model="Corsair MP700 ELITE",
            vendor="",
            serial="AA0DB518005GDT",
            transport="nvme",
            removable=False,
            read_only=False,
            rotational=False,
            detected_media=MediaType.NVME_SSD,
            mountpoints=("/boot", "[SWAP]", "/home", "/"),
            has_luks=True,
            has_open_crypt=True,
            supports_discard=False,
            safety_status=SafetyStatus.BLOCKED_SYSTEM,
            safety_reason="Contains system mountpoint (/boot, [SWAP], /home, /) — cannot be wiped.",
            used_bytes=268_365_094_912,
        ),
    ]


def open_in_file_manager(
    mountpoint: str,
    dry_run: bool = False,
    popen_fn: Callable[..., subprocess.Popen] = subprocess.Popen,
) -> str:
    """Open a mounted folder in the desktop user's file manager (dropping root under sudo)."""
    if not mountpoint or not mountpoint.startswith("/"):
        raise ValueError(f"Invalid mountpoint: {mountpoint}")
    if dry_run:
        return f"[DRY RUN] Would open {mountpoint} in your file manager."

    opener = shutil.which("xdg-open")
    if not opener:
        raise RuntimeError("xdg-open is not installed.")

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
        cmd = ["sudo", "-u", sudo_user, "env", *env_args, opener, mountpoint]
    else:
        cmd = [opener, mountpoint]

    popen_fn(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return f"Opened {mountpoint} in file manager."


def discover_drives(dry_run: bool = False) -> list[DriveInfo]:
    """Discover physical block devices via lsblk (or return mock fixtures in dry-run)."""
    if dry_run:
        return mock_drives()

    res = subprocess.run(LSBLK_CMD, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "Failed to run lsblk")
    return parse_lsblk_json(res.stdout)
