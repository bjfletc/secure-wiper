"""Kernel block-device telemetry, rolling EMA throughput, and formatting helpers."""

from __future__ import annotations

import os
import time

from .models import WipeTelemetry

SECTOR_SIZE = 512


def read_block_sectors_written(
    device_name: str,
    sys_root: str = "/sys/block",
) -> int | None:
    """Read cumulative 512-byte sectors written from /sys/block/<dev>/stat."""
    stat_path = os.path.join(sys_root, device_name, "stat")
    try:
        with open(stat_path, "r", encoding="utf-8") as fh:
            fields = fh.read().split()
        if len(fields) >= 7:
            return int(fields[6])
    except (OSError, ValueError):
        return None
    return None


def read_meminfo_dirty_bytes(meminfo_path: str = "/proc/meminfo") -> int:
    """Return total Linux Dirty + Writeback kernel page-cache bytes."""
    total_kb = 0
    try:
        with open(meminfo_path, "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("Dirty:") or line.startswith("Writeback:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        total_kb += int(parts[1])
    except (OSError, ValueError):
        return 0
    return total_kb * 1024


def format_bytes(num_bytes: int | float) -> str:
    """Format byte counts in clean binary/decimal human units."""
    val = max(0.0, float(num_bytes))
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    idx = 0
    while val >= 1024.0 and idx < len(units) - 1:
        val /= 1024.0
        idx += 1
    if idx == 0:
        return f"{int(val)} B"
    if val >= 100:
        return f"{val:.1f} {units[idx]}"
    return f"{val:.2f} {units[idx]}"


def format_speed(bps: float) -> str:
    """Format transfer speed (bytes/sec) with appropriate precision."""
    if bps <= 0:
        return "—"
    return f"{format_bytes(bps)}/s"


def format_duration(seconds: float | None) -> str:
    """Format elapsed or remaining seconds as HH:MM:SS or MM:SS."""
    if seconds is None or seconds < 0:
        return "Calculating..."
    total = int(round(seconds))
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


class TelemetryTracker:
    """Tracks physical wipe progress, rolling EMA speed, ETA, and I/O liveness."""

    def __init__(
        self,
        total_bytes: int,
        start_sectors: int | None = None,
        start_time: float | None = None,
        ema_alpha: float = 0.25,
    ) -> None:
        self.total_bytes = max(1, int(total_bytes))
        self.start_sectors = start_sectors
        self.start_time = start_time if start_time is not None else time.monotonic()
        self.ema_alpha = ema_alpha

        self._last_sample_time = self.start_time
        self._last_bytes = 0
        self._last_progress_time = self.start_time
        self._ema_speed: float = 0.0

    def update(
        self,
        now: float,
        phase: str,
        current_sectors: int | None = None,
        dd_bytes: int | None = None,
        dirty_bytes: int = 0,
        using_direct_io: bool = True,
        indeterminate: bool = False,
    ) -> WipeTelemetry:
        """Compute an updated WipeTelemetry snapshot from latest kernel/dd observations."""
        if self.start_sectors is not None and current_sectors is not None:
            raw_bytes = max(0, (current_sectors - self.start_sectors) * SECTOR_SIZE)
        elif dd_bytes is not None:
            raw_bytes = max(0, dd_bytes)
        else:
            raw_bytes = self._last_bytes

        bytes_written = min(self.total_bytes, raw_bytes)
        elapsed_s = max(0.0, now - self.start_time)

        dt = now - self._last_sample_time
        db = bytes_written - self._last_bytes

        if db > 0:
            self._last_progress_time = now

        if dt >= 0.25 and db > 0:
            inst_speed = db / dt
            if self._ema_speed <= 0:
                self._ema_speed = inst_speed
            else:
                self._ema_speed = (
                    self.ema_alpha * inst_speed + (1.0 - self.ema_alpha) * self._ema_speed
                )
            self._last_sample_time = now
            self._last_bytes = bytes_written
        elif elapsed_s > 0 and bytes_written > 0 and self._ema_speed <= 0:
            self._ema_speed = bytes_written / elapsed_s

        # Blend with overall average when speed hasn't updated in >3s (slow SD card chunks)
        effective_speed = self._ema_speed
        if (now - self._last_progress_time) > 3.0 and elapsed_s > 1.0 and bytes_written > 0:
            overall = bytes_written / elapsed_s
            effective_speed = min(effective_speed, overall) if effective_speed > 0 else overall

        remaining_bytes = max(0, self.total_bytes - bytes_written)
        if indeterminate or effective_speed < 1.0 or elapsed_s < 0.5:
            eta_s: float | None = None
        elif remaining_bytes == 0:
            eta_s = 0.0
        else:
            eta_s = remaining_bytes / effective_speed

        percent = min(100.0, (bytes_written / self.total_bytes) * 100.0)
        active_io = (now - self._last_progress_time) <= 15.0 or indeterminate

        return WipeTelemetry(
            bytes_written=bytes_written,
            total_bytes=self.total_bytes,
            percent=percent,
            speed_bps=effective_speed,
            elapsed_s=elapsed_s,
            eta_s=eta_s,
            phase=phase,
            indeterminate=indeterminate,
            dirty_bytes=dirty_bytes,
            using_direct_io=using_direct_io,
            active_io=active_io,
        )
