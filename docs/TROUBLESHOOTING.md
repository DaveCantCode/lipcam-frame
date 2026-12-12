# Troubleshooting

Start with the panel (**Lip Camera** icon, or `http://<frame-ip>:18080/`). Its four status lines
(Program, Tracker, Camera, Baballonia) tell you which part is broken. Logs on the Frame:

```
journalctl -u lipcam-stream -n 50       # last 50 lines
journalctl -u lipcam-stream -f          # live
```

---

## Install

**`sudo` asks for a password I never set / says it's wrong**
SteamOS accounts have no password by default. Run `passwd` to set one, then retry.

**"Nothing was installed." right at the start**
The system check failed (Python, 64-bit, or the JPEG library `libturbojpeg`). The line just above it
says which one. On SteamOS all three are normally present.

**"A user 'lipcam-stream' already exists that install.sh did not create"**
Something else made a user with that name. The installer stops instead of touching it. Rename or
remove that user, or install with `RUNAS=root`.

**It stopped working after a SteamOS update**
Re-run `sudo bash install.sh`. The udev rule is on SteamOS's keep-list, but re-running fixes
anything an update reset.

---

## Panel

**Program: "not running"**
`systemctl status lipcam-stream`. Right after the Frame boots, the service needs a few seconds.

**Panel won't open from the SteamVR "+" menu**
Open `http://127.0.0.1:18080/` in a browser on the Frame. If that works, the service is fine and
only the launcher failed. The launcher prefers Chromium (Flatpak) and falls back to your normal
browser.

---

## Tracker

**Tracker: "not detected"**
1. Replug it.
2. **Flip the USB-C plug** (recognition can depend on orientation) and try a different cable.
3. Make sure the F-F adapter and cable are **data** ones, not charge-only. Try plugging the tracker
   straight into the Frame, without the hub, to rule out the hub.
4. On the Frame: `lsusb -d 0bb4:06a1` should print a line. If it doesn't, the Frame can't see the
   tracker at all, so it's a cable, adapter or hub problem.

**Tracker disappears after the Frame goes to sleep**
Sleep can drop USB devices. The app restarts the camera by itself when the tracker comes back. If it
doesn't come back, replug the tracker. If it still doesn't, restart the Frame.

**"unknown tracker firmware"**
Your tracker's firmware differs from the one this was tested on. **Nothing was written to it.**
Please open an issue with the full message from the panel (it includes the table bytes) and the log
lines.

**Camera stuck in "starting" or "restarting", or errors keep repeating**
Press **Stop**, unplug the tracker, plug it back in, press **Start**. A replug fully resets the
tracker: the app only changes its RAM, never its flash.

**Battery drains even though the charger is in the hub**
The hub passes data but isn't passing enough charging power. Check that the Frame says it's charging,
use a stronger charger (65 W), or try another hub. See [HARDWARE.md](HARDWARE.md#choosing-a-usb-hub).

**Camera drops out when I plug/unplug the charger**
Some hubs briefly reset USB while renegotiating power. Plug the charger in **before** starting the
camera. The app restarts the camera by itself afterwards anyway.

---

## Baballonia and VRChat

<a id="baballonia-shows-nothing"></a>
**Baballonia shows nothing**
1. On the PC, open `http://<frame-ip>:18080/` in a browser.
   - **Page doesn't load:** the PC can't reach the Frame. Same network? Did the Frame's IP change
     (set a DHCP reservation)? Some routers isolate Wi-Fi clients ("AP/client isolation"); turn
     that off for your home network.
   - **Page loads, image shows:** the stream is fine, so check the address in Baballonia. It must end
     in **`/stream`**.
2. Is the panel's **Camera** line green and at ~60 fps? If not, press **Start**.

**Baballonia gets the image but VRCFaceTracking shows 0 msgs/s / avatar doesn't move**
Launch order matters: **VRChat (OSC on) → VRCFaceTracking → Baballonia last.** If Baballonia
started first, restart Baballonia once. Also check that the VRCFT-Babble module is installed and
active, and that your avatar supports face tracking.

**Tracking is poor or jittery**
- **Re-crop** in Baballonia so your whole mouth stays in frame when you open it wide.
- Check that the tracker is **level** and hasn't shifted. Tape drifts, a printed mount doesn't.
- Recalibrate in Baballonia.
- After changing **rotation or zoom** in the panel, redo the crop.

**Image is sideways or mirrored**
Use **Adjust image** → Rotate / Mirror in the panel. It's saved. (`ROTATE` at install time is only
the starting value.)

**Stutter / lag**
The stream is about **20 Mbit/s at 60 fps**. Use 5 GHz Wi-Fi and stay near the router. (The program
has an `--fps` option to send fewer frames, but the installer doesn't expose it yet.)

**Eye tracking breaks once Baballonia is running**
If you use another app for eyes (for example **frameeyeosc** for the Frame's own eye tracking),
Baballonia can override the eye data. That happened here too, and the fallback was the native eye
tracking. Set Baballonia up for the **face camera only**. If you find a clean fix, please share it in
an issue.

---

## Still stuck?

Open an issue with:
- what the panel's four status lines say,
- `journalctl -u lipcam-stream -n 50`,
- `lsusb -d 0bb4:06a1`,
- your hub, adapter and cable (brand/model if you know it).
