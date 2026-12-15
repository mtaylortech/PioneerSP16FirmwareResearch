"""Unit tests for panel_frames.py. Run: python3 -m unittest test_panel_frames (from tools/panel/).

The expected values are the ones the research observed or derived (finding IDs P-Fxx in
docs/control-panel/). They test this codec's consistency with those findings; they are not a
substitute for a check on a physical SP-16."""
import struct
import unittest

import panel_frames as pf


class Crc(unittest.TestCase):
    def test_check_value(self):
        self.assertEqual(pf.crc_x25(b"123456789"), 0x906E)          # P-F32/P-F33

    def test_crc_range_and_order(self):
        rec = bytearray(pf.build_input())
        self.assertTrue(pf.crc_ok(rec))
        rec[0x7E] ^= 0xFF                                            # outside the CRC: still valid (P-F32)
        self.assertTrue(pf.crc_ok(rec))
        rec[0x7B] ^= 0x01                                            # inside: rejected
        self.assertFalse(pf.crc_ok(rec))
        rec = bytearray(pf.build_input())
        lo, hi = rec[0x7C], rec[0x7D]
        rec[0x7C], rec[0x7D] = hi, lo                                # big-endian CRC: rejected
        self.assertEqual(pf.crc_ok(rec), lo == hi)


class Input(unittest.TestCase):
    def test_button_bits(self):
        # Emulated mapping (P-F37, P-F45): bit -> button id
        cases = {(0x02, 3): 9, (0x03, 0): 21, (0x02, 0): 6, (0x02, 7): 13, (0x05, 5): 15, (0x01, 4): 2}
        for (byte, bit), k in cases.items():
            rec = pf.build_input(buttons=[k])
            self.assertEqual(rec[byte], 1 << bit)
            self.assertEqual(pf.parse_input(rec)["buttons"], [k])

    def test_all_37_buttons_distinct(self):
        self.assertEqual(sorted(pf.BUTTON_BITS.values()), list(range(37)))
        self.assertEqual(len(pf.BUTTON_POS), 37)

    def test_pads_big_endian_and_odd_min_block(self):
        mx = [0] * 16; mn = [0xFFFF] * 16
        mx[3] = 0x0180; mn[3] = 0x0123
        rec = pf.build_input(pads_max=mx, pads_min=mn)
        self.assertEqual(rec[0x0C:0x0E], b"\x01\x80")                # pad 3 = 0x06 + 6 (P-F38)
        self.assertEqual(rec[0x45:0x47], b"\x01\x23")                # pad 3 min at 0x3F + 6
        p = pf.parse_input(rec)
        self.assertEqual(p["pads_max"][3], 384)
        self.assertEqual(p["pads_min"][3], 0x123)

    def test_volume_inversion(self):
        p = pf.parse_input(pf.build_input(volumes=(256, 300, 5)))
        self.assertEqual(p["volumes_app"], [767, 300, 1018])          # P-F38 and the converter run

    def test_encoders(self):
        rec = pf.build_input(encoders={1: 3, 3: -2, 0: 7})
        self.assertEqual(struct.unpack_from(">h", rec, 0x30)[0], 3)
        self.assertEqual(struct.unpack_from(">h", rec, 0x34)[0], -2)  # encoder 3 (P-F38)
        self.assertEqual(struct.unpack_from(">h", rec, 0x3C)[0], 7)   # push encoder 0
        self.assertEqual(pf.encoder_delta(0x7FFF, -0x8000), 1)         # wraps as s16
        self.assertEqual(pf.encoder_delta(5, 2), -3)

    def test_type_gate(self):
        self.assertFalse(pf.parse_input(pf.build_input(rec_type=0))["accepted_by_app"])   # P-F32
        self.assertFalse(pf.parse_input(pf.build_input(rec_type=2))["accepted_by_app"])
        self.assertTrue(pf.parse_input(pf.build_input())["accepted_by_app"])

    def test_tail_word(self):
        rec = pf.build_input()
        self.assertEqual(rec[0x78:0x7A], b"\x66\x04")                # P-F21


class Output(unittest.TestCase):
    def test_layout_counts(self):
        offs = [pf.rgb_offset(k) + i for k in range(32) for i in range(3)]
        self.assertEqual(sorted(offs), list(range(0x01, 0x61)))      # 96 bytes, no overlap
        self.assertEqual(len(pf.SINGLE_LEDS), 35)
        ons = {v[0] for v in pf.SINGLE_LEDS.values()}
        self.assertEqual(len(ons), 35)
        seconds = [v[1] for v in pf.SINGLE_LEDS.values() if v[1]]
        self.assertEqual(len(seconds), 18)                           # P-F27: 18 second bits

    def test_second_bit_rule(self):
        # 0x69 = 0x61 + 8, 0x6A = 0x63 + 7, 0x6B = 0x64 + 7, same bit (P-F27)
        for k, (on, second, _) in pf.SINGLE_LEDS.items():
            if second:
                self.assertEqual(second[1], on[1])
                self.assertEqual(second[0] - on[0], {0x61: 8, 0x63: 7, 0x64: 7}[on[0]])

    def test_step1_and_play_emulated(self):
        # P-F49: STEP 1 -> k0 colour (69,6,0) at 0x31-0x33; PLAY -> 0x6A b5, playhead, 0x61 b0 (k30)
        f = pf.build_output(rgb={0: (69, 6, 0)})
        self.assertEqual(f[0x31:0x34], bytes([69, 6, 0]))
        f = pf.build_output(rgb={0: (74, 74, 74)}, on=[6, 30], flag=[6])
        self.assertTrue(f[0x6A] & 0x20 and f[0x61] & 0x01)

    def test_frame_constants(self):
        f = pf.build_output()
        self.assertEqual(f[0], 2)
        self.assertEqual(f[0x77], 0xAA)                              # 0x77, not 0x7F (P-F27)
        self.assertEqual(f[0x7E:0x80], b"\x00\x00")
        self.assertTrue(pf.crc_ok(f))
        self.assertEqual(pf.parse_output(f)["nonzero_unused"], [])

    def test_emulated_idle_frame(self):
        # P-F41 idle bytes 0x61-0x6E from the emulator
        f = bytearray(pf.build_output())
        f[0x61:0x6F] = bytes.fromhex("10 00 7f 71 00 01 00 00 00 5f 70 00 00 04")
        o = pf.parse_output(pf.seal(f))
        self.assertEqual(o["on"], [0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 12, 26])
        self.assertEqual(o["second"], [0, 1, 2, 3, 5, 7, 8, 9, 10])
        self.assertEqual((o["b66"], o["b6e"]), (1, 4))


class Strip(unittest.TestCase):
    """Touch strip on /dev/cdc_spi2.0 (P-F62, observed on a physical 1.60 unit)."""

    def test_bottom_touch(self):
        s = pf.parse_strip(bytes([127, 0x80, 0, 0]))                 # bottom end, finger down
        self.assertEqual((s["position"], s["touching"], s["app_value"]), (127, True, 0))

    def test_top_release(self):
        s = pf.parse_strip(bytes([0, 0x00, 0, 0]))                   # top end, release message
        self.assertEqual((s["position"], s["touching"], s["app_value"]), (0, False, 127))
        self.assertEqual(s["app_word"], 127)                         # (127 - b0) | b1 << 8 (P-F05)

    def test_length(self):
        with self.assertRaises(ValueError):
            pf.parse_strip(b"\x00\x80\x00")


if __name__ == "__main__":
    unittest.main()
