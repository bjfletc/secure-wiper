# Aegis Drive Wiper

A modern, PySide6 (Qt6) desktop utility for Arch Linux to safely wipe and reformat storage drives (SD cards, USB flash drives, SATA SSDs, M.2 NVMe drives, and HDDs) prior to reuse, donation, or disposal.

## Features

- **Defense-in-Depth Drive Protection:** Parses `lsblk -J` recursively to hard-lock your booted OS drive (`/`, `/boot`, `/home`, `[SWAP]`), unlocked `dm-crypt`/LUKS volumes, and write-protected drives (`ro=1`).
- **Hardware-Accurate Wipe Telemetry:** Uses exact-size Direct I/O (`dd ... oflag=direct`) paired with `/sys/block/<dev>/stat` physical sector tracking and non-blocking `selectors` polling — eliminating the Linux page-cache `99%` freeze and providing live write speed, bytes written, elapsed time, and ETA.
- **Media-Aware Progress Artwork:** Custom monochrome studio illustrations for SD cards, USB flash drives, SATA SSDs, NVMe drives, and HDDs that smoothly sweep from red through amber to emerald green as wiping progresses — plus a 1-click media-type override for generic USB SD card readers.
- **Practical Wipe & Format Controls:**
  - Wipe methods: **Zero Fill (1-Pass)**, **Random Data (1-Pass)**, and **Flash Discard / TRIM (`blkdiscard`)** when hardware-supported.
  - Partition tables: **GPT** and **MBR** with smart defaults per media type and capacity.
  - OS-labeled filesystems: **exFAT** (*All OS*), **FAT32** (*All OS & Devices*), **ext4** (*Linux*), and **NTFS** (*Windows*), with runtime tool probing and validated volume labels.
  - Optional **"Skip Formatting (Done)"** to leave drives blank/unallocated, plus safe mid-wipe cancellation and window-close protection.
- **Safe Dry-Run Mode:** Launch with `--dry-run` (no root required) to test the full 4-step workflow with simulated drives.

## Installation & Usage

### Arch Linux System Dependencies
```bash
sudo pacman -S parted dosfstools exfatprogs e2fsprogs ntfsprogs
```
*(Optional: `ntfsprogs` provides `mkfs.ntfs`; if omitted, NTFS is automatically disabled in the UI with an inline hint.)*

### Python Virtual Environment
```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
```

### Run
```bash
# Dry-run UI testing (no root, zero disk writes)
./venv/bin/python secure_wiper.py --dry-run

# Live execution (requires root privileges)
sudo ./venv/bin/python secure_wiper.py
```

### Automated Tests
```bash
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m unittest discover -s tests -v
```
