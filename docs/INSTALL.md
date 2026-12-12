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

> ✅ **You should see:** no errors, and `ls` shows `install.sh`, `lipcam_stream.py`, `uninstall.sh`, `README.md`, `LICENSE` (and the downloaded `lipcam-frame.tar.gz`).
> If `curl` says *404*, the release isn't published yet, or you typed the link wrong.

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

> ✅ **You should see**, near the end:
> ```
> OK: lipcam_stream 1.8 can run here (...)
> ...
>      Active: active (running)
> Installed. Open "Lip Camera" from the app menu or desktop (or http://127.0.0.1:18080/).
> From your PC/phone:              http://<frame-ip>:18080/
> Baballonia face camera address:  http://<frame-ip>:18080/stream
> Press Start on the page to switch the camera on.
> ```
> Write down the `<frame-ip>` address. You'll need it on the PC.
> You can double-check that it runs **without root** with `systemctl show -p User lipcam-stream`.
> It should print `User=lipcam-stream`.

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

> ✅ **You should see:** VRCFaceTracking lists **Babble** (VRCFT-Babble) under its modules.

---

## Part 4: First run, and what you should see at each step

Follow these in order. Each step says what "working" looks like. If it doesn't look like that, stop
and check [Troubleshooting](TROUBLESHOOTING.md) before going on.

### 4.1 Open the panel

In the headset, open the SteamVR dashboard, press **+** (Launch program) and pick **Lip Camera**.
(In Desktop Mode, use the Lip Camera icon instead.)

> ✅ A floating window titled **HTC Lip Camera** with cards for *Status*, *Camera*, *Address for
> Baballonia*, *Preview* and *Adjust image*.
> - **Program:** 🟢 `running (version 1.8)`
> - **Camera:** ⚪ `off (press Start)`, with the **Start** button enabled
> - **Address for Baballonia:** `http://<frame-ip>:18080/stream`
>
> ❌ **Program: 🔴 "not running"** means the service isn't up. Wait 10 seconds after boot, then see
> Troubleshooting.

### 4.2 Plug in the tracker

> ✅ **Tracker:** 🟢 `detected, USB 2 (480 Mbps)` *(or `USB 3` if you're testing on a PC port)*
>
> ❌ **Tracker: 🔴 "not detected - plug the tracker in"**: cable, adapter or hub problem (see
> [Hardware](HARDWARE.md)).

### 4.3 Press Start

Within a few seconds:

> ✅ **Camera:** 🟢 `streaming, 60 fps`
> ✅ **Preview:** a live **black-and-white infrared** image of your mouth and chin, a little
> fish-eyed. It's grayscale because it's an IR camera, and it works in the dark.
> ✅ **Baballonia:** 🟡 `not connected`. That's normal: Baballonia isn't running yet.
>
> If the image is sideways or mirrored, fix it now under **Adjust image** (Rotate / Mirror).
> Your mouth should look upright (chin at the bottom).
>
> ❌ **Camera: 🟡 "restarting"** over and over, or a red **"Last problem:"** line: see Troubleshooting.
> **"unknown tracker firmware"** means nothing was written to your tracker. Please report it.

### 4.4 Check from the PC

On the PC, open `http://<frame-ip>:18080/` in a web browser.

> ✅ The **same panel**, with the same live preview. That proves the PC can reach the Frame.
>
> ❌ The page won't load: the PC can't reach the Frame (same network? right IP?).

### 4.5 Start the PC apps, in this order

1. **VRChat**, with OSC on.
2. **VRCFaceTracking.** Wait until it shows it's connected.
3. **Baballonia last.** For the **face** camera, paste `http://<frame-ip>:18080/stream` (use the
   panel's **Copy** button) and pick the IP-camera option if it asks.

> ✅ **Baballonia** shows the same IR image of your mouth.
> ✅ Back on the Frame's panel: **Baballonia:** 🟢 `connected (1)`
> ✅ **VRCFaceTracking:** the Babble module is active, and its message rate is **above 0 msgs/s**.
>
> ❌ VRCFaceTracking stuck at **0 msgs/s**: Baballonia was started too early. Restart Baballonia once.

### 4.6 Crop and calibrate in Baballonia

Crop so your **whole mouth and chin** stay in frame even when you open wide. Only a little of the nose
is needed. Then adjust Baballonia's calibration sliders (pencil icon) until relaxed = neutral and
full expressions = 100%.

> ✅ **In VRChat:** your avatar's mouth follows yours. Open, smile, pout, puff your cheeks, stick out
> your tongue. (Your avatar must support face tracking.)

### 4.7 When you're done

Press **Stop** in the panel.

> ✅ **Camera:** ⚪ `off (press Start)`, and the preview shows *"Camera is off"*. The tracker's IR
> light is switched off and its settings are restored.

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
