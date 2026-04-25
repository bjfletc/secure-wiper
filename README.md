# Aegis Secure Drive Wiper

A modern, Python-based graphical application designed for Arch Linux to securely wipe drives prior to donation or disposal. Utilizing `customtkinter` for a dark-mode GUI and system utilities like `dd` and `parted` for data destruction and reallocation.

## Features
* **Failsafe Interface:** Requires explicit typed verification before execution.
* **Live Visual Feedback:** Dynamic drive visualizer transitioning from red to green to indicate wipe progress.
* **Post-Wipe Formatting:** Automatically partitions and formats the sanitized drive to ext4, vfat, or ntfs for the next user.
* **Dry Run Mode:** Safe testing environment enabled by default.

## Usage
*This tool requires root privileges to execute actual wipe operations.*
```bash
sudo venv/bin/python secure_wiper.py
