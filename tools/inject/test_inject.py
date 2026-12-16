"""Tests for the injector without a unit or firmware.
Run: python3 -m unittest test_inject   (from tools/inject/)

* agent.py against a fake /proc tree (SP16_PROC): its guards (nothing is written when a check fails), install and
  revert bytes, the data-area write limits, reading the original cave bytes from the "executable", and the revert on
  stdin EOF (agent run as a subprocess).
* patch.json: the hook word is `bl cave`, the cave's literal pool points at the converter, the vtable slot and the data
  area, and the layout fits the data area. With clang present, a fresh assembly of cave.s equals patch.json.
* inject.py: button names from the repository's input map, and the touch mapping round trip.
The fake process does not run the cave; what the cave does was shown in the emulator and on a unit
(docs/input-injection.md)."""
import json, os, shutil, struct, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agent, build_cave  # noqa: E402

PATCH = json.load(open(os.path.join(HERE, "patch.json")))
PID = 4242
TEXT = (0x00008000, 0x00b68000)
DATAMAP = (0x00f6e000, 0x00f6f000)
HOOK = int(PATCH["hook"]["va"], 16); CAVE = int(PATCH["cave"]["va"], 16); DATA = int(PATCH["data"]["va"], 16)
CAVE_NEW = bytes.fromhex(PATCH["cave"]["new"]); DLEN = PATCH["data"]["len"]
FILLER = bytes(range(256))[:len(CAVE_NEW)]      # stands in for the application file's bytes at the cave


class FakeProc(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        d = os.path.join(root, str(PID)); os.makedirs(os.path.join(d, "task", str(PID)))
        exe = os.path.join(root, "pdj", "EP085_Main_R"); os.makedirs(os.path.dirname(exe))
        with open(exe, "wb") as f:                       # file offset = va - 0x8000 (map offset 0 at 0x8000)
            f.truncate(TEXT[1] - TEXT[0]); f.seek(CAVE - TEXT[0]); f.write(FILLER)
        os.symlink(exe, os.path.join(d, "exe"))
        with open(os.path.join(d, "maps"), "w") as f:
            f.write("%08x-%08x r-xp 00000000 1f:05 4116       /root/pdj/EP085_Main_R\n" % TEXT)
            f.write("%08x-%08x rw-p 00b66000 1f:05 4116       /root/pdj/EP085_Main_R\n" % DATAMAP)
        with open(os.path.join(d, "task", str(PID), "status"), "w") as f:
            f.write("Name:\tEP085_Main_R\nState:\tS (sleeping)\n")
        self.mem = os.path.join(d, "mem")
        with open(self.mem, "wb") as f:
            f.truncate(DATAMAP[1])
        self.put(HOOK, bytes.fromhex(PATCH["hook"]["orig"]))
        self.put(CAVE, FILLER)
        agent.PROC = root
        self.root = root

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, a, b):
        with open(self.mem, "r+b") as f:
            f.seek(a); f.write(b)

    def get(self, a, n):
        with open(self.mem, "rb") as f:
            f.seek(a); return f.read(n)

    def args(self, cave_orig="from-exe", watchdog=60):
        p = PATCH
        return ["agent", str(PID), p["hook"]["va"][2:], p["hook"]["orig"], p["hook"]["new"], p["cave"]["va"][2:],
                cave_orig, p["cave"]["new"], p["data"]["va"][2:], str(DLEN), str(watchdog)]

    def agent(self, **kw):
        return agent.Agent(self.args(**kw))


class Agent(FakeProc):
    def test_cave_orig_from_exe(self):
        a = self.agent()
        self.assertEqual(a.cave_orig, FILLER)
        self.assertEqual(a.state(), ("clean", "orig", "orig", "zero"))

    def test_install_and_revert(self):
        a = self.agent()
        self.assertEqual(a.handle("INSTALL"), "OK installed")
        self.assertEqual(self.get(HOOK, 4), bytes.fromhex(PATCH["hook"]["new"]))
        self.assertEqual(self.get(CAVE, len(CAVE_NEW)), CAVE_NEW)
        self.assertEqual(a.handle("W %x 01000000" % DATA), "OK")
        self.assertEqual(a.handle("W %x ffff" % (DATA + 0x20 + 0x2c)), "OK")
        self.assertTrue(a.handle("STATUS").startswith("OK threads=1 S=1 armed=1"))
        r = a.handle("REVERT")
        self.assertEqual(r, "OK reverted clean orig orig zero")
        self.assertEqual(self.get(HOOK, 4), bytes.fromhex(PATCH["hook"]["orig"]))
        self.assertEqual(self.get(CAVE, len(CAVE_NEW)), FILLER)
        self.assertEqual(self.get(DATA, DLEN), bytes(DLEN))

    def test_refuses_when_hook_differs(self):
        self.put(HOOK, b"\0\0\0\0")
        a = self.agent()
        self.assertTrue(a.handle("STATE").startswith("OK partial other"))
        self.assertRaises(Exception, a.handle, "INSTALL")
        self.assertEqual(self.get(CAVE, len(CAVE_NEW)), FILLER)          # nothing written

    def test_refuses_when_cave_differs(self):
        self.put(CAVE + 8, b"\x55")
        a = self.agent()
        self.assertRaises(Exception, a.handle, "INSTALL")
        self.assertEqual(self.get(HOOK, 4), bytes.fromhex(PATCH["hook"]["orig"]))

    def test_refuses_dirty_data(self):
        self.put(DATA + 0x40, b"\x01")
        a = self.agent()
        self.assertRaises(Exception, a.handle, "INSTALL")
        self.assertEqual(self.get(HOOK, 4), bytes.fromhex(PATCH["hook"]["orig"]))

    def test_refuses_other_process(self):
        exe = os.path.join(self.root, str(PID), "exe"); os.remove(exe)
        os.symlink("/bin/sh", exe)
        self.assertRaises(Exception, self.agent)                           # refuses before reading anything
        self.assertRaises(Exception, self.agent(cave_orig=FILLER.hex()).guard_process)

    def test_write_limits(self):
        a = self.agent()
        self.assertEqual(a.handle("W %x 01" % DATA), "ERR not installed")
        a.handle("INSTALL")
        self.assertEqual(a.handle("W %x 01" % (DATA - 1)), "ERR outside data area")
        self.assertEqual(a.handle("W %x 0000" % (DATA + DLEN - 1)), "ERR outside data area")
        self.assertEqual(a.handle("W %x 00" % HOOK), "ERR outside data area")
        a.handle("REVERT")

    def test_revert_on_eof(self):
        argf = os.path.join(self.root, "args")
        with open(argf, "w") as f:
            f.write(" ".join(self.args()[1:]) + "\n")
        env = dict(os.environ, SP16_PROC=self.root)
        p = subprocess.run([sys.executable, os.path.join(HERE, "agent.py"), "@" + argf], input=b"INSTALL\n",
                           stdout=subprocess.PIPE, env=env, timeout=20)
        lines = p.stdout.decode().splitlines()
        self.assertTrue(lines[0].startswith("OK agent pid=%d state=clean" % PID), lines)
        self.assertEqual(lines[1], "OK installed")
        self.assertEqual(lines[2], "EOF reverted clean orig orig zero")
        self.assertEqual(self.get(HOOK, 4), bytes.fromhex(PATCH["hook"]["orig"]))


class Patch(unittest.TestCase):
    def test_hook_is_bl_cave(self):
        self.assertEqual(struct.pack("<I", build_cave.bl(HOOK, CAVE)).hex(), PATCH["hook"]["new"])
        self.assertEqual(PATCH["hook"]["orig"], struct.pack("<I", build_cave.bl(HOOK, build_cave.CONV)).hex())

    def test_cave_bounds_and_literals(self):
        self.assertLessEqual(len(CAVE_NEW), build_cave.CAVE_MAX)
        self.assertGreaterEqual(CAVE, build_cave.TEXT_END_FILE)
        self.assertLessEqual(CAVE + len(CAVE_NEW), build_cave.TEXT_MAP_END)
        self.assertEqual(struct.unpack_from("<III", CAVE_NEW, len(CAVE_NEW) - 12), (build_cave.CONV, build_cave.SLOT2, DATA))
        self.assertEqual(CAVE_NEW[:4], bytes.fromhex("f0412de9"))          # push {r4-r8, lr}
        self.assertEqual(CAVE_NEW[-16:-12], bytes.fromhex("f081bde8"))     # pop {r4-r8, pc}

    def test_layout(self):
        lay = PATCH["layout"]
        self.assertEqual(lay["val"] + 128, DLEN)
        self.assertEqual(lay["mask"] + 128, lay["val"])
        self.assertEqual(DATA & ~0xfff, (DATA + DLEN - 1) & ~0xfff)

    @unittest.skipUnless(shutil.which("clang"), "clang not installed")
    def test_assembly_matches(self):
        try:
            code = build_cave.assemble()
        except subprocess.CalledProcessError:
            self.skipTest("clang has no ARM target")
        self.assertEqual(build_cave.patch_dict(code), PATCH)


class Names(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import inject
        cls.inject = inject

    def test_buttons(self):
        B = self.inject.BUTTONS
        self.assertEqual(B["HOME"], (0x01, 3))
        self.assertEqual(B["FAVORITE"], B["HOME"])            # test-mode label
        self.assertEqual(B["SHIFT"], (0x02, 0))
        self.assertEqual(B["K1"], B["HOME"])
        self.assertEqual(B["PUSH"], (0x01, 1))
        self.assertEqual(self.inject.VOLUMES["MAIN OUT"], 1)

    def test_touch_round_trip(self):
        p = self.inject.TOUCH_160
        for px, py in ((400, 12), (600, 60), (40, 29), (700, 400)):
            raw = self.inject.px_to_raw(p, px, py)
            self.assertEqual(self.inject.raw_to_px(p, *raw), (px, py))
        self.assertEqual(self.inject.px_to_raw(p, 600, 60), (265, 147))
        self.assertRaises(ValueError, self.inject.px_to_raw, p, 0, 0)      # corner outside the valid raw range


if __name__ == "__main__":
    unittest.main()
