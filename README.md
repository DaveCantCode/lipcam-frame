# Lip Camera for Steam Frame

Use the **VIVE facial tracker** (the Focus 3 lip/face tracker, "HTC Lip Camera", USB `0bb4:06a1`)
on a **Steam Frame**, and send its image over Wi-Fi to **Baballonia** on your PC
(→ VRCFaceTracking → VRChat).

The Frame only has a USB 2 port. Out of the box this tracker sends nothing usable over USB 2. This
app makes it send the full 640×480 infrared image at **60 fps over USB 2**, and gives you a small
**panel inside SteamVR** to start/stop it, see the live image, adjust it, and copy the address for
Baballonia.

> **Unofficial.** Not made by, affiliated with, or supported by HTC, Valve or OmniVision. It was
> tested on one tracker and one Steam Frame. Use at your own risk (see [Safety](#safety-what-it-does-to-the-tracker)).

> Made by an amateur with AI help (Claude), not by a professional developer or hardware engineer.
> Bug reports and results from other trackers are very welcome.

## Guides

| | |
|---|---|
| **[Installation guide](docs/INSTALL.md)** | Frame app, PC side (Baballonia, VRCFaceTracking), first run |
| **[Hardware](docs/HARDWARE.md)** | Wiring, USB-C female-to-female adapter, USB hub with PD pass-through + charger, 3D-printed mounts |
| **[Troubleshooting](docs/TROUBLESHOOTING.md)** | Tracker not detected, Baballonia shows nothing, hub/charging problems, … |
| **[How it works](docs/HOW-IT-WORKS.md)** | The 9-byte fix, and how it was found ([full notebook](https://claude.ai/artifact/G52thTgKVaJHPK2LXKubjf)) |

---

## What you need

- A Steam Frame (SteamOS) on the same home network as your VRChat PC. **No Steam Machine or Linux PC needed**
  (one was only used as a test bench during development).
- The VIVE facial tracker, plugged into the Frame. To charge while you play, use a USB-C
  female-to-female adapter, a data cable and a USB-C hub with PD pass-through plus a charger.
  To hold it in place, use a 3D-printed mount. See **[Hardware](docs/HARDWARE.md)**.
- On the PC: **Baballonia** and **VRCFaceTracking** with the VRCFT-Babble module.
- About 5 minutes, and Konsole (the terminal app) on the Frame **once**, for the install.

## Install

### Step 1 — make sure your account has a password (one time)

The installer needs `sudo` once (the reason is [below](#why-does-the-install-need-sudo)). `sudo`
asks for **your account's password**. SteamOS accounts have **no password by default**, and
without one `sudo` can't work.

Check in Konsole:

```
passwd -S "$USER"
```

- The second word is **`P`** → you already have a password. Go to step 2.
- It is **`NP`** (no password) → set one now:

  ```
  passwd
  ```

  Type a new password twice (nothing appears on screen while you type; that is normal).
  Remember it: SteamOS asks for it whenever something needs administrator rights.

### Step 2 — download

```
mkdir -p ~/lipcam-frame && cd ~/lipcam-frame
curl -fLO https://github.com/DaveCantCode/lipcam-frame/releases/latest/download/lipcam-frame.tar.gz
tar xzf lipcam-frame.tar.gz --strip-components=1
```

You may want to look at `install.sh` before running it: it is plain text and lists at the top
exactly what it changes. `bash install.sh --dry-run` shows every step without changing anything.

### Step 3 — install

```
sudo bash install.sh
```

Enter your password when asked. The installer checks the system first and stops without
changing anything if something is missing.

### Step 4 — use it

1. Put the headset on. In the SteamVR dashboard press **+** (Launch program) → **Lip Camera**.
   The panel opens.
2. Plug the tracker in, wait for **Tracker: detected**, press **Start**.
3. In Baballonia on your PC, for the **face** camera, enter the address shown in the panel
   (`http://<frame-ip>:18080/stream`). Then crop the image to your mouth in Baballonia.

After the install you never need Konsole or `sudo` again: everything is in the panel.

Not sure it's working? The [installation guide](docs/INSTALL.md#part-4-first-run-and-what-you-should-see-at-each-step)
shows **what you should see at each step**, from the installer's output to the panel's status lights.

**Tip:** give the Frame a fixed IP address in your router ("DHCP reservation"), so the address
in Baballonia never changes.

### Install options

Put them before `bash`, for example `sudo AUTOSTART=1 bash install.sh`:

| Option | Default | Meaning |
|---|---|---|
| `ROTATE` | `270` | Starting rotation (0/90/180/270, clockwise). Can be changed later in the panel. |
| `PORT` | `18080` | Network port of the stream and the panel. |
| `AUTOSTART` | `0` | `1` = the camera starts by itself when the tracker is plugged in. |
| `RUNAS` | `user` | `user` = runs under its own account with no privileges (recommended). `root` = fallback. |

### Update / uninstall

- **Update:** download the new release (step 2) and run `sudo bash install.sh` again. Your
  image settings are kept.
- **Uninstall:** `sudo bash uninstall.sh` in the same folder. It removes everything the
  installer added (list below). The tracker is untouched: nothing is ever stored on it.

---

## Why does the install need sudo?

Short version: **the Frame has no webcam driver, so the app talks to the tracker directly over
USB, and on Linux only root may do that unless a system rule allows it.** The installer adds that
rule — for this one tracker only — and after that the app runs **without** any special rights.

Longer version, with commands you can run to check each point yourself:

1. **The Steam Frame's kernel has no webcam driver (`uvcvideo`).** On a normal Linux PC the tracker
   would appear as a webcam (`/dev/videoN`) that the logged-in user may use, no sudo needed. On the
   Frame it doesn't. Check:

   ```
   modinfo uvcvideo
   ```

   On the Frame this prints `Module uvcvideo not found`. (The `/dev/video*` devices you may see
   belong to the headset's own cameras, not the tracker.)

2. **So the app uses the tracker's raw USB device, and those files belong to root.** Other users can
   only read them, and the app needs to write (to send commands). Check, with the tracker plugged in:

   ```
   lsusb -d 0bb4:06a1
   ls -l /dev/bus/usb/<Bus>/<Device>      # the two numbers from the line above
   ```

   Before the install: `crw-rw-r-- root root` → only root can write.
   After the install: `crw-rw---- root lipcam-stream` → the app's own account can, nobody else new.

3. **SteamOS resets system settings on updates unless they are on a keep-list.** The service file
   and user accounts are kept by default; udev rules are not. So the installer also adds the rule to
   SteamOS's keep-list, or the tracker would stop working after the next SteamOS update. Check:

   ```
   cat /usr/lib/rauc/atomic-update-keep.conf
   ```

   It lists what SteamOS keeps (`/etc/passwd`, `/etc/systemd/system/*.service`, …) and points to
   `/etc/atomic-update.conf.d/` for additions.

**What the installer changes (and nothing else):**

| Path | What |
|---|---|
| `/var/lib/lipcam-stream/` | the program and the panel launcher |
| `/etc/systemd/system/lipcam-stream.service` | the background service |
| system user + group `lipcam-stream` | the account the service runs as (no login, no home) |
| `/etc/udev/rules.d/70-lipcam-stream.rules` | lets that group use **this tracker only** (`0bb4:06a1`) |
| `/etc/atomic-update.conf.d/lipcam-stream.conf` | keeps that rule across SteamOS updates |
| `/var/lib/lipcam-stream-data/` | your image settings (created by the service) |
| `~/.local/share/applications/lipcam.desktop`, `~/Desktop/lipcam.desktop` | the "Lip Camera" launcher |

**Check that the app really runs without root** (after the install):

```
systemctl show -p User lipcam-stream      # User=lipcam-stream
systemctl status lipcam-stream            # running, recent log lines
```

The service is also locked down by systemd: read-only system, no access to home folders, no
devices except USB, and network access only to your local network.

**The control panel has no password.** Anyone on your home network can open it and press
Start/Stop. Only use it on a network you trust, never on public or shared Wi-Fi.

---

## Safety: what it does to the tracker

- The tracker's bridge chip (OmniVision OV580) picks a two-camera, padded image format on USB 2
  that doesn't fit through USB 2. Before starting video, the app changes **9 bytes in the chip's
  RAM** (its format table) to the values the chip itself uses on USB 3. Then the tracker sends the
  same 640×480 8-bit image it sends on USB 3.
- **Nothing is written to the tracker's flash/firmware.** The RAM is reloaded from flash every time
  the tracker is powered on, so unplugging it always resets everything.
- Before writing, the app reads the whole 80-byte table entry and compares it with the known one.
  If your tracker's firmware is different, it **writes nothing** and the panel shows
  "unknown tracker firmware".
- On Stop (or when the service stops) the original bytes are written back and read back to check,
  the infrared LEDs are turned off, and the stream is stopped.

## What has been tested

| Test | Result |
|---|---|
| USB 2, test bench (Steam Machine, SteamOS x86_64; not needed to use this) | 60 fps, full 640×480 frames, 10/10 clean starts, 300 s with 0 dropped frames |
| Steam Frame (SteamOS, ARM64), USB 2 | streams; panel in SteamVR works; Baballonia on the PC receives the stream |
| No-root install (`RUNAS=user`) on the Frame | works |

Tested with one tracker. If yours behaves differently, please open an issue with the message from
the panel (and `journalctl -u lipcam-stream -n 50`).

## Troubleshooting

- **Panel says "not running":** `systemctl status lipcam-stream`. Right after the Frame starts,
  the service needs a few seconds.
- **Tracker not detected:** replug it.
- **"unknown tracker firmware":** your tracker's firmware differs from the tested one. Nothing was
  written to it. Please report it.
- **Baballonia shows nothing:** open `http://<frame-ip>:18080/` in a browser on the PC. If that
  page doesn't load, the PC can't reach the Frame (same network? did the Frame's address change?).
- **Camera stuck / errors:** press Stop, unplug the tracker, plug it in, press Start.
- **Stutter on Wi-Fi:** the stream needs about 20 Mbit/s at 60 fps.
- **Logs:** `journalctl -u lipcam-stream -f`

## Credits

- **fellica** — the note.com article "DIY VIVE Facial Tracker on Steam Frame", which showed that
  320×480 YUY2 at 60 fps over USB 2 is possible by temporarily changing a few bytes via HTC's vendor
  controls, and showed the hub wiring and mounts used here.
  https://note.com/fellica_vrc/n/n372999b61d8a
- **Kirisame Nanoha's Lip_Camera_IP_Server** (https://github.com/Kirisame-Nanoha/Lip_Camera_IP_Server)
  and its fork **OpenVision** by ZestyVrc (https://github.com/ZestyVrc/OpenVision, MIT license):
  the HTC extension-unit command protocol, the tracker-side mount (`PART.stl`) and the cable/power
  notes in its guide.
- The makers of the Steam Frame mounts on Printables:
  [Facial Tracker for Steam Frame](https://www.printables.com/model/1856332-facial-tracker-for-steam-frame/) and
  [Steam Frame FT Mount w/ Arcturus Vision](https://www.printables.com/model/1855280-steam-frame-ft-mount-w-arcturus-vision).
- **Project Babble** for [Baballonia](https://github.com/Project-Babble/Baballonia);
  **benaclejames and contributors** for [VRCFaceTracking](https://github.com/benaclejames/VRCFaceTracking);
  **dfgHiatus** for the VRCFT-Babble module.
- The **VR on Linux** wiki ([Vive Facial Tracker guide](https://vronlinux.org/docs/hardware/trackers/vive-facial-tracker/))
  for the Baballonia/VRCFaceTracking setup and launch order.
- Public **OmniVision OV580** product material and a Leopard Imaging datasheet, which explained the
  chip's single/dual camera modes.
- Investigation, code and docs were done with help from **Claude** (Anthropic).

## License

MIT — see [LICENSE](LICENSE).
