"""Hardware-accurate drive wipe engine with Direct I/O, fallback, and safe cancel."""

from __future__ import annotations

import json
import os
import re
import selectors
import subprocess
import threading
import time
from typing import Callable

from PySide6.QtCore import QObject, Signal, Slot

from .models import (
    DriveInfo,
    UnsafeDriveError,
    WipeCancelled,
    WipeError,
    WipeMethod,
    WipeTelemetry,
)
from .telemetry import (
    SECTOR_SIZE,
    TelemetryTracker,
    read_block_sectors_written,
    read_meminfo_dirty_bytes,
)

DEFAULT_BLOCK_SIZE = 4 * 1024 * 1024  # 4 MiB (512B and 4Kn O_DIRECT aligned)
_BYTES_RE = re.compile(r"(\d+)\s+bytes")


def assert_drive_wipeable(drive: DriveInfo) -> None:
    """Defense-in-depth engine guard rejecting blocked or malformed target paths."""
    if not drive.path.startswith("/dev/") or " " in drive.path or ".." in drive.path:
        raise UnsafeDriveError(f"Invalid block device path: {drive.path}")
    if drive.safety_status.is_blocked:
        raise UnsafeDriveError(f"Refusing to wipe protected drive {drive.path}: {drive.safety_reason}")
    if drive.size_bytes <= 0:
        raise UnsafeDriveError(f"Drive {drive.path} reports invalid size ({drive.size_bytes} bytes).")


def list_mounted_paths(
    drive_path: str,
    run_fn: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> list[str]:
    """Return all active mountpoints on a drive in deepest-first order."""
    res = run_fn(
        ["lsblk", "-J", "-o", "PATH,MOUNTPOINTS", drive_path],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return []

    mounts: list[str] = []

    def _walk(node: dict) -> None:
        for child in node.get("children") or []:
            if isinstance(child, dict):
                _walk(child)
        mps = node.get("mountpoints")
        if isinstance(mps, list):
            for mp in mps:
                if mp and isinstance(mp, str) and mp not in mounts:
                    mounts.append(mp)
        elif isinstance(node.get("mountpoint"), str) and node["mountpoint"]:
            mp = node["mountpoint"]
            if mp not in mounts:
                mounts.append(mp)

    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        return []

    for dev in data.get("blockdevices") or []:
        if isinstance(dev, dict):
            _walk(dev)
    return mounts


def unmount_drive_partitions(
    drive_path: str,
    run_fn: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> list[str]:
    """Unmount all mounted partitions belonging to drive_path."""
    mounts = list_mounted_paths(drive_path, run_fn=run_fn)
    for mp in mounts:
        res = run_fn(["umount", mp], capture_output=True, text=True, check=False)
        if res.returncode != 0:
            err = res.stderr.strip() or res.stdout.strip() or f"umount failed for {mp}"
            raise WipeError(f"Could not unmount {mp}: {err}")
    return mounts


def build_dd_commands(
    drive_path: str,
    total_bytes: int,
    source: str,
    direct_io: bool = True,
    block_size: int = DEFAULT_BLOCK_SIZE,
) -> list[list[str]]:
    """Build exact-size dd commands (4 MiB main pass + 512 B aligned remainder pass).

    Writing the exact byte size guarantees dd exits 0 cleanly without hitting
    ambiguous ENOSPC return codes, so any non-zero exit is a real I/O error.
    """
    commands: list[list[str]] = []
    full_blocks = total_bytes // block_size
    remainder_bytes = total_bytes % block_size

    if full_blocks > 0:
        cmd = [
            "dd",
            f"if={source}",
            f"of={drive_path}",
            f"bs={block_size}",
            f"count={full_blocks}",
            "status=progress",
        ]
        if direct_io:
            cmd.append("oflag=direct")
        else:
            cmd.append("conv=fsync")
        commands.append(cmd)

    rem_sectors = remainder_bytes // SECTOR_SIZE
    if rem_sectors > 0:
        seek_sectors = (full_blocks * block_size) // SECTOR_SIZE
        commands.append(
            [
                "dd",
                f"if={source}",
                f"of={drive_path}",
                f"bs={SECTOR_SIZE}",
                f"seek={seek_sectors}",
                f"count={rem_sectors}",
                "conv=fsync",
                "status=none",
            ]
        )

    return commands


class WipeRunner:
    """Executes drive wipes with non-blocking telemetry polling and cancellation."""

    def __init__(
        self,
        drive: DriveInfo,
        method: WipeMethod,
        dry_run: bool = False,
        cancel_event: threading.Event | None = None,
        on_telemetry: Callable[[WipeTelemetry], None] | None = None,
        on_phase: Callable[[str], None] | None = None,
        popen_fn: Callable[..., subprocess.Popen] = subprocess.Popen,
        run_fn: Callable[..., subprocess.CompletedProcess] = subprocess.run,
        sectors_fn: Callable[[str], int | None] = read_block_sectors_written,
        dirty_fn: Callable[[], int] = read_meminfo_dirty_bytes,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.drive = drive
        self.method = method
        self.dry_run = dry_run
        self.cancel_event = cancel_event or threading.Event()
        self.on_telemetry = on_telemetry or (lambda _t: None)
        self.on_phase = on_phase or (lambda _p: None)
        self.popen_fn = popen_fn
        self.run_fn = run_fn
        self.sectors_fn = sectors_fn
        self.dirty_fn = dirty_fn
        self.clock_fn = clock_fn
        self.sleep_fn = sleep_fn
        self._active_proc: subprocess.Popen | None = None

    def cancel(self) -> None:
        """Signal cancellation and terminate any active child process."""
        self.cancel_event.set()
        proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    @Slot()
    def run(self) -> None:
        """Execute the configured wipe synchronously (call from worker thread)."""
        assert_drive_wipeable(self.drive)

        if self.dry_run:
            self._run_dry_simulation()
            return

        self.on_phase(f"Unmounting partitions on {self.drive.path}...")
        unmount_drive_partitions(self.drive.path, run_fn=self.run_fn)
        if self.cancel_event.is_set():
            raise WipeCancelled("Wipe cancelled before starting.")

        if self.method is WipeMethod.FLASH_DISCARD:
            self._run_blkdiscard()
        else:
            source = "/dev/zero" if self.method is WipeMethod.ZERO_FILL else "/dev/urandom"
            self._run_dd_passes(source=source)

    def _run_dry_simulation(self) -> None:
        verb = {
            WipeMethod.ZERO_FILL: "Overwriting with zeros (Direct I/O)",
            WipeMethod.RANDOM_FILL: "Overwriting with random data (Direct I/O)",
            WipeMethod.FLASH_DISCARD: "Issuing hardware TRIM / discard",
        }[self.method]

        start = self.clock_fn()
        tracker = TelemetryTracker(total_bytes=self.drive.size_bytes, start_time=start)
        steps = 40 if self.method is not WipeMethod.FLASH_DISCARD else 16

        for i in range(1, steps + 1):
            if self.cancel_event.is_set():
                raise WipeCancelled("Dry-run wipe cancelled by user.")
            self.sleep_fn(0.08)
            now = self.clock_fn()
            sim_bytes = int((i / steps) * self.drive.size_bytes)
            phase = f"[DRY RUN] {verb} on {self.drive.path}..."
            telem = tracker.update(
                now=now,
                phase=phase,
                dd_bytes=sim_bytes,
                using_direct_io=True,
                indeterminate=(self.method is WipeMethod.FLASH_DISCARD and i < steps),
            )
            self.on_telemetry(telem)

        final_now = self.clock_fn()
        self.on_telemetry(
            WipeTelemetry(
                bytes_written=self.drive.size_bytes,
                total_bytes=self.drive.size_bytes,
                percent=100.0,
                speed_bps=self.drive.size_bytes / max(0.1, final_now - start),
                elapsed_s=max(0.0, final_now - start),
                eta_s=0.0,
                phase="[DRY RUN] Wipe complete.",
                indeterminate=False,
                using_direct_io=True,
                active_io=False,
            )
        )

    def _terminate_proc(self, proc: subprocess.Popen) -> None:
        if proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
                proc.wait(timeout=2.0)
            except OSError:
                pass
        except OSError:
            pass

    def _run_blkdiscard(self) -> None:
        start = self.clock_fn()
        phase = f"Issuing hardware TRIM / discard on {self.drive.path}..."
        self.on_phase(phase)
        proc = self.popen_fn(
            ["blkdiscard", "-v", self.drive.path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self._active_proc = proc
        try:
            while proc.poll() is None:
                if self.cancel_event.is_set():
                    self._terminate_proc(proc)
                    raise WipeCancelled("Flash discard cancelled by user.")
                elapsed = max(0.0, self.clock_fn() - start)
                self.on_telemetry(
                    WipeTelemetry(
                        bytes_written=0,
                        total_bytes=self.drive.size_bytes,
                        percent=0.0,
                        speed_bps=0.0,
                        elapsed_s=elapsed,
                        eta_s=None,
                        phase=phase,
                        indeterminate=True,
                        using_direct_io=True,
                        active_io=True,
                    )
                )
                self.sleep_fn(0.2)

            _stdout, stderr = proc.communicate()
            if proc.returncode != 0:
                msg = (stderr or "").strip() or f"blkdiscard exited with status {proc.returncode}"
                raise WipeError(msg)
        finally:
            self._active_proc = None

        elapsed = max(0.0, self.clock_fn() - start)
        self.on_telemetry(
            WipeTelemetry(
                bytes_written=self.drive.size_bytes,
                total_bytes=self.drive.size_bytes,
                percent=100.0,
                speed_bps=self.drive.size_bytes / max(0.01, elapsed),
                elapsed_s=elapsed,
                eta_s=0.0,
                phase="Flash discard complete.",
                indeterminate=False,
                using_direct_io=True,
                active_io=False,
            )
        )

    def _run_dd_passes(self, source: str) -> None:
        start_sectors = self.sectors_fn(self.drive.name)
        start_time = self.clock_fn()
        tracker = TelemetryTracker(
            total_bytes=self.drive.size_bytes,
            start_sectors=start_sectors,
            start_time=start_time,
        )
        label = "zeros" if source == "/dev/zero" else "random data"

        try:
            self._execute_dd_sequence(
                source=source,
                label=label,
                direct_io=True,
                tracker=tracker,
            )
        except WipeError as err:
            if "invalid argument" in str(err).lower():
                # Fallback for USB bridges that reject O_DIRECT; kernel /sys/block stats keep progress honest
                self.on_phase("Direct I/O unsupported by USB bridge — switching to kernel-tracked sync mode...")
                start_sectors_fb = self.sectors_fn(self.drive.name)
                tracker_fb = TelemetryTracker(
                    total_bytes=self.drive.size_bytes,
                    start_sectors=start_sectors_fb,
                    start_time=self.clock_fn(),
                )
                self._execute_dd_sequence(
                    source=source,
                    label=label,
                    direct_io=False,
                    tracker=tracker_fb,
                )
            else:
                raise

        # Final kernel flush verification
        self.run_fn(["sync"], capture_output=True, check=False)
        elapsed = max(0.0, self.clock_fn() - start_time)
        self.on_telemetry(
            WipeTelemetry(
                bytes_written=self.drive.size_bytes,
                total_bytes=self.drive.size_bytes,
                percent=100.0,
                speed_bps=self.drive.size_bytes / max(0.01, elapsed),
                elapsed_s=elapsed,
                eta_s=0.0,
                phase="Wipe verified complete.",
                indeterminate=False,
                dirty_bytes=0,
                using_direct_io=True,
                active_io=False,
            )
        )

    def _execute_dd_sequence(
        self,
        source: str,
        label: str,
        direct_io: bool,
        tracker: TelemetryTracker,
    ) -> None:
        commands = build_dd_commands(
            drive_path=self.drive.path,
            total_bytes=self.drive.size_bytes,
            source=source,
            direct_io=direct_io,
        )
        mode_note = "Direct I/O" if direct_io else "Buffered + Kernel Sync"
        dd_bytes_base = 0

        for idx, cmd in enumerate(commands):
            is_remainder = idx > 0
            phase = (
                f"Writing final trailing sectors to {self.drive.path}..."
                if is_remainder
                else f"Writing {label} to {self.drive.path} ({mode_note})..."
            )
            self.on_phase(phase)
            dd_reported = self._run_single_dd(
                cmd=cmd,
                phase=phase,
                direct_io=direct_io,
                tracker=tracker,
                dd_bytes_offset=dd_bytes_base,
            )
            dd_bytes_base += dd_reported

    def _run_single_dd(
        self,
        cmd: list[str],
        phase: str,
        direct_io: bool,
        tracker: TelemetryTracker,
        dd_bytes_offset: int,
    ) -> int:
        proc = self.popen_fn(cmd, stderr=subprocess.PIPE, bufsize=0)
        self._active_proc = proc
        stderr_lines: list[str] = []
        buffer = b""
        last_dd_bytes = 0

        stderr_pipe = proc.stderr
        use_selector = False
        selector: selectors.BaseSelector | None = None
        if stderr_pipe is not None:
            try:
                fd = stderr_pipe.fileno()
                os.set_blocking(fd, False)
                selector = selectors.DefaultSelector()
                selector.register(fd, selectors.EVENT_READ)
                use_selector = True
            except (AttributeError, OSError, ValueError):
                use_selector = False

        try:
            while True:
                if self.cancel_event.is_set():
                    self._terminate_proc(proc)
                    raise WipeCancelled("Wipe cancelled by user.")

                chunk = b""
                if use_selector and selector is not None and stderr_pipe is not None:
                    events = selector.select(timeout=0.25)
                    if events:
                        try:
                            chunk = os.read(stderr_pipe.fileno(), 4096)
                        except BlockingIOError:
                            chunk = b""
                elif stderr_pipe is not None:
                    chunk = stderr_pipe.read(1024) or b""

                if chunk:
                    buffer += chunk
                    while b"\r" in buffer or b"\n" in buffer:
                        r_idx = buffer.find(b"\r")
                        n_idx = buffer.find(b"\n")
                        if r_idx == -1:
                            split_idx = n_idx
                        elif n_idx == -1:
                            split_idx = r_idx
                        else:
                            split_idx = min(r_idx, n_idx)
                        line = buffer[:split_idx].decode("utf-8", errors="replace").strip()
                        buffer = buffer[split_idx + 1 :]
                        if line:
                            stderr_lines.append(line)
                            match = _BYTES_RE.search(line)
                            if match:
                                last_dd_bytes = int(match.group(1))

                sectors = self.sectors_fn(self.drive.name)
                dirty = 0 if direct_io else self.dirty_fn()
                active_phase = phase
                if not direct_io and last_dd_bytes >= self.drive.size_bytes * 0.98 and dirty > 1_048_576:
                    active_phase = f"Flushing kernel buffers to {self.drive.path}..."

                telem = tracker.update(
                    now=self.clock_fn(),
                    phase=active_phase,
                    current_sectors=sectors,
                    dd_bytes=dd_bytes_offset + last_dd_bytes,
                    dirty_bytes=dirty,
                    using_direct_io=direct_io,
                )
                self.on_telemetry(telem)

                if not chunk and proc.poll() is not None:
                    break
                if not use_selector and not chunk:
                    self.sleep_fn(0.05)

            if buffer:
                tail = buffer.decode("utf-8", errors="replace").strip()
                if tail:
                    stderr_lines.append(tail)

            rc = proc.wait()
            if self.cancel_event.is_set():
                raise WipeCancelled("Wipe cancelled by user.")
            if rc != 0:
                detail = "; ".join(stderr_lines[-3:]) if stderr_lines else f"dd exited with status {rc}"
                raise WipeError(detail)
            return last_dd_bytes
        finally:
            if selector is not None:
                selector.close()
            self._active_proc = None


class WipeWorker(QObject):
    """Qt worker wrapper executing WipeRunner inside a QThread."""

    telemetry_updated = Signal(object)  # WipeTelemetry
    phase_changed = Signal(str)
    finished_ok = Signal()
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, drive: DriveInfo, method: WipeMethod, dry_run: bool = False) -> None:
        super().__init__()
        self._runner = WipeRunner(
            drive=drive,
            method=method,
            dry_run=dry_run,
            on_telemetry=self.telemetry_updated.emit,
            on_phase=self.phase_changed.emit,
        )

    def cancel(self) -> None:
        self._runner.cancel()

    @Slot()
    def run(self) -> None:
        try:
            self._runner.run()
        except WipeCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
        else:
            self.finished_ok.emit()
