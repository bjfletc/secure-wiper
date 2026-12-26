#!/usr/bin/env bash
# Desktop launcher for Aegis Drive Wiper using Polkit (pkexec) for a clean
# native GNOME/desktop authentication dialog while preserving XWayland/X11 display access.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${APP_DIR}/venv/bin/python"
ENTRY_PY="${APP_DIR}/secure_wiper.py"

if [[ ! -x "${PYTHON_BIN}" ]]; then
    echo "Error: Virtual environment not found at ${PYTHON_BIN}" >&2
    exit 1
fi

# Dry-run needs no root elevation
for arg in "$@"; do
    if [[ "${arg}" == "--dry-run" ]]; then
        exec "${PYTHON_BIN}" "${ENTRY_PY}" "$@"
    fi
done

if [[ "${EUID}" -eq 0 ]]; then
    exec "${PYTHON_BIN}" "${ENTRY_PY}" "$@"
fi

DISP="${DISPLAY:-:0}"
XAUTH="${XAUTHORITY:-}"
if [[ -z "${XAUTH}" ]]; then
    RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
    XAUTH="$(ls -t "${RUNTIME_DIR}"/.mutter-Xwaylandauth.* 2>/dev/null | head -n 1 || true)"
fi

if command -v xhost >/dev/null 2>&1 && [[ -n "${DISP}" ]]; then
    xhost +si:localuser:root >/dev/null 2>&1 || true
fi

ENV_ARGS=(
    "DISPLAY=${DISP}"
    "QT_QPA_PLATFORM=xcb"
    "SUDO_USER=${USER}"
)
if [[ -n "${XAUTH}" ]]; then
    ENV_ARGS+=("XAUTHORITY=${XAUTH}")
fi
if [[ -n "${WAYLAND_DISPLAY:-}" ]]; then
    ENV_ARGS+=("WAYLAND_DISPLAY=${WAYLAND_DISPLAY}")
fi

exec pkexec env "${ENV_ARGS[@]}" "${PYTHON_BIN}" "${ENTRY_PY}" "$@"
