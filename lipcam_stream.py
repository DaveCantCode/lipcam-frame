#!/usr/bin/env python3
"""
lipcam_stream.py - stream the HTC Lip Camera (VIVE Focus 3 facial tracker, 0bb4:06a1) as
MJPEG over HTTP, for Baballonia's "Wireless/IP Camera" source. Made for SteamOS on the
Steam Frame (USB 2 only, ARM64); also runs on x86_64 SteamOS / any 64-bit Linux.

    sudo python3 lipcam_stream.py                  # http://<this device>:8080/stream
    sudo python3 lipcam_stream.py --fps 30         # send at most 30 frames/s
    python3 lipcam_stream.py --demo image.pgm      # no camera, no root: serve a test image

In Baballonia: Face camera address = http://<IP of this device>:8080/stream
(backend "Wireless/IP Camera"). Browser: http://<IP>:8080/ shows a preview and status.

How it works (see CLAUDE.md, experiments 37-41):
  * On USB 2 the camera's firmware normally picks a two-camera, padded format that does not
    fit through USB 2. Before starting video this program changes 9 bytes of the USB 2 entry
    of the firmware's format table (RAM window 0x8015, entry at 0x3aa8) to the USB 3 values,
    so the camera sends 640x480 8-bit frames at 60 fps (~18.4 MB/s). Before writing, the
    whole 80-byte entry is checked; with an unknown firmware nothing is written.
    The original bytes are written back when the program stops. A replug resets everything
    anyway (RAM is reloaded from the camera's flash at power-on; flash is never written).
  * On USB 3 nothing is changed: the camera already sends this format there.
  * While video flows, every command to the camera is preceded by draining the video data
    (the camera crashes if its buffer fills while it is handling a command).
  * If the tracker disappears (sleep, unplug) or stalls, it is cleaned up and restarted
    automatically when it is back.
  * Only clients from private / local network addresses are served (no password, no https).

Needs: Python 3.7+, Linux usbfs, libturbojpeg (libjpeg-turbo). usbfs access = root, or a
normal user that a udev rule gives read/write access to the tracker's /dev/bus/usb node.
Nothing to install on SteamOS. Writes no files.
"""

import argparse
import ctypes
import ctypes.util
import errno
import fcntl
import glob
import ipaddress
import json
import os
import select
import signal
import socket
import struct
import sys
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "1.8"
VID, PID = "0bb4", "06a1"
HTC_XU_GUID = uuid.UUID("2ccb0bda-6331-4fdb-850e-79054dbd5671")
W, H = 640, 480
FRAME = W * H                                   # 307200 bytes of 8-bit gray

# ---- format table patch (experiment 40, "entry60"), window 0x8015 -------------------------
TABLE_WINDOW = 0x8015
ENTRY_AT = 0x3aa8
ENTRY_USB2 = bytes.fromhex(
    "a0000100 00000001 01010000 00000102 e4018002 e0018002 00000000 00000000"
    "00000000 00000000 00000000 00000000 00000000 00000000 00000000 e1018002"
    "01000000 2e051e00 e6080000 00409c00".replace(" ", ""))
PATCH = {0x3aaf: (0x01, 0x00), 0x3ab0: (0x01, 0x00), 0x3ab2: (0x00, 0x01),   # 1 channel
         0x3ae4: (0xe1, 0xe0), 0x3ae6: (0x80, 0x40), 0x3ae7: (0x02, 0x01),   # 480 x 320
         0x3aee: (0x1e, 0x3c),                                               # 60 fps
         0x3af5: (0x40, 0x20), 0x3af6: (0x9c, 0x4e)}                         # period 20000
ENTRY_PATCHED = bytearray(ENTRY_USB2)
for _o, (_a, _b) in PATCH.items():
    assert ENTRY_PATCHED[_o - ENTRY_AT] == _a
    ENTRY_PATCHED[_o - ENTRY_AT] = _b
ENTRY_PATCHED = bytes(ENTRY_PATCHED)
INTERVAL_60 = 166666                            # 100 ns units

# ---- Linux usbfs (same numbers on x86_64 and aarch64) ------------------------------------
USBDEVFS_CONTROL = 0xC0185500
USBDEVFS_SETINTERFACE = 0x80085504
USBDEVFS_SUBMITURB = 0x8038550A
USBDEVFS_DISCARDURB = 0x0000550B
USBDEVFS_REAPURBNDELAY = 0x4008550D
USBDEVFS_CLAIMINTERFACE = 0x8004550F
USBDEVFS_RELEASEINTERFACE = 0x80045510
USBDEVFS_IOCTL = 0xC0105512
USBDEVFS_CLEAR_HALT = 0x80045515
USBDEVFS_DISCONNECT = 0x5516
USBDEVFS_CONNECT = 0x5517
USBDEVFS_URB_TYPE_BULK = 3
GET_CUR, SET_CUR, GET_LEN = 0x81, 0x01, 0x85
VS_PROBE, VS_COMMIT = 1, 2
URBS = 16

_libc = ctypes.CDLL(None, use_errno=True)
_ioctl = _libc.ioctl
_ioctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p]
_ioctl.restype = ctypes.c_int


def ioctl_ptr(fd, request, pointer):
    if _ioctl(fd, request, pointer) < 0:
        e = ctypes.get_errno()
        raise OSError(e, os.strerror(e))


def log(msg):
    print("%s  %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


class DeviceGone(Exception):
    pass


class Stalled(Exception):
    pass


class UnknownFirmware(Exception):
    pass


# ------------------------------------------------------------------------------ JPEG
class Jpeg:
    """Grayscale JPEG encoder using the system's libturbojpeg (libjpeg-turbo) via ctypes."""
    TJPF_GRAY, TJSAMP_GRAY = 6, 3
    TJFLAG_NOREALLOC, TJFLAG_FASTDCT = 1024, 2048

    def __init__(self, quality):
        names = [ctypes.util.find_library("turbojpeg"), "libturbojpeg.so.0", "libturbojpeg.so"]
        names += glob.glob("/usr/lib*/libturbojpeg.so*") + glob.glob("/usr/lib/*/libturbojpeg.so*")
        self.lib = None
        for n in names:
            if not n:
                continue
            try:
                self.lib = ctypes.CDLL(n)
                self.name = n
                break
            except OSError:
                pass
        if self.lib is None:
            raise RuntimeError("libturbojpeg (libjpeg-turbo) not found on this system")
        L = self.lib
        L.tjInitCompress.restype = ctypes.c_void_p
        L.tjBufSize.restype = ctypes.c_ulong
        L.tjBufSize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
        L.tjCompress2.restype = ctypes.c_int
        L.tjCompress2.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p),
                                  ctypes.POINTER(ctypes.c_ulong), ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int]
        L.tjDestroy.argtypes = [ctypes.c_void_p]
        self.quality = quality
        self.handle = L.tjInitCompress()
        if not self.handle:
            raise RuntimeError("tjInitCompress failed")
        self.size = max(L.tjBufSize(W, H, self.TJSAMP_GRAY), L.tjBufSize(H, W, self.TJSAMP_GRAY))
        self.out = ctypes.create_string_buffer(self.size)
        self.lock = threading.Lock()

    def encode(self, gray, w=W, h=H):
        with self.lock:
            ptr = ctypes.c_void_p(ctypes.addressof(self.out))
            n = ctypes.c_ulong(self.size)
            r = self.lib.tjCompress2(self.handle, gray, w, w, h, self.TJPF_GRAY,
                                     ctypes.byref(ptr), ctypes.byref(n), self.TJSAMP_GRAY,
                                     self.quality, self.TJFLAG_NOREALLOC | self.TJFLAG_FASTDCT)
            if r != 0:
                raise RuntimeError("tjCompress2 failed")
            return ctypes.string_at(ptr, n.value)


# ------------------------------------------------------------------------------ USB
def find_tracker():
    for dev in glob.glob("/sys/bus/usb/devices/*"):
        try:
            if (open(dev + "/idVendor").read().strip() == VID
                    and open(dev + "/idProduct").read().strip() == PID):
                return dev
        except OSError:
            pass
    return None


def parse_descriptors(raw):
    info = {"vc_if": None, "vs_if": None, "xu": None, "ep": None, "mps": None,
            "bcdUVC": 0x0110, "frames": []}
    i, subclass = 0, None
    while i + 2 <= len(raw):
        n, t = raw[i], raw[i + 1]
        if n < 2:
            break
        d = raw[i:i + n]
        if t == 0x04:
            subclass = d[6] if d[5] == 0x0E else None
            if subclass == 1 and info["vc_if"] is None:
                info["vc_if"] = d[2]
            if subclass == 2 and info["vs_if"] is None:
                info["vs_if"] = d[2]
        elif t == 0x05 and subclass == 2 and (d[2] & 0x80) and (d[3] & 3) == 2:
            info["ep"] = d[2]
            info["mps"] = struct.unpack_from("<H", d, 4)[0] & 0x7FF
        elif t == 0x24 and subclass == 1 and n >= 3:
            if d[2] == 0x01:
                info["bcdUVC"] = struct.unpack_from("<H", d, 3)[0]
            elif d[2] == 0x06 and n >= 20 and uuid.UUID(bytes_le=bytes(d[4:20])) == HTC_XU_GUID:
                info["xu"] = d[3]
        elif t == 0x24 and subclass == 2 and n >= 25 and d[2] == 0x05:
            w, h = struct.unpack_from("<HH", d, 5)
            info["frames"].append({"index": d[3], "w": w, "h": h,
                                   "interval": struct.unpack_from("<I", d, 21)[0]})
        i += n
    return info


class Urb(ctypes.Structure):
    """struct usbdevfs_urb (linux/usbdevice_fs.h), without iso descriptors."""
    _fields_ = [("type", ctypes.c_ubyte), ("endpoint", ctypes.c_ubyte),
                ("status", ctypes.c_int), ("flags", ctypes.c_uint),
                ("buffer", ctypes.c_void_p), ("buffer_length", ctypes.c_int),
                ("actual_length", ctypes.c_int), ("start_frame", ctypes.c_int),
                ("number_of_packets", ctypes.c_int), ("error_count", ctypes.c_int),
                ("signr", ctypes.c_uint), ("usercontext", ctypes.c_void_p)]


class Usb:
    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR)
        self.claimed = []
        self.pending = set()
        self.urbs = []
        self.poller = select.poll()
        self.poller.register(self.fd, select.POLLOUT | select.POLLWRNORM)

    def _driver_ioctl(self, ifno, code):
        """0 = done, else the errno (ENODATA on DISCONNECT = no driver was attached)."""
        req = bytearray(struct.pack("<iiQ", ifno, code, 0))
        try:
            fcntl.ioctl(self.fd, USBDEVFS_IOCTL, req, True)
            return 0
        except OSError as e:
            return e.errno or -1

    def take(self, ifno):
        err = self._driver_ioctl(ifno, USBDEVFS_DISCONNECT)    # detach the webcam driver
        try:
            fcntl.ioctl(self.fd, USBDEVFS_CLAIMINTERFACE, struct.pack("<I", ifno))
        except OSError as e:
            if err not in (0, errno.ENODATA):
                raise OSError(e.errno, "cannot claim interface %d: %s (detaching the webcam "
                              "driver failed: %s)" % (ifno, e.strerror, os.strerror(err)))
            raise
        self.claimed.append(ifno)

    def give_back(self):
        for ifno in reversed(self.claimed):
            try:
                fcntl.ioctl(self.fd, USBDEVFS_RELEASEINTERFACE, struct.pack("<I", ifno))
            except OSError:
                pass
            self._driver_ioctl(ifno, USBDEVFS_CONNECT)         # webcam driver back
        self.claimed = []

    def control(self, req_type, req, value, index, data_or_len, timeout=1000):
        if isinstance(data_or_len, int):
            length, out = data_or_len, None
        else:
            length, out = len(data_or_len), bytes(data_or_len)
        cbuf = ctypes.create_string_buffer(max(length, 1))
        if out:
            ctypes.memmove(cbuf, out, length)
        req_s = bytearray(struct.pack("<BBHHHI4xQ", req_type, req, value, index, length,
                                      timeout, ctypes.addressof(cbuf)))
        n = fcntl.ioctl(self.fd, USBDEVFS_CONTROL, req_s, True)
        return cbuf.raw[:n]

    def set_interface(self, ifno, alt):
        fcntl.ioctl(self.fd, USBDEVFS_SETINTERFACE, struct.pack("<II", ifno, alt))

    def clear_halt(self, ep):
        try:
            fcntl.ioctl(self.fd, USBDEVFS_CLEAR_HALT, struct.pack("<I", ep))
        except OSError:
            pass

    # --- queued bulk reads
    def setup_queue(self, ep, size):
        self.ep, self.size = ep, size
        self.bufs = [ctypes.create_string_buffer(size) for _ in range(URBS)]
        self.urbs = [Urb() for _ in range(URBS)]
        self.by_addr = {ctypes.addressof(u): (u, b) for u, b in zip(self.urbs, self.bufs)}

    def submit(self, urb):
        addr = ctypes.addressof(urb)
        urb.type, urb.endpoint, urb.status, urb.flags = USBDEVFS_URB_TYPE_BULK, self.ep, 0, 0
        urb.buffer = ctypes.addressof(self.by_addr[addr][1])
        urb.buffer_length, urb.actual_length, urb.usercontext = self.size, 0, None
        ioctl_ptr(self.fd, USBDEVFS_SUBMITURB, addr)
        self.pending.add(addr)

    def wait(self, ms):
        return bool(self.poller.poll(ms))

    def reap(self):
        done, ptr = [], ctypes.c_void_p()
        while True:
            try:
                ioctl_ptr(self.fd, USBDEVFS_REAPURBNDELAY, ctypes.addressof(ptr))
            except OSError as e:
                if e.errno == errno.EAGAIN:
                    break
                if e.errno in (errno.ENODEV, errno.ESHUTDOWN):
                    raise DeviceGone("device gone")
                raise
            item = self.by_addr.get(ptr.value)
            if item is None:
                continue
            urb = item[0]
            self.pending.discard(ptr.value)
            n = urb.actual_length
            done.append((urb, ctypes.string_at(urb.buffer, n) if n > 0 else b"", urb.status))
        return done

    def cancel_all(self):
        for addr in list(self.pending):
            try:
                ioctl_ptr(self.fd, USBDEVFS_DISCARDURB, addr)
            except OSError:
                pass
        t0 = time.time()
        while self.pending and time.time() - t0 < 1.0:
            if self.wait(50):
                try:
                    self.reap()
                except (OSError, DeviceGone):
                    break

    def close(self):
        os.close(self.fd)


# ------------------------------------------------------------------------------ camera
class Camera:
    def __init__(self, sysfs, state):
        self.sysfs, self.state = sysfs, state
        self.speed = int(open(sysfs + "/speed").read().strip())
        bus = int(open(sysfs + "/busnum").read())
        self.devnum = int(open(sysfs + "/devnum").read())
        self.info = parse_descriptors(open(sysfs + "/descriptors", "rb").read())
        i = self.info
        if None in (i["vc_if"], i["vs_if"], i["xu"], i["ep"]) or not i["frames"]:
            raise UnknownFirmware("USB descriptors not as expected")
        node = "/dev/bus/usb/%03d/%03d" % (bus, self.devnum)
        try:
            self.usb = Usb(node)
        except PermissionError:
            raise PermissionError(errno.EACCES, "no permission to open %s: run as root, or install "
                                  "the udev rule (install.sh does this)" % node)
        self.wIndex = (i["xu"] << 8) | i["vc_if"]
        self.length = 64
        self.patched = False        # our bytes are in the camera and must be restored
        self.streaming = False      # bulk reads queued -> drain before every command
        self.gone = False
        self.fid = None
        self.buf = bytearray()
        self.bad = False

    # --- HTC extension unit commands (unit from descriptors, selector 2)
    def _send(self, cmd):
        self.drain()
        buf = bytearray(self.length)
        buf[:len(cmd)] = cmd
        self.usb.control(0x21, SET_CUR, 2 << 8, self.wIndex, buf)

    def _wait(self, cmd, timeout=0.5):
        t0 = time.time()
        while True:
            r = self.usb.control(0xA1, GET_CUR, 2 << 8, self.wIndex, self.length)
            if r[0] == 0x56 and bytes(r[1:17]) == bytes(cmd[0:16]):
                return r
            if time.time() - t0 > timeout:
                raise TimeoutError("camera did not answer a command")

    @staticmethod
    def _mem_cmd(task, window, off, value=0):
        cmd = [0] * 17
        cmd[0:9] = [task, 0xA2, 0x00, 0x04, 0x01, window >> 8, window & 0xFF, off >> 8, off & 0xFF]
        cmd[10], cmd[16] = 0x01, value & 0xFF
        return cmd

    def mem_read(self, window, off):
        cmd = self._mem_cmd(0x51, window, off)
        self._send(cmd)
        return self._wait(cmd)[17]

    def mem_write(self, window, off, value):
        assert window == TABLE_WINDOW and off in PATCH, "not an approved byte"
        cmd = self._mem_cmd(0x50, window, off, value)
        self._send(cmd)
        try:
            self._wait(cmd)
        except TimeoutError:
            pass
        return self.mem_read(window, off)

    def htc_stream(self, on):
        self._send([0x50, 0x14, 0x00, 0x01 if on else 0x00])

    def htc_ir(self, on):
        cmd = [0] * 17
        cmd[0:9] = [0x50, 0xA2, 0x00, 0x04, 0x01, 0x80, 0x18, 0x22, 0x46]
        cmd[10], cmd[16] = 0x01, (0x11 if on else 0x03)
        self._send(cmd)

    def pause(self, seconds):
        t0 = time.time()
        while time.time() - t0 < seconds:
            self.drain()
            time.sleep(0.005)

    def drain(self):
        """While video flows: collect finished reads and queue them again (data discarded)."""
        if not self.streaming or self.gone:
            return
        try:
            if self.usb.wait(0):
                for urb, data, st in self.usb.reap():
                    self.usb.submit(urb)
        except DeviceGone:
            self.gone = True
        except OSError:
            pass

    # --- start / run / stop
    def start(self):
        i = self.info
        self.usb.take(i["vc_if"])
        self.usb.take(i["vs_if"])
        self.usb.set_interface(i["vs_if"], 0)
        self.length = struct.unpack("<H", self.usb.control(0xA1, GET_LEN, 2 << 8, self.wIndex, 2))[0]
        self.htc_stream(False); time.sleep(0.25)
        self.htc_stream(True); time.sleep(0.25)
        usb2 = self.speed < 5000
        if usb2:
            entry = bytes(self.mem_read(TABLE_WINDOW, ENTRY_AT + k) for k in range(len(ENTRY_USB2)))
            # every byte must be the original USB 2 value, or - for the 9 patch bytes - our own
            # patched value (left over from an earlier run that was killed before restoring)
            ours = all(entry[k] == ENTRY_USB2[k] or
                       (ENTRY_AT + k in PATCH and entry[k] == PATCH[ENTRY_AT + k][1])
                       for k in range(len(ENTRY_USB2)))
            if ours:
                if entry != ENTRY_USB2:
                    log("format table %s patched by an earlier run that did not restore it; "
                        "finishing the patch, it is restored at exit"
                        % ("fully" if entry == ENTRY_PATCHED else "partly"))
                self.patched = True                     # restore even if a write fails half-way
                for off, (_, new) in sorted(PATCH.items()):
                    if entry[off - ENTRY_AT] != new and self.mem_write(TABLE_WINDOW, off, new) != new:
                        raise UnknownFirmware("write to 0x%04x_%04x did not stick" % (TABLE_WINDOW, off))
                log("USB 2: format table patched (single camera, 640x480 8-bit, 60 fps)")
            else:
                raise UnknownFirmware(
                    "unknown tracker firmware: the format table at 0x8015_%04x is not the expected "
                    "one, nothing was written. Table now: %s" % (ENTRY_AT, entry.hex()))
        frame = i["frames"][0]
        plen = 26 if i["bcdUVC"] < 0x0110 else 34
        cur = bytearray(self.usb.control(0xA1, GET_CUR, VS_PROBE << 8, i["vs_if"], plen))
        struct.pack_into("<HBBI", cur, 0, 1, 1, frame["index"],
                         INTERVAL_60 if usb2 else frame["interval"])
        self.usb.control(0x21, SET_CUR, VS_PROBE << 8, i["vs_if"], cur)
        got = bytearray(self.usb.control(0xA1, GET_CUR, VS_PROBE << 8, i["vs_if"], plen))
        max_frame, max_payload = struct.unpack_from("<II", got, 18)
        if max_frame != FRAME:
            raise UnknownFirmware("camera offers %d-byte frames, expected %d" % (max_frame, FRAME))
        self.usb.control(0x21, SET_CUR, VS_COMMIT << 8, i["vs_if"], got)
        self.htc_ir(True); time.sleep(0.25)
        mps = i["mps"] or 512
        self.usb.setup_queue(i["ep"], ((max(max_payload, 512) + mps - 1) // mps) * mps)
        time.sleep(0.3)
        for u in self.usb.urbs:
            self.usb.submit(u)
        self.streaming = True
        log("streaming: USB %s link, %d-byte frames, IR on" % ("2" if usb2 else "3", FRAME))

    def feed(self, d):
        if len(d) < 2 or d[0] < 2 or d[0] > len(d):
            self.buf, self.bad = bytearray(), False
            return
        hl, flags = d[0], d[1]
        fid = flags & 1
        if self.fid is not None and fid != self.fid and self.buf:
            self.state.count("broken")              # new frame without EOF on the old one
            self.buf, self.bad = bytearray(), False
        self.fid = fid
        if flags & 0x40:
            self.bad = True
        self.buf += d[hl:]
        if flags & 0x02 or len(self.buf) > FRAME:
            if len(self.buf) == FRAME and not self.bad:
                self.state.publish_raw(bytes(self.buf))
            else:
                self.state.count("broken")
            self.buf, self.bad = bytearray(), False

    def run(self, stop):
        t_start = last_frame = time.time()
        seen = self.state.frames
        while not stop.is_set() and self.state.enabled.is_set():
            if self.usb.wait(200):
                for urb, data, st in self.usb.reap():
                    if st in (-errno.ENODEV, -errno.ESHUTDOWN):
                        raise DeviceGone("device gone")
                    if st == -errno.EPIPE:
                        self.usb.clear_halt(self.info["ep"])
                    elif st == 0 and data:
                        self.feed(data)
                    self.usb.submit(urb)
            if self.state.frames != seen:
                seen, last_frame = self.state.frames, time.time()
            elif time.time() - last_frame > (3.0 if last_frame == t_start else 2.0):
                raise Stalled("no complete frame for 2 s")

    def stop(self):
        """Restore and switch off as far as possible; never raises."""
        steps = []
        try:
            if self.patched and not self.gone:
                for off, (orig, _) in sorted(PATCH.items()):
                    self._send(self._mem_cmd(0x50, TABLE_WINDOW, off, orig))
                    try:
                        self._wait(self._mem_cmd(0x50, TABLE_WINDOW, off, orig))
                    except TimeoutError:
                        pass
                bad = [o for o, (orig, _) in PATCH.items() if self.mem_read(TABLE_WINDOW, o) != orig]
                steps.append("format table restored" if not bad else
                             "format table NOT fully restored (replug the tracker to reset it)")
                self.patched = bool(bad)
        except Exception as e:
            steps.append("restore failed: %s (replug the tracker to reset it)" % e)
        try:
            if not self.gone and self.usb.claimed:
                self.htc_ir(False); self.pause(0.25)
                self.htc_stream(False); self.pause(0.3)
                steps.append("IR off, stream off")
        except Exception as e:
            steps.append("IR/stream off failed: %s" % e)
        self.streaming = False
        try:
            self.usb.cancel_all()
            if not self.gone:
                self.usb.set_interface(self.info["vs_if"], 0)
                self.usb.clear_halt(self.info["ep"])
            self.usb.give_back()
            self.usb.close()
        except Exception:
            pass
        if steps:
            log("stopped: " + "; ".join(steps))


# ------------------------------------------------------------------------------ shared state
class State:
    def __init__(self, fps):
        self.cv = threading.Condition()
        self.min_dt = 1.0 / fps
        self.raw, self.raw_seq = None, 0
        self.jpeg, self.jpeg_seq, self.jpeg_time = None, 0, 0.0
        self.clients = 0
        self.snap_wanted = False
        self.frames = 0
        self.counters = {"broken": 0, "restarts": 0}
        self.enabled = threading.Event()        # camera on (Start) / off (Stop) from the web page
        self.status = "starting"
        self.link = None
        self.last_error = ""
        self.fps_t, self.fps_n, self.cam_fps = time.time(), 0, 0.0
        self.preview_clients = 0
        self.tracker_mbps = None                # None = not plugged in (watched by tracker_watch)
        self.lan_ip = None
        self.port = 0
        self.defaults = dict(SETTINGS_DEFAULT)  # what Reset goes back to (--rotate / --mirror)
        self.settings = dict(SETTINGS_DEFAULT)  # live image settings (replaced as a whole)
        self.lut = None                         # brightness/contrast table, None = unchanged
        self.settings_path = None               # --settings file (None = not saved)
        self.settings_lock = threading.Lock()

    def set_settings(self, new, save=True):
        """Apply cleaned settings; save them if a file was given. Returns an error text or ''."""
        lut = make_lut(new["brightness"], new["contrast"])
        with self.cv:
            self.settings, self.lut = new, lut
            self.jpeg_time = 0.0                # snapshot: don't hand out an image made before
            self.cv.notify_all()
        if not (save and self.settings_path):
            return ""
        with self.settings_lock:
            try:
                tmp = self.settings_path + ".tmp"
                with open(tmp, "w") as f:
                    json.dump(new, f, indent=1)
                os.replace(tmp, self.settings_path)
                return ""
            except OSError as e:
                log("cannot save settings to %s: %s" % (self.settings_path, e))
                return "not saved: %s" % e.strerror

    def publish_raw(self, raw):
        with self.cv:
            self.raw = raw
            self.raw_seq += 1
            self.frames += 1
            self.fps_n += 1
            now = time.time()
            if now - self.fps_t >= 2.0:
                self.cam_fps = self.fps_n / (now - self.fps_t)
                self.fps_t, self.fps_n = now, 0
            self.cv.notify_all()

    def count(self, key):
        with self.cv:
            self.counters[key] = self.counters.get(key, 0) + 1

    def set_status(self, s, link=None):
        with self.cv:
            self.status = s
            if link is not None:
                self.link = link
            if s != "streaming":
                self.cam_fps = 0.0
            self.cv.notify_all()

    def snapshot(self):
        with self.cv:
            return {"version": VERSION, "status": self.status, "usb_link_mbps": self.link,
                    "camera_fps": round(self.cam_fps, 2), "frames": self.frames,
                    "broken_frames": self.counters["broken"], "restarts": self.counters["restarts"],
                    "clients": self.clients, "last_error": self.last_error,
                    "camera_enabled": self.enabled.is_set(),
                    "tracker_present": self.tracker_mbps is not None,
                    "tracker_usb_mbps": self.tracker_mbps,
                    "baballonia_clients": max(0, self.clients - self.preview_clients),
                    "lan_ip": self.lan_ip, "port": self.port, "rotate": self.settings["rotate"],
                    "settings": self.settings, "settings_saved": bool(self.settings_path),
                    "stream_url": ("http://%s:%d/stream" % (self.lan_ip, self.port))
                    if self.lan_ip else None}


def lan_ip():
    """The address other devices on the home network reach this one at (no packet is sent)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        finally:
            s.close()
        return None if ip.startswith("127.") or ip == "0.0.0.0" else ip
    except OSError:
        return None


def tracker_watch(state, stop, demo=False):
    """Status lines only: is the tracker plugged in (sysfs, read-only), what is our LAN address."""
    n = 0
    while not stop.is_set():
        mbps = 480 if demo else None
        dev = None if demo else find_tracker()
        if dev:
            try:
                mbps = int(open(dev + "/speed").read().strip())
            except (OSError, ValueError):
                mbps = None
        if n % 5 == 0:
            ip = lan_ip()
        with state.cv:
            state.tracker_mbps = mbps
            if n % 5 == 0:
                state.lan_ip = ip
        n += 1
        stop.wait(1.0)


def orient(raw, rotate, mirror):
    """Rotate clockwise by 0/90/180/270 degrees, then optionally mirror left-right.
    Returns (bytes, width, height). Byte slicing only, ~1 ms per frame."""
    w, h = W, H
    if rotate == 90:            # new row r = old column r, read bottom to top
        raw = b"".join(raw[(H - 1) * W + r::-W] for r in range(W))
        w, h = H, W
    elif rotate == 270:         # new row r = old column W-1-r, read top to bottom
        raw = b"".join(raw[W - 1 - r::W] for r in range(W))
        w, h = H, W
    elif rotate == 180:
        raw = raw[::-1]
    if mirror:
        raw = b"".join(raw[r * w:(r + 1) * w][::-1] for r in range(h))
    return raw, w, h


# image settings (all done in software on each frame; the camera has no zoom/exposure controls
# that can be reached): rotate -> mirror -> zoom (crop) -> brightness/contrast
SETTINGS_DEFAULT = {"rotate": 0, "mirror": False, "zoom": 1.0, "pan_x": 50, "pan_y": 50,
                    "brightness": 0, "contrast": 0}


def clean_settings(d, base):
    """Validated copy of base updated with the known keys of d (bad values -> ValueError)."""
    out = dict(base)
    if not isinstance(d, dict):
        raise ValueError("settings must be an object")
    def num(k, lo, hi, kind):
        if k in d:
            v = d[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError("%s must be a number" % k)
            out[k] = kind(min(hi, max(lo, v)))
    if "rotate" in d:
        if d["rotate"] not in (0, 90, 180, 270):
            raise ValueError("rotate must be 0, 90, 180 or 270")
        out["rotate"] = int(d["rotate"])
    if "mirror" in d:
        if not isinstance(d["mirror"], bool):
            raise ValueError("mirror must be true or false")
        out["mirror"] = d["mirror"]
    num("zoom", 1.0, 4.0, lambda v: round(float(v), 2))
    num("pan_x", 0, 100, lambda v: int(round(v)))
    num("pan_y", 0, 100, lambda v: int(round(v)))
    num("brightness", -100, 100, lambda v: int(round(v)))
    num("contrast", -50, 100, lambda v: int(round(v)))
    return out


def make_lut(brightness, contrast):
    """256-byte table for bytes.translate: contrast around mid-grey, then brightness offset."""
    if brightness == 0 and contrast == 0:
        return None
    f, off = (100 + contrast) / 100.0, brightness * 1.28
    return bytes(min(255, max(0, int(round((v - 128) * f + 128 + off)))) for v in range(256))


def process(raw, st, lut):
    """Frame -> (bytes, width, height) with the image settings applied (byte slicing only)."""
    img, w, h = orient(raw, st["rotate"], st["mirror"])
    z = st["zoom"]
    if z > 1.001:
        cw, ch = max(16, int(round(w / z))), max(16, int(round(h / z)))
        x0 = int(round((w - cw) * st["pan_x"] / 100.0))
        y0 = int(round((h - ch) * st["pan_y"] / 100.0))
        img = b"".join(img[(y0 + r) * w + x0:(y0 + r) * w + x0 + cw] for r in range(ch))
        w, h = cw, ch
    if lut is not None:
        img = img.translate(lut)
    return img, w, h


def encoder_loop(state, jpeg, stop):
    seen, last = 0, 0.0
    while not stop.is_set():
        with state.cv:
            state.cv.wait_for(lambda: stop.is_set() or (state.raw_seq != seen and
                                                        (state.clients > 0 or state.snap_wanted)),
                              timeout=0.5)
            if stop.is_set() or state.raw_seq == seen or not (state.clients or state.snap_wanted):
                continue
        wait = last + state.min_dt - time.time()
        if wait > 0:
            time.sleep(wait)
        with state.cv:
            raw, seen = state.raw, state.raw_seq
            st, lut = state.settings, state.lut
        try:
            data = jpeg.encode(*process(raw, st, lut))
        except Exception as e:
            log("JPEG error: %s" % e)
            time.sleep(0.5)
            continue
        last = time.time()
        with state.cv:
            state.jpeg, state.jpeg_time = data, last
            state.jpeg_seq += 1
            state.snap_wanted = False
            state.cv.notify_all()


def camera_loop(state, stop):
    failures, skip = 0, None
    while not stop.is_set():
        if not state.enabled.is_set():
            state.set_status("camera off (press Start camera)")
            while not stop.is_set() and not state.enabled.is_set():
                stop.wait(0.3)
            failures, skip = 0, None             # Start = try again, also after an error
            continue
        dev = find_tracker()
        if not dev:
            state.set_status("waiting for the tracker")
            stop.wait(1.0)
            continue
        try:
            key = (dev, open(dev + "/devnum").read().strip())
        except OSError:
            stop.wait(1.0)
            continue
        if key == skip:                         # unknown firmware: wait for a replug
            stop.wait(2.0)
            continue
        cam = None
        try:
            cam = Camera(dev, state)
            state.set_status("starting camera", cam.speed)
            log("tracker found: %s, USB %d Mbps" % (dev, cam.speed))
            cam.start()
            state.set_status("streaming")
            failures = 0
            cam.run(stop)
        except UnknownFirmware as e:
            state.last_error = str(e)
            log("NOT STARTED: %s" % e)
            skip = key
        except DeviceGone:
            state.last_error = "tracker disconnected"
            log("tracker disconnected")
            if cam:
                cam.gone = True
        except (Stalled, OSError, TimeoutError) as e:
            state.last_error = str(e)
            log("camera problem: %s - restarting" % e)
            if isinstance(e, OSError) and e.errno in (errno.ENODEV, errno.ENOENT) and cam:
                cam.gone = True
            failures += 1
        except Exception as e:
            state.last_error = str(e)
            log("unexpected error: %s\n%s" % (e, traceback.format_exc()))
            failures += 1
        finally:
            if cam:
                cam.stop()
        if not stop.is_set() and state.enabled.is_set():
            state.count("restarts")
            state.set_status("restarting")
            t0 = time.time()
            while (time.time() - t0 < min(10.0, 1.0 + 2.0 * failures) and not stop.is_set()
                   and state.enabled.is_set()):
                stop.wait(0.2)
    state.set_status("stopped")


def demo_loop(state, path, stop):
    data = open(path, "rb").read()
    if data[:2] in (b"P5", b"P2"):
        data = data[data.index(b"255") + 4:]
    data = (data + bytes(FRAME))[:FRAME]
    state.set_status("streaming", 0)
    t = time.time()
    k = 0
    while not stop.is_set():
        if not state.enabled.is_set():
            state.set_status("camera off (press Start camera)")
            stop.wait(0.3)
            continue
        state.set_status("streaming", 0)
        k += 1
        shift = (k * 4) % W                         # moving image, to see that it is live
        state.publish_raw(b"".join(data[r * W + shift:(r + 1) * W] + data[r * W:r * W + shift]
                                   for r in range(H)))
        t += 1 / 60.0
        stop.wait(max(0.0, t - time.time()))


# ------------------------------------------------------------------------------ HTTP
PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>Lip Camera</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
:root{--bg:#121417;--card:#1c2026;--line:#2c323a;--fg:#e4e7eb;--dim:#9aa3ad;--ok:#3fb950;
--warn:#d29922;--bad:#f85149;--off:#6e7681;--acc:#2f81f7}
*{box-sizing:border-box}
body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--fg);
margin:0;padding:16px;line-height:1.45}
main{max-width:760px;margin:0 auto}
h1{font-size:1.4em;margin:4px 0 14px} h2{font-size:1.05em;margin:0 0 10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:14px}
.row{display:flex;align-items:center;gap:10px;padding:5px 0}
.dot{width:12px;height:12px;border-radius:50%;flex:none;background:var(--off)}
.ok{background:var(--ok)} .warn{background:var(--warn)} .bad{background:var(--bad)}
.lbl{width:96px;color:var(--dim);flex:none}
.btns{display:flex;gap:10px;flex-wrap:wrap}
button{font:inherit;font-size:1.05em;font-weight:600;padding:12px 22px;border:0;border-radius:8px;
color:#fff;cursor:pointer;min-width:140px}
button:disabled{opacity:.35;cursor:default}
#start{background:#238636} #stop{background:#b62324} #quit{background:#30363d;font-size:.9em;min-width:0}
#copy{background:var(--acc);min-width:90px;padding:10px 16px}
button.sm{background:#30363d;min-width:0;padding:9px 14px;font-size:1em}
button.on{background:var(--acc)}
.srow{display:flex;align-items:center;gap:8px;padding:5px 0}
.srow input[type=range]{flex:1;min-width:60px;height:30px;accent-color:var(--acc)}
.srow .val{width:58px;text-align:right;color:var(--dim);flex:none}
.srow.dis{opacity:.4}
.addr{display:flex;gap:8px} .addr input{flex:1;min-width:0;font:inherit;font-family:ui-monospace,monospace;
font-size:1.05em;padding:10px;border-radius:8px;border:1px solid var(--line);background:#0d1117;color:var(--fg)}
#err{color:var(--bad);margin-top:8px} #msg{color:var(--dim);margin-top:8px;min-height:1.2em}
.pv{position:relative;background:#000;border-radius:8px;overflow:hidden;text-align:center;min-height:120px}
.pv img{max-width:100%;max-height:60vh;display:block;margin:0 auto}
.pv .ov{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
background:rgba(0,0,0,.75);color:var(--dim)}
details{margin-top:4px} summary{cursor:pointer;font-weight:600}
ol,ul{padding-left:22px;margin:8px 0} li{margin:4px 0} code{background:#0d1117;padding:1px 5px;border-radius:4px}
small{color:var(--dim)}
@media(min-width:980px){main{max-width:1240px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:start}}
</style></head><body><main>
<h1>HTC Lip Camera</h1>
<div class="cols"><div>

<div class="card"><h2>Status</h2>
<div class="row"><span class="dot" id="d_prog"></span><span class="lbl">Program</span><span id="t_prog">connecting...</span></div>
<div class="row"><span class="dot" id="d_trk"></span><span class="lbl">Tracker</span><span id="t_trk">-</span></div>
<div class="row"><span class="dot" id="d_cam"></span><span class="lbl">Camera</span><span id="t_cam">-</span></div>
<div class="row"><span class="dot" id="d_bab"></span><span class="lbl">Baballonia</span><span id="t_bab">-</span></div>
<div id="err"></div>
</div>

<div class="card"><h2>Camera</h2>
<div class="btns"><button id="start" disabled>Start</button><button id="stop" disabled>Stop</button>{{QUIT}}</div>
<div id="msg"></div>
</div>

<div class="card"><h2>Address for Baballonia</h2>
<div class="addr"><input id="addr" readonly value="loading..."><button id="copy">Copy</button></div>
<small>Paste this into Baballonia on your PC (see "Set up Baballonia").</small>
</div>

</div><div>

<div class="card"><h2>Preview</h2>
<div class="pv"><img id="pv" alt=""><div class="ov" id="pvov">Camera is off</div></div>
<label><input type="checkbox" id="pvon" checked> show preview</label>
</div>

<div class="card"><h2>Adjust image</h2>
<div class="srow"><span class="lbl">Rotate</span><button class="sm" id="rotl">&#x27F2; 90&deg;</button>
<button class="sm" id="rotr">90&deg; &#x27F3;</button><span class="val" id="v_rot"></span></div>
<div class="srow"><span class="lbl">Mirror</span><button class="sm" id="mir">off</button></div>
<div id="sliders"></div>
<div class="srow"><button class="sm" id="reset">Reset all</button><small id="setmsg"></small></div>
<small>Done in software on every frame (the camera has no zoom or exposure controls). Zoom sends only
the chosen part of the image. After changing zoom or rotation, check the crop in Baballonia again.</small>
</div>

<div class="card"><details id="howto"><summary>Set up Baballonia (one time, on your PC)</summary>
<ol>
<li>On the PC that runs VRChat, install <b>Baballonia</b> (on Steam, or from
github.com/Project-Babble/Baballonia) and <b>VRCFaceTracking</b>. In VRCFaceTracking, add the
<b>VRCFT-Babble</b> module.</li>
<li>The PC and this device must be on the <b>same home network</b>.</li>
<li>Here: plug the tracker in, wait for <i>Tracker: detected</i>, press <b>Start</b>.</li>
<li>Check from the PC: open <code id="pageurl">http://...:.../</code> in a browser on the PC.
You should see this page with the live image.</li>
<li>Start <b>VRCFaceTracking first</b>, then Baballonia.</li>
<li>In Baballonia, for the <b>face</b> camera, paste the address above (the <code>/stream</code> one)
and choose the <b>IP camera</b> option if it asks for a camera type. Then crop the image to your mouth.</li>
<li>When done, press <b>Stop</b> here. The camera is restored and switched off.</li>
</ol></details>
<details><summary>Troubleshooting</summary>
<ul>
<li><b>Tracker not detected:</b> replug it; use a data cable/hub that works for other USB devices.</li>
<li><b>"unknown tracker firmware":</b> this tracker's firmware differs from the tested one; nothing was
written to it. Replug, and report the message.</li>
<li><b>Baballonia shows nothing:</b> open the page address on the PC first. If the page doesn't load,
the PC can't reach this device: same Wi-Fi? Address changed after a router restart? (Give this device a
fixed address in the router: "DHCP reservation".)</li>
<li><b>Stutter on Wi-Fi:</b> the stream uses about 20 Mbit/s at 60 fps.</li>
<li><b>Camera stuck / errors:</b> press Stop, unplug the tracker, plug it in again, press Start.</li>
</ul></details>
</div>
</div></div>
<small id="ver"></small>
</main>
<script>
const $=id=>document.getElementById(id);
let wasStreaming=false, addr='';
function dot(id,c){$(id).className='dot'+(c?' '+c:'')}
function post(path,text){$('msg').textContent=text;
 return fetch(path,{method:'POST',headers:{'X-Lipcam':'1'}}).then(r=>r.text())
  .then(t=>{$('msg').textContent=t}).catch(()=>{$('msg').textContent='request failed'});}
$('start').onclick=()=>post('/camera/start','Starting...');
$('stop').onclick=()=>post('/camera/stop','Stopping...');
if($('quit'))$('quit').onclick=()=>{if(confirm('Quit the program? (Only for a copy started in a terminal.)'))
  post('/quit','Quitting...')};
$('copy').onclick=()=>{const i=$('addr');
 const done=()=>{$('copy').textContent='Copied';setTimeout(()=>$('copy').textContent='Copy',1500)};
 if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(i.value).then(done,fallback)}else fallback();
 function fallback(){i.focus();i.select();try{document.execCommand('copy');done()}catch(e){}}};
function setPreview(on){const img=$('pv');
 if(on&&$('pvon').checked){img.src='/stream?preview=1&t='+Date.now()}else{img.removeAttribute('src')}}
$('pvon').onchange=()=>setPreview(wasStreaming);
// --- image settings
let cur=null, lastLocal=0, sendT=null;
const SL=[['zoom','Zoom',1,4,0.1,v=>v.toFixed(1)+'\u00d7'],['pan_x','Left / right',0,100,5,v=>v+''],
 ['pan_y','Up / down',0,100,5,v=>v+''],['brightness','Brightness',-100,100,5,v=>(v>0?'+':'')+v],
 ['contrast','Contrast',-50,100,5,v=>(v>0?'+':'')+v]];
SL.forEach(([k,name,lo,hi,step])=>{const r=document.createElement('div');r.className='srow';r.id='row_'+k;
 r.innerHTML='<span class="lbl">'+name+'</span><button class="sm" data-d="-1">&minus;</button>'+
  '<input type="range" min="'+lo+'" max="'+hi+'" step="'+(k==='zoom'?0.1:1)+'"><button class="sm" data-d="1">+</button>'+
  '<span class="val"></span>';
 const inp=r.querySelector('input');
 inp.oninput=()=>{change(k,parseFloat(inp.value))};
 r.querySelectorAll('button').forEach(b=>b.onclick=()=>{if(!cur)return;
  let v=Math.min(hi,Math.max(lo,cur[k]+step*parseInt(b.dataset.d)));change(k,Math.round(v*10)/10)});
 $('sliders').appendChild(r)});
function showSettings(s){cur=s;$('v_rot').textContent=s.rotate+'\u00b0';
 $('mir').textContent=s.mirror?'on':'off';$('mir').className='sm'+(s.mirror?' on':'');
 SL.forEach(([k,,,,,fmt])=>{const r=$('row_'+k);r.querySelector('input').value=s[k];
  r.querySelector('.val').textContent=fmt(s[k]);
  if(k==='pan_x'||k==='pan_y')r.className='srow'+(s.zoom>1?'':' dis')})}
function change(k,v){if(!cur)return;cur=Object.assign({},cur,{[k]:v});showSettings(cur);
 lastLocal=Date.now();clearTimeout(sendT);sendT=setTimeout(()=>sendSettings(cur),120)}
function sendSettings(body){lastLocal=Date.now();
 return fetch('/settings',{method:'POST',headers:{'X-Lipcam':'1','Content-Type':'application/json'},
  body:JSON.stringify(body)}).then(r=>r.ok?r.json():r.text().then(t=>{throw t}))
  .then(j=>{$('setmsg').textContent=j.error||'';if(Date.now()-lastLocal>100||body.reset)showSettings(j.settings)})
  .catch(e=>{$('setmsg').textContent='not applied: '+e})}
$('rotl').onclick=()=>cur&&change('rotate',(cur.rotate+270)%360);
$('rotr').onclick=()=>cur&&change('rotate',(cur.rotate+90)%360);
$('mir').onclick=()=>cur&&change('mirror',!cur.mirror);
$('reset').onclick=()=>{clearTimeout(sendT);sendSettings({reset:true})};
function tick(){fetch('/status').then(r=>r.json()).then(j=>{
 dot('d_prog','ok');$('t_prog').textContent='running (version '+j.version+')';
 if(j.tracker_present){dot('d_trk','ok');$('t_trk').textContent='detected, USB '+
   (j.tracker_usb_mbps>=5000?'3':'2')+' ('+j.tracker_usb_mbps+' Mbps)'}
 else{dot('d_trk','bad');$('t_trk').textContent='not detected - plug the tracker in'}
 const streaming=j.camera_enabled&&j.status==='streaming';
 if(streaming){dot('d_cam','ok');$('t_cam').textContent='streaming, '+Math.round(j.camera_fps)+' fps'}
 else if(j.camera_enabled){dot('d_cam','warn');$('t_cam').textContent=j.status}
 else{dot('d_cam','');$('t_cam').textContent='off (press Start)'}
 if(j.baballonia_clients>0){dot('d_bab','ok');$('t_bab').textContent='connected ('+j.baballonia_clients+')'}
 else{dot('d_bab',streaming?'warn':'');$('t_bab').textContent='not connected'}
 $('err').textContent=(j.last_error&&!streaming)?'Last problem: '+j.last_error:'';
 const a=j.stream_url||'';if(a!==addr){addr=a;$('addr').value=a||'(no network address found)';
   $('pageurl').textContent=a.replace(/stream$/,'')}
 $('start').disabled=j.camera_enabled;$('stop').disabled=!j.camera_enabled;
 $('pvov').style.display=streaming?'none':'flex';
 $('pvov').textContent=j.camera_enabled?(j.status||'starting'):'Camera is off';
 if(streaming!==wasStreaming){wasStreaming=streaming;setPreview(streaming)}
 $('ver').textContent='lipcam_stream '+j.version+(j.settings_saved?'':' - settings are not saved (no --settings)');
 if(j.settings&&Date.now()-lastLocal>1500)showSettings(j.settings);
}).catch(()=>{dot('d_prog','bad');$('t_prog').textContent='not running (is the service installed / started?)';
 ['d_trk','d_cam','d_bab'].forEach(d=>dot(d,''));$('start').disabled=$('stop').disabled=true;
 if(wasStreaming){wasStreaming=false;setPreview(false)}})}
tick();setInterval(tick,1000);
</script></body></html>"""


def make_handler(state, stop, allow_any, service=False):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"
        server_version = "lipcam_stream/" + VERSION

        def log_message(self, fmt, *args):
            pass

        def allowed(self):
            if allow_any:
                return True
            try:
                ip = ipaddress.ip_address(self.client_address[0])
            except ValueError:
                return False
            return ip.is_private or ip.is_loopback or ip.is_link_local

        def do_GET(self):
            if not self.allowed():
                self.send_error(403)
                return
            path = self.path.split("?")[0]
            if path in ("/stream", "/video", "/stream.mjpg"):
                return self.stream()
            if path in ("/snapshot.jpg", "/jpg"):
                return self.snap()
            if path == "/status":
                body = json.dumps(state.snapshot()).encode()
                return self.reply(200, "application/json", body)
            if path == "/settings":
                return self.reply(200, "application/json", json.dumps(state.settings).encode())
            if path == "/":
                quit_btn = "" if service else '<button id="quit">Quit program</button>'
                return self.reply(200, "text/html; charset=utf-8",
                                  PAGE.replace("{{QUIT}}", quit_btn).encode())
            self.send_error(404)

        def do_POST(self):
            # Start/Stop/Quit buttons. Local network only (allowed()), and only with the custom
            # header the page sends: a foreign web page cannot add it without a CORS preflight,
            # which this server never allows.
            if not self.allowed():
                self.send_error(403)
                return
            path = self.path.split("?")[0]
            if self.headers.get("X-Lipcam") is None or path not in (
                    "/camera/start", "/camera/stop", "/quit", "/stop", "/settings"):
                self.send_error(404)
                return
            who = self.client_address[0]
            if path == "/settings":
                return self.post_settings()
            if path == "/camera/start":
                state.enabled.set()
                log("camera START requested from the web page (%s)" % who)
                msg = "Camera starting."
            elif path in ("/camera/stop", "/stop") or service:
                state.enabled.clear()
                log("camera STOP requested from the web page (%s)" % who)
                msg = "Camera stopping: restored and switched off. Press Start camera to resume."
            else:
                log("QUIT requested from the web page (%s)" % who)
                state.enabled.clear()
                stop.set()
                msg = "Quitting: the camera is restored and switched off, then the program exits."
            with state.cv:
                state.cv.notify_all()
            self.reply(200, "text/plain; charset=utf-8", (msg + "\n").encode())

        def post_settings(self):
            # body: JSON object with any of the setting keys, or {"reset": true}
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 < n <= 2048:
                    raise ValueError("bad length")
                d = json.loads(self.rfile.read(n).decode())
                if isinstance(d, dict) and d.get("reset") is True:
                    new = dict(state.defaults)
                else:
                    new = clean_settings(d, state.settings)
            except (ValueError, UnicodeDecodeError) as e:
                return self.reply(400, "text/plain; charset=utf-8", ("bad settings: %s\n" % e).encode())
            err = state.set_settings(new)
            body = json.dumps({"settings": new, "error": err}).encode()
            self.reply(200, "application/json", body)

        def reply(self, code, ctype, body):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def snap(self):
            with state.cv:
                if state.jpeg is None or time.time() - state.jpeg_time > 1.0:
                    state.snap_wanted = True
                    state.cv.notify_all()
                    seq = state.jpeg_seq
                    state.cv.wait_for(lambda: state.jpeg_seq != seq, timeout=3.0)
                data = state.jpeg
            if data is None:
                return self.reply(503, "text/plain", b"no image yet\n")
            self.reply(200, "image/jpeg", data)

        def stream(self):
            preview = "preview=1" in self.path      # the control page's own preview image
            try:
                self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            with state.cv:
                state.clients += 1
                state.preview_clients += preview
                state.cv.notify_all()
            if not preview:
                log("client connected: %s" % self.client_address[0])
            seq = -1
            try:
                while not stop.is_set():
                    with state.cv:
                        state.cv.wait_for(lambda: state.jpeg_seq != seq or stop.is_set(), timeout=1.0)
                        if state.jpeg_seq == seq or state.jpeg is None:
                            continue
                        data, seq = state.jpeg, state.jpeg_seq
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d"
                                     b"\r\n\r\n" % len(data) + data + b"\r\n")
            except (BrokenPipeError, ConnectionResetError, socket.timeout, OSError):
                pass
            finally:
                with state.cv:
                    state.clients -= 1
                    state.preview_clients -= preview
                if not preview:
                    log("client disconnected: %s" % self.client_address[0])

    return Handler


# ------------------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description="HTC Lip Camera -> MJPEG over HTTP (for Baballonia)")
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--bind", default="0.0.0.0", help="address to listen on (default all)")
    ap.add_argument("--fps", type=float, default=60.0, help="max frames/s sent (camera runs at 60)")
    ap.add_argument("--quality", type=int, default=85, help="JPEG quality 1-100 (default 85)")
    ap.add_argument("--rotate", type=int, default=0, choices=(0, 90, 180, 270),
                    help="rotate the image clockwise by this many degrees")
    ap.add_argument("--mirror", action="store_true", help="mirror the image left-right")
    ap.add_argument("--settings", metavar="FILE.json",
                    help="save the image settings made on the web page here and load them at "
                         "start (then --rotate/--mirror are only the defaults for Reset)")
    ap.add_argument("--allow-any", action="store_true",
                    help="also serve clients from public IP addresses (default: local network only)")
    ap.add_argument("--paused", action="store_true",
                    help="start with the camera off (press Start camera on the web page)")
    ap.add_argument("--service", action="store_true",
                    help="running as a background service: no Quit button on the web page")
    ap.add_argument("--check", action="store_true",
                    help="only check that this system can run the program, then exit")
    ap.add_argument("--demo", metavar="IMAGE.pgm",
                    help="no camera: serve this 640x480 gray image (PGM or raw), no root needed")
    args = ap.parse_args()
    if not 1 <= args.fps <= 60 or not 1 <= args.quality <= 100 or not 1 <= args.port <= 65535:
        ap.error("--fps 1..60, --quality 1..100, --port 1..65535")
    if struct.calcsize("P") != 8:
        sys.exit("needs a 64-bit Linux")
    if not args.demo and not args.check and os.geteuid() != 0:
        log("note: not running as root - this only works if a udev rule gives this user "
            "access to the tracker (otherwise: sudo python3 %s)" % sys.argv[0])
    try:
        jpeg = Jpeg(args.quality)
    except Exception as e:
        sys.exit("JPEG encoder not available: %s" % e)
    if args.check:
        jpeg.encode(bytes(FRAME))
        print("OK: lipcam_stream %s can run here (Python %s, 64-bit, JPEG via %s)" % (
            VERSION, sys.version.split()[0], jpeg.name))
        return

    log("lipcam_stream %s, JPEG via %s, quality %d, max %g fps, rotate %d%s" % (
        VERSION, jpeg.name, args.quality, args.fps, args.rotate, ", mirrored" if args.mirror else ""))
    state = State(args.fps)
    state.defaults = clean_settings({"rotate": args.rotate, "mirror": args.mirror}, SETTINGS_DEFAULT)
    start_settings = state.defaults
    if args.settings:
        state.settings_path = args.settings
        try:
            with open(args.settings) as f:
                start_settings = clean_settings(json.load(f), state.defaults)
            log("image settings loaded from %s" % args.settings)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log("ignoring settings file %s: %s" % (args.settings, e))
    state.set_settings(start_settings, save=False)
    if not args.paused:
        state.enabled.set()
    stop = threading.Event()

    def on_signal(signum, frame):
        log("stopping...")
        stop.set()
    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, on_signal)

    ThreadingHTTPServer.allow_reuse_address = True
    ThreadingHTTPServer.daemon_threads = True
    try:
        server = ThreadingHTTPServer((args.bind, args.port), make_handler(state, stop, args.allow_any,
                                                                         args.service))
    except OSError as e:
        sys.exit("cannot listen on %s:%d: %s" % (args.bind, args.port, e))
    state.port = args.port
    state.lan_ip = lan_ip()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=tracker_watch, args=(state, stop, bool(args.demo)), daemon=True).start()
    threading.Thread(target=encoder_loop, args=(state, jpeg, stop), daemon=True).start()
    ip = state.lan_ip or "<this device's IP>"
    log("Baballonia face camera address: http://%s:%d/stream" % (ip, args.port))
    log("control page (Start/Stop, status): http://%s:%d/  or on this device "
        "http://127.0.0.1:%d/   quit: Ctrl+C%s" % (ip, args.port, args.port,
                                                    "" if args.service else " or the Quit button"))

    try:
        if args.demo:
            demo_loop(state, args.demo, stop)
        else:
            camera_loop(state, stop)
    finally:
        stop.set()
        with state.cv:
            state.cv.notify_all()
        server.shutdown()
        log("bye")


if __name__ == "__main__":
    main()
