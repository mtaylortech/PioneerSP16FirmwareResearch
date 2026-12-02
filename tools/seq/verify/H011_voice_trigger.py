"""H011 — step -> voice trigger: where in the output block a FULL / HALF / RELEASE step reaches the sample voice (1.60).

S1  static: instruction assertions along TrackUnit processBlock 0x1ca58c -> PlayerUnit render 0x167c00 -> PPM apply 0x15f5cc ->
    trigger procs -> Amplifier close / iCloseSample -> voice render 0x167710 / 0x166dc4 and Amplifier render 0x167924.
E1  (SC2) real PPM s3 latch 0x1565f8 + real PlayerUnit render 0x167c00 (real PlayerUnit ctor 0x162f10, prepareToPlay 0x166338,
    real Amplifier + TimeStretch, real PPM ctor 0x15bea0 and apply 0x15f5cc) with a synthetic sample (reader stand-in),
    16 offsets x types {15,12,11,9,0} x {idle, sounding} x 3 envelope settings, vs harness/models/voice_trigger.py.
E2  (SC3) several triggers per track: two latches in one block, block b + offset 0 of b+1 (F047 double step 0), offset 63,
    random multi-block schedules; voice starts observed at 0x166dc4 vs the model.
E3  (SC4) real Sequencer processBlock (cycle-003 StepRig: CM -> PHM -> Sequencer chain) dispatching programmed steps through the
    real dispatcher 0x199ae0 into the real PPM + PlayerUnit of track 0, 2 tempos; onsets and every output sample vs the model
    fed by models/seq_steps (block, offset).
ALT alternative explanations run through the same comparisons (onset at the offset / at block start / first latch wins).
Round 2 (critic objections, kb/cycles/011.md):
E2x random schedules with HALF/9/0/8/10 before the first FULL and on voiceless tracks (seeds 77, 78; output-write flags
    detected with a sentinel), vs the model with the idle early return (and vs the round-1 model as the alternative).
E5  closing laws: FULL while the Amplifier is closing -> voice at block index 44; RELEASE while closing -> dropped.
E4  first frame of a new voice through the real reader path (BufferedAudioSourceReader slot 9 0xbfa28 -> BufferedAudioSource
    read 0xbfbe8 -> 16-bit converter 0xbc290) over a hand-laid paged sample store, starts 0 / 37 / 1000.

Stand-ins (outside the player): the AbstractReader (synthetic sample, BufferedAudioSourceReader slot semantics), the
PlaybackData / AmpEnvelopeData switchables (as cycles 008/009), the tempo provider (PPM +0x8c vt+0x2c) and sys+0x5c4.
Outputs only to --out (default harness/out/H011/). Run: .venv/bin/python harness/H011_voice_trigger.py --out DIR
"""
import argparse, collections, hashlib, json, os, random, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import darwin_ctr_fix                                          # noqa: E402
darwin_ctr_fix.install()
import emu                                                     # noqa: E402
from emu import HEAP_BASE                                      # noqa: E402
import sp16img                                                 # noqa: E402
from standins import make_emu, fake_obj, pyfn, ret_d, dargs    # noqa: E402
from unicorn import arm_const as UA                            # noqa: E402
import voice_trigger as VT                                     # noqa: E402
import seq_steps                                               # noqa: E402

PU_CTOR, PU_PREP, PU_RENDER, PU_SETSRC = 0x162f10, 0x166338, 0x167c00, 0x163570
PPM_CTOR, PPM_S3 = 0x15bea0, 0x1565f8
STATIC_INIT_CUBIC = 0x12cd0          # .init_array entry: fills the Scratch interpolator constants .bss 0xb82450..
NEW_VOICE_SITE = 0x166dc4            # PlayerUnit "next instrument trigger" render (entered when iCloseSample < n)
ASSERT_FN, LOG_FN = 0x4f782c, 0x4f7534
LEN = 44100                          # reader length (frames)
N = 64

OUT = []
FAILS = []
SENT = struct.pack("<I", 0x7fa5a5a5)  # quiet-NaN sentinel pre-filled into the output channels before each render


def P(s=""):
    print(s); OUT.append(s)


def check(ok, msg):
    P(("PASS " if ok else "FAIL ") + msg)
    if not ok: FAILS.append(msg)


# ============================================================================================================ S1 static
S1_INS = {
    # TrackUnit::processBlock: PlayerUnit (+0xcc) vt+0x14 on the TrackUnit main buffer (+0x43c), after the buffer clear
    0x1ca800: "ldr r0, [r5, #0xcc]", 0x1ca818: "mov r1, r7", 0x1ca820: "ldr r3, [r3, #0x14]", 0x1ca824: "blx r3",
    0x1ca5e4: "add r7, r5, #0x430", 0x1ca5e8: "add r7, r7, #0xc",
    # PlayerUnit render 0x167c00 (vtable 0x84a788 slot 5)
    0x167c00: "ldrb r3, [r0, #0x149]", 0x167e6c: "ldr r0, [r0, #0x88]", 0x167e70: "bl #0x15f5cc", 0x167e78: "strb r3, [r4, #0x149]",
    0x167cdc: "ldrbeq r3, [r4, #0x14c]", 0x167e10: "ldr r1, [r4, #0x150]", 0x167e14: "bl #0xc9bc0", 0x167e1c: "bl #0xc9c10",
    0x167e28: "str r0, [r4, #0x154]", 0x167e2c: "str r0, [r4, #0x18c]",
    0x167db4: "cmp r3, #1", 0x167dbc: "ldr r1, [r4, #0x1ac]", 0x167f64: "bl #0xc9be4",
    0x167d2c: "bl #0x167710", 0x167d48: "bl #0x167924",
    0x167d5c: "strb r3, [r6, #0x94]", 0x167d74: "vst1.32 {d16[0]}, [r0]!", 0x167d7c: "vst1.32 {d16[1]}, [r1]!",
    # voice render 0x167710: iCloseSample +0x154 inside the block -> 0x166dc4, else normal 0x167350
    0x167774: "ldr r3, [r4, #0x154]", 0x167784: "cmp r5, r3", 0x167788: "ble #0x167884", 0x167798: "bl #0x166dc4",
    0x167888: "bl #0x167350",
    # Amplifier render 0x167924: +0x18c inside the block -> amp up to it, setters, trigger c97dc(amp, 0, +0x1a0), rest
    0x167948: "ldr r7, [r4, #0x18c]", 0x16794c: "cmp r5, r7", 0x167a58: "bl #0xc9068", 0x167ac0: "ldrb r2, [r4, #0x1a0]",
    0x167ad0: "bl #0xc97dc", 0x167ae4: "add r1, r1, r7, lsl #3", 0x167ae8: "rsb r2, r7, r5", 0x167af0: "b #0xc9068",
    # procs called by PPM apply: trigger_PUnit / triggerAmp_PUnit / stop_PUnit bodies
    0x1637dc: "strb r3, [r0, #0x14c]", 0x1637f0: "str r1, [r0, #0x150]", 0x1641ac: "strb r3, [r0, #0x188]",
    0x1641c4: "str r1, [r0, #0x18c]", 0x1641c8: "strb r2, [r0, #0x1a0]", 0x16393c: "str r2, [r0, #0x1a4]",
    0x163954: "str r1, [r0, #0x1ac]", 0x1637e4: "ldr r3, [r0, #0x10c]", 0x1637ec: "movle r1, #0",
    # Amplifier close c9bc0 / iCloseSample c9c10 / release c9be4
    0xc9bc0: "ldr r2, [r0, #0x130]", 0xc9bd0: "strb ip, [r0, #0x115]", 0xc9bd8: "str r1, [r0, #0x10c]", 0xc9bdc: "str r2, [r0, #0xd0]",
    0xc9c14: "cmp r3, #4", 0xc9c18: "ldreq r0, [r0, #0xd0]", 0xc9c34: "addne r0, r2, r3",
    0xc9bec: "cmp r3, #1", 0xc9bf0: "bxhi lr",
    # PPM s3 latch
    0x156614: "str r1, [r0, #0x2c0]", 0x15660c: "str r2, [r0, #0x2c4]", 0x156618: "strb r2, [r3, #0x149]",
    # prepareToPlay -> Amplifier vt+0xc (sets +0x130); PlayerUnit ctor: Amplifier new 0x138 / TimeStretch malloc 0xa8
    0x166424: "ldr r1, [r1, #0xc]", 0x163098: "mov r0, #0xa8", 0x1630b4: "mov r0, #0x138", 0x1630c0: "bl #0xc84e8",
    0x1630d8: "str r5, [r4, #0x100]", 0x1630b0: "str r5, [r4, #0xfc]",
    # constructTrack: PlayerUnit new 0x1f0, ctor(pu, 0); PPM ctor(ppm, pu, ...)
    0x1bb55c: "mov r0, #0x1f0", 0x1bb564: "mov r1, #0", 0x1bb56c: "bl #0x162f10", 0x1bb588: "mov r1, r6", 0x1bb5a0: "bl #0x15bea0",
    # 0x166dc4: new voice flag +0x94 = 1, second render at buf + iClose * 8
    0x166f14: "strb r3, [r4, #0x94]",
    # round 2: idle early return of render 0x167c00 (no voice +0x94, no crossfade +0x1bc, no stop countdown +0x1b0,
    # no pending voice +0x154 -> return before voice render / Amplifier render / output copy); +0x188 cleared first
    0x167cf8: "ldrb r3, [r4, #0x188]", 0x167d04: "strbne r3, [r4, #0x188]", 0x167d08: "ldrb r3, [r4, #0x94]",
    0x167d10: "bne #0x167d20", 0x167d14: "ldr r3, [r4, #0x1bc]", 0x167d1c: "beq #0x167e8c", 0x167e8c: "ldr r3, [r4, #0x1b0]",
    0x167e94: "bne #0x167d20", 0x167e98: "ldr r3, [r4, #0x154]", 0x167ea0: "bne #0x167d20", 0x167ea4: "pop {r4, r5, r6, r7, r8, pc}",
    # +0x1a4 (stop request) cleared each render; release c9be4 only from states 1/2
    0x167dfc: "str r2, [r4, #0x1a4]", 0xc9be8: "sub r3, r3, #1",
    # round 2: real read path: reader slot 9 forwards to [rd+0xc] vt+8; BufferedAudioSource ctor vt 0x8337c8; loader
    # bytes/frame +0x50 and frames/chunk +0x54; WAV 16-bit stereo converter 0xbc290
    0xbfa28: "ldr r0, [r0, #0xc]", 0xbfa34: "ldr ip, [ip, #8]", 0xbfa38: "blx ip", 0xc0134: "ldr r1, [pc, #0xb0]",
    0xc0570: "str r1, [r4, #0x50]", 0xc057c: "str r0, [r4, #0x54]", 0xbd304: "ldreq r3, [pc, #0x58]", 0xbd30c: "str r3, [r4, #0xc]",
}


def s1(im):
    P("== S1 static instruction assertions (%d)" % len(S1_INS))
    bad = []
    for a, want in sorted(S1_INS.items()):
        ins = im.disasm(a, a + 4)
        got = ("%s %s" % (ins[0].mnemonic, ins[0].op_str)) if ins else None
        if got != want: bad.append((hex(a), got, want))
    for b in bad: P("  mismatch %s: got %r want %r" % b)
    check(not bad, "S1: %d instruction assertions on the trigger -> audio chain, %d mismatches" % (len(S1_INS), len(bad)))
    vt = [im.u32(0x84a788 + 4 * k) for k in range(8)]
    check(vt[5] == PU_RENDER and vt[3] == PU_PREP and im.u32(0x84a784) != 0,
          "S1: PlayerUnit vtable 0x84a788 slot 3 = prepareToPlay 0x166338, slot 5 = render 0x167c00 (typeinfo word 0x%x)" % im.u32(0x84a784))
    ini = [im.u32(a) for a in range(*im.sec[".init_array"], 4)]
    check(STATIC_INIT_CUBIC in ini, "S1: 0x12cd0 is an .init_array entry (Scratch cubic constants)")
    return {"assertions": len(S1_INS), "mismatches": bad, "vtable": [hex(v) for v in vt]}


# ============================================================================================================ rig
def cstr(e, a, n=160):
    b = e.rd(a, n); return b.split(b"\0")[0].decode("latin1")


class PlayerRig:
    """Real PlayerUnit + real PPM on emulator e (new one if None), synthetic sample through a reader stand-in."""
    def __init__(self, e=None, track=0, real_reader=False):
        self.e = e = e or make_emu()
        self.written_log = []
        self.logs = []
        def hk(em):
            lr = em.uc.reg_read(UA.UC_ARM_REG_LR)
            self.logs.append((hex(lr), cstr(em, em.r(0)) if 0x8000 <= em.r(0) < 0x1000000 else hex(em.r(0))))
            em.uc.reg_write(UA.UC_ARM_REG_PC, lr)
        if not getattr(e, "_h11_assert", False):
            e.add_watch(ASSERT_FN, hk); e.add_watch(LOG_FN, hk); e._h11_assert = True
        e.call(STATIC_INIT_CUBIC)
        self.pu = pu = e.malloc(0x1f0); e.wr(pu, b"\0" * 0x1f0)
        e.call(PU_CTOR, pu, 0)
        e.call(PU_PREP, pu, 0, *dargs(44100.0), stack_args=(N,))
        self.reads = []
        rd = fake_obj(e, "H11Reader", {}, size=0x40, nslots=40)
        vt = e.u32(rd)
        def rread(em):
            st = em.r(1); st = st - (1 << 32) if st & 0x80000000 else st
            n, dst = em.r(2), em.r(3)
            buf = []
            for i in range(n):
                j = st + i
                buf += [VT.src_sample(j, 0), VT.src_sample(j, 1)] if 0 <= j < LEN else [0.0, 0.0]
            em.wr(dst, struct.pack("<%df" % (2 * n), *buf)); em.setr(0, 1)
        slots = {4: lambda em: em.setr(0, 1), 5: lambda em: em.setr(0, 0), 6: lambda em: em.setr(0, 1),
                 7: lambda em: em.setr(0, LEN), 9: rread, 22: lambda em: em.setr(0, 1)}
        for k in (17, 18, 19, 20, 21): slots[k] = lambda em: None          # BufferedAudioSourceReader: bx lr
        for k, f in slots.items(): e.w32(vt + 4 * k, pyfn(e, "H11Reader.%d" % k, f))
        self.reader = rd
        if real_reader: self.src = install_real_read_path(e, rd)
        e.call(PU_SETSRC, pu, rd)
        self.pb = e.malloc(0x60); e.wr(self.pb, b"\0" * 0x60)
        self.amp = e.malloc(0x60); e.wr(self.amp, b"\0" * 0x60)
        so = []
        for obj in (self.pb, self.amp):
            s_ = e.malloc(0x100); e.wr(s_, b"\0" * 0x100); cell = e.malloc(4); e.w32(cell, 0); e.w32(s_ + 8, cell)
            for j in range(17): e.w32(s_ + 0xc + 4 * j, obj); e.w32(s_ + 4 * (0x14 + j), j)
            so.append(s_)
        self.tempo = [120.0]
        prov = fake_obj(e, "H11Tempo", {11: lambda em: ret_d(em, self.tempo[0])})
        s5c4 = fake_obj(e, "H11sys5c4", {})
        self.ppm = e.malloc(0x2d8); e.wr(self.ppm, b"\0" * 0x2d8)
        e.call(PPM_CTOR, self.ppm, pu, track, so[0], stack_args=(so[1], prov, s5c4))
        e.w32(self.ppm + 0x74, LEN)                    # PPM sample length (stand-in for the sample-load setter)
        self.asb = e.malloc(0x100); e.wr(self.asb, b"\0" * 0x100)
        ch = e.malloc(8); self.L = e.malloc(4 * N); self.R = e.malloc(4 * N)
        e.w32(ch, self.L); e.w32(ch + 4, self.R)
        e.w32(self.asb, 2); e.w32(self.asb + 4, N); e.w32(self.asb + 0xc, ch)
        self.midi = e.malloc(0x40); e.wr(self.midi, b"\0" * 0x40)
        self.vstarts = []; self.blk = -1
        e.add_watch(NEW_VOICE_SITE, lambda em: self.vstarts.append((self.blk, VT.s32(em.u32(self.pu + 0x154)))))

    def set_env(self, env):
        """Restore the pristine rig (state right after construction), write the envelope/playback data, snapshot as 'env'."""
        e = self.e
        if "pristine" not in getattr(self, "_snaps", {}): self.snapshot("pristine")
        self.restore("pristine")
        start = env.get("start", 0)
        e.wr(self.pb + 0x24, struct.pack("<iiiBB", start, start, LEN - start, 0, 0))
        e.wr(self.pb + 0x34, struct.pack("<i", 0)); e.wr(self.pb + 0x48, struct.pack("<d", 120.0))
        e.wr(self.amp + 0x28, struct.pack("<ddd", env["attack"], 1.0, env["release"]))
        e.wr(self.amp + 0x40, struct.pack("<i", env["volume"])); e.wr(self.amp + 0x46, bytes([env["bRetriggerMode"]]))
        self.snapshot("env")

    def snapshot(self, name="env"):
        e = self.e
        segs = [(HEAP_BASE, e.heap_top - HEAP_BASE)]
        for s in e.elf.segments:
            if str(s.type).endswith("LOAD") and s.has(__import__("lief").ELF.Segment.FLAGS.W):
                lo = s.virtual_address & ~0xfff; hi = (s.virtual_address + s.virtual_size + 0xfff) & ~0xfff
                segs.append((lo, hi - lo))
        self._snaps = getattr(self, "_snaps", {})
        self._snaps[name] = ([(a, e.rd(a, n)) for a, n in segs], e.heap_top, len(e.allocs))

    def restore(self, name="env"):
        e = self.e; mem, top, na = self._snaps[name]
        for a, b in mem: e.wr(a, b)
        e.heap_top = top; del e.allocs[na:]
        self.vstarts.clear(); self.logs.clear(); self.blk = -1; self.written_log = []

    def dispatch(self, offset, typ):
        self.e.call(PPM_S3, self.ppm, offset & 0xffffffff, typ, 0, stack_args=(0, 0))

    def render(self):
        self.blk += 1
        e = self.e
        e.wr(self.L, SENT * N); e.wr(self.R, SENT * N)          # sentinel: did the PlayerUnit write its output?
        e.call(PU_RENDER, self.pu, self.asb, self.midi)
        l = e.rd(self.L, 4 * N); r = e.rd(self.R, 4 * N)
        nsent = sum(1 for k in range(N) if l[4 * k:4 * k + 4] == SENT) + sum(1 for k in range(N) if r[4 * k:4 * k + 4] == SENT)
        if nsent not in (0, 2 * N): raise RuntimeError("partially written output block %d (%d sentinel words)" % (self.blk, nsent))
        self.written_log.append(nsent == 0)
        if nsent:                                               # not written: the TrackUnit buffer keeps its cleared content
            l = r = b"\0" * (4 * N); e.wr(self.L, l); e.wr(self.R, r)
        return list(zip(struct.unpack("<%df" % N, l), struct.unpack("<%df" % N, r))), l + r


def bits(frames):
    return b"".join(struct.pack("<ff", a, b) for a, b in frames)


def bitdiff(fr, mfr, n=4):
    out = []
    for k, (a, b) in enumerate(zip(fr, mfr)):
        if struct.pack("<ff", *a) != struct.pack("<ff", *b):
            out.append((k, a, b))
            if len(out) >= n: break
    return out


# ============================================================================================================ schedules
def run_real(rig, sched, nblk):
    """sched: {block: [(offset, type), ...]} dispatched in order before that block's render. Returns frames, raw bytes."""
    rig.restore()
    frames = []; raw = b""
    for b in range(nblk):
        for (o, t) in sched.get(b, []): rig.dispatch(o, t)
        f, r = rig.render(); frames += f; raw += bits(f)
    return frames, raw, list(rig.vstarts), list(rig.logs)


def model_run(env, sched, nblk, variant=None):
    p = VT.Player(env, env.get("start", 0))
    if variant: variant(p)
    frames = []; starts = []; written = []
    for b in range(nblk):
        for (o, t) in sched.get(b, []): p.dispatch(o, t)
        p._apply_hook = None
        before = p.iclose
        # voice start inside this block: the model's iclose after _apply (render does _apply first)
        p_apply = p._apply
        rec = {}
        def ap(p_apply=p_apply, rec=rec):
            p_apply(); rec["ic"] = p.iclose
        p._apply = ap
        fr = p.render()
        p._apply = p_apply
        if rec.get("ic", -1) != -1 and rec["ic"] < N: starts.append((b, rec["ic"]))
        frames += fr; written.append(p.written)
    model_run.written = written
    return frames, bits(frames), starts


ENVS = {"E0": {"attack": 0.0, "release": 0.0, "volume": 100, "bRetriggerMode": 1, "start": 0},
        "E1": {"attack": 0.02, "release": 0.1, "volume": 127, "bRetriggerMode": 1, "start": 1000},
        "E2": {"attack": 0.0, "release": 0.0, "volume": 64, "bRetriggerMode": 0, "start": 37}}
OFFSETS = [0, 1, 2, 5, 9, 10, 15, 19, 20, 21, 31, 32, 40, 47, 55, 63]
TYPES = [15, 12, 11, 9, 0]
PRE = 3            # preroll blocks for the "sounding" condition (FULL at offset 0 of block 0)
POST = 4           # blocks rendered from the trigger block on


def onset_info(trig, base, tb):
    k = VT.first_diff(trig[tb * N:], base[tb * N:])
    return k


def e1(rig, quick=False):
    P("== E1 (SC2) real PPM s3 + PlayerUnit render: %d offsets x types %s x idle/sounding x %s" % (len(OFFSETS), TYPES, list(ENVS)))
    h = hashlib.sha256(); bad = []; table = collections.defaultdict(list); ncase = 0; rows = []
    for en, env in ENVS.items():
        rig.set_env(env)
        for snd in (0, 1):
            pre = {0: [(0, 15)]} if snd else {}
            nblk = PRE + POST
            base_r, base_raw, _, _ = run_real(rig, pre, nblk)
            base_m, base_mraw, _ = model_run(env, pre, nblk)
            if base_raw != base_mraw:
                bad.append({"case": "baseline", "env": en, "snd": snd, "bitdiff": bitdiff(base_r, base_m)})
                P("  baseline mismatch %s snd %d: %s" % (en, snd, bitdiff(base_r, base_m)))
            for t in TYPES:
                for o in (OFFSETS[::3] if quick else OFFSETS):
                    sched = dict(pre); sched[PRE] = [(o, t)]
                    fr, raw, vs, logs = run_real(rig, sched, nblk)
                    mfr, mraw, mvs = model_run(env, sched, nblk)
                    k = onset_info(fr, base_r, PRE); mk = onset_info(mfr, base_m, PRE)
                    ok = raw == mraw and k == mk and [x for x in vs if x[0] >= PRE] == [x for x in mvs if x[0] >= PRE]
                    ncase += 1; h.update(raw)
                    table[(en, snd, t)].append((o, k))
                    rows.append({"env": en, "sounding": snd, "type": t, "offset": o, "first_diff": k, "model_first_diff": mk,
                                 "voice_starts": [x for x in vs if x[0] >= PRE], "around": [fr[PRE * N + x] for x in
                                 range(max(0, (k or 0) - 1), min(POST * N, (k or 0) + 3))] if k is not None else []})
                    if not ok:
                        nd = sum(1 for a, b in zip(fr, mfr) if a != b)
                        bad.append({"env": en, "snd": snd, "type": t, "offset": o, "first_diff": k, "model": mk, "ndiff": nd,
                                    "vs": vs, "mvs": mvs, "first_sample_diff": VT.first_diff(fr, mfr), "bitdiff": bitdiff(fr, mfr), "logs": logs[:3]})
    P("  first differing sample (index from the trigger block start; None = no change) per (env, sounding, type):")
    for key in sorted(table):
        P("    %s snd=%d type %2d: %s" % (key[0], key[1], key[2], " ".join("%d:%s" % (o, k) for o, k in table[key])))
    if bad: P("  first mismatches: %s" % json.dumps(bad[:3], default=str))
    check(not bad and ncase >= 300 or (quick and not bad),
          "E1: %d cases, every output sample (both channels, %d blocks) + first-differing index + voice starts equal to the model: "
          "%d mismatching" % (ncase, PRE + POST, len(bad)))
    return {"cases": ncase, "mismatches": len(bad), "first": bad[:5], "digest": h.hexdigest(),
            "table": {"%s/snd%d/type%d" % k: v for k, v in sorted(table.items())}, "rows": rows}


# ============================================================================================================ E2 (SC3)
def e2(rig, r, nrand=40):
    P("== E2 (SC3) several triggers per track")
    h = hashlib.sha256(); bad = []; ncase = 0; rep = collections.defaultdict(list)
    cases = []
    # (a) two latches in one block
    for en in ("E0", "E1"):
        for snd in (0, 1):
            for (o1, t1), (o2, t2) in [((10, 15), (40, 15)), ((40, 15), (10, 15)), ((5, 15), (30, 11)), ((5, 11), (30, 15)),
                                       ((20, 15), (50, 0)), ((20, 0), (50, 15)), ((63, 15), (0, 15)), ((0, 12), (63, 9))]:
                cases.append(("a", en, snd, {PRE: [(o1, t1), (o2, t2)]}, (o1, t1, o2, t2)))
    # (b) block b at offset o, then offset 0 of block b+1 (F047 double step 0)
    for en in ("E0", "E1"):
        for snd in (0, 1):
            for o in (0, 10, 19, 20, 21, 40, 63):
                cases.append(("b", en, snd, {PRE: [(o, 15)], PRE + 1: [(0, 15)]}, o))
    # (c) offset 63, FULL types
    for en in ("E0", "E1", "E2"):
        for snd in (0, 1):
            for t in (15, 12):
                cases.append(("c", en, snd, {PRE: [(63, t)]}, t))
    # (d) random schedules over 10 blocks, 0..2 dispatches per block
    for i in range(nrand):
        en = r.choice(list(ENVS)); snd = r.randint(0, 1); sched = {}
        for b in range(PRE, PRE + 10):
            k = r.choice([0, 0, 1, 1, 2])
            if k: sched[b] = [(r.choice([0, r.randint(0, 63), 63]), r.choice([15, 15, 12, 11, 9, 0, 8])) for _ in range(k)]
        cases.append(("d", en, snd, sched, i))
    for kind, en, snd, sched, tag in cases:
        env = ENVS[en]; rig.set_env(env)
        pre = {0: [(0, 15)]} if snd else {}
        full = dict(pre); full.update(sched)
        nblk = max(full) + 4
        fr, raw, vs, logs = run_real(rig, full, nblk)
        mfr, mraw, mvs = model_run(env, full, nblk)
        ncase += 1; h.update(raw)
        rvs = [x for x in vs if x[0] >= PRE]; mrvs = [x for x in mvs if x[0] >= PRE]
        ok = raw == mraw and rvs == mrvs
        rep[kind].append({"env": en, "sounding": snd, "tag": tag, "voice_starts": rvs, "ok": ok})
        if not ok:
            bad.append({"kind": kind, "env": en, "snd": snd, "tag": tag, "vs": rvs, "mvs": mrvs,
                        "first_sample_diff": VT.first_diff(fr, mfr), "sched": {str(k): v for k, v in sched.items()}})
    for kind in "abcd":
        P("  (%s) %d cases" % (kind, len(rep[kind])))
    for x in rep["a"][:8]: P("    (a) %s snd=%d (o1,t1,o2,t2)=%s -> voice starts %s" % (x["env"], x["sounding"], x["tag"], x["voice_starts"]))
    for x in rep["b"]: P("    (b) %s snd=%d o=%2d then 0 next block -> voice starts (block, index) %s" % (x["env"], x["sounding"], x["tag"], x["voice_starts"]))
    for x in rep["c"][:4]: P("    (c) %s snd=%d type %d at 63 -> voice starts %s" % (x["env"], x["sounding"], x["tag"], x["voice_starts"]))
    if bad: P("  first mismatches: %s" % json.dumps(bad[:3], default=str))
    check(not bad and ncase >= 50, "E2: %d multi-trigger cases, every output sample + voice starts equal to the model: %d mismatching"
          % (ncase, len(bad)))
    return {"cases": ncase, "mismatches": len(bad), "first": bad[:5], "digest": h.hexdigest(), "report": rep}


# ============================================================================================================ E3 (SC4)
def e3(tempos=(220.0, 157.3), nsteps=60):
    import H003_step_time as H3
    P("== E3 (SC4) real Sequencer processBlock -> dispatcher 0x199ae0 -> real PPM s3 -> real PlayerUnit (track 0)")
    res = {}; allok = True; total = 0
    types = [15, 15, 11, 15, 0, 12, 15, 9, 15, 8]
    env = ENVS["E1"]
    for tempo in tempos:
        pat = {(0, i): (i, types[i % len(types)], seq_steps.EMPTY_LOCK) for i in range(16)}
        rig = H3.StepRig(tempo=tempo, steps=16, pattern=pat)
        e = rig.e
        pr = PlayerRig(e, track=0)
        pr.set_env(env)
        T = e.u32(rig.this + 0x1d0)
        mix = fake_obj(e, "H11ITrackMixer0", {12: lambda em: em.setr(0, 0)}, size=0x40, nslots=40)       # mute flag 0
        it = fake_obj(e, "H11ITrack0", {16: lambda em: em.setr(0, 0), 12: lambda em, m=mix: em.setr(0, m)}, size=0x40, nslots=40)
        e.w32(T + 4, it); e.w32(T + 0x44, pr.ppm); e.w32(T + 0x84, pr.ppm)
        latch = []
        e.add_watch(PPM_S3, lambda em: latch.append((rig.blk, VT.s32(em.r(1)), em.r(2))))
        model = seq_steps.SeqStepsModel(tempo=tempo, steps=16, pattern=pat)
        mp = VT.Player(env, env.get("start", 0))
        frames = []; mframes = []; mev = []
        b = 0; mstarts = []
        while len([x for x in latch]) < nsteps and b < 20000:
            if b == 8: rig.start(); model.start()
            rig.block(); pr.blk = rig.blk - 1            # render() increments it to rig.blk
            _, _, ev = model.block()
            for (t, stp, typ, off, d, raw) in ev:
                if t == 0: mev.append((b, off, typ)); mp.dispatch(off, typ)
            f, _ = pr.render(); frames += f
            rec = {}
            ap0 = mp._apply
            def ap(ap0=ap0, rec=rec): ap0(); rec["ic"] = mp.iclose
            mp._apply = ap; mf = mp.render(); mp._apply = ap0
            if rec.get("ic", -1) != -1 and rec["ic"] < N: mstarts.append((b, rec["ic"]))
            mframes += mf
            b += 1
        disp = [(x[0], x[1], x[2]) for x in latch]
        same_ev = disp == mev
        same_out = bits(frames) == bits(mframes)
        rvs = [tuple(x) for x in pr.vstarts]
        same_vs = rvs == mstarts
        ok = same_ev and same_out and same_vs
        allok &= ok; total += len(disp)
        nd = sum(1 for a, c in zip(frames, mframes) if a != c)
        P("  tempo %.1f: %d blocks, %d dispatches to track 0 (types %s), %d voice starts; dispatch list == seq_steps: %s; "
          "output identical: %s (%d differing frames); voice starts == model: %s"
          % (tempo, b, len(disp), dict(collections.Counter(x[2] for x in disp)), len(rvs), same_ev, same_out, nd, same_vs))
        P("    first dispatches (block, offset, type): %s" % disp[:6])
        P("    first voice starts (block, index): %s" % rvs[:6])
        res["%.1f" % tempo] = {"blocks": b, "dispatches": len(disp), "voice_starts": len(rvs), "same_events": same_ev,
                               "same_output": same_out, "differing_frames": nd, "same_voice_starts": same_vs,
                               "first_dispatches": disp[:10], "first_vstarts": rvs[:10],
                               "out_sha256": hashlib.sha256(bits(frames)).hexdigest(), "logs": pr.logs[:5]}
    check(allok and total >= 50, "E3: %d dispatched steps at %d tempos: onset/voice start and every output sample equal the model "
          "fed by seq_steps (block, offset)" % (total, len(tempos)))
    return res


# ============================================================================================================ round 2
READER_READ = 0xbfa28            # BufferedAudioSourceReader (vt 0x833844) slot 9: forwards to [rd+0xc] vt+8
BAS_VT, BAS_READ = 0x8337c8, 0xbfbe8   # BufferedAudioSource vtable (RTTI 19BufferedAudioSource) and its slot 2 read
CONV_S16_STEREO = 0xbc290        # WavFormatDecoder::analyze converter for 16-bit, 2 channels (0xbd300..0xbd30c)
PAGE_SHIFT = 12


def s16_pair(j):
    """16-bit stereo frame whose real converter output equals VT.src_sample(j, .) when the scale is 2**-15:
    ch0 = k * 256, ch1 = -k * 128 with k = (j*37 % 101) + 1. Byte order as read by 0xbc290 (first byte = high byte)."""
    k = ((j * 37) % 101) + 1
    a, b = (k * 256) & 0xffff, (-k * 128) & 0xffff
    return bytes([a >> 8, a & 0xff, b >> 8, b & 0xff])


def install_real_read_path(e, rd):
    """Route the reader's slot 9 to the real BufferedAudioSourceReader read 0xbfa28 -> real BufferedAudioSource read
    0xbfbe8 -> real converter 0xbc290. Only the paged sample store is laid out by hand (the loader 0xc021c fills it from a
    file): fields as read by 0xbfbe8 (+0x18 pool: +4 page bytes, +0x10 page descriptors {ptr, next}; +0x1c page shift;
    +0x24 total bytes; +0x28 u16 page -> descriptor index; +0x30 resident pages; +0x3c converter; +0x40 frames;
    +0x50 bytes per frame; +0x54 = 0x400 / bytes per frame, as 0xc0570..0xc057c)."""
    vt = e.u32(rd)
    e.w32(vt + 4 * 9, READER_READ)
    data = b"".join(s16_pair(j) for j in range(LEN))
    psz = 1 << PAGE_SHIFT; npg = (len(data) + psz - 1) // psz
    buf = e.malloc(npg * psz); e.wr(buf, data + b"\0" * (npg * psz - len(data)))
    desc = e.malloc(8 * npg)
    for k in range(npg):
        e.w32(desc + 8 * k, buf + psz * k); e.w32(desc + 8 * k + 4, desc + 8 * (k + 1) if k + 1 < npg else 0)
    tab = e.malloc(2 * npg); e.wr(tab, struct.pack("<%dH" % npg, *range(npg)))
    pool = e.malloc(0x20); e.wr(pool, b"\0" * 0x20); e.w32(pool + 4, psz); e.w32(pool + 0x10, desc)
    src = e.malloc(0x60); e.wr(src, b"\0" * 0x60)
    e.w32(src, BAS_VT); e.w32(src + 4, 0x5e715e28)
    e.w32(src + 0x18, pool); e.w32(src + 0x1c, PAGE_SHIFT); e.w32(src + 0x24, len(data)); e.w32(src + 0x28, tab)
    e.w32(src + 0x30, npg); e.w32(src + 0x3c, CONV_S16_STEREO); e.w32(src + 0x40, LEN)
    e.wr(src + 0x38, bytes([0, 2, 2, 1])); e.w32(src + 0x50, 4); e.w32(src + 0x54, 0x400 // 4)
    e.w32(rd + 0xc, src)
    assert e.u32(BAS_VT + 8) == BAS_READ
    return src


def e4_reader():
    """Objection 4: first frame of a new voice through the real reader path (starts 0, 37, 1000)."""
    P("== E4 (round 2) real BufferedAudioSourceReader slot 9 -> BufferedAudioSource read -> 16-bit converter")
    rig = PlayerRig(real_reader=True)
    e = rig.e; res = {"unit": [], "cases": 0, "mismatches": 0, "delta": {}}
    calls = []
    e.add_watch(READER_READ, lambda em: calls.append((VT.s32(em.r(1)), em.r(2))))
    # unit probe: read(start, 8) -> dest[i] == frame start + i (zeros outside 0..LEN-1)?
    ok_unit = True
    dst = e.malloc(8 * 16)
    for st in (0, 37, 1000, -5, -1, LEN - 3, 1020, 1023, 1024):
        e.wr(dst, b"\xff" * 128)
        e.call(READER_READ, rig.reader, st & 0xffffffff, 8, dst)
        got = struct.unpack("<16f", e.rd(dst, 64))
        want = []
        for i in range(8):
            j = st + i
            want += [VT.src_sample(j, 0), VT.src_sample(j, 1)] if 0 <= j < LEN else [0.0, 0.0]
        same = struct.pack("<16f", *got) == struct.pack("<16f", *want)
        ok_unit &= same
        res["unit"].append({"start": st, "dest0": got[:2], "frame_start": want[:2], "equal": same})
    P("  unit read(start, 8): dest[i] == frame start+i (bit-exact, zero outside the sample) for starts "
      "%s: %s" % ([u["start"] for u in res["unit"]], [u["equal"] for u in res["unit"]]))
    check(ok_unit, "E4: real reader read maps frame start -> dest[0] (9 starts incl. negative and page edges)")
    calls.clear()
    bad = []; deltas = collections.Counter(); n = 0
    for start in (0, 37, 1000):
        for en in ("E0", "E1"):
            env = dict(ENVS[en]); env["start"] = start
            rig.set_env(env)
            for snd in (0, 1):
                pre = {0: [(0, 15)]} if snd else {}
                for o in (0, 10, 19, 20, 40, 63):
                    for t in (15, 12):
                        sched = dict(pre); sched[PRE] = [(o, t)]
                        fr, raw, vs, _ = run_real(rig, sched, PRE + POST)
                        _, mraw, mvs = model_run(env, sched, PRE + POST)
                        n += 1
                        ok = raw == mraw and vs == mvs
                        hit = [d for d in (-2, -1, 0, 1, 2)
                               if model_run(env, sched, PRE + POST, variant=lambda p, d=d: setattr(p, "start", p.start + d))[1] == raw]
                        for d in hit: deltas[d] += 1
                        if not ok: bad.append({"start": start, "env": en, "snd": snd, "o": o, "t": t, "fit_deltas": hit})
    # first reader call after a new voice start: requested window start relative to the sample start
    rig.set_env(dict(ENVS["E0"], start=1000)); calls.clear()
    run_real(rig, {PRE: [(10, 15)]}, PRE + 1)
    res["first_read_calls"] = calls[:3]
    P("  first reader calls after FULL@10 (start 1000): (window start, frames) %s" % calls[:3])
    P("  %d cases (starts 0/37/1000 x E0/E1 x idle/sounding x 6 offsets x 15/12): %d mismatching; first-frame offset "
      "d fitted bit-exactly (first frame = start + 1 + d): %s" % (n, len(bad), dict(deltas)))
    if bad: P("  first mismatches: %s" % bad[:3])
    check(not bad and deltas.get(0, 0) == n and all(deltas.get(d, 0) == 0 for d in (-2, -1, 1, 2)),
          "E4: with the real read path every output frame equals the model; only first frame = start + 1 fits (%d cases)" % n)
    res.update(cases=n, mismatches=len(bad), delta=dict(deltas), first=bad[:5])
    return res


def e2x(rig, seeds=(77, 78), nper=160):
    """Objection 2: random schedules with HALF/9/0/8/10 before the first FULL and on idle tracks."""
    P("== E2x (round 2) random schedules incl. non-voice triggers before the first FULL / on voiceless tracks, seeds %s"
      % list(seeds))
    res = {}; tot = 0; totbad = 0
    for seed in seeds:
        r = random.Random(seed); bad = []; h = hashlib.sha256(); stats = collections.Counter()
        for i in range(nper):
            en = r.choice(list(ENVS)); env = dict(ENVS[en])
            if r.random() < 0.3: env["bRetriggerMode"] ^= 1
            snd = 1 if r.random() < 0.3 else 0
            idle = r.random() < 0.2                          # no FULL at all
            k0 = r.randint(1, 6)                             # leading blocks without FULL
            sched = {}
            for b in range(PRE, PRE + 14):
                k = r.choice([0, 1, 1, 2, 3])
                pool = [11, 9, 0, 8, 10] if (idle or b < PRE + k0) else [15, 12, 11, 9, 0, 8, 10]
                if k: sched[b] = [(r.choice([0, 63, r.randint(0, 63), r.randint(15, 25)]), r.choice(pool)) for _ in range(k)]
            pre = {0: [(0, 15)]} if snd else {}
            full = dict(pre); full.update(sched)
            nblk = PRE + 14 + 3
            rig.set_env(env)
            fr, raw, vs, _ = run_real(rig, full, nblk); wr = list(rig.written_log)
            _, mraw, mvs = model_run(env, full, nblk); mwr = list(model_run.written)
            h.update(raw)
            ok = raw == mraw and vs == mvs and wr == mwr
            _, oraw, ovs = model_run(env, full, nblk, variant=lambda p: setattr(p, "early_return", False))
            stats["round1_model_mismatch"] += not (oraw == raw and ovs == vs)
            if not snd:
                fb = min([b for b, l in sched.items() if any(t & 4 for _, t in l)] or [None], key=lambda x: x or 1 << 30)
                pre_nv = sum(1 for b, l in sched.items() for _, t in l if (fb is None or b < fb) and t in (11, 9))
                stats["half_before_first_full_or_idle"] += pre_nv
                stats["skipped_blocks"] += wr.count(False)
                stats["idle_cases"] += idle
            if not ok:
                bad.append({"i": i, "env": en, "snd": snd, "vs": vs, "mvs": mvs, "written_equal": wr == mwr,
                            "first_sample_diff": VT.first_diff(fr, model_run(env, full, nblk)[0]),
                            "sched": {str(k): v for k, v in sched.items()}})
        P("  seed %d: %d schedules, %d mismatching (raw bits incl. +-0.0, voice starts, written flags); %s"
          % (seed, nper, len(bad), dict(stats)))
        if bad: P("    first: %s" % json.dumps(bad[:2], default=str))
        res[str(seed)] = {"cases": nper, "mismatches": len(bad), "stats": dict(stats), "digest": h.hexdigest(), "first": bad[:5]}
        tot += nper; totbad += len(bad)
    check(all(v["stats"].get("round1_model_mismatch", 0) > 0 for v in res.values()),
          "E2x: alternative 'Amplifier also runs on a voiceless track' (round-1 model) mismatches on both seeds: %s"
          % {k: v["stats"].get("round1_model_mismatch") for k, v in res.items()})
    check(totbad == 0 and tot >= 300, "E2x: %d random schedules (seeds %s), %d mismatching" % (tot, list(seeds), totbad))
    # explicit early-return check: HALF/9 (bRetriggerMode on, attack > 0) before the first FULL leaves the later FULL at o + 44
    env = dict(ENVS["E1"]); rig.set_env(env); ok = True; rows = []
    for (oh, th, of) in [(0, 11, 23), (10, 9, 23), (63, 11, 5), (30, 9, 40), (5, 11, 63)]:
        sched = {PRE: [(oh, th)], PRE + 2: [(of, 15)]}
        _, _, vs, _ = run_real(rig, sched, PRE + 5); wr = list(rig.written_log)
        exp = [(PRE + 2, of + 44)] if of + 44 < N else [(PRE + 3, of + 44 - N)]
        ok &= vs == exp and wr[PRE] is False and wr[PRE + 1] is False
        rows.append({"half": (oh, th), "full": of, "vstarts": vs, "written_b..b+2": wr[PRE:PRE + 3]})
    P("  explicit: HALF before first FULL -> blocks not written, later FULL at o + 44: %s" % rows)
    check(ok, "E2x: HALF/9 on a voiceless track is ignored (output not written, later FULL onset = o + 44), 5/5")
    res["explicit"] = rows
    return res


def e5_closing(rig):
    """Objection 3: FULL while the Amplifier is closing -> voice at index 44; RELEASE while closing -> dropped."""
    P("== E5 (round 2) closing laws")
    res = {}
    # (i) voice started while closing
    bad = []; n = 0; alt = 0; nalt = 0; rows = []
    for en, snd, first in [("E0", 1, 15), ("E1", 1, 15), ("E0", 0, 15), ("E1", 1, 11)]:
        env = ENVS[en]; rig.set_env(env)
        for o1 in (21, 30, 45, 63):
            for o2, t2 in ((0, 15), (10, 12), (43, 15), (50, 15), (60, 12)):
                if first == 11 and o1 < 21: continue
                pre = {0: [(0, 15)]} if snd else {}
                sched = dict(pre); sched[PRE] = [(o1, first)]; sched[PRE + 1] = [(o2, t2)]
                fr, raw, vs, _ = run_real(rig, sched, PRE + 4)
                _, mraw, mvs = model_run(env, sched, PRE + 4)
                law = [x for x in vs if x[0] >= PRE] == [(PRE + 1, 44)]
                # alternative: onset at o2 + 44 even while closing
                def var(p):
                    f0 = p.amp.close_at
                    p.amp.close_at = lambda o_, f0=f0: (f0(o_), o_ + VT.CLOSE)[1]
                altraw = model_run(env, sched, PRE + 4, variant=var)[1]
                n += 1; alt += altraw != raw; nalt += o2 != 0
                rows.append((en, snd, first, o1, o2, [x for x in vs if x[0] >= PRE]))
                if not (raw == mraw and vs == mvs and law): bad.append(rows[-1])
    P("  (i) FULL/HALF(attack>0) at o1 >= 21 in b, FULL at o2 in b+1: %d cases, %d not matching model + law "
      "'voice at (b+1, 44)'; alternative 'o2 + 44' disagrees in %d of the %d cases with o2 != 0 (o2 = 0 cannot separate)"
      % (n, len(bad), alt, nalt))
    P("    e.g. %s" % rows[:3] + " ... " + str([r_ for r_ in rows if r_[4] in (50, 60)][:3]))
    if bad: P("    mismatches: %s" % bad[:4])
    check(not bad and n >= 20 and alt == nalt, "E5(i): voice started while closing starts at index 44 of the block, %d cases" % n)
    res["closing_start"] = {"cases": n, "mismatches": len(bad), "alt_disagree": alt, "alt_separable": nalt, "rows": rows}
    # (ii) release while closing dropped
    bad = []; n = 0; ctl = []; alt = 0
    for en in ("E0", "E1"):
        env = ENVS[en]; rig.set_env(env)
        for snd in (0, 1):
            for o1 in (21, 30, 40, 63) + (5, 10):
                for o2 in (0, 30, 63):
                    pre = {0: [(0, 15)]} if snd else {}
                    base = dict(pre); base[PRE] = [(o1, 15)]
                    sched = dict(base); sched[PRE + 1] = [(o2, 0)]
                    _, raw, vs, _ = run_real(rig, sched, PRE + 4)
                    _, braw, _, _ = run_real(rig, base, PRE + 4)
                    _, mraw, mvs = model_run(env, sched, PRE + 4)
                    if o1 >= 21:
                        def var(p):                   # alternative: the release is deferred until the close has ended
                            f0 = p.amp.release_at
                            def ra(o_, f0=f0):
                                if p.amp.st == p.amp.CLOSING: p.amp.start = False; p.amp.relpend = True; p.amp.cnt = o_; p.amp.ri = 0
                                else: f0(o_)
                            p.amp.release_at = ra
                        alt += model_run(env, sched, PRE + 4, variant=var)[1] != raw
                        n += 1
                        if not (raw == mraw and vs == mvs and raw == braw): bad.append((en, snd, o1, o2))
                    else:
                        ctl.append((en, snd, o1, o2, raw != braw, raw == mraw))
    P("  (ii) FULL at o1 >= 21 in b, RELEASE at o2 in b+1: %d cases, %d where output != no-release run or != model; "
      "alternative 'release deferred' disagrees in %d/%d" % (n, len(bad), alt, n))
    P("    controls o1 in {5, 10} (not closing at b+1): release audible %d/%d, model equal %d/%d"
      % (sum(c[4] for c in ctl), len(ctl), sum(c[5] for c in ctl), len(ctl)))
    check(not bad and n >= 20 and all(c[4] and c[5] for c in ctl),
          "E5(ii): RELEASE arriving while the Amplifier is closing is dropped (%d cases; %d controls audible)" % (n, len(ctl)))
    res["release_dropped"] = {"cases": n, "mismatches": len(bad), "alt_disagree": alt, "controls": ctl}
    return res


# ============================================================================================================ alternatives
def f_g(a):
    return VT.f32(a.g)


def overshoot():
    """Model-only read-out of the F047 case (E2 b) for the report: gain path of the Amplifier when a FULL arrives at offset o
    of block b and again at offset 0 of block b+1 (sounding voice, E0). Every value here is backed by E2's bit-exact match."""
    res = {}
    for o in (10, 20, 30, 40, 63):
        p = VT.Player(ENVS["E0"], 0)
        gains = []
        f0 = p.amp.frame
        def fr(x, f0=f0):
            was = p.amp.st == p.amp.CLOSING or (p.amp.close and p.amp.cnt == 0)
            y = f0(x); gains.append(p.amp.g if (was or p.amp.st == p.amp.CLOSING) else None); return y
        p.amp.frame = fr
        p.dispatch(0, 15)
        for b in range(PRE + 3):
            if b == PRE: p.dispatch(o, 15)
            if b == PRE + 1: p.dispatch(0, 15)
            p.render()
        g = [x for x in gains[PRE * N:] if x is not None]
        res[o] = {"closing_frames": len(g), "min_gain": min(g) if g else None, "last_gain": g[-1] if g else None}
    P("  model read-out, FULL at o in block b + FULL at 0 in b+1 (sounding, E0): closing frames / min gain: %s"
      % {o: (v["closing_frames"], round(v["min_gain"], 6)) for o, v in res.items()})
    return res


def overshoot_real(rig):
    """Emulator read-out: ratio out / (old-voice frame x volume) in block b+1 for FULL at o (block b) + FULL at 0 (b+1)."""
    env = ENVS["E0"]; rig.set_env(env); vol = VT.volume(env["volume"]); res = {}
    for o in (20, 30, 40, 63):
        fr, _, _, _ = run_real(rig, {0: [(0, 15)], PRE: [(o, 15)], PRE + 1: [(0, 15)]}, PRE + 3)
        rat = []
        for i in range(44):
            k = (PRE + 1) * N + i; j = k - VT.CLOSE + 1            # old voice: started at block 0 index 44, frame 1
            rat.append(fr[k][0] / VT.f32(VT.src_sample(j, 0) * vol))
        res[o] = {"ratio_first": rat[0], "ratio_min": min(rat), "ratio_last": rat[-1]}
    P("  emulator read-out, block b+1 frames 0..43 / (old voice x volume): %s"
      % {o: (round(v["ratio_first"], 4), round(v["ratio_min"], 4)) for o, v in res.items()})
    return res


def alternatives(rig):
    P("== ALT alternative explanations (each run against the real code on the E1 grid subset)")
    variants = {
        "onset at the offset (no close delay)": "noclose",
        "onset quantised to block start": "blockstart",
        "first latch in a block wins": "firstwins",
        "new voice's first frame = start (not start + 1)": "frame0",
        "hard cut at the offset (no 44-sample fade)": "hardcut",
    }
    out = {}
    for name, v in variants.items():
        nb = 0; n = 0
        for en in ("E0", "E1"):
            env = ENVS[en]; rig.set_env(env)
            for snd in (0, 1):
                pre = {0: [(0, 15)]} if snd else {}
                for o in (1, 10, 30, 63):
                    for sched_t in ([(o, 15)], [(o, 15), (min(o + 7, 63), 12)]):
                        sched = dict(pre); sched[PRE] = sched_t
                        fr, raw, _, _ = run_real(rig, sched, PRE + POST)
                        def var(p, v=v):
                            if v == "noclose":
                                f0 = p.amp.close_at
                                def ca(o_, f0=f0): f0(o_); p.amp.cnt = o_; return o_
                                p.amp.close_at = ca
                            elif v == "blockstart":
                                d0 = p.dispatch
                                p.dispatch = lambda o_, t_, d0=d0: d0(0, t_)
                            elif v == "frame0":
                                p.start = p.start - 1
                            elif v == "hardcut":
                                a_ = p.amp; e0 = a_._enter_close
                                def ec(a_=a_, e0=e0): e0(); a_.dstep = f_g(a_)
                                a_._enter_close = ec
                            elif v == "firstwins":
                                d0 = p.dispatch
                                def d1(o_, t_, d0=d0):
                                    if p.latch is None: d0(o_, t_)
                                p.dispatch = d1
                        _, mraw, _ = model_run(env, sched, PRE + POST, variant=var)
                        n += 1; nb += raw != mraw
        out[name] = {"cases": n, "disagree": nb}
        check(nb > 0, "alternative '%s' disagrees with the real code in %d of %d cases" % (name, nb, n))
    return out


# ============================================================================================================ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "out", "H011"))
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--rand-seeds", default="77,78")
    ap.add_argument("--nrand", type=int, default=160)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    im = sp16img.Image()
    VT.load_tables(None)
    rep = {"seed": a.seed}
    rep["S1"] = s1(im)
    r = random.Random(a.seed)
    rig = PlayerRig()
    rig.set_env(ENVS["E0"])
    P("  rig: PlayerUnit 0x%x (Amplifier 0x%x, +0x130 = %d after prepareToPlay), PPM 0x%x, PU+0x88 = 0x%x"
      % (rig.pu, rig.e.u32(rig.pu + 0x100), rig.e.u32(rig.e.u32(rig.pu + 0x100) + 0x130), rig.ppm, rig.e.u32(rig.pu + 0x88)))
    check(rig.e.u32(rig.e.u32(rig.pu + 0x100) + 0x130) == VT.CLOSE, "rig: Amplifier +0x130 = 44 after the real prepareToPlay(44100, 64)")
    if not a.only or "e1" in a.only: rep["E1"] = e1(rig, a.quick)
    if not a.only or "e2" in a.only: rep["E2"] = e2(rig, r, 10 if a.quick else 40)
    if not a.only or "alt" in a.only: rep["ALT"] = alternatives(rig); rep["overshoot"] = overshoot(); rep["overshoot_real"] = overshoot_real(rig)
    if not a.only or "e2x" in a.only: rep["E2x"] = e2x(rig, tuple(int(x) for x in a.rand_seeds.split(",")), 40 if a.quick else a.nrand)
    if not a.only or "e5" in a.only: rep["E5"] = e5_closing(rig)
    if not a.only or "e4" in a.only: rep["E4"] = e4_reader()
    if not a.only or "e3" in a.only: rep["E3"] = e3(nsteps=20 if a.quick else 60)
    rep["fails"] = FAILS
    rep["imports"] = rig.e.import_report()
    P("RESULT: %d failed checks (%.0f s)" % (len(FAILS), time.time() - t0))
    js = json.dumps(rep, indent=1, default=str, sort_keys=True)
    open(os.path.join(a.out, "H011_report.json"), "w").write(js)
    open(os.path.join(a.out, "H011_report.txt"), "w").write("\n".join(OUT) + "\n")
    print("report sha256 (json):", hashlib.sha256(js.encode()).hexdigest())


if __name__ == "__main__":
    main()
