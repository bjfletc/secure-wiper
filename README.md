# Aegis Drive Wiper

A modern, **PySide6 (Qt6)** desktop utility for Linux — **built and tested on Arch Linux (Wayland & X11)** — to safely wipe, partition, and reformat storage drives (SD cards, USB flash drives, SATA SSDs, M.2 NVMe drives, and HDDs) before reuse, donation, or disposal.

> **Why Aegis?** Standard `dd` wrappers fill Linux's RAM cache, race to `99%`, and appear frozen for hours while flushing slow SD cards. Aegis writes directly to hardware (`oflag=direct`), tracks actual kernel block writes from `/sys/block/<dev>/stat`, hard-locks your OS and unlocked LUKS drives, and visualizes live progress with media-matched artwork.

![Step 3 — Live SD card wipe with hardware-accurate speed, written bytes, elapsed time, and ETA](docs/screenshots/03_wipe_progress.png)

---

## Quick Start (3 Commands)

> Tested on **Arch Linux** (Python 3.14, Wayland + XWayland, Qt 6.12). Requires Python 3.10+ on Linux.

### 1. Clone & install system tools

**Arch Linux (tested):**
```bash
git clone https://github.com/bjfletc/secure-wiper.git && cd secure-wiper && sudo pacman -S --needed python parted util-linux coreutils dosfstools exfatprogs e2fsprogs ntfsprogs xdg-utils
```

<details>
<summary>Debian / Ubuntu or Fedora system package commands</summary>

**Debian / Ubuntu:**
```bash
git clone https://github.com/bjfletc/secure-wiper.git && cd secure-wiper && sudo apt update && sudo apt install -y python3 python3-venv parted util-linux coreutils dosfstools exfatprogs e2fsprogs ntfs-3g xdg-utils libxcb-cursor0
```

**Fedora:**
```bash
git clone https://github.com/bjfletc/secure-wiper.git && cd secure-wiper && sudo dnf install -y python3 parted util-linux coreutils dosfstools exfatprogs e2fsprogs ntfsprogs xdg-utils xcb-util-cursor
```
</details>

### 2. Create the virtual environment & install `PySide6`
```bash
python3 -m venv venv && ./venv/bin/pip install -r requirements.txt
```

### 3. Launch safely in Dry-Run mode (no root, zero disk writes)
```bash
./venv/bin/python secure_wiper.py --dry-run
```

When you are ready to wipe a real drive, launch with `sudo` — or install the **GNOME / Desktop Application Launcher** (adds an app icon and triggers the native Polkit password prompt automatically):
```bash
# Option A: Install into GNOME / desktop app launcher (uses native pkexec password dialog)
./install-desktop.sh

# Option B: Launch from terminal
sudo ./venv/bin/python secure_wiper.py
```

*(Optional shell alias for `~/.bashrc` or `~/.zshrc`:)*
```bash
alias secure-wiper='sudo "/path/to/secure-wiper/venv/bin/python" "/path/to/secure-wiper/secure_wiper.py"'
```

---

## Walkthrough & Screenshots

### 1. Select Drive & Wipe Method
- Automatically detects and **hard-locks** your OS root/boot/home drive (`🏠 OS & Home (/home)`), any open unlocked LUKS volume (`🔒 LUKS Unlocked — Close First`), and write-protected drives (`ro=1`).
- Displays live **used space**, volume labels, serial numbers, and a **`📂 Open Folder`** button on mounted drives so you can double-check contents in your file manager before wiping.
- Includes a 1-click **media-type override** on the selected card (handy when generic USB card readers report as `"Mass Storage Device"`).

![Step 1 — Select Drive with OS/Home protection, used space, Open Folder, and Wipe Method security guidance](docs/screenshots/01_select_drive.png)

### 2. Explicit Confirmation Gate
- Summarizes exact hardware identity, serial number, wipe method, and any active mountpoints that will be unmounted before erasing.
- Requires typing `YES I WANT TO WIPE THIS DRIVE` verbatim to unlock the destructive action (`Enter` confirms when valid; `Esc` goes back).

![Step 2 — Confirmation card with auto-focused verification phrase](docs/screenshots/02_confirm.png)

### 3. Media-Aware Live Wipe Progress
- Custom monochrome studio artwork for **SD Card, USB Flash, SATA SSD, NVMe SSD, and Hard Drive** sweeps smoothly from red to emerald green as physical sectors are wiped.
- Non-blocking telemetry strip reports live **Write Speed**, **Written / Total**, **Elapsed**, and **Remaining ETA** — with safe mid-wipe **Cancel Wipe** and accidental window-close protection.

![Custom media artwork across all 5 storage types](docs/screenshots/05_media_gallery.png)

### 4. Partition & Format (or Skip)
- Smart defaults for **GPT** vs. **MBR** (e.g., MBR + FAT32 for ≤32 GB SD cards/cameras, exFAT for larger portable media, GPT + ext4 for internal drives).
- Clear **OS compatibility labels** next to every filesystem, live **volume label validation**, runtime `mkfs.*` tool probing (disables missing tools with an install hint instead of failing post-wipe), and **"Skip Formatting (Done)"** for blank disposal.

![Step 4 — Partition & Format with GPT/MBR defaults, OS-compatibility labels, and volume label validation](docs/screenshots/04_format.png)

---

## Wipe Methods & Security Levels

| Method | Security / Speed | How It Works |
|---|---|---|
| **Zero Fill (1-Pass)** | **Standard · Recommended** | Overwrites every sector with `/dev/zero` via `oflag=direct` (NIST 800-88 Clear). Ideal for normal reuse or donation. |
| **Random Data (1-Pass)** | **Most Secure** | Overwrites every sector with cryptographic random bytes (`/dev/urandom`). Conceals used-space boundaries and resists forensic inspection. |
| **Flash Discard / TRIM** | **Fastest (Flash Only)** | Issues hardware `blkdiscard` TRIM blocks in seconds on drives whose kernel queue reports `discard_max_bytes > 0` (controller-dependent). |

## Supported Filesystems

| Filesystem | Preferred For | Notes | Required Package (Arch) |
|---|---|---|---|
| **exFAT** | **All OS** (Windows, macOS, Linux) | Best for SD cards & USB drives > 32 GB | `exfatprogs` |
| **FAT32 (`vfat`)** | **All OS & Devices** | Best for cameras, Raspberry Pi & embedded (max 4 GB/file) | `dosfstools` |
| **ext4** | **Linux** | Native Linux journaling & POSIX permissions | `e2fsprogs` |
| **NTFS** | **Windows** | Linux read/write; macOS read-only by default | `ntfsprogs` |

---

## Complete Dependencies

### Python (`requirements.txt`)
- **`PySide6>=6.10,<7`** — Qt6 desktop UI framework (only runtime Python dependency; includes all Qt6 widgets and `QPainter` compositing).

### Linux System Utilities
| Tool(s) | Purpose | Arch Package |
|---|---|---|
| `lsblk`, `blkdiscard`, `wipefs`, `umount` | JSON drive discovery, TRIM, signature cleanup, unmounting | `util-linux` |
| `dd`, `sync` | Direct-I/O sector wiping & final flush | `coreutils` |
| `parted`, `partprobe` | GPT/MBR partition table creation & kernel reload | `parted` |
| `udevadm` | Device node synchronization (`udevadm settle`) | `systemd` |
| `xdg-open` | `"Open Folder"` file manager inspection (drops `sudo` to desktop user) | `xdg-utils` |
| `mkfs.exfat`, `mkfs.vfat`, `mkfs.ext4`, `mkfs.ntfs` | Optional per-filesystem formatters (probed dynamically at runtime) | `exfatprogs`, `dosfstools`, `e2fsprogs`, `ntfsprogs` |

---

## Automated Tests

Run the full unit + headless Qt6 test suite (zero disk writes, works over SSH/CI):
```bash
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m unittest discover -s tests -v
```

## Troubleshooting

- **Launching with `sudo` on Wayland:** `secure_wiper.py` automatically detects when `sudo` drops access to `XDG_RUNTIME_DIR` and switches Qt to `QT_QPA_PLATFORM=xcb` (XWayland). On strict compositors that deny root access to XWayland, run `xhost +si:localuser:root` once in your desktop session before launching with `sudo`.
- **Missing NTFS option:** On Arch Linux, `ntfs-3g` only provides the FUSE mount driver; `mkfs.ntfs` is packaged in `ntfsprogs` (`sudo pacman -S ntfsprogs`).
