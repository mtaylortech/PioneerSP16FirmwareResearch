#!/usr/bin/env python3
"""H002 — the 1.60 block loop: who advances the play position while playing, the position law (bit-exact model), the loop wrap,
the order of operations inside Sequencer::processBlock, and accumulated-vs-counter position.

Target: target/EP085_Main_R_fw160 (1.60, SHA-256 3d1392a6...5464), read-only. Our own code; firmware bytes are read at run time
and never written to the outputs (outputs hold addresses, offsets, values and instruction text only).

Sections
  S1  static: PlayHeadManager (PHM) / FlexibleClockGenerator (FCG) / SimpleClockGenerator (SCG) / ClockManager (CM) classes and
      the slots used; the pre ProcessorChain insertion order in HTAS slot 55 (CM -> PHM -> Sequencer); instruction assertions at
      every cited site.
  E1  REAL objects built by their real ctors (FCG 0x1a4998 -> SCG 0x1a5818, PHM 0x1a8308, Nudger 0x1a6e84, CM 0x1a6590 +
      0x1a6800); per block the real CM::processBlock (thunk 0x1a5e20) then PHM::processBlock (thunk 0x1a75f0), as the pre chain
      calls them. Compared field by field (head 0 start/end/L, all 18 heads, SCG ppq, 16th indices, MIDI clock ticks) with
      harness/models/seq_clock.py over 700 blocks at 7 tempo schedules (incl. non-integer, a tempo change and the 220 clamp),
      plus a transport run (start/stop/restart/pause) and the alternative "L = n*bpm/(60 fs)" test.
  E2  loop wrap: pattern lengths 4.0 / 3.0 / 3.25 / 16.0 QN via PHM slot 2 (as the Sequencer does @0x191314); straddling blocks.
  E3  alternative: accumulated ppq vs ppq derived from a block counter (k*n*bps) over 12,000 blocks per tempo.
  E4  the real pre ProcessorChain (ctor 0x1b8a00, push_back 0x1b8c54, processBlock 0x1b8aec) over [CM+8, PHM+0x10, the REAL
      Sequencer (ctor 0x19484c, prepareToPlay 0x191130, transport slot 3 start)] for 900 blocks (8 stopped + 892 playing), real
      Swing (amount 0), an 8-step programmed pattern (types 15/11/8/0, one retrigger lock), one realtime hit on the audio thread
      and one from another thread; stand-in receivers. Checks: head-0 range == model every block, the per-block call order
      (ORDER_RE), every pattern / retrigger dispatch (block, track, step, type, offset) == prediction, the realtime paths.
Run: .venv/bin/python -B harness/H002_block_loop.py --out harness/out/H002
"""
import argparse, hashlib, json, math, os, re, struct, sys
from fractions import Fraction
HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
import darwin_ctr_fix                                          # noqa: E402
darwin_ctr_fix.install()
import emu                                                     # noqa: E402
from emu import d2u, u2d                                       # noqa: E402
import sp16img, rtti, standins                                 # noqa: E402
from standins import make_emu, fake_obj, pyfn, rd_d, wr_d, dargs   # noqa: E402
import seq_clock                                               # noqa: E402

LOG, FAILS = [], []
PB_SEQ, PREP = 0x191218, 0x191130
FCG_CTOR, PHM_CTOR, CM_CTOR, NUDGER_CTOR, CM_SETUP = 0x1a4998, 0x1a8308, 0x1a6590, 0x1a6e84, 0x1a6800
CM_PB_THUNK, PHM_PB_THUNK = 0x1a5e20, 0x1a75f0
TSIG_44 = 0x00040004


def P(s=""):
    print(s); LOG.append(s)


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
def s1(im, rt, R):
    P("== S1 static: classes, slots, chain order")
    name = lambda vp: [(rt.name(g[1]), g[2]) for g in rt.groups if g[3] == vp]
    cls = {"PHM": name(0x861314), "PHM.IAudioProcessor": name(0x861368), "FCG": name(0x8608e4), "SCG": name(0x860be4),
           "CM": name(0x860ebc), "CM.IAudioProcessor": name(0x860f0c), "MidiManager.+0x90": name(0x8472ec)}
    P("  %s" % cls)
    check(cls["PHM"] == [("PlayHeadManager", 0)] and cls["PHM.IAudioProcessor"] == [("PlayHeadManager", -16)] and
          cls["FCG"] == [("FlexibleClockGenerator", 0)] and cls["SCG"] == [("SimpleClockGenerator", 0)] and
          cls["CM"] == [("ClockManager", 0)] and cls["CM.IAudioProcessor"] == [("ClockManager", -8)] and
          cls["MidiManager.+0x90"] == [("MidiManager", -144)],
          "vptrs: PHM 0x861314 (+0x10 IAudioProcessor 0x861368), FCG 0x8608e4, SCG 0x860be4, CM 0x860ebc (+8 0x860f0c), "
          "MidiManager+0x90 0x8472ec")
    phm, fcg, scg, cm = rt.slots(0x861314), rt.slots(0x8608e4), rt.slots(0x860be4), rt.slots(0x860ebc)
    sl = {"PHM": {k: hex(phm[k]) for k in (2, 3, 4, 5, 6, 7, 10, 14, 17)},
          "PHM.ap_s5": hex(rt.slots(0x861368)[5]), "CM.ap_s5": hex(rt.slots(0x860f0c)[5]),
          "FCG": {k: hex(fcg[k]) for k in (3, 5, 6, 9, 11, 12, 18, 19)}, "SCG": {k: hex(scg[k]) for k in (5, 9, 11, 12, 18, 19)},
          "CM": {11: hex(cm[11])}}
    R["slots"] = sl
    check(phm[17] == 0x1a75f8 and rt.slots(0x861368)[5] == 0x1a75f0 and phm[2] == 0x1a8768 and phm[3] == 0x1a85f0 and
          phm[4] == 0x1a85fc and phm[6] == 0x1a8630 and phm[7] == 0x1a8670 and phm[10] == 0x1a8680 and phm[14] == 0x1a885c,
          "PHM slots: 17 = processBlock 0x1a75f8 (IAudioProcessor thunk 0x1a75f0 = slot 5 of vt 0x861368), 2 setLength 0x1a8768, "
          "3 setState 0x1a85f0, 4 setEnd 0x1a85fc, 6 getRange 0x1a8630, 7 getL 0x1a8670, 10 0x1a8680, 14 addListener 0x1a885c")
    check(fcg[5] == 0x1a4390 and fcg[9] == 0x1a45e8 and fcg[11] == 0x1a456c and fcg[12] == 0x1a5250 and fcg[18] == 0x1a443c and
          fcg[19] == 0x1a444c and scg[9] == 0x1a54b0 and scg[11] == 0x1a543c and scg[18] == 0x1a54a8 and scg[19] == 0x1a5be4 and
          rt.slots(0x860f0c)[5] == 0x1a5e20 and cm[11] == 0x1a6b28,
          "FCG slots 5 run 0x1a4390 / 9 setBpm 0x1a45e8 / 11 reset 0x1a456c / 12 0x1a5250 / 18 getInfo 0x1a443c / 19 updatePlayHead "
          "0x1a444c; SCG 9 setBpm 0x1a54b0 / 11 reset 0x1a543c / 18 0x1a54a8 / 19 updatePlayHead 0x1a5be4; CM processBlock thunk "
          "0x1a5e20 -> 0x1a5e28; CM 11 getTempo 0x1a6b28")
    P("  names from assert strings: %r / %r / %r" % (im.cstr(0x860870, 90), im.cstr(0x860b88, 60), im.cstr(0x861210, 40)))
    check("FlexibleClockGenerator::updatePlayHead" in im.cstr(0x860870, 90) and "SimpleClockGenerator::setBpm" in
          im.cstr(0x860b88, 60) and "Nudger::apply" in im.cstr(0x861210, 40),
          "assert strings name FCG::updatePlayHead (0x1a454c), SCG::setBpm (0x1a54e8), Nudger::apply (0x1a7174)")
    assert_ins(im, {
        # pre chain (sys+0x3ac) push_back order: ... CM+8, PHM+0x10, ..., Sequencer ; post chain sys+0x3b0 TriggerEraser
        0x1bd8e8: "ldr r1, [r7, #0x578]", 0x1bd8f8: "addne r1, r1, #8", 0x1bd8fc: "bl #0x1b8c54",
        0x1bd900: "ldr r1, [r7, #0x588]", 0x1bd910: "addne r1, r1, #0x10", 0x1bd914: "bl #0x1b8c54",
        0x1bd958: "ldr r1, [r7, #0x598]", 0x1bd95c: "bl #0x1b8c54", 0x1bd950: "ldr r0, [r7, #0x3ac]", 0x1bd908: "ldr r0, [r7, #0x3ac]",
        0x1bd8f0: "ldr r0, [r7, #0x3ac]", 0x1bd970: "ldr r0, [r7, #0x3b0]", 0x1bd978: "ldr r1, [r7, #0x580]",
        # construction: FCG -> sys+0x584 (tempo 120.0), CM(…, FCG) -> sys+0x578, PHM(FCG, MidiManager+0x90) -> sys+0x588
        0x1bce30: "movt r3, #0x405e", 0x1bce3c: "bl #0x1a4998", 0x1bce50: "str r4, [r7, #0x584]",
        0x1bcecc: "ldr sb, [r7, #0x584]", 0x1bcee0: "mov r3, sb", 0x1bcf20: "bl #0x1a6590", 0x1bcf6c: "bl #0x1a6800",
        0x1bcff0: "ldr r6, [r7, #0x584]", 0x1bcff8: "addne r4, r4, #0x90", 0x1bd000: "mov r1, r6", 0x1bd004: "mov r2, r4",
        0x1bd00c: "bl #0x1a8308", 0x1bcdb0: "bl #0x1a6e84", 0x1bcdc4: "str r4, [r7, #0x600]",
        # PHM ctor: +0x90 = FCG, +0x94 = MIDI sender, lengths 4.0, FCG vt+0x14 (slot 5: run flag +0x3a = 1)
        0x1a8390: "str sb, [r4, #0x90]", 0x1a8380: "str r8, [r4, #0x94]", 0x1a8480: "movt r3, #0x4010",
        0x1a8434: "ldr r3, [r3, #0x14]", 0x1a8438: "blx r3", 0x1a4394: "strb r3, [r0, #0x3a]",
        # PHM processBlock: info = FCG vt+0x48; old ppq; FCG vt+0x4c(n = buffer+4); d = new - old; head 0
        0x1a7610: "ldr r3, [r3, #0x48]", 0x1a7634: "vldr d8, [r5, #0x30]", 0x1a7648: "ldr r1, [r6, #4]",
        0x1a7650: "ldr r3, [r3, #0x4c]", 0x1a765c: "vsub.f64 d10, d10, d8", 0x1a76cc: "vstr d8, [r4, #0xa8]",
        0x1a76d4: "vstr d9, [r4, #0x1c8]", 0x1a76e0: "bl #0x1a7498", 0x1a7878: "ldr r3, [r3, #0x2c]",
        0x1a74bc: "vaddlt.f64 d17, d16, d17", 0x1a75d4: "bl #0x100f0", 0x1a75dc: "str r0, [r5, #0x138]",
        0x1a75c8: "add r3, r5, #0x258", 0x1a750c: "str r2, [r4, #0x344]", 0x1a7518: "str r3, [r4, #0x348]",
        0x1a778c: "vmov.f64 d17, #2.400000e+01", 0x1a780c: "ldr r3, [r3, #8]",
        # FCG updatePlayHead: own vt+0x30 (slot 12), advance inner by n only if +0x3b && +0x28
        0x1a446c: "ldr r3, [r3, #0x30]", 0x1a4474: "ldrb r3, [r4, #0x3b]", 0x1a4480: "ldrb r3, [r4, #0x28]",
        0x1a4524: "ldr r3, [r3, #0x4c]", 0x1a4498: "blx r3", 0x1a5454: "push {r3, lr}", 0x1a5458: "mov r1, #0",
        # SCG updatePlayHead: spb = (1/bpm * 60) * fs; ppq = n * (1/spb) + ppq
        0x1a5c40: "vmul.f64 d16, d18, d16", 0x1a5c44: "vmul.f64 d16, d16, d12", 0x1a5c58: "vdivne.f64 d18, d18, d16",
        0x1a5d4c: "vmul.f64 d8, d19, d18", 0x1a5d64: "vadd.f64 d8, d8, d20", 0x1a5d6c: "vstr d8, [r4, #0x60]",
        0x1a5d04: "vstr d8, [r4, #0xd0]", 0x1a5bc8: "strd r2, r3, [r4, #0x20]", 0x1a5b7c: "vstr d16, [r4, #0x28]",
        0x1a5b8c: "vdivne.f64 d16, d17, d16", 0x1a5b90: "vstr d16, [r4, #0x30]",
        # CM processBlock (internal): +0xd0 = *tempo; Nudger::apply; FCG vt+0x24 (setBpm)
        0x1a5ed0: "strd r6, r7, [r4, #0xd0]", 0x1a5edc: "bl #0x1a7140", 0x1a5ef8: "ldr r1, [r1, #0x24]",
    }, "S1 cited sites")
    check(dbl(im, 0x1a5df0) == 60.0 and dbl(im, 0x1a5de8) == 1.7976931348623157e+308 and dbl(im, 0x1a75e8) == 64.0 and
          dbl(im, 0x1a7888) == 0.0, "pool constants: 60.0 @0x1a5df0, DBL_MAX @0x1a5de8 (loop length when not looping), "
          "64.0 @0x1a75e8 (step-listener offset scale), 0.0 @0x1a7888")
    o = im.off(0xb70e40); fs0 = struct.unpack("<d", im.data[o:o + 8])[0]
    lit = sp16img.const_sites(im, [0xb70e40])[0xb70e40]
    check(fs0 == 44100.0 and sorted(s for _, s in lit) == [0x1a5140, 0x1a5bd8],
          "clock fs = .data double 0xb70e40 (initial 44100.0); only literal references are in SCG 0x1a5a04/0x1a5064 "
          "(read-only uses; a writer through another base is not excluded)")
    R["S1"] = {"classes": cls, "fs_global": fs0}


# ============================================================================================================== E1 clock rig
class ClockRig:
    """Real CM + FCG(+SCG) + PHM objects, built by the real 1.60 ctors."""
    def __init__(self, e=None, tempo=120.0, with_midi=True):
        self.e = e = e or make_emu()
        self.ticks = []
        self.midi = fake_obj(e, "MIDISYS", {2: lambda e_: self.ticks.append((e_.r(1), e_.r(2)))}, size=0x40) if with_midi else 0
        self.fcg = e.malloc(0xd8 + 0x40); e.wr(self.fcg, b"\0" * (0xd8 + 0x40))
        lo, hi = dargs(120.0)
        e.call(FCG_CTOR, self.fcg, 0, lo, hi, stack_args=(TSIG_44,))
        self.scg = e.u32(self.fcg + 0x24)
        self.phm = e.malloc(0x370 + 0x40); e.wr(self.phm, b"\0" * (0x370 + 0x40))
        e.call(PHM_CTOR, self.phm, self.fcg, self.midi)
        self.nud = e.malloc(0x40); e.wr(self.nud, b"\0" * 0x40)
        e.call(NUDGER_CTOR, self.nud, 0, *dargs(5.0), stack_args=(*dargs(60.0), *dargs(220.0)))
        self.tempo_cell = e.malloc(8); self.tempo_pp = e.malloc(4); e.w32(self.tempo_pp, self.tempo_cell)
        self.set_tempo(tempo)
        self.cm = e.malloc(0x178 + 0x40); e.wr(self.cm, b"\0" * (0x178 + 0x40))
        e.call(CM_CTOR, self.cm, 0, 0, self.fcg, stack_args=(self.tempo_pp, 0, *dargs(5.0), *dargs(60.0), *dargs(220.0)))
        e.call(CM_SETUP, self.cm, self.nud, 0)
        # juce::AudioSampleBuffer stand-in: numChannels +0, size +4 (PHM reads [buf+4]); channel data zero
        self.buf = e.malloc(0x100); e.wr(self.buf, b"\0" * 0x100)
        ch = e.malloc(8 * 4096); e.wr(ch, b"\0" * 8 * 4096)
        e.w32(self.buf, 2); e.w32(self.buf + 0xc, self.buf + 0x14); e.w32(self.buf + 0x14, ch); e.w32(self.buf + 0x18, ch + 4 * 4096)
        self.midibuf = e.malloc(0x40); e.wr(self.midibuf, b"\0" * 0x40)

    def set_tempo(self, t): wr_d(self.e, self.tempo_cell, t)
    def set_n(self, n): self.e.w32(self.buf + 4, n)

    def block(self, n=64):
        e = self.e
        self.set_n(n)
        e.call(CM_PB_THUNK, self.cm + 8, self.buf, self.midibuf)
        e.call(PHM_PB_THUNK, self.phm + 0x10, self.buf, self.midibuf)

    def phm_set_state(self, i, s): self.e.vcall(self.phm, 3, i, s)
    def phm_set_len(self, i, v): self.e.vcall(self.phm, 2, i, *dargs(v))

    def snap(self):
        e, p = self.e, self.phm
        return {"start": [rd_d(e, p + 0xa8 + 8 * i) for i in range(18)], "end": [rd_d(e, p + 0x138 + 8 * i) for i in range(18)],
                "L": [rd_d(e, p + 0x1c8 + 8 * i) for i in range(18)], "ppq": rd_d(e, self.scg + 0x60),
                "info_ppq": rd_d(e, self.scg + 0xd0), "fcg_ppq": rd_d(e, self.fcg + 0x80),
                "i344": struct.unpack("<i", e.rd(p + 0x344, 4))[0], "i348": struct.unpack("<i", e.rd(p + 0x348, 4))[0],
                "t360": e.u32(p + 0x360), "ticks": len(self.ticks), "tempo_d0": rd_d(e, self.cm + 0xd0),
                "bpm": rd_d(e, self.scg + 0x28)}


def model_snap(ch):
    p = ch.phm
    return {"start": list(p.start), "end": list(p.end), "L": list(p.L), "ppq": ch.clock.inner.ppq, "info_ppq": ch.clock.inner.ppq,
            "fcg_ppq": ch.clock.ppq, "i344": p.idx_start, "i348": p.idx_end, "t360": p.tick_count, "ticks": p.ticks,
            "tempo_d0": ch.cm.tempo_copy, "bpm": ch.clock.inner.bpm}


def same(a, b):
    """bit-exact comparison of two snapshots (doubles by their IEEE bit patterns)."""
    bad = []
    for k in a:
        x, y = a[k], b[k]
        if isinstance(x, list):
            if any(d2u(u) != d2u(v) for u, v in zip(x, y)): bad.append(k)
        elif isinstance(x, float):
            if d2u(x) != d2u(y): bad.append(k)
        elif x != y: bad.append(k)
    return bad


def run_scenario(tempo_sched, nblocks, n=64, start_at=8, length=4.0, stop_at=None, restart_at=None, pause=None, tag=""):
    """Drive the real rig and the model through the same block/transport schedule; return per-block records + mismatches."""
    rig = ClockRig(tempo=tempo_sched(0))
    ch = seq_clock.Chain(tempo=tempo_sched(0))
    if length != 4.0:
        rig.phm_set_len(0, length); ch.phm.set_length(0, length)
    recs, bad = [], []
    for k in range(nblocks):
        t = tempo_sched(k)
        rig.set_tempo(t); ch.cm.tempo = t
        if k == start_at or (restart_at is not None and k == restart_at):
            rig.phm_set_state(0, 1); ch.phm.set_state(0, 1)
        if stop_at is not None and k == stop_at:
            rig.phm_set_state(0, 0); ch.phm.set_state(0, 0)
            rig.e.vcall(rig.phm, 4, 0, *dargs(0.0)); ch.phm.set_end(0, 0.0)     # as Sequencer stop 0x198558 does (vt+0x10)
        if pause and k == pause[0]:
            rig.phm_set_state(0, 2); ch.phm.set_state(0, 2)
        if pause and k == pause[1]:
            rig.phm_set_state(0, 1); ch.phm.set_state(0, 1)
        rig.block(n); ch.block(n)
        a, b = rig.snap(), model_snap(ch)
        m = same(a, b)
        if m: bad.append((k, m))
        recs.append((k, a["start"][0], a["end"][0], a["L"][0], a["ppq"], a["i344"], a["i348"], a["ticks"]))
    return recs, bad, rig, ch


def e1(R):
    P("== E1 real ClockManager -> PlayHeadManager per block vs harness/models/seq_clock.py (bit-exact)")
    rig = ClockRig()
    e = rig.e
    s = rig.snap()
    check(e.rd(rig.fcg + 0x3a, 1)[0] == 1,
          "after PHM ctor: FCG +0x3a (run flag) = 1 (PHM ctor called FCG slot 5)")
    check(e.rd(rig.scg + 0x72, 1)[0] == 1 and rd_d(e, rig.scg + 0x20) == 44100.0 and rd_d(e, rig.scg + 0x28) == 120.0 and
          all(v == 4.0 for v in [rd_d(e, rig.phm + 0x258 + 8 * i) for i in range(18)]) and e.u32(rig.cm + 0xb8) == 4 and
          e.u32(rig.cm + 0xb0) == rig.nud and e.u32(rig.phm + 0x90) == rig.fcg and e.u32(rig.phm + 0x94) == rig.midi,
          "ctors: SCG playing (+0x72 = 1), fs 44100.0, bpm 120.0; PHM 18 lengths = 4.0; CM sync mode +0xb8 = 4 (internal), "
          "+0xb0 = Nudger; PHM +0x90 = FCG, +0x94 = MIDI sender")
    scen = {
        "120": (lambda k: 120.0), "93.7": (lambda k: 93.7), "174": (lambda k: 174.0), "60.5": (lambda k: 60.5),
        "133.33": (lambda k: 133.33), "120->97.3@300": (lambda k: 120.0 if k < 300 else 97.3),
        "250 (clamped to 220)": (lambda k: 250.0),
    }
    out = {}
    tot_bad = 0; tot = 0
    for nm, f in scen.items():
        recs, bad, rig, ch = run_scenario(f, 700, tag=nm)
        tot += len(recs); tot_bad += len(bad)
        L = [r[3] for r in recs if r[0] > 9]
        out[nm] = {"blocks": len(recs), "mismatch_blocks": len(bad), "first_bad": bad[:3], "L_first": recs[9][3],
                   "L_distinct": len(set(d2u(x) for x in L)), "L_min": min(L), "L_max": max(L),
                   "L_formula_64bpm_60fs": 64 * min(220.0, f(699)) / (60 * 44100.0), "ppq_end": recs[-1][4],
                   "ticks": recs[-1][7], "bpm_used": rig.snap()["bpm"], "tempo_copy_d0": rig.snap()["tempo_d0"]}
        P("  %-22s %d blocks, %d mismatching; L(first) %r, %d distinct L values, ticks %d, SCG bpm %r"
          % (nm, len(recs), len(bad), recs[9][3], out[nm]["L_distinct"], recs[-1][7], out[nm]["bpm_used"]))
    # alternative: L while playing is exactly a function of (tempo, fs, n)?  L_formula = n*bpm/(60*fs) (Sequencer's own state != 1
    # law, F003) and L_bps = n * (1/spb) with the clock's own spb; count blocks where the emulated head-0 L equals each
    alt = {}
    for nm, f in (("120", lambda k: 120.0), ("93.7", lambda k: 93.7), ("174", lambda k: 174.0), ("60.5", lambda k: 60.5)):
        recs, bad, rig, ch = run_scenario(f, 700)
        b = min(220.0, max(60.0, f(0)))
        Lf = 64 * b / (60 * 44100.0); bps = 1.0 / ((1.0 / b * 60.0) * 44100.0); Lb = 64.0 * bps
        play = [r for r in recs if r[0] > 8]
        alt[nm] = {"blocks": len(play), "L_eq_formula": sum(d2u(r[3]) == d2u(Lf) for r in play),
                   "L_eq_n_bps": sum(d2u(r[3]) == d2u(Lb) for r in play),
                   "L_eq_ppq_diff": sum(1 for i in range(1, len(play)) if d2u(play[i][3]) == d2u(play[i][4] - play[i - 1][4]))}
        P("  alternative L law at %s BPM over %d playing blocks: L == n*bpm/(60 fs) in %d, L == n*bps in %d, L == ppq_k - ppq_k-1 "
          "in %d of %d" % (nm, len(play), alt[nm]["L_eq_formula"], alt[nm]["L_eq_n_bps"], alt[nm]["L_eq_ppq_diff"], len(play) - 1))
    check(all(v["L_eq_ppq_diff"] == v["blocks"] - 1 for v in alt.values()) and
          any(v["L_eq_formula"] < v["blocks"] or v["L_eq_n_bps"] < v["blocks"] for v in alt.values()),
          "E1 alternative: head-0 L is NOT always n*bpm/(60*fs) nor n*bps (it is the difference of successive accumulated clock "
          "ppq values, equal in every playing block)")
    out["alt_L"] = alt
    check(tot_bad == 0, "E1: %d blocks x (18 heads start/end/L, SCG ppq, FCG copy, 16th indices, tick count/latch, CM +0xd0, "
                        "SCG bpm): model == emulation bit-exactly (%d mismatching blocks)" % (tot, tot_bad))
    check(out["250 (clamped to 220)"]["bpm_used"] == 220.0 and out["250 (clamped to 220)"]["tempo_copy_d0"] == 250.0,
          "Nudger clamp: tempo 250 -> clock bpm 220.0 while CM +0xd0 (the Sequencer's tempo copy) stays 250.0")
    # stop / restart / pause
    recs, bad, rig, ch = run_scenario(lambda k: 93.7, 400, start_at=8, stop_at=150, restart_at=200, pause=(300, 330))
    check(not bad, "E1 transport: start@8, stop@150 (state 0 + slot 4 end=0), restart@200, pause 300..330 (state 2): "
                   "%d mismatching blocks of 400" % len(bad))
    r = {k: recs[k] for k in (8, 9, 150, 151, 200, 201, 300, 301, 330, 331)}
    P("  transport samples (k, start, end, L, ppq): %s" % {k: tuple(round(x, 9) if isinstance(x, float) else x for x in v[1:5])
                                                           for k, v in r.items()})
    check(recs[8][1] == 0.0 and recs[8][3] == recs[8][4] and recs[200][1] == 0.0 and recs[200][3] == recs[200][4] and
          recs[300][3] == 0.0 and recs[300][1] == recs[299][2] and recs[151][3] == 0.0 and recs[151][2] == 0.0,
          "start/restart block: head0 start = 0.0 and L = SCG ppq (clock reset to 0 then advanced by n); stopped: L = 0, "
          "end = 0; paused: L = 0, start = previous end")
    out["transport"] = {"mismatch_blocks": len(bad), "samples": {str(k): v for k, v in r.items()}}
    R["E1"] = out
    return out


# ============================================================================================================== E2 loop wrap
def e2(R):
    P("== E2 loop wrap at the pattern length (PHM slot 2 setLength(0, len), as Sequencer @0x191314)")
    out = {}; tot_bad = 0; straddle_total = 0
    for length in (1.0, 3.0, 3.25, 4.0):
        for tempo in (120.0, 93.7, 174.0):
            recs, bad, rig, ch = run_scenario(lambda k, t=tempo: t, 3000, length=length)
            tot_bad += len(bad)
            wraps = [r for r in recs if r[0] > 8 and r[2] < r[1]]
            straddle_total += len(wraps)
            ex = []
            for r in wraps[:2]:
                k, s, en, L = r[0], r[1], r[2], r[3]
                ex.append({"block": k, "start": s, "end": en, "L": L, "start+L": s + L, "fmod(start+L,len)": math.fmod(s + L, length),
                           "end==fmod": d2u(en) == d2u(math.fmod(s + L, length))})
            out["%g@%g" % (length, tempo)] = {"wrap_blocks": len(wraps), "mismatch_blocks": len(bad), "examples": ex}
            P("  len %-5g tempo %-6g: %d wraps in 3000 blocks, %d mismatching; first wrap %s"
              % (length, tempo, len(wraps), len(bad), {k: v for k, v in ex[0].items()} if ex else None))
    check(tot_bad == 0 and straddle_total > 0,
          "E2: 4 lengths x 3 tempos x 3000 blocks, %d straddling (wrapping) blocks, model == emulation bit-exactly "
          "(%d mismatching blocks); end = fmod(start + L, len), next start = end" % (straddle_total, tot_bad))
    R["E2"] = out


# ============================================================================================================== E3 drift
def e3(R, nblocks=12000):
    P("== E3 alternative: accumulated ppq (code) vs ppq from a block counter, %d blocks" % nblocks)
    out = {}
    exact_match_counter = 0
    for tempo in (120.0, 93.7, 174.0, 60.5):
        recs, bad, rig, ch = run_scenario(lambda k, t=tempo: t, nblocks + 8, start_at=8, length=1e9)
        recs = recs[8:]                                          # block 8 = start: clock reset to 0, then advanced by n
        # code: SCG ppq after block k (k >= 0; block 0 = reset -> n*bps)
        bps = 1.0 / ((1.0 / tempo * 60.0) * 44100.0)
        c_bad = 0; maxd = 0.0; maxd_exact = Fraction(0)
        for k, s, en, L, ppq, *_ in recs:
            cnt = float(64 * (k - 7)) * bps                      # alternative 1: counter * bps (one rounding)
            if d2u(cnt) != d2u(ppq): c_bad += 1
            exact = Fraction(64 * (k - 7)) * Fraction(tempo) / (Fraction(60) * Fraction(44100))   # exact rational of the double tempo
            dd = abs(Fraction(ppq) - exact)
            if dd > maxd_exact: maxd_exact = dd
            maxd = max(maxd, abs(ppq - cnt))
        last = recs[-1]
        exact_last = Fraction(64 * nblocks) * Fraction(tempo) / (Fraction(60) * Fraction(44100))
        Ls = [r[3] for r in recs]
        out[str(tempo)] = {"model_mismatch_blocks": len(bad), "blocks_where_counter_form_differs": c_bad,
                           "max_abs_diff_vs_counter_form_qn": maxd, "max_abs_diff_vs_exact_qn": float(maxd_exact),
                           "final_ppq": last[4], "final_exact": float(exact_last),
                           "final_drift_qn": float(Fraction(last[4]) - exact_last),
                           "final_drift_samples": float((Fraction(last[4]) - exact_last) * Fraction(60) * Fraction(44100) / Fraction(tempo)),
                           "L_distinct_values": len(set(d2u(x) for x in Ls)),
                           "head_end_equals_ppq_all_blocks": all(d2u(r[2]) == d2u(r[4]) for r in recs)}
        if c_bad == 0: exact_match_counter += 1
        P("  tempo %-6g: model mismatches %d; counter form k*n*bps differs in %d/%d blocks (max |diff| %.3e QN); drift vs exact "
          "after %d blocks %.3e QN = %.3e samples; %d distinct L values; head end == SCG ppq every block: %s"
          % (tempo, len(bad), c_bad, len(recs), maxd, nblocks, out[str(tempo)]["final_drift_qn"],
             out[str(tempo)]["final_drift_samples"], out[str(tempo)]["L_distinct_values"],
             out[str(tempo)]["head_end_equals_ppq_all_blocks"]))
    check(all(v["model_mismatch_blocks"] == 0 for v in out.values()), "E3: model (accumulated) == emulation for %d blocks x 4 tempos"
          % nblocks)
    check(exact_match_counter < 4, "E3: the counter-derived alternative ppq = (64 m)*bps (m blocks since start) is NOT bit-identical to the code for "
                                   "%d of 4 tempos (the code accumulates)" % (4 - exact_match_counter))
    R["E3"] = out


# ============================================================================================================== E4 processBlock
SEQ_CTOR, SEQ_SIZE, SWING_CTOR, STEP_CTOR = 0x19484c, 0x1890, 0x1a8d70, 0x350600
# per-block trace points: function entries and branch/loop markers inside processBlock 0x191218
TRACE = {
    0x191218: "SEQ.processBlock", 0x1a8768: "PHM.s2 setLength", 0x1a8630: "PHM.s6 getRange", 0x1a8670: "PHM.s7 getL",
    0x1a8680: "PHM.s10 16th", 0x1a6b28: "CM.s11 tempo", 0x1917f0: "branch state==1", 0x1913a4: "branch state!=1",
    0x19386c: "collect 0x19386c", 0x19401c: "stepTime 0x19401c", 0x1936dc: "inBlock 0x1936dc", 0x1937a0: "delta 0x1937a0",
    0x19412c: "processStep 0x19412c", 0x199ae0: "dispatch 0x199ae0", 0x193690: "metro 0x193690",
    0x1913e8: "retrigger loop start 0x1913e8", 0x1915b8: "after retrigger loop 0x1915b8", 0x1a8968: "Swing.s4", 0x1a5e28: "CM.processBlock", 0x1a75f8: "PHM.processBlock",
    0x1916cc: "tail 0x1916cc", 0x504b58: "ThreadBox_bind 0x504b58", 0x504eec: "task drain 0x504eec",
    0x190f58: "pending count 0x190f58", 0x1901b8: "setRealTimeSequenceData 0x1901b8", 0x19197c: "pending loop 0x19197c", 0x1c3d38: "0x1c3d38 (+0x1cc list)", 0x1937c8: "0x1937c8 (+0xe2c flags)",
}


class SeqRig:
    """Real Sequencer (real ctor) wired to the real ClockManager / PlayHeadManager / Swing of a ClockRig; stand-in receivers."""
    def __init__(self, tempo=120.0, pat_steps=16, pattern=(), n=64, use_chain=False):
        self.cr = cr = ClockRig(tempo=tempo)
        self.e = e = cr.e
        self.calls = []
        self.trace = []
        self.blk = -1
        self.n = n
        rec = lambda tag: (lambda e_: self.calls.append((self.blk, tag, e_.r(1), e_.r(2), e_.r(3))))
        self.metro = fake_obj(e, "METRO", {2: rec("METRO.s2")}, size=0x100)
        self.arg2 = fake_obj(e, "SYS58C", {})
        self.swing_amt = e.malloc(4); e.w32(self.swing_amt, 0); self.swing_pp = e.malloc(4); e.w32(self.swing_pp, self.swing_amt)
        self.swing = e.malloc(0x20); e.wr(self.swing, b"\0" * 0x20); e.call(SWING_CTOR, self.swing, self.swing_pp)
        self.arg8 = e.malloc(0x100); e.wr(self.arg8, b"\0" * 0x100)
        self.cfg = e.malloc(0x60); e.wr(self.cfg, b"\0" * 0x60)
        for k, v in enumerate([4, 0xc, 16, 16, 16, 1, 999, 4, 16, 64, 2]):      # HTAS config as in H001 (likely)
            e.w32(self.cfg + 4 * k, v)
        # pattern: SwitchableObject chain [[+0x1b8]][arg8+0x68] -> so; [so+8] -> index 0; so+0x50 = 0; [so+0xc] = PatternData
        self.pd = e.malloc(0x100); e.wr(self.pd, b"\0" * 0x100); e.wr(self.pd + 0x28, bytes([pat_steps]))
        tracks = e.malloc(4 * 16); e.w32(self.pd + 0x2c, tracks)
        self.steps = {}
        for t in range(16):
            arr = e.malloc(0x98 * 64)
            for s_ in range(64):
                e.call(STEP_CTOR, arr + 0x98 * s_, 15)
            e.w32(tracks + 4 * t, arr); self.steps[t] = arr
        for (t, st, typ) in pattern:                      # program: header +0 track, +4 step, +8 trigger type
            a = self.steps[t] + 0x98 * st
            e.wr(a, struct.pack("<iii", t, st, typ))
        so = e.malloc(0x100); e.wr(so, b"\0" * 0x100)
        idx = e.malloc(4); e.w32(idx, 0); e.w32(so + 8, idx); e.w32(so + 0x50, 0); e.w32(so + 0xc, self.pd)
        vec = e.malloc(0x10); e.w32(vec, so)
        self.sodata = e.malloc(0x10); e.w32(self.sodata, vec)
        self.this = e.malloc(SEQ_SIZE + 0x100); e.wr(self.this, b"\xa5" * (SEQ_SIZE + 0x100))
        e.call(SEQ_CTOR, self.this, self.cfg, self.arg2, cr.phm, stack_args=(cr.cm, self.swing, self.metro + 0x80, self.arg8))
        e.w32(self.this + 0x1b8, self.sodata)
        # per-track SwitchableObjects read by stepTime 0x19401c (+0x178+4t -> obj+0x2c = track default nudge, 0 here) and by
        # realtime FULL steps (+0xb8+4t, as in the effects harness tools/fx/verify/H049_* e2); data zero-filled
        self.trk = {}
        for t in range(16):
            for base in (0xb8, 0xf8, 0x138, 0x178):
                so_t = e.malloc(0x100); e.wr(so_t, b"\0" * 0x100); cell = e.malloc(4); e.w32(cell, 0); e.w32(so_t + 8, cell)
                d = e.malloc(0x200); e.wr(d, b"\0" * 0x200); e.w32(so_t + 0xc, d)
                e.w32(self.this + base + 4 * t, so_t); self.trk[(base, t)] = d
        # +0x1cc object (new 0x4c, ctor 0x1c3bd4): 16 per-track pointers at +0xc+4t, filled later by the real system; stand-ins
        # whose vt+0x48 returns -1 (no group) -- role of the object `guess` (track groups); 0x1c3d38 walks them every block
        g = e.u32(self.this + 0x1cc)
        for t in range(16):
            o = fake_obj(e, "GRP%d" % t, {18: lambda e_: e_.setr(0, 0xffffffff), 12: lambda e_: e_.setr(0, 0)}, size=0x40, nslots=24)
            e.w32(g + 0xc + 4 * t, o)
        # receiver table words 1..160 and ITrack* +0x1d4+4t: recording stand-ins (every slot records)
        T = e.u32(self.this + 0x1d0)
        self.rcv = {}
        first = fake_obj(e, "RCV", {s_: (lambda s2: (lambda e_: self.calls.append(
            (self.blk, self._tag(e_.r(0)) + ".vt+0x%x" % (4 * s2), e_.r(1), e_.r(2), e_.r(3)))))(s_) for s_ in range(40)}, size=0x40)
        vt = e.u32(first)
        for k in range(1, 0x284 // 4):
            o = first if k == 1 else e.malloc(0x40)
            if k > 1: e.wr(o, b"\0" * 0x40); e.w32(o, vt)
            self.rcv[o] = 4 * k; e.w32(T + 4 * k, o)
        for t in range(16):
            o = e.malloc(0x40); e.wr(o, b"\0" * 0x40); e.w32(o, vt); self.rcv[o] = 0x10000 + t
            e.w32(self.this + 0x1d4 + 4 * t, o)
        e.call(PREP, self.this, 0, *dargs(44100.0), stack_args=(n,))
        self.chain = None
        if use_chain:                            # the real pre ProcessorChain: ctor 0x1b8a00, push_back 0x1b8c54 (r2 = -1) as HTAS does
            self.chain = e.malloc(0xa8 + 0x40); e.wr(self.chain, b"\0" * (0xa8 + 0x40))
            e.call(0x1b8a00, self.chain, 0)
            for member in (cr.cm + 8, cr.phm + 0x10, self.this):
                e.call(0x1b8c54, self.chain, member, 0xffffffff)
        for a, nm in TRACE.items():
            e.add_watch(a, (lambda nm_: (lambda e_: self.trace.append((self.blk, nm_, e_.r(0), e_.r(1), e_.r(2), e_.r(3),
                struct.unpack("<iii", e_.rd(e_.r(2), 12)) if nm_.startswith("dispatch") else None))))(nm))

    def _tag(self, o):
        k = self.rcv.get(o, 0)
        return ("ITrack[%d]" % (k - 0x10000)) if k >= 0x10000 else ("T+0x%x" % k)

    def start(self):
        self.e.vcall(self.this + 0x8c, 3, 0)               # ISequencerTransport slot 3 (thunk -> 0x19818c): state 0 -> 1

    def block(self):
        self.blk += 1
        cr = self.cr
        cr.set_n(self.n)
        if self.chain:
            cr.e.call(0x1b8aec, self.chain, cr.buf, cr.midibuf)      # ProcessorChain_processBlock: members' vt+0x14 in order
            return
        cr.e.call(CM_PB_THUNK, cr.cm + 8, cr.buf, cr.midibuf)
        cr.e.call(PHM_PB_THUNK, cr.phm + 0x10, cr.buf, cr.midibuf)
        cr.e.call(PB_SEQ, self.this, cr.buf, cr.midibuf)


_HIT = r"( > delta 0x1937a0 > processStep 0x19412c( > stepTime 0x19401c)? > dispatch 0x199ae0)?"
def trunc_step(t):
    return int(t * 4.0)


ORDER_RE = re.compile(
    r"^CM\.processBlock > PHM\.processBlock > SEQ\.processBlock > PHM\.s2 setLength > PHM\.s6 getRange > CM\.s11 tempo > PHM\.s10 16th > branch state==1 > PHM\.s7 getL"
    r" > inBlock 0x1936dc( > 0x1937c8 \(\+0xe2c flags\))? > pending count 0x190f58"
    r"( > pending loop 0x19197c( > stepTime 0x19401c > Swing\.s4 > delta 0x1937a0 > processStep 0x19412c > dispatch 0x199ae0)+)?"
    r" > collect 0x19386c"
    r"( > stepTime 0x19401c > Swing\.s4 > inBlock 0x1936dc" + _HIT + r")*"
    r" > retrigger loop start 0x1913e8( > Swing\.s4 > inBlock 0x1936dc" + _HIT + r")*"
    r" > after retrigger loop 0x1915b8 > 0x1c3d38 \(\+0x1cc list\)( > 0x1937c8 \(\+0xe2c flags\))? > tail 0x1916cc"
    r" > ThreadBox_bind 0x504b58 > task drain 0x504eec"
    r"( > setRealTimeSequenceData 0x1901b8( > delta 0x1937a0)*( > processStep 0x19412c > dispatch 0x199ae0)?)?$")


RT_AT, RT_TASK_AT = 500, 600


def e4(im, rt, R, nblocks=900, pre=8):
    P("== E4 full Sequencer::processBlock 0x191218 on the real ClockManager/PlayHeadManager/Swing: %d stopped + %d playing blocks"
      % (pre, nblocks - pre))
    steps = 8                                            # pattern length 8 steps = 2.0 QN -> wraps at 120 BPM after ~689 blocks
    pattern = [(0, 0, 15), (1, 1, 15), (2, 2, 11), (3, 3, 15), (4, 0, 8), (5, 1, 15), (0, 4, 15), (6, 7, 15), (7, 5, 0)]
    rig = SeqRig(tempo=120.0, pat_steps=steps, pattern=pattern, use_chain=True)
    e = rig.e
    sd5 = rig.steps[5] + 0x98 * 1
    e.call(0x351814, sd5, 11, 3, 0)          # track 5 step 1: retrigger lock 11 = 3 (rate lock 12 empty -> interval 1.0 QN here)
    model = seq_clock.SeqChain(tempo=120.0, steps=steps)
    err = None; ranges = []; mism = 0
    for k in range(nblocks):
        if k == pre:
            rig.start(); model.phm.set_state(0, 1)
        try:
            if k == RT_TASK_AT:                  # same hit (track 7) posted from ANOTHER thread (pthread_self -> 0x8888): Task path
                rig.blk = -k
                emu.STUBS["pthread_self"] = (lambda e_: e_.setr(0, 0x8888), "harness: other thread")
                sd = e.malloc(0x98); e.call(STEP_CTOR, sd, 15); e.wr(sd, struct.pack("<ii", 7, 0))
                e.call(0x1901b8, rig.this, sd, 0)
                emu.STUBS["pthread_self"] = (lambda e_: e_.setr(0, standins.THREAD), "fixed thread id 0x7777")
                rig.blk = k - 1
            if k == RT_AT:                       # realtime FULL hit (track 6) injected on the bound audio thread before block k
                rig.blk = -k                      # trace entries of the injection itself are tagged -k
                sd = e.malloc(0x98); e.call(STEP_CTOR, sd, 15); e.wr(sd, struct.pack("<ii", 6, 0))
                e.call(0x1901b8, rig.this, sd, 0)
                rig.blk = k - 1
            rig.block()
        except emu.EmuAbort as x:
            err = "block %d: %s" % (k, x); break
        s, en, L = model.block()
        p = rig.cr.phm
        got = (rd_d(e, p + 0xa8), rd_d(e, p + 0x138), rd_d(e, p + 0x1c8))
        if any(d2u(a) != d2u(b) for a, b in zip(got, (s, en, L))) or d2u(rd_d(e, rig.this + 0x258)) != d2u(L if k >= pre else
                                                                                                          rd_d(e, rig.this + 0x258)):
            mism += 1
        ranges.append((k, s, en, L))
    P("  driven by the real ProcessorChain_processBlock 0x1b8aec over [CM+8, PHM+0x10, Sequencer] (push_back 0x1b8c54)")
    P("  ran %d blocks%s; PHM head 0 (after the Sequencer's setLength) vs model: %d mismatching blocks" %
      (rig.blk + 1, (" ABORT " + err) if err else "", mism))
    check(err is None and mism == 0, "E4: %d blocks ran to return; head-0 range/L the Sequencer read == seq_clock.SeqChain "
                                     "bit-exactly in every block; Sequencer +0x258 == head-0 L while playing" % (rig.blk + 1))
    # ---- per-block order
    byblk = {}
    for b, nm, *rs in rig.trace:
        byblk.setdefault(b, []).append(nm)
    sigs = {}
    bad_order = []
    for b in range(pre, rig.blk + 1):
        sig = " > ".join(byblk.get(b, []))
        sigs[sig] = sigs.get(sig, 0) + 1
        if not ORDER_RE.match(sig): bad_order.append(b)
    P("  %d distinct per-block call sequences in state 1; %d blocks do not match the order regex" % (len(sigs), len(bad_order)))
    for b in bad_order[:3]:
        P("    non-matching block %d: %s" % (b, " > ".join(byblk.get(b, []))))
    for sg, c in sorted(sigs.items(), key=lambda x: -x[1])[:6]:
        P("    %4d x %s" % (c, sg.replace("SEQ.processBlock > PHM.s2 setLength > PHM.s6 getRange > CM.s11 tempo > PHM.s10 16th > "
                                        "branch state==1 > PHM.s7 getL > ", "[prologue] > ")))
    check(not bad_order and rig.blk + 1 - pre >= 200,
          "E4 order, every one of %d playing blocks: PHM.s2 setLength -> PHM.s6 range -> CM tempo -> PHM.s10 -> state-1 branch -> "
          "PHM.s7 L -> [metronome inBlock] -> pending-realtime count -> collect 0x19386c -> per step (stepTime -> Swing -> inBlock "
          "0x1936dc [-> delta 0x1937a0 -> processStep 0x19412c -> dispatch 0x199ae0]) -> retrigger loop 0x1913e8..0x1915b8 -> "
          "0x1c3d38 -> tail 0x1916cc -> ThreadBox bind 0x504b58 -> task drain 0x504eec" % (rig.blk + 1 - pre))
    # ---- dispatches vs prediction (window 0x1936dc, delta 0x1937a0, offset clamp) from the model's ranges
    disp = []
    phase = None
    for b, nm, r0, r1, r2, r3, hdr in rig.trace:
        if nm.startswith("SEQ.processBlock"): phase = "pre"
        elif nm.startswith("task drain"): phase = "task"
        elif nm.startswith("pending loop"): phase = "pending"
        elif nm.startswith("collect"): phase = "pattern"
        elif nm.startswith("retrigger loop start"): phase = "retrigger"
        elif nm.startswith("after retrigger loop"): phase = "post"
        if nm.startswith("dispatch"):
            disp.append((b, hdr[0], hdr[1], hdr[2], r1, phase))
    length = steps * 0.25
    pred = []
    for k, s, en, L in ranges:
        if k < pre: continue
        for (tr, st, ty) in sorted(pattern, key=lambda x: (-x[1], x[0])):
            hit, _ = seq_clock.in_block(s, L, st * 0.25, length)
            if hit:
                pred.append((k, tr, st, ty, seq_clock.sample_offset(64, seq_clock.delta(s, st * 0.25, length), L), "pattern"))
    # retrigger repeats: record {interval, next, count} as processStep left it (read back), then per block: skip the creation
    # block; if in_block(pos, L, next) -> dispatch at sample_offset(delta(pos, next)), count -= 1, next = fmod(next + interval, len)
    rt_pred = []
    k5 = set(d[0] for d in disp if d[1] == 5 and d[2] == 1 and d[5] == "pattern")
    interval, cnt, nxt = 1.0, 0, None
    for k, s_, en, L in ranges:
        if k in k5:                               # processStep (re)arms the record: count = lock11 - 1, next = fmod(t + interval, len);
            cnt, nxt = 2, math.fmod(0.25 + interval, length)   # the track is marked (+0x17c4+4t) -> no repeat in this block
            continue
        if cnt > 0:
            hit, _ = seq_clock.in_block(s_, L, nxt, length)
            if hit:
                rt_pred.append((k, 5, trunc_step(nxt), 15, seq_clock.sample_offset(64, seq_clock.delta(s_, nxt, length), L),
                                "retrigger"))
                cnt -= 1; nxt = math.fmod(nxt + interval, length)
    pat = [d for d in disp if d[5] == "pattern"]
    rt_ = [d for d in disp if d[5] == "retrigger"]
    pend = [d for d in disp if d[5] == "pending"]
    P("  pending-list (realtime) dispatches: %s" % pend)
    task = [d for d in disp if d[5] == "task"]
    P("  task-drain dispatches: %s; inside the cross-thread call: %s" % (task, " > ".join(nm for b, nm, *r in rig.trace if b == -RT_TASK_AT)))
    drain600 = [nm for b, nm, *r in rig.trace if b == RT_TASK_AT]
    k_dr = drain600.index("task drain 0x504eec") if "task drain 0x504eec" in drain600 else -1
    check(not task and [nm for b, nm, *r in rig.trace if b == -RT_TASK_AT] == ["setRealTimeSequenceData 0x1901b8"] and k_dr > 0 and
          drain600[k_dr + 1:k_dr + 2] == ["setRealTimeSequenceData 0x1901b8"] and (RT_TASK_AT + 1, 7) in [d[:2] for d in pend],
          "E4: a hit posted from another thread (pthread_self 0x8888) before block %d only creates a Task; the task drain 0x504eec at "
          "the END of block %d (after the retrigger loop) runs setRealTimeSequenceData on the audio thread, which here queues it; "
          "it is dispatched in block %d from the pending loop (offset 0) before that block's pattern steps"
          % (RT_TASK_AT, RT_TASK_AT, RT_TASK_AT + 1))
    check(len(pend) == 2 and pend[0][:2] == (RT_AT, 6) and all(d[4] == 0 for d in pend) and all(d[5] in ("pending", "pattern", "retrigger",
                                                                                            "task") for d in disp),
          "E4: the realtime FULL hit called on the audio thread between blocks (before block %d) is queued and dispatched in block %d from the "
          "pending loop 0x19197c (offset %s), before collect 0x19386c; no dispatch outside pending/pattern/retrigger phases"
          % (RT_AT, RT_AT, pend[0][4] if pend else None))
    P("  pattern dispatches: %d (first 8: %s)" % (len(pat), pat[:8]))
    P("  retrigger-loop dispatches: %d (first 6: %s)" % (len(rt_), rt_[:6]))
    check(sorted(pat) == sorted(pred) and len(pat) >= 8,
          "E4: %d pattern-step dispatches == prediction from the model range + in_block/delta/sample_offset (%d predicted), "
          "incl. the loop wrap" % (len(pat), len(pred)))
    wrapblk = [k for k, s, en, L in ranges if k >= pre and en < s]
    P("  wrap blocks (end < start): %s; dispatches in them: %s" % (wrapblk, [d for d in pat if d[0] in wrapblk]))
    # order within blocks with a retrigger repeat: pattern dispatches precede retrigger-loop dispatches
    both = sorted(set(d[0] for d in rt_) & set(d[0] for d in pat))
    seq_ok = all([x[5] for x in disp if x[0] == b] == sorted([x[5] for x in disp if x[0] == b], key=lambda v: v != "pattern")
                 for b in both)
    inj = [nm for b, nm, *rs in rig.trace if b == -RT_AT]
    P("  inside setRealTimeSequenceData (between blocks %d and %d): %s" % (RT_AT - 1, RT_AT, " > ".join(inj)))
    R["E4"] = {"abort": err, "rt_injection_trace": inj, "blocks": rig.blk + 1, "pre_stopped": pre, "range_mismatch_blocks": mism,
               "order_signatures": sigs, "bad_order_blocks": bad_order[:20], "pattern_dispatches": pat,
               "predicted": pred, "retrigger_dispatches": rt_, "wrap_blocks": wrapblk, "blocks_with_both": both,
               "metro_calls": [c for c in rig.calls if c[1].startswith("METRO")][:10],
               "imports": e.import_report(), "bss_rbw": len(e.bss_rbw)}
    P("  retrigger prediction: %s" % rt_pred)
    check(len(rt_) > 0 and rt_ == rt_pred[:len(rt_)] and len(rt_) == len(rt_pred),
          "E4: the retrigger loop dispatched %d repeats of the track-5 FULL step (lock 11 = 3: record count 2, interval 1.0 QN) "
          "== prediction (block, offset) %s" % (len(rt_), [(d[0], d[4]) for d in rt_pred]))
    check(seq_ok, "E4: in blocks with both (%d), pattern-step dispatches come before retrigger-loop dispatches" % len(both))
    return rig


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=os.path.join(HERE, "out", "H002"))
    ap.add_argument("--only", default="")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    im = sp16img.Image(); rt = rtti.Rtti(im)
    R = {"target_sha256": sp16img.SHA}
    s1(im, rt, R)
    if not a.only or "e1" in a.only: e1(R)
    if not a.only or "e2" in a.only: e2(R)
    if not a.only or "e3" in a.only: e3(R)
    if not a.only or "e4" in a.only: e4(im, rt, R)
    R["fails"] = FAILS
    rep = json.dumps(R, indent=1, sort_keys=True, default=str)
    open(os.path.join(a.out, "report.json"), "w").write(rep)
    open(os.path.join(a.out, "log.txt"), "w").write("\n".join(LOG) + "\n")
    P("report sha256 %s" % hashlib.sha256(rep.encode()).hexdigest())
    P("RESULT: %d failed checks" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
