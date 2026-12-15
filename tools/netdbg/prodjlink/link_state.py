#!/usr/bin/env python3
"""link_state.py — read the 1.60 application's Pro DJ Link sync state from a running SP-16, read-only.

  link_state.py find                 scan the heap for the NetworkManager object (a few minutes; prints its address)
  link_state.py read ADDR [--every S --count N]    decode the sync fields at ADDR (the address `find` printed)

It runs `dd if=/proc/<pid>/mem` on the unit over netdbg SSH and decodes the bytes on this computer. Reading
/proc/<pid>/mem as root does not stop or trace the application (no ptrace attach) and writes nothing. The heap is
read in 32 MB pieces with a pause between them. Addresses and offsets are for firmware 1.60 only
(EP085_Main_R SHA-256 3d1392a6…5464); the object address changes every boot. See docs/prodjlink.md.

Settings: SP16_KEY (default ~/.ssh/sp16_netdbg), SP16_HOST (default 10.16.16.2).
"""
import argparse
import os
import struct
import subprocess
import sys
import time

VTABLE = 0x92cd78        # NetworkManager primary vtable, 1.60 (static)
STATE_OFF = 0x1e0        # the ProDjLinkCallback handlers work on NetworkManager + 0x1e0 (static)
CHUNK_PAGES = 8192       # 32 MB


def ssh(cmd):
    key = os.environ.get("SP16_KEY", os.path.expanduser("~/.ssh/sp16_netdbg"))
    host = os.environ.get("SP16_HOST", "10.16.16.2")
    argv = ["ssh", "-i", key, "-o", "IdentitiesOnly=yes", "-o", "KexAlgorithms=+diffie-hellman-group1-sha1",
            "-o", "HostKeyAlgorithms=+ssh-rsa", "-o", "PubkeyAcceptedAlgorithms=+ssh-rsa",
            "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
            "-o", "ConnectTimeout=10", "-o", "BatchMode=yes", "root@" + host,
            "export PATH=/sbin:/usr/sbin:/bin:/usr/bin; " + cmd]
    return subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout


def pid():
    return int(ssh("pidof EP085_Main_R").split()[0])


def heap(p):
    for line in ssh("cat /proc/%d/maps" % p).decode().splitlines():
        if line.endswith("[heap]"):
            lo, hi = line.split()[0].split("-")
            return int(lo, 16), int(hi, 16)
    raise SystemExit("no [heap] mapping found")


def read(p, addr, length):
    page = addr // 4096
    n = (addr + length - page * 4096 + 4095) // 4096
    data = ssh("dd if=/proc/%d/mem bs=4096 skip=%d count=%d 2>/dev/null" % (p, page, n))
    off = addr - page * 4096
    return data[off:off + length]


def cmd_find(_a):
    p = pid()
    lo, hi = heap(p)
    pat = struct.pack("<I", VTABLE)
    page = lo // 4096
    while page * 4096 < hi:
        n = min(CHUNK_PAGES, (hi - page * 4096) // 4096)
        data = ssh("dd if=/proc/%d/mem bs=4096 skip=%d count=%d 2>/dev/null" % (p, page, n))
        i = data.find(pat)
        while i >= 0:
            if i % 4 == 0:
                obj = page * 4096 + i
                print("NetworkManager at %#x; state at %#x  ->  link_state.py read %#x" % (obj, obj + STATE_OFF, obj))
                return 0
            i = data.find(pat, i + 1)
        print("scanned to %#x" % ((page + n) * 4096), file=sys.stderr)
        page += n
        time.sleep(1)
    print("not found")
    return 1


def decode(b):
    u32 = lambda o: struct.unpack_from("<I", b, o)[0]
    src = {240: "INTERNAL", 241: "PRO DJ LINK", 242: "DIN MIDI", 243: "USB MIDI"}
    return {
        "sync_source(+0x654)": "%d %s" % (u32(0x654), src.get(u32(0x654), "?")),
        "link_sync_mode(+0x650)": u32(0x650),
        "master_player(+0x59c)": u32(0x59c),
        "master_fixed(+0x5a0)": b[0x5a0],
        "status_seen_players_1_4(+0x57c)": b[0x57c:0x580].hex(),
        "tempo_f32(+0x90)": round(struct.unpack_from("<f", b, 0x90)[0], 3),
        "tempo_f64(+0xa0)": round(struct.unpack_from("<d", b, 0xa0)[0], 3),
    }


def cmd_read(a):
    p = pid()
    obj = int(a.addr, 16)
    if struct.unpack("<I", read(p, obj, 4))[0] != VTABLE:
        sys.exit("no NetworkManager vtable at %#x (it moves every boot; run `find`)" % obj)
    for i in range(a.count):
        b = read(p, obj + STATE_OFF, 0x6a0)
        print(time.strftime("%H:%M:%S"), decode(b))
        if i + 1 < a.count:
            time.sleep(a.every)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("find")
    r = sub.add_parser("read")
    r.add_argument("addr")
    r.add_argument("--every", type=float, default=5)
    r.add_argument("--count", type=int, default=1)
    a = ap.parse_args()
    return {"find": cmd_find, "read": cmd_read}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
