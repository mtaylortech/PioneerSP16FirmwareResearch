#!/usr/bin/env python3
"""listen.py — log every Pro DJ Link packet (UDP 50000-50002) that reaches this computer. Sends nothing.

  listen.py <seconds> <logfile>

The computer needs an address in 169.254.0.0/16 on the cable to the SP-16 to hear its broadcasts
(macOS: `sudo ifconfig en0 alias 169.254.20.20 255.255.0.0`). The SP-16 announces itself every ~2 s.
"""
import select
import socket
import sys
import time


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    socks = []
    for port in (50000, 50001, 50002):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.bind(("0.0.0.0", port))
        socks.append((port, s))
    end = time.time() + float(sys.argv[1])
    n = 0
    with open(sys.argv[2], "w") as out:
        while time.time() < end:
            ready, _, _ = select.select([s for _, s in socks], [], [], 0.5)
            for s in ready:
                data, addr = s.recvfrom(4096)
                port = [p for p, x in socks if x is s][0]
                n += 1
                name = data[0x0b:0x1f].split(b"\0")[0].lstrip(b"\0") if len(data) > 0x1f else b""
                out.write("%.3f port %d from %s:%d len %d type %#04x name %r %s\n"
                          % (time.time(), port, addr[0], addr[1], len(data), data[10] if len(data) > 10 else -1,
                             name, data.hex()))
                out.flush()
    print("received", n)


if __name__ == "__main__":
    main()
