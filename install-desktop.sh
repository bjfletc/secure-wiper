#!/usr/bin/env bash
# Install Aegis Drive Wiper desktop entry and icon for GNOME / Freedesktop launchers.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ICON_SRC="${APP_DIR}/assets/aegis_app_icon.png"
ICON_DIR="${HOME}/.local/share/icons/hicolor/256x256/apps"
APPS_DIR="${HOME}/.local/share/applications"
DESKTOP_FILE="${APPS_DIR}/aegis-drive-wiper.desktop"

chmod +x "${APP_DIR}/aegis-launch.sh"

mkdir -p "${ICON_DIR}" "${APPS_DIR}"
if [[ -f "${ICON_SRC}" ]]; then
    cp "${ICON_SRC}" "${ICON_DIR}/aegis-drive-wiper.png"
fi

cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Aegis Drive Wiper
GenericName=Secure Disk Wiper
Comment=Securely wipe, partition, and format storage drives with hardware-accurate progress
Exec="${APP_DIR}/aegis-launch.sh"
Icon=aegis-drive-wiper
Terminal=false
Categories=System;Utility;
Keywords=disk;drive;wipe;erase;sanitize;format;sd;usb;ntfs;exfat;
StartupNotify=true
StartupWMClass=aegis-drive-wiper
EOF

chmod +x "${DESKTOP_FILE}"

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "${HOME}/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APPS_DIR}" >/dev/null 2>&1 || true
fi

echo "Installed Aegis Drive Wiper to GNOME Applications (${DESKTOP_FILE})."
