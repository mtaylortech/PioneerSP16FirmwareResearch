#!/usr/bin/env python3
"""Builds 128-byte SP-16 panel input records (type 1) for the boot chooser tests.
Layout from docs/control-panel/input-record.md: buttons 0x01-0x05, pad max 0x06+2i (BE),
touch x/y 0x2C/0x2E (BE, 0x3FF = none), push encoder 0x3C (s16 BE), pad min 0x3F+2i (BE),
CRC-16/X-25 over 0x00-0x7B stored little-endian at 0x7C."""
import os, struct, sys

def crc_x25(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc ^ 0xFFFF

assert crc_x25(b"123456789") == 0x906E

def record(btn=(0, 0, 0, 0, 0), pads=None, touch=(0x3FF, 0x3FF), enc0=0):
    r = bytearray(128)
    r[0] = 1
    r[1:6] = bytes(btn)
    pads = pads or {}
    for i in range(16):
        mx, mn = pads.get(i, (0, 0xFFFF))
        struct.pack_into(">H", r, 0x06 + 2 * i, mx)
        struct.pack_into(">H", r, 0x3F + 2 * i, mn)
    struct.pack_into(">HH", r, 0x2C, *touch)
    struct.pack_into(">h", r, 0x3C, enc0)
    r[0x78:0x7A] = b"\x66\x04"
    struct.pack_into("<H", r, 0x7C, crc_x25(r[:124]))
    return bytes(r)

N = record()
seqs = {
    "neutral": [N] * 3,
    "pad1": [N, N, record(pads={0: (600, 400)}), N],
    "pad2": [N, N, record(pads={1: (600, 400)}), N],
    "back": [N, N, record(btn=(0x04, 0, 0, 0, 0)), N],
    "tap_left": [N, N, record(touch=(200, 300)), record(touch=(205, 300)), N],
    "tap_right": [N, N, record(touch=(800, 300)), record(touch=(805, 300)), N],
    "enc_push": [N, N, record(enc0=1), record(enc0=1), record(btn=(0x02, 0, 0, 0, 0), enc0=1), N],
    "enc_only": [N, N, record(enc0=1), record(enc0=1)],
    "badcrc_pad1": [N, N, record(pads={0: (600, 400)})[:124] + b"\x00\x00\x00\x00", N],
    "held_pad1": [record(pads={0: (600, 400)})] * 3,
}
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
for k, v in seqs.items():
    open(os.path.join(out, k + ".bin"), "wb").write(b"".join(v))
print("wrote", len(seqs), "sequences")
