# Hardware: cables, adapters, USB hub, power and mounts

Everything you need to physically attach the **VIVE Focus 3 / Focus Series facial tracker**
(USB `0bb4:06a1`) to a **Steam Frame**.

> Nothing in this list was designed for this. It's community DIY. The wiring below is the one
> fellica published and the one this project was tested with. Product types are given rather than
> exact models, because nobody has tested many models yet. If you find a hub or adapter that
> works (or doesn't), please open an issue so this list can grow.

---

## Shopping list

| # | Part | What to look for | Needed? |
|---|---|---|---|
| 1 | Facial Tracker for VIVE Focus Series | The Focus 3 / Focus Vision one (USB-C plug), **not** the older square VIVE Pro tracker | yes |
| 2 | USB-C **female-to-female** adapter | Must pass **data**, not just charge. USB 2 speed is enough. | only with a cable/hub |
| 3 | USB-C data cable (C-to-C, or C-to-A to match your hub) | A **data** cable, short (10–30 cm), ideally with a right-angle end | only with a hub |
| 4 | USB-C hub with **PD pass-through** | See the [hub checklist](#choosing-a-usb-hub) | recommended |
| 5 | USB-C PD charger | 45 W minimum, 65 W gives headroom | with the hub |
| 6 | 3D-printed mount (2 parts) | See [Mounts](#3d-printed-mounts) | recommended |
| 7 | M5 × 25 mm pan-head screw + nut | For joining the printed mount parts | with the mount |

---

## How it's wired

The wiring fellica used, and the setup this project was tested with:

```
Facial tracker ─► USB-C F-F adapter ─► USB-C/A data cable ─► USB hub (PD pass-through) ─► Steam Frame rear USB-C
                                                                   ▲
                                                           USB-C PD charger
```

The simple version **also works**: the tracker plugged straight into the Frame with a USB-C cable
or adapter. The catch is that the Frame has **only one USB-C port, and it's also the charging port**.
Plug the tracker in there and you can't charge while you play.

### Why use a hub

- **Charge and track at the same time.** The Frame has one rear USB-C 2.0 port that does both
  charging and data, and it charges at up to 45 W. A hub with PD pass-through gives you a data port
  for the tracker *and* passes charger power through to the Frame.
- **Power for the tracker.** OpenVision's guide says the camera draws **more than 2.5 W**. That's
  right at the limit a plain USB 2.0 port is required to supply (500 mA × 5 V = 2.5 W). A hub fed by a
  charger has power to spare, while the headset's own port is running from its battery.

### The USB 2 part is fine

The Frame's port is USB 2.0. On USB 2 this tracker normally sends nothing usable, and that's exactly
the problem this app fixes ([how](HOW-IT-WORKS.md)). So you **don't** need USB 3 anything. A
USB 3 hub, cable or adapter still works; it'll just run at USB 2 speed.

---

## Choosing a USB hub

What matters (in order):

1. **USB-C upstream plug** that goes into the Frame.
2. A **"PD in" / pass-through charging** USB-C port. The hub's listing should say "PD
   pass-through", "PD charging" or "100W PD".
3. At least one **data** downstream port for the tracker (USB-A or USB-C). Watch out: on many small
   hubs the only USB-C port is **power-only**. If you want to plug the tracker in with a C-to-C
   cable, check that the hub's C port carries **data**. Otherwise use a USB-A port with a C-to-A
   cable.
4. **Small and light.** It hangs off your head. Handheld-console hubs (the kind sold for Steam Deck,
   ROG Ally and similar) are the right shape. Several of them advertise PD pass-through up to
   90–100 W. These are examples of the **type**; no specific model has been tested with this
   project yet.

**Charger:** the Frame charges at up to 45 W, and a hub keeps a little for itself. A **65 W USB-C PD
charger** gives headroom. With a 45 W charger it will still run, but the battery may charge more
slowly.

### Hub gotchas (from fellica and other hub users)

- **Power, data and charging are three separate things.** A hub can pass data and still not charge
  the Frame, and then the battery slowly drains even though it's "plugged in". Check that the
  Frame actually shows it's charging.
- **Recognition can depend on the hub, the cable and even which way round the USB-C plug is.**
  If the tracker isn't detected, flip the USB-C plug and try another cable before giving up.
- **Plugging or unplugging the charger can make the hub briefly drop its USB devices** while power
  is renegotiated. The app restarts the camera by itself when the tracker comes back. To avoid it,
  plug in the charger **before** you start the camera.

---

## USB-C female-to-female adapter

The tracker ends in a **USB-C plug** (it's made to plug straight into a Focus headset). To connect it
to a cable or hub you need a **USB-C female-to-female adapter**.

- Get one that says **data** (USB 2.0 is enough; "USB 3.1/3.2 10Gbps" ones are fine too). Some
  cheap couplers are charge-only and the tracker will never show up.
- The OpenVision guide suggests an **L-shaped (right-angle) USB-C extension** so it fits the
  tracker's position better. Same rule: it must carry data.
- Secure the adapter so its weight doesn't hang on the tracker's plug.

---

## 3D-printed mounts

The mount has two halves that snap together with **GoPro-style prongs**:

| Part | Where | Link |
|---|---|---|
| Steam Frame side | "Facial Tracker for Steam Frame" (Printables) | https://www.printables.com/model/1856332-facial-tracker-for-steam-frame/ |
| Steam Frame side, alternative | "Steam Frame FT Mount w/ Arcturus Vision" (Printables). For people who also run the Arcturus Vision passthrough camera | https://www.printables.com/model/1855280-steam-frame-ft-mount-w-arcturus-vision |
| Tracker side (two-prong holder) | `PART.stl` in ZestyVrc's OpenVision repo | https://github.com/ZestyVrc/OpenVision/blob/main/PART.stl |

Please download from the original pages and follow their licences and print notes. The files are
not copied into this repo.

### How fellica printed and assembled it

- **Printer:** Bambu Lab A1 mini. **Filament:** ordinary PLA, any colour. **Supports:** auto
  supports, removed with thin pliers.
- **Joining:** M5 × 25 mm **pan-head** screw and nut through the GoPro-style prongs. The screw
  length depends on which parts you combine.
- **Don't overtighten,** especially with **countersunk** screws: they can sink into and split the
  printed part.

### Mounting tips

- **Keep the tracker as level as possible.** A tilted tracker gives worse tracking (OpenVision
  guide).
- **Tape works but drifts.** You *can* tape the tracker on. If it shifts, though, tracking gets
  distorted and charging through a jostled connector can become unreliable. A printed mount is
  steadier.
- **Fasten the hub/adapter to the headset** so the cable can't lever on the tracker's plug.
- **Designing your own:** Valve has released CAD files for the Steam Frame, and exterior files are
  available for the Arcturus Vision camera. That's handy if neither mount fits your setup.

---

## Sources

- fellica, *How to plug a VIVE Focus 3 Facial Tracker into a Steam Frame and animate your mouth in
  VRChat wirelessly* (note.com): wiring, hub, mounts, printing, gotchas.
  https://note.com/fellica_vrc/n/n372999b61d8a
- ZestyVrc, OpenVision and its *FOCUS FT GUIDE* PDF: tracker-side mount, power draw, cables,
  levelling. https://github.com/ZestyVrc/OpenVision
- Steam Frame specs (one rear USB-C 2.0 port for charging and data, 45 W charging):
  https://developer.valvesoftware.com/wiki/Steam_Frame
