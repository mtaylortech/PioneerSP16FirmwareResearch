"""Tests for tempo_write.py and code_patch.py against a fake /proc tree (no unit needed).
Run: python3 -m unittest test_ramwrite   (from tools/ramwrite/)

The fake process has a sparse `mem` file and a `maps` file; SP16_PROC points the tools at it. The tests check the
guards (nothing is written when a check fails) and the bytes written when they pass. They do not model the app
consuming the pending cell; that was observed on a unit (docs/ramwrite.md)."""
import io, os, struct, sys, tempfile, unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tempo_write, code_patch  # noqa: E402

PID = 4242
HEAP = (0x01000000, 0x01400000)
TEXT = (0x00008000, 0x00010000)
CM = 0x01234560


class FakeProc(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = os.path.join(self.tmp.name, str(PID)); os.makedirs(d)
        with open(os.path.join(d, 'maps'), 'w') as f:
            f.write('%08x-%08x r-xp 00000000 00:0d 4116       /root/pdj/EP085_Main_R\n' % TEXT)
            f.write('%08x-%08x rw-p 00000000 00:00 0          [heap]\n' % HEAP)
        self.mem = os.path.join(d, 'mem')
        with open(self.mem, 'wb') as f:
            f.truncate(HEAP[1])
        for m in (tempo_write, code_patch):
            m.PROC = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, a, b):
        with open(self.mem, 'r+b') as f:
            f.seek(a); f.write(b)

    def get(self, a, n):
        with open(self.mem, 'rb') as f:
            f.seek(a); return f.read(n)

    def run_tool(self, mod, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = mod.main(['x', str(PID)] + list(args))
        return rc, buf.getvalue()


class Tempo(FakeProc):
    def make_cm(self, at=CM, lo=60.0, hi=220.0, pending=0.0):
        self.put(at, struct.pack('<I', tempo_write.VT_160))
        self.put(at + 0xa0, struct.pack('<dd', lo, hi))
        self.put(at + 0xc8, struct.pack('<ddd', 120.0, 120.0, 120.0))
        self.put(at + 0xe0, struct.pack('<d', pending))

    def pending(self, at=CM):
        return struct.unpack('<d', self.get(at + 0xe0, 8))[0]

    def test_find_is_read_only(self):
        self.make_cm()
        rc, out = self.run_tool(tempo_write, 'find')
        self.assertEqual(rc, 0); self.assertIn('ClockManager 0x%x' % CM, out)
        self.assertEqual(self.pending(), 0.0)

    def test_write_by_scan(self):
        self.make_cm()
        rc, out = self.run_tool(tempo_write, '100')
        self.assertEqual(rc, 0); self.assertEqual(self.pending(), 100.0)

    def test_write_at_address(self):
        self.make_cm()
        rc, _ = self.run_tool(tempo_write, '99.5', 'at=%x' % CM)
        self.assertEqual(rc, 0); self.assertEqual(self.pending(), 99.5)

    def test_wrong_at_address_aborts(self):
        self.make_cm()
        rc, out = self.run_tool(tempo_write, '100', 'at=%x' % (CM + 4))
        self.assertEqual(rc, 2); self.assertIn('ABORT', out); self.assertEqual(self.pending(), 0.0)

    def test_bounds_must_match(self):
        self.make_cm(hi=200.0)
        rc, _ = self.run_tool(tempo_write, '100')
        self.assertEqual(rc, 2); self.assertEqual(self.pending(), 0.0)

    def test_two_candidates_abort(self):
        self.make_cm(); self.make_cm(at=CM + 0x1000)
        rc, out = self.run_tool(tempo_write, '100')
        self.assertEqual(rc, 2); self.assertIn('2 ClockManager candidates', out)
        self.assertEqual(self.pending(), 0.0); self.assertEqual(self.pending(CM + 0x1000), 0.0)

    def test_busy_pending_aborts(self):
        self.make_cm(pending=130.0)
        rc, _ = self.run_tool(tempo_write, '100')
        self.assertEqual(rc, 2); self.assertEqual(self.pending(), 130.0)

    def test_out_of_range_bpm_aborts(self):
        self.make_cm()
        for v in ('59.9', '220.1'):
            rc, _ = self.run_tool(tempo_write, v)
            self.assertEqual(rc, 2)
        self.assertEqual(self.pending(), 0.0)


class Patch(FakeProc):
    VA = 0x0000a430
    ORIG = bytes.fromhex('0520a0e1')
    NEW = bytes.fromhex('0020a0e3')

    def setUp(self):
        super().setUp(); self.put(self.VA, self.ORIG)

    def test_check_writes_nothing(self):
        rc, out = self.run_tool(code_patch, '%x' % self.VA, '0520a0e1', '0020a0e3', 'check')
        self.assertEqual(rc, 0); self.assertEqual(self.get(self.VA, 4), self.ORIG)

    def test_apply_and_revert(self):
        rc, _ = self.run_tool(code_patch, '%x' % self.VA, '0520a0e1', '0020a0e3')
        self.assertEqual(rc, 0); self.assertEqual(self.get(self.VA, 4), self.NEW)
        rc, _ = self.run_tool(code_patch, '%x' % self.VA, '0020a0e3', '0520a0e1')
        self.assertEqual(rc, 0); self.assertEqual(self.get(self.VA, 4), self.ORIG)

    def test_mismatch_aborts(self):
        rc, out = self.run_tool(code_patch, '%x' % self.VA, '0020a0e3', '0520a0e1')
        self.assertEqual(rc, 2); self.assertIn('bytes differ', out); self.assertEqual(self.get(self.VA, 4), self.ORIG)

    def test_outside_text_aborts(self):
        heap_va = HEAP[0] + 0x100; self.put(heap_va, self.ORIG)
        rc, out = self.run_tool(code_patch, '%x' % heap_va, '0520a0e1', '0020a0e3')
        self.assertEqual(rc, 2); self.assertEqual(self.get(heap_va, 4), self.ORIG)

    def test_unaligned_and_wrong_length_abort(self):
        for args in (('%x' % (self.VA + 2), '0520a0e1', '0020a0e3'), ('%x' % self.VA, '0520a0', '0020a0e3')):
            rc, _ = self.run_tool(code_patch, *args)
            self.assertEqual(rc, 2)
        self.assertEqual(self.get(self.VA, 4), self.ORIG)


if __name__ == '__main__':
    unittest.main()
