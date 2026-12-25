"""Domain models and typed exceptions for Aegis Drive Wiper."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class AegisError(Exception):
    """Base exception for Aegis Drive Wiper."""


class UnsafeDriveError(AegisError):
    """Raised when attempting to operate on a blocked or invalid drive."""


class WipeError(AegisError):
    """Raised when a wipe operation fails."""


class WipeCancelled(AegisError):
    """Raised when the user cancels an active wipe operation."""


class FormatError(AegisError):
    """Raised when partitioning or formatting fails."""


class MediaType(Enum):
    """Physical storage media categories with dedicated progress artwork."""

    SD_CARD = "sd_card"
    USB_FLASH = "usb_flash"
    SSD = "ssd"
    NVME_SSD = "nvme_ssd"
    HDD = "hdd"

    @property
    def label(self) -> str:
        return {
            MediaType.SD_CARD: "SD Card",
            MediaType.USB_FLASH: "USB Flash",
            MediaType.SSD: "SATA SSD",
            MediaType.NVME_SSD: "NVMe SSD",
            MediaType.HDD: "Hard Drive",
        }[self]

    @property
    def asset_filename(self) -> str:
        return {
            MediaType.SD_CARD: "media_sd_card.png",
            MediaType.USB_FLASH: "media_usb_flash.png",
            MediaType.SSD: "media_ssd.png",
            MediaType.NVME_SSD: "media_nvme.png",
            MediaType.HDD: "media_hdd.png",
        }[self]


class SafetyStatus(Enum):
    """Safety classification for a discovered block device."""

    READY = "ready"
    MOUNTED_WARNING = "mounted_warning"
    BLOCKED_SYSTEM = "blocked_system"
    BLOCKED_LUKS_OPEN = "blocked_luks_open"
    BLOCKED_READ_ONLY = "blocked_read_only"

    @property
    def is_blocked(self) -> bool:
        return self in (
            SafetyStatus.BLOCKED_SYSTEM,
            SafetyStatus.BLOCKED_LUKS_OPEN,
            SafetyStatus.BLOCKED_READ_ONLY,
        )

    @property
    def badge_text(self) -> str:
        return {
            SafetyStatus.READY: "Ready",
            SafetyStatus.MOUNTED_WARNING: "Mounted",
            SafetyStatus.BLOCKED_SYSTEM: "System Drive — Protected",
            SafetyStatus.BLOCKED_LUKS_OPEN: "LUKS Unlocked — Close First",
            SafetyStatus.BLOCKED_READ_ONLY: "Write-Protected",
        }[self]


class WipeMethod(Enum):
    """Supported drive sanitization methods."""

    ZERO_FILL = "zero_fill"
    RANDOM_FILL = "random_fill"
    FLASH_DISCARD = "flash_discard"

    @property
    def title(self) -> str:
        return {
            WipeMethod.ZERO_FILL: "Zero Fill (1-Pass)",
            WipeMethod.RANDOM_FILL: "Random Data (1-Pass)",
            WipeMethod.FLASH_DISCARD: "Flash Discard / TRIM",
        }[self]

    @property
    def button_label(self) -> str:
        return {
            WipeMethod.ZERO_FILL: "Zero Fill · Standard",
            WipeMethod.RANDOM_FILL: "Random Data · Most Secure",
            WipeMethod.FLASH_DISCARD: "Flash Discard · Fastest",
        }[self]

    @property
    def security_badge(self) -> tuple[str, str]:
        """Return (badge_text, badge_style_kind) describing security/speed tradeoff."""
        return {
            WipeMethod.ZERO_FILL: ("✓ Recommended", "info"),
            WipeMethod.RANDOM_FILL: ("★ Most Secure", "ready"),
            WipeMethod.FLASH_DISCARD: ("⚡ Fastest (Flash)", "warning"),
        }[self]

    @property
    def subtitle(self) -> str:
        return {
            WipeMethod.ZERO_FILL: (
                "Standard (NIST 800-88 Clear) — Overwrites every sector with zeros via direct I/O. "
                "Thorough for reuse or normal disposal."
            ),
            WipeMethod.RANDOM_FILL: (
                "Most Secure — Overwrites every sector with cryptographic random bytes. "
                "Hides used-space boundaries and resists forensic recovery."
            ),
            WipeMethod.FLASH_DISCARD: (
                "Fastest (Hardware TRIM) — Clears flash blocks in seconds on supported drives; "
                "controller-dependent, less verifiable than a full overwrite."
            ),
        }[self]


class PartitionScheme(Enum):
    """Partition table layouts supported by parted."""

    GPT = "gpt"
    MBR = "mbr"

    @property
    def parted_label(self) -> str:
        return "gpt" if self is PartitionScheme.GPT else "msdos"

    @property
    def display_name(self) -> str:
        return "GPT (Modern / >2 TB)" if self is PartitionScheme.GPT else "MBR (Legacy / Cameras / Pi)"


@dataclass(frozen=True)
class FilesystemSpec:
    """Metadata and host availability for a supported filesystem."""

    fs_type: str
    display_name: str
    os_badge: str
    os_detail: str
    package_hint: str
    max_label_len: int
    available: bool


@dataclass(frozen=True)
class DriveInfo:
    """Snapshot of a physical block device discovered via lsblk."""

    name: str
    path: str
    size_bytes: int
    model: str
    vendor: str
    serial: str
    transport: str
    removable: bool
    read_only: bool
    rotational: bool
    detected_media: MediaType
    mountpoints: tuple[str, ...]
    has_luks: bool
    has_open_crypt: bool
    supports_discard: bool
    safety_status: SafetyStatus
    safety_reason: str
    used_bytes: int | None = None
    volume_labels: tuple[str, ...] = ()

    @property
    def is_selectable(self) -> bool:
        return not self.safety_status.is_blocked and self.size_bytes > 0

    @property
    def has_home_dir(self) -> bool:
        return any(mp == "/home" or mp.startswith("/home/") for mp in self.mountpoints)

    @property
    def has_os_root(self) -> bool:
        return "/" in self.mountpoints

    @property
    def browsable_mountpoint(self) -> str | None:
        """Return best real filesystem mountpoint to open in a file manager."""
        real = [mp for mp in self.mountpoints if mp.startswith("/")]
        if not real:
            return None
        for preferred in real:
            if preferred.startswith(("/run/media/", "/media/", "/mnt/")):
                return preferred
        if "/home" in real:
            return "/home"
        return real[0]

    @property
    def display_name(self) -> str:
        parts = [p.strip() for p in (self.vendor, self.model) if p and p.strip()]
        if not parts:
            return f"Unknown Drive ({self.name})"
        # Avoid duplicating vendor when model already starts with it
        if len(parts) == 2 and parts[1].lower().startswith(parts[0].lower()):
            return parts[1]
        return " ".join(parts)


@dataclass(frozen=True)
class WipeTelemetry:
    """Real-time physical wipe telemetry snapshot."""

    bytes_written: int
    total_bytes: int
    percent: float
    speed_bps: float
    elapsed_s: float
    eta_s: float | None
    phase: str
    indeterminate: bool = False
    dirty_bytes: int = 0
    using_direct_io: bool = True
    active_io: bool = True


@dataclass(frozen=True)
class FormatOptions:
    """User-selected partitioning and formatting configuration."""

    scheme: PartitionScheme
    filesystem: str
    volume_label: str = ""
