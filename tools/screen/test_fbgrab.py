"""Tests for fbgrab.py without a unit: parsing the fetch output, RGB565 expansion, cropping at the pan offset, PNG output.
Run: python3 -m unittest test_fbgrab   (from tools/screen/)"""
import os, struct, sys, tempfile, unittest, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fbgrab  # noqa: E402


def fetch_output(w, h, pixels, vw=None, vh=None, pan=(0, 0), mode=None, name="DISP3 BG"):
    """what the unit prints: six sysfs lines, then the raw framebuffer (RGB565 LE, stride = 2 * vw)"""
    vw = vw or w; vh = vh or h
    mode = "D:%dx%dp-60" % (w, h) if mode is None else mode
    head = "%d,%d\n%d\n%d,%d\n16\n%s\n%s\n" % (vw, vh, vw * 2, pan[0], pan[1], mode, name)
    return head.encode() + struct.pack("<%dH" % (vw * vh), *pixels)


class FbGrab(unittest.TestCase):
    def test_parse_geometry(self):
        g = fbgrab.parse(fetch_output(4, 2, [0] * 8))
        self.assertEqual((g["w"], g["h"], g["stride"], g["bpp"], g["px"], g["py"]), (4, 2, 8, 16, 0, 0))
        self.assertEqual(len(g["data"]), 16)

    def test_rgb565_expansion(self):
        # pure red, green, blue, white: full-scale channels must expand to 255, zero stays 0
        g = fbgrab.parse(fetch_output(4, 1, [0xF800, 0x07E0, 0x001F, 0xFFFF]))
        raw = fbgrab.to_rgb(g)
        self.assertEqual(raw[0], 0)                       # PNG filter byte
        self.assertEqual(list(raw[1:]), [255, 0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 255])

    def test_mid_values(self):
        # r=16/31, g=32/63, b=8/31 -> bit replication: 132, 130, 66
        v = (16 << 11) | (32 << 5) | 8
        raw = fbgrab.to_rgb(fbgrab.parse(fetch_output(1, 1, [v])))
        self.assertEqual(list(raw[1:]), [132, 130, 66])

    def test_crop_at_pan(self):
        # virtual 2x4, visible 2x2, panned to row 2: only rows 2-3 appear
        px = [0, 0, 0, 0, 0xFFFF, 0xFFFF, 0xF800, 0xF800]
        g = fbgrab.parse(fetch_output(2, 2, px, vw=2, vh=4, pan=(0, 2)))
        raw = fbgrab.to_rgb(g)
        self.assertEqual(list(raw), [0, 255, 255, 255, 255, 255, 255, 0, 255, 0, 0, 255, 0, 0])

    def test_png(self):
        g = fbgrab.parse(fetch_output(3, 2, [0x001F] * 6))
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "x.png")
            fbgrab.write_png(p, g["w"], g["h"], fbgrab.to_rgb(g))
            b = open(p, "rb").read()
        self.assertEqual(b[:8], b"\x89PNG\r\n\x1a\n")
        w, h, depth, ctype = struct.unpack(">IIBB", b[16:26])
        self.assertEqual((w, h, depth, ctype), (3, 2, 8, 2))
        i = b.index(b"IDAT"); n, = struct.unpack(">I", b[i - 4:i])
        self.assertEqual(zlib.decompress(b[i + 4:i + 4 + n]), (b"\x00" + b"\x00\x00\xff" * 3) * 2)

    def test_fetch_is_read_only(self):
        c = fbgrab.fetch_cmd(0)
        self.assertIn("cat /dev/fb0", c)
        for bad in (">", "dd ", "echo ", "tee"):
            self.assertNotIn(bad, c)


if __name__ == "__main__":
    unittest.main()
