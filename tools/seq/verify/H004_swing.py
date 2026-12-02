#!/usr/bin/env python3
"""H004 — swing / groove in the 1.60 sequencer (kb/cycles/004.md): where the swing amount lives, its range/default/UI mapping, its
readers and writers, a bit-exact check inside the real Sequencer::processBlock, and the scope of the swing law.

Target: target/EP085_Main_R_fw160 (1.60, SHA-256 3d1392a6...5464), read-only. Our own code; firmware bytes are read at run time and
never written to the outputs (outputs hold addresses, offsets, values, counts and instruction text only).

Sections
  S1  static: Swing object (vtable 0x861564, RTTI 5Swing : 6ISwing, ctor 0x1a8d70, size 0xc), its construction in HTAS slot 55
      (Swing(new 0xc, ProjectManager+0x3d8) -> sys+0x5c8), the ProjectManager ctor 0x342734 (PM+0x198 = prj::ProjectData, PM+0x3d8 =
      &ProjectData+0x48 via 0x359d10), the ProjectData 'swingRate' property (+0x48; default 0x34ee20 = 0; descriptor vt 0x8a38d0:
      load / save / reset / copy / debug), Swing slots 2/3/4 (get / setSwing clamp 0..100 / getSwingPpq), IAudioSystem slot 7
      (getSwing), the UI users (BpmQuantizePopupWidgetController slot 18, 0x1ec4a0 / 0x1ec474), the Sequencer's two Swing readers
      (stepTime 0x19406c, retrigger loop 0x191448), and the whole-image reference census (Swing vtable/methods, sys+0x5c8 loads,
      'swing' strings).
  E1  SC1/SC2: the real owner path. ProjectData-sized object + real 'swingRate' descriptor slots (reset 0x336868, copy 0x335920),
      real accessor 0x359d10 into a ProjectManager-layout cell (PM+0x3d8), real Swing ctor, real setSwing (through the real
      IAudioSystem slot-7 thunk 0x1b9134 and the real UI setter 0x1ec4a0): stored value, clamp, log lines, getSwing; Swing_s4 output
      vs models/seq_steps.swing_offset on a time grid for every amount reached through the owner.
  E2  SC4: the real chain CM -> PHM -> Sequencer (H003 StepRig) with its Swing re-built on the owner path; amounts set only through
      IAudioSystem slot 7 -> setSwing; amounts {0 (min, default), 100 (max), 50, 23, 77, requested 150 / -20 (clamped)}, tempos
      120 / 93.7 / 174 / 133.33 / 60.5, lengths 16 / 13 / 64, one nudged case; one case changes swing mid-play 5 times. Every
      dispatch (block, track, step, type, offset), every candidate stepTime and every block range vs models/seq_steps.py.
  E3  SC5: retrigger repeats. A FULL step with lock 11 = count and a SequencerData+0x28 interval: the retrigger loop's Swing call
      (0x191468) and the swung repeat time ([sp+0x258] at 0x19149c) vs record time + swing_offset(record time, amount), and the
      repeat dispatch offsets, at amounts 0 / 50 / 100 and two intervals.
Emulation boundary (stand-ins, all outside the swing value path): JUCE debug output 0x647ca0 (records the text, returns), the
ostream imports it would reach; everything else listed above is real 1.60 code. The full ProjectData ctor 0x339448 is NOT emulated
(it needs JUCE Identifier statics and loops in 0x34ff50); its +0x48 default is read statically (0x34ee20) and reproduced by the
real reset slot 0x336868.
Run: .venv/bin/python -B harness/H004_swing.py --out harness/out/H004   [--jobs 8] [--only s1,e1,e2,e3]
"""
import argparse, hashlib, json, math, os, random, re, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
import darwin_ctr_fix                                          # noqa: E402
darwin_ctr_fix.install()
import emu                                                     # noqa: E402
from emu import d2u, u2d                                       # noqa: E402
from unicorn import arm_const as A                             # noqa: E402
import sp16img                                                 # noqa: E402
from standins import make_emu, rd_d, dargs                     # noqa: E402
import seq_clock, seq_steps                                    # noqa: E402
import H003_step_time as h3                                    # noqa: E402  (StepRig / ClockRig / make_pattern / qn_blocks)

LOG, FAILS = [], []
SWING_VT, SWING_CTOR, SW_GET, SW_SET, SW_PPQ = 0x861564, 0x1a8d70, 0x1a8958, 0x1a8a50, 0x1a8968
PM_CTOR, PD_CTOR, ACC_SWING, ACC_TEMPO, ACC_45 = 0x342734, 0x339448, 0x359d10, 0x359cf8, 0x359d04
DESC_VT = 0x8a38d0                     # 'swingRate' property descriptor vtable (prj::ProjectData ctor lambda #9)
IAS_VT, IAS_SLOT7, HTAS_GETSWING = 0x863f74, 0x1b9134, 0x1b913c
UI_SET, UI_GET, BPMQ_VT, BPMQ_S18 = 0x1ec4a0, 0x1ec474, 0x86a124, 0x1eb998
DBG_OUT, ASSERT_LOG = 0x647ca0, 0x4f782c
RETRIG_SWING_RET, RETRIG_INBLOCK, RETRIG_PROCSTEP = 0x19146c, 0x19149c, 0x19156c
SET_AS_INDEX, DISPATCH = 0x351814, 0x199ae0
EMPTY = seq_steps.EMPTY_LOCK

for _nm in ("_ZSt16__ostream_insertIcSt11char_traitsIcEERSt13basic_ostreamIT_T0_ES6_PKS3_i", "_ZNSo3putEc", "_ZNSo5flushEv",
            "_ZSt4endlIcSt11char_traitsIcEERSt13basic_ostreamIT_T0_ES6_"):
    emu.STUBS[_nm] = (lambda e: None, "H004: log output only (behind the 0x647ca0 hook; not reached)")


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


def word_refs(im, val):
    """Aligned 32-bit words equal to val anywhere in the loaded image (VA)."""
    w = struct.pack("<I", val); out = []
    for va, sz, off in im.segs:
        i = im.data.find(w, off, off + sz)
        while i >= 0:
            if (i - off) % 4 == 0: out.append(va + i - off)
            i = im.data.find(w, i + 1, off + sz)
    return out


def sweep(im, lo, hi):
    """Word-by-word ARM decode of [lo, hi) (does not stop at literal pools): [(va, mnemonic, op_str)]."""
    code = im.data[im.off(lo):im.off(hi)]; out = []
    for o in range(0, len(code), 4):
        for (a, s, mn, op) in im.md.disasm_lite(code[o:o + 4], lo + o):
            out.append((a, mn, op))
    return out


def ret_now(e):
    e.uc.reg_write(A.UC_ARM_REG_PC, e.uc.reg_read(A.UC_ARM_REG_LR))


def hook_log(e, sink):
    """JUCE debug output 0x647ca0(const String&): record the text, return (stand-in; output only)."""
    def f(em):
        t = em.u32(em.r(0)); b = em.rd(t, 200); sink.append(b[:b.find(b"\0")].decode("latin1")); ret_now(em)
    e.add_watch(DBG_OUT, f)

    def g(em):                                   # assertion logger 0x4f782c(fmt "%s - %s", where, what): record, return
        sink.append("ASSERT %s | %s | %s | lr 0x%x" % (_cs(em, em.r(0)), _cs(em, em.r(1)), _cs(em, em.r(2)), em.uc.reg_read(A.UC_ARM_REG_LR)))
        ret_now(em)
    e.add_watch(ASSERT_LOG, g)


def _cs(e, a):
    try:
        b = e.rd(a, 240); return b[:b.find(b"\0")].decode("latin1")
    except Exception:
        return "0x%x" % a


# ============================================================================================================== S1 static
def s1(im, R):
    P("== S1 static: Swing object, its owner (ProjectManager -> prj::ProjectData +0x48 'swingRate'), setters, readers, census")
    names = {ti: im.cstr(im.u32(ti + 4), 60) for ti in (im.u32(SWING_VT - 4), im.u32(im.u32(SWING_VT - 4) + 8))}
    check(list(names.values()) == ["5Swing", "6ISwing"] and
          [im.u32(SWING_VT + 4 * k) for k in range(5)] == [0x1a8ca4, 0x1a8cfc, SW_GET, SW_SET, SW_PPQ],
          "Swing vtable 0x861564: RTTI %s (single inheritance from ISwing); slots 0/1 dtors 0x1a8ca4/0x1a8cfc, 2 = 0x1a8958 "
          "(getSwing), 3 = 0x1a8a50 (setSwing), 4 = 0x1a8968 (getSwingPpq)" % list(names.values()))
    assert_ins(im, {
        # Swing ctor: +8 = 0x5e715e28 (object-validity magic), +4 = arg (amount cell), +0 = vptr
        0x1a8d70: "movw r2, #0x5e28", 0x1a8d74: "movt r2, #0x5e71", 0x1a8d78: "str r2, [r0, #8]", 0x1a8d80: "str r1, [r0, #4]",
        0x1a8d84: "str r2, [r0]",
        # HTAS slot 55: new 0x3f8 -> ProjectManager ctor -> sys+0x58c ; new 0xc -> Swing(PM+0x3d8) -> sys+0x5c8 -> Sequencer ctor arg
        0x1bc8f8: "mov r0, #0x3f8", 0x1bc90c: "bl #0x342734", 0x1bc920: "str r8, [r7, #0x58c]",
        0x1bd098: "mov r0, #0xc", 0x1bd09c: "ldr r4, [r7, #0x58c]", 0x1bd0a4: "add r1, r4, #0x3d8", 0x1bd0ac: "bl #0x1a8d70",
        0x1bd0c0: "str r5, [r7, #0x5c8]", 0x1bd0ec: "ldr r5, [r7, #0x5c8]",
        # ProjectManager ctor: sb = PM+0x198 = prj::ProjectData (ctor 0x339448); +0x3d0/+0x3d4/+0x3d8 = &PD+0x50/+0x45/+0x48
        0x342800: "add sb, r4, #0x198", 0x3428f0: "mov r0, sb", 0x3428f8: "bl #0x339448",
        0x3429cc: "bl #0x359cf8", 0x3429d0: "add r0, r4, #0x3d4", 0x3429d8: "bl #0x359d04", 0x3429dc: "add r0, r4, #0x3d8",
        0x3429e0: "mov r1, sb",
        0x359cf8: "add r1, r1, #0x50", 0x359d04: "add r1, r1, #0x45", 0x359d10: "add r1, r1, #0x48", 0x359d14: "str r1, [r0]",
        # Swing slots: get = ***(this+4); setSwing clamp [0, 100] with logs; s4 reads ***(this+4) (F013)
        0x1a8958: "ldr r3, [r0, #4]", 0x1a895c: "ldr r3, [r3]", 0x1a8960: "ldr r0, [r3]",
        0x1a8a54: "subs r4, r1, #0", 0x1a8a60: "blt #0x1a8b34", 0x1a8a64: "cmp r4, #0x64", 0x1a8a68: "bgt #0x1a8a7c",
        0x1a8a6c: "ldr r3, [r5]", 0x1a8a70: "str r4, [r3]", 0x1a8af8: "mov r4, #0x64", 0x1a8bb0: "mov r4, #0", 0x1a8be8: "b #0x1a8a6c",
        0x1a8998: "ldr r3, [r4, #4]", 0x1a89a0: "ldr r3, [r3]", 0x1a89a4: "ldr r3, [r3]",
        # 'swingRate' property: default 0; descriptor slots load / save / reset / copy / debug all on PD+0x48
        0x34ee20: "mov r0, #0", 0x338f38: "str r0, [r5, #0x48]", 0x338778: "ldr r1, [r5, #0x48]", 0x3368a0: "bl #0x34ee20",
        0x336888: "str r3, [r4, #0x48]", 0x3368b8: "str r3, [r4, #0x48]", 0x335928: "ldr r2, [r1, #0x48]",
        0x335930: "str r2, [r3, #0x48]", 0x33614c: "ldr r1, [r3, #0x48]",
        # IAudioSystem (HTAS+0x200) slot 7 = thunk -> HTAS slot 68 = return sys+0x5c8
        0x1b9134: "sub r0, r0, #0x200", 0x1b9138: "b #0x1b913c", 0x1b913c: "ldr r0, [r0, #0x5c8]",
        # UI: BpmQuantizePopupWidgetController slot 18: v = clamp(getSwing() + r2, 0, 100) -> setSwing(v) ; 0x1ec4a0 clamp -> setSwing
        0x1eb9ac: "mov r5, r2", 0x1eba64: "ldr r3, [r3, #0x1c]", 0x1eba70: "ldr r3, [r3, #8]", 0x1eba7c: "add r5, r5, r0",
        0x1eba84: "cmp r5, #0x64", 0x1eba88: "bicle r5, r5, r5, asr #31", 0x1eba90: "movgt r5, #0x64", 0x1eba9c: "mov r1, r5",
        0x1ebaa4: "ldr r3, [r3, #0xc]", 0x1ebac8: "ldr r3, [r3, #8]", 0x1ebae0: "b #0x3bae40",
        0x1ec4a8: "cmp r1, #0x64", 0x1ec4b8: "bicle r4, r1, r1, asr #31", 0x1ec4bc: "movgt r4, #0x64", 0x1ec4c4: "ldr r3, [r3, #0x1c]",
        0x1ec4d4: "ldr r3, [r3, #0xc]",
        # Sequencer readers of +0x1c8: stepTime (flagged, null-checked) and the retrigger loop (unconditional)
        0x19406c: "ldr r0, [r5, #0x1c8]", 0x194080: "ldr r1, [r1, #0x10]", 0x194084: "blx r1",
        0x191430: "ldr r3, [r7, #4]!", 0x19143c: "ldr r3, [r5, #8]", 0x191448: "ldr r0, [r4, #0x1c8]",
        0x19144c: "ldrd r2, r3, [r5]", 0x191464: "ldr r1, [r1, #0x10]", 0x191468: "blx r1", 0x191488: "vadd.f64 d16, d16, d17",
        0x191498: "vstr d16, [sp, #0x258]", 0x19149c: "bl #0x1936dc", 0x19156c: "bl #0x19412c",
        0x191594: "vadd.f64 d18, d17, d16", 0x19159c: "bl #0x100f0", 0x1915a0: "strd r0, r1, [r5]",
    }, "S1 Swing ctor / construction / owner / slots / swingRate descriptor / IAudioSystem / UI / Sequencer readers")
    s_ptr = [(a, im.cstr(im.u32(a), 40)) for a in (0x1a8c94, 0x1a8c98, 0x1a8c9c, 0x1a8ca0)]
    check(s_ptr[0][1] == "setSwing" and s_ptr[1][1] == " : upperLimit=" and s_ptr[3][1] == " : lowerLimit=",
          "setSwing log strings (pool 0x1a8c94..): %s" % [s for _, s in s_ptr])
    check(im.cstr(im.u32(0x338f74), 20) == "swingRate" and im.u32(0x338f70) == im.u32(0x33880c) == 0xf61dc4 and
          im.cstr(im.u32(0x336198), 20) == "swingRate = " and
          [im.u32(DESC_VT + 4 * k) for k in range(7)] == [0x335110, 0x335300, 0x338e8c, 0x33874c, 0x336868, 0x335920, 0x336128] and
          im.cstr(im.u32(im.u32(DESC_VT - 4) + 4), 80) == "ZN3prj11ProjectDataC1ERKNS_6ConfigEE8Function_9",
          "ProjectData property descriptor vt 0x8a38d0 (RTTI 'prj::ProjectData::ProjectData(const prj::Config&)::Function_9'): slots "
          "2 load 0x338e8c / 3 save 0x33874c / 4 reset 0x336868 / 5 copy 0x335920 / 6 debug 0x336128 (\"swingRate = \"); "
          "property name 'swingRate' (pool 0x338f74 -> 0x8a5578), one static Identifier 0xf61dc4 used by load and save")
    # PD ctor stores the guarded default into param_1[0x12] = +0x48 (find the store in the ctor body)
    st48 = [(i.address, "%s %s" % (i.mnemonic, i.op_str)) for i in im.disasm(PD_CTOR, 0x33a700)
            if re.match(r"str r\d+, \[r\d+, #0x48\]$", "%s %s" % (i.mnemonic, i.op_str))]
    blee20 = [i.address for i in im.disasm(PD_CTOR, 0x33a700) if i.mnemonic == "bl" and i.op_str == "#0x34ee20"]
    check(len(blee20) == 1 and len(st48) >= 1, "ProjectData ctor 0x339448: default getter 0x34ee20 called once (@%s, under a guard); "
          "+0x48 stores in the ctor body: %s" % ([hex(a) for a in blee20], [(hex(a), t) for a, t in st48]))
    ias = [im.u32(IAS_VT + 4 * k) for k in range(12)]
    check(ias[7] == IAS_SLOT7 and im.u32(0x863da0 + 0x110) == HTAS_GETSWING and im.u32(IAS_VT - 8) == 0xfffffe00,
          "IAudioSystem vtable 0x863f74 (offset-to-top -0x200 in HexaTrackAudioSystem) slot 7 = 0x1b9134 -> HTAS slot 68 0x1b913c")
    check(im.u32(BPMQ_VT + 4 * 18) == BPMQ_S18 and im.cstr(im.u32(im.u32(BPMQ_VT - 4) + 4), 60) == "32BpmQuantizePopupWidgetController",
          "BpmQuantizePopupWidgetController vt 0x86a124 slot 18 = 0x1eb998 (encoder delta r2 -> swing)")
    # census
    refs = {hex(v): [hex(a) for a in word_refs(im, v)] for v in (SWING_VT, SW_GET, SW_SET, SW_PPQ, HTAS_GETSWING, IAS_SLOT7, UI_SET, UI_GET)}
    calls = {hex(t): sorted(hex(s) for s, tt, k in im.direct_calls() if tt == t) for t in (SWING_CTOR, SW_GET, SW_SET, SW_PPQ,
                                                                                       HTAS_GETSWING, UI_SET, UI_GET, PM_CTOR)}
    P("  word refs: %s" % refs); P("  direct branches: %s" % calls)
    check(refs[hex(SW_GET)] == ["0x86156c"] and refs[hex(SW_SET)] == ["0x861570"] and refs[hex(SW_PPQ)] == ["0x861574"] and
          refs[hex(HTAS_GETSWING)] == ["0x863eb0"] and refs[hex(IAS_SLOT7)] == ["0x863f90"] and
          calls[hex(SWING_CTOR)] == ["0x1bd0ac"] and calls[hex(SW_SET)] == [] and calls[hex(SW_PPQ)] == [] and
          calls[hex(PM_CTOR)] == ["0x1bc90c"] and calls[hex(HTAS_GETSWING)] == ["0x1b9138"],
          "census: Swing slots 2/3/4 referenced only by its vtable; Swing ctor called only at 0x1bd0ac; ProjectManager ctor only at "
          "0x1bc90c; getSwing reachable only through HTAS slot 68 / IAudioSystem slot 7")
    ld5c8 = [hex(a) for a, mn, op in sweep(im, *im.sec[".text"])
             if mn == "ldr" and re.search(r", \[(r\d+|sb|sl|fp|ip), #0x5c8\]$", op)]
    seq1c8 = [(hex(a), "%s %s" % (mn, op)) for a, mn, op in sweep(im, 0x18f000, 0x19a000) if re.search(r"#0x1c8\]", op)]
    check(ld5c8 == ["0x1b913c", "0x1bd0b0", "0x1bd0ec", "0x1c22f0", "0x1c28d8", "0x1c31f4"] and
          seq1c8 == [("0x191448", "ldr r0, [r4, #0x1c8]"), ("0x19406c", "ldr r0, [r5, #0x1c8]"), ("0x1949d8", "str r1, [r4, #0x1c8]"),
                     ("0x195470", "str r1, [r4, #0x1c8]"), ("0x19852c", "ldr r3, [r3, #0x1c8]")],
          "word loads [reg, #0x5c8] in all .text: %s (HTAS getSwing 0x1b913c, slot-55 replace 0x1bd0b0 / pass to Sequencer 0x1bd0ec, "
          "3 delete-if-set sites in HTAS dtors/ctor cleanup); Sequencer code 0x18f000..0x19a000 #0x1c8]: %s = retrigger-loop read, "
          "stepTime read, the two ctor bodies' stores, and a vt+0x1c8 call through another object's vtable (not a field)"
          % (ld5c8, seq1c8))
    strs = []
    for m in re.finditer(rb"[\x20-\x7e]*[Ss][Ww][Ii][Nn][Gg][\x20-\x7e]*", im.data):
        strs.append(m.group().decode())
    check(strs == ["6ISwing", "virtual double Swing::getSwingPpq(double)", "setSwing", "5Swing", "swingRate = ", "swingRate",
                   "f_1_p0369_swingpercent", "f_1_p0189_swing"],
          "every printable byte run containing 'swing' (any case) in the whole file: %s — no per-pattern/track/scene swing name, no "
          "swing resolution/length name" % strs)
    R["S1"] = {"word_refs": refs, "direct_calls": calls, "ldr_0x5c8": ld5c8, "seq_0x1c8": seq1c8, "swing_strings": strs,
               "pd_ctor_0x48_stores": [(hex(a), t) for a, t in st48]}


# ============================================================================================================== owner rig
class Owner:
    """ProjectManager-layout blob (size 0x3f8): PM+0x198 = ProjectData-sized object (field values set only by real code paths),
    PM+0x3d8 = amount cell written by the real accessor 0x359d10; Swing built by the real ctor on (PM+0x3d8); an HTAS-layout blob with
    the real IAudioSystem vptr at +0x200 and Swing at +0x5c8; a UI-controller stand-in whose +0x24 -> +0x4344 = IAudioSystem*."""
    def __init__(self, e, swing_obj=None, fill=0xa5):
        self.e = e; self.logs = []
        hook_log(e, self.logs)
        self.pm = e.malloc(0x400); e.wr(self.pm, bytes([fill]) * 0x400)
        self.pd = self.pm + 0x198
        self.desc = e.malloc(0xc); e.w32(self.desc, DESC_VT); e.w32(self.desc + 4, 1); e.w32(self.desc + 8, self.pd)
        e.vcall(self.desc, 4)                                    # 'swingRate' reset -> default (0x34ee20)
        e.call(ACC_SWING, self.pm + 0x3d8, self.pd)              # PM+0x3d8 = &PD+0x48 (as PM ctor @0x3429e4)
        if swing_obj is None:
            swing_obj = e.malloc(0x10)
        self.swing = swing_obj
        e.call(SWING_CTOR, self.swing, self.pm + 0x3d8)          # Swing(PM+0x3d8), as HTAS slot 55 @0x1bd0ac
        self.sys = e.malloc(0x700); e.wr(self.sys, b"\0" * 0x700)
        e.w32(self.sys + 0x200, IAS_VT); e.w32(self.sys + 0x58c, self.pm); e.w32(self.sys + 0x5c8, self.swing)
        hold = e.malloc(0x4400); e.wr(hold, b"\0" * 0x4400); e.w32(hold + 0x4344, self.sys + 0x200)
        self.ctrl = e.malloc(0x60); e.wr(self.ctrl, b"\0" * 0x60); e.w32(self.ctrl + 0x24, hold)

    def iswing(self):
        return self.e.vcall(self.sys + 0x200, 7)[0]              # IAudioSystem slot 7 (thunk 0x1b9134 -> 0x1b913c)

    def set_swing(self, v):
        """The BpmQuantize popup's call: IAudioSystem->getSwing()->setSwing(v) (ISwing slot 3 0x1a8a50)."""
        self.e.vcall(self.iswing(), 3, v & 0xffffffff)

    def ui_set(self, v):
        self.e.call(UI_SET, self.ctrl, v & 0xffffffff)          # 0x1ec4a0: clamp then IAudioSystem->getSwing()->setSwing

    def get(self):
        return struct.unpack("<i", struct.pack("<I", self.e.vcall(self.iswing(), 2)[0]))[0]

    def stored(self):
        return struct.unpack("<i", self.e.rd(self.pd + 0x48, 4))[0]

    def ppq(self, t):
        r0, r1 = self.e.vcall(self.swing, 4, 0, *dargs(t))      # getSwingPpq(double t): t in r2:r3 (AAPCS soft-float)
        return u2d((r1 << 32) | r0)


# ============================================================================================================== E1 owner path
def e1(R):
    P("== E1 SC1/SC2: owner path (ProjectData+0x48 via real descriptor slots, accessor, Swing ctor, setSwing, IAudioSystem, UI)")
    e = make_emu()
    o = Owner(e)
    out = {"default_after_reset": o.stored(), "neighbours_untouched": [hex(e.u32(o.pd + 0x44)), hex(e.u32(o.pd + 0x4c))],
           "cell": hex(e.u32(o.pm + 0x3d8)), "pd48": hex(o.pd + 0x48), "swing_plus4": hex(e.u32(o.swing + 4)),
           "iswing_is_swing": o.iswing() == o.swing}
    check(out["default_after_reset"] == 0 and e.u32(o.pm + 0x3d8) == o.pd + 0x48 and e.u32(o.swing + 4) == o.pm + 0x3d8 and
          out["iswing_is_swing"] and out["neighbours_untouched"] == ["0xa5a5a5a5", "0xa5a5a5a5"],
          "real 'swingRate' reset (descriptor slot 4) writes default 0 to PD+0x48 only; PM+0x3d8 = &PD+0x48 (0x359d10); Swing+4 = "
          "PM+0x3d8; IAudioSystem slot 7 returns this Swing")
    rows = []
    tgrid = [k / 96.0 for k in range(0, 16 * 96 + 1)] + [x / 1000.0 for x in range(-1500, 0, 37)]
    rng = random.Random(4004); tgrid += [rng.uniform(-2.0, 70.0) for _ in range(400)]
    bad = 0; tot = 0
    for path, v in [("setSwing", -2147483648), ("setSwing", -5), ("setSwing", -1), ("setSwing", 0), ("setSwing", 1),
                    ("setSwing", 23), ("setSwing", 50), ("setSwing", 99), ("setSwing", 100), ("setSwing", 101),
                    ("setSwing", 150), ("setSwing", 2147483647), ("ui_0x1ec4a0", -9), ("ui_0x1ec4a0", 42), ("ui_0x1ec4a0", 250),
                    ("copy_slot5", 61), ("reset_slot4", None)]:
        nl = len(o.logs)
        if path == "setSwing": o.set_swing(v)
        elif path == "ui_0x1ec4a0": o.ui_set(v)
        elif path == "copy_slot5":
            other = e.malloc(0x100); e.wr(other, b"\0" * 0x100); e.w32(other + 0x48, v); e.vcall(o.desc, 5, other)
        else: e.vcall(o.desc, 4)
        st, g = o.stored(), o.get()
        exp = 0 if path == "reset_slot4" else seq_steps.clamp_swing(v)
        nb = 0
        for t in tgrid:
            got = o.ppq(t); want = seq_steps.swing_offset(t, st)
            tot += 1
            if d2u(got) != d2u(want): nb += 1
        bad += nb
        rows.append({"path": path, "request": v, "stored": st, "getSwing": g, "expected": exp, "logs": o.logs[nl:],
                     "ppq_mismatch": nb, "ppq_at_0.25": o.ppq(0.25), "ppq_at_0.75": o.ppq(0.75), "ppq_at_0.5": o.ppq(0.5)})
        P("  %-12s %12s -> stored %4d get %4d  logs %s  s4(0.25) = %r" % (path, v, st, g, o.logs[nl:], o.ppq(0.25)))
    check(all(r["stored"] == r["expected"] == r["getSwing"] for r in rows),
          "stored PD+0x48 = getSwing = clamp(v, 0, 100) for every setSwing request (incl. INT_MIN/INT_MAX), the UI setter, the copy "
          "slot (61) and the reset slot (0)")
    check([r["logs"] for r in rows if r["path"] == "setSwing"] ==
          [["setSwing : lowerLimit=0, value=-2147483648"], ["setSwing : lowerLimit=0, value=-5"], ["setSwing : lowerLimit=0, value=-1"],
           [], [], [], [], [], [], ["setSwing : upperLimit=100, value=101"], ["setSwing : upperLimit=100, value=150"],
           ["setSwing : upperLimit=100, value=2147483647"]] and all(r["logs"] == [] for r in rows if r["path"] != "setSwing"),
          "setSwing logs exactly the out-of-range requests; the UI setter pre-clamps (no log)")
    check(bad == 0 and tot > 30000,
          "Swing_s4 0x1a8968 output after each owner-path change == seq_steps.swing_offset(t, stored) bit-exactly: %d calls, %d "
          "mismatches (t grid 0..16 QN step 1/96, negatives, 400 random)" % (tot, bad))
    mx = [r for r in rows if r["stored"] == 100][0]
    out["max_delay_qn"] = mx["ppq_at_0.25"]; out["max_delay_ms_120bpm"] = mx["ppq_at_0.25"] * 500.0
    out["max_delay_samples_120bpm"] = mx["ppq_at_0.25"] * 22050.0
    out["pair_ratio_at_100"] = (0.25 + mx["ppq_at_0.25"]) / (0.25 - mx["ppq_at_0.25"])
    check(mx["ppq_at_0.25"] == mx["ppq_at_0.75"] == 0.25 / 3.0 and mx["ppq_at_0.5"] == 0.0,
          "SC2: at the maximum 100 an odd 16th (f = 0.25 / 0.75) is delayed by 1/12 QN = 1/3 of a 16th (%.4f ms, %.2f samples at "
          "120 BPM / 44.1 kHz); 8th positions are not moved; long:short 16th pair = %.6f : 1 (triplet shuffle)"
          % (out["max_delay_ms_120bpm"], out["max_delay_samples_120bpm"], out["pair_ratio_at_100"]))
    R["E1"] = {"setup": out, "rows": rows, "ppq_calls": tot, "ppq_mismatch": bad}


# ============================================================================================================== E2 processBlock
def build_rig(tempo, steps, pattern, track_nudge=None):
    rig = h3.StepRig(tempo=tempo, steps=steps, pattern=pattern, track_nudge=track_nudge or {}, swing_amount=0)
    rig.owner = Owner(rig.e, swing_obj=rig.swing)              # re-run the real Swing ctor on the Sequencer's Swing object
    assert rig.e.u32(rig.this + 0x1c8) == rig.swing
    return rig


def nudged_pattern(steps, seed):
    rng = random.Random(seed); pat = h3.make_pattern(steps)
    for k in sorted(pat):
        if rng.random() < 0.5:
            stp, typ, _ = pat[k]; pat[k] = (stp, typ, rng.randint(-96, 96))
    return pat


def run_case(args):
    (tag, tempo, steps, nblocks, pre, sched, nudge_seed) = args
    t0 = time.time()
    pat = nudged_pattern(steps, nudge_seed) if nudge_seed is not None else h3.make_pattern(steps)
    rig = build_rig(tempo, steps, pat)
    req = dict(sched)                                            # block -> requested value (set before that block)
    amt_at = []
    cur = rig.owner.stored()
    for k in range(nblocks):
        if k in req: cur = seq_steps.clamp_swing(req[k])
        amt_at.append(cur)
    model = seq_steps.SeqStepsModel(tempo=tempo, steps=steps, pattern=pat, swing_amount=lambda k: amt_at[k])
    ev_r, ev_m, st_r, st_m, rng_bad, cand_bad, raw_bad = [], [], {}, {}, 0, 0, 0
    stored_log = []; err = None
    for k in range(nblocks):
        if k == pre:
            rig.start(); model.start()
        if k in req:
            rig.owner.set_swing(req[k]); stored_log.append((k, req[k], rig.owner.stored()))
        nd, ns, nr = len(rig.disp), len(rig.st), len(rig.raw)
        try:
            got = rig.block()
        except emu.EmuAbort as x:
            err = "block %d: %s" % (k, x); break
        rngm, cands, ev = model.block()
        if any(d2u(a) != d2u(b) for a, b in zip(got[:3], rngm[:3])) or got[3] != rngm[3] or got[4] != rngm[4]: rng_bad += 1
        sr = [rig.where(sd) + (u,) for (_, sd, u) in rig.st[ns:]]
        sm = [(t, idx, d2u(tt)) for (t, idx, tt) in cands]
        if sr != sm: cand_bad += 1
        st_r[k] = sr; st_m[k] = sm
        if [r for (_, r) in rig.raw[nr:]] != [raw for (*_, raw) in ev]: raw_bad += 1
        ev_r += [(k,) + d[1:] for d in rig.disp[nd:]]
        ev_m += [(k, t, stp, typ, off) for (t, stp, typ, off, d, raw) in ev]
    # first block in which a mid-play change affects (a) a candidate stepTime (b) a dispatch, vs the model without that change
    firsts = []
    changes = sorted(k for k in req if k > pre)
    for kc in changes:
        prev = amt_at[kc - 1]
        alt = list(amt_at)
        nxt = [k for k in changes if k > kc]
        for k in range(kc, nxt[0] if nxt else nblocks): alt[k] = prev
        m2 = seq_steps.SeqStepsModel(tempo=tempo, steps=steps, pattern=pat, swing_amount=lambda k, a=alt: a[k])
        f_st = f_ev = None; ev2 = []
        for k in range(nblocks):
            if k == pre: m2.start()
            _, c2, e2_ = m2.block()
            s2 = [(t, idx, d2u(tt)) for (t, idx, tt) in c2]
            if k >= kc and f_st is None and s2 != st_r.get(k): f_st = k
            ev2 += [(k, t, stp, typ, off) for (t, stp, typ, off, d, raw) in e2_]
        a_ = [x for x in ev_r if x[0] >= kc]; b_ = [x for x in ev2 if x[0] >= kc]
        for x, y in zip(a_, b_):
            if x != y: f_ev = min(x[0], y[0]); break
        firsts.append({"set_before_block": kc, "old": prev, "new": amt_at[kc], "first_block_stepTime_differs": f_st,
                       "first_block_dispatch_differs": f_ev})
    # per-track independence: in each block, every dispatched (step) has the same offset on every track (no track opt-out)
    grp = {}
    for (k, t, stp, typ, off) in ev_r: grp.setdefault((k, stp), set()).add(off)
    track_dep = sum(1 for v in grp.values() if len(v) > 1) if nudge_seed is None else None
    # swing effect: events whose offset differs from the same schedule at swing 0
    m0 = seq_steps.SeqStepsModel(tempo=tempo, steps=steps, pattern=pat, swing_amount=0); ev0 = []
    for k in range(nblocks):
        if k == pre: m0.start()
        _, _, e0 = m0.block(); ev0 += [(k, t, stp, typ, off) for (t, stp, typ, off, d, raw) in e0]
    moved = len(set(ev_r) - set(ev0))
    odd_moved = sum(1 for x in set(ev_r) - set(ev0) if x[2] % 2 == 1)
    return {"tag": tag, "tempo": tempo, "steps": steps, "blocks": rig.blk + 1, "abort": err, "sched": sched, "stored": stored_log,
            "logs": rig.owner.logs, "events_rig": len(ev_r), "events_model": len(ev_m), "ordered_equal": ev_r == ev_m,
            "range_mismatch_blocks": rng_bad, "candidate_mismatch_blocks": cand_bad, "raw_mismatch_blocks": raw_bad,
            "stepTime_calls": len(rig.st), "firsts": firsts, "track_dependent_groups": track_dep,
            "events_moved_vs_swing0": moved, "moved_odd_steps": odd_moved, "events_swing0": len(ev0),
            "raw_max": max([r for (_, r) in rig.raw] or [0]), "digest": hashlib.sha256(repr(ev_r).encode()).hexdigest(),
            "seconds": round(time.time() - t0, 1)}


def e2_cases():
    C = []
    def nb(tempo, steps, loops=2.5): return h3.qn_blocks(tempo, loops * steps * 0.25) + 8
    for (amt, tempo, steps) in [(0, 120.0, 16), (0, 93.7, 13), (100, 120.0, 16), (100, 93.7, 13), (100, 174.0, 64),
                                (50, 93.7, 16), (50, 133.33, 13), (23, 120.0, 13), (77, 174.0, 16), (77, 60.5, 16),
                                (150, 133.33, 16), (-20, 120.0, 16)]:
        loops = 1.3 if steps == 64 else 2.5
        C.append(("a%d_t%g_s%d" % (amt, tempo, steps), tempo, steps, nb(tempo, steps, loops), 8, [(0, amt)], None))
    n = nb(120.0, 16, 6.0)
    C.append(("mid_t120_s16", 120.0, 16, n, 8, [(0, 0), (300, 100), (700, 37), (1100, 150), (1500, -20), (1900, 64)], None))
    C.append(("nudge_a100_t93.7_s16", 93.7, 16, nb(93.7, 16), 8, [(0, 100)], 7))
    return C


def pool_map(fn, cases, jobs):
    if jobs <= 1: return [fn(c) for c in cases]
    import multiprocessing as mp
    with mp.get_context("spawn").Pool(jobs) as pool:
        return pool.map(fn, cases, chunksize=1)


def e2(R, jobs):
    P("== E2 SC4: real chain CM -> PHM -> Sequencer, swing set through IAudioSystem slot 7 -> setSwing, vs models/seq_steps.py")
    res = pool_map(run_case, e2_cases(), jobs)
    P("  %-24s %6s %6s %6s %5s %5s %5s %6s %5s %6s" % ("case", "blocks", "ev_rig", "ev_mod", "same", "rngmm", "candm", "rawmm",
                                                      "moved", "trkdep"))
    for r in res:
        P("  %-24s %6d %6d %6d %5s %5d %5d %6d %5d %6s%s" % (r["tag"], r["blocks"], r["events_rig"], r["events_model"],
          r["ordered_equal"], r["range_mismatch_blocks"], r["candidate_mismatch_blocks"], r["raw_mismatch_blocks"],
          r["events_moved_vs_swing0"], r["track_dependent_groups"], ("  ABORT " + r["abort"]) if r["abort"] else ""))
        if r["firsts"]: P("     mid-play: %s" % r["firsts"])
        if r["logs"]: P("     logs: %s ; stored %s" % (r["logs"], r["stored"]))
    tot = sum(r["events_rig"] for r in res)
    ok = all(r["abort"] is None and r["ordered_equal"] and r["range_mismatch_blocks"] == 0 and r["candidate_mismatch_blocks"] == 0
             and r["raw_mismatch_blocks"] == 0 for r in res)
    check(ok and tot >= 2000, "E2: %d dispatch events over %d blocks (%d cases): ordered (block, track, step, type, offset) lists, "
          "every candidate stepTime (%d) and every block range identical to seq_steps; 0 mismatches"
          % (tot, sum(r["blocks"] for r in res), len(res), sum(r["stepTime_calls"] for r in res)))
    amts = sorted({seq_steps.clamp_swing(v) for r in res for (_, v) in r["sched"]})
    tempos = sorted({r["tempo"] for r in res}); lens = sorted({r["steps"] for r in res})
    check({0, 100}.issubset(amts) and len(amts) >= 4 and any(t != int(t) for t in tempos) and len(lens) >= 2,
          "E2 coverage: stored amounts %s (min 0 = default, max 100), tempos %s, lengths %s" % (amts, tempos, lens))
    z = [r for r in res if all(seq_steps.clamp_swing(v) == 0 for _, v in r["sched"])]
    nz = [r for r in res if r["tag"].startswith("a") and seq_steps.clamp_swing(r["sched"][0][1]) > 0]
    check(all(r["events_moved_vs_swing0"] == 0 for r in z) and all(r["events_moved_vs_swing0"] > 0 and
          r["moved_odd_steps"] == r["events_moved_vs_swing0"] for r in nz),
          "swing 0 reproduces the swing-0 schedule exactly; with swing > 0 every moved event is an odd step (un-nudged patterns)")
    check(all(r["track_dependent_groups"] in (0, None) for r in res),
          "no per-track difference: in every block each dispatched step index has one offset across all tracks (no track opt-out)")
    mid = [r for r in res if r["tag"].startswith("mid")][0]
    check(mid["logs"] == ["setSwing : upperLimit=100, value=150", "setSwing : lowerLimit=0, value=-20"] and
          all(f["first_block_stepTime_differs"] == f["set_before_block"] for f in mid["firsts"]),
          "mid-play: each setSwing between blocks k-1 and k changes the real stepTime values already in block k (no lag block): %s"
          % [(f["set_before_block"], f["old"], f["new"], f["first_block_stepTime_differs"], f["first_block_dispatch_differs"])
             for f in mid["firsts"]])
    for r in res: r.pop("seconds", None)
    R["E2"] = {"cases": res, "events": tot}


# ============================================================================================================== E3 retrigger
def run_retrig(args):
    (tag, tempo, amount, count, lo, hi, nblocks) = args
    pat = {(0, 0): (0, 15, EMPTY), (1, 4): (4, 15, EMPTY), (2, 2): (2, 11, EMPTY)}
    rig = build_rig(tempo, 16, pat)
    e = rig.e
    for (t, idx) in ((0, 0), (1, 4)):
        e.call(SET_AS_INDEX, rig.arr[t] + 0x98 * idx, 11, count, 0)          # lock 11 = retrigger count
    for t in range(16):                                                      # SequencerData(+0x178+4t) +0x28 = interval lo/hi
        d = e.u32(e.u32(rig.this + 0x178 + 4 * t) + 0xc); e.w32(d + 0x28, (hi << 16) | lo)
    rig.owner.set_swing(amount)
    rec = []; rows = []; cur = {}
    sp = lambda: e.uc.reg_read(A.UC_ARM_REG_SP)
    e.add_watch(RETRIG_SWING_RET, lambda em: cur.update(r=rd_d(em, sp() + 0x258), s=u2d((em.r(1) << 32) | em.r(0)), blk=rig.blk,
                                                        track=(em.r(5) - (rig.this + 0x298)) // 0x18))
    e.add_watch(RETRIG_INBLOCK, lambda em: rows.append(dict(cur, t=rd_d(em, sp() + 0x258))))
    e.add_watch(RETRIG_PROCSTEP, lambda em: rec.append((rig.blk, (em.r(5) - (rig.this + 0x298)) // 0x18, em.r(1))))
    model = seq_steps.SeqStepsModel(tempo=tempo, steps=16, pattern=pat, swing_amount=amount)
    bad_t = bad_off = 0; ranges = {}
    for k in range(nblocks):
        if k == 8: rig.start(); model.start()
        got = rig.block(); rngm, _, _ = model.block(); ranges[k] = rngm
    n = 64
    # per retrigger-loop evaluation: swung time == record + swing_offset(record, amount); offset for hits from the model clock
    for row in rows:
        if d2u(row["t"]) != d2u(row["r"] + seq_steps.swing_offset(row["r"], amount)) or \
           d2u(row["s"]) != d2u(seq_steps.swing_offset(row["r"], amount)): bad_t += 1
    hits = []
    for (b, tr, off) in rec:
        cand = [row for row in rows if row["blk"] == b and row["track"] == tr]
        (pos, end, L, i, j) = ranges[b]
        ln = 4.0
        if ln - pos < 0: pos = math.fmod(pos, ln)
        row = cand[-1]
        hit, pos2 = seq_clock.in_block(pos, L, row["t"], ln)
        exp = seq_clock.sample_offset(n, seq_clock.delta(pos2, row["t"], ln), L) if hit else None
        if exp != off: bad_off += 1
        hits.append((b, tr, off, row["r"], row["t"]))
    return {"tag": tag, "amount": amount, "count": count, "interval": lo / hi, "evaluations": len(rows), "repeat_dispatches": len(rec),
            "swung_time_mismatch": bad_t, "offset_mismatch": bad_off, "hits": hits[:12],
            "repeat_dispatch_list": rec, "pattern_dispatches": len(rig.disp) - len(rec), "logs": rig.owner.logs[:5],
            "n_logs": len(rig.owner.logs)}


def e3(R, jobs):
    P("== E3 SC5: retrigger repeats are swung in the retrigger loop (0x191448 -> Swing vt+0x10), record time itself is not")
    cases = []
    for (lo, hi) in ((1, 8), (1, 6)):
        for a in (0, 50, 100):
            cases.append(("rt_%d_%d_a%d" % (lo, hi, a), 120.0, a, 4, lo, hi, 900))
    res = pool_map(run_retrig, cases, jobs)
    for r in res:
        P("  %-14s amount %3d interval %.4f: %d loop evaluations, %d repeat dispatches, swung-time mismatches %d, offset mismatches %d"
          % (r["tag"], r["amount"], r["interval"], r["evaluations"], r["repeat_dispatches"], r["swung_time_mismatch"],
             r["offset_mismatch"]))
        if r["logs"]: P("     logs (%d): %s" % (r["n_logs"], r["logs"]))
        P("     first repeats (block, track, offset, record t, swung t): %s" % r["hits"][:6])
    ok = all(r["repeat_dispatches"] > 0 and r["swung_time_mismatch"] == 0 and r["offset_mismatch"] == 0 for r in res)
    by = {(r["interval"], r["amount"]): r["repeat_dispatch_list"] for r in res}
    differ = all(by[(iv, 0)] != by[(iv, 100)] for iv in {r["interval"] for r in res})
    check(ok and differ, "E3: every retrigger-loop evaluation has swung t == record + swing_offset(record, amount) bit-exactly and "
          "every repeat dispatch offset follows from it; repeat offsets at swing 100 differ from swing 0 for both intervals")
    R["E3"] = {"cases": res}


# ============================================================================================================== main
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=os.path.join(HERE, "out", "H004"))
    ap.add_argument("--only", default=""); ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    im = sp16img.Image()
    R = {"target_sha256": sp16img.SHA}
    only = a.only.split(",") if a.only else ["s1", "e1", "e2", "e3"]
    if "s1" in only: s1(im, R)
    if "e1" in only: e1(R)
    if "e2" in only: e2(R, a.jobs)
    if "e3" in only: e3(R, a.jobs)
    R["fails"] = FAILS
    rep = json.dumps(R, indent=1, sort_keys=True, default=str)
    open(os.path.join(a.out, "report.json"), "w").write(rep)
    open(os.path.join(a.out, "log.txt"), "w").write("\n".join(LOG) + "\n")
    P("elapsed %.0f s" % (time.time() - t0))
    P("report sha256 %s" % hashlib.sha256(rep.encode()).hexdigest())
    P("RESULT: %d failed checks" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
