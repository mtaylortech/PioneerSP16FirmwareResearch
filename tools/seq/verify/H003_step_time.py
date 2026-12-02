#!/usr/bin/env python3
"""H003 — the 1.60 step time law: stepTime 0x19401c, the candidate window (collect 0x19386c), and a bit-exact model of every
pattern-step dispatch of the real Sequencer::processBlock (real chain CM -> PHM -> Sequencer, as cycle 002 E4).

Target: target/EP085_Main_R_fw160 (1.60, SHA-256 3d1392a6...5464), read-only. Our own code; firmware bytes are read at run time
and never written to the outputs (outputs hold addresses, offsets, values and instruction text only).

Sections
  S1  static: instruction assertions for stepTime 0x19401c (0.25 immediate, step field +4, lock 10 / SequencerData+0x2c nudge
      x 1/192, step-0 wrap +0x230, Swing vt+0x10), its 4 call sites and their (nudge, swing) flags, collect 0x19386c (step
      count vt+0x240 = slot 144 0x196628 -> +0x22c, special cases N = 1/2/3, window rule, ignore byte +0x21b+t, isProgrammed
      0x351128, per-track order), the pattern loop (reverse order), the offset clamp, the length copies (PHM s2 @0x191314 every
      block; +0x22c/+0x230 tail 0x191690), the PatternData length bounds (lower 4 @0x35e050, upper prj::Config+0x14 = 64
      @0x3592c0, default 16), Swing s4 0x1a8968 and the metronome ratio +0x270 (0x191818..0x191858).
  E1  stepTime 0x19401c called directly on the real Sequencer: steps 0..63 x lock-10 values x track-default nudge x swing
      amount x flag pairs vs models/seq_steps.step_time (bit-exact).
  E2  SC2: the real ProcessorChain over [CM+8, PHM+0x10, Sequencer] at 5 tempos (120, 93.7, 174, 60.5, 133.33) x 3 pattern
      lengths (13, 16, 64 steps), 16 tracks, mixed types, some unprogrammed steps; every dispatch 0x199ae0 (block, track, step,
      type, offset) in order, every pattern-loop stepTime result and the block range compared with models/seq_steps.py.
  E3  alternatives: (a) the metronome ratio field (Sequencer+0xb4 u16 +0x5c/+0x5e -> +0x270) at 4 values leaves the step
      dispatches unchanged; (b) a track with ignore byte +0x21b+t set; (c) pattern length changed mid-play (16 -> 13 -> 64 -> 5).
  E4  SC3: offset clamp. Edge-case counts from E2; the real offset instructions 0x191e4c..0x191e88 run on chosen (delta, L);
      a crafted real-processBlock block where the upper clamp is hit (head-0 end set through PHM slot 4, nudge lock 10 = 1).
Run: .venv/bin/python -B harness/H003_step_time.py --out harness/out/H003   [--jobs 8] [--only s1,e1,e2,e3,e4]
"""
import argparse, hashlib, json, math, os, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
import darwin_ctr_fix                                          # noqa: E402
darwin_ctr_fix.install()
import emu                                                     # noqa: E402
from emu import d2u, u2d                                       # noqa: E402
import sp16img, rtti, standins                                 # noqa: E402
from standins import make_emu, fake_obj, rd_d, wr_d, dargs     # noqa: E402
import seq_clock, seq_steps                                    # noqa: E402

LOG, FAILS = [], []
PB_SEQ, PREP = 0x191218, 0x191130
FCG_CTOR, PHM_CTOR, CM_CTOR, NUDGER_CTOR, CM_SETUP = 0x1a4998, 0x1a8308, 0x1a6590, 0x1a6e84, 0x1a6800
SEQ_CTOR, SEQ_SIZE, SWING_CTOR, STEP_CTOR, SET_AS_INDEX, GET_AS_INDEX = 0x19484c, 0x1890, 0x1a8d70, 0x350600, 0x351814, 0x3533bc
STEP_TIME, DISPATCH, ST_RET_PATTERN, RAW_PC = 0x19401c, 0x199ae0, 0x191e08, 0x191e6c
TSIG_44 = 0x00040004


def P(s=""):
    print(s, flush=True); LOG.append(s)


def check(ok, msg):
    P(("  PASS " if ok else "  FAIL ") + msg)
    if not ok: FAILS.append(msg)


def ins_at(im, va):
    i = list(im.md.disasm(im.data[im.off(va):im.off(va) + 4], va))
    return ("%s %s" % (i[0].mnemonic, i[0].op_str)) if i else None


def assert_ins(im, exp, label):
    bad = [(hex(a), t, ins_at(im, a)) for a, t in sorted(exp.items()) if ins_at(im, a) != t]
    check(not bad, "%s: %d instruction assertions%s" % (label, len(exp), (" BAD %s" % bad) if bad else ""))


def dbl(im, va):
    return struct.unpack("<d", struct.pack("<II", im.u32(va), im.u32(va + 4)))[0]


# ============================================================================================================== S1 static
def s1(im, R):
    P("== S1 static: stepTime, its callers, collect, pattern loop, length copies, PatternData bounds, Swing s4, metronome ratio")
    assert_ins(im, {
        # stepTime(this r0, StepData* r1, nudge flag r2, swing flag r3)
        0x19401c: "vmov.f64 d16, #2.500000e-01", 0x194020: "cmp r2, #0", 0x194030: "ldr r1, [r1, #4]",
        0x194040: "vcvt.f64.s32 d17, s15", 0x194044: "vmul.f64 d8, d17, d16", 0x194048: "bne #0x19409c",
        0x19404c: "cmp r1, #0", 0x194054: "vcmpe.f64 d8, #0", 0x19405c: "vldrmi d16, [r5, #0x230]",
        0x194060: "vaddmi.f64 d8, d8, d16", 0x194064: "cmp r6, #0", 0x19406c: "ldr r0, [r5, #0x1c8]",
        0x194080: "ldr r1, [r1, #0x10]", 0x194084: "blx r1", 0x19408c: "vadd.f64 d8, d8, d16",
        0x1940a0: "mov r1, #0xa", 0x1940a4: "bl #0x3533bc", 0x1940a8: "cmn r0, #0x8000", 0x1940b8: "vldr d16, [pc, #0x58]",
        0x1940bc: "ldr r1, [r4, #4]", 0x1940c0: "vmla.f64 d8, d17, d16", 0x1940c8: "ldr r3, [r4]",
        0x1940cc: "add r3, r3, #0x5e", 0x1940d0: "ldr r7, [r5, r3, lsl #2]", 0x1940f0: "ldr r3, [r7, #0xc]",
        0x1940f4: "ldr r0, [r3, #0x2c]",
    }, "S1 stepTime 0x19401c")
    nud = dbl(im, 0x194118)
    check(nud == 1.0 / 192.0 == seq_steps.NUDGE_QN and "prj::SequencerData" in im.cstr(im.u32(0x194124), 160),
          "nudge unit pool 0x194118 = %r = 1/192 QN; +0x178+4*track = SwitchableObject<prj::SequencerData, 17> (assert string "
          "0x85e1d8), its +0x2c = track default nudge" % nud)
    check(im.u32(0x861564 + 0x10) == 0x1a8968, "Swing vt 0x861564 slot 4 (vt+0x10, called @0x194084) = 0x1a8968")
    calls = sorted(s for s, t, k in im.direct_calls() if t == STEP_TIME and k == "bl")
    check(calls == [0x1919cc, 0x191cf8, 0x191e04, 0x194678],
          "stepTime has exactly 4 direct callers: %s" % [hex(c) for c in calls])
    assert_ins(im, {0x1919b8: "mov r2, #1", 0x1919bc: "mov r3, r2", 0x191ce4: "mov r2, #1", 0x191ce8: "mov r3, r2",
                    0x191df0: "mov r2, #1", 0x191df4: "mov r3, r2", 0x194670: "mov r2, #1", 0x194674: "mov r3, #0",
                    0x191dfc: "ldr r5, [r1, sb]", 0x191e00: "mov r1, r5", 0x191ce0: "ldr r7, [r4, #0x284]"},
               "S1 caller flags: processBlock 0x1919cc (pending list), 0x191cf8 (pending items merged into the candidates), "
               "0x191e04 (pattern candidates) pass (nudge 1, swing 1); processStep 0x194678 (retrigger record) passes (1, 0); "
               "r1 is always a StepData* (no length/scale argument)")
    assert_ins(im, {
        # collect(this, r1 = +0x280 (16th index of block start), r2 = +0x238 switch byte)
        0x191ca8: "ldr r1, [r5, #0x280]", 0x191cb4: "ldrb r2, [r4, #0x238]", 0x191cb8: "bl #0x19386c",
        0x1938bc: "ldrb sl, [r5, #0x22b]", 0x1938dc: "ldr r3, [r3, #0x240]", 0x1938e4: "cmp r0, #2", 0x1938f0: "cmp r0, #3",
        0x1938f8: "cmp r0, #1", 0x193908: "bic r8, r8, r8, asr #31", 0x193910: "ldr r3, [r3, #0x24]",
        0x193918: "vmov.f64 d16, #4.000000e+00", 0x193934: "bl #0x100f0", 0x193938: "vmov.f64 d16, #5.000000e-01",
        0x193948: "bpl #0x193d34", 0x193954: "subne r3, r8, #1", 0x193958: "subeq r3, r6, #1", 0x193978: "cmp r6, r8",
        0x19397c: "movle r8, #0", 0x1939f8: "ldr r2, [r5, #0xb0]", 0x193a04: "add r8, r5, #0x218", 0x193a10: "add r8, r8, #2",
        0x193a18: "ldrb r3, [r8, #1]!", 0x193a24: "ldr r3, [r4, #0x30]", 0x193aac: "ldr r3, [r4, #0x2c]",
        0x193b34: "ldr r3, [r4, #0x28]", 0x193a64: "ldr r2, [r2, #0x2c]", 0x193a68: "mov sl, #0x98",
        0x193a70: "mla sl, sl, r3, r2", 0x193a78: "bl #0x351128", 0x193d40: "add r8, r8, #1", 0x193d50: "movle r8, #0",
        0x193d54: "cmp r8, r2", 0x193d5c: "addne r8, r8, #1",
        # slot 144 = step count; isProgrammed
        0x196628: "ldr r0, [r0, #0x22c]", 0x35112c: "cmn r3, #0x7f", 0x351138: "adds r0, r0, #0x7e",
        # pattern loop: candidates last -> first, offset clamp
        0x191db0: "ldr r8, [r5, #8]", 0x191dbc: "sub r8, r8, #1", 0x191ddc: "sub r8, r8, #1", 0x191de4: "cmn r8, #1",
        0x191e28: "bl #0x1936dc", 0x191e48: "bl #0x1937a0", 0x191e5c: "vmul.f64 d17, d17, d18",
        0x191e60: "vdiv.f64 d16, d17, d16", 0x191e64: "vcvt.s32.f64 s15, d16", 0x191e70: "movlt r2, #0",
        0x191e7c: "sub r7, r7, #1", 0x191e84: "movge r3, r7", 0x191ef0: "bl #0x19412c",
        # length copies: PHM s2 every block; Sequencer +0x22c/+0x230 at the block tail
        0x1912d8: "ldrb r3, [r3, #0x28]", 0x191308: "vmul.f64 d16, d10, d9", 0x19130c: "ldr ip, [r3, #8]",
        0x191378: "str r0, [r4, #0x280]", 0x191374: "ldr r3, [r3, #0x2c]", 0x19138c: "str r0, [sp, #0x2c]",
        0x191690: "ldr r8, [sp, #0x2c]", 0x191698: "bne #0x19171c", 0x19169c: "ldr r3, [r4, #0x280]",
        0x1916a4: "beq #0x19171c", 0x1916bc: "str fp, [r4, #0x22c]", 0x1916c4: "vstr d16, [r4, #0x230]",
        0x1916c8: "bl #0x1937c8", 0x19171c: "ldr r3, [r4, #0x22c]", 0x191724: "cmp r3, sb", 0x191728: "bne #0x1916a8",
        0x1911b0: "ldrb r3, [r3, #0x28]", 0x1911b8: "str r3, [r4, #0x22c]", 0x1911dc: "vstr d16, [r4, #0x230]",
        0x192748: "bl #0x35428c", 0x192754: "str fp, [r4, #0x22c]", 0x192760: "vstr d16, [r4, #0x230]",
        # PatternData length object (+0x24): bounds lower 4 / upper Config+0x14 / default 16 ; prj::Config ctor
        0x35e04c: "ldrb r1, [r6, #4]", 0x35e050: "mov r3, #4", 0x35e054: "ldrb r2, [r6, #0x14]", 0x35e058: "mov ip, #0x10",
        0x35e068: "bl #0x353bc4", 0x353bd4: "strb r3, [r4, #2]", 0x353bf4: "strb r2, [r4, #1]", 0x353bf8: "strb r3, [r4, #4]",
        0x3542a4: "cmp r4, r1", 0x3542b4: "cmp r5, r1", 0x3542bc: "strb r7, [r6, #4]",
        0x3592c0: "mov r2, #0x40", 0x3592c8: "str r2, [r4, #0x14]", 0x1867e8: "ldr r0, [pc, #-0x350]", 0x1867ec: "bl #0x359284",
        # Swing s4: f = t - trunc(t); triangle; (amount/100) * w
        0x1a896c: "vcvt.s32.f64 s15, d17", 0x1a8980: "vsub.f64 d16, d17, d16", 0x1a8990: "vmov.f64 d17, #3.000000e+00",
        0x1a8998: "ldr r3, [r4, #4]", 0x1a89a0: "ldr r3, [r3]", 0x1a89a4: "ldr r3, [r3]", 0x1a89b0: "vdiv.f64 d16, d17, d16",
        0x1a89b4: "vmul.f64 d17, d16, d18", 0x1a89d8: "vneg.f64 d16, d16",
        # metronome ratio +0x270 = u16[+0xb4 obj +0x5c] / u16[+0x5e] (1.0 if 0); used only for the metronome test
        0x191818: "ldrh r3, [r2, #0x5e]", 0x191828: "ldrhne r2, [r2, #0x5c]", 0x19184c: "vdivne.f64 d16, d17, d16",
        0x191858: "vstr d16, [r4, #0x270]", 0x1918a8: "bl #0x1936dc",
    }, "S1 collect / pattern loop / length copies / PatternData bounds / Swing / metronome")
    check(dbl(im, 0x85e9f0) == 0.25 and im.u32(0x191208) == 0x85e9f0 and dbl(im, 0x1a8a38) == 1.0 / 12.0 and
          dbl(im, 0x1a8a30) == 100.0 and im.u32(0x1864a0) == 0xf5366c and im.u32(0x1837c8 + 8 + 0xb04) == 0xf5366c,
          "constants: 0.25 @0x85e9f0 (PHM length and +0x230 scale), Swing 1/12 @0x1a8a38 and 100.0 @0x1a8a30; prj::Config is the "
          "function-local static 0xf5366c (ctor 0x359284) passed to PatternData ctor 0x35de70 @0x1837e4")
    # readers of +0x270 in the Sequencer code range: only setRealTimeSequenceData 0x19050c
    import re
    rd = [(hex(i.address), i.mnemonic) for i in im.disasm(0x18f000, 0x19a000) if re.search(r"#0x27[0-4]\]", i.op_str)]
    check(rd == [("0x19050c", "vldrne"), ("0x191858", "vstr")],
          "+0x270 (metronome ratio, the only non-constant 'step-like' QN field) in 0x18f000..0x19a000: writer 0x191858, reader only "
          "0x19050c (setRealTimeSequenceData); stepTime/collect never read it: %s" % rd)
    R["S1"] = {"stepTime_callers": [hex(c) for c in calls], "nudge_unit": nud, "metronome_ratio_refs": rd}


# ============================================================================================================== rig
class ClockRig:
    """Real CM + FCG(+SCG) + PHM objects, built by the real 1.60 ctors (as harness/H002_block_loop.py)."""
    def __init__(self, tempo=120.0):
        self.e = e = make_emu()
        self.ticks = 0
        def tick(e_): self.ticks += 1
        self.midi = fake_obj(e, "MIDISYS", {2: tick}, size=0x40)
        self.fcg = e.malloc(0xd8 + 0x40); e.wr(self.fcg, b"\0" * (0xd8 + 0x40))
        lo, hi = dargs(120.0)
        e.call(FCG_CTOR, self.fcg, 0, lo, hi, stack_args=(TSIG_44,))
        self.scg = e.u32(self.fcg + 0x24)
        self.phm = e.malloc(0x370 + 0x40); e.wr(self.phm, b"\0" * (0x370 + 0x40))
        e.call(PHM_CTOR, self.phm, self.fcg, self.midi)
        self.nud = e.malloc(0x40); e.wr(self.nud, b"\0" * 0x40)
        e.call(NUDGER_CTOR, self.nud, 0, *dargs(5.0), stack_args=(*dargs(60.0), *dargs(220.0)))
        self.tempo_cell = e.malloc(8); self.tempo_pp = e.malloc(4); e.w32(self.tempo_pp, self.tempo_cell)
        wr_d(e, self.tempo_cell, tempo)
        self.cm = e.malloc(0x178 + 0x40); e.wr(self.cm, b"\0" * (0x178 + 0x40))
        e.call(CM_CTOR, self.cm, 0, 0, self.fcg, stack_args=(self.tempo_pp, 0, *dargs(5.0), *dargs(60.0), *dargs(220.0)))
        e.call(CM_SETUP, self.cm, self.nud, 0)
        self.buf = e.malloc(0x100); e.wr(self.buf, b"\0" * 0x100)
        ch = e.malloc(8 * 4096); e.wr(ch, b"\0" * 8 * 4096)
        e.w32(self.buf, 2); e.w32(self.buf + 0xc, self.buf + 0x14); e.w32(self.buf + 0x14, ch); e.w32(self.buf + 0x18, ch + 4 * 4096)
        self.midibuf = e.malloc(0x40); e.wr(self.midibuf, b"\0" * 0x40)


class StepRig:
    """Real Sequencer (real ctor + prepareToPlay) in the real pre ProcessorChain [CM+8, PHM+0x10, Sequencer], real Swing,
    programmed PatternData (16 tracks x 64 StepData, real StepData ctor / setAsIndex), per-track SequencerData stand-ins
    (+0x2c = track default nudge), no-op receivers. Hooks: dispatch 0x199ae0 entry and the pattern-loop stepTime return 0x191e08."""
    def __init__(self, tempo=120.0, steps=16, pattern=None, track_nudge=None, swing_amount=0, n=64, ratio=(0, 0), ignore=()):
        self.cr = cr = ClockRig(tempo=tempo)
        self.e = e = cr.e
        self.n = n
        self.blk = -1
        self.disp, self.st = [], []
        self.metro = fake_obj(e, "METRO", {2: lambda e_: None}, size=0x100)
        self.arg2 = fake_obj(e, "SYS58C", {})
        self.swing_amt = e.malloc(4); e.w32(self.swing_amt, swing_amount & 0xffffffff)
        self.swing_pp = e.malloc(4); e.w32(self.swing_pp, self.swing_amt)
        self.swing = e.malloc(0x20); e.wr(self.swing, b"\0" * 0x20); e.call(SWING_CTOR, self.swing, self.swing_pp)
        self.arg8 = e.malloc(0x100); e.wr(self.arg8, b"\0" * 0x100)
        e.wr(self.arg8 + 0x5c, struct.pack("<HH", *ratio))              # metronome ratio numerator / denominator (u16)
        self.cfg = e.malloc(0x60); e.wr(self.cfg, b"\0" * 0x60)
        for k, v in enumerate([4, 0xc, 16, 16, 16, 1, 999, 4, 16, 64, 2]):      # HTAS config as in H001/H002 (likely)
            e.w32(self.cfg + 4 * k, v)
        self.pd = e.malloc(0x100); e.wr(self.pd, b"\0" * 0x100); e.wr(self.pd + 0x28, bytes([steps]))
        tracks = e.malloc(4 * 16); e.w32(self.pd + 0x2c, tracks)
        self.arr = {}
        for t in range(16):
            arr = e.malloc(0x98 * 64)
            for s_ in range(64):
                e.call(STEP_CTOR, arr + 0x98 * s_, 15)
            e.w32(tracks + 4 * t, arr); self.arr[t] = arr
        self.arr_lo, self.arr_hi = min(self.arr.values()), max(self.arr.values()) + 0x98 * 64
        self.arr_of = {a: t for t, a in self.arr.items()}
        for (t, idx), (stp, typ, lock10) in (pattern or {}).items():
            a = self.arr[t] + 0x98 * idx
            e.wr(a, struct.pack("<iii", t, stp, typ))
            if lock10 != seq_steps.EMPTY_LOCK:
                e.call(SET_AS_INDEX, a, 10, lock10 & 0xffffffff, 0)
        so = e.malloc(0x100); e.wr(so, b"\0" * 0x100)
        idx = e.malloc(4); e.w32(idx, 0); e.w32(so + 8, idx); e.w32(so + 0x50, 0); e.w32(so + 0xc, self.pd)
        vec = e.malloc(0x10); e.w32(vec, so)
        self.sodata = e.malloc(0x10); e.w32(self.sodata, vec)
        self.this = e.malloc(SEQ_SIZE + 0x100); e.wr(self.this, b"\xa5" * (SEQ_SIZE + 0x100))
        e.call(SEQ_CTOR, self.this, self.cfg, self.arg2, cr.phm, stack_args=(cr.cm, self.swing, self.metro + 0x80, self.arg8))
        e.w32(self.this + 0x1b8, self.sodata)
        for t in range(16):                      # per-track SwitchableObjects; +0x178+4t -> SequencerData (+0x2c = nudge)
            for base in (0xb8, 0xf8, 0x138, 0x178):
                so_t = e.malloc(0x100); e.wr(so_t, b"\0" * 0x100); cell = e.malloc(4); e.w32(cell, 0); e.w32(so_t + 8, cell)
                d = e.malloc(0x200); e.wr(d, b"\0" * 0x200); e.w32(so_t + 0xc, d)
                if base == 0x178: e.w32(d + 0x2c, (track_nudge or {}).get(t, 0) & 0xffffffff)
                e.w32(self.this + base + 4 * t, so_t)
        g = e.u32(self.this + 0x1cc)             # +0x1cc group objects: vt+0x48 -> -1 (as H002)
        for t in range(16):
            o = fake_obj(e, "GRP%d" % t, {18: lambda e_: e_.setr(0, 0xffffffff), 12: lambda e_: e_.setr(0, 0)}, size=0x40, nslots=24)
            e.w32(g + 0xc + 4 * t, o)
        T = e.u32(self.this + 0x1d0)             # receiver table + ITrack*: no-op stand-ins (every slot returns, r0 unchanged)
        first = fake_obj(e, "RCV", {s_: (lambda e_: None) for s_ in range(40)}, size=0x40)
        vt = e.u32(first)
        for k in range(1, 0x284 // 4):
            o = first if k == 1 else e.malloc(0x40)
            if k > 1: e.wr(o, b"\0" * 0x40); e.w32(o, vt)
            e.w32(T + 4 * k, o)
        for t in range(16):
            o = e.malloc(0x40); e.wr(o, b"\0" * 0x40); e.w32(o, vt); e.w32(self.this + 0x1d4 + 4 * t, o)
        e.call(PREP, self.this, 0, *dargs(44100.0), stack_args=(n,))
        for t in ignore:                         # Sequencer byte +0x21b+t (read by collect 0x193a18 and processStep 0x194340)
            e.wr(self.this + 0x21b + t, b"\x01")
        self.chain = e.malloc(0xa8 + 0x40); e.wr(self.chain, b"\0" * (0xa8 + 0x40))
        e.call(0x1b8a00, self.chain, 0)
        for member in (cr.cm + 8, cr.phm + 0x10, self.this):
            e.call(0x1b8c54, self.chain, member, 0xffffffff)
        e.add_watch(DISPATCH, lambda e_: self.disp.append((self.blk,) + struct.unpack("<iii", e_.rd(e_.r(2), 12)) + (e_.r(1),)))
        e.add_watch(ST_RET_PATTERN, lambda e_: self.st.append((self.blk, e_.r(5), (e_.r(1) << 32) | e_.r(0))))
        self.raw = []                            # raw trunc(n*delta/L) in r3 at 0x191e6c (pattern loop), before the clamp
        e.add_watch(RAW_PC, lambda e_: self.raw.append((self.blk, e_.r(3) - (1 << 32) if e_.r(3) & 0x80000000 else e_.r(3))))

    def where(self, sd):
        off = sd - self.arr_lo
        for a, t in self.arr_of.items():
            if a <= sd < a + 0x98 * 64:
                return t, (sd - a) // 0x98
        return None, None

    def start(self):
        self.e.vcall(self.this + 0x8c, 3, 0)               # ISequencerTransport slot 3: state 0 -> 1

    def set_steps(self, s):
        self.e.wr(self.pd + 0x28, bytes([s]))

    def set_end(self, v):
        self.e.vcall(self.cr.phm, 4, 0, *dargs(v))         # PHM slot 4 setEnd(0, v) (reposition)

    def block(self):
        self.blk += 1
        cr = self.cr
        cr.e.w32(cr.buf + 4, self.n)
        cr.e.call(0x1b8aec, self.chain, cr.buf, cr.midibuf)
        p = cr.phm; e = self.e
        return (rd_d(e, p + 0xa8), rd_d(e, p + 0x138), rd_d(e, p + 0x1c8), e.u32(self.this + 0x280),
                struct.unpack("<i", e.rd(p + 0x348, 4))[0])


# ============================================================================================================== pattern design
TYPES = (15, 11, 8, 0)


def make_pattern(steps, holes=True):
    """16 tracks; every step programmed except some holes (track 3: idx % 3 == 2; track 9: even idx; track 14: idx % 5 == 4);
    trigger types cycle 15/11/8/0 by (track + idx); header step field = idx; lock 10 empty (nudge 0)."""
    pat = {}
    for t in range(16):
        for i in range(steps):
            if holes and ((t == 3 and i % 3 == 2) or (t == 9 and i % 2 == 0) or (t == 14 and i % 5 == 4)):
                continue
            pat[(t, i)] = (i, TYPES[(t + i) % 4], seq_steps.EMPTY_LOCK)
    return pat


def run_case(args):
    """One scenario on its own emulator (worker process). Returns per-scenario comparison results."""
    (tag, tempo, steps_sched, nblocks, pre, kw, set_end_at) = args
    t0 = time.time()
    steps0 = steps_sched[0][1]
    maxsteps = max(s for _, s in steps_sched)
    pat = make_pattern(maxsteps)
    rig = StepRig(tempo=tempo, steps=steps0, pattern=pat, **kw)
    sfn = lambda k: [s for (k0, s) in steps_sched if k0 <= k][-1]
    mkw = {k: v for k, v in kw.items() if k in ("track_nudge", "swing_amount", "ignore")}
    model = seq_steps.SeqStepsModel(tempo=tempo, steps=sfn, pattern=pat, **mkw)
    rng_bad, st_bad, ev_rig, ev_model, cand_bad, raw_bad, raw_hist_rig = 0, 0, [], [], 0, 0, []
    err = None
    edge = {"raw_ge_n": 0, "raw_lt_0": 0, "delta_zero": 0, "offset_0": 0, "offset_n_1": 0, "wrap_block_events": 0,
            "wrap_blocks": 0, "first_block_events": 0}
    meta = []
    for k in range(nblocks):
        if k == pre:
            rig.start(); model.start()
        if set_end_at and k in set_end_at:
            rig.set_end(set_end_at[k]); model.set_end(set_end_at[k])
        rig.set_steps(sfn(k))
        nd, ns, nr = len(rig.disp), len(rig.st), len(rig.raw)
        try:
            got = rig.block()
        except emu.EmuAbort as x:
            err = "block %d: %s" % (k, x); break
        rngm, cands, ev = model.block()
        if any(d2u(a) != d2u(b) for a, b in zip(got[:3], rngm[:3])) or got[3] != rngm[3] or got[4] != rngm[4]:
            rng_bad += 1
        st_rig = [rig.where(sd) + (u,) for (_, sd, u) in rig.st[ns:]]
        st_mod = [(t, idx, d2u(tt)) for (t, idx, tt) in cands]
        if st_rig != st_mod:
            cand_bad += 1
            if cand_bad <= 3: meta.append(("cand_mismatch", k, st_rig[:6], st_mod[:6]))
        if [r for (_, r) in rig.raw[nr:]] != [raw for (*_, raw) in ev]:
            raw_bad += 1
        raw_hist_rig += [r for (_, r) in rig.raw[nr:]]
        er = [d[1:] for d in rig.disp[nd:]]
        em = [(t, stp, typ, off) for (t, stp, typ, off, d, raw) in ev]
        ev_rig += [(k,) + x for x in er]; ev_model += [(k,) + x for x in em]
        wrap = rngm[1] < rngm[0]
        if wrap: edge["wrap_blocks"] += 1
        for (t, stp, typ, off, d, raw) in ev:
            if raw >= model.n: edge["raw_ge_n"] += 1
            if raw < 0: edge["raw_lt_0"] += 1
            if d == 0.0: edge["delta_zero"] += 1
            if off == 0: edge["offset_0"] += 1
            if off == model.n - 1: edge["offset_n_1"] += 1
            if wrap: edge["wrap_block_events"] += 1
            if k == pre: edge["first_block_events"] += 1
    same_list = ev_rig == ev_model
    n_mis = sum(1 for a, b in zip(ev_rig, ev_model) if a != b)
    sr, sm = set(ev_rig), set(ev_model)
    off_mis = len({x[:4] for x in ev_rig} & {x[:4] for x in ev_model}) - len(sr & sm)
    extra = {"seq_270": rd_d(rig.e, rig.this + 0x270), "seq_22c": rig.e.u32(rig.this + 0x22c),
             "seq_230": rd_d(rig.e, rig.this + 0x230)}
    return {"tag": tag, "tempo": tempo, "steps": steps_sched, "blocks": rig.blk + 1, "abort": err, "range_mismatch_blocks": rng_bad,
            "candidate_mismatch_blocks": cand_bad, "raw_mismatch_blocks": raw_bad,
            "raw_rig_ge_n": sum(1 for r in raw_hist_rig if r >= rig.n), "raw_rig_lt_0": sum(1 for r in raw_hist_rig if r < 0),
            "raw_rig_max": max(raw_hist_rig) if raw_hist_rig else None, "events_rig": len(ev_rig), "events_model": len(ev_model),
            "ordered_equal": same_list, "positional_mismatches": n_mis, "missing": len(sm - sr), "extra": len(sr - sm),
            "offset_mismatch": off_mis, "edge": edge, "stepTime_calls": len(rig.st), "meta": meta, "seconds": round(time.time() - t0, 1),
            "first_events": ev_rig[:5], "types_seen": sorted(set(x[3] for x in ev_rig)),
            "tracks_seen": sorted(set(x[1] for x in ev_rig)), "extra_fields": extra,
            "digest": hashlib.sha256(repr(ev_rig).encode()).hexdigest()}


def qn_blocks(tempo, qn):
    return int(qn * 60.0 * 44100.0 / (64.0 * tempo)) + 20


# ============================================================================================================== E1 stepTime direct
def e1(R):
    P("== E1 stepTime 0x19401c called directly (real Sequencer, real Swing, real StepData/getAsIndex) vs seq_steps.step_time")
    out = {}
    tot = bad = 0; ex = []
    for amount in (0, 37, 100):
        tn = {0: 0, 1: 7, 2: -3, 3: -96}
        rig = StepRig(tempo=120.0, steps=16, pattern={}, track_nudge=tn, swing_amount=amount)
        e = rig.e
        seq_len = rd_d(e, rig.this + 0x230)
        sd = e.malloc(0x98)
        rt_bad = 0
        for t in (0, 1, 2, 3):
            for step in list(range(0, 64)):
                for lock in (seq_steps.EMPTY_LOCK, -96, -1, 0, 1, 5, 48, 96):
                    e.call(STEP_CTOR, sd, 15); e.wr(sd, struct.pack("<iii", t, step, 15))
                    if lock != seq_steps.EMPTY_LOCK:
                        e.call(SET_AS_INDEX, sd, 10, lock & 0xffffffff, 0)
                    g = e.call(GET_AS_INDEX, sd, 10)[0]
                    g = g - (1 << 32) if g & 0x80000000 else g
                    if g != lock: rt_bad += 1
                    for f2, f3 in ((1, 1), (1, 0), (0, 1), (0, 0)):
                        r0, r1 = e.call(STEP_TIME, rig.this, sd, f2, f3)
                        got = u2d((r1 << 32) | r0)
                        exp = seq_steps.step_time(step, lock, tn[t], seq_len, amount, bool(f2), bool(f3))
                        tot += 1
                        if d2u(got) != d2u(exp):
                            bad += 1
                            if len(ex) < 5: ex.append((amount, t, step, lock, f2, f3, got, exp))
        out[str(amount)] = {"lock_roundtrip_mismatch": rt_bad}
        # samples for the record
        if amount == 37:
            smp = []
            for (t, step, lock) in ((0, 1, seq_steps.EMPTY_LOCK), (1, 0, seq_steps.EMPTY_LOCK), (3, 0, seq_steps.EMPTY_LOCK),
                                    (0, 0, -1), (2, 6, 5)):
                e.call(STEP_CTOR, sd, 15); e.wr(sd, struct.pack("<iii", t, step, 15))
                if lock != seq_steps.EMPTY_LOCK: e.call(SET_AS_INDEX, sd, 10, lock & 0xffffffff, 0)
                r0, r1 = e.call(STEP_TIME, rig.this, sd, 1, 1)
                smp.append({"track": t, "step": step, "lock10": lock, "track_nudge": tn[t], "t": u2d((r1 << 32) | r0)})
            out["samples_swing37"] = smp
    P("  %d calls, %d mismatches; first: %s" % (tot, bad, ex[:3]))
    P("  samples (swing 37): %s" % out.get("samples_swing37"))
    check(bad == 0 and tot >= 10000 and all(v["lock_roundtrip_mismatch"] == 0 for k, v in out.items() if k.isdigit()),
          "E1: %d direct stepTime calls (steps 0..63 x 8 lock-10 values x 4 track defaults {0, 7, -3, -96} x swing {0, 37, 100} x 4 "
          "flag pairs) == step_time() bit-exactly; t = step*0.25 [+ v/192, v = lock 10 or SequencerData+0x2c] [+ len if step 0 "
          "and t < 0] [+ Swing s4(t)]; setAsIndex/getAsIndex lock 10 round-trips" % tot)
    R["E1"] = {"calls": tot, "mismatches": bad, "examples": ex, "detail": out}


# ============================================================================================================== E2 SC2
TEMPOS = (120.0, 93.7, 174.0, 60.5, 133.33)
LENGTHS = (13, 16, 64)


def e2_cases():
    cases = []
    for tempo in TEMPOS:
        for L in LENGTHS:
            loops = 2.5 if L < 64 else 1.3
            nb = qn_blocks(tempo, loops * L * 0.25) + 8
            cases.append(("t%g_s%d" % (tempo, L), tempo, [(0, L)], nb, 8, {}, None))
    return cases


def summarize(name, res):
    tot_r = sum(r["events_rig"] for r in res); tot_m = sum(r["events_model"] for r in res)
    P("  %-26s %6s %7s %7s %5s %5s %5s %5s %6s %5s %5s" % ("case", "blocks", "ev_rig", "ev_mod", "miss", "extra", "offmm", "rngmm",
                                                       "candmm", "rawmm", "secs"))
    for r in res:
        P("  %-26s %6d %7d %7d %5d %5d %5d %5d %6d %5d %5.0f%s" % (r["tag"], r["blocks"], r["events_rig"], r["events_model"],
          r["missing"], r["extra"], r["offset_mismatch"], r["range_mismatch_blocks"], r["candidate_mismatch_blocks"],
          r["raw_mismatch_blocks"], r["seconds"],
          ("  ABORT " + r["abort"]) if r["abort"] else ""))
        for m in r["meta"]: P("     %s" % (m,))
    return tot_r, tot_m


def pool_map(cases, jobs):
    if jobs <= 1:
        return [run_case(c) for c in cases]
    import multiprocessing as mp
    with mp.get_context("spawn").Pool(jobs) as pool:
        return pool.map(run_case, cases, chunksize=1)


def e2(R, jobs):
    P("== E2 SC2: real chain CM -> PHM -> Sequencer, 5 tempos x 3 lengths, every dispatch vs models/seq_steps.py")
    res = pool_map(e2_cases(), jobs)
    tot_r, tot_m = summarize("E2", res)
    ok = all(r["abort"] is None and r["ordered_equal"] and r["range_mismatch_blocks"] == 0 and r["candidate_mismatch_blocks"] == 0
             and r["raw_mismatch_blocks"] == 0 for r in res)
    edge = {k: sum(r["edge"][k] for r in res) for k in res[0]["edge"]}
    edge["real_raw_ge_n"] = sum(r["raw_rig_ge_n"] for r in res); edge["real_raw_lt_0"] = sum(r["raw_rig_lt_0"] for r in res)
    edge["real_raw_max"] = max(r["raw_rig_max"] for r in res)
    P("  totals: %d rig events, %d model events; edge counts %s" % (tot_r, tot_m, edge))
    check(ok and tot_r >= 10000 and tot_r == tot_m,
          "E2: %d dispatch events over %d blocks (15 cases): ordered lists (block, track, step, type, offset) identical, 0 missing, "
          "0 extra, 0 offset mismatches; the real raw trunc(n*delta/L) (r3 @0x191e6c) == model raw for every event; block range / 16th "
          "indices and every pattern-loop stepTime result (%d) identical"
          % (tot_r, sum(r["blocks"] for r in res), sum(r["stepTime_calls"] for r in res)))
    check(all(set(r["types_seen"]) == set(TYPES) for r in res), "E2: all four trigger types 15/11/8/0 dispatched in every case")
    R["E2"] = {"cases": res, "events": tot_r, "edge": edge}
    return edge


# ============================================================================================================== E3 alternatives
def e3(R, jobs):
    P("== E3 alternatives: metronome ratio field, ignore byte, mid-play length change")
    cases = []
    for num, den in ((0, 0), (1, 8), (1, 3), (3, 4)):
        cases.append(("ratio_%d_%d" % (num, den), 120.0, [(0, 16)], 1500, 8, {"ratio": (num, den)}, None))
    cases.append(("ignore_t5_t12", 133.33, [(0, 16)], 1500, 8, {"ignore": (5, 12)}, None))
    nb = 6000
    cases.append(("len_16_13_64_5", 174.0, [(0, 16), (900, 13), (2100, 64), (4600, 5)], nb, 8, {}, None))
    cases.append(("len_13_4_37", 93.7, [(0, 13), (1300, 4), (2200, 37)], 5000, 8, {}, None))
    res = pool_map(cases, jobs)
    summarize("E3", res)
    rr = {r["tag"]: r for r in res}
    dig = {r["tag"]: r["digest"] for r in res if r["tag"].startswith("ratio")}
    p270 = {r["tag"]: r["extra_fields"]["seq_270"] for r in res if r["tag"].startswith("ratio")}
    P("  ratio cases: +0x270 = %s; dispatch digests %s" % (p270, {k: v[:12] for k, v in dig.items()}))
    check(len(set(dig.values())) == 1 and len(set(p270.values())) == 4 and
          all(rr[k]["ordered_equal"] and rr[k]["candidate_mismatch_blocks"] == 0 and rr[k]["raw_mismatch_blocks"] == 0 for k in dig),
          "E3a: the metronome ratio u16[+0x5c]/u16[+0x5e] (the only other QN-per-unit field; +0x270 = %s) changes nothing in the step "
          "dispatch list (4 identical digests) and the model without it matches" % sorted(p270.values()))
    ig = rr["ignore_t5_t12"]
    check(ig["ordered_equal"] and ig["candidate_mismatch_blocks"] == 0 and ig["raw_mismatch_blocks"] == 0 and ig["events_rig"] > 0
          and 5 not in ig["tracks_seen"] and 12 not in ig["tracks_seen"],
          "E3b: tracks 5 and 12 with byte +0x21b+t = 1 are skipped by collect (model with ignore set matches, %d events)" % ig["events_rig"])
    for k in ("len_16_13_64_5", "len_13_4_37"):
        r = rr[k]
        check(r["ordered_equal"] and r["candidate_mismatch_blocks"] == 0 and r["range_mismatch_blocks"] == 0 and
              r["raw_mismatch_blocks"] == 0,
              "E3c %s: pattern length changed mid-play %s: model (PHM length every block, Sequencer +0x22c/+0x230 copy at the block "
              "tail) matches, %d events; final +0x22c = %d" % (k, r["steps"], r["events_rig"], r["extra_fields"]["seq_22c"]))
    R["E3"] = {"cases": res}


# ============================================================================================================== E4 SC3
def offset_snippet(e, this, n, d, L):
    """Run the real instructions 0x191e44..0x191e88 (r4 = this, [r4+0x250] = n, [r4+0x258] = L, r0:r1 = delta) and read the
    clamped offset from [sp+0x30]. Entry at 0x191e4c with r7 = n (the ldr at 0x191e44 is replayed by writing r7)."""
    wr_d(e, this + 0x258, L); e.w32(this + 0x250, n)
    uc = e.uc
    sp = emu.STACK_BASE + emu.STACK_SIZE - 0x400
    uc.reg_write(emu.SP, sp)
    u = d2u(d)
    e.setr(0, u & 0xffffffff); e.setr(1, u >> 32); e.setr(4, this); e.setr(7, n)
    e.w32(sp + 0x30, 0xdeadbeef)
    uc.emu_start(0x191e4c, 0x191e8c)
    v = e.u32(sp + 0x30)
    return v - (1 << 32) if v & 0x80000000 else v


def e4(R, edge, jobs):
    P("== E4 SC3: offset clamp and edge cases")
    P("  E2 edge counts: %s" % edge)
    rig = StepRig(tempo=120.0, steps=16, pattern={})
    e = rig.e
    L = 0.0029024943310657597
    cases = [(0.0, L), (L * 0.5, L), (L, L), (L * 1.5, L), (-1e-9, L), (-L, L), (math.nextafter(L, 0), L), (1e-300, L)]
    got = [(d, l, offset_snippet(e, rig.this, 64, d, l), seq_clock.sample_offset(64, d, l)) for d, l in cases]
    for g in got: P("    snippet delta %.17g L %.17g -> real %d, model %d" % g)
    check(all(g[2] == g[3] for g in got) and any(g[2] == 63 and g[0] >= g[1] for g in got) and any(g[2] == 0 and g[0] < 0 for g in got),
          "E4a: the real offset instructions 0x191e4c..0x191e88 clamp raw >= n to n-1 (delta >= L) and raw < 0 to 0 (delta < 0); "
          "== sample_offset() for all %d inputs" % len(got))
    # E4b: crafted real-processBlock hit of the upper clamp. For pos >= 0 near t, delta = t - pos is exact (Sterbenz), so
    # delta >= L contradicts the in-block test; the clamp needs delta to round UP. Construction: tempo 218 (L > T = 1/192),
    # track 0 step 0 with nudge lock 10 = 1 -> t = T; before block K the head-0 end is set (PHM slot 4) to v = -x (the start < 0
    # path, end = start + L), x = L_K - T - u/2 (u = ulp(T)). Then end = fl(L - x) = fl(T + u/2) = T + u > t (T has an odd
    # mantissa) and delta = fl(T + x) = fl(L - u/2) = L when L_K has an odd mantissa -> raw = 64. Blocks K are chosen from the
    # model only (no emulator state): the first K >= 20 with an odd-mantissa L_K and x exactly representable.
    import copy
    from fractions import Fraction
    tempo = 218.0
    pat = {(0, 0): (0, 15, 1)}
    T = 1.0 / 192.0
    u = math.ulp(T)
    found = None
    mm = seq_steps.SeqStepsModel(tempo=tempo, steps=16, pattern=pat)
    for k in range(400):
        if k == 8: mm.start()
        if k >= 20:
            m2 = copy.deepcopy(mm)
            m3 = copy.deepcopy(mm); rngK, _, _ = m3.block()     # L of block k (independent of the start position)
            LK = rngK[2]
            xf = Fraction(LK) - Fraction(T) - Fraction(u) / 2
            x = float(xf)
            if Fraction(x) == xf and x > 0:
                m2.set_end(-x)
                _, cands, ev = m2.block()
                if ev and ev[0][5] >= 64:
                    found = (k, -x, LK, ev[0]); break
        mm.block()
    P("  E4b search: %s" % (found,))
    crafted = None
    if found:
        KK, p, LK, evm = found
        rig2 = StepRig(tempo=tempo, steps=16, pattern=pat)
        model = seq_steps.SeqStepsModel(tempo=tempo, steps=16, pattern=pat)
        evr = []
        for k in range(KK + 3):
            if k == 8: rig2.start(); model.start()
            if k == KK: rig2.set_end(p); model.set_end(p)
            nd, nr = len(rig2.disp), len(rig2.raw)
            rig2.block(); rngm, c, ev = model.block()
            for d in rig2.disp[nd:]: evr.append((k,) + d[1:])
            if k == KK: crafted = {"block": k, "model": ev, "rig": [x for x in evr if x[0] == k], "range": rngm,
                                   "rig_raw": [r for (_, r) in rig2.raw[nr:]], "L": LK}
        P("  E4b crafted block: %s" % crafted)
        check(crafted is not None and crafted["rig"] and crafted["rig"][0][4] == 63 and crafted["model"][0][5] >= 64 and
              crafted["rig_raw"] == [64] and
              [x[1:] for x in crafted["rig"]] == [(t, s, ty, o) for (t, s, ty, o, d, r) in crafted["model"]],
              "E4b: real processBlock, block %d after PHM setEnd(0, %.3g): step 0 (nudge 1 -> t = 1/192) dispatched at offset 63 "
              "with raw trunc(n*delta/L) = %s (real r3 @0x191e6c = %s) -> the upper clamp branch (movge @0x191e84) is hit by the "
              "real code" %
              (KK, p, crafted["model"][0][5] if crafted and crafted["model"] else None, crafted and crafted.get("rig_raw")))
    else:
        check(False, "E4b: no crafted clamp case found")
    R["E4"] = {"snippet": got, "crafted": crafted, "edge": edge}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=os.path.join(HERE, "out", "H003"))
    ap.add_argument("--only", default=""); ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    im = sp16img.Image()
    R = {"target_sha256": sp16img.SHA}
    only = a.only.split(",") if a.only else ["s1", "e1", "e2", "e3", "e4"]
    if "s1" in only: s1(im, R)
    if "e1" in only: e1(R)
    edge = e2(R, a.jobs) if "e2" in only else {}
    if "e3" in only: e3(R, a.jobs)
    if "e4" in only: e4(R, edge, a.jobs)
    R["fails"] = FAILS
    for c in R.get("E2", {}).get("cases", []) + R.get("E3", {}).get("cases", []): c.pop("seconds", None)
    rep = json.dumps(R, indent=1, sort_keys=True, default=str)
    open(os.path.join(a.out, "report.json"), "w").write(rep)
    open(os.path.join(a.out, "log.txt"), "w").write("\n".join(LOG) + "\n")
    P("elapsed %.0f s" % (time.time() - t0))
    P("report sha256 %s" % hashlib.sha256(rep.encode()).hexdigest())
    P("RESULT: %d failed checks" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
