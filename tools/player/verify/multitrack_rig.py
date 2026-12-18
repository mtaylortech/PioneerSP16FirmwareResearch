# SP-16 firmware research, tools/player/verify. Own code (MIT, see LICENSE at the repository root); no firmware bytes.
"""Multi-track rig (A-H022): K real 1.60 PlayerUnits (+ real PPM, Amplifier, TimeStretchManager / Scratch engine) on ONE emulator.

Copied from the published H011 PlayerRig (tools/seq/verify/H011_voice_trigger.py, read-only) with one change: every
stand-in trap name carries the track tag, because the emulator keys Python stand-ins by name (emu._trap / STUBS) --
with the original fixed names "H11Reader.vt+..", "H11Tempo.." two rigs on one emulator would silently share the LAST
rig's reader closure (that sharing is kept as a planted coupling, plant="shared_reader_name").
Stand-ins (disclosed, as in H011 / check_double_step0): reader per track (Python float32 arrays, BufferedAudioSourceReader
slot semantics), PlaybackData / AmpEnvelopeData switchables, tempo provider, sys+0x5c4, PU+0xf8 task box (zeroed: the
stretch setter takes its direct path).  The stretch worker threads are not run (A-F004; mode 0 Scratch does not use
them).  No MultiTrackUnit / TrackUnit: each PlayerUnit render 0x167c00 is called directly, track 0..K-1 in order.
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SEQV = os.path.join(ROOT, "tools", "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.join(ROOT, "tools", "seq"), SEQV, os.path.join(ROOT, "tools", "player")]
sys.dont_write_bytecode = True
import numpy as np                                             # noqa: E402
import H011_voice_trigger as H                                 # noqa: E402  (installs darwin_ctr_fix)
from standins import make_emu, fake_obj, pyfn, ret_d, dargs    # noqa: E402
from emu import HEAP_BASE, f2u                                 # noqa: E402
import lief                                                    # noqa: E402

F = np.float32
N = H.N
LEN = H.LEN
SETTER = 0x165210
NEW_VOICE = 0x166dc4


class TrackRig:
    """One real PlayerUnit + PPM; built on the shared emulator e with stand-in names tagged `tag`."""

    def __init__(self, e, tag, track=0):
        self.e = e; self.tag = tag
        a0 = len(e.allocs)
        self.pu = pu = e.malloc(0x1f0); e.wr(pu, b"\0" * 0x1f0)
        e.call(H.PU_CTOR, pu, 0)
        e.call(H.PU_PREP, pu, 0, *dargs(44100.0), stack_args=(N,))
        self.xL = np.zeros(LEN, F); self.xR = np.zeros(LEN, F)
        rd = fake_obj(e, "A22Reader%s" % tag, {}, size=0x40, nslots=40)
        vt = e.u32(rd)

        def rread(em, me=self):
            st = em.r(1); st = st - (1 << 32) if st & 0x80000000 else st
            n, dst = em.r(2), em.r(3)
            buf = np.zeros(2 * n, dtype=F); lo = max(st, 0); hi = min(st + n, LEN)
            if me.read_gate is not None and not me.read_gate(me): hi = lo     # planted pool: read refused -> zeros
            if hi > lo:
                buf[2 * (lo - st):2 * (hi - st):2] = me.xL[lo:hi]; buf[2 * (lo - st) + 1:2 * (hi - st):2] = me.xR[lo:hi]
            em.wr(dst, buf.tobytes()); em.setr(0, 1)
        slots = {4: lambda em: em.setr(0, 1), 5: lambda em: em.setr(0, 0), 6: lambda em: em.setr(0, 1),
                 7: lambda em: em.setr(0, LEN), 9: rread, 22: lambda em: em.setr(0, 1)}
        for k in (17, 18, 19, 20, 21): slots[k] = lambda em: None
        for k, f in slots.items(): e.w32(vt + 4 * k, pyfn(e, "A22Reader%s.%d" % (tag, k), f))
        self.reader = rd
        e.call(H.PU_SETSRC, pu, rd)
        self.pb = e.malloc(0x60); e.wr(self.pb, b"\0" * 0x60)
        self.ampd = e.malloc(0x60); e.wr(self.ampd, b"\0" * 0x60)
        so = []
        for obj in (self.pb, self.ampd):
            s_ = e.malloc(0x100); e.wr(s_, b"\0" * 0x100); cell = e.malloc(4); e.w32(cell, 0); e.w32(s_ + 8, cell)
            for j in range(17): e.w32(s_ + 0xc + 4 * j, obj); e.w32(s_ + 4 * (0x14 + j), j)
            so.append(s_)
        self.tempo = [120.0]
        prov = fake_obj(e, "A22Tempo%s" % tag, {11: lambda em, me=self: ret_d(em, me.tempo[0])})
        s5c4 = fake_obj(e, "A22sys5c4%s" % tag, {})
        self.ppm = e.malloc(0x2d8); e.wr(self.ppm, b"\0" * 0x2d8)
        e.call(H.PPM_CTOR, self.ppm, pu, track, so[0], stack_args=(so[1], prov, s5c4))
        e.w32(self.ppm + 0x74, LEN)
        self.asb = e.malloc(0x100); e.wr(self.asb, b"\0" * 0x100)
        ch = e.malloc(8); self.L = e.malloc(4 * N); self.R = e.malloc(4 * N)
        e.w32(ch, self.L); e.w32(ch + 4, self.R)
        e.w32(self.asb, 2); e.w32(self.asb + 4, N); e.w32(self.asb + 0xc, ch)
        self.midi = e.malloc(0x40); e.wr(self.midi, b"\0" * 0x40)
        box = e.malloc(0x40); e.wr(box, b"\0" * 0x40); e.w32(pu + 0xf8, box)
        self.amp = e.u32(pu + 0x100)
        self.mgr = e.u32(pu + 0xfc)
        self.alloc_range = (a0, len(e.allocs))           # e.allocs indices made while building this track
        self.vstarts = []; self.blk = -1
        self.read_gate = None

    def set_env(self, env, cents, xL, xR):
        e = self.e
        self.xL, self.xR = xL, xR
        start = env.get("start", 0)
        e.wr(self.pb + 0x24, struct.pack("<iiiBB", start, start, LEN - start, 0, 0))
        e.wr(self.pb + 0x34, struct.pack("<i", 0)); e.wr(self.pb + 0x48, struct.pack("<d", 120.0))
        e.wr(self.ampd + 0x28, struct.pack("<ddd", env["attack"], 1.0, env["release"]))
        e.wr(self.ampd + 0x40, struct.pack("<i", env["volume"])); e.wr(self.ampd + 0x46, bytes([env["bRetriggerMode"]]))
        e.call(SETTER, self.pu, 0, cents & 0xffffffff, f2u(1.0))

    def dispatch(self, offset, typ):
        self.e.call(H.PPM_S3, self.ppm, offset & 0xffffffff, typ, 0, stack_args=(0, 0))

    def render(self):
        self.blk += 1
        e = self.e
        e.wr(self.L, H.SENT * N); e.wr(self.R, H.SENT * N)
        e.call(H.PU_RENDER, self.pu, self.asb, self.midi)
        l = e.rd(self.L, 4 * N); r = e.rd(self.R, 4 * N)
        ns = sum(1 for k in range(N) if l[4 * k:4 * k + 4] == H.SENT) + sum(1 for k in range(N) if r[4 * k:4 * k + 4] == H.SENT)
        if ns not in (0, 2 * N): raise RuntimeError("partially written block %d" % self.blk)
        if ns: l = r = b"\0" * (4 * N)
        L = np.frombuffer(l, F); R = np.frombuffer(r, F)
        out = np.empty(2 * N, F); out[0::2] = L; out[1::2] = R
        return out.tobytes()


class MultiRig:
    """K TrackRigs on one emulator; whole-memory snapshot/restore (heap + writable segments)."""

    def __init__(self, K, plant=None):
        self.e = e = make_emu()
        self.logs = []

        def hk(em):
            from unicorn import arm_const as UA
            lr = em.uc.reg_read(UA.UC_ARM_REG_LR); self.logs.append(hex(lr)); em.uc.reg_write(UA.UC_ARM_REG_PC, lr)
        e.add_watch(H.ASSERT_FN, hk); e.add_watch(H.LOG_FN, hk)
        e.call(H.STATIC_INIT_CUBIC)
        self.tracks = []
        for k in range(K):
            tag = "" if plant == "shared_reader_name" else str(k)      # planted: every reader closure -> the last track
            self.tracks.append(TrackRig(e, tag, track=k))
        self.by_pu = {t.pu: t for t in self.tracks}

        def nv(em):
            t = self.by_pu.get(em.r(0))
            if t is not None: t.vstarts.append((t.blk, H.VT.s32(em.u32(t.pu + 0x154))))
        e.add_watch(NEW_VOICE, nv)
        if plant == "shared_manager" and K >= 2:                     # planted: track 1 uses track 0's TimeStretchManager
            e.w32(self.tracks[1].pu + 0xfc, self.tracks[0].mgr)
        if plant == "pool2":                                          # planted shared pool: 2 voices per block
            self.pool = {}

            def gate(t):
                users = self.pool.setdefault(self.cur_blk, [])
                if t not in users and len(users) < 2: users.append(t)
                return t in users
            for t in self.tracks: t.read_gate = gate
        self.cur_blk = -1
        if plant == "shared_amp" and K >= 2:                         # planted: track 1 uses track 0's Amplifier
            e.w32(self.tracks[1].pu + 0x100, self.tracks[0].amp)
        self._snaps = {}

    def snapshot(self, name):
        e = self.e
        segs = [(HEAP_BASE, e.heap_top - HEAP_BASE)]
        for s in e.elf.segments:
            if str(s.type).endswith("LOAD") and s.has(lief.ELF.Segment.FLAGS.W):
                lo = s.virtual_address & ~0xfff; hi = (s.virtual_address + s.virtual_size + 0xfff) & ~0xfff
                segs.append((lo, hi - lo))
        self._snaps[name] = ([(a, e.rd(a, n)) for a, n in segs], e.heap_top, len(e.allocs),
                             [(t.xL, t.xR) for t in self.tracks])

    def restore(self, name):
        e = self.e; mem, top, na, xs = self._snaps[name]
        for a, b in mem: e.wr(a, b)
        e.heap_top = top; del e.allocs[na:]
        for t, (xL, xR) in zip(self.tracks, xs): t.xL, t.xR = xL, xR; t.vstarts = []; t.blk = -1
        self.logs.clear()

    def run(self, scheds, nblk, active=None, order=None, cross=None):
        """scheds[k] = {block: [(offset, type)]}.  active: track indices rendered (default all); order: render order
        within a block (default 0..K-1; all dispatches of a block happen before the renders, as the Sequencer pass runs
        before the TrackUnits).  cross = (src, dst): planted coupling, every trigger of track src is also latched into
        track dst.  Returns {k: bytes} (interleaved L/R float32) and the heap allocations made during the run."""
        K = len(self.tracks)
        active = list(range(K)) if active is None else list(active)
        order = active if order is None else [k for k in order if k in active]
        out = {k: bytearray() for k in active}; na0 = len(self.e.allocs)
        for b in range(nblk):
            self.cur_blk = b
            if hasattr(self, "pool"): self.pool.clear()
            for k in active:
                for (o, t) in scheds[k].get(b, []):
                    self.tracks[k].dispatch(o, t)
                    if cross and cross[0] == k and cross[1] in active: self.tracks[cross[1]].dispatch(o, t)
            for k in order:
                out[k] += self.tracks[k].render()
        return {k: bytes(v) for k, v in out.items()}, len(self.e.allocs) - na0
