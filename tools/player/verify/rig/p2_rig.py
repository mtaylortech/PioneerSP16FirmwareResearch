"""Emulation rig wrapper (own code) for check_resmpl.py and check_fgpr.py, from the worker/critic loop (A-H000 part 2, A-H003, A-H004).
A-H000 part 2 rig wrapper (own code). Real 1.60 PlayerUnit + PPM from tools/seq/verify H011 PlayerRig, imported
read-only (as tools/player/verify/check_scratch.py does). Adds observation-only hooks:
  0xde7bc entry / 0xdea40 exit  TimeStretch::updateParameterTables: args (pos r1, n r2) and the tables it filled
                                (+0x48 ratio, +0x58 int, +0x54 frac) for n frames, plus +0x40/+0x44/+0x50/+0x60/+0x64.
  0xe0d10 entry                 Scratch render: this, dst, n, +0x5c (table index), +0x40 +0x44 +0x4c +0x50 +0x80.
  0xe0fd4                       Scratch render epilogue: dst holds n interleaved float32 (L,R) pairs = ENGINE OUTPUT.
  PlayerUnit output             rig.render(): the TrackUnit channel buffers L/R (64 frames) after the amplifier.
Stand-ins (all from H011, disclosed): reader stand-in (float32 frames from VT.src_sample, LEN 44100), PlaybackData /
AmpEnvelopeData switchables (E0: attack 0, release 0, volume index 100, bRetriggerMode 1, start 0; PlaybackData+0x48
= 120.0), tempo provider 120.0, sys+0x5c4 empty object, PPM+0x74 = LEN written directly, zeroed task box at PU+0xf8
(so 0x165210 takes its direct path, as check_scratch.py), bump malloc, pthread stubs, single thread, block N = 64,
prepareToPlay at 44100.0 Hz. Only .init_array entry 0x12cd0 is run (mode 0 only here; 0x1229c not needed for mode 0).
"""
import os, struct, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))   # tools/player/verify/rig -> repo
SEQV = os.path.join(ROOT, "tools", "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.dirname(SEQV), SEQV]
sys.dont_write_bytecode = True
import numpy as np                       # noqa: E402
import H011_voice_trigger as H           # noqa: E402  (installs darwin_ctr_fix before any Uc)
from emu import f2u                      # noqa: E402

F = np.float32
SETTER, UPT, UPT_EXIT, SCR, SCR_END = 0x165210, 0xde7bc, 0xdea40, 0xe0d10, 0xe0fd4


def u2f(u): return F(struct.unpack("<f", struct.pack("<I", u & 0xffffffff))[0])


class Rig:
    def __init__(self, ntab=8):
        self.p = H.PlayerRig(); e = self.e = self.p.e
        box = e.malloc(0x40); e.wr(box, b"\0" * 0x40); e.w32(self.p.pu + 0xf8, box)
        self.p.set_env(dict(H.ENVS["E0"])); self.p.snapshot("s")
        self.ntab = ntab
        self.calls = []       # engine calls: dict
        self.upt = []         # updateParameterTables calls: dict
        self._cur = None; self._u = None
        e.add_watch(SCR, self._scr_in); e.add_watch(SCR_END, self._scr_out)
        e.add_watch(UPT, self._upt_in); e.add_watch(UPT_EXIT, self._upt_out)

    def fld(self, o, off): return u2f(self.e.u32(o + off))

    def _scr_in(self, em):
        s = em.r(0); n = em.r(2); i0 = em.u32(s + 0x5c)
        k = min(n, self.ntab)
        d = dict(this=s, dst=em.r(1), n=n, i0=i0, blk=self.p.blk,
                 f40=self.fld(s, 0x40), f44=self.fld(s, 0x44), f4c=self.fld(s, 0x4c), f50=self.fld(s, 0x50),
                 f80=self.fld(s, 0x80),
                 ratio=[u2f(em.u32(em.u32(s + 0x48) + 4 * (i0 + j))) for j in range(k)],
                 frac=[u2f(em.u32(em.u32(s + 0x54) + 4 * (i0 + j))) for j in range(k)],
                 ipos=[struct.unpack("<i", em.rd(em.u32(s + 0x58) + 4 * (i0 + j), 4))[0] for j in range(k)],
                 pu_c4=struct.unpack("<i", em.rd(self.p.pu + 0xc4, 4))[0], pu_c8=u2f(em.u32(self.p.pu + 0xc8)),
                 pu_94=em.rd(self.p.pu + 0x94, 1)[0], pu_1e0=em.rd(self.p.pu + 0x1e0, 1)[0])
        self._cur = d; self.calls.append(d)

    def _scr_out(self, em):
        d = self._cur; n = d["n"]
        v = struct.unpack("<%df" % (2 * n), em.rd(d["dst"], 8 * n))
        d["L"] = [F(x) for x in v[0::2]]; d["R"] = [F(x) for x in v[1::2]]

    def _upt_in(self, em):
        self._u = dict(this=em.r(0), pos=struct.unpack("<i", struct.pack("<I", em.r(1)))[0], n=em.r(2), blk=self.p.blk)
        s = em.r(0)
        self._u.update(f50_in=self.fld(s, 0x50), f40=self.fld(s, 0x40), f44_in=self.fld(s, 0x44),
                       f60=self.fld(s, 0x60), f64=self.fld(s, 0x64))

    def _upt_out(self, em):
        u = self._u
        if u is None: return
        s = u["this"]; n = u["n"]
        if em.u32(s + 0x48) and n > 0:
            u["ratio"] = [u2f(x) for x in struct.unpack("<%dI" % n, em.rd(em.u32(s + 0x48), 4 * n))]
            u["frac"] = [u2f(x) for x in struct.unpack("<%dI" % n, em.rd(em.u32(s + 0x54), 4 * n))]
            u["ipos"] = list(struct.unpack("<%di" % n, em.rd(em.u32(s + 0x58), 4 * n)))
        u["f50_out"] = self.fld(s, 0x50); u["f44_out"] = self.fld(s, 0x44)
        self.upt.append(u); self._u = None

    # ---------------------------------------------------------------------------------------------
    def set(self, mode, cents, speed=1.0):
        self.e.call(SETTER, self.p.pu, mode, cents & 0xffffffff, f2u(speed))

    def pu_state(self):
        pu = self.p.pu; e = self.e
        return dict(c4=struct.unpack("<i", e.rd(pu + 0xc4, 4))[0], c8=float(u2f(e.u32(pu + 0xc8))),
                    b8=e.u32(pu + 0xb8), v94=e.rd(pu + 0x94, 1)[0], p1e0=e.rd(pu + 0x1e0, 1)[0],
                    p1e4=e.u32(pu + 0x1e4), p1e8=struct.unpack("<i", e.rd(pu + 0x1e8, 4))[0])

    def fresh(self):
        self.p.restore("s"); self.calls.clear(); self.upt.clear()

    def voice(self, cents, blocks, log=None):
        """Setter (mode 0, cents) then a FULL step (type 15) at offset 0 through the real PPM s3 latch 0x1565f8, then
        `blocks` renders of the real PlayerUnit render 0x167c00. Returns (engine calls of this voice, PU outputs)."""
        c0 = len(self.calls)
        self.set(0, cents)
        st_set = self.pu_state()
        self.p.dispatch(0, 15)
        pu_out = []
        for _ in range(blocks):
            fr, _raw = self.p.render(); pu_out.append(fr)
        if log is not None: log.append(dict(after_set=st_set, after_voice=self.pu_state()))
        return self.calls[c0:], pu_out


def engine_frames(calls, ch="L"):
    out = []
    for d in calls: out += d[ch]
    return out
