#!/usr/bin/env python3
"""H010 — pattern, scene and arrangement playback (kb/cycles/010.md).

Target: target/EP085_Main_R_fw160 (1.60, SHA-256 3d1392a6...5464), read-only. Our own code; firmware bytes are read at run time and
never written to the outputs (outputs hold addresses, values and instruction text only).

Sections
  S   static: instruction assertions for the data model (config, ScenePatternDataSet pattern container, SceneData pattern creation,
      ProjectData / SceneData / ArrangementData property census, arrangement ranges) and the switch path (switcher slots 9/10,
      switchSync, pollPending, Synchronizer, PHM 16th notify, SectionSequencer step listener / selectSection, Sequencer +0x238).
  E1  SC3 switch timing: real ClockManager + PlayHeadManager + SectionSequencer (real ctor, real processBlock 0x18c78c) +
      ScenePatternManager processBlock 0x189384 (real code on a stand-in object) + real ScenePatternSwitcher (ctor 0x18b8bc, slots 4/9/10,
      switchSync, pollPending) + real Synchronizer (0x18b974) + real Sequencer, in the real ProcessorChain in the device order
      [CM+8, PHM+0x10, SS, SPM, Sequencer]. Requests through the real switcher slot 9 (quantised and not) between blocks; every block's
      head-0 range, the scene/pattern cells and every dispatch compared with harness/models/pattern_switch.py.
  E2  SC4 arrangement advance: same rig, bPlayArrangement = 1, three section lists, real transport start; every block compared.
  E3  alternatives: model variants (head kept instead of reset; quantise ignored; release one block later) vs the real runs.
Stand-ins (not real code): ProjectData (only +0x45 / +0x58 / +0x64 / +0x68 cells), PatternData objects (+0x28 length, +0x2c 16 track arrays
of real StepData), the SceneSwitchable<PatternData> container (layout as built by 0x183504), SequencerData per track (nudge 0), the
IScenePatternManager interface SS uses (no scene BPM), SS's [+0xa4]/[+0xa8] objects (calls logged), the arrangement list, a thread box
for the switcher and the Sequencer +0x1888 (same thread), receivers (no-op), __dynamic_cast (as H006).
Run: .venv/bin/python -B harness/H010_pattern_scene.py --out harness/out/H010
"""
import argparse, hashlib, json, math, os, random, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
import H003_step_time as h3                                     # noqa: E402
import emu                                                      # noqa: E402
from emu import d2u, f2u                                        # noqa: E402
import sp16img, rtti, standins                                  # noqa: E402
from standins import fake_obj, rd_d, ret_d, dargs               # noqa: E402
import seq_steps                                                # noqa: E402
import pattern_switch as PS                                     # noqa: E402

LOG, FAILS = [], []
EMPTY = seq_steps.EMPTY_LOCK
SW_CTOR, SW_SIZE, SYNC_MAKE = 0x18b8bc, 0x34, 0x18b974
SS_CTOR, SS_SIZE = 0x18e54c, 0x108
SPM_PB = 0x189384
SWITCH_SYNC, POLL, SELECT = 0x18bbb8, 0x18c058, 0x18e9e0
SS_SET_INDEX = 0x18eb90
SYNC_STEP = 0x18c1cc                     # Synchronizer step listener (PHM 16th crossing: r1 = end 16th index, r2 = offset)
FRAC_TABLE = 0xf62068                    # = 0xf61f18 + 0x150 (fractionToIndex 0x34ea54, indexToFraction 0x34e9f8 @0x34ea1c)
THREAD = standins.THREAD


def P(s=""):
    print(s, flush=True); LOG.append(s)


def check(ok, msg):
    P(("  PASS " if ok else "  FAIL ") + msg)
    if not ok: FAILS.append(msg)


# ============================================================================================================== S static
def s_static(im, R):
    P("== S static")
    exp = {
        # AudioSystem config built @0x5713fc: +8 scenes 16 (sp+0x60), +0xc tracks 16, +0x10 patterns/scene 16, +0x18 999
        0x571404: "mov r6, #0x10", 0x571438: "movw lr, #0x3e7", 0x571440: "str lr, [sp, #0x70]", 0x571478: "str r6, [sp, #0x60]",
        0x571480: "str r6, [sp, #0x64]", 0x571484: "str r6, [sp, #0x68]", 0x1b81c8: "add r0, r4, #0x204", 0x1b81c4: "mov r2, #0x60",
        0x1b5738: "add r0, r0, #0x204",
        # SPM ctor: +0x90 = &PD+0x64 (sceneIndex), +0x94 = &PD+0x68 (patternIndex), switcher(cfg, +0x90, +0x94) -> +0x9c
        0x18a180: "add lr, r5, #0x64", 0x18a1a8: "add ip, r5, #0x68", 0x18a1c8: "str lr, [r4, #0x90]", 0x18a1f4: "str ip, [r4, #0x94]",
        0x18a270: "ldm r1, {r1, r2, r3}", 0x18a274: "bl #0x18b8bc", 0x18a288: "str r5, [r4, #0x9c]",
        0x1bd050: "add r2, r8, #0x198", 0x1bd070: "bl #0x18a144",
        # Sequencer +0x1b8 = ScenePatternDataSet+0x78 (0x1834fc), Synchronizer(switcher, Sequencer+0x8c, PM+0x1f0 = PD+0x58)
        0x1834fc: "add r0, r0, #0x78", 0x1bd290: "str r0, [r3, #0x1b8]", 0x1bd28c: "add r1, r3, #0x8c", 0x1bd284: "add r2, r8, #0x1f0",
        0x1bd298: "bl #0x18b974",
        # Synchronizer: new 0x14; +4 unit cell, +8/+9/+0xc = 0, +0x10 = 1; transport vt+0x20 (add listener); +8 = (state == 1)
        0x18b9ac: "bl #0x102e8", 0x18b9d0: "str r7, [r0, #4]", 0x18b9d8: "strb r3, [r0, #0x10]", 0x18b9ec: "ldr r3, [r3, #0x20]",
        0x18ba9c: "str r4, [r6, #0x20]",
        0x18c198: "sub r3, r2, #1", 0x18c1a4: "strb r2, [r0, #8]",
        0x18c1f8: "bl #0x34ea54", 0x18c1fc: "cmp r0, #4", 0x18c21c: "cmp r5, #0", 0x18c228: "strb r3, [r4, #9]",
        0x18c22c: "str r6, [r4, #0xc]", 0x18c234: "tst r5, #0xf", 0x18c240: "tst r5, #3",
        # fraction table 0xf62068 = 0xf61f18 + 0x150: (1,4) (1,1) (4,1) (16,1) (0,1); default index 3
        0x6cf98: "mov sb, #0x150", 0x6cfb0: "mov sb, #0x154", 0x6cfc8: "mov sb, #0x158", 0x6cfe0: "mov sb, #0x15c",
        0x6cff8: "mov sb, #0x160", 0x34e9f0: "mov r0, #3",
        # PHM 0x1a7498: 16th crossing -> listeners (+4, count +0xc) vt+8 (end 16th +0x348, clamp(trunc((1 - fmod(end, .25)/L)*64), 0, 63))
        0x1a7520: "cmp r2, r3", 0x1a7538: "bl #0x100f0", 0x1a754c: "vdiv.f64 d16, d17, d16", 0x1a7568: "cmp r7, #0x3f",
        0x1a7574: "bic r7, r7, r7, asr #31", 0x1a7590: "ldr r3, [r3, #8]",
        # pollPending 0x18c058 -> slot 10 (vt+0x28); slot 10 -> switchSync; slot 9 quantised -> +0x14/+0x18, else switchSync
        0x18c114: "ldr ip, [ip, #0x28]", 0x18bd7c: "bl #0x18bbb8", 0x18bf60: "cmp r7, #0", 0x18bf84: "bl #0x18bbb8",
        0x18bfd0: "add r4, r4, #0x14", 0x18bfe0: "vst1.32 {d16}, [r4]", 0x18bf94: "blx ip",
        # Sequencer IScenePatternSwitchListener slots 3/5 -> +0x238; processBlock: PHM s2 then s6, +0x238 -> PHM s4(0, 0.0), clear @0x191708
        0x196320: "ldr ip, [sp]", 0x196324: "cmp r1, r3", 0x196328: "cmpeq r2, ip", 0x196330: "strbne r3, [r0, #0x238]",
        0x196340: "cmp r1, r2", 0x196348: "strbne r3, [r0, #0x238]",
        0x191314: "blx ip", 0x191334: "ldrb r3, [r4, #0x238]", 0x1917c8: "ldr ip, [ip, #0x10]", 0x191708: "strb r3, [r4, #0x238]",
        0x191cb4: "ldrb r2, [r4, #0x238]", 0x191cb8: "bl #0x19386c",
        # SectionSequencer step listener 0x18ed5c: idx 0 & playing; repeat byte +0xc0 decrement; last -> stop (transport vt+0x10)
        0x18ed54: "sub r0, r0, #0x80", 0x18ed60: "subs r4, r1, #0", 0x18ed84: "ldr r3, [r3, #0x28]", 0x18ed98: "cmn r3, #1",
        0x18eda8: "ldrb r3, [r3]", 0x18edd0: "ldr r2, [r3, #0x2c]", 0x18edec: "sub r2, r2, #1", 0x18ee0c: "add r1, r3, #1",
        0x18ee10: "bl #0x18e9e0", 0x18ee60: "sub r3, r3, #1", 0x18ee88: "ldr r3, [r3, #0x10]", 0x18ee48: "bl #0x18e9e0",
        # transport slot 4 0x1983a8 -> primary slot 114 (vt+0x1c8 = stop body 0x198558)
        0x1983ac: "movw r4, #0x1888", 0x19852c: "ldr r3, [r3, #0x1c8]",
        # SS stop branch: +0xb4 = 0, selectSection(0)
        0x18f0c0: "mov r1, #0", 0x18f0c8: "str r1, [r4, #0xb4]", 0x18f0cc: "bl #0x18e9e0",
        # SceneData init 0x35de70 creates patterns: new 0x4c, vptr 0x8b2b10 (PatternData), step matrix 0x353bc4 at +0x24
        0x35dfb0: "mov r0, #0x4c", 0x35e05c: "str r0, [sl], #0x24", 0x35e068: "bl #0x353bc4",
        # setToReferToDummy (PatternData) 0x186d48: map[i] = 16 (on) / i (off)
        0x186d48: "cmp r2, #0x10", 0x186d5c: "movne r3, #0x10",
        # ArrangementData ranges: kArrngLength index < 1000, kArrngRepeatCnt 1..32 default 1
        0x34958c: "cmp r0, #0x3e8", 0x3496a4: "cmp r0, #0x20", 0x349690: "mov r0, #1",
    }
    bad = [(hex(a), t, h3.ins_at(im, a)) for a, t in sorted(exp.items()) if h3.ins_at(im, a) != t]
    check(not bad, "S1: %d instruction assertions (config, container, Synchronizer, PHM notify, switch path, SectionSequencer, "
          "Sequencer +0x238, SceneData pattern creation, arrangement ranges)%s" % (len(exp), (" BAD %s" % bad) if bad else ""))
    words = {0x85cabc + 4 * 9: 0x18bd94, 0x85cabc + 4 * 10: 0x18bd20, 0x85cabc + 4 * 4: 0x18af0c, 0x85cabc + 4 * 3: 0x18abd0,
             0x85c718 + 8: 0x18c1cc, 0x85c718 + 12: 0x18c198, 0x85d774 + 8: 0x18ed54, 0x85d774 + 12: 0x18ee98,
             0x85e8ac + 12: 0x196318, 0x85e8ac + 20: 0x196338, 0x85c28c + 20: SPM_PB, 0x85d664 + 20: 0x18c78c,
             0x85e804 + 0x10: 0x1983a0, 0x85e4dc + 0x1c8: 0x198558, 0x859c68: 0x186d48}
    badw = [(hex(a), hex(v), hex(im.u32(a))) for a, v in words.items() if im.u32(a) != v]
    check(not badw, "S2: vtable words (switcher slots 3/4/9/10, Synchronizer slots 2/3, SS step/transport listener, Sequencer switch "
          "listener 3/5, SPM / SS processBlock, transport slot 4, primary 114 = stop body, SceneSwitchable<PatternData> slot 2)%s"
          % ((" BAD %s" % badw) if badw else ""))
    calls = {t: sorted(hex(s) for s, tt, k in im.direct_calls() if tt == t and k == "bl") for t in (SWITCH_SYNC, POLL, SELECT, SYNC_MAKE)}
    check(calls[SWITCH_SYNC] == ["0x18bd7c", "0x18bf84"] and calls[POLL] == ["0x1893a8"] and calls[SYNC_MAKE] == ["0x1bd298"]
          and {"0x18ee10", "0x18ee48", "0x18f0cc"} <= set(calls[SELECT]),
          "S3: direct callers switchSync %s, pollPending %s, Synchronizer maker %s, selectSection %s"
          % (calls[SWITCH_SYNC], calls[POLL], calls[SYNC_MAKE], calls[SELECT]))
    # fraction table values from the static-init stores (r2 = 1, r1 = 4, fp = 16, r3 = 0)
    P("  fraction table (index: num/den): %s" % {k: v for k, v in enumerate(PS.QUANT_FRACTIONS)})
    # property census (H005 helper): names and offsets
    import H005_nudge_track_timing as h5
    cen = h5.descriptor_census(im, rtti.Rtti(im))
    want = {"SceneData": {"bpm", "name", "colourIndex"}, "ArrangementData": {"length"}}
    got = {c: {x[1] for x in cen.get(c, [])} for c in want}
    pd = {x[1]: x[2] for x in cen.get("ProjectData", [])}
    check(got == want and pd.get("sceneIndex") == "0x64" and pd.get("patternIndex") == "0x68" and pd.get("bPlayArrangement") == "0x45"
          and pd.get("patternQuantizeUnit") == "0x5a" and "PatternData" not in cen,
          "S4: property census: SceneData %s, ArrangementData %s, PatternData has no descriptor; ProjectData sceneIndex %s patternIndex %s "
          "bPlayArrangement %s patternQuantizeUnit %s (2nd u16; pair +0x58/+0x5a, save 0x3376b8)" %
          (sorted(got["SceneData"]), sorted(got["ArrangementData"]), pd.get("sceneIndex"), pd.get("patternIndex"),
           pd.get("bPlayArrangement"), pd.get("patternQuantizeUnit")))
    R["S"] = {"callers": {hex(k): v for k, v in calls.items()}, "census": {c: cen.get(c) for c in ("SceneData", "ArrangementData", "ProjectData")}}


# ============================================================================================================== rig
class SwitchRig:
    def __init__(self, tempo, patterns, unit=PS.QUANT_DEFAULT, arrangement=None, play_arr=0, scene=0, pattern=0, n=64):
        self.cr = cr = h3.ClockRig(tempo=tempo)
        self.e = e = cr.e
        self.n, self.blk = n, -1
        self.disp, self.sw_hits, self.sel_hits, self.notes = [], [], [], []
        self.metro = fake_obj(e, "METRO", {2: lambda e_: None}, size=0x100)
        self.arg2 = fake_obj(e, "SYS58C", {})
        amt = e.malloc(4); e.w32(amt, 0); pp = e.malloc(4); e.w32(pp, amt)
        self.swing = e.malloc(0x20); e.wr(self.swing, b"\0" * 0x20); e.call(h3.SWING_CTOR, self.swing, pp)
        # ProjectData stand-in: only the cells this path reads
        self.pd = pd = e.malloc(0x100); e.wr(pd, b"\0" * 0x100)
        e.w32(pd + 0x64, scene); e.w32(pd + 0x68, pattern); e.wr(pd + 0x45, bytes([play_arr]))
        e.wr(pd + 0x58, struct.pack("<HH", *PS.QUANT_FRACTIONS[PS.QUANT_DEFAULT]))
        # BasicParamSpec fraction table 0xf62068 (.bss, filled by static init 0x6cb20 @0x6cf98..0x6d00c, asserted in S1): stand-in write
        e.wr(FRAC_TABLE, struct.pack("<10H", *[x for pr in PS.QUANT_FRACTIONS for x in pr]))
        self.cfg = cfg = e.malloc(0x60); e.wr(cfg, b"\0" * 0x60)
        for k, v in enumerate([4, 0xc, 16, 16, 16, 1, 999, 4, 16, 64, 2]):      # AudioSystem config @0x5713fc (S1)
            e.w32(cfg + 4 * k, v)
        # PatternData stand-ins (one per (scene, pattern) used) + one shared empty track array + one empty pattern
        empty_arr = e.malloc(0x98 * 64)
        for s_ in range(64): e.call(h3.STEP_CTOR, empty_arr + 0x98 * s_, 15)
        self.ranges = []                     # (lo, hi, key, track)
        def make_pd(key, N, pat):
            o = e.malloc(0x100); e.wr(o, b"\0" * 0x100); e.wr(o + 0x28, bytes([N]))
            tr = e.malloc(64); e.w32(o + 0x2c, tr)
            used = {t for (t, _) in pat}
            for t in range(16):
                if t in used:
                    arr = e.malloc(0x98 * 64)
                    for s_ in range(64): e.call(h3.STEP_CTOR, arr + 0x98 * s_, 15)
                    for (tt, idx), (stp, typ, lk) in pat.items():
                        if tt == t: e.wr(arr + 0x98 * idx, struct.pack("<iii", t, stp, typ))
                    self.ranges.append((arr, arr + 0x98 * 64, key, t))
                else:
                    arr = empty_arr
                e.w32(tr + 4 * t, arr)
            return o
        empty_pd = make_pd(None, 16, {})
        self.pdo = {k: make_pd(k, N, pat) for k, (N, pat) in patterns.items()}
        # container: Array{data, alloc, count} of 16 SceneSwitchable<PatternData> (+8 scene cell, +0xc 17 objects, +0x50 map)
        data = e.malloc(4 * 16)
        for p in range(16):
            so = e.malloc(0xb8); e.wr(so, b"\0" * 0xb8); e.w32(so + 8, pd + 0x64)
            for s_ in range(17):
                e.w32(so + 0xc + 4 * s_, self.pdo.get((s_, p), empty_pd)); e.w32(so + 0x50 + 4 * s_, s_)
            e.w32(data + 4 * p, so)
        self.cont = e.malloc(0x10); e.w32(self.cont, data); e.w32(self.cont + 4, 16); e.w32(self.cont + 8, 16)
        # real Sequencer
        self.this = t_ = e.malloc(h3.SEQ_SIZE + 0x100); e.wr(t_, b"\xa5" * (h3.SEQ_SIZE + 0x100))
        e.call(h3.SEQ_CTOR, t_, cfg, self.arg2, cr.phm, stack_args=(cr.cm, self.swing, self.metro + 0x80, pd))
        e.w32(t_ + 0x1b8, self.cont)
        for t in range(16):
            for base in (0xb8, 0xf8, 0x138, 0x178):
                so_t = e.malloc(0x100); e.wr(so_t, b"\0" * 0x100); e.w32(so_t + 8, pd + 0x64)
                d = e.malloc(0x200); e.wr(d, b"\0" * 0x200); e.w32(so_t + 0xc, d)
                e.w32(t_ + base + 4 * t, so_t)
        g = e.u32(t_ + 0x1cc)
        for t in range(16):
            o = fake_obj(e, "GRP%d" % t, {18: lambda e_: e_.setr(0, 0xffffffff), 12: lambda e_: e_.setr(0, 0)}, size=0x40, nslots=24)
            e.w32(g + 0xc + 4 * t, o)
        T = e.u32(t_ + 0x1d0)
        first = fake_obj(e, "RCV", {s_: (lambda e_: None) for s_ in range(40)}, size=0x40)
        vt = e.u32(first)
        for k in range(1, 0x284 // 4):
            o = first if k == 1 else e.malloc(0x40)
            if k > 1: e.wr(o, b"\0" * 0x40); e.w32(o, vt)
            e.w32(T + 4 * k, o)
        for t in range(16):
            o = e.malloc(0x40); e.wr(o, b"\0" * 0x40); e.w32(o, vt); e.w32(t_ + 0x1d4 + 4 * t, o)
        e.call(h3.PREP, t_, 0, *dargs(44100.0), stack_args=(n,))
        # thread box stand-in: bound (+0x18 != 0), owner thread = pthread_self stub (the audio thread)
        self.box = fake_obj(e, "BOX", {2: lambda e_: e_.setr(0, THREAD)}, size=0x40, nslots=8); e.w32(self.box + 0x18, THREAD)
        self.seq_1888_ctor = e.u32(t_ + 0x1888)
        e.w32(t_ + 0x1888, self.box)
        # real ScenePatternSwitcher (cells = PD+0x64 / +0x68), its box stand-in (*0xb81be4 is 0 in our .bss)
        self.sw = sw = e.malloc(SW_SIZE + 0x40); e.wr(sw, b"\0" * (SW_SIZE + 0x40))
        e.call(SW_CTOR, sw, cfg, pd + 0x64, pd + 0x68)
        e.w32(sw + 4, self.box)
        # IScenePatternManager interface for SS (no scene BPM; vt+0x18 -> switcher; vt+0x28 -> current scene)
        self.spmif = fake_obj(e, "SPMIF", {3: lambda e_: ret_d(e_, 0.0), 5: lambda e_: e_.setr(0, 0),
                                           6: lambda e_: e_.setr(0, sw), 10: lambda e_: e_.setr(0, e_.u32(pd + 0x64))},
                              size=0x40, nslots=40)
        self.a4calls = []
        self.a4 = fake_obj(e, "SS_A4", {2: lambda e_: self.a4calls.append((self.blk, e_.r(1), e_.r(2)))}, size=0x40, nslots=40)
        self.a8 = fake_obj(e, "SS_A8", {}, size=0x40, nslots=40)
        cm = cr.cm
        emu.STUBS["__dynamic_cast"] = (lambda e_: e_.setr(0, (cm + 0x88) if e_.r(0) == cm else 0), "H010: CM -> CM+0x88 (as H006)")
        e.served["__dynamic_cast"] = emu.STUBS["__dynamic_cast"][1]
        arr = list(arrangement or [])
        self.secs = e.malloc(8 * max(1, len(arr))); e.wr(self.secs, b"\0" * 8 * max(1, len(arr)))
        for i, (sc, pt, rep, bpm) in enumerate(arr):
            e.wr(self.secs + 8 * i, struct.pack("<BBBBf", sc, pt, rep, 0, bpm))
        self.arrg = e.malloc(0x40); e.wr(self.arrg, b"\0" * 0x40); e.w32(self.arrg + 0x24, self.secs); e.w32(self.arrg + 0x2c, len(arr))
        arrv = e.malloc(4); e.w32(arrv, self.arrg)
        self.arrl = e.malloc(0x10); e.wr(self.arrl, b"\0" * 0x10); e.w32(self.arrl, arrv); e.w32(self.arrl + 8, 1)
        self.cell45 = e.malloc(4); e.w32(self.cell45, pd + 0x45)
        self.ss = ss = e.malloc(SS_SIZE + 0x40); e.wr(ss, b"\0" * (SS_SIZE + 0x40))
        e.call(SS_CTOR, ss, cfg, self.spmif, cm, stack_args=(t_ + 0x8c, self.a4, self.a8, self.cell45, self.arrl))
        # switcher listeners in HTAS order (Sequencer+0x9c first, SS+0x84 later; 0x1bd320 / 0x1bd510)
        la = e.malloc(0x10); e.w32(la, t_ + 0x9c); e.w32(la + 4, ss + 0x84)
        e.w32(sw + 0x24, la); e.w32(sw + 0x28, 4); e.w32(sw + 0x2c, 2)
        # real Synchronizer (after SS, as HTAS 0x1bd238 then 0x1bd298)
        e.call(SYNC_MAKE, sw, t_ + 0x8c, pd + 0x58)
        self.sync = e.u32(sw + 0x20)
        if unit != PS.QUANT_DEFAULT: self.set_unit(unit)
        # ScenePatternManager stand-in object running the REAL processBlock 0x189384 (+0x9c switcher, +0x90 scene cell, no BPM list)
        self.spm = fake_obj(e, "SPM", {56: lambda e_: ret_d(e_, 0.0), 58: lambda e_: e_.setr(0, 0)}, size=0x100, nslots=64)
        e.w32(e.u32(self.spm) + 4 * 5, SPM_PB)
        e.w32(self.spm + 0x9c, sw); e.w32(self.spm + 0x90, pd + 0x64)
        # pre chain in device order (F007): CM+8, PHM+0x10, SectionSequencer, ScenePatternManager, Sequencer
        self.chain = e.malloc(0xa8 + 0x40); e.wr(self.chain, b"\0" * (0xa8 + 0x40))
        e.call(0x1b8a00, self.chain, 0)
        for member in (cr.cm + 8, cr.phm + 0x10, ss, self.spm, t_):
            e.call(0x1b8c54, self.chain, member, 0xffffffff)
        e.add_watch(h3.DISPATCH, self._on_disp)
        e.add_watch(SWITCH_SYNC, lambda e_: self.sw_hits.append((self.blk, e_.r(1), e_.r(2), e_.r(3), e_.u32(e_.uc.reg_read(emu.SP)))))
        e.add_watch(SELECT, lambda e_: self.sel_hits.append((self.blk, e_.r(1))))
        e.add_watch(SYNC_STEP, lambda e_: self.notes.append((self.blk, struct.unpack("<i", struct.pack("<I", e_.r(1)))[0], e_.r(2))))

    def _on_disp(self, e_):
        sd = e_.r(2)
        for lo, hi, key, t in self.ranges:
            if lo <= sd < hi:
                idx = (sd - lo) // 0x98; stp, typ = struct.unpack("<ii", e_.rd(sd + 4, 8))
                self.disp.append((self.blk, key, t, idx, stp, typ, e_.r(1))); return
        self.disp.append((self.blk, None, -1, -1, 0, 0, e_.r(1)))

    # ---- inputs
    def phm_listeners(self):
        p = self.cr.phm; return [self.e.u32(self.e.u32(p + 4) + 4 * i) for i in range(self.e.u32(p + 0xc))]
    def set_unit(self, u): self.e.vcall(self.sw, 4, u)                       # switcher slot 4 setQuantizeUnit (real)
    def unit_cell(self): return struct.unpack("<HH", self.e.rd(self.pd + 0x58, 4))
    def request(self, s, p, q): self.e.vcall(self.sw, 9, s & 0xffffffff, p & 0xffffffff, 1 if q else 0)   # real slot 9
    def jump(self, i): self.e.call(SS_SET_INDEX, self.ss, i, 0, 1)            # real 0x18eb90(i, 0, 1): SS+0xbc = i (deferred)
    def start(self): self.e.vcall(self.this + 0x8c, 3, 0)
    def stop(self): self.e.vcall(self.this + 0x8c, 5, 0)
    def cells(self): return (self.e.u32(self.pd + 0x64), self.e.u32(self.pd + 0x68))
    def state(self): return self.e.u32(self.this + 0x23c)

    def block(self):
        self.blk += 1
        cr = self.cr; e = self.e
        e.w32(cr.buf + 4, self.n)
        e.call(0x1b8aec, self.chain, cr.buf, cr.midibuf)
        p = cr.phm
        return dict(k=self.blk, start=rd_d(e, p + 0xa8), end=rd_d(e, p + 0x138), L=rd_d(e, p + 0x1c8), cells=self.cells(),
                    state=self.state())


# ============================================================================================================== runs
def mk_pattern(key, N, tracks):
    """every step of the given tracks programmed (header step = idx), type 15 / 11 alternating by track."""
    return {(t, i): (i, 15 if t % 2 == 0 else 11, EMPTY) for t in tracks for i in range(N)}


PATS = {(0, 0): (8, mk_pattern((0, 0), 8, (0, 2))), (0, 1): (12, mk_pattern((0, 1), 12, (1, 3))),
        (1, 0): (5, mk_pattern((1, 0), 5, (4, 6))), (1, 3): (16, mk_pattern((1, 3), 16, (5,))),
        (0, 5): (40, mk_pattern((0, 5), 40, (8,))), (1, 7): (64, mk_pattern((1, 7), 64, (9,)))}


def compare_block(rb, mb):
    """bit-exact comparison of one block: head-0 start/end/L, cells."""
    return (d2u(rb["start"]) == d2u(mb["start"]) and d2u(rb["end"]) == d2u(mb["end"]) and d2u(rb["L"]) == d2u(mb["L"])
            and tuple(rb["cells"]) == tuple(mb["cells"]))


def model_events(mb):
    return [(mb["k"], key, t, idx, stp, typ, off) for (key, t, idx, stp, typ, off) in mb["events"]]


def run_session(args):
    """One rig + one model, the same schedule. sched: list of (block_index, op, args) applied before that block."""
    tempo, unit, sched, nblocks, arrangement, play_arr, variant = args
    rig = SwitchRig(tempo, PATS, unit=unit, arrangement=arrangement, play_arr=play_arr)
    mod = PS.SwitchModel(tempo=tempo, patterns=PATS, unit=unit, arrangement=arrangement, play_arr=bool(play_arr))
    if variant: apply_variant(mod, variant)
    info = dict(unit_cell=rig.unit_cell(), listeners=[hex(x) for x in rig.phm_listeners()],
                expect_listeners=[hex(rig.ss + 0x80), hex(rig.sync)], seq_1888_ctor=hex(rig.seq_1888_ctor))
    ops = {}
    for (b, op, a) in sched: ops.setdefault(b, []).append((op, a))
    bad_blocks, rev, mev, rblocks, mblocks = [], [], [], [], []
    for k in range(nblocks):
        for op, a in ops.get(k, []):
            if op == "start": rig.start(); mod.start()
            elif op == "stop": rig.stop(); mod.stop()
            elif op == "req": rig.request(*a); mod.slot9(*a)
            elif op == "jump": rig.jump(a); mod.ss_jump = a
            elif op == "unit": rig.set_unit(a); mod.set_unit(a)
        rb = rig.block(); mb = mod.block()
        rblocks.append((rb["k"], rb["cells"], rb["start"], rb["end"]))
        mblocks.append((mb["k"], mb["cells"], mb["start"], mb["end"]))
        if not compare_block(rb, mb): bad_blocks.append((k, rb, {x: mb[x] for x in ("start", "end", "L", "cells")}))
        mev.extend(model_events(mb))
    rev = [tuple(x) for x in rig.disp]
    ev_ok = rev == mev
    first_bad = None
    if not ev_ok:
        for i, (a, b) in enumerate(zip(rev, mev)):
            if a != b: first_bad = (i, a, b); break
        if first_bad is None: first_bad = (min(len(rev), len(mev)), rev[len(mev):len(mev) + 2], mev[len(rev):len(rev) + 2])
    return dict(tempo=tempo, unit=unit, variant=variant, nblocks=nblocks, info=info, bad_blocks=len(bad_blocks),
                first_bad_block=str(bad_blocks[0]) if bad_blocks else None, events_real=len(rev), events_model=len(mev),
                events_equal=ev_ok, first_bad_event=str(first_bad), rev=rev, rblocks=rblocks, sw_hits=rig.sw_hits,
                sel_hits=rig.sel_hits, model_log=[x for x in mod.log if x[1] != "step16"], a4=rig.a4calls,
                cells_end=rig.cells(), mev=mev, mblocks=mblocks, notes=rig.notes,
                model_switches=[(x[0], x[2], x[3]) for x in mod.log if x[1] == "switch"],
                real_switches=[(h[0], (h[1], h[2]), (h[3], h[4])) for h in rig.sw_hits])


def apply_variant(mod, v):
    """E3 alternative models (each differs from the code reading in one rule)."""
    if v == "keep_head":                 # switch does not reset head 0 (no PHM s4 call)
        ph = mod.ch.phm; orig = ph.set_end
        def blk(orig_block=mod.block):
            f = mod.flag
            if f: ph.set_end = lambda i, v_: None
            try: return orig_block()
            finally: ph.set_end = orig
        mod.block = blk
    elif v == "ignore_unit":             # quantise setting ignored: always pattern start (idx 0)
        mod.sync.unit = 3; mod.set_unit = lambda u: None
    elif v == "bar_is_pattern":          # 'bar' tested as pattern start (idx == 0) instead of idx % 16 == 0
        mod.sync.unit = 3 if mod.sync.unit == 2 else mod.sync.unit
    elif v == "release_next_block":      # latch consumed one block later
        orig_poll = mod.poll; held = {"v": 0}
        def poll():
            sy = mod.sync; l = sy.latch; sy.latch = held["v"]; held["v"] = l
            orig_poll()
        mod.poll = poll


def sc3_schedule(tempo, unit, seed, nreq=22, keys=None, maxsteps=16):
    """start, warm-up, then nreq requests at random positions; each waits for the previous switch plus a random gap; 2 of them
    are unquantised (slot 9 bool 0). Targets cycle through 4 (scene, pattern) keys (pattern-only and scene changes)."""
    r = random.Random(seed)
    keys = keys or [(0, 1), (1, 0), (0, 0), (1, 3), (0, 1), (0, 0), (1, 0), (1, 3)]
    bpq = 64.0 * tempo / (60.0 * 44100.0)                   # QN per block
    loop_blocks = int(maxsteps * 0.25 / bpq) + 2            # longest pattern
    sched = [(0, "start", None)]
    b = 5 + r.randrange(200)
    unq = set(r.sample(range(nreq), 2))
    for q in range(nreq):
        s, p = keys[q % len(keys)]
        sched.append((b, "req", (s, p, q not in unq)))
        b += loop_blocks + 3 + r.randrange(loop_blocks)     # after the switch (<= one 16-step loop) + random phase
    return sched, b + loop_blocks


def sc4_lists():
    L1 = [(0, 0, 1, 0.0), (0, 1, 2, 0.0), (1, 0, 3, 0.0), (0, 0, 1, 0.0), (1, 3, 1, 0.0), (0, 1, 1, 0.0), (1, 0, 2, 0.0),
          (0, 0, 2, 0.0), (0, 1, 1, 0.0), (1, 0, 1, 0.0)]
    L2 = [((i % 2), (0 if i % 2 else 1) if i % 3 else 0, 1, 0.0) for i in range(24)]
    L3 = [(1, 0, 4, 0.0), (0, 0, 1, 0.0), (1, 0, 1, 0.0), (0, 1, 2, 0.0), (0, 0, 1, 0.0), (1, 0, 1, 0.0)]
    return [L1, L2, L3]


def blocks_for(arr, tempo):
    bpq = 64.0 * tempo / (60.0 * 44100.0)
    qn = sum(PATS[(s, p)][0] * 0.25 * rep for (s, p, rep, _) in arr)
    return int(qn / bpq) + 600


def pool_map(fn, items, jobs):
    if jobs <= 1: return [fn(x) for x in items]
    import multiprocessing as mp
    with mp.get_context("fork").Pool(jobs) as pool:
        return pool.map(fn, items)


def case_table(reqs, switches, events, blocks):
    """Per request: switch block, last old-pattern dispatch, first new-pattern dispatch (block, offset), new step 0 dispatches in the
    switch block and the next block, head range of the block after the switch. switches: [(blk, old, new)]; blocks: [(k, cells, start,
    end)]. The switch hook block index is the block being processed (request-time switches carry the previous block index)."""
    rows = []
    bmap = {b[0]: b for b in blocks}
    for (b, (s, p, q)) in reqs:
        hit = next((h for h in switches if h[0] >= b - 1 and tuple(h[2]) == (s, p)), None)
        if hit is None: rows.append(dict(req_block=b, target=(s, p), quantised=q, switch_block=None)); continue
        kb, old = hit[0], tuple(hit[1])
        olds = [x for x in events if x[1] == old and x[0] <= kb]
        news = [x for x in events if x[1] == (s, p) and x[0] >= kb]
        s0 = [(x[0], x[2], x[6]) for x in news if x[3] == 0 and x[0] in (kb, kb + 1)]
        hs = bmap.get(kb + 1)
        rows.append(dict(req_block=b, target=(s, p), from_=old, quantised=q, switch_block=kb, wait_blocks=kb - b,
                         last_old=olds[-1] if olds else None, first_new=news[0] if news else None, step0=s0,
                         head_after=(hs[2], hs[3]) if hs else None))
    return rows


def stopped_schedule(tempo, seed):
    """requests while stopped (quantised: released at the next poll, Synchronizer +8 = 0), then start / stop cycles."""
    r = random.Random(seed); sched = []; b = 3
    keys = [(0, 1), (1, 0), (0, 0), (1, 3)]
    for c in range(6):
        sched.append((b, "req", keys[c % 4] + (True,))); b += 3 + r.randrange(5)
        sched.append((b, "start", None)); b += 200 + r.randrange(400)
        sched.append((b, "stop", None)); b += 5 + r.randrange(10)
    return sched, b + 20


def quant_rule_check(rows, notes, unit, playing_at):
    """Rule stated over the real step notifications (hook on 0x18c1cc): a quantised request made before block q is released in the
    first block b >= q in which (transport not playing) or unit == 4 or a notification idx with quant_latches(unit, idx) occurs."""
    bad = []
    for x in rows:
        if not x["quantised"] or x["switch_block"] is None: continue
        q = x["req_block"]; b = q
        while True:
            if not playing_at(b) or unit == 4 or any(PS.quant_latches(unit, i) for (k, i, o) in notes if k == b): break
            b += 1
        if b != x["switch_block"]: bad.append((q, b, x["switch_block"]))
    return bad


def e1(R, jobs):
    P("== E1 (SC3) queued / immediate switch timing: real switcher + Synchronizer + SPM processBlock + Sequencer vs pattern_switch.py")
    items = []
    for tempo in (120.0, 93.7):
        for unit in range(5):
            sched, nb = sc3_schedule(tempo, unit, seed=1000 + unit * 7 + int(tempo))
            items.append((tempo, unit, sched, nb, None, 0, None))
    for tempo in (120.0, 93.7):
        sched, nb = stopped_schedule(tempo, 77 + int(tempo))
        items.append((tempo, PS.QUANT_DEFAULT, sched, nb, None, 0, None))
    for tempo in (120.0, 174.0):                            # long patterns (40 / 64 steps) separate 'bar' (unit 2) from 'pattern' (3)
        for unit in (2, 3):
            sched, nb = sc3_schedule(tempo, unit, seed=500 + unit + int(tempo), nreq=10, keys=[(1, 7), (0, 5)], maxsteps=64)
            items.append((tempo, unit, sched, nb, None, 0, None))
    res = pool_map(run_session, items, jobs)
    ncases = nq = ncase_bad = 0; allok, tab, rule_bad, dbl, single = True, [], [], 0, 0
    notify_bad = 0
    for it, r in zip(items, res):
        reqs = [(b, a) for (b, op, a) in it[2] if op == "req"]
        rows = case_table(reqs, r["real_switches"], r["rev"], r["rblocks"])
        mrows = case_table(reqs, r["model_switches"], r["mev"], r["mblocks"])
        ncase_bad += sum(1 for x, y in zip(rows, mrows) if str(x) != str(y))
        tab.append(rows); ncases += len(reqs); nq += sum(1 for x in rows if x["quantised"])
        ok = r["bad_blocks"] == 0 and r["events_equal"] and all(x["switch_block"] is not None for x in rows)
        allok &= ok
        # playing state per block from the schedule
        starts = sorted([b for (b, op, a) in it[2] if op == "start"]); stops = sorted([b for (b, op, a) in it[2] if op == "stop"])
        def playing_at(k, starts=starts, stops=stops):
            ls = max([b for b in starts if b <= k], default=None); lt = max([b for b in stops if b <= k], default=None)
            return ls is not None and (lt is None or ls > lt)
        rb = quant_rule_check(rows, r["notes"], it[1], playing_at); rule_bad += rb
        # PHM notify law on the real data: idx = trunc(4 * fmod(start + L, len_prev)), offset = clamp(trunc((1 - fmod(e, .25)/L)*64))
        blk = {x[0]: x for x in r["rblocks"]}
        for x in rows:
            if x.get("step0"):
                ks = sorted({k for (k, t, o) in x["step0"]})
                if ks == [x["switch_block"], x["switch_block"] + 1]: dbl += 1
                elif len(ks) == 1: single += 1
        waits = [x["wait_blocks"] for x in rows if x["quantised"]]
        P("  tempo %6.2f unit %d %-7s: %6d blocks, %2d requests, %4d dispatches real / %4d model, bad blocks %d, events equal %s; "
          "queued waits %d..%d blocks; PHM listeners as HTAS %s" % (it[0], it[1], PS.QUANT_FRACTIONS[it[1]], r["nblocks"], len(reqs),
                r["events_real"], r["events_model"], r["bad_blocks"], r["events_equal"], min(waits), max(waits),
                r["info"]["listeners"] == r["info"]["expect_listeners"]))
        if not ok: P("    first bad block %s / first bad event %s" % (r["first_bad_block"], r["first_bad_event"]))
    check(allok and ncases >= 200, "E1: %d switch requests (%d quantised; 2 tempos x 5 quantise settings + 2 stopped-transport sessions), "
          "every block's head-0 start/end/L and cells and every dispatch bit-identical to the model" % (ncases, nq))
    check(ncase_bad == 0, "E1: per-case metrics (switch block, last old dispatch, first new dispatch block/offset, step-0 dispatches, head "
          "after) computed from the model = from the real run in all %d cases (%d differ)" % (ncases, ncase_bad))
    check(not rule_bad, "E1: quantise rule (first block >= request with a qualifying real 16th notification, or stopped, or unit 4) "
          "holds for every quantised request%s" % ((" BAD %s" % rule_bad[:3]) if rule_bad else ""))
    heads = [x["head_after"] for rows in tab for x in rows if x["switch_block"] is not None and x["head_after"]]
    playing_heads = [h for h in heads if h[1] > 0.0]
    check(all(h[0] == 0.0 for h in playing_heads), "E1: in every playing case the block after the switch starts at head 0.0 (%d cases)"
          % len(playing_heads))
    P("  new step 0 dispatched in the switch block AND the next block (double): %d cases; once: %d cases" % (dbl, single))
    R["E1"] = {"sessions": [{k: v for k, v in r.items() if k not in ("rev", "rblocks", "mev", "mblocks", "notes")} for r in res],
               "cases": tab, "double_step0": dbl, "single_step0": single}
    return res, items, tab


def e2(R, jobs):
    P("== E2 (SC4) arrangement advance: real SectionSequencer step listener / selectSection / transport vs the model")
    items = []
    lists = sc4_lists()
    for li, arr in enumerate(lists):
        for tempo in (120.0, 133.33):
            nb = blocks_for(arr, tempo)
            sched = [(0, "start", None)]
            if li == 2:                                     # restart after the end and a deferred jump request
                sched += [(nb, "start", None), (nb + 900, "jump", 4)]
                nb = 2 * nb + 200
            items.append((tempo, PS.QUANT_DEFAULT, sched, nb, arr, 1, None))
    res = pool_map(run_session, items, jobs)
    adv, allok = 0, True
    for it, r in zip(items, res):
        sel = r["sel_hits"]; adv += len(sel)
        ok = r["bad_blocks"] == 0 and r["events_equal"]
        allok &= ok
        ends = [x for x in r["model_log"] if x[1].startswith("arrangement end")]
        P("  list %d (%d sections) tempo %6.2f: %d blocks, selectSection calls %d (real) / %d (model), ends %s, dispatches %d/%d, "
          "bad blocks %d, events equal %s" % (items.index(it) // 2, len(it[4]), it[0], r["nblocks"], len(sel),
                                              len([x for x in r["model_log"] if x[1] == "section"]), [x[0] for x in ends],
                                              r["events_real"], r["events_model"], r["bad_blocks"], r["events_equal"]))
        if not ok: P("    first bad block %s / first bad event %s" % (r["first_bad_block"], r["first_bad_event"]))
    check(allok and adv >= 50, "E2: %d selectSection events over 3 section lists x 2 tempos; every block and dispatch bit-identical" % adv)
    R["E2"] = {"sessions": [{k: v for k, v in r.items() if k not in ("rev", "rblocks")} for r in res]}
    return res, items


def e3(R, items1, items2, jobs):
    P("== E3 alternatives: model variants against the same real runs")
    out = {}
    main = [it for it in items1 if it[2][0][1] == "start"]           # playing sessions (short and long patterns)
    longp = lambda it: any(a and tuple(a[:2]) in ((0, 5), (1, 7)) for (_, op, a) in it[2] if op == "req")
    expect = {"keep_head": lambda it: True,
              "ignore_unit": lambda it: it[1] in (0, 1, 4) or (it[1] == 2 and longp(it)),
              "release_next_block": lambda it: it[1] != 4,
              "bar_is_pattern": lambda it: it[1] == 2 and longp(it)}
    allok = True
    for v, exp_fn in expect.items():
        its = [it[:6] + (v,) for it in main if v != "bar_is_pattern" or it[1] == 2]
        res = pool_map(run_session, its, jobs)
        mism = [bool(r["bad_blocks"] or not r["events_equal"]) for r in res]
        exp = [exp_fn(it) for it in its]
        miss = [(it[0], it[1], longp(it)) for it, m, x in zip(its, mism, exp) if x and not m]
        out[v] = dict(sessions=len(its), mismatching=sum(mism), expected_to_differ=sum(exp), not_refuted_where_expected=miss)
        allok &= not miss
        P("  variant %-20s: %d of %d sessions mismatch the real code (expected to differ: %d; same where expected: %s)"
          % (v, sum(mism), len(its), sum(exp), miss))
    check(allok, "E3: every alternative mismatches every real session in which it predicts differently")
    R["E3"] = out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=os.path.join(HERE, "out", "H010"))
    ap.add_argument("--jobs", type=int, default=max(1, min(8, (os.cpu_count() or 2) - 1)))
    ap.add_argument("--skip", default="")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    im = sp16img.Image(); R = {"target_sha256": sp16img.SHA}
    if "S" not in a.skip: s_static(im, R)
    r1 = i1 = None
    if "1" not in a.skip: r1, i1, _ = e1(R, a.jobs)
    if "2" not in a.skip: e2(R, a.jobs)
    if "3" not in a.skip and i1: e3(R, i1, None, a.jobs)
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
