#!/usr/bin/env python3
"""Entrypoint for Aegis Drive Wiper (PySide6 v2)."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys


def _configure_qt_environment() -> None:
    """Ensure clean Qt launch under sudo/pkexec on Wayland desktops via XCB fallback."""
    if os.geteuid() == 0 and not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        existing = os.environ.get("QT_LOGGING_RULES", "").strip()
        suppress = "qt.qpa.theme.dbus=false;qt.qpa.theme.gnome=false"
        os.environ["QT_LOGGING_RULES"] = f"{existing};{suppress}" if existing else suppress

    if os.environ.get("QT_QPA_PLATFORM"):
        return
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "")
    wayland = os.environ.get("WAYLAND_DISPLAY", "")
    wayland_socket = os.path.join(runtime_dir, wayland) if (runtime_dir and wayland) else ""
    if os.geteuid() == 0 and (not wayland_socket or not os.path.exists(wayland_socket)):
        if os.environ.get("DISPLAY"):
            os.environ["QT_QPA_PLATFORM"] = "xcb"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="secure-wiper",
        description="Aegis Drive Wiper — Secure disk sanitization and formatting utility.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run with simulated drives and simulated wipe/format progress (no disk writes).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    _configure_qt_environment()

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    from aegis.ui.main_window import AegisMainWindow

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Aegis Drive Wiper")
    app.setDesktopFileName("aegis-drive-wiper")

    icon_path = Path(__file__).resolve().parent / "assets" / "aegis_app_icon.png"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    window = AegisMainWindow(dry_run=args.dry_run)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
