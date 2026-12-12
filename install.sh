#!/bin/bash
# install.sh - install the "Lip Camera" app on SteamOS (Steam Frame). Run ONCE in Konsole:
#
#   cd ~/lipcam-frame && sudo bash install.sh
#
# Options (put them before "bash"):  sudo ROTATE=90 PORT=18080 AUTOSTART=1 bash install.sh
#   ROTATE     image rotation, clockwise (0/90/180/270), default 270 (tested on this tracker);
#              only the starting value / what "Reset all" goes back to: once settings are changed in
#              the panel, the saved ones are used
#   PORT       network port, default 18080
#   AUTOSTART  1 = camera starts by itself when the tracker is plugged in; default 0 = press Start
#   RUNAS      user (default) = service runs as its own system user "lipcam-stream", no privileges;
#                     a udev rule gives that user access to the tracker (0bb4:06a1) only
#              root = service runs as root, locked down by systemd (fallback)
#   bash install.sh --dry-run    only show what would be done (no sudo needed)
#
# What it changes (and nothing else):
#   /var/lib/lipcam-stream/lipcam_stream.py      the program (root-owned copy)
#   /var/lib/lipcam-stream/lipcam-panel          opens the control page as its own app window
#                                                (Chromium app mode; a panel in SteamVR)
#   /etc/systemd/system/lipcam-stream.service    background service, starts with the device
#   /var/lib/lipcam-stream-data/settings.json    image settings made in the panel (made by the
#                                                service itself, via systemd StateDirectory)
#   ~/.local/share/applications/lipcam.desktop   "Lip Camera" in the app menu
#   ~/Desktop/lipcam.desktop                     "Lip Camera" icon on the desktop
# with RUNAS=user (default):
#   system user + group "lipcam-stream"          no login, no home (useradd; kept by updates)
#   /etc/udev/rules.d/70-lipcam-stream.rules     tracker's USB node -> group lipcam-stream, rw
#   /etc/atomic-update.conf.d/lipcam-stream.conf keeps that rule across SteamOS updates
#     (SteamOS resets /etc on updates except a keep-list; the service file, its autostart
#      link and the account files are on the default list, the udev rule is not)
# Either way the service is sandboxed: read-only system, no home folders, no kernel/clock
# changes, only USB devices, network only to localhost / private / link-local addresses.
# After this no sudo is needed:
# the Lip Camera icon opens the control page (Start/Stop, status, address for Baballonia).
# Undo everything: sudo bash uninstall.sh. Re-running install.sh updates program and settings.
set -euo pipefail

NAME=lipcam-stream
DEST=/var/lib/$NAME
UNIT=/etc/systemd/system/$NAME.service
ROTATE="${ROTATE:-270}"
PORT="${PORT:-18080}"
AUTOSTART="${AUTOSTART:-0}"
RUNAS="${RUNAS:-user}"
SVCUSER=lipcam-stream
GECOS="Lip Camera stream service (lipcam install.sh)"
RULES=/etc/udev/rules.d/70-$NAME.rules
KEEP=/etc/atomic-update.conf.d/$NAME.conf
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$HERE/lipcam_stream.py"
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1

run() { if [ $DRY = 1 ]; then echo "[dry-run] $*"; else "$@"; fi; }

[ -f "$SRC" ] || { echo "lipcam_stream.py must be in the same folder as install.sh ($HERE)"; exit 1; }
if [ $DRY = 0 ] && [ "$(id -u)" != 0 ]; then echo "Run it with sudo:  sudo bash install.sh"; exit 1; fi
case "$ROTATE" in 0|90|180|270) ;; *) echo "ROTATE must be 0, 90, 180 or 270"; exit 1 ;; esac
case "$AUTOSTART" in 0|1) ;; *) echo "AUTOSTART must be 0 or 1"; exit 1 ;; esac
case "$RUNAS" in root|user) ;; *) echo "RUNAS must be root or user"; exit 1 ;; esac
[[ "$PORT" =~ ^[0-9]+$ ]] && [ "$PORT" -ge 1 ] && [ "$PORT" -le 65535 ] || { echo "bad PORT"; exit 1; }
command -v systemctl >/dev/null || { echo "systemd not found - this installer is for SteamOS"; exit 1; }

# the desktop user who ran sudo (for the menu entry / desktop icon)
DUSER="${SUDO_USER:-$(id -un)}"
DHOME="$(getent passwd "$DUSER" | cut -d: -f6)"
DGROUP="$(id -gn "$DUSER")"

echo "== checking that this system can run the program"
python3 -B "$SRC" --check || { echo "Nothing was installed."; exit 1; }

echo "== stopping running copies (they restore the camera before exiting)"
if systemctl is-active --quiet "$NAME"; then run systemctl stop "$NAME"; fi
if pgrep -f "lipcam_stream.py" >/dev/null; then
    run pkill -TERM -f "lipcam_stream.py"      # SIGTERM = clean stop, like Ctrl+C
    [ $DRY = 1 ] || sleep 3
fi

echo "== installing the program to $DEST"
run install -d -m 755 "$DEST"
run install -m 644 "$SRC" "$DEST/lipcam_stream.py"

# panel launcher: the control page in its own Chromium window (no tabs / address bar). Started from
# SteamVR's "+" (Launch program) list, the window becomes a floating SteamVR panel.
PANEL_TEXT="$(cat <<'PANEL_EOF'
#!/bin/bash
# Lip Camera panel (made by lipcam install.sh): the control page as its own app window.
URL=http://127.0.0.1:@PORT@/
# give the service a moment if it is still starting (it needs a few seconds after boot)
for i in $(seq 1 20); do (exec 3<>/dev/tcp/127.0.0.1/@PORT@) 2>/dev/null && break; sleep 0.5; done
OPTS=(--app="$URL" --window-size=1280,860 --no-first-run --no-default-browser-check)
if command -v flatpak >/dev/null && flatpak info org.chromium.Chromium >/dev/null 2>&1; then
    # own profile inside Chromium's Flatpak folder, so it opens a separate window/process
    exec flatpak run org.chromium.Chromium "${OPTS[@]}"         --user-data-dir="$HOME/.var/app/org.chromium.Chromium/lipcam-panel"
fi
for b in chromium chromium-browser google-chrome; do
    command -v "$b" >/dev/null && exec "$b" "${OPTS[@]}" --user-data-dir="$HOME/.config/lipcam-panel"
done
exec xdg-open "$URL"      # no Chromium: normal browser
PANEL_EOF
)"
PANEL_TEXT="${PANEL_TEXT//@PORT@/$PORT}
"
if [ $DRY = 1 ]; then echo "[dry-run] write $DEST/lipcam-panel:"; echo "$PANEL_TEXT"; else
    printf '%s' "$PANEL_TEXT" > "$DEST/lipcam-panel"; chmod 755 "$DEST/lipcam-panel"; fi

writefile() {   # writefile PATH TEXT  (root-owned, mode 644)
    if [ $DRY = 1 ]; then echo "[dry-run] write $1:"; echo "$2"; else
        printf '%s' "$2" > "$1"; chmod 644 "$1"; fi
}

USERLINES=""
if [ "$RUNAS" = user ]; then
    echo "== system user $SVCUSER"
    if getent passwd "$SVCUSER" >/dev/null; then
        if [ "$(getent passwd "$SVCUSER" | cut -d: -f5)" != "$GECOS" ]; then
            echo "A user '$SVCUSER' already exists that install.sh did not create - stopping."
            exit 1
        fi
        echo "already exists (made by an earlier install)"
    else
        run useradd --system --user-group --no-create-home --home-dir / \
            --shell /usr/bin/nologin --comment "$GECOS" "$SVCUSER"
    fi
    echo "== giving group $SVCUSER access to the tracker ($RULES)"
    run install -d -m 755 /etc/udev/rules.d
    writefile "$RULES" "# lipcam-stream (install.sh): HTC Lip Camera 0bb4:06a1, raw USB node only
SUBSYSTEM==\"usb\", ENV{DEVTYPE}==\"usb_device\", ATTR{idVendor}==\"0bb4\", ATTR{idProduct}==\"06a1\", MODE=\"0660\", GROUP=\"$SVCUSER\"
"
    echo "== keeping that rule across SteamOS updates ($KEEP)"
    run install -d -m 755 /etc/atomic-update.conf.d
    writefile "$KEEP" "# lipcam-stream (install.sh): keep the tracker's udev rule across SteamOS updates
$RULES
"
    run udevadm control --reload
    run udevadm trigger --action=change --subsystem-match=usb \
        --attr-match=idVendor=0bb4 --attr-match=idProduct=06a1
    USERLINES="User=$SVCUSER
Group=$SVCUSER
"
else
    # switching back from RUNAS=user: remove what that mode added
    for f in "$RULES" "$KEEP"; do
        if [ -f "$f" ] && grep -q "lipcam-stream" "$f"; then run rm -f "$f"; fi
    done
    [ $DRY = 1 ] || udevadm control --reload || true
fi

PAUSED="--paused"; [ "$AUTOSTART" = 1 ] && PAUSED=""
UNIT_TEXT="[Unit]
Description=HTC Lip Camera (VIVE facial tracker) MJPEG stream for Baballonia
After=network.target

[Service]
Type=simple
ExecStart=/usr/bin/env python3 -B $DEST/lipcam_stream.py --service $PAUSED --rotate $ROTATE --port $PORT --settings /var/lib/$NAME-data/settings.json
StateDirectory=$NAME-data
Restart=on-failure
RestartSec=5
KillSignal=SIGTERM
TimeoutStopSec=15
${USERLINES}# sandbox: the program only needs USB (the tracker), sysfs reads and the network
NoNewPrivileges=yes
CapabilityBoundingSet=
AmbientCapabilities=
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
UMask=0077
DevicePolicy=closed
DeviceAllow=char-usb_device rw
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
RestrictSUIDSGID=yes
RestrictNamespaces=yes
RestrictRealtime=yes
LockPersonality=yes
SystemCallArchitectures=native
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
IPAddressDeny=any
IPAddressAllow=localhost link-local 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 fc00::/7

[Install]
WantedBy=multi-user.target
"
echo "== writing $UNIT"
writefile "$UNIT" "$UNIT_TEXT"

echo "== enabling and starting the service"
run systemctl daemon-reload
run systemctl enable --now "$NAME"

DESKTOP_TEXT="[Desktop Entry]
Type=Application
Name=Lip Camera
GenericName=Face tracker stream for Baballonia
Comment=Start/stop the HTC facial tracker stream and show its status
Exec=$DEST/lipcam-panel
Icon=camera-web
Terminal=false
Categories=Utility;
"
echo "== adding \"Lip Camera\" to the app menu and desktop of user $DUSER"
for f in "$DHOME/.local/share/applications/lipcam.desktop" "$DHOME/Desktop/lipcam.desktop"; do
    d="$(dirname "$f")"
    [ -d "$d" ] || { [ "$d" = "$DHOME/Desktop" ] && continue; run install -d -o "$DUSER" -g "$DGROUP" "$d"; }
    if [ $DRY = 1 ]; then echo "[dry-run] write $f"; else
        printf '%s' "$DESKTOP_TEXT" > "$f"; chown "$DUSER:$DGROUP" "$f"; chmod 755 "$f"; fi
done

IP=$(python3 -c 'import socket;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.connect(("10.255.255.255",1));print(s.getsockname()[0])' 2>/dev/null || echo "<this device's IP>")
if [ $DRY = 0 ]; then
    sleep 2
    systemctl --no-pager --lines=5 status "$NAME" || true
fi
echo
echo "Installed. Open \"Lip Camera\" from the app menu or desktop (or http://127.0.0.1:$PORT/)."
echo "From your PC/phone:              http://$IP:$PORT/"
echo "Baballonia face camera address:  http://$IP:$PORT/stream"
[ "$AUTOSTART" = 1 ] && echo "The camera starts by itself when the tracker is plugged in." \
                     || echo "Press Start on the page to switch the camera on."
echo "Logs: journalctl -u $NAME -f     Remove: sudo bash uninstall.sh"
