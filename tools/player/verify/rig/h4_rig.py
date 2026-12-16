"""Emulation rig wrapper (own code) for check_resmpl.py and check_fgpr.py, from the worker/critic loop (A-H000 part 2, A-H003, A-H004).
A-H004 rig (own code). Extends the A-H003 rig (h3_rig.py, copied unchanged into this folder; it runs .init_array
0x1229c before building the H011 PlayerRig). Observation-only hooks on the FGPR path:
  0xdd380  (bl 0xdcec4 in FGPR render 0xdd224)  FGPR this, n (+0x70), dst (r7), fields before the processing call
  0xdd384  (return from 0xdcec4)                FGPR engine output: n interleaved float32 L/R frames at dst
  inner+0x4f5a8 (input FIFO fill of the inner stretcher) before/after
Stand-ins: all of h3_rig / H011 (reader stand-in LEN 44100 float frames from VT.src_sample, E0 envelope, tempo provider,
bump malloc, pthread stubs, single thread, N = 64, 44.1 kHz). No worker job is run (none is needed: the stretch workers do not run the render, A-F004)."""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import h3_rig as HR                     # noqa: E402
import numpy as np                      # noqa: E402
from unicorn import arm_const as UA     # noqa: E402
F = np.float32
H = HR.H
u2f = HR.u2f
A = 0x50000


class Rig(HR.Rig):
    def __init__(self):
        HR.Rig.__init__(self)
        self.inner = self.e.u32(self.fgpr + A + 0x9e8)
        self.fg = []; self._cur = None
        e = self.e
        e.add_watch(0xdd380, self._pre); e.add_watch(0xdd384, self._post)
        self.p.snapshot("s")

    def d(self, off): return struct.unpack("<d", self.e.rd(self.fgpr + off, 8))[0]
    def i(self, off): return struct.unpack("<i", self.e.rd(self.fgpr + off, 4))[0]
    def f(self, off): return float(u2f(self.e.u32(self.fgpr + off)))

    def _pre(self, em):
        g = self.fgpr
        self._cur = dict(blk=self.p.blk, n=self.i(0x70), dst=em.r(7), pos=em.r(1),
                         spd=self.d(A + 0xa38), ratio=self.d(A + 0xa48), f74=self.f(0x74), f7c=self.f(0x7c),
                         f40=self.f(0x40), rd=self.i(A + 0x9ec), bc0=self.d(A + 0xbc0), c18=self.d(A + 0xc18),
                         bf0=self.d(A + 0xbf0), fill=struct.unpack("<i", self.e.rd(self.inner + 0x4f5a8, 4))[0])

    def _post(self, em):
        c = self._cur; n = c["n"]
        v = struct.unpack("<%df" % (2 * n), em.rd(c["dst"], 8 * n))
        c["L"] = np.array(v[0::2], dtype=F); c["R"] = np.array(v[1::2], dtype=F)
        c["rd_after"] = self.i(A + 0x9ec); c["fill_after"] = struct.unpack("<i", self.e.rd(self.inner + 0x4f5a8, 4))[0]; c["f74_after"] = self.f(0x74)
        self.fg.append(c); self._cur = None

    def fresh(self):
        HR.Rig.fresh(self); self.fg = []

    def out(self, ch="L"):
        return np.concatenate([c[ch] for c in self.fg]) if self.fg else np.zeros(0, F)
