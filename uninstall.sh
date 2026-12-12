#!/bin/bash
# uninstall.sh - remove the Lip Camera app installed by install.sh.
#   sudo bash uninstall.sh          bash uninstall.sh --dry-run   (only show what would be done)
# Stopping the service restores the camera and switches it off first (SIGTERM = clean stop).
set -euo pipefail

NAME=lipcam-stream
DEST=/var/lib/$NAME
UNIT=/etc/systemd/system/$NAME.service
SVCUSER=lipcam-stream
GECOS="Lip Camera stream service (lipcam install.sh)"
RULES=/etc/udev/rules.d/70-$NAME.rules
KEEP=/etc/atomic-update.conf.d/$NAME.conf
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1
run() { if [ $DRY = 1 ]; then echo "[dry-run] $*"; else "$@"; fi; }
if [ $DRY = 0 ] && [ "$(id -u)" != 0 ]; then echo "Run it with sudo:  sudo bash uninstall.sh"; exit 1; fi
DUSER="${SUDO_USER:-$(id -un)}"
DHOME="$(getent passwd "$DUSER" | cut -d: -f6)"

if [ -f "$UNIT" ]; then
    run systemctl disable --now "$NAME" || true
    run rm -f "$UNIT"
fi
run systemctl daemon-reload
# RUNAS=user extras (only our own files, recognised by their content)
if [ -f "$RULES" ] && grep -q "lipcam-stream" "$RULES"; then
    run rm -f "$RULES"
    run udevadm control --reload
fi
if [ -f "$KEEP" ] && grep -q "lipcam-stream" "$KEEP"; then run rm -f "$KEEP"; fi
# the account only if install.sh made it (recognised by its comment field)
if [ "$(getent passwd "$SVCUSER" | cut -d: -f5)" = "$GECOS" ]; then
    run userdel "$SVCUSER"
    if getent group "$SVCUSER" >/dev/null; then run groupdel "$SVCUSER" || true; fi
fi
[ -f "$DEST/lipcam_stream.py" ] && run rm -f "$DEST/lipcam_stream.py"
[ -f "$DEST/lipcam-panel" ] && run rm -f "$DEST/lipcam-panel"
# saved image settings (folder made by systemd for the service)
DATA=/var/lib/$NAME-data
[ -f "$DATA/settings.json" ] && run rm -f "$DATA/settings.json"
[ -f "$DATA/settings.json.tmp" ] && run rm -f "$DATA/settings.json.tmp"
[ -d "$DATA" ] && { run rmdir "$DATA" 2>/dev/null || true; }
[ -d "$DEST" ] && { run rmdir "$DEST" 2>/dev/null || true; }
for f in "$DHOME/.local/share/applications/lipcam.desktop" "$DHOME/Desktop/lipcam.desktop"; do
    # only remove our own launcher (it names the lipcam port page)
    if [ -f "$f" ] && grep -q "^Name=Lip Camera$" "$f"; then run rm -f "$f"; fi
done
echo "Lip Camera removed (the files in this folder are kept)."
