# SP-16 firmware research, tools/player/verify. Own code (MIT, see LICENSE at the repository root); no firmware bytes.
"""Check tools/player/note_pitch.py (MIDI note -> trigger and voice pitch) and the retrigger hand-over through the pad /
MIDI source entries (tools/player/double_step0.py) against the real 1.60 routines (A-H021).

S  static: instruction / vtable-word assertions recomputed from your app along MIDI note-on 0x14689c (0x146a34..),
   RealtimeTriggerHandler::triggerSound 0x16a4b4 (vt slot 2) -> triggerSoundInternal 0x16b768 (StepData type 15, lock 4
   = velocity, lock 0 = P + a3) -> Sequencer setRealTimeSequenceData 0x1901b8 (stopped: processStep 0x19412c offset 0)
   -> PPM slot 4 0x156f48 (lock 0 -> +0x48) / slot 3 0x1565f8; setter 0x1648d4 (clamp 0x960, fold 0x4b0).
N  emulation of the real note-on code 0x146a44.. (stand-ins: translator, settings, track source, track/X/Y objects,
   0x1467d8 skipped), the real 0x16b768 (stand-ins: RTH fields, Sequencer IRealTimeSequenceEditor), the real PPM slot
   4 and the real setter 0x1648d4 (PU+0xb8 written as the mode), for notes 0..127, several track pitches and modes 0/1/2;
   mode 0 also through the real dispatcher 0x199ae0 -> real PPM -> real PlayerUnit render (voice pitch PU +0xc0/+0xc8).
   Every trigger tuple, StepData lock and pitch readback vs note_pitch (constants decoded from your app).
H  hand-over: sources PAD (real 0x16b768, no pitch lock) and MIDI (real note code + 0x16b768, lock 0) through the
   real dispatcher, and L (latch 0x1565f8, type 15); old voice FULL at (0, 0), retrigger at (4, o); every raw float32
   word vs double_step0.run, the voice start (4, o + 44) and the first changed frame (4, o).
ALT alternatives must fail: A4 the S-F059 rule in every mode, A5 note offset as a ratio after the clamp.
Planted errors (exit 1): --plant ref60 | clamp2500 | close45.
The Sequencer's setRealTimeSequenceData / processStep are not run (offset passed by the check); worker threads are not
involved (mode 0 audio only).  Usage:
  SP16_APP=... SP16_LIBDIR=... .venv/bin/python tools/player/verify/check_note_pitch.py [--plant P] [--quick]
"""
import argparse, hashlib, os, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
SEQV = os.path.join(os.path.dirname(PLAYER), "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.dirname(SEQV), SEQV, PLAYER]
sys.dont_write_bytecode = True

import numpy as np                                             # noqa: E402
import H011_voice_trigger as H                                 # noqa: E402  (installs darwin_ctr_fix)
from standins import pyfn, fake_obj                            # noqa: E402
import emu as EMU                                              # noqa: E402
import sp16img                                                 # noqa: E402
import double_step0 as D                                       # noqa: E402
import note_pitch as NP                                        # noqa: E402

F = np.float32
N, B, NBLK = 64, 4, 7
LEN = H.LEN
FAILS = []
PLANTS = {"ref60": ("note", {"ref": 60}), "clamp2500": ("note", {"clamp": 2500}), "close45": ("hand", {"close_len": 45})}


def check(ok, msg):
    print(("  ok    " if ok else "  FAIL  ") + msg)
    if not ok: FAILS.append(msg)


def s32(u): u &= 0xffffffff; return u - (1 << 32) if u & 0x80000000 else u
def fb(x): return struct.unpack("<I", struct.pack("<f", float(x)))[0]


# ------------------------------------------------------------------------------------------------ static
S_INS = {
    0x147f00: "ldr r3, [r3, #0xd0]", 0x146a34: "cmp r3, #0x90", 0x146a68: "cmp r3, #0xf", 0x146b20: "movw r3, #0xffff",
    0x146b34: "mov lr, #2", 0x146b40: "ldr ip, [ip, #8]", 0x146f30: "cmp r4, #1", 0x146f38: "cmp r3, #0x17",
    0x146f40: "cmp r3, #0x48", 0x146f88: "mov sb, #0x64", 0x146fa4: "and r3, r3, #0xf", 0x146fa8: "cmp r3, r1",
    0x147094: "blx r3", 0x147098: "cmp r0, #2", 0x1470a4: "cmp ip, #0x23", 0x1470a8: "mvnle r6, #0xb",
    0x1470b0: "cmp ip, #0x3c", 0x1470b4: "movgt r6, #0xc", 0x147180: "movne r6, #0", 0x147188: "sub r6, ip, #0x30",
    0x1470e8: "mov r3, #1", 0x147108: "mul r3, sb, r6", 0x14710c: "ldr ip, [ip, #8]",
    0x16a5d0: "str r8, [r7, #0x28]", 0x16bbc8: "bl #0x16b768",
    0x16b778: "mov r1, #0xf", 0x16b78c: "bl #0x350600", 0x16b848: "mov r1, #4", 0x16b84c: "mov r2, sb",
    0x16b85c: "cmp r7, r3", 0x16b870: "add r2, r3, r7", 0x16ba1c: "ldr r3, [r3, #0x14]",
    0x1901b0: "sub r0, r0, #0x88", 0x190760: "mov r1, #0", 0x190778: "bl #0x19412c", 0x194198: "bl #0x199ae0",
    0x156f78: "str r3, [r0, #0x48]", 0x1648c8: "str r1, [r0, #0x170]", 0x1648ec: "cmp r1, #0x960", 0x1649cc: "cmp r1, #0x4b0",
    0x1dabc8: "movw r3, #0xffff", 0x1dabf0: "blx ip",
}
WORDS = {0x85573c: 0x16a4b4,          # RealtimeTriggerHandler vt 0x855734 slot 2 = triggerSound
         0x849718: 0x1565f8, 0x84971c: 0x156f48,   # PPM vt 0x84970c slot 3 latch / slot 4 lock receive
         0x85e7f0: 0x1901b0}          # Sequencer IRealTimeSequenceEditor vt (0x85e444 + 0x398 + 0x14) slot 5


def static(im):
    bad = []
    for a, want in sorted(S_INS.items()):
        i = im.disasm(a, a + 4); got = ("%s %s" % (i[0].mnemonic, i[0].op_str)) if i else None
        if got != want: bad.append((hex(a), got, want))
    for a, v in WORDS.items():
        if im.u32(a) != v: bad.append((hex(a), hex(im.u32(a) or 0), hex(v)))
    for b in bad: print("    mismatch", b)
    check(not bad, "S: %d instructions + %d vtable words as stated" % (len(S_INS), len(WORDS)))


# ------------------------------------------------------------------------------------------------ rig
class Rig:
    """H011 PlayerRig (real PU / PPM / Amplifier / Scratch) + array reader + realtime-path stand-ins."""

    def __init__(self):
        self.p = p = H.PlayerRig(); e = self.e = p.e
        box = e.malloc(0x40); e.wr(box, b"\0" * 0x40); e.w32(p.pu + 0xf8, box)
        self.xL = np.zeros(LEN, F); self.xR = np.zeros(LEN, F)

        def rread(em):
            st = s32(em.r(1)); n, dst = em.r(2), em.r(3)
            buf = np.zeros(2 * n, F); lo = max(st, 0); hi = min(st + n, LEN)
            if hi > lo:
                buf[2 * (lo - st):2 * (hi - st):2] = self.xL[lo:hi]; buf[2 * (lo - st) + 1:2 * (hi - st):2] = self.xR[lo:hi]
            em.wr(dst, buf.tobytes()); em.setr(0, 1)
        e.w32(e.u32(p.reader) + 4 * 9, pyfn(e, "A21C.Reader.9", rread))
        self.P = 0; self.mode = 0; self.chans = list(range(16))
        X = fake_obj(e, "A21C.X", {16: lambda em: em.setr(0, self.P), 18: lambda em: em.setr(0, self.mode)}, 0x40, 40)
        Y = fake_obj(e, "A21C.Y", {17: lambda em: em.setr(0, 1)}, 0x40, 40)
        trk = fake_obj(e, "A21C.Track", {3: lambda em: em.setr(0, X), 4: lambda em: em.setr(0, Y), 16: lambda em: em.setr(0, 0)}, 0x40, 40)
        self.ts = []

        def ts(em):
            sp = em.uc.reg_read(EMU.SP)
            self.ts.append(tuple([s32(em.r(1)), s32(em.r(2)), s32(em.r(3))] + [s32(em.u32(sp + 4 * k)) for k in range(4)]))
        rif = fake_obj(e, "A21C.RTH", {2: ts}, 0x40, 40)
        src = fake_obj(e, "A21C.Src", {4: lambda em: em.setr(0, trk), 16: lambda em: em.setr(0, rif)}, 0x40, 40)

        def arr(em):
            d = em.malloc(64); em.wr(d, struct.pack("<16i", *self.chans))
            em.w32(em.r(2), d); em.w32(em.r(2) + 4, 16); em.w32(em.r(2) + 8, 16)
        sett = fake_obj(e, "A21C.Settings", {2: lambda em: em.setr(0, int(em.r(1) == 0x11000002)), 4: arr}, 0x40, 40)
        self.tr = fake_obj(e, "A21C.MMT", {85: lambda em: None, 87: lambda em: None}, 0x200, 100)
        e.w32(self.tr + 0x15c, src); e.w32(self.tr + 0x160, sett); e.w32(self.tr + 0x170, 1)
        self._midi = False; self.exit = None
        for a in (0x1468cc, 0x1468f4, 0x146e38, 0x146f20):
            e.add_watch(a, (lambda a: lambda em: (setattr(self, "exit", a), em.uc.emu_stop()) if self._midi else None)(a))
        e.add_watch(0x1467d8, lambda em: em.uc.reg_write(EMU.PC, em.uc.reg_read(EMU.LR)) if self._midi else None)
        self.sd = []
        seq = fake_obj(e, "A21C.Seq", {5: lambda em: self.sd.append(em.rd(em.r(1), 0x98)), 6: lambda em: None}, 0x40, 40)
        self.rth = e.malloc(0x120); self.bufs = (e.malloc(0x98 * 16), e.malloc(16), e.malloc(16))
        self.src, self.seq = src, seq
        mix = fake_obj(e, "A21C.Mixer", {12: lambda em: em.setr(0, 0)}, 0x40, 40)
        it = fake_obj(e, "A21C.ITrack", {16: lambda em: em.setr(0, 0), 12: lambda em: em.setr(0, mix)}, 0x40, 40)
        self.T = e.malloc(0x400); e.wr(self.T, b"\0" * 0x400)
        e.w32(self.T, N); e.w32(self.T + 4, it); e.w32(self.T + 0x44, p.ppm); e.w32(self.T + 0x84, p.ppm)
        self.sdm = e.malloc(0x98)

    def midi(self, status, note, vel):
        e, uc = self.e, self.e.uc
        self.ts = []; self.exit = None
        sp = EMU.STACK_BASE + EMU.STACK_SIZE - 0x800
        e.wr(sp, b"\0" * 0x100); e.wr(sp + 0x40, bytes([status, note, vel]))
        for i in range(13): e.setr(i, 0)
        e.setr(5, self.tr); uc.reg_write(EMU.SP, sp); uc.reg_write(EMU.LR, EMU.SENTINEL)
        self._midi = True
        try: uc.emu_start(0x146a44, EMU.SENTINEL, count=2_000_000)
        finally: self._midi = False
        assert self.exit is not None
        return list(self.ts)

    def rt(self, a):
        e = self.e
        e.wr(self.rth, b"\0" * 0x120)
        e.w32(self.rth + 0xa8, self.src); e.w32(self.rth + 0x9c, self.seq)
        e.w32(self.rth + 0x104, self.bufs[0]); e.w32(self.rth + 0x100, self.bufs[1]); e.w32(self.rth + 0xb8, self.bufs[2])
        self.sd = []
        e.call(0x16b768, self.rth, a[0], a[1] & 0xffffffff, a[2] & 0xffffffff, stack_args=tuple(x & 0xffffffff for x in a[3:]))
        assert len(self.sd) == 1
        return self.sd[0]

    @staticmethod
    def lock(sd, idx):
        w = struct.unpack_from("<I", sd, 4 * ((idx & 0x7f) + 3))[0]; v = (w >> 8) & 0x3fffff
        return v - 0x400000 if v & 0x200000 else v

    def setter(self, mode, cents):
        pu = self.p.pu; e = self.e; old = e.u32(pu + 0xb8)
        e.w32(pu + 0xb8, mode); e.call(0x1648d4, pu, cents & 0xffffffff)
        r = (s32(e.u32(pu + 0xc0)), e.u32(pu + 0xc8)); e.w32(pu + 0xb8, old)
        return r

    def case(self, env, P, xL, xR):
        self.xL, self.xR = np.asarray(xL, F), np.asarray(xR, F)
        self.p.set_env(env); self.e.wr(self.p.pb + 0x34, struct.pack("<i", P))
        self.e.call(0x165210, self.p.pu, 0, P & 0xffffffff, 0x3f800000)
        self.p.snapshot("case")

    def run(self, sched, nblk):
        self.p.restore("case"); out = bytearray()
        for b in range(nblk):
            for ent in sched.get(b, []):
                if ent[0] == "L": self.p.dispatch(ent[1], ent[2])
                else:
                    self.e.wr(self.sdm, ent[2]); self.e.call(0x199ae0, self.T, ent[1] & 0xffffffff, self.sdm)
            fr, _ = self.p.render()
            for x, y in fr: out += struct.pack("<ff", x, y)
        return bytes(out), list(self.p.vstarts), (s32(self.e.u32(self.p.pu + 0xc0)), self.e.u32(self.p.pu + 0xc8))


# ------------------------------------------------------------------------------------------------ N
def note_grid(rig, c, Ps, modes, chans, alt=None, full_P=()):
    rig.chans = chans; ntr = bad = 0; first = []
    types = [0] * 16
    for m in modes:
        for P in Ps:
            rig.P, rig.mode = P, m
            for n in range(128):
                for st in sorted({0x90 | chans[0], 0x90 | (n % 16)}):
                    got = rig.midi(st, n, 100)
                    exp = NP.note_on(c, st, n, 100, chans, types, [m] * 16, alt)
                    ok = got == exp
                    for a in got:
                        sd = rig.rt(a); L0 = rig.lock(sd, 0); L0 = None if L0 == -32768 else L0
                        eff = P if L0 is None else L0
                        rc = rig.setter(m, eff)
                        el = NP.lock0(P, a[2]); ec, er = NP.setter(c, m, P if el is None else el, alt)
                        ntr += 1
                        ok &= (sd[8] == 15 and L0 == el and rig.lock(sd, 4) == a[1] and rc[0] == ec
                               and er is not None and rc[1] == fb(er))
                    if not ok:
                        bad += 1
                        if len(first) < 3: first.append((m, P, n, hex(st), got, exp))
    for f in first: print("    first mismatch", f)
    nf = fbad = 0
    if full_P:
        xL = np.sin(np.arange(LEN) * 0.05).astype(F); env = {"attack": 0.0, "release": 0.0, "volume": 100, "bRetriggerMode": 1, "start": 0}
        rig.chans = [1] + [0] + list(range(2, 16))
        for P in full_P:
            rig.P, rig.mode = P, 0
            for n in range(24, 73):
                a = [x for x in rig.midi(0x91, n, 100) if x[0] == 0]
                sd = rig.rt(a[0]); rig.case(env, P, xL, xL)
                _, vs, pit = rig.run({0: [("D", 0, sd)]}, 2)
                vp = NP.voice_pitch(c, P, 0, n, alt); nf += 1
                if not (vp and vp[1] is not None and pit == (vp[0], fb(vp[1])) and vs == [(0, 44)]): fbad += 1
    return ntr, bad, nf, fbad


# ------------------------------------------------------------------------------------------------ H
def shapes(seed):
    j = np.arange(LEN, dtype=np.float64); rng = np.random.default_rng(seed)
    ph = (50.0 * j + 100.0 * 300.0 * (1.0 - np.exp(-j / 300.0))) / 44100.0
    kick = (0.9 * np.exp(-j / 2500.0) * np.sin(2 * np.pi * ph), 0.7 * np.exp(-j / 1800.0) * np.sin(2 * np.pi * ph + 0.4))
    fade = np.where(j < 150, 0.5 - 0.5 * np.cos(np.pi * np.minimum(j, 150) / 150.0), 1.0)
    soft = (0.8 * fade * np.sin(2 * np.pi * 180.0 * j / 44100), 0.6 * fade * np.sin(2 * np.pi * 270.0 * j / 44100 + 1.0))
    noise = (rng.uniform(-0.7, 0.7, LEN), rng.uniform(-0.7, 0.7, LEN))
    return {k: (v[0].astype(F), v[1].astype(F)) for k, v in (("kick", kick), ("soft", soft), ("noise", noise))}


def handover(rig, C, offs, pitches, vols, seed, alt=None):
    """pitches: {cents: (P, note)}. Returns (runs, exact, number-deviations)."""
    rig.chans = [1] + [0] + list(range(2, 16))
    nrun = nok = ndev = 0
    for sn, (xL, xR) in shapes(seed).items():
        for cents, (Pm, note) in pitches.items():
            for vol in vols:
                env = {"attack": 0.0, "release": 0.0, "volume": vol, "bRetriggerMode": 1, "start": 0}
                for src in ("L", "PAD", "MIDI"):
                    if src == "PAD":
                        rig.P = cents; ent = lambda o: ("D", o, rig.rt((0, vol, 0xffff, -1, -1, -1, 0))); Pt = cents
                    elif src == "MIDI":
                        rig.P = Pm; ent = lambda o: ("D", o, rig.rt([x for x in rig.midi(0x91, note, vol) if x[0] == 0][0])); Pt = Pm
                    else:
                        ent = lambda o: ("L", o, 15); Pt = cents
                    e0 = ent(0); rig.case(env, Pt, xL, xR)
                    for o in offs:
                        raw, vs, _ = rig.run({0: [e0], B: [ent(o)]}, NBLK)
                        m = D.run(C, env, xL, xR, cents, {0: [(0, 15)], B: [(o, 15)]}, NBLK, alt=alt)
                        old = D.run(C, env, xL, xR, cents, {0: [(0, 15)]}, NBLK)
                        nrun += 1; nok += raw == m
                        a1 = np.frombuffer(raw, np.uint32).reshape(-1, 2); a0 = np.frombuffer(old, np.uint32).reshape(-1, 2)
                        d = np.nonzero(np.any(a1 != a0, axis=1))[0]
                        s = B * N + o + 44
                        ndev += not (vs == [(0, 44), (s // N, s % N)] and len(d) and d[0] == B * N + o)
    return nrun, nok, ndev


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", choices=sorted(PLANTS)); ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    app = os.environ.get("SP16_APP")
    im = sp16img.Image(app) if app else sp16img.Image()
    print("app sha256 %s" % hashlib.sha256(im.data).hexdigest())
    print("== S static"); static(im)
    c = NP.load(app); C = D.load(app)
    print("  constants decoded from the app: %s" % c.np)
    kind, palt = PLANTS.get(a.plant, (None, None))
    if palt: print("  PLANT %s: %s" % (a.plant, palt))
    nalt = palt if kind == "note" else None; halt = palt if kind == "hand" else None
    rig = Rig()
    print("== N note -> trigger / pitch (development grid)")
    dev_ch = [1] + [0] + list(range(2, 16))
    ntr, bad, nf, fbad = note_grid(rig, c, [-2400, -1200, -750, 0, 700, 2400], [0, 1, 2], dev_ch, nalt,
                                   full_P=() if a.quick else (-2400, 0))
    check(bad == 0, "N dev: every note-on (notes 0..127, 6 track pitches, modes 0/1/2) -> trigger tuples, StepData type "
          "15 / lock 0 / lock 4 and the setter's +0xc0/+0xc8 equal note_pitch: %d triggers, %d mismatching messages" % (ntr, bad))
    if nf: check(fbad == 0, "N dev full chain (dispatcher -> PPM -> PU render, mode 0): %d/%d voice pitches equal" % (nf - fbad, nf))
    print("== N held-out (other pitches, track 0 and track 5 on channel index 6)")
    ho_ch = [6, 0, 1, 2, 3, 6] + list(range(7, 17))
    ntr, bad, nf, fbad = note_grid(rig, c, [-1900, -50, 1250, 2399], [0, 1, 2], ho_ch, nalt, full_P=() if a.quick else (-1300, 950))
    check(bad == 0, "N held-out: %d triggers, %d mismatching messages" % (ntr, bad))
    if nf: check(fbad == 0, "N held-out full chain: %d/%d voice pitches equal" % (nf - fbad, nf))
    if not a.plant:
        print("== ALT")
        for nm, al in (("A4 S-F059 rule in every mode", {"sf059": True}), ("A5 offset as ratio after clamp", {"ratio_after": True})):
            nb = 0; nt = 0
            for m in (0, 1, 2):
                for P in (-2400, -750, 0, 2400):
                    for n in range(24, 73):
                        v, w = NP.voice_pitch(c, P, m, n), NP.voice_pitch(c, P, m, n, al); nt += 1
                        nb += v != w and not (v and w and v[0] == w[0] and v[1] is not None and w[1] is not None and fb(v[1]) == fb(w[1]))
            check(nb > 0, "ALT %s differs from the emulated law on %d/%d (mode, P, note) cases" % (nm, nb, nt))
    print("== H hand-over through L / PAD / MIDI (held-out offsets, pitches, seed 99)")
    offs = [5, 22, 50] if not a.quick else [22]
    pit = {-1300: (0, 35), 350: (-850, 60), 0: (0, 48)} if not a.quick else {350: (-850, 60)}
    nrun, nok, ndev = handover(rig, C, offs, pit, [127, 30] if not a.quick else [30], 99, halt)
    check(nrun == nok, "H: %d/%d retrigger runs bit-exact vs double_step0.run (every L/R float32 word)" % (nok, nrun))
    check(ndev == 0, "H: voice start (4, o+44) and first changed frame (4, o) in every run (%d deviations)" % ndev)
    print("%s (%d failures, %.0f s)" % ("PASS" if not FAILS else "FAIL", len(FAILS), time.time() - t0))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
