LIP CAMERA for the Steam Frame  (HTC VIVE facial tracker -> Baballonia on your PC)
==================================================================================

What it is
  A small background program for the Frame plus a "Lip Camera" icon. The icon opens a
  control page with:
    - status lines: program running? tracker detected (USB 2/3)? camera streaming (fps)?
      Baballonia connected?
    - Start / Stop buttons for the camera
    - the address for Baballonia with a Copy button
    - a live preview, setup instructions for Baballonia and troubleshooting
  The same page works from your PC or phone: http://<Frame IP>:18080/

Install (once, in Konsole on the Frame, Desktop Mode)
  1. Put this folder on the Frame as ~/lipcam-frame (install.sh, uninstall.sh,
     lipcam_stream.py, README.txt).
  2. If you never set a password:   passwd
  3. cd ~/lipcam-frame && sudo bash install.sh
     (optional first:  bash install.sh --dry-run   shows what it would do)

Use
  Open "Lip Camera" (app menu or desktop) -> plug in the tracker -> wait for
  "Tracker: detected" -> Start -> copy the address into Baballonia (face camera).
  Stop when you are done. No terminal and no sudo needed any more.

Settings (re-run the installer with them):
  sudo ROTATE=90 bash install.sh       other image rotation (default 270)
  sudo AUTOSTART=1 bash install.sh     camera starts by itself when the tracker is plugged in
  sudo PORT=18081 bash install.sh      other network port (default 18080)

Update to a new version: replace lipcam_stream.py in this folder, run  sudo bash install.sh
Remove:                  sudo bash uninstall.sh
Logs if something is wrong:  journalctl -u lipcam-stream -f

Safety
  On USB 2 the program temporarily changes 9 bytes of the tracker's working memory (never its
  flash) and only if the firmware matches the tested one; they are restored on Stop, and any
  unplug resets them. The page answers only devices on your home network.

Running without root (default since installer v3.2; tested on the Steam Frame 2026-12-03)
  sudo bash install.sh            (old root mode: sudo RUNAS=root bash install.sh)
adds a system user "lipcam-stream", a udev rule (kept across SteamOS updates via
/etc/atomic-update.conf.d/lipcam-stream.conf) that gives only that user's group access to
the tracker's raw USB node (0bb4:06a1); the service then runs with no privileges at all.
RUNAS=root keeps the service as root. Both modes are sandboxed by systemd (read-only
system, no home folders, USB devices only, network only to localhost/private/link-local).
uninstall.sh removes the user, the rule and everything else.

Lip Camera panel in SteamVR (installer v3.3)
  In SteamVR: dashboard -> "+" (Launch program) -> Lip Camera. It opens the control page as its own
  Chromium window (no tabs / address bar), which SteamVR shows as a floating panel. Its small browser
  profile lives in ~/.var/app/org.chromium.Chromium/lipcam-panel (safe to delete).

Adjust image (v1.8)
  The panel's "Adjust image" card: rotate, mirror, zoom with left/right and up/down position,
  brightness and contrast. Changes apply live and are saved (kept after restarts and updates);
  "Reset all" goes back to the install settings. All done in software: the camera itself has no
  zoom or exposure controls. After changing zoom or rotation, check the crop in Baballonia again.
