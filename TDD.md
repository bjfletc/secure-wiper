#### `TDD.md` (Technical Design Document)
```markdown
# Technical Design Document: Aegis Wiper

## 1. Architecture Overview
The application follows a monolithic, multi-frame view architecture extending `customtkinter.CTk`. State transitions are handled by passing callback functions from the main App class to child Frames. The UI utilizes a spacious 800x600 layout heavily inspired by Google Antigravity aesthetics, applying vibrant accent colors for state indication.

## 2. Dependencies
* **Python 3.x**
* **customtkinter:** Modern UI components and typography (Roboto).
* **pillow (PIL):** High-resolution image handling and dynamic RGBA channel tinting for the progress sprite.
* **System calls:** `lsblk` (parsing block devices and byte sizes), `dd` (zero-filling), `parted` / `mkfs` (re-partitioning).

## 3. Data Flow & Subprocesses
1. **Enumeration:** Uses `subprocess.run` to pull `lsblk` data, strictly filtering optical drives via minor node exclusions. Total byte size is queried with `lsblk -b -d` prior to wipe execution to accurately fetch root block device size.
2. **Sanitization:** Initiates `dd` in a daemonized `threading.Thread` to prevent blocking the Tkinter `mainloop()`. Progress relies on parsing the `dd status=progress` `stderr` pipe via regular expressions to extract exact bytes copied, allowing precise UI percentage interpolation.
3. **Restoration:** Utilizes `parted` to enforce a clean GPT partition table, and `mkfs` to format. These system calls are executed within a daemonized `threading.Thread` to maintain GUI responsiveness, implementing delays between operations to allow OS propagation.

## 4. Security Considerations
* **Dry-Run Default:** `DRY_RUN` constant isolates destructive logic during development.
* **Privilege:** Intentionally avoids Polkit implementations in code; expects environment elevation prior to execution to reduce surface area.
```
