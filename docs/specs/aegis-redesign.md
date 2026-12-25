# Spec: Aegis Drive Wiper Redesign (v2)

> [!IMPORTANT]
> **Live-Wipe Safety Hold:** No files, git branches, or `venv` packages inside [secure-wiper](file:///home/bjfletc/Antigravity%20Projects/_archive_legacy/Arch%20Linux%20Applications/secure-wiper) will be modified until the currently running `/dev/sdb` SD card wipe completes and you give the green light. Once cleared, this spec and [aegis_redesign_intent.md](file:///home/bjfletc/.gemini/antigravity/brain/cedea8cb-f5a1-452d-ba40-944d99d677e9/aegis_redesign_intent.md) will be committed onto a new feature branch at `docs/specs/aegis-redesign.md` and `docs/intent/aegis-redesign.md`.

---

## Assumptions Made

Before finalizing this spec, I am making the following explicit assumptions — flag any that should change:

1. **Alias & Entrypoint Compatibility:** `~/.bashrc` keeps `alias secure-wiper='sudo "$ANTIGRAVITY_PROJECTS_ROOT/_archive_legacy/Arch Linux Applications/secure-wiper/venv/bin/python" "$ANTIGRAVITY_PROJECTS_ROOT/_archive_legacy/Arch Linux Applications/secure-wiper/secure_wiper.py"'` untouched, so `secure_wiper.py` remains the top-level launcher script inside the existing directory and `venv`.
2. **PySide6 Installation:** `PySide6` (`6.12.1`, Python 3.14 wheel verified available on PyPI) will be installed into the project's `venv` (replacing `customtkinter` as the UI toolkit while keeping `pillow` for asset processing).
3. **Wayland + `sudo` Compatibility:** Because the desktop runs Wayland (`XDG_SESSION_TYPE=wayland`, `DISPLAY=:0`) and `sudo` strips `XDG_RUNTIME_DIR`/`WAYLAND_DISPLAY`, `secure_wiper.py` will automatically default `QT_QPA_PLATFORM=xcb` when launched as root without a readable Wayland socket so the window opens reliably over XWayland.
4. **Wipe Method Default:** Single-pass Zero Fill (`dd if=/dev/zero` with `oflag=direct`) remains the default wipe method, with 1-Pass Random (`/dev/urandom`) and Flash Discard (`blkdiscard`, when hardware-supported) cleanly selectable before confirmation.
5. **NTFS & Filesystem Probing:** `mkfs.ntfs` (from Arch package `ntfs-3g`) is currently not installed on this host (`mkfs.ext4`, `mkfs.exfat`, and `mkfs.vfat` are installed). The app will fully support NTFS formatting (`mkfs.ntfs -Q -L <label>`) once `ntfs-3g` is installed, AND dynamically probe `shutil.which("mkfs.<fs>")` at runtime so any missing tool shows a disabled option with an explicit install hint (`sudo pacman -S ntfs-3g`) instead of failing after wiping. Every filesystem option displays a clear OS-compatibility label (`All OS`, `Windows`, `Linux`, etc.).
6. **Generated Artwork:** Custom monochrome/neutral-shaded illustrations for each of the 5 media types (SD Card, USB Flash, 2.5" SSD, M.2 NVMe, 3.5" HDD) will be generated via Nano Banana (`image-generator`) and checked into `assets/` as transparent 512×512 PNGs so runtime progress coloring/fill looks crisp at any DPI.

---

## 1. Objective

Transform Aegis Drive Wiper from a rough `customtkinter` prototype into a production-quality, trustworthy `PySide6` (Qt6) desktop utility for Arch Linux that eliminates blind wiping, protects host/encrypted drives from catastrophic selection, matches visuals to the physical storage media, and exposes practical wipe & format controls with clean UI craft.

### User Stories & Core Requirements

1. **Safe, Clear Drive Identification:** As the user, I want to see every attached physical drive as a structured card (model, vendor, capacity, interface, serial, partitions, mountpoints, LUKS status, read-only status) with my OS boot drive **hard-locked** and mounted/encrypted drives clearly badged so I can never wipe the wrong disk by mistake.
2. **Hardware-Accurate Progress & Live Telemetry:** As the user, I never want the app to race to `99%` in Linux RAM cache and hang blindly on `fsync`. I want `0% → 100%` to reflect actual bytes written to the physical device, alongside live throughput (`MB/s` or `KiB/s`), bytes written / total, elapsed time, ETA, and an active I/O indicator even on slow SD cards (`~280 KiB/s`).
3. **Media-Aware Progress Artwork:** As the user, I want the centerpiece illustration during wiping to reflect the actual media type (`SD Card`, `USB Flash`, `NVMe SSD`, `SATA SSD`, or `HDD`) and smoothly transition from red to green as real wipe progress advances — with a clean 1-click media-type override when a generic USB card reader hides the SD card identity (e.g., `"Mass Storage Device"`).
4. **Practical Wipe & Format Controls (Uncluttered Defaults):** As the user, I want smart defaults so a routine wipe takes zero extra fiddling, while practical options — wipe method (`Zero Fill`, `Random Data`, `Flash Discard / TRIM`), partition table (`GPT` / `MBR`), filesystem (`exFAT`, `FAT32`, `ext4`, `NTFS`) with clear OS-compatibility labels (`All OS`, `Linux`, `Windows`, `macOS`), validated volume label, and a `"Skip Formatting (Done)"` option for disposal/donation — are cleanly accessible.
5. **Reliable Execution & Safe Cancellation:** As the user, I want partitions unmounted before wiping starts, real subprocess exit-code & error reporting (never falsely showing `"Wipe Complete!"` on error), proper `p1` vs `1` partition naming for `mmcblk*`/`nvme*`/`sd*`, a safe `"Cancel Wipe"` flow, window-close protection during active I/O, and a `"Wipe Another Drive"` finish action.
6. **Frontend UI Craft & Accessibility:** As the user, I want a clean, responsive Qt6 interface with a persistent 4-step progress header, consistent spacing/type hierarchy, WCAG 2.1 AA contrast, legible disabled states, full keyboard navigation, and zero generic "AI aesthetic" clutter.

---

## 2. Tech Stack

| Layer | Technology | Version / Notes |
|---|---|---|
| Language | Python | `3.14.10` (existing `venv`) |
| Desktop UI | `PySide6` (Qt6) | `6.12.1` (installed in `venv`) |
| Imaging | `Pillow` | `12.2.0` (already in `venv`; optional asset prep & tint helpers) |
| Block Discovery | `lsblk -J -b` | `/usr/bin/lsblk` (JSON tree parsing) |
| Telemetry | `/sys/block/<dev>/stat`, `/proc/meminfo` | Kernel-native physical sector write & dirty-page metrics |
| Wipe Backends | `dd`, `blkdiscard`, `wipefs` | `/usr/bin/dd`, `/usr/bin/blkdiscard`, `/usr/bin/wipefs` |
| Partition & Format | `parted`, `partprobe`, `udevadm`, `umount`, `mkfs.*` | Runtime-probed via `shutil.which` |
| Artwork Assets | Static 512×512 transparent PNGs | Generated via Nano Banana (`image-generator`) into `assets/` |
| Testing | `unittest` + `PySide6.QtTest` | Headless via `QT_QPA_PLATFORM=offscreen` |

---

## 3. Commands

All commands execute from `/home/bjfletc/Antigravity Projects/_archive_legacy/Arch Linux Applications/secure-wiper` (after the active wipe finishes and the feature branch is created):

```bash
# Install updated dependencies inside existing venv
./venv/bin/pip install -r requirements.txt

# Run full automated test suite (headless Qt + unit tests)
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m unittest discover -s tests -v

# Launch GUI safely in dry-run mode (no root needed, simulated drives & wipe)
./venv/bin/python secure_wiper.py --dry-run

# Launch real application (identical to existing ~/.bashrc `secure-wiper` alias)
sudo ./venv/bin/python secure_wiper.py

# Git branch workflow (only after /dev/sdb wipe completes)
git checkout -b feat/pyside6-redesign
```

---

## 4. Project Structure

```text
secure-wiper/
├── secure_wiper.py              # Thin CLI/GUI entrypoint (Wayland/XCB guard, --dry-run flag, alias-compatible)
├── requirements.txt             # Pinned dependencies (PySide6, Pillow)
├── README.md                    # Updated usage, features, dry-run, and Arch dependencies
├── TDD.md                       # Updated technical architecture doc
├── docs/
│   ├── intent/
│   │   └── aegis-redesign.md    # Confirmed Statement of Intent
│   └── specs/
│       └── aegis-redesign.md    # This approved specification
├── assets/
│   ├── media_sd_card.png        # 512x512 neutral-shaded SD card illustration (transparent bg)
│   ├── media_usb_flash.png      # 512x512 neutral-shaded USB flash drive illustration
│   ├── media_hdd.png            # 512x512 neutral-shaded HDD illustration
│   ├── media_ssd.png            # 512x512 neutral-shaded 2.5" SATA SSD illustration
│   └── media_nvme.png           # 512x512 neutral-shaded M.2 NVMe SSD illustration
├── aegis/
│   ├── __init__.py
│   ├── models.py                # Dataclasses: DriveInfo, MediaType, SafetyLevel, WipeMethod, FormatOptions, WipeTelemetry
│   ├── discovery.py             # lsblk -J parser, recursive OS/LUKS/mount/RO classification, media-type inference, blkdiscard check
│   ├── telemetry.py             # /sys/block/<dev>/stat reader, rolling EMA throughput, ETA, dirty-buffer tracker
│   ├── wipe_engine.py           # Direct-IO dd (exact full + remainder blocks), fallback, urandom, blkdiscard, unmount, safe cancel
│   ├── format_engine.py         # partition_path() (mmcblk/nvme/sd), parted GPT/MBR, runtime mkfs probe, label validation
│   └── ui/
│       ├── __init__.py
│       ├── theme.py             # Semantic color tokens, typography, spacing scale, Qt QSS stylesheet
│       ├── media_widget.py      # Custom QWidget: renders media PNG with smooth red→amber→green progress fill & ring
│       ├── stepper.py           # Persistent 4-step header (Select → Confirm → Wipe → Format)
│       ├── drive_card.py        # Accessible selectable drive card with metadata, safety badges, media override pill
│       ├── select_page.py       # Step 1: Drive list, refresh (F5), wipe-method selector, safety banners
│       ├── confirm_page.py      # Step 2: Summary card, LUKS/mounted extra guard, typed confirmation phrase, auto-focus
│       ├── wipe_page.py         # Step 3: MediaProgressWidget, linear progress bar, speed/bytes/elapsed/ETA, live status, Cancel
│       ├── format_page.py       # Step 4: Partition scheme (GPT/MBR), filesystem availability, volume label, completion & Wipe Another
│       └── main_window.py       # AegisMainWindow: QStackedWidget, stepper sync, dry-run banner, closeEvent active-I/O guard
└── tests/
    ├── test_discovery.py        # lsblk -J parsing, nested LUKS/root protection, RO detection, media classification
    ├── test_telemetry.py        # /sys/block stat delta math, EMA speed smoothing, ETA edge cases
    ├── test_wipe_engine.py      # Exact block+remainder dd args, O_DIRECT fallback, error propagation, cancel, unmount
    ├── test_format_engine.py    # partition_path (sda/sdb/nvme0n1/mmcblk0), GPT/MBR, mkfs probe, label validation
    └── test_ui_flow.py          # Headless PySide6 QWidget tests: stepper, disabled states, confirmation gate, keyboard nav
```

---

## 5. Code Style & Frontend UI Design Contract

### Python Architecture Conventions
- **Strict UI / Engine Separation:** No `subprocess`, `lsblk`, `dd`, or `/sys/block` calls inside `aegis/ui/`. All OS interaction lives in pure, mockable engine modules (`discovery.py`, `telemetry.py`, `wipe_engine.py`, `format_engine.py`) bridged to Qt via `QThread` / `QObject` signals.
- **Focused Modules (<200 lines target per UI component):** Each screen and reusable widget lives in its own file with typed dataclasses (`@dataclass(frozen=True)` for immutable snapshots).
- **Explicit Error Results:** Engine operations raise typed exceptions (`WipeError`, `FormatError`, `WipeCancelled`) rather than swallowing errors or mutating UI widgets directly.

```python
# Example style: pure, typed, testable partition-path & validation helper
def partition_path(drive_path: str, partition_number: int = 1) -> str:
    """Return the kernel partition device path for any block device.

    Devices ending in a digit (e.g., /dev/nvme0n1, /dev/mmcblk0, /dev/loop0)
    require a 'p' separator; alphabetic devices (/dev/sdb) do not.
    """
    sep = "p" if drive_path[-1].isdigit() else ""
    return f"{drive_path}{sep}{partition_number}"
```

### Frontend UI Engineering Design Contract (`frontend-ui-engineering`)
- **Screen Job & Layout:** Single-task focused utility (`920×680` default, resizable down to `780×580`). Persistent top bar with app title, optional amber `DRY RUN` pill, and 4-stage Stepper (`1 Select` → `2 Confirm` → `3 Wipe` → `4 Format`). Main content area uses a consistent `24px` outer margin and `16px` section spacing — no dead vertical voids.
- **Visual Language (No AI Aesthetic):** Flat, crisp dark utility aesthetic — zero decorative purple/indigo gradients, zero heavy drop shadows, zero overly rounded bubbles (`6px` controls, `10px` cards).
- **Semantic Color Tokens (WCAG 2.1 AA Verified):**
  - Canvas `#121417`, Surface `#1B1F24`, Elevated `#232830`, Border `#2F3640` / Focus `#60A5FA`
  - Text Primary `#F1F5F9` (≥13:1 on Surface), Text Secondary `#94A3B8` (≥5.5:1), Text Muted `#64748B`
  - Primary Action `#2563EB` (hover `#1D4ED8`, text `#FFFFFF`, ≥5.1:1)
  - Destructive Action `#DC2626` (hover `#B91C1C`, text `#FFFFFF`, ≥4.8:1)
  - Success `#22C55E` (text/badges on tinted dark surface `#132A1C`), Warning `#F59E0B` (on `#2A2112`)
  - **Disabled Button Contract:** Background `#252A32`, border `#323944`, text `#6B7280` — clearly inactive, never bright blue with muddy text.
- **Typography:** System UI sans for headings/labels (`H1 20px Bold`, `H2 15px SemiBold`, `Body 13px`, `Caption 12px`) and monospace with tabular digits for device paths (`/dev/sdb`), sizes, speeds, bytes, and timers so live telemetry never jitters horizontally.
- **Non-Color Redundancy & Accessibility:**
  - Every safety status (`Protected`, `LUKS Encrypted`, `Write-Protected`, `Removable`) pairs an icon + explicit text badge + tint.
  - Wipe progress combines: (1) media illustration with smooth red→amber→green visual progression, (2) high-contrast numeric percentage, (3) determinate `QProgressBar` (switching to subtle animated pulse only if waiting on `blkdiscard` or final `fsync`), and (4) 4-metric telemetry strip (`Speed`, `Written / Total`, `Elapsed`, `ETA`).
  - Full keyboard accessibility: visible `2px` focus outline on all controls, logical Tab order, `F5` refresh on Step 1, auto-focus confirmation input on Step 2, `Enter` to submit when valid, `Esc` to go back on Step 2.
- **Required States Handled:** Empty state (no eligible removable drives found, with Refresh CTA), Loading state (scanning drives / unmounting), Error state (inline dismissible/retryable error banner with stderr detail), Cancelled state, and Success state.

---

## 6. Testing Strategy

| Level | Scope | Command / Method |
|---|---|---|
| Unit — Discovery & Safety | `lsblk -J` fixtures covering real Arch host topology (`nvme0n1` LUKS root+boot+swap, `sda` 9.1T LUKS external, `sdb` USB SD reader, `mmcblk0` internal SD, read-only SD card, empty list) | `QT_QPA_PLATFORM=offscreen ./venv/bin/python -m unittest tests/test_discovery.py` |
| Unit — Telemetry | `/sys/block/<dev>/stat` sector delta math, EMA speed calculation, slow-speed (`KiB/s`) formatting, ETA & stall-free heartbeat | `tests/test_telemetry.py` |
| Unit — Wipe Engine | Exact full-block + 512B-remainder `dd` invocation with `oflag=direct`, `EINVAL` fallback + `/sys/block` tracking, `urandom`, `blkdiscard`, unmount-before-wipe, non-zero exit propagation, clean cancel | `tests/test_wipe_engine.py` |
| Unit — Format Engine | `partition_path` (`sdb1`, `nvme0n1p1`, `mmcblk0p1`), GPT vs MBR `parted` args, runtime `mkfs.*` availability probe, per-FS volume label validation & flags | `tests/test_format_engine.py` |
| Headless Qt UI Tests | Full 4-step wizard state machine in `PySide6` (`QTest`): locked OS drive cannot be selected, confirmation phrase & LUKS checkbox gating, disabled button styling, keyboard navigation, closeEvent guard during wipe | `QT_QPA_PLATFORM=offscreen ./venv/bin/python -m unittest tests/test_ui_flow.py` |
| Interactive Dry-Run QA | Launch `./venv/bin/python secure_wiper.py --dry-run` across all 5 media types, verify layout/resize/contrast/animations visually | Manual visual check + screenshots |
| Real Hardware Verification | Run `secure-wiper` from the feature branch on a real test SD card / USB drive; verify accurate live progress, no 99% freeze, clean format, and mountability before merging & pushing to `main` | User-executed real drive test on feature branch |

---

## 7. Boundaries

- **Always do:**
  - Keep `secure_wiper.py` working seamlessly with the existing `secure-wiper` `~/.bashrc` alias.
  - Validate every block-device path against `/dev/` and reject any drive containing system mountpoints (`/`, `/boot`, `/boot/efi`, `/home`, `/usr`, `/var`, `[SWAP]`) at both the UI layer and the engine layer (defense-in-depth).
  - Run the full headless `unittest` suite before committing any slice.
  - Use `--dry-run` for all automated/non-hardware testing.
- **Ask first:**
  - Installing any system Arch package (e.g., `ntfs-3g` if you want NTFS formatting enabled).
  - Modifying `~/.bashrc` or moving the repository out of `_archive_legacy`.
  - Merging the feature branch to `main` or pushing to `origin` (`git@github.com:bjfletc/secure-wiper.git`).
- **Never do:**
  - Touch any file, git branch, or `venv` in `secure-wiper/` while the current `/dev/sdb` SD card wipe is still running.
  - Run destructive `dd`, `blkdiscard`, `parted`, or `mkfs` commands against any real device during development or automated tests.
  - Silently ignore non-zero subprocess exit codes or mark a failed wipe/format as successful.
  - Leave root child processes (`dd` / `blkdiscard`) orphaned on cancel or window close.

---

## 8. Success Criteria

1. **Zero 99% Cache Blindness:** During a real wipe on a USB SD card or flash drive, reported percentage tracks physical bytes written within ±2% (verified via `/sys/block/<dev>/stat`), live speed and ETA update continuously, and there is no multi-hour silent stall at `99%`.
2. **OS & Encrypted Drive Safety:** On this Arch machine, `nvme0n1` (encrypted root/boot/swap) is shown locked and cannot be selected; `sda` (9.1T mounted LUKS HDD with active `dm-crypt` mapping) is **hard-blocked** while open (`LUKS Unlocked — Close/Unmount First`) and cannot be selected or wiped until manually closed.
3. **All 5 Media Illustrations Working:** SD Card, USB Flash, 2.5" SSD, M.2 NVMe, and HDD each render their dedicated custom illustration smoothly transitioning from red to green as wipe progress advances, with a working 1-click media-type override for generic USB card readers.
4. **SD Card (`mmcblk*` and USB `sd*`) & Option Reliability:** Partition naming works for `sd*`, `nvme*n*`, and `mmcblk*`; GPT/MBR, filesystem probe (gracefully disabling missing `mkfs.ntfs`), and validated volume labels all pass unit tests and succeed on real hardware.
5. **Error & Cancel Resilience:** Simulated `dd` I/O errors and write-protected drives halt with a clear error banner (never showing `"Wipe Complete!"`); canceling mid-wipe terminates `dd` cleanly and leaves no orphan process.
6. **UI Quality Gate:** Passes all headless Qt tests, works cleanly under `sudo` on Arch Wayland (XCB fallback), meets WCAG 2.1 AA contrast & keyboard navigation checks, and has zero regressions to `--dry-run`.

---

## 9. Resolved Decisions

1. **Active `dm-crypt` / LUKS external drives:** **Approved — Hard-block while open.** Any drive with an active `type == "crypt"` child mapping (e.g., `/dev/sda` → `encrypted-external-hdd`) is locked in the drive list and rejected by the engine until the user manually unmounts and closes it.
2. **Skip formatting option:** **Approved — Include `"Skip Formatting (Leave Unallocated)"`** as a clean secondary action on Step 4 alongside `"Partition & Format"`.
3. **Filesystem OS-compatibility labels & NTFS:** **Approved.** Display clear OS-preference labels next to every filesystem (`exFAT — Best for All OS: Windows, macOS & Linux`, `FAT32 (vfat) — All OS & Cameras/Embedded`, `ext4 — Best for Linux`, `NTFS — Best for Windows`), support quick-format NTFS (`mkfs.ntfs -Q -L`) cleanly, and keep runtime tool probing with `sudo pacman -S ntfs-3g` guidance until `ntfs-3g` is installed.
