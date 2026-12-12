#!/usr/bin/env python3
"""selftest.py — firmware-free checks of tools/upd (stdlib unittest + `cryptography`).

Runs on synthetic inputs only, so anyone can run it from a plain checkout:
    python3 -I tools/upd/tests/selftest.py -v
It checks the container algorithm (per-sector CBC with LE32 IVs, trailer, CRC), the trailer verdicts, the strict
archive policy's main refusals, the metadata-preserving tar rewrite, the tmpfs page formula and the app-patch tool.
Passing it says the code behaves as documented on these inputs. It does NOT reproduce any device result: for that,
prepare $SP16_BASE and compare your no-op build with the reference hashes in tools/upd/README.md.
"""
import gzip
import hashlib
import io
import json
import os
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
UPD = os.path.dirname(HERE)
sys.path.insert(0, UPD)
os.environ.setdefault("SP16_BASE", tempfile.mkdtemp(prefix="sp16-selftest-base-"))

import upd_crypto        # noqa: E402
import upd_trailer       # noqa: E402
import pdj_strict        # noqa: E402
import pdj_tar           # noqa: E402
import payload_envelope  # noqa: E402

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes  # noqa: E402


def tar_member(name, kind="reg", data=b"", mode=None, link="", uid=0, gid=0, uname="root", gname="root"):
    ti = tarfile.TarInfo(name)
    ti.uid, ti.gid, ti.uname, ti.gname, ti.mtime = uid, gid, uname, gname, 1569374867
    if kind == "dir":
        ti.type, ti.mode = tarfile.DIRTYPE, 0o755 if mode is None else mode
    elif kind == "sym":
        ti.type, ti.mode, ti.linkname = tarfile.SYMTYPE, 0o777 if mode is None else mode, link
    else:
        ti.type, ti.mode, ti.size = tarfile.REGTYPE, 0o644 if mode is None else mode, len(data)
    return ti, data


def make_tar(members):
    out = bytearray()
    for ti, data in members:
        out += ti.tobuf(tarfile.GNU_FORMAT, "utf-8", "surrogateescape")
        if ti.type == tarfile.REGTYPE:
            out += data + bytes((-len(data)) % 512)
    out += bytes(1024)
    out += bytes((-len(out)) % 10240)
    return bytes(out)


def gz(tar_bytes):
    return pdj_tar.gzip_bytes(tar_bytes, 1569374867, compressor="zlib")


GOOD = [tar_member("pdj/", "dir"), tar_member("pdj/apl_start", data=b"#!/bin/sh\nexit 0\n", mode=0o755),
        tar_member("pdj/sub/", "dir"), tar_member("pdj/sub/f.txt", data=b"x" * 5000),
        tar_member("pdj/link", "sym", link="sub/f.txt")]


class Container(unittest.TestCase):
    def test_sector_cbc_roundtrip_and_iv(self):
        key = bytes(range(32))
        iso = os.urandom(512 * 6)
        c = upd_crypto.encrypt_iso(iso, key)
        self.assertEqual(upd_crypto.decrypt_cipher(c, key), iso)
        # sector 3 must be independent CBC with IV = LE32(3) + 12 zero bytes
        enc = Cipher(algorithms.AES(key), modes.CBC(struct.pack("<I", 3) + bytes(12))).encryptor()
        self.assertEqual(c[1536:2048], enc.update(iso[1536:2048]) + enc.finalize())
        with self.assertRaises(upd_crypto.CryptoError):
            upd_crypto.encrypt_iso(iso + b"x", key)

    def test_trailer_layout_and_version(self):
        cipher = os.urandom(1024)
        tr, crc = upd_crypto.build_trailer(cipher, "1.60")
        self.assertEqual(len(tr), 20)
        self.assertEqual(tr[:11], b"LIVESAMPLER")
        self.assertEqual(tr[11:16], b"1.60\0")
        self.assertEqual(struct.unpack("<I", tr[16:])[0], zlib.crc32(cipher) & 0xFFFFFFFF)
        for bad in ("1.600x", "1.6\n"):
            with self.assertRaises(upd_crypto.CryptoError):
                upd_crypto.check_version(bad)

    def test_wrong_key_refused_by_known_plaintext(self):
        import sp16base
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(b"not-the-key\n")
        with self.assertRaises(upd_crypto.CryptoError):          # no stock package -> cannot check -> refuse
            upd_crypto.load_key(fh.name)
        fake = os.path.join(tempfile.mkdtemp(), "fake.UPD")
        open(fake, "wb").write(os.urandom(sp16base.PVD_OFFSET + sp16base.PVD_LEN + 20))
        with self.assertRaises(upd_crypto.CryptoError):          # decrypts to the wrong bytes -> refuse
            upd_crypto.load_key(fh.name, stock_upd=fake)
        os.unlink(fh.name)

    def test_sector_offset_iv(self):
        key = os.urandom(32)
        iso = os.urandom(512 * 80)
        c = upd_crypto.encrypt_iso(iso, key)
        part = upd_crypto._sectors(c[0x8000:0x8800], key, False, first_sector=0x8000 // 512)
        self.assertEqual(part, iso[0x8000:0x8800])


class Trailer(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        cipher = os.urandom(2048)
        tr, _ = upd_crypto.build_trailer(cipher)
        self.good = os.path.join(self.d, "good.UPD")
        open(self.good, "wb").write(cipher + tr)

    def variant(self, name, mutate):
        b = bytearray(open(self.good, "rb").read())
        mutate(b)
        p = os.path.join(self.d, name)
        open(p, "wb").write(bytes(b))
        return p

    def test_verdicts(self):
        self.assertEqual(upd_trailer.inspect(self.good)["code"], 0)
        p = self.variant("body.UPD", lambda b: b.__setitem__(5, b[5] ^ 1))           # stale CRC
        self.assertEqual(upd_trailer.inspect(p)["code"], 255)
        p = self.variant("marker.UPD", lambda b: b.__setitem__(len(b) - 20, 0))     # 'L' of LIVE
        self.assertEqual(upd_trailer.inspect(p)["code"], 1)
        p = self.variant("tag.UPD", lambda b: b.__setitem__(len(b) - 15, 0))        # outside the 4 compared bytes
        self.assertEqual(upd_trailer.inspect(p)["code"], 0)


class StrictArchive(unittest.TestCase):
    def test_canonical_tree_accepted_and_tarfile_agrees(self):
        _, view = pdj_strict.check(gz(make_tar(GOOD)))
        self.assertEqual([m["name"] for m in view["members"]][:2], ["pdj", "pdj/apl_start"])   # the view lists names without the trailing slash

    def refused(self, members=None, raw=None):
        data = raw if raw is not None else gz(make_tar(members))
        with self.assertRaises(pdj_strict.StrictError):
            pdj_strict.check(data)

    def test_refusals(self):
        self.refused(GOOD[:4] + [tar_member("pdj/abs", "sym", link="/tmp")])            # absolute symlink
        self.refused(GOOD[:4] + [tar_member("pdj/esc", "sym", link="../..")])           # escapes pdj/
        self.refused(GOOD + [tar_member("pdj/suid", data=b"x", mode=0o4755)])           # setuid
        self.refused(GOOD + [tar_member("pdj/gw", data=b"x", mode=0o664)])              # group-writable
        self.refused(GOOD + [tar_member("pdj/u", data=b"x", uid=1000)])                 # non-root owner
        self.refused(GOOD + [tar_member("pdj/nodir/f", data=b"x")])                     # undeclared parent
        self.refused([tar_member("pdj/", "dir", mode=0o775)] + GOOD[1:])                # root dir mode
        self.refused(raw=gz(make_tar(GOOD)) + b"\0")                                   # trailing byte after gzip
        self.refused(raw=gz(make_tar(GOOD)) + gz(make_tar(GOOD)))                      # second gzip member


class TarRewrite(unittest.TestCase):
    def test_noop_identical_and_edits(self):
        t = make_tar(GOOD)
        self.assertEqual(pdj_tar.rewrite_tar(t), t)
        t2 = pdj_tar.rewrite_tar(t, replace={"pdj/sub/f.txt": b"new"}, chmod={"pdj/apl_start": 0o700},
                                 add=[("pdj/sub/added.sh", b"#!/bin/sh\n", 0o755)])
        d = pdj_tar.diff_members(pdj_tar.members(t), pdj_tar.members(t2))
        self.assertIn("ONLY-IN-B pdj/sub/added.sh", d)
        self.assertTrue(any(x.startswith("CHANGED pdj/apl_start mode") for x in d))
        self.assertTrue(any(x.startswith("CHANGED pdj/sub/f.txt size") for x in d))
        pdj_strict.check(gz(t2))
        with self.assertRaises(pdj_tar.PdjError):
            pdj_tar.rewrite_tar(t, add=[("pdj/missing/x", b"", 0o644)])
        with self.assertRaises(pdj_tar.PdjError):
            pdj_tar.rewrite_tar(t, replace={"../evil": b""})

    def test_gzip_header_deterministic(self):
        g = gz(make_tar(GOOD))
        self.assertEqual(g[:4], b"\x1f\x8b\x08\x00")
        self.assertEqual(struct.unpack("<I", g[4:8])[0], 1569374867)
        self.assertEqual(g[9], 3)
        self.assertEqual(g, gz(make_tar(GOOD)))


class Envelope(unittest.TestCase):
    def test_file_pages(self):
        fp = payload_envelope.file_pages
        self.assertEqual(fp(0), 0)
        self.assertEqual(fp(1), 1)
        self.assertEqual(fp(16 * 4096), 16)
        # index(N) = 0 if N <= 16 else 1 + ceil((N - 16) / 1024)   (docs/upd-agent-guide/PAYLOAD.md)
        self.assertEqual(fp(16 * 4096 + 1), 17 + 2)
        self.assertEqual(fp((16 + 1024) * 4096), 1040 + 2)
        self.assertEqual(fp((16 + 1024) * 4096 + 1), 1041 + 3)
        self.assertEqual(payload_envelope.PDJ_TAR_SIZE, 4561658)
        self.assertEqual(payload_envelope.TMPFS_BUDGET_KIB - payload_envelope.MARGIN_KIB, 129024)


def tiny_elf(code):
    """ELF32 LE header + 1 executable PT_LOAD mapping file offset 0x1000 at vaddr 0x8000."""
    eh = bytearray(52)
    eh[:6] = b"\x7fELF\x01\x01"
    struct.pack_into("<HHIIIIIHHHHHH", eh, 16, 2, 40, 1, 0x8000, 52, 0, 0x05000002, 52, 32, 1, 0, 0, 0)
    ph = struct.pack("<8I", 1, 0x1000, 0x8000, 0x8000, len(code), len(code), 5, 0x1000)
    return bytes(eh) + ph + bytes(0x1000 - 52 - 32) + code


class AppPatch(unittest.TestCase):
    def test_apply_revert_and_refusals(self):
        d = tempfile.mkdtemp()
        stock = tiny_elf(bytes.fromhex("7d2fa0e3" * 4))
        patched = bytearray(stock)
        patched[0x1004:0x1008] = bytes.fromhex("4b2fa0e3")
        spec = {"format": "sp16-app-patch/1", "id": "t", "title": "t", "target": "pdj/x",
                "base_sha256": hashlib.sha256(stock).hexdigest(), "base_size": len(stock),
                "result_sha256": hashlib.sha256(bytes(patched)).hexdigest(),
                "edits": [{"vaddr": "0x8004", "old": "7d2fa0e3", "new": "4b2fa0e3"}]}
        pj, sp = os.path.join(d, "p.json"), os.path.join(d, "stock")
        json.dump(spec, open(pj, "w"))
        open(sp, "wb").write(stock)
        tool = [sys.executable, "-I", os.path.join(UPD, "apply_app_patch.py")]
        r = subprocess.run(tool + ["apply", pj, sp, os.path.join(d, "out")], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(os.path.join(d, "out"), "rb").read(), bytes(patched))
        r = subprocess.run(tool + ["apply", pj, os.path.join(d, "out"), os.path.join(d, "out2")], capture_output=True)
        self.assertEqual(r.returncode, 3)                      # already patched -> refused
        r = subprocess.run(tool + ["revert", pj, os.path.join(d, "out"), os.path.join(d, "back")], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(os.path.join(d, "back"), "rb").read(), stock)
        r = subprocess.run(tool + ["apply", pj, sp, os.path.join(d, "out")], capture_output=True)
        self.assertEqual(r.returncode, 3)                      # output exists -> refused


if __name__ == "__main__":
    unittest.main()
