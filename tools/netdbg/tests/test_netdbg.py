#!/usr/bin/env python3
"""Firmware-free checks of tools/netdbg. Run from a plain checkout:

    python3 -m unittest discover -s tools/netdbg/tests -v

They check that feature.sh parses with `sh -n` and keeps its safety properties, that make_netdbg.py refuses to
build without a proper public key and never takes a private one, and (when dosfstools and mtools are installed)
that a build with a random TEST key is deterministic and contains exactly feature.sh, authorized_keys and the
dispatcher. Passing says nothing about a unit: see docs/upd-agent-guide/NETDBG.md for what was shown where.
"""
import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
NETDBG = os.path.dirname(HERE)
UPD = os.path.join(NETDBG, "..", "upd")
FEATURE = os.path.join(NETDBG, "feature", "feature.sh")
sys.path.insert(0, NETDBG)
sys.path.insert(0, UPD)
sys.path.insert(0, os.path.join(UPD, "autoexec"))
os.environ.setdefault("SP16_BASE", tempfile.mkdtemp(prefix="sp16-netdbg-test-base-"))

import make_netdbg  # noqa: E402

# A syntactically valid ssh-rsa public key line (random base64, not a real key; never used to log in).
TEST_PUB = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQC" + "A" * 300 + " test@example\n"


def write(path, text):
    with open(path, "w") as fh:
        fh.write(text)
    return path


class Feature(unittest.TestCase):
    def setUp(self):
        self.src = open(FEATURE).read()

    def test_sh_syntax(self):
        self.assertEqual(subprocess.run(["sh", "-n", FEATURE]).returncode, 0)

    def test_executable(self):
        self.assertTrue(os.access(FEATURE, os.X_OK))

    def test_key_only_ssh(self):
        self.assertIn("dropbear -s ", self.src)            # -s: password logins disabled
        self.assertNotIn("telnetd", self.src)               # no unauthenticated shell, opt-in or not

    def test_no_flash_tools(self):
        code = "\n".join(ln.split(" #")[0] for ln in self.src.splitlines() if not ln.lstrip().startswith("#"))
        for word in ("nandwrite", "flash_erase", "ubiformat", "ubimkvol", "ubirmvol", "ubiupdatevol",
                     "fw_setenv", "mtd_debug", "/dev/watchdog", "of=/dev/mtd", "of=/dev/mmcblk", "/root/data"):
            self.assertNotIn(word, code, word)

    def test_optional_parts_are_opt_in(self):
        self.assertIn('[ -f "$STICK/NETDBG_DIAG" ]', self.src)
        self.assertIn('[ -f "$STICK/NETDBG_PHYRESET" ]', self.src)
        before_diag = self.src.split('if [ -f "$STICK/NETDBG_DIAG" ]')[0]
        self.assertNotIn("gpio -o", before_diag)            # the PHY reset pulse only inside the diag block


class PubKey(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.td)

    def refuse(self, path):
        with self.assertRaises(make_netdbg.Refuse):
            make_netdbg.read_pubkey(path)

    def test_no_key(self):
        self.refuse(None)

    def test_missing_file(self):
        self.refuse(os.path.join(self.td, "nope.pub"))

    def test_private_key_refused(self):
        self.refuse(write(os.path.join(self.td, "id"), "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n-----END OPENSSH PRIVATE KEY-----\n"))

    def test_ed25519_refused(self):
        self.refuse(write(os.path.join(self.td, "e.pub"), "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI" + "B" * 40 + " x\n"))

    def test_two_lines_refused(self):
        self.refuse(write(os.path.join(self.td, "two.pub"), TEST_PUB + TEST_PUB))

    def test_garbage_refused(self):
        self.refuse(write(os.path.join(self.td, "g.pub"), "hello world\n"))

    def test_good_key(self):
        self.assertEqual(make_netdbg.read_pubkey(write(os.path.join(self.td, "k.pub"), TEST_PUB)), TEST_PUB)

    def test_cli_refuses_without_key(self):
        p = subprocess.run([sys.executable, "-I", os.path.join(NETDBG, "make_netdbg.py"), "build", "--out",
                            os.path.join(self.td, "out")], capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn("REFUSE", p.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.td, "out")))

    def test_stage(self):
        out = make_netdbg.stage(write(os.path.join(self.td, "k.pub"), TEST_PUB), os.path.join(self.td, "feat"))
        self.assertEqual(sorted(os.listdir(out)), ["authorized_keys", "feature.sh"])
        with open(os.path.join(out, "authorized_keys")) as fh:
            self.assertEqual(fh.read(), TEST_PUB)
        self.assertTrue(os.access(os.path.join(out, "feature.sh"), os.X_OK))


@unittest.skipUnless(all(shutil.which(t) for t in ("mkfs.fat", "mcopy", "mmd", "fsck.fat")),
                     "needs dosfstools and mtools")
class BuildWithTestKey(unittest.TestCase):
    """Builds with a random in-memory test key (load_key replaced), so no firmware or real key is needed."""

    def test_deterministic_and_contents(self):
        import make_autoexec
        import upd_crypto
        key = os.urandom(32)
        real = upd_crypto.load_key
        upd_crypto.load_key = lambda *a, **k: key
        try:
            td = tempfile.mkdtemp()
            feat = make_netdbg.stage(write(os.path.join(td, "k.pub"), TEST_PUB), os.path.join(td, "feat"))
            shas = []
            for i in range(2):
                out = os.path.join(td, "out%d" % i)
                with redirect_stdout(io.StringIO()):
                    make_autoexec.cmd_build(argparse.Namespace(feature=feat, out=out, nonce="0123456789ab"))
                shas.append(hashlib.sha256(open(os.path.join(out, "autoexec.bin"), "rb").read()).hexdigest())
            self.assertEqual(shas[0], shas[1])
            plain = upd_crypto.decrypt_cipher(open(os.path.join(td, "out0", "autoexec.bin"), "rb").read(), key)
            img = os.path.join(td, "plain.img")
            open(img, "wb").write(plain)
            listing = subprocess.run(["mdir", "-b", "-i", img, "::"], capture_output=True, text=True,
                                     env=dict(os.environ, MTOOLS_SKIP_CHECK="1")).stdout
            names = sorted(os.path.basename(x.strip()) for x in listing.splitlines() if x.strip())
            self.assertIn("autoexec.sh", names)
            self.assertNotIn("authorized_keys.pub", names)
            manifest = open(os.path.join(td, "out0", "manifest.json")).read()
            self.assertIn("authorized_keys", manifest)
            self.assertNotIn(key.hex(), manifest)
            shutil.rmtree(td)
        finally:
            upd_crypto.load_key = real


if __name__ == "__main__":
    unittest.main()
