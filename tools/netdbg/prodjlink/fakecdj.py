#!/usr/bin/env python3
"""fakecdj.py — act as one Pro DJ Link player (a "virtual CDJ") on the SP-16's link-local network, and log what
the SP-16 sends back.

  fakecdj.py --my-ip 169.254.20.20 --seconds 30 --log run.log                     keepalives only (announce)
  fakecdj.py --my-ip 169.254.20.20 --seconds 30 --log run.log --bpm 97 --status    act as tempo master at 97 BPM

WARNING: with --status this CHANGES THE SP-16'S TEMPO. With MACHINE SETTING > SYNC SOURCE SELECT = PRO DJ LINK and
MASTER PLAYER SELECT = AUTO, a 1.60 unit took this player as tempo master and followed its BPM (120 -> 97 on one
unit, 2026-12-15). It keeps the last tempo after the sender stops; set SYNC SOURCE SELECT back to INTERNAL (or
power-cycle) to get the project tempo back. Do not run it on a network with real DJ equipment in use: other
players could take it as master too.

What it sends (layouts from Deep Symmetry's public analysis, https://djl-analysis.deepsymmetry.org/):
  * type 0x06 keepalive, 54 bytes, port 50000, every 1.5 s (broadcast and unicast to --target);
  * with --bpm: type 0x28 beat packets, 96 bytes, port 50001, once per beat, starting 3 s in;
  * with --bpm and --status: type 0x0a CDJ status, 0xd4 bytes, port 50002, every 200 ms from 1 s in, with
    play/master/sync/on-air flags set, BPM x 100 and pitch 0 %.
The SP-16 only accepts player numbers 1-4 and only takes beats from the player it has chosen as master, so beats
without --status have no effect (docs/prodjlink.md).

The computer needs an address in 169.254.0.0/16 on the cable to the unit (macOS:
`sudo ifconfig en0 alias 169.254.20.20 255.255.0.0`, remove with `sudo ifconfig en0 -alias 169.254.20.20`).
Standard library only. Runs for at most 60 s per call.
"""
import argparse
import select
import socket
import struct
import sys
import time
import uuid

MAGIC = b"Qspt1WmJOL"
NAME = b"CDJ-2000NXS2"


def keepalive(dev, mac, ip):
    p = MAGIC + bytes([0x06, 0x00]) + NAME.ljust(20, b"\0") + bytes([0x01, 0x02]) + struct.pack(">H", 0x36)
    p += bytes([dev, 0x01]) + mac + socket.inet_aton(ip) + bytes([0x01, 0x00, 0x00, 0x00, 0x01, 0x00])
    assert len(p) == 0x36
    return p


def beat(dev, bpm, beat_in_bar):
    ms = int(60000 / bpm)
    p = MAGIC + bytes([0x28]) + NAME.ljust(20, b"\0") + bytes([0x01, 0x00, dev]) + struct.pack(">H", 0x3c)
    p += struct.pack(">IIIIII", ms, 2 * ms, (5 - beat_in_bar) * ms, 4 * ms, (9 - beat_in_bar) * ms, 8 * ms)
    p += b"\xff" * 24 + struct.pack(">I", 0x100000) + b"\0\0" + struct.pack(">H", int(round(bpm * 100)))
    p += bytes([beat_in_bar, 0, 0, dev])
    assert len(p) == 0x60
    return p


def status(dev, bpm, beat_no, beat_in_bar, counter):
    p = bytearray(0xd4)
    p[0:10] = MAGIC
    p[0x0a] = 0x0a
    p[0x0b:0x1f] = NAME.ljust(20, b"\0")
    p[0x1f], p[0x20], p[0x21] = 0x01, 0x03, dev
    p[0x22:0x24] = struct.pack(">H", 0xd4 - 0x24)
    p[0x24], p[0x27] = dev, 0x01                      # device number; activity
    p[0x7b] = 0x03                                    # P1: playing
    p[0x7c:0x80] = b"1.85"                            # firmware string
    p[0x89] = 0x40 | 0x20 | 0x10 | 0x08               # F: playing, master, synced, on-air
    p[0x8b] = 0x7a                                    # P2: playing
    p[0x8c:0x90] = struct.pack(">I", 0x100000)        # pitch 1: 0 %
    p[0x90:0x92] = b"\x80\x00"                        # Mv: rekordbox track loaded
    p[0x92:0x94] = struct.pack(">H", int(round(bpm * 100)))
    p[0x98:0x9c] = struct.pack(">I", 0x100000)        # pitch 2
    p[0x9d], p[0x9e], p[0x9f] = 0x09, 0x01, 0xff      # P3 playing forward; Mm master; Mh no hand-off
    p[0xa0:0xa4] = struct.pack(">I", beat_no)
    p[0xa4:0xa6] = b"\x01\xff"
    p[0xa6] = beat_in_bar
    p[0xc0:0xc4] = struct.pack(">I", 0x100000)
    p[0xc4:0xc8] = struct.pack(">I", 0x100000)
    p[0xc8:0xcc] = struct.pack(">I", counter)
    p[0xcc] = 0x0f
    return bytes(p)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--my-ip", required=True, help="this computer's 169.254.x.x address on the cable")
    ap.add_argument("--target", default="169.254.255.255", help="unicast copy target (the SP-16's address), default broadcast only")
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--log", required=True)
    ap.add_argument("--device", type=int, default=2, help="player number 1-4 (default 2)")
    ap.add_argument("--bpm", type=float)
    ap.add_argument("--status", action="store_true", help="also send CDJ status as tempo master (changes the unit's tempo)")
    ap.add_argument("--mac", help="12 hex digits; default: a locally administered address derived from this host")
    a = ap.parse_args()
    if not 1 <= a.device <= 4:
        sys.exit("--device must be 1-4")
    if not 0 < a.seconds <= 60:
        sys.exit("--seconds must be 1-60")
    mac = bytes.fromhex(a.mac) if a.mac else bytes([0x02]) + uuid.getnode().to_bytes(6, "big")[1:]
    bcast = "169.254.255.255"
    socks = {}
    for port in (50000, 50001, 50002):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.bind(("0.0.0.0", port))
        socks[port] = s
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    tx.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    tx.bind((a.my_ip, 0))
    dests = [bcast] + ([a.target] if a.target != bcast else [])
    log = open(a.log, "w")
    t0 = time.time()
    next_ka, next_beat, next_st = t0, t0 + 3, t0 + 1
    bib, beat_no, cnt, sent, got = 1, 0, 0, 0, 0
    while time.time() - t0 < a.seconds:
        now = time.time()
        if now >= next_ka:
            for d in dests:
                tx.sendto(keepalive(a.device, mac, a.my_ip), (d, 50000))
            sent += 1
            next_ka += 1.5
            log.write("%8.3f SENT keepalive\n" % (now - t0))
        if a.bpm and now >= next_beat:
            for d in dests:
                tx.sendto(beat(a.device, a.bpm, bib), (d, 50001))
            log.write("%8.3f SENT beat %d @ %.2f\n" % (now - t0, bib, a.bpm))
            beat_no += 1
            bib = bib % 4 + 1
            next_beat += 60.0 / a.bpm
        if a.bpm and a.status and now >= next_st:
            cnt += 1
            st = status(a.device, a.bpm, beat_no, (bib - 2) % 4 + 1, cnt)
            for d in dests:
                tx.sendto(st, (d, 50002))
            next_st += 0.2
        ready, _, _ = select.select(list(socks.values()), [], [], 0.02)
        for s in ready:
            data, addr = s.recvfrom(4096)
            if addr[0] == a.my_ip:
                continue                                  # our own broadcast
            port = [p for p, x in socks.items() if x is s][0]
            got += 1
            kind = data[10] if len(data) > 10 else -1
            log.write("%8.3f RECV port %d from %s:%d len %d type %#04x %s\n"
                      % (time.time() - t0, port, addr[0], addr[1], len(data), kind, data.hex()))
        log.flush()
    print("sent %d keepalives; received %d packets from others; log %s" % (sent, got, a.log))


if __name__ == "__main__":
    main()
