# Statement of Intent: Aegis Drive Wiper Redesign

- **Date Confirmed:** 2026-12-25
- **Target Repository Path (post-wipe):** `docs/intent/aegis-redesign.md`

## Confirmed Intent

- **Outcome:** Rebuild Aegis Drive Wiper as a polished, trustworthy `PySide6` (Qt6) desktop app with real hardware-accurate wipe telemetry (no fake 99% page-cache stall), custom generated media artwork (SD card, USB flash, SSD/NVMe, HDD) that visually progresses from red to green, strong safety guards (system/mounted/encrypted-drive protection, unmount-before-wipe, `dd` exit-code checks, and `mmcblk` partition naming), and cleanly exposed practical wipe & format options.
- **User:** Personal workstation use on Arch Linux, launched via the existing `secure-wiper` `sudo` alias in `~/.bashrc`.
- **Why now:** Watching an SD card wipe sit blind at `99%` ("Syncing data to disk...") with zero speed, ETA, or sign-of-life — in a sparse prototype layout with a mismatched HDD graphic — exposed both the UI craft gaps and real-world reliability blind spots.
- **Success:** Picking a drive shows clear hardware identity & safety status; wiping shows true physical progress, live speed, bytes written, elapsed time, ETA, safe cancel, and media-matched artwork smoothly turning green; formatting exposes clean practical defaults (wipe method, GPT/MBR, filesystem, volume label) without clutter; and the whole UI meets clean frontend engineering standards (hierarchy, contrast, focus/keyboard states, proper disabled states).
- **Constraint:** Zero edits or changes to the repository until the currently running `/dev/sdb` SD card wipe finishes; stay self-contained in Python inside the project's `venv` so the `secure-wiper` alias keeps working seamlessly; preserve `--dry-run` safety and automated unit tests; implement and test on a new git branch before merging/pushing to `main` after a real hardware test.
- **Out of scope:** Moving to a web/Electron/Tauri stack, turning Aegis into a general partition manager (like GParted), wiping multiple drives simultaneously, or moving/re-archiving the repository path.
