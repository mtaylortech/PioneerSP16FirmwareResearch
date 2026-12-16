#!/usr/bin/env python3
"""Firmware-free checks of tools/netdbg/mac/check_backup.py, on synthetic images. Run from a plain checkout:

    python3 -m unittest discover -s tools/netdbg/tests -v

They build a fake FCB, environment block, UBI erase-counter headers and a tiny fake backup folder, and check that
the parsers read them and that main() reports problems with a non-zero exit. The FCB test uses the same checksum
rule as the tool, so it checks the parser, not the rule; the rule was checked against one real backup.
Passing says nothing about a unit or about any real backup.
"""
import binascii
import io
import os
import tempfile
from contextlib import redirect_stdout
import struct
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "mac"))
import check_backup as cb  # noqa: E402


def fake_fcb(fields, lead=12):
    words = [0] * 64
    words[1] = 0x20424346  # 'FCB '
    for name, idx in cb.FCB_FIELDS[1:]:
        if name in fields:
            words[idx] = fields[name]
    s = bytearray(struct.pack("<64I", *words))
    s[0:4] = struct.pack("<I", (~sum(s[4:])) & 0xFFFFFFFF)
    return b"\xff" * lead + bytes(s) + b"\x00" * (cb.RAW_PAGE - lead - len(s))


class FcbTest(unittest.TestCase):
    def test_reads_fields_and_checksum(self):
        page = fake_fcb({"firmware1_start_page": 0x200, "firmware2_start_page": 0x400, "pages_in_firmware1": 0x6f})
        f = cb.parse_fcb(page)
        self.assertTrue(f["checksum_ok"])
        self.assertEqual(f["struct_offset"], 12)
        self.assertEqual((f["firmware1_start_page"], f["firmware2_start_page"], f["pages_in_firmware1"]),
                         (0x200, 0x400, 0x6f))

    def test_detects_a_flipped_bit(self):
        page = bytearray(fake_fcb({"firmware1_start_page": 0x200}))
        page[12 + 4 * 26] ^= 0x01
        self.assertFalse(cb.parse_fcb(bytes(page))["checksum_ok"])
        self.assertEqual(cb.bit_diff(fake_fcb({"firmware1_start_page": 0x200}), bytes(page)), 1)

    def test_no_fingerprint(self):
        self.assertIsNone(cb.parse_fcb(b"\xff" * cb.RAW_PAGE))


class EnvTest(unittest.TestCase):
    def test_crc(self):
        body = b"bootdelay=0\x00kernel_bank=A\x00\x00".ljust(cb.ENV_SIZE - 4, b"\x00")
        block = struct.pack("<I", binascii.crc32(body) & 0xFFFFFFFF) + body
        self.assertTrue(cb.env_crc_ok(block))
        self.assertFalse(cb.env_crc_ok(block[:20] + b"X" + block[21:]))
        self.assertIsNone(cb.env_crc_ok(block[:100]))


class UbiTest(unittest.TestCase):
    def test_scan(self):
        def peb(ec, seq):
            h = b"UBI#" + b"\x01\x00\x00\x00" + struct.pack(">QII I", ec, 2048, 4096, seq)
            return h.ljust(cb.PEB, b"\xff")
        img = peb(3, 77) + peb(9, 77) + b"\xff" * cb.PEB
        r = cb.ubi_scan(img)
        self.assertEqual((r["pebs"], r["with_ec_header"], r["erased"], r["image_seq"], r["max_erase_counter"]),
                         (3, 2, 1, [77], 9))


class MainTest(unittest.TestCase):
    """main() on a tiny fake backup: it must list missing partitions and exit 1 on a bad environment CRC."""

    def run_main(self, env_ok):
        d = tempfile.mkdtemp(prefix="sp16-check-backup-")
        os.makedirs(os.path.join(d, "mtd"))
        os.makedirs(os.path.join(d, "info"))
        body = b"bootdelay=0\x00\x00".ljust(cb.ENV_SIZE - 4, b"\x00")
        crc = binascii.crc32(body) & 0xFFFFFFFF
        block = struct.pack("<I", crc if env_ok else crc ^ 1) + body
        open(os.path.join(d, "mtd", "mtd2_env.bin"), "wb").write(block + b"\xff" * (8 * cb.PEB - len(block)))
        open(os.path.join(d, "info", "proc_mtd.txt"), "w").write(
            'dev:    size   erasesize  name\nmtd1: 00100000 00020000 "reserve1"\nmtd2: 00100000 00020000 "env"\n')
        out = io.StringIO()
        with redirect_stdout(out):
            try:
                cb.main([d])
                code = 0
            except SystemExit as e:
                code = e.code
        return code, out.getvalue()

    def test_missing_partition_is_a_problem(self):
        code, out = self.run_main(env_ok=True)
        self.assertEqual(code, 1)
        self.assertIn("mtd1 has no image", out)

    def test_bad_env_crc_is_a_problem(self):
        code, out = self.run_main(env_ok=False)
        self.assertEqual(code, 1)
        self.assertIn("environment CRC not valid", out)


if __name__ == "__main__":
    unittest.main()
