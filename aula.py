#!/usr/bin/env python3
"""Linux control tool for the AULA F75 Max (USB 0c45:800a, Sonix).

Protocol reverse engineered from the vendor Windows driver (DeviceDriver.exe 1.0.0.5):
  * Commands: 64-byte feature reports (report ID 0) on the vendor interface with
    usage page 0xFF13 (USB interface 3). Every transaction is
        04 18            begin
        <command packets>
        04 02            end / apply
  * Bulk data: 4096-byte output reports (report ID 0) on the vendor interface with
    usage page 0xFF68 (USB interface 2), each followed by a 64-byte input read.

Only works over USB cable (the driver also uses the 2.4G dongle 05ac:024f; not handled here).
"""
import argparse
import datetime
import fcntl
import glob
import os
import select
import sys
import time

VID, PID = 0x0C45, 0x800A
CMD_IFACE, DATA_IFACE = 3, 2
CMD_DELAY = 0.035          # <cmd_delaytime value="35"/>
SCREEN_W = SCREEN_H = 128  # <screen width="128" height="128"/>
GIF_HEADER = 256           # gif_headlength
GIF_MAX_FRAMES = 255
PAGE = 4096

# Lighting mode ids, named from observation on real hardware (default firmware mode is 11).
MODES = {
    'off': 0,          # backlight off
    'static': 1,       # static rainbow
    'single-on': 2,    # reactive: typed key lights up
    'static2': 3,      # static rainbow (second variant)
    'raindrops': 4,    # raindrops / moving rainbow
    'sparkle': 5,      # random keys flash random colours
    'colourful': 6,    # moving rainbow
    'breath': 7,       # single-colour breathing (red by default)
    'spectrum': 8,     # rainbow breathing
    'outward': 9,      # rainbow spreading from the centre
    'wave-down': 10,   # rainbow wave top to bottom
    'default': 11,     # factory default effect
    'pinwheel': 12,    # rotating rainbow pinwheel
    'row': 13,         # reactive: typed key lights up its row
    'scatter': 14,     # reactive: rainbow scatters around the typed key
    'ripple': 15,      # reactive: colour ripple from the typed key
    'shoot': 16,       # lines shooting left to right
    'wave': 17,        # wave
    'flow': 18,        # moving wave
    'gradient': 19,    # rainbow gradient
}


def parse_mode(s):
    if s.isdigit():
        return int(s)
    try:
        return MODES[s.lower()]
    except KeyError:
        raise argparse.ArgumentTypeError(f'unknown mode {s!r}; use 0-19 or one of: {", ".join(MODES)}')


def _ioc(dir_, nr, size):
    return (dir_ << 30) | (size << 16) | (ord('H') << 8) | nr


def HIDIOCSFEATURE(n): return _ioc(3, 0x06, n)
def HIDIOCGFEATURE(n): return _ioc(3, 0x07, n)


def find_hidraw(iface):
    """Return /dev/hidrawN for the keyboard's given USB interface number."""
    for node in sorted(glob.glob('/sys/class/hidraw/hidraw*')):
        dev = os.path.realpath(os.path.join(node, 'device'))
        try:
            uevent = open(os.path.join(dev, 'uevent')).read()
        except OSError:
            continue
        if f'HID_ID=0003:{VID:08X}:{PID:08X}' not in uevent:
            continue
        # parent dir looks like .../6-2.1:1.3 -> interface 3
        usb_if = os.path.basename(os.path.dirname(dev))
        if usb_if.rsplit('.', 1)[-1] == str(iface):
            return '/dev/' + os.path.basename(node)
    return None


class Keyboard:
    def __init__(self, verbose=False):
        self.verbose = verbose
        cmd, data = find_hidraw(CMD_IFACE), find_hidraw(DATA_IFACE)
        if not cmd or not data:
            sys.exit('AULA F75 Max (0c45:800a) not found. Is it plugged in by USB cable?')
        try:
            self.cmd = os.open(cmd, os.O_RDWR)
            self.data = os.open(data, os.O_RDWR)
        except PermissionError:
            sys.exit(f'No permission for {cmd}/{data}. Install the udev rule (see README).')
        if verbose:
            print(f'command: {cmd}  data: {data}')

    def _log(self, tag, b):
        if self.verbose:
            print(f'{tag} {bytes(b[:16]).hex(" ")}{" …" if len(b) > 16 else ""}')

    def send(self, payload, read_ack=True):
        """Send one 64-byte command packet as a feature report; return the reply."""
        pkt = bytearray(65)
        pkt[1:1 + len(payload)] = payload
        time.sleep(CMD_DELAY)
        self._log('>', pkt[1:])
        fcntl.ioctl(self.cmd, HIDIOCSFEATURE(65), bytes(pkt))
        if not read_ack:
            return None
        time.sleep(CMD_DELAY)
        buf = bytearray(65)
        fcntl.ioctl(self.cmd, HIDIOCGFEATURE(65), buf)
        self._log('<', buf[1:])
        return bytes(buf[1:])

    def send_page(self, page):
        """Send one 4096-byte data page as an output report, then read the 64-byte reply."""
        assert len(page) == PAGE
        os.write(self.data, b'\x00' + page)
        r, _, _ = select.select([self.data], [], [], 0.3)
        return os.read(self.data, 64) if r else None

    def begin(self):
        self.send(b'\x04\x18')

    def end(self):
        self.send(b'\x04\x02')

    # ---- features ---------------------------------------------------------

    def set_time(self, when=None, slot=1):
        t = when or datetime.datetime.now()
        self.begin()
        p = bytearray(64); p[0:2] = b'\x04\x28'; p[8] = 1
        self.send(p)
        p = bytearray(64)
        p[1] = slot
        p[2] = 0x5A
        p[3:9] = bytes([t.year % 2000, t.month, t.day, t.hour, t.minute, t.second])
        p[10] = (t.isoweekday() % 7)          # Windows wDayOfWeek: Sunday = 0
        self.send(p)
        self.end()

    def set_light(self, mode, brightness=5, speed=3, direction=0, colorful=1, rgb=(255, 255, 255)):
        self.begin()
        p = bytearray(64); p[0:2] = b'\x04\x13'; p[8] = 1
        self.send(p)
        p = bytearray(64)
        p[0] = mode
        if mode != 0:
            p[1:4] = bytes(rgb)
            p[8] = colorful
            p[9] = brightness
            p[10] = speed
            p[11] = direction
        p[14:16] = b'\xaa\x55'
        self.send(p)
        self.end()
        self.send(b'\x04\xf0')

    def upload_screen(self, blob, slot=1, progress=True):
        pages = (len(blob) + PAGE - 1) // PAGE
        blob = blob + b'\xff' * (pages * PAGE - len(blob))
        self.begin()
        p = bytearray(64); p[0:2] = b'\x04\x72'; p[2] = slot
        p[8:10] = pages.to_bytes(2, 'little')
        self.send(p)
        for i in range(pages):
            self.send_page(blob[i * PAGE:(i + 1) * PAGE])
            if progress:
                print(f'\rupload {100 * (i + 1) // pages:3d}%', end='', flush=True)
        if progress:
            print()
        self.end()


def build_screen_blob(path, byteswap=False, fit='cover'):
    """Image/GIF -> [256-byte header][frames as 128x128 RGB565]."""
    from PIL import Image, ImageOps, ImageSequence
    im = Image.open(path)
    frames, delays = [], []
    for fr in ImageSequence.Iterator(im):
        f = fr.convert('RGB')
        if fit == 'cover':
            f = ImageOps.fit(f, (SCREEN_W, SCREEN_H), Image.LANCZOS)
        else:
            f = ImageOps.pad(f, (SCREEN_W, SCREEN_H), Image.LANCZOS, color=(0, 0, 0))
        frames.append(f)
        delays.append(fr.info.get('duration', im.info.get('duration', 100)) or 100)
        if len(frames) == GIF_MAX_FRAMES:
            print(f'warning: truncated to {GIF_MAX_FRAMES} frames', file=sys.stderr)
            break
    header = bytearray(b'\xff' * GIF_HEADER)
    header[0] = len(frames)
    for i, d in enumerate(delays):
        header[1 + i] = max(1, min(255, int(d) // 2))   # driver stores delay/2
    body = bytearray()
    order = 'big' if byteswap else 'little'
    for f in frames:
        px = f.tobytes()
        for i in range(0, len(px), 3):
            r, g, b = px[i], px[i + 1], px[i + 2]
            body += (((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)).to_bytes(2, order)
    return bytes(header + body), len(frames)


def parse_rgb(s):
    s = s.lstrip('#')
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('-v', '--verbose', action='store_true', help='hex-dump every packet')
    sub = ap.add_subparsers(dest='cmd', required=True)

    sub.add_parser('find', help='show which hidraw nodes belong to the keyboard')

    t = sub.add_parser('time', help='sync the screen clock to this PC')
    t.add_argument('--slot', type=int, default=1)

    l = sub.add_parser('light', help='set backlight mode')
    l.add_argument('mode', type=parse_mode, help='mode name or id 0-19: ' + ', '.join(MODES))
    l.add_argument('-b', '--brightness', type=int, default=5, help='0-5')
    l.add_argument('-s', '--speed', type=int, default=3, help='0-5')
    l.add_argument('-d', '--direction', type=int, default=0)
    l.add_argument('-c', '--color', type=parse_rgb, help='RRGGBB (turns off rainbow)')

    g = sub.add_parser('screen', help='upload an image or GIF to the TFT screen')
    g.add_argument('file')
    g.add_argument('--slot', type=int, default=1)
    g.add_argument('--swap', action='store_true', help='big-endian RGB565 (try if colours look wrong)')
    g.add_argument('--fit', choices=['cover', 'pad'], default='cover')
    g.add_argument('--dry-run', action='store_true', help='only build the blob and save it next to the file')

    r = sub.add_parser('raw', help='send raw hex command(s) inside a begin/end transaction')
    r.add_argument('packets', nargs='+', help='e.g. "04 13 00 00 00 00 00 00 01"')
    r.add_argument('--no-wrap', action='store_true', help='do not add 04 18 / 04 02')

    a = ap.parse_args()

    if a.cmd == 'find':
        print('command (if3):', find_hidraw(CMD_IFACE))
        print('data    (if2):', find_hidraw(DATA_IFACE))
        return

    if a.cmd == 'screen':
        blob, n = build_screen_blob(a.file, a.swap, a.fit)
        print(f'{n} frame(s), {len(blob)} bytes, {(len(blob) + PAGE - 1) // PAGE} pages')
        if a.dry_run:
            out = a.file + '.bin'
            open(out, 'wb').write(blob)
            print('wrote', out)
            return

    kb = Keyboard(a.verbose)
    if a.cmd == 'time':
        kb.set_time(slot=a.slot)
        print('clock synced')
    elif a.cmd == 'light':
        kw = dict(brightness=a.brightness, speed=a.speed, direction=a.direction)
        if a.color:
            kw.update(colorful=0, rgb=a.color)
        kb.set_light(a.mode, **kw)
        print('lighting set')
    elif a.cmd == 'screen':
        kb.upload_screen(blob, slot=a.slot)
        print('screen uploaded')
    elif a.cmd == 'raw':
        if not a.no_wrap:
            kb.begin()
        for p in a.packets:
            reply = kb.send(bytes.fromhex(p))
            print('reply:', reply.hex(' ') if reply else None)
        if not a.no_wrap:
            kb.end()


if __name__ == '__main__':
    main()
