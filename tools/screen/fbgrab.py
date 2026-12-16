#!/usr/bin/env python3
"""Grab the SP-16 screen over the netdbg SSH link and save it as PNG.

Read-only: runs `cat /dev/fbN` plus sysfs reads on the unit. No PIL needed.

  fbgrab.py                      -> sp16-YYYYmmdd-HHMMSS.png (fb0, the main LCD)
  fbgrab.py -o shot.png
  fbgrab.py --fb 1               -> the fb1 overlay plane (normally unused)
  fbgrab.py --count 5 --interval 2
  fbgrab.py --raw dump.raw       -> also keep the raw bytes

Format on 1.60: fb0 "DISP3 BG", 800x480, RGB565 little-endian
(R 11:5, G 5:6, B 0:5), stride 1600, single buffer (virtual 800x480, pan 0,0).
The script still reads virtual_size/stride/pan/bpp each time and crops the
visible page at the pan offset, in case that ever changes. There is no vsync
handshake: a grab taken during a redraw can show a half-drawn page; grab again.

Settings: SP16_KEY (default ~/.ssh/sp16_netdbg), SP16_HOST (default 10.16.16.2).
Details and evidence: docs/screen-capture.md.
"""
import argparse, os, struct, subprocess, sys, time, zlib

KEY = os.path.expanduser(os.environ.get("SP16_KEY", "~/.ssh/sp16_netdbg"))
HOST = "root@" + os.environ.get("SP16_HOST", "10.16.16.2")
CTL = "/tmp/sp16-ssh-%C"   # short path: a Unix socket path must stay under ~104 bytes (macOS $TMPDIR is too long)
SSH = ["ssh", "-i", KEY, "-o", "IdentitiesOnly=yes",
       "-o", "KexAlgorithms=+diffie-hellman-group1-sha1",
       "-o", "HostKeyAlgorithms=+ssh-rsa",
       "-o", "PubkeyAcceptedAlgorithms=+ssh-rsa",
       # the stick makes a new host key every boot; private point-to-point cable
       "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
       "-o", "LogLevel=ERROR", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
       # reuse one connection for repeated grabs (saves the ~0.4 s handshake)
       "-o", "ControlMaster=auto", "-o", "ControlPath=" + CTL, "-o", "ControlPersist=60",
       HOST]


def fetch_cmd(fb):
    d = "/sys/class/graphics/fb%d" % fb
    return ("for a in virtual_size stride pan bits_per_pixel mode name; do "
            "printf '%%s\\n' \"$(cat %s/$a)\"; done; cat /dev/fb%d" % (d, fb))


def grab(fb, ssh=None):
    """one read of /dev/fbN plus its sysfs geometry over SSH; returns a dict for to_rgb()"""
    out = subprocess.run((ssh or SSH) + [fetch_cmd(fb)], stdout=subprocess.PIPE, check=True).stdout
    return parse(out, fb)


def parse(out, fb=0):
    """split the fetch output (6 text lines, then the raw framebuffer) and read the geometry"""
    lines, pos = [], 0
    for _ in range(6):
        nl = out.index(b"\n", pos)
        lines.append(out[pos:nl].decode()); pos = nl + 1
    vw, vh = map(int, lines[0].split(","))
    stride = int(lines[1]); px, py = map(int, lines[2].split(","))
    bpp = int(lines[3]); mode = lines[4]; name = lines[5]
    w, h = vw, vh
    if mode.startswith(("D:", "U:", "V:", "S:")) and "x" in mode:   # e.g. D:800x480p-60
        w, h = map(int, mode[2:].split("p")[0].split("i")[0].split("x"))
    if fb != 0:
        h = min(h, vh)
    return dict(data=out[pos:], vw=vw, vh=vh, w=w, h=h, stride=stride,
                px=px, py=py, bpp=bpp, mode=mode, name=name)


def to_rgb(g):
    if g["bpp"] != 16:
        raise SystemExit("only RGB565 handled, got bpp=%d" % g["bpp"])
    data, stride, w, h = g["data"], g["stride"], g["w"], g["h"]
    rows = []
    for y in range(h):
        off = (g["py"] + y) * stride + g["px"] * 2
        px = struct.unpack_from("<%dH" % w, data, off)
        row = bytearray(1 + 3 * w)            # filter byte 0
        i = 1
        for v in px:
            r = (v >> 11) & 31; gg = (v >> 5) & 63; b = v & 31
            row[i] = (r << 3) | (r >> 2); row[i + 1] = (gg << 2) | (gg >> 4); row[i + 2] = (b << 3) | (b >> 2)
            i += 3
        rows.append(bytes(row))
    return b"".join(rows)


def write_png(path, w, h, raw):
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-o", "--out"); ap.add_argument("--fb", type=int, default=0)
    ap.add_argument("--count", type=int, default=1); ap.add_argument("--interval", type=float, default=2.0)
    ap.add_argument("--raw"); ap.add_argument("--dir", default="captures")
    a = ap.parse_args(argv)
    os.makedirs(a.dir, exist_ok=True)
    for n in range(a.count):
        t0 = time.time(); g = grab(a.fb); t1 = time.time()
        rgb = to_rgb(g); t2 = time.time()
        out = a.out if (a.out and a.count == 1) else os.path.join(
            a.dir, "sp16-fb%d-%s%s.png" % (a.fb, time.strftime("%Y%m%d-%H%M%S"), "-%d" % n if a.count > 1 else ""))
        write_png(out, g["w"], g["h"], rgb)
        if a.raw:
            open(a.raw if a.count == 1 else "%s.%d" % (a.raw, n), "wb").write(g["data"])
        print("%s  %dx%d %s pan=%d,%d stride=%d  fetch %.2fs convert %.2fs" % (
            out, g["w"], g["h"], g["name"], g["px"], g["py"], g["stride"], t1 - t0, t2 - t1))
        if n + 1 < a.count:
            time.sleep(a.interval)


if __name__ == "__main__":
    main()
