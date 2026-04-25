#### `TDD.md` (Technical Design Document)
```markdown
# Technical Design Document: Aegis Wiper

## 1. Architecture Overview
The application follows a monolithic, multi-frame view architecture extending `customtkinter.CTk`. State transitions are handled by passing callback functions from the main App class to child Frames.

## 2. Dependencies
* **Python 3.x**
* **customtkinter:** Modern UI components.
* **System calls:** `lsblk` (parsing block devices), `dd` (zero-filling), `parted` / `mkfs` (re-partitioning).

## 3. Data Flow & Subprocesses
1. **Enumeration:** Uses `subprocess.run` to pull `lsblk` data, strictly filtering optical drives via minor node exclusions.
2. **Sanitization:** Initiates `dd` in a daemonized `threading.Thread` to prevent blocking the Tkinter `mainloop()`. Progress interpolation relies on `dd status=progress` `stderr` pipe reading.
3. **Restoration:** Utilizes `parted` to enforce a clean GPT partition table, circumventing residual MBR artifacts.

## 4. Security Considerations
* **Dry-Run Default:** `DRY_RUN` constant isolates destructive logic during development.
* **Privilege:** Intentionally avoids Polkit implementations in code; expects environment elevation prior to execution to reduce surface area.

