#!/usr/bin/env python3
"""Encode and decode TORAIZ SP-16 control-panel frames (firmware 1.60).

The 1.60 application and the panel microcontroller PANELCOM2 exchange 128-byte
frames over /dev/subucom_spi0.1:

* input record (panel -> app), byte 0 = 1: buttons, pads, volumes, the
  0x2C/0x2E "touch" pair, encoders, hard-mute status;
* output frame (app -> panel), byte 0 = 2: 32 RGB LEDs, 35 single LEDs, a few
  flags, 0xAA at 0x77.

Both carry CRC-16/X-25 over bytes 0x00-0x7B, stored little-endian at 0x7C.
Multi-byte input values travel high byte first.

The touch strip is NOT in that record. It has its own device, /dev/cdc_spi2.0,
with 4-byte messages; parse_strip() decodes them (P-F62, physical unit).

The layout is documented in docs/control-panel/ (finding IDs P-Fxx). It was
worked out statically from the 1.60 application and the panel MCU firmware and
checked by running the unchanged 1.60 application in a user-mode emulator.
Parts were then checked on one physical 1.60 unit (2026-12-15, P-F56-P-F64 in
docs/control-panel/real-unit.md): the record rate, PLAY/STOP, pads 1-4, the six
encoders and their sign, MASTER, and the touch strip. The default values that
build_input() uses (untouched pad min 0xFFFF, touch 0x03FF) are what the
emulator work assumed; on the real unit an untouched pad reports small min and
max values and the 0x2C/0x2E pair idles near 0 (P-F58, P-F63). Control names
are the application's own test-mode labels; on the unit, PLAY, STOP, PAD 1-4,
the six encoders and MASTER matched the printed controls.

Standard library only. Contains no firmware bytes: only offsets, bit positions
and names. Run `python3 panel_frames.py selftest` or the unit tests.
"""
import struct
import sys

FRAME_LEN = 128
CRC_LEN = 0x7C          # CRC covers 0x00..0x7B
CRC_OFF = 0x7C          # stored little-endian at 0x7C..0x7D
TYPE_INPUT = 1
TYPE_OUTPUT = 2
OUTPUT_MARKER_OFF = 0x77
OUTPUT_MARKER = 0xAA
PANELCOM1_WORD = (0x66, 0x04)   # input 0x78, 0x79: constant from PANELCOM1 ROM (P-F21)


def crc_x25(data):
    """CRC-16/X-25: reflected poly 0x8408, init 0xFFFF, final XOR 0xFFFF.
    Check value: crc_x25(b"123456789") == 0x906E (P-F32, P-F33)."""
    crc = 0xFFFF
    for b in bytes(data):
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc ^ 0xFFFF


def seal(frame):
    """Write the CRC of bytes 0x00..0x7B at 0x7C (little-endian). Returns bytes."""
    f = bytearray(frame)
    if len(f) != FRAME_LEN:
        raise ValueError("frame must be 128 bytes")
    struct.pack_into("<H", f, CRC_OFF, crc_x25(f[:CRC_LEN]))
    return bytes(f)


def crc_ok(frame):
    return len(frame) == FRAME_LEN and crc_x25(frame[:CRC_LEN]) == struct.unpack_from("<H", frame, CRC_OFF)[0]


# --------------------------------------------------------------------------
# Input record (type 1)
# --------------------------------------------------------------------------

# (byte, bit) -> (button id k, label). P-F06, P-F08; emulated P-F37, P-F45. Labels are the test-mode screen labels,
# except k1: the test mode calls it FAVORITE, but it is the panel's HOME button (pressed on a real unit, P-F71).
BUTTON_BITS = {}
_names = ["BACK", "HOME", "TRACK", "MUTE", "SLICE", "SCALE",                 # k0-5
          "SHIFT", "REC", "STOP", "PLAY", "HOLD", "MODE", "SCENE", "PATTERN",    # k6-13
          "K14 (unnamed)", "ACTIVE", "USB STOP",                                 # k14-16
          "BAR 1", "BAR 2", "BAR 3", "BAR 4"]                                    # k17-20
_names += ["STEP %d" % i for i in range(1, 17)]                                  # k21-36
BUTTON_NAMES = dict(enumerate(_names))
for _bit in range(2, 8):
    BUTTON_BITS[(0x01, _bit)] = _bit - 2            # k0-5
for _bit in range(8):
    BUTTON_BITS[(0x02, _bit)] = 6 + _bit            # k6-13
    BUTTON_BITS[(0x03, _bit)] = 21 + _bit           # k21-28 STEP 1-8
    BUTTON_BITS[(0x04, _bit)] = 29 + _bit           # k29-36 STEP 9-16
for _bit in range(4):
    BUTTON_BITS[(0x05, _bit)] = 17 + _bit           # k17-20 BAR 1-4
for _bit in range(4, 7):
    BUTTON_BITS[(0x05, _bit)] = 14 + _bit - 4       # k14-16 (relayed from PANELCOM1, P-F21)
BUTTON_POS = {k: pos for pos, k in BUTTON_BITS.items()}

ENC_PUSH_BIT = (0x01, 1)          # push switch of encoder 0 (PUSH ENCODER)
PAD_MAX_OFF = 0x06                # u16 BE, pad i at 0x06 + 2i: highest reading since last report
PAD_MIN_OFF = 0x3F                # u16 BE, pad i at 0x3F + 2i (odd-aligned): lowest reading
VOLUME_OFFS = (0x26, 0x28, 0x2A)  # ids 0, 1, 2: DRIVE, MAIN OUT, HIGH PASS CUTOFF (P-F09; panel labels P-F71)
VOLUME_NAMES = ("DRIVE", "MAIN OUT", "HIGH PASS CUTOFF")   # test-mode labels: DSF DRIVE, MASTER, DSF HIGHPASS
VOLUME_INVERTED = (True, False, True)   # app uses 1023 - v for 0x26 and 0x2A (P-F35, P-F38)
TOUCH_OFFS = (0x2C, 0x2E)         # "touch" x, y (UITouchPanel); 0x03FF/0x03FF = the interceptor's neutral value.
                                  # NOT the touch strip; idles near 0 on a real unit (P-F63)
STRIP_LEN = 4                     # /dev/cdc_spi2.0 message: [position 0-127, 0x80 down / 0x00 release, 0, 0]
ENCODER_OFFS = {0: 0x3C, 1: 0x30, 2: 0x32, 3: 0x34, 4: 0x36, 5: 0x38, 6: 0x3A}   # s16 BE counters
HARD_MUTE_BIT = (0x3E, 0)


def build_input(buttons=(), pads_max=None, pads_min=None, volumes=(0, 0, 0), touch=(0x3FF, 0x3FF),
                encoders=None, encoder_push=False, hard_mute=False, tail=PANELCOM1_WORD, rec_type=TYPE_INPUT):
    """Build a CRC-valid input record as PANELCOM2 sends it (wire order).

    buttons: iterable of button ids k (0-36) or names. pads_max / pads_min: 16 raw values each
    (PANELCOM2 sends max 0 / min 0xFFFF for an untouched pad). volumes: 3 raw 10-bit values.
    encoders: dict id -> raw s16 counter (the app works on frame-to-frame differences)."""
    f = bytearray(FRAME_LEN)
    f[0] = rec_type
    by_name = {v: k for k, v in BUTTON_NAMES.items()}
    for b in buttons:
        k = by_name[b] if isinstance(b, str) else b
        byte, bit = BUTTON_POS[k]
        f[byte] |= 1 << bit
    if encoder_push:
        f[ENC_PUSH_BIT[0]] |= 1 << ENC_PUSH_BIT[1]
    if hard_mute:
        f[HARD_MUTE_BIT[0]] |= 1 << HARD_MUTE_BIT[1]
    pads_max = pads_max or [0] * 16
    pads_min = pads_min or [0xFFFF] * 16
    for i in range(16):
        struct.pack_into(">H", f, PAD_MAX_OFF + 2 * i, pads_max[i])
        struct.pack_into(">H", f, PAD_MIN_OFF + 2 * i, pads_min[i])
    for off, v in zip(VOLUME_OFFS, volumes):
        struct.pack_into(">H", f, off, v)
    for off, v in zip(TOUCH_OFFS, touch):
        struct.pack_into(">H", f, off, v)
    for eid, v in (encoders or {}).items():
        struct.pack_into(">h", f, ENCODER_OFFS[eid], v)
    if tail:
        f[0x78], f[0x79] = tail
    return seal(f)


def parse_input(rec):
    """Decode a wire-order input record into a dict (raw values plus the app's view of them)."""
    rec = bytes(rec)
    if len(rec) != FRAME_LEN:
        raise ValueError("record must be 128 bytes")
    out = {"type": rec[0], "crc_ok": crc_ok(rec),
           "accepted_by_app": crc_ok(rec) and rec[0] == TYPE_INPUT}
    out["buttons"] = sorted(k for (byte, bit), k in BUTTON_BITS.items() if rec[byte] >> bit & 1)
    out["button_names"] = [BUTTON_NAMES[k] for k in out["buttons"]]
    out["encoder_push"] = bool(rec[0x01] >> 1 & 1)
    out["pads_max"] = [struct.unpack_from(">H", rec, PAD_MAX_OFF + 2 * i)[0] for i in range(16)]
    out["pads_min"] = [struct.unpack_from(">H", rec, PAD_MIN_OFF + 2 * i)[0] for i in range(16)]
    raw = [struct.unpack_from(">H", rec, o)[0] for o in VOLUME_OFFS]
    out["volumes_raw"] = raw
    out["volumes_app"] = [(1023 - v) & 0xFFFF if inv else v for v, inv in zip(raw, VOLUME_INVERTED)]
    out["touch"] = [struct.unpack_from(">H", rec, o)[0] for o in TOUCH_OFFS]
    out["encoders_raw"] = {eid: struct.unpack_from(">h", rec, o)[0] for eid, o in sorted(ENCODER_OFFS.items())}
    out["hard_mute"] = bool(rec[0x3E] & 1)
    out["unused_bits_set"] = [n for n, v in (("0x01 b0", rec[1] & 1), ("0x05 b7", rec[5] >> 7),
                                              ("0x3E b1-7", rec[0x3E] >> 1)) if v]
    out["tail_0x78"] = rec[0x78:0x7C].hex()
    return out


def parse_strip(msg):
    """Decode one 4-byte touch-strip message from /dev/cdc_spi2.0 (P-F62, physical unit).

    Byte 0 is the position, 0-127, with the bottom end of the strip = 127 and the top end = 0.
    Byte 1 is 0x80 while a finger is down or moving and 0x00 in the single message sent on release.
    The application reads it as (127 - b0) | b1 << 8 (P-F05), so its value runs 0 (bottom) to 127 (top)."""
    msg = bytes(msg)
    if len(msg) != STRIP_LEN:
        raise ValueError("strip message must be 4 bytes")
    return {"position": msg[0], "touching": msg[1] == 0x80, "app_value": 127 - msg[0],
            "app_word": ((127 - msg[0]) & 0xFF) | msg[1] << 8, "extra": msg[2:].hex()}


def encoder_delta(prev_counter, new_counter):
    """The app's per-frame encoder step: (s16)(new - prev) (P-F07)."""
    d = (new_counter - prev_counter) & 0xFFFF
    return d - 0x10000 if d & 0x8000 else d


# --------------------------------------------------------------------------
# Output frame (type 2)
# --------------------------------------------------------------------------

def rgb_offset(k):
    """RGB LED k (0-31): k0-15 at 0x31 + 3k (step keys, StepController),
    k16-31 at 0x01 + 3(k-16) (pads, PadController). P-F27; provider classes likely."""
    if not 0 <= k < 32:
        raise ValueError(k)
    return 0x31 + 3 * k if k < 16 else 0x01 + 3 * (k - 16)


# Single LED k -> ((on byte, bit), (second byte, bit) or None, provider class). P-F27 + registrant map (likely).
SINGLE_LEDS = {
    0: ((0x63, 4), (0x6A, 4), "PadController"),
    1: ((0x63, 1), (0x6A, 1), "PadController"),
    2: ((0x63, 2), (0x6A, 2), "PadController"),
    3: ((0x63, 3), (0x6A, 3), "PadController"),
    4: ((0x63, 7), None, "(no provider registered)"),
    5: ((0x63, 6), (0x6A, 6), "TransportController"),
    6: ((0x63, 5), (0x6A, 5), "TransportController"),
    7: ((0x64, 4), (0x6B, 4), "TransportController"),
    8: ((0x64, 6), (0x6B, 6), "StepController"),
    9: ((0x64, 5), (0x6B, 5), "StepController"),
    10: ((0x63, 0), (0x6A, 0), "RibbonController"),
    11: ((0x64, 1), None, "RibbonController"),
    12: ((0x64, 0), None, "RibbonController"),
    13: ((0x64, 2), None, "RibbonController"),
    14: ((0x64, 3), None, "RibbonController"),
    23: ((0x65, 3), None, "DaveSmithController"),
    24: ((0x65, 2), None, "InOutMediaController"),
    25: ((0x65, 0), None, "InOutMediaController"),
    34: ((0x65, 1), None, "DaveSmithController"),
}
for _k in range(15, 23):
    SINGLE_LEDS[_k] = ((0x62, _k - 15), None, "RibbonController")
for _k, _bit in zip(range(26, 30), range(4, 8)):
    SINGLE_LEDS[_k] = ((0x61, _bit), (0x69, _bit), "StepController")
for _k, _bit in zip(range(30, 34), range(0, 4)):
    SINGLE_LEDS[_k] = ((0x61, _bit), (0x69, _bit), "StepController")


def build_output(rgb=None, on=(), flag=(), b66=0, b67=0, b68=0, b6e=4):
    """Build a frame as the 1.60 app does: zeroed, byte 0 = 2, payload, 0xAA at 0x77, CRC.
    rgb: dict k -> (c0, c1, c2). on: LED ids that are on. flag: ids whose second bit is set
    (the app sets it only as on AND flag, so it is masked with `on` here)."""
    f = bytearray(FRAME_LEN)
    f[0] = TYPE_OUTPUT
    for k, c in (rgb or {}).items():
        o = rgb_offset(k)
        f[o:o + 3] = bytes(c)
    on = set(on)
    for k in on:
        (byte, bit), _, _ = SINGLE_LEDS[k]
        f[byte] |= 1 << bit
    for k in set(flag) & on:
        second = SINGLE_LEDS[k][1]
        if second is None:
            raise ValueError("LED %d has no second bit" % k)
        f[second[0]] |= 1 << second[1]
    f[0x66] |= b66 & 1
    f[0x67] |= b67 & 1
    f[0x68] |= b68 & 1
    f[0x6E] = b6e
    f[OUTPUT_MARKER_OFF] = OUTPUT_MARKER
    return seal(f)


def parse_output(frame):
    frame = bytes(frame)
    if len(frame) != FRAME_LEN:
        raise ValueError("frame must be 128 bytes")
    out = {"type": frame[0], "crc_ok": crc_ok(frame), "marker_ok": frame[OUTPUT_MARKER_OFF] == OUTPUT_MARKER}
    out["rgb"] = {k: tuple(frame[rgb_offset(k):rgb_offset(k) + 3]) for k in range(32)}
    out["on"] = sorted(k for k, ((b, bit), _, _) in SINGLE_LEDS.items() if frame[b] >> bit & 1)
    out["second"] = sorted(k for k, (_, s, _) in SINGLE_LEDS.items() if s and frame[s[0]] >> s[1] & 1)
    out["b66"], out["b67"], out["b68"] = frame[0x66] & 1, frame[0x67] & 1, frame[0x68] & 1
    out["b6e"] = frame[0x6E]
    used = set(range(0x01, 0x6F)) | {0x00, 0x77, 0x7C, 0x7D}
    out["nonzero_unused"] = [hex(i) for i in range(FRAME_LEN) if i not in used and frame[i]]
    return out


# --------------------------------------------------------------------------

def _selftest():
    assert crc_x25(b"123456789") == 0x906E
    rec = build_input(buttons=["PLAY", "STEP 1"], volumes=(256, 300, 5), encoders={1: 3})
    p = parse_input(rec)
    assert p["accepted_by_app"] and p["button_names"] == ["PLAY", "STEP 1"]
    assert rec[0x02] == 0x08 and rec[0x03] == 0x01           # P-F37: PLAY = 0x02 b3, STEP 1 = 0x03 b0
    assert p["volumes_app"] == [767, 300, 1018]              # P-F38: 0x26 = 256 -> 767
    # F41 emulated idle frame, bytes 0x61-0x6E
    f = bytearray(FRAME_LEN); f[0] = 2; f[0x77] = 0xAA
    f[0x61:0x6F] = bytes.fromhex("10 00 7f 71 00 01 00 00 00 5f 70 00 00 04")
    o = parse_output(seal(f))
    assert o["on"] == [0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 12, 26] and 6 not in o["second"]
    assert o["second"] == [0, 1, 2, 3, 5, 7, 8, 9, 10] and o["b66"] == 1 and o["b6e"] == 4
    print("selftest OK")


def _main(argv):
    if len(argv) < 2 or argv[1] not in ("decode-input", "decode-output", "selftest"):
        print("usage: panel_frames.py decode-input HEX | decode-output HEX | selftest")
        return 2
    if argv[1] == "selftest":
        _selftest()
        return 0
    data = bytes.fromhex("".join(argv[2:]))
    res = parse_input(data) if argv[1] == "decode-input" else parse_output(data)
    for k, v in res.items():
        print("%-18s %s" % (k, v))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
