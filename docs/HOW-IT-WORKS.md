# How it works

The short version of how the VIVE Focus 3 facial tracker was made to stream 640×480 at 60 fps over
**USB 2**. The full lab-notebook write-up, with all 41 experiments, is here:
**https://claude.ai/artifact/G52thTgKVaJHPK2LXKubjf**

---

## The problem

The Steam Frame has one USB 2.0 port. On **USB 3** the tracker sends a 640×480 8-bit infrared image
at 60 fps (it reports it as "320×480 YUY2": two gray pixels per YUY2 pixel). On **USB 2** it sent one
burst of 100–200 KB and then nothing.

fellica had already shown on note.com that it can work on a Steam Frame by "temporarily changing
16 bytes via HTC vendor controls: 12 for format/packing/dimensions + 4 for sensor timing". They
didn't say which bytes. This project set out to find them.

## What we found

1. **USB 2 frames were double size.** Each 1280-byte line was 640 real pixels + 640 zeros. Reading
   faster didn't help: the PC's read speed was not the problem.
2. **The burst can't fit.** Timing on USB 3 showed the camera sends each frame as a ~7.5 ms burst at
   ~40 MB/s, close to USB 2's maximum. A double-size frame would need ~80 MB/s during that burst.
   So the target had to be the image *format*, not slower timing.
3. **Most registers "stick but do nothing".** That meant we were editing copies the firmware had
   already applied, so we looked for the source.
4. **Identifying the chip.** Other memory windows contained the firmware's own text, naming the
   bridge chip as an **OmniVision OV580**, a **dual-camera** bridge. The zero-padded lines were the
   two-camera layout with the second camera missing.
5. **Diffing firmware RAM** between USB 2 and USB 3 found a static **format table** (window `0x8015`)
   with a USB 3 entry and a USB 2 entry. Across 80 bytes they differ in 8 flag bytes + 4 size bytes
   + 4 frame-period bytes (+1 fps byte). That's fellica's "12 + 4".

## The fix

Before starting video on USB 2, the app makes the USB 2 entry match the USB 3 one (**9 bytes**,
firmware RAM only):

| Address | Original | Written | Meaning |
|---|---|---|---|
| `3aac–3ab3` | `00 00 00 01 01 01 00 00` | `00 00 00 00 00 01 01 00` | channel / packing flags |
| `3ae4–3ae7` | `e1 01 80 02` | `e0 01 40 01` | 480 × 320 YUY2 = 640×480 gray |
| `3aee` | `1e` | `3c` | 60 fps |
| `3af4–3af7` | `00 40 9c 00` | `00 20 4e 00` | frame period 40000 → 20000 |

Then it negotiates 60 fps, checks that the camera agrees to 307200-byte frames, turns the IR LED
on and keeps 16 bulk reads queued.

**Result:** 10/10 clean starts, and a 5-minute run with **17,996 frames, 0 broken, 0 missing**.

## Safety rules built into the app

- **Check before writing.** The whole 80-byte table entry must match the known firmware, or
  **nothing** is written ("unknown tracker firmware").
- **RAM only, never flash.** A replug reloads everything from flash, so unplugging always resets it.
- **Restore on stop.** Original bytes are written back and read back to confirm. IR off, stream off.
- **Keep the pipe drained.** The camera crashes if its video buffer fills while it's handling a
  command, so the app keeps reading video even while sending commands.
- **Finish its own leftovers.** If an earlier run was killed mid-restore, the app recognises its own
  bytes and completes the job instead of refusing.

## Software path

`lipcam_stream.py` is one Python file using only what SteamOS ships (Python + libjpeg-turbo). It talks
to the tracker over raw USB (the Frame's kernel has no `uvcvideo` webcam driver), encodes frames as
JPEG and serves **MJPEG over HTTP**, which Baballonia's IP-camera source reads directly.
