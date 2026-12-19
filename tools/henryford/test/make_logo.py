#!/usr/bin/env python3
"""Writes a 800x480 RGB565 stand-in 'boot logo' (a gradient) for the tests."""
import struct, sys
px = bytearray()
for y in range(480):
    for x in range(800):
        px += struct.pack("<H", ((x * 31 // 799) << 11) | ((y * 63 // 479) << 5) | 8)
open(sys.argv[1], "wb").write(px)
