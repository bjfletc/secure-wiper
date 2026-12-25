# Technical Design Document: Aegis Drive Wiper v2

## 1. Architecture Overview

Aegis v2 uses a layered Python + `PySide6` (Qt6) architecture that strictly separates block-device engine logic (`aegis/`) from presentation widgets (`aegis/ui/`):

- **`secure_wiper.py`** — Thin CLI launcher parsing `--dry-run` and automatically applying a `QT_QPA_PLATFORM=xcb` fallback when launched via `sudo` on Wayland sessions where `XDG_RUNTIME_DIR` is inaccessible to root.
- **`aegis/models.py`** — Frozen dataclasses (`DriveInfo`, `WipeTelemetry`, `FilesystemSpec`, `FormatOptions`), enums (`MediaType`, `SafetyStatus`, `WipeMethod`, `PartitionScheme`), and typed exceptions.
- **`aegis/discovery.py`** — Parses `lsblk -J -b` trees recursively to detect nested system mountpoints, open `dm-crypt` mappings, read-only devices, media types, and `/sys/block/<dev>/queue/discard_max_bytes`.
- **`aegis/telemetry.py`** — Reads `/sys/block/<dev>/stat` (column 7: physical 512-byte sectors written) and `/proc/meminfo` (`Dirty` + `Writeback`), computing rolling EMA throughput, ETA, and active-I/O liveness.
- **`aegis/wipe_engine.py`** — Executes exact-size `dd` passes (4 MiB aligned `oflag=direct` blocks + 512 B trailing remainder so `dd` exits `0` cleanly without ambiguous `ENOSPC`), falls back automatically to `conv=fsync` + kernel `/sys/block` telemetry if a USB bridge rejects `O_DIRECT` (`EINVAL`), supports `/dev/urandom` and `blkdiscard`, unmounts partitions pre-wipe, and polls non-blockingly via `selectors` for instant cancellation.
- **`aegis/format_engine.py`** — Handles universal kernel partition naming (`partition_path`: `p1` for digit-suffixed devices like `nvme0n1` and `mmcblk0`; `1` for `sdb`), probes installed `mkfs.*` tools at runtime, attaches OS-compatibility labels, validates per-filesystem volume labels, and synchronizes `wipefs` / `parted` / `partprobe` / `udevadm settle` / `mkfs` / `sync`.
- **`aegis/ui/`** — Focused Qt6 widgets (`AegisMainWindow`, `StepperWidget`, `DriveCard`, `MediaProgressWidget`, `SelectPage`, `ConfirmPage`, `WipePage`, `FormatPage`) styled via centralized WCAG 2.1 AA design tokens in `theme.py`.

## 2. Threading & Lifecycle Safety

- Long-running wipe and format operations execute inside dedicated `QThread` workers (`WipeWorker`, `FormatWorker`) communicating with the GUI thread exclusively through Qt signals.
- `AegisMainWindow.closeEvent` intercepts window close during active I/O to prevent orphaned root `dd`/`blkdiscard` subprocesses.
- Defense-in-depth: `assert_drive_wipeable()` enforces safety checks in the engine layer independent of UI locks.
