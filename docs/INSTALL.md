# Installation guide

From a box of parts to your mouth moving in VRChat. It takes about 20 minutes plus print time.

**Overview**

```
Facial tracker ─USB 2─► Steam Frame (lipcam-stream app) ─Wi-Fi, MJPEG─► PC: Baballonia ─► VRCFaceTracking ─OSC─► VRChat
```

**You only need the Steam Frame, the tracker and your VRChat PC: no Steam Machine, no Linux PC.**
The Frame does the camera work. Your **PC** does the actual face tracking (Baballonia), so the PC
and the Frame must be on the **same home network**.

---

## Part 1: Hardware

1. Print the mount and attach the tracker. Keep it **level** under your mouth.
2. Wire it: tracker → USB-C F-F adapter → data cable → PD pass-through hub → Frame rear USB-C, with a
   USB-C charger in the hub. (Or plug the tracker straight into the Frame if you don't need to
   charge.)

Details, part choices and gotchas: **[HARDWARE.md](HARDWARE.md)**.

---

## Part 2: The app on the Steam Frame

All of this is done **once**, in **Desktop Mode** on the Frame, in **Konsole** (the terminal).

### 2.1 Give your account a password (if it doesn't have one)

The installer needs `sudo` once, and `sudo` needs a password. SteamOS accounts have none by default.

```
passwd -S "$USER"
```

- Second word **`P`** → you already have one. Skip ahead.
- **`NP`** → set one now:

  ```
  passwd
  ```

  Nothing shows on screen while you type. That's normal. Don't forget it.

### 2.2 Download

```
mkdir -p ~/lipcam-frame && cd ~/lipcam-frame
curl -fLO https://github.com/DaveCantCode/lipcam-frame/releases/latest/download/lipcam-frame.tar.gz
tar xzf lipcam-frame.tar.gz --strip-components=1
```

### 2.3 (Optional) See what it will do

```
bash install.sh --dry-run
```

This prints every step and changes nothing. `install.sh` is plain text and lists at the top every
file it touches.

### 2.4 Install

```
sudo bash install.sh
```

Enter your password. The installer checks the system first and stops without changing anything if
something is missing. It then:

- copies the program to `/var/lib/lipcam-stream/`,
- creates a no-login system user `lipcam-stream` and a udev rule that lets **only that user** use
  **only this tracker** (`0bb4:06a1`),
- adds that rule to SteamOS's keep-list so it survives SteamOS updates,
- installs a sandboxed background service `lipcam-stream`,
- adds a **Lip Camera** icon to the app menu and desktop.

After this you never need Konsole or `sudo` again.

**Options** (put them before `bash`, e.g. `sudo AUTOSTART=1 bash install.sh`):

| Option | Default | Meaning |
|---|---|---|
| `ROTATE` | `270` | Starting rotation. You can change it later in the panel. |
| `PORT` | `18080` | Port for the stream and panel. (8080 is taken by Steam on the Frame.) |
| `AUTOSTART` | `0` | `1` = camera starts by itself when the tracker is plugged in. |
| `RUNAS` | `user` | `user` = no privileges (recommended). `root` = fallback. |

### 2.5 Give the Frame a fixed IP (recommended)

In your router, set a **DHCP reservation** for the Frame. Otherwise its address can change and
Baballonia loses the stream.

---

## Part 3: The PC side (Windows)

1. Install **VRCFaceTracking** (Steam) and, in its **Module Registry**, install **VRCFT-Babble**.
   Restart VRCFaceTracking.
2. Install **Baballonia** (Steam, or https://github.com/Project-Babble/Baballonia).
3. In **VRChat**, enable OSC (Action Menu → Options → OSC → Enabled). Your avatar needs face tracking
   support.

---

## Part 4: First run

1. Put the headset on. In the SteamVR dashboard press **+** (Launch program) → **Lip Camera**.
   The control panel opens. (In Desktop Mode, use the Lip Camera icon instead.)
2. Wait for **Tracker: detected**, then press **Start**. **Camera** should show
   `streaming, 60 fps`.
3. Check from the PC first: open `http://<frame-ip>:18080/` in a browser on the PC. You should see the
   same panel with a live image. If you don't, see [Troubleshooting](TROUBLESHOOTING.md#baballonia-shows-nothing).
4. On the PC, **start in this order**: VRChat (OSC on) → **VRCFaceTracking** (wait until it's
   connected) → **Baballonia last**.
5. In Baballonia, for the **face** camera, paste the address from the panel's **Copy** button:
   `http://<frame-ip>:18080/stream`. Pick the IP-camera option if it asks.
6. **Crop to your mouth** in Baballonia, and run its calibration.
7. Use **Adjust image** in the panel if needed (rotate, mirror, zoom, brightness, contrast). Those
   settings are saved. After changing rotation or zoom, re-check the crop in Baballonia.
8. When done, press **Stop**. The tracker is restored and switched off.

---

## Updating and uninstalling

- **Update:** repeat 2.2 and run `sudo bash install.sh` again. Your image settings are kept.
- **Uninstall:** `cd ~/lipcam-frame && sudo bash uninstall.sh`. It removes everything the installer
  added. Nothing is ever stored on the tracker.

---

## Security notes (please read)

- The panel **has no password.** Anyone on your network can open it and press Start/Stop. It only
  answers private/local addresses (home network), and the service is network-restricted the same
  way by systemd. **Only use it on a home network you trust**, never on public or shared Wi-Fi.
- The service runs as its own unprivileged user, in a systemd sandbox (read-only system, no home
  folders, USB devices only, local network only).
