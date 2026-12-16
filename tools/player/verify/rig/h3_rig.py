"""Emulation rig wrapper (own code) for check_resmpl.py and check_fgpr.py, from the worker/critic loop (A-H000 part 2, A-H003, A-H004).
A-H003 rig (own code; copied/extended from A-H000 part-2 p2_rig.py, which is not edited).
Real 1.60 PlayerUnit + PPM + TimeStretchManager from tools/seq/verify H011 PlayerRig (imported read-only).
Differences from p2_rig: the emulator runs .init_array entry 0x1229c (FGPR constants, A-F004) BEFORE the H011 rig is
built (H011 itself runs 0x12cd0); extra observation-only hooks for A-H003:
  Scan slot entries        code hooks on every TimeStretchScan vtable target (0x83baa8 slots 0..13) that is not shared
                           with another class: e01fc e0260 e01ac e016c e01b0 e01b4 e01b8 e01c0 e01c8 e01cc e01f8.
                           0xe01cc (slot 11 = vt+0x2c) is the rate setter reached from 0xde328; counted separately.
  manager fields           UC_HOOK_MEM_WRITE on mgr+0x10..+0x1f (records pc, offset, value); UC_HOOK_MEM_READ on mgr+0xc.
  0xde328 entry            (this, value, flag, caller) for the rate chain.   0x165128 entry: per-block speed argument.
  0x167ff8 entry           PU +0xcc, +0x96, +0xb8 at the rate push.
Stand-ins (all from H011, disclosed in tools/player/README.md): reader stand-in (float32 frames from VT.src_sample, LEN 44100),
PlaybackData / AmpEnvelopeData switchables (E0), tempo provider (PPM+0x8c vt+0x2c returns rig.p.tempo[0] as a double),
sys+0x5c4 empty, PPM+0x74 = LEN, zeroed task box at PU+0xf8, bump malloc, pthread stubs, single thread, N = 64,
prepareToPlay 44100 Hz. PlaybackData+0x48 (sample BPM, double) is written directly into the stand-in PlaybackData object.
Reverse: PlaybackData+0x31 written in the stand-in PlaybackData; the real PPM path (0x15efa0/0x15efa8) passes it to the PU
reverse setter 0x165a2c at the voice start."""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import p2_rig as R2                      # noqa: E402  (sets up sys.path to tools/seq/verify, imports H011)
H = R2.H
import numpy as np                       # noqa: E402
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, arm_const as UA   # noqa: E402
from standins import make_emu            # noqa: E402
F = np.float32
u2f = R2.u2f
INIT_FGPR = 0x1229c
SCAN_SLOTS = [0xe01fc, 0xe0260, 0xe01ac, 0xe016c, 0xde310, 0xe01b0, 0xe01b4, 0xe01b8, 0xe01c0, 0xdd880, 0xe01c8,
              0xe01cc, 0xe01f8, 0xdd894]
SHARED = {0xde310, 0xdd880, 0xdd894}
SCAN_RATE = 0xe01cc
REV_SET = 0x165a2c


class Rig(R2.Rig):
    def __init__(self, ntab=8, scratch_positive=False):
        e = make_emu(); e.call(INIT_FGPR)
        orig = H.PlayerRig
        class PR(orig):
            def __init__(self, **kw): orig.__init__(self, e=e, **kw)
        H.PlayerRig = PR
        try:
            R2.Rig.__init__(self, ntab)
        finally:
            H.PlayerRig = orig
        self.mgr = self.e.u32(self.p.pu + 0xfc)
        self.scratch = self.e.u32(self.mgr + 8); self.fgpr = self.e.u32(self.mgr + 4); self.scan = self.e.u32(self.mgr + 0xc)
        self.scan_hits = {}; self.fld_w = []; self.rd_c = []; self.de328 = []; self.spd = []; self.push = []
        self.rec_fields = True
        for a in SCAN_SLOTS:
            if a in SHARED: continue
            self.e.add_watch(a, (lambda em, a=a: self._scan(a, em)))
        e = self.e
        e.add_watch(0xde328, self._h328); e.add_watch(0x165128, self._h5128); e.add_watch(0x167ff8, self._hpush)
        e.uc.hook_add(UC_HOOK_MEM_WRITE, self._mw, begin=self.mgr + 0x10, end=self.mgr + 0x1f)
        e.uc.hook_add(UC_HOOK_MEM_READ, self._mr, begin=self.mgr + 0xc, end=self.mgr + 0xf)
        self.p.snapshot("s")

    def _pc(self): return self.e.uc.reg_read(UA.UC_ARM_REG_PC)
    def _lr(self): return self.e.uc.reg_read(UA.UC_ARM_REG_LR)
    def _scan(self, a, em):
        self.scan_hits.setdefault(a, []).append((self.p.blk, em.r(0) == self.scan, hex(self._lr())))
    def _mw(self, uc, access, addr, size, value, ud):
        if self.rec_fields: self.fld_w.append((self.p.blk, hex(self._pc()), addr - self.mgr, size, value & 0xffffffff))
    def _mr(self, uc, access, addr, size, value, ud):
        if self.rec_fields: self.rd_c.append((self.p.blk, hex(self._pc())))
    def _h328(self, em):
        who = {self.scratch: "scratch", self.fgpr: "fgpr", self.scan: "scan"}.get(em.r(0), hex(em.r(0)))
        self.de328.append(dict(blk=self.p.blk, who=who, v=u2f(em.r(1)), flag=em.r(2), lr=hex(self._lr() - 4)))
    def _h5128(self, em):
        self.spd.append(dict(blk=self.p.blk, arg=u2f(em.r(1)), mode=em.u32(em.r(0) + 0xb8), lr=hex(self._lr() - 4)))
    def _hpush(self, em):
        pu = em.r(0)
        self.push.append(dict(blk=self.p.blk, cc=u2f(em.u32(pu + 0xcc)), c8=u2f(em.u32(pu + 0xc8)), rev=em.rd(pu + 0x96, 1)[0],
                              mode=em.u32(pu + 0xb8)))

    def fresh(self):
        R2.Rig.fresh(self)
        self.scan_hits = {}; self.fld_w = []; self.rd_c = []; self.de328 = []; self.spd = []; self.push = []

    def tempo(self, tempo, bpm):
        """tempo provider value (double) and PlaybackData+0x48 (double), the two fields 0x167350 reads."""
        self.p.tempo[0] = float(tempo)
        self.e.wr(self.p.pb + 0x48, struct.pack("<d", float(bpm)))

    def reverse(self, on):
        """PlaybackData+0x31 (byte): the PPM voice path reads it (ldrb 0x15efa0) and calls the PU reverse setter 0x165a2c
        (0x15efa8), which writes PU+0x16c/+0x96 (static + emulated, h3_explore3.py)."""
        self.e.wr(self.p.pb + 0x31, bytes([1 if on else 0]))

    def voice_mode(self, mode, cents, blocks, speed=1.0, per_block=None):
        """Setter (mode, cents, speed) then a FULL step (type 15) at offset 0 through the real PPM, then `blocks` renders;
        per_block(k) is called before render k (e.g. to change the tempo mid-voice)."""
        c0 = len(self.calls)
        self.set(mode, cents, speed)
        self.p.dispatch(0, 15)
        out = []
        for k in range(blocks):
            if per_block: per_block(k)
            fr, _ = self.p.render(); out.append(fr)
        return self.calls[c0:], out
