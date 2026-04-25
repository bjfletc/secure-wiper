# Aegis Secure Drive Wiper

A modern, Python-based graphical application designed for Arch Linux to securely wipe drives prior to donation or disposal. Utilizing `customtkinter` and `pillow` for a sleek, dark-mode Google Antigravity-styled GUI, alongside system utilities like `dd` and `parted` for data destruction and reallocation.

## Features
* **Failsafe Interface:** Requires explicit typed verification before execution.
* **Modern Aesthetic:** A sleek 800x600 interface utilizing Roboto typography and vibrant Google Antigravity accent colors.
* **Live Visual Feedback:** A high-resolution hard drive sprite that dynamically transitions its tint from red to green to indicate true wipe progress.
* **Robust Disk Handling:** Gracefully handles kernel/udev "device busy" locks by utilizing `partprobe` and `udevadm settle` before partitioning and formatting.
* **Real-Time Wiping Progress:** Parses unbuffered, raw carriage return binary output from `dd` to ensure progress reporting is perfectly in sync with the actual wipe state.
* **Post-Wipe Formatting:** Automatically partitions and formats the sanitized drive to ext4, vfat, exfat, or ntfs for the next user.
* **Dry Run Mode:** Safe testing environment enabled by default.

## Usage
*This tool requires root privileges to execute actual wipe operations.*
```bash
sudo venv/bin/python secure_wiper.py
```
