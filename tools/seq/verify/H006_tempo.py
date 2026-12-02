#!/usr/bin/env python3
"""H006 — tempo source and tempo changes in the 1.60 sequencer (kb/cycles/006.md): where the tempo lives (prj::ProjectData+0x50
'projectBpm'), its setter (ClockManager slot 5 / slot 10, a clamped pending value applied by ClockManager::processBlock), its other
writers (project load/copy/reset, external sync, tap, encoder, audio-input BPM, arrangement section), the Nudger, a bit-exact check of
mid-play tempo changes in the real chain CM -> PHM -> Sequencer, and what the Sequencer (+0x278) and the FX tempo provider see.

Target: target/EP085_Main_R_fw160 (1.60, SHA-256 3d1392a6...5464), read-only. Our own code; firmware bytes are read at run time and
never written to the outputs (outputs hold addresses, offsets, values, counts and instruction text only).

Sections
  S1  static: instruction assertions (ClockManager slots 2-13 / 17, processBlock pending apply + external-sync writes, ctor fields,
      HTAS ctor arguments 5.0 / 60.0 / 220.0; 'projectBpm' descriptor vt 0x8a38f8 load / save / reset (default 1200 x 0.1) / copy /
      debug; ProjectData ctor store; accessor 0x359cf8; SceneData 'bpm' descriptor vt 0x859b78 (+0x30, reset 0.0); ScenePatternManager
      setSceneBpm / getSceneBpm / hasSceneBpm (|bpm| >= DBL_EPSILON) / processBlock notify; TapBPMDetector; tap listener; BPM encoder
      0x1eb898 / 0x1eb998; SceneBpmChange encoder; ISectionSequencer::Listener 0x1a6194; FX getTempo 0x112a48; Nudger slots; the
      Sequencer's +0x278 readers) and census checks (every double store at +0x50 in the project-data code, every ClockManager +0xe0 /
      +0xd0 store, the callers of the UI ClockManager accessor 0x32b958 and the CM slot each uses, Nudger slot references, the
      ScenePatternManager listener-array writers).
  E1  SC1/SC2 emulation on the real objects: ProjectManager-layout blob + real accessor 0x359cf8 + real 'projectBpm' reset/copy slots +
      real ClockManager (H003 ClockRig ctor arguments = HTAS's): setTempo through slot 10 (float) and slot 5 (double) incl. limits and
      out-of-range requests -> pending +0xe0 -> real CM processBlock -> PD+0x50 / +0xd0 / +0xd8 / slots 6/7/11/12; unclamped copy (load
      path); ISectionSequencer::Listener (CM+0x88 slot 2) and its sync-mode guard; the real TapBPMDetector (0x1a3ee0 / 0x1a4240 /
      0x1a4188 with gettimeofday driven by the harness) + the real BpmQuantize tap listener (thunk 0x1ea53c) -> CM; the real BPM encoder
      handler 0x1eb998 (view / encoder / page-state calls stood in) -> 0x1eb898 -> CM slot 10; FX getTempo 0x112a48; vs models
      seq_clock.ClockManagerModel / seq_tempo.
  E2  SC3: the real chain (H004 build_rig, H003 StepRig with the ClockRig replaced by TempoClockRig = tempo on the ProjectData owner
      path) with tempo changes made only through ClockManager slot 10 / slot 5 at planned change points ('between' two steps, the
      loop-end region, the last 16th, on a step), tempo pairs incl. 97.3f / 120.1f, the limits 60 / 220 and clamped requests 40 / 250,
      swing 0 / 23 / 37 / 50 / 100, 13 / 16 / 64 steps, a nudged pattern; every dispatch, block range, candidate stepTime, L, PD+0x50,
      CM+0xd0/+0xd8, Sequencer +0x278, FX tempo and the clock ppq vs models/seq_clock + seq_steps; lag (first block using the new
      tempo, and the alternative 1-block-lag model) and position continuity.
  E3  SC4: Nudger (real slots 3 up / 4 down / 5 release) at mid tempo and at the 60 / 220 limits, and an unclamped ProjectData tempo
      (250 / 30 through the real descriptor copy slot = the load path): what +0x278, CM slots 7/11/12, the FX provider and L report
      in which block, incl. the stopped-state Sequencer L (+0x258 = +0x260 * +0x278); dispatches bit-exact.
Emulation boundary (stand-ins, outside the tempo value path): JUCE debug output / assertion logger (H004 hook_log), gettimeofday (the
tap clock is an input), the encoder-page view object and its state calls 0x3b9dd4 / 0x3b9e98 / 0x3b9e18, the rotary-encoder object's
slot 2, the fine/coarse selector 0x3041fc; plus H003's stand-ins (receivers, metronome, ITrack, group objects, SequencerData blobs).
Run: .venv/bin/python -B harness/H006_tempo.py --out harness/out/H006   [--jobs 8] [--only s1,e1,e2,e3]
"""
import argparse, copy, hashlib, json, math, os, random, re, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
import darwin_ctr_fix                                          # noqa: E402
darwin_ctr_fix.install()
import emu                                                     # noqa: E402
from emu import d2u, u2d, f2u, u2f                             # noqa: E402
from unicorn import arm_const as A                             # noqa: E402
import sp16img                                                 # noqa: E402
from standins import make_emu, fake_obj, rd_d, wr_d, dargs     # noqa: E402
import seq_clock, seq_steps, seq_tempo                         # noqa: E402
import H003_step_time as h3                                    # noqa: E402
import H004_swing as h4                                        # noqa: E402

LOG, FAILS = [], []
EMPTY = seq_steps.EMPTY_LOCK
CM_VT, CM_PB_THUNK = 0x860ebc, 0x1a5e20
PD_BPM_DESC_VT, SD_BPM_DESC_VT = 0x8a38f8, 0x859b78
ACC_TEMPO = 0x359cf8
TAP_CTOR, TAP_ADD, TAP_TAP, TAP_GET = 0x1a3ee0, 0x1a4240, 0x1a4188, 0x1a3f80
BPMQ_LISTENER_VT = 0x86a1e0                    # BpmQuantizePopupWidgetController's TapBPMDetector::Listener sub-vtable (-0x28)
ENC_S18, ENC_STEP, FINE_SEL = 0x1eb998, 0x1eb898, 0x3041fc
VIEW_A, VIEW_B, VIEW_C = 0x3b9dd4, 0x3b9e98, 0x3b9e18
FX_GETTEMPO = 0x112a48
IAS_VT = 0x863f74
NUD_UP, NUD_DOWN, NUD_REL = 3, 4, 5
MAGIC = 0x5e715e28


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
    return struct.unpack("<d", im.data[im.off(va):im.off(va) + 8])[0]


def flt(im, va):
    return struct.unpack("<f", im.data[im.off(va):im.off(va) + 4])[0]


def word_refs(im, val):
    w = struct.pack("<I", val); out = []
    for va, sz, off in im.segs:
        i = im.data.find(w, off, off + sz)
        while i >= 0:
            if (i - off) % 4 == 0: out.append(va + i - off)
            i = im.data.find(w, i + 1, off + sz)
    return out


def text_ins(im, lo=None, hi=None):
    lo = lo or im.sec[".text"][0]; hi = hi or im.sec[".text"][1]
    code = im.data[im.off(lo):im.off(hi)]; out = []
    for o in range(0, len(code), 4):
        for (a, s, mn, op) in im.md.disasm_lite(code[o:o + 4], lo + o):
            out.append((a, mn, op))
    return out


# ============================================================================================================== S1 static
def s1(im, R):
    P("== S1 static: tempo storage, setters, writers, consumers; census")
    assert_ins(im, {
        # ClockManager ctor 0x1a6590: +0x8c link master, +0x90 MIDI master, +0x94 FCG, +0xc0 = ProjectBpmInfo& ([sp]), +0x98 / +0xa0 /
        # +0xa8 = the three doubles, +0xb8 sync mode 0, +0xc8/+0xd0/+0xd8 = 120.0, +0xe0 = 0.0 (pending)
        0x1a65ec: "str r7, [r4, #0x8c]", 0x1a65f4: "str r8, [r4, #0x90]", 0x1a65fc: "str sl, [r4, #0x94]",
        0x1a65cc: "ldr r2, [sp, #0x20]", 0x1a6630: "str r2, [r4, #0xc0]", 0x1a65e8: "strd r0, r1, [r4, #0x98]",
        0x1a65f8: "strd r0, r1, [r4, #0xa0]", 0x1a6608: "strd r0, r1, [r4, #0xa8]", 0x1a661c: "movt r1, #0x405e",
        0x1a6624: "strd r0, r1, [r4, #0xc8]", 0x1a6628: "strd r0, r1, [r4, #0xd0]", 0x1a662c: "strd r0, r1, [r4, #0xd8]",
        0x1a6640: "strd r0, r1, [r4, #0xe0]",
        # HTAS slot 55: CM(link 0x5265dc result, MIDI sys+0x5fc, FCG sys+0x584, PM+0x3d0, 5.0, 60.0, 220.0) -> sys+0x578
        0x1bcee8: "add r4, r4, #0x3d0", 0x1bcef8: "str r4, [sp]", 0x1bcef4: "movt fp, #0x404e", 0x1bcefc: "strd sl, fp, [sp, #0x10]",
        0x1bcf08: "movt fp, #0x406b", 0x1bcf0c: "strd sl, fp, [sp, #0x18]", 0x1bcf18: "movt fp, #0x4014", 0x1bcf1c: "strd sl, fp, [sp, #8]",
        0x1bcf20: "bl #0x1a6590", 0x1bcf34: "str r5, [r7, #0x578]", 0x1bcf6c: "bl #0x1a6800",
        # Nudger(5.0, 60.0, 220.0) -> sys+0x600 (@0x1bcdb0)
        0x1bcd88: "movt r3, #0x4014", 0x1bcd98: "movt fp, #0x404e", 0x1bcda8: "movt fp, #0x406b", 0x1bcdb0: "bl #0x1a6e84",
        0x1bcdc4: "str r4, [r7, #0x600]",
        # CM slot 5 setTempo(double) 0x1a6a6c / slot 10 setTempo(float) 0x1a6af4: clamp [+0xa0, +0xa8] -> pending +0xe0
        0x1a6a6c: "vldr d16, [r0, #0xa0]", 0x1a6a70: "vmov d17, r2, r3", 0x1a6a74: "vldr d18, [r0, #0xa8]", 0x1a6a80: "bmi #0x1a6a94",
        0x1a6a8c: "vmovle.f64 d16, d17", 0x1a6a90: "vmovgt.f64 d16, d18", 0x1a6a94: "vstr d16, [r0, #0xe0]",
        0x1a6af4: "vmov s15, r1", 0x1a6af8: "vcvt.f64.f32 d17, s15", 0x1a6b0c: "bmi #0x1a6b20", 0x1a6b20: "vstr d16, [r0, #0xe0]",
        # slots 2/3/4 sync mode +0xb8; 6 = *(*(+0xc0)); 7 = +0xd8; 8 = position shift (+0xf0, +0xe8 = 1); 11 = +0xd0; 12 = f32(+0xc8)
        0x1a6a44: "str r1, [r0, #0xb8]", 0x1a6a4c: "ldr r0, [r0, #0xb8]", 0x1a6a9c: "ldr r3, [r0, #0xc0]", 0x1a6aa0: "ldr r3, [r3]",
        0x1a6aa4: "ldrd r0, r1, [r3]", 0x1a6aac: "ldrd r0, r1, [r0, #0xd8]", 0x1a6ab4: "strd r2, r3, [r0, #0xf0]",
        0x1a6abc: "strb r3, [r0, #0xe8]", 0x1a6b28: "ldrd r0, r1, [r0, #0xd0]", 0x1a6b30: "vldr d16, [r0, #0xc8]",
        0x1a6b34: "vcvt.f32.f64 s15, d16",
        # processBlock 0x1a5e28: pending > 0 -> clamp -> *(*(+0xc0)) (0x1a5ffc / 0x1a6024), clear +0xe0; internal path +0xd0 = tempo,
        # Nudger apply -> +0xd8 / +0xc8 -> FCG vt+0x24 (setBpm)
        0x1a5ea8: "vldr d16, [r4, #0xe0]", 0x1a5eb0: "vcmpe.f64 d16, #0", 0x1a5ebc: "bgt #0x1a5fdc", 0x1a5fdc: "vldr d17, [r4, #0xa0]",
        0x1a5fe4: "vldr d18, [r4, #0xa8]", 0x1a5ff0: "bpl #0x1a600c", 0x1a5ffc: "vstr d17, [r3]", 0x1a6004: "strd r2, r3, [r4, #0xe0]",
        0x1a601c: "vmovle.f64 d17, d16", 0x1a6020: "vmovgt.f64 d17, d18", 0x1a6024: "vstr d17, [r3]", 0x1a602c: "strd r2, r3, [r4, #0xe0]",
        0x1a5ec0: "ldr r3, [r1]", 0x1a5ec4: "ldrd r6, r7, [r3]", 0x1a5ed0: "strd r6, r7, [r4, #0xd0]", 0x1a5edc: "bl #0x1a7140",
        0x1a5eec: "strd r2, r3, [r4, #0xd8]", 0x1a5ef0: "strd r2, r3, [r4, #0xc8]", 0x1a5ef8: "ldr r1, [r1, #0x24]",
        # external sync (H016 scope, addresses only): modes 1/2 -> master +0x90, mode 3 -> link +0x8c; master tempo written to PD+0x50
        0x1a5e48: "ldr r3, [r4, #0xb8]", 0x1a5e84: "ldr r0, [r4, #0x90]", 0x1a5f84: "ldr r2, [r4, #0x8c]",
        0x1a6034: "ldrd r8, sb, [r5, #8]", 0x1a6070: "strd r8, sb, [ip]", 0x1a6108: "ldrd r6, r7, [r5, #8]", 0x1a611c: "strd r6, r7, [r3]",
        # ISectionSequencer::Listener (CM+0x88) slot 2 thunk 0x1a618c -> 0x1a6194: float bpm -> slot 5 unless sync mode 1..3
        0x1a618c: "sub r0, r0, #0x88", 0x1a6194: "vmov s15, r2", 0x1a61a0: "sub r2, r2, #1", 0x1a61a4: "cmp r2, #2",
        0x1a61ac: "bls #0x1a61cc", 0x1a61b0: "vcvt.f64.f32 d16, s15", 0x1a61c0: "ldr r1, [r1, #0x14]",
        # 'projectBpm' (ProjectData Function_10, vt 0x8a38f8): load fromVar<double> unclamped, save, reset = static 1200 * 0.1, copy
        0x336ef4: "bl #0x61f840", 0x336ef8: "strd r0, r1, [r5, #0x50]", 0x3367c4: "ldrd r2, r3, [r5, #0x50]",
        0x336cec: "bl #0x34e988", 0x336cf0: "bl #0x34e990", 0x336cd4: "strd r2, r3, [r4, #0x50]", 0x336d08: "strd r2, r3, [r4, #0x50]",
        0x34e988: "mov r0, #0x4b0", 0x34e994: "vcvt.f64.s32 d17, s15", 0x34e99c: "vmul.f64 d18, d17, d16",
        0x3358f4: "ldrd r2, r3, [r1, #0x50]", 0x3358fc: "strd r2, r3, [r1, #0x50]", 0x335644: "ldrd r2, r3, [r3, #0x50]",
        0x339dd0: "bl #0x34e988", 0x339dd4: "bl #0x34e990", 0x339aa8: "strd r2, r3, [r4, #0x50]",
        0x359cf8: "add r1, r1, #0x50", 0x3429cc: "bl #0x359cf8",
        # SceneData 'bpm' (Function_1, vt 0x859b78): +0x30 double; reset 0.0; load fromVar<double>; copy
        0x186a38: "mov r2, #0", 0x186a40: "strd r2, r3, [r1, #0x30]", 0x187598: "bl #0x61f840", 0x18759c: "strd r0, r1, [r5, #0x30]",
        0x186bfc: "strd r2, r3, [r1, #0x30]",
        # ScenePatternManager: getSceneBpm 0x188b88 (+0xa0 vt+0x2c != 0 -> 0.0 else scene(+0x98).+0x30); hasSceneBpm 0x188a44 (|bpm| >=
        # eps); setSceneBpm task run 0x1889f8 -> vt+0xdc; processBlock 0x189384 notifies the +0xa4 listeners on a scene switch
        0x188b9c: "ldr r3, [r3, #0x2c]", 0x188bc4: "ldrd r0, r1, [r0, #0x30]", 0x188a4c: "ldr r3, [r3, #0xe0]",
        0x188a64: "vneglt.f64 d16, d16", 0x188a70: "movmi r0, #0", 0x188a74: "movpl r0, #1", 0x188a10: "ldr ip, [ip, #0xdc]",
        # TapBPMDetector: ctor bpm 120.0; tap 0x1a4188 window 60..1500 ms; interval 0x1a3fbc: dev 256 / 167 permille, mean, cap 10
        0x1a3f00: "movt r7, #0x405e", 0x1a3f08: "strd r6, r7, [r0, #8]", 0x1a41d0: "bl #0x639188", 0x1a41f0: "movw r0, #0x5dc",
        0x1a4200: "blt #0x1a421c", 0x1a4204: "cmp r2, #0x3c", 0x1a420c: "bge #0x1a4234", 0x1a4210: "vstr d8, [r4, #0x10]",
        0x1a4004: "cmp r0, #0x100", 0x1a400c: "bge #0x1a4044", 0x1a4040: "bls #0x1a40d8", 0x1a4100: "bl #0x11254",
        0x1a4120: "vdiv.f64 d16, d16, d17", 0x1a4124: "vstr d16, [r4, #8]", 0x1a4160: "cmp r5, #0xa", 0x1a4164: "addle r5, r5, #1",
        0x1a409c: "vdiv.f64 d16, d16, d17", 0x639198: "bl #0x10aa4", 0x1a3f80: "ldrd r0, r1, [r0, #8]",
        # tap listener 0x1ea544: f32(bpm) clamp [60, 220] -> CM slot 10 (via 0x32b958 = IAudioSystem slot 19 = sys+0x578)
        0x1ea53c: "sub r0, r0, #0x28", 0x1ea550: "ldr r0, [r0, #0x54]", 0x1ea554: "bl #0x1a3f80", 0x1ea560: "vcvt.f32.f64 s16, d16",
        0x1ea56c: "vmovgt.f32 s16, s15", 0x1ea580: "vmovle.f32 s16, s15", 0x1ea588: "bl #0x32b958", 0x1ea594: "ldr r3, [r3, #0x28]",
        0x32b960: "movw r3, #0x4344", 0x32b96c: "ldr r3, [r3, #0x4c]", 0x1b923c: "sub r0, r0, #0x200", 0x1b9244: "ldr r0, [r0, #0x578]",
        # BPM encoder step 0x1eb898 and slot 18 0x1eb998 BPM branch (sync mode 4)
        0x1eb8b8: "ldr r3, [r3, #0x2c]", 0x1eb8c8: "vcvt.f32.f64 s16, d7", 0x1eb904: "bl #0x3041fc", 0x1eb920: "vadd.f32 s16, s15, s16",
        0x1eb928: "vmla.f32 s15, s16, s14", 0x1eb92c: "vcvt.s32.f32 s15, s15", 0x1eb934: "vdiv.f32 s15, s15, s14", 0x1eb93c: "ble #0x1eb978",
        0x1eb940: "bl #0x11644", 0x1eb978: "bl #0x1117c", 0x1eb954: "vldr s15, [pc, #0x30]", 0x1eb958: "vmla.f32 s16, s14, s15",
        0x1eba38: "cmp r0, #4", 0x1ebb10: "bl #0x1eb898", 0x1ebb3c: "ldr r3, [r3, #0x28]",
        # SceneBpmChange encoder 0x1e6fe8: -1 = none; coarse floor/ceil (double); fine + f32(0.1 * delta); clamp [60, 220] -> 0x3ac42c
        0x1e70f0: "bl #0x10e1c", 0x1e714c: "bl #0x10c84", 0x1e713c: "vmul.f32 s15, s14, s15", 0x1e712c: "b #0x3ac42c",
        # FX tempo provider: FxProcessorBase_getTempo = max(f32(+0x94 vt+0x1c()), 0.5); +0x94 = sys+0x578 (E-F156/E-F183)
        0x112a48: "ldr r0, [r0, #0x94]", 0x112a54: "ldr r3, [r3, #0x1c]", 0x112a64: "vcvt.f32.f64 s14, d16", 0x112a70: "vmovmi r0, s15",
        # Sequencer: +0x278 = CM vt+0x2c (slot 11) every block; readers: stopped L 0x1913b0, processStep not-playing 0x19453c, realtime
        0x19135c: "str r0, [r4, #0x278]", 0x1913b0: "vldr d16, [r4, #0x278]", 0x19453c: "vldr d16, [r5, #0x278]",
        0x190954: "vldr d16, [r4, #0x278]",
        # Nudger: slots 3 up (+0x20 = 1), 4 down (-1), 5 release (0), 6 isNudging; apply 0x1a7140
        0x1a6db8: "str r2, [r0, #0x20]", 0x1a6c60: "str r2, [r0, #0x20]", 0x1a6e28: "str r2, [r0, #0x20]", 0x1a6c30: "ldr r0, [r0, #0x20]",
        0x1a71b0: "vadd.f64 d8, d8, d16", 0x1a71bc: "vsub.f64 d8, d8, d16",
    }, "S1 ClockManager / projectBpm / SceneData bpm / scene manager / tap / encoders / FX provider / Sequencer readers / Nudger")
    consts = {"pd_default_mul_0x34e9a8": dbl(im, 0x34e9a8), "scene_eps_0x188a80": dbl(im, 0x188a80),
              "tap_1000_0x1a4170": dbl(im, 0x1a4170), "tap_167_0x1a4178": dbl(im, 0x1a4178), "tap_60000_0x1a4180": dbl(im, 0x1a4180),
              "tap_clamp_hi_0x1ea5a4": flt(im, 0x1ea5a4), "tap_clamp_lo_0x1ea5a8": flt(im, 0x1ea5a8),
              "enc_hi_0x1eb984": flt(im, 0x1eb984), "enc_lo_0x1eb988": flt(im, 0x1eb988), "enc_fine_0x1eb98c": flt(im, 0x1eb98c),
              "enc2_hi_0x1ebb5c": flt(im, 0x1ebb5c), "enc2_lo_0x1ebb60": flt(im, 0x1ebb60),
              "scene_enc_lo_0x1e7160": dbl(im, 0x1e7160), "scene_enc_hi_0x1e7168": dbl(im, 0x1e7168),
              "scene_enc_fine_0x1e7170": flt(im, 0x1e7170), "scene_enc_eps_0x1e7158": dbl(im, 0x1e7158)}
    P("  constants %s" % consts)
    check(consts["pd_default_mul_0x34e9a8"] == 0.1 and consts["scene_eps_0x188a80"] == 2.220446049250313e-16 and
          consts["tap_1000_0x1a4170"] == 1000.0 and consts["tap_167_0x1a4178"] == 167.0 and consts["tap_60000_0x1a4180"] == 60000.0 and
          consts["tap_clamp_hi_0x1ea5a4"] == consts["enc_hi_0x1eb984"] == consts["enc2_hi_0x1ebb5c"] == 220.0 and
          consts["tap_clamp_lo_0x1ea5a8"] == consts["enc_lo_0x1eb988"] == consts["enc2_lo_0x1ebb60"] == 60.0 and
          consts["enc_fine_0x1eb98c"] == seq_tempo.F_TENTH and consts["scene_enc_lo_0x1e7160"] == 60.0 and
          consts["scene_enc_hi_0x1e7168"] == 220.0 and consts["scene_enc_fine_0x1e7170"] == seq_tempo.F_TENTH,
          "pool constants: projectBpm default = 1200 x 0.1; scene BPM 'set' iff |bpm| >= DBL_EPSILON; tap 1000 / 167 / 60000; every UI "
          "tempo clamp (tap, encoder x2, scene encoder) is [60, 220]; fine step float 0.1")
    pdvt = [im.u32(PD_BPM_DESC_VT + 4 * k) for k in range(7)]
    sdvt = [im.u32(SD_BPM_DESC_VT + 4 * k) for k in range(7)]
    check(pdvt[2:] == [0x336e4c, 0x336798, 0x336cb4, 0x3358ec, 0x335620] and
          im.cstr(im.u32(im.u32(PD_BPM_DESC_VT - 4) + 4), 80) == "ZN3prj11ProjectDataC1ERKNS_6ConfigEE8Function_10" and
          im.cstr(im.u32(0x336f34), 20) == "projectBpm" and im.cstr(im.u32(0x335690), 20) == "projectBpm = " and
          sdvt[2:] == [0x1874f0, 0x187420, 0x186a34, 0x186bec, 0x186b78] and im.cstr(im.u32(0x1875d8), 8) == "bpm" and
          im.cstr(im.u32(im.u32(SD_BPM_DESC_VT - 4) + 4), 80) == "ZN3prj9SceneDataC1EiRKNS_6ConfigEE8Function_1",
          "descriptor vtables: projectBpm (ProjectData Function_10) slots 2-6 = load 0x336e4c / save 0x336798 / reset 0x336cb4 / copy "
          "0x3358ec / debug 0x335620; SceneData 'bpm' (Function_1) = load 0x1874f0 / save 0x187420 / reset 0x186a34 / copy 0x186bec / "
          "debug 0x186b78")
    cmvt = [im.u32(CM_VT + 4 * k) for k in range(18)]
    check(cmvt[2:15] == [0x1a6a44, 0x1a6a4c, 0x1a6a54, 0x1a6a6c, 0x1a6a9c, 0x1a6aac, 0x1a6ab4, 0x1a6ac4, 0x1a6af4, 0x1a6b28,
                         0x1a6b30, 0x1a6b40, 0x1a5e28] and cmvt[17] == 0x1a6194 and im.u32(0x860fd0) == 0x1a618c and
          im.cstr(im.u32(im.u32(CM_VT - 4) + 4), 20) == "12ClockManager",
          "ClockManager vt 0x860ebc slots 2..14 = setSyncMode / getSyncMode / isSlave / setTempo(double) / getProjectTempo / getClockBpm "
          "/ shiftPosition / getPpq / setTempo(float) / getTempo / getClockBpmF / isInternal / processBlock; CM+0x88 "
          "ISectionSequencer::Listener slot 2 = 0x1a618c")
    # ---- census
    ins = text_ins(im)
    st50 = sorted(a for a, mn, op in ins if 0x330000 <= a < 0x360000 and
                  ((mn.startswith("strd") and re.search(r"\[r\d+, #0x50\]$", op)) or (mn.startswith("vstr") and re.match(r"d\d+, \[r\d+, #0x50\]$", op))))
    check(st50 == [0x3358fc, 0x336cd4, 0x336d08, 0x336ef8, 0x339aa8],
          "census: every double store at +0x50 in the project-data code 0x330000..0x360000 = %s (copy / reset x2 / load / ctor)"
          % [hex(x) for x in st50])
    cm_lo, cm_hi = 0x1a5e08, 0x1a6e84
    ste0 = sorted(a for a, mn, op in ins if cm_lo <= a < cm_hi and re.search(r"(strd|vstr).*\[r\d+, #0xe0\]$", mn + " " + op))
    std0 = sorted(a for a, mn, op in ins if cm_lo <= a < cm_hi and re.search(r"(strd|vstr).*\[r\d+, #0xd0\]$", mn + " " + op))
    ldc0 = sorted(a for a, mn, op in ins if cm_lo <= a < cm_hi and re.search(r"^ldr\w*$", mn) and re.search(r"\[r\d+, #0xc0\]$", op))
    check(ste0 == [0x1a6004, 0x1a602c, 0x1a63d0, 0x1a6640, 0x1a6a94, 0x1a6b20] and std0 == [0x1a5ed0, 0x1a6044, 0x1a6110, 0x1a63b8, 0x1a6628]
          and ldc0 == [0x1a5eb8, 0x1a5fd4, 0x1a5fe0, 0x1a6058, 0x1a6104, 0x1a6a9c],
          "census ClockManager code 0x1a5e08..0x1a6e84: +0xe0 (pending) stores %s (processBlock clears x2, twin ctor 0x1a630c, ctor, slot 5, "
          "slot 10); +0xd0 stores %s (processBlock internal / mode 3 / modes 1-2, twin ctor, ctor); +0xc0 loads %s (processBlock x5, "
          "slot 6)" % ([hex(x) for x in ste0], [hex(x) for x in std0], [hex(x) for x in ldc0]))
    dc = im.direct_calls()
    callers = lambda t: sorted(s for s, tt, k in dc if tt == t)
    refs = {hex(v): [hex(a) for a in word_refs(im, v)] for v in (0x1a6a6c, 0x1a6af4, 0x1a6194, 0x1a618c, 0x1a6d98, 0x1a6c40, 0x1a6e08,
                                                                0x359cf8, 0x1a630c, 0x1a3fbc, 0x1a4188)}
    P("  word refs %s" % refs)
    check(refs["0x1a6a6c"] == ["0x860ed0"] and refs["0x1a6af4"] == ["0x860ee4"] and refs["0x1a618c"] == ["0x860fd0"] and
          callers(0x1a6a6c) == [] and callers(0x1a6af4) == [] and refs["0x1a6d98"] == ["0x8611f4"] and refs["0x1a6c40"] == ["0x8611f8"]
          and refs["0x1a6e08"] == ["0x8611fc"] and callers(0x1a6d98) == callers(0x1a6c40) == callers(0x1a6e08) == [] and
          refs["0x359cf8"] == [] and callers(0x359cf8) == [0x3429cc, 0x3430a4] and callers(0x1a630c) == [] and refs["0x1a630c"] == [] and
          callers(0x1a6590) == [0x1bcf20] and callers(TAP_TAP) == [0x1eacd0, 0x1eb600] and callers(0x1a3fbc) == [0x1a4238],
          "census: CM setTempo slots 5 / 10 and the Nudger's up / down / release slots are reached only through their vtables (no direct "
          "branch, one word each); accessor 0x359cf8 called only from the PM ctor 0x3429cc and the uncalled twin 0x3430a4; CM ctor called "
          "once (HTAS 0x1bcf20), twin ctor 0x1a630c uncalled; TapBPMDetector::tap called from 0x1eacd0 / 0x1eb600")
    # callers of the UI ClockManager accessor 0x32b958 and the CM slot each uses next
    acc = []
    for s in callers(0x32b958):
        vt_off = None
        for i in im.disasm(s + 4, s + 44):
            m = re.match(r"(r\d+), \[(r\d+), #(0x[0-9a-f]+)\]$", i.op_str)
            if i.mnemonic == "ldr" and m and m.group(1) == m.group(2):
                vt_off = int(m.group(3), 16); break
        acc.append((s, vt_off))
    setters = sorted(s for s, v in acc if v in (0x14, 0x28))
    check(setters == [0x1ea588, 0x1ead58, 0x1eb6f8, 0x1ebb30, 0x1ebec4] and all(v == 0x28 for s, v in acc if s in setters) and
          sorted(set(v for s, v in acc)) == [0xc, 0x28, 0x2c, 0x30],
          "census: %d calls of the UI ClockManager accessor 0x32b958; tempo writes (CM slot 10) only at %s = tap listener 0x1ea544, "
          "audio-input BPM 0x1eacd4 / 0x1eb678, encoder 0x1eb998, 0x1ebe88 (unreferenced); other uses read slots 3 / 11 / 12"
          % (len(acc), [hex(s) for s in setters]))
    ias20 = []
    for k, (a, mn, op) in enumerate(ins):
        if mn == "movw" and op.endswith("#0x4344"):
            for j in range(k + 1, min(k + 5, len(ins))):
                if ins[j][1] == "ldr" and re.search(r"\[r\d+, #0x20\]$", ins[j][2]):
                    nxt = [x for x in ins[j + 1:j + 8] if x[1] == "ldr" and re.search(r"\[r\d+, #0x[0-9a-f]+\]$", x[2])]
                    ias20.append((a, nxt[0][2] if nxt else None)); break
    check([a for a, _ in ias20] == [0x1ec0cc, 0x1ec104] and all(n and n.endswith("#0x14]") for _, n in ias20),
          "census: the UI reaches the Nudger (IAudioSystem slot 8 = sys+0x600) only at %s, both calling slot 5 (release); no UI call "
          "of slots 3 / 4 found by this pattern (limit: an INudger* held elsewhere, e.g. [0xf6e2a0]+0x1e0+0x668 set by 0x51e2c0)"
          % [hex(a) for a, _ in ias20])
    spm_ac = sorted(a for a, mn, op in ins if 0x188000 <= a < 0x18b000 and mn.startswith("str") and re.search(r"\[r\d+, #0xac\]$", op))
    spm_a4 = sorted(a for a, mn, op in ins if 0x188000 <= a < 0x18b000 and mn == "add" and re.search(r", #0xa4$", op))
    check(spm_ac == [0x18a1e8, 0x18a424] and spm_a4 == [0x1893cc, 0x189c60, 0x189e98],
          "census ScenePatternManager code 0x188000..0x18b000: the listener array +0xa4 count +0xac is written only by the two ctors %s; "
          "&+0xa4 is taken only by the notifiers %s (processBlock, clearSceneBpm, setSceneBpm) — no add-listener site found"
          % ([hex(x) for x in spm_ac], [hex(x) for x in spm_a4]))
    R["S1"] = {"constants": consts, "pd_desc_vt": [hex(x) for x in pdvt], "sd_desc_vt": [hex(x) for x in sdvt],
               "cm_vt": [hex(x) for x in cmvt], "pd50_stores": [hex(x) for x in st50], "cm_e0_stores": [hex(x) for x in ste0],
               "cm_d0_stores": [hex(x) for x in std0], "cm_c0_loads": [hex(x) for x in ldc0], "word_refs": refs,
               "ui_cm_accessor_calls": [(hex(s), hex(v) if v is not None else None) for s, v in acc],
               "ui_nudger_sites": [(hex(a), n) for a, n in ias20], "spm_ac_stores": [hex(x) for x in spm_ac],
               "spm_a4_adds": [hex(x) for x in spm_a4]}


# ============================================================================================================== rigs
class TempoClockRig(h3.ClockRig):
    """H003 ClockRig with the tempo on the real owner path: a ProjectManager-layout blob (0x400, filled 0xa5), PD = PM+0x198, the real
    'projectBpm' reset slot (0x336cb4) writes the default, the real accessor 0x359cf8 sets PM+0x3d0 = &PD+0x50 (as the PM ctor
    @0x3429cc), and the real ClockManager ctor gets PM+0x3d0 as its ProjectBpmInfo& (as HTAS @0x1bcef8). The initial tempo, if not
    120, is requested through the real ClockManager slot 5 (applied by the first CM processBlock)."""
    def __init__(self, tempo=120.0):
        self.e = e = make_emu()
        self.logs = []; h4.hook_log(e, self.logs)
        self.ticks = 0
        def tick(e_): self.ticks += 1
        self.midi = fake_obj(e, "MIDISYS", {2: tick}, size=0x40)
        self.fcg = e.malloc(0xd8 + 0x40); e.wr(self.fcg, b"\0" * (0xd8 + 0x40))
        e.call(h3.FCG_CTOR, self.fcg, 0, *dargs(120.0), stack_args=(h3.TSIG_44,))
        self.scg = e.u32(self.fcg + 0x24)
        self.phm = e.malloc(0x370 + 0x40); e.wr(self.phm, b"\0" * (0x370 + 0x40))
        e.call(h3.PHM_CTOR, self.phm, self.fcg, self.midi)
        self.nud = e.malloc(0x40); e.wr(self.nud, b"\0" * 0x40)
        e.call(h3.NUDGER_CTOR, self.nud, 0, *dargs(5.0), stack_args=(*dargs(60.0), *dargs(220.0)))
        self.pm = e.malloc(0x400); e.wr(self.pm, b"\xa5" * 0x400)
        self.pd = self.pm + 0x198
        self.desc = e.malloc(0xc); e.w32(self.desc, PD_BPM_DESC_VT); e.w32(self.desc + 4, 1); e.w32(self.desc + 8, self.pd)
        e.vcall(self.desc, 4)                                            # 'projectBpm' reset -> default
        e.call(ACC_TEMPO, self.pm + 0x3d0, self.pd)                      # PM+0x3d0 = &PD+0x50
        self.tempo_pp, self.tempo_cell = self.pm + 0x3d0, self.pd + 0x50
        self.cm = e.malloc(0x178 + 0x40); e.wr(self.cm, b"\0" * (0x178 + 0x40))
        e.call(h3.CM_CTOR, self.cm, 0, 0, self.fcg, stack_args=(self.tempo_pp, 0, *dargs(5.0), *dargs(60.0), *dargs(220.0)))
        e.call(h3.CM_SETUP, self.cm, self.nud, 0)
        self.buf = e.malloc(0x100); e.wr(self.buf, b"\0" * 0x100)
        ch = e.malloc(8 * 4096); e.wr(ch, b"\0" * 8 * 4096)
        e.w32(self.buf, 2); e.w32(self.buf + 0xc, self.buf + 0x14); e.w32(self.buf + 0x14, ch); e.w32(self.buf + 0x18, ch + 4 * 4096)
        self.midibuf = e.malloc(0x40); e.wr(self.midibuf, b"\0" * 0x40)
        self.src = e.malloc(0x100); e.wr(self.src, b"\0" * 0x100)       # a second ProjectData-like source for the copy slot
        self.fx = e.malloc(0x100); e.wr(self.fx, b"\0" * 0x100); e.w32(self.fx + 0x94, self.cm)   # FxProcessorBase-like (+0x94 provider)
        if tempo != 120.0:
            self.set_tempo_d(tempo)

    # --- real setters
    def set_tempo_f(self, v): self.e.vcall(self.cm, 10, f2u(v))                 # CM slot 10 setTempo(float)
    def set_tempo_d(self, v): self.e.vcall(self.cm, 5, 0, *dargs(v))            # CM slot 5 setTempo(double)
    def copy_tempo(self, v):                                                    # 'projectBpm' copy slot 5 (load / copy path, unclamped)
        wr_d(self.e, self.src + 0x50, v); self.e.vcall(self.desc, 5, self.src)
    def nudge(self, m): self.e.vcall(self.nud, {1: NUD_UP, -1: NUD_DOWN, 0: NUD_REL}[m])
    def cm_block(self): self.e.vcall(self.cm + 8, 5, self.buf, self.midibuf)    # CM processBlock (thunk 0x1a5e20)

    # --- reads
    def pd_tempo(self): return rd_d(self.e, self.tempo_cell)
    def cm_d(self, off): return rd_d(self.e, self.cm + off)
    def slot_d(self, k):
        r0, r1 = self.e.vcall(self.cm, k); return u2d((r1 << 32) | r0)
    def slot_f(self, k): return u2f(self.e.vcall(self.cm, k)[0])
    def fx_tempo(self): return u2f(self.e.call(FX_GETTEMPO, self.fx)[0])
    def ppq(self): return rd_d(self.e, self.scg + 0x60)


h3.ClockRig = TempoClockRig        # StepRig / h4.build_rig now build the tempo owner path (module-level, also in spawned workers)


def cm_snapshot(cr):
    return {"pd50": cr.pd_tempo(), "d0": cr.cm_d(0xd0), "d8": cr.cm_d(0xd8), "c8": cr.cm_d(0xc8), "e0": cr.cm_d(0xe0)}


def model_snapshot(cm):
    return {"pd50": cm.tempo, "d0": cm.tempo_copy, "d8": cm.clock_bpm, "c8": cm.clock_bpm, "e0": cm.pending}


def same_bits(a, b):
    return all(d2u(a[k]) == d2u(b[k]) for k in a)


# ============================================================================================================== E1
def tap_rig(cr):
    """Real TapBPMDetector + the real BpmQuantize tap listener sub-object + IAudioSystem (real vtable) -> the rig's ClockManager."""
    e = cr.e
    tap = e.malloc(0x40); e.wr(tap, b"\0" * 0x40); e.call(TAP_CTOR, tap)
    sysb = e.malloc(0x700); e.wr(sysb, b"\0" * 0x700); e.w32(sysb + 0x200, IAS_VT); e.w32(sysb + 0x578, cr.cm)
    hold = e.malloc(0x4400); e.wr(hold, b"\0" * 0x4400); e.w32(hold + 0x4344, sysb + 0x200)
    ctrl = e.malloc(0x100); e.wr(ctrl, b"\0" * 0x100)
    ref = e.malloc(0x10); e.wr(ref, b"\0" * 0x10); e.w32(ref + 4, hold)
    e.wr(ctrl + 0x20, e.rd(ref, 8)); e.w32(ctrl + 0x24, hold)          # ctrl+0x20 = ControllerDataReferrer {vptr?, holder}
    e.w32(ctrl + 0x28, BPMQ_LISTENER_VT); e.w32(ctrl + 0x54, tap)
    e.call(TAP_ADD, tap, ctrl + 0x28)                                   # TapBPMDetector add listener 0x1a4240
    return tap, ctrl, sysb, hold


def e1(R):
    P("== E1 SC1/SC2: real owner path, setters, pending apply, load/copy, section listener, tap, encoder, FX provider")
    out = {}
    cr = TempoClockRig()
    e = cr.e
    out["default"] = cr.pd_tempo(); out["pm3d0"] = hex(e.u32(cr.pm + 0x3d0)); out["cm_c0"] = hex(e.u32(cr.cm + 0xc0))
    nb = [hex(e.u32(cr.pd + 0x4c)), hex(e.u32(cr.pd + 0x58))]
    check(out["default"] == 120.0 and d2u(out["default"]) == d2u(1200 * 0.1) and e.u32(cr.pm + 0x3d0) == cr.pd + 0x50 and
          e.u32(cr.cm + 0xc0) == cr.pm + 0x3d0 and nb == ["0xa5a5a5a5", "0xa5a5a5a5"] and cr.cm_d(0xa0) == 60.0 and
          cr.cm_d(0xa8) == 220.0 and cr.cm_d(0x98) == 5.0 and e.u32(cr.cm + 0xb8) == 4,
          "real 'projectBpm' reset writes 120.0 (= 1200 x 0.1) to PD+0x50 only; PM+0x3d0 = &PD+0x50 (accessor); CM+0xc0 = PM+0x3d0; "
          "CM+0xa0/+0xa8/+0x98 = 60 / 220 / 5; sync mode 4")
    m = seq_clock.ClockManagerModel(seq_clock.FlexClock())
    rows, bad = [], 0
    reqs = [40.0, 59.99, 60.0, 60.5, 61.3, 93.7, 97.3, 120.0, 120.1, 133.33, 174.0, 219.9, 220.0, 220.01, 250.0, 1e9, 0.0, -5.0,
            123.456789, 87.65]
    for path in ("s10", "s5"):
        for v in reqs:
            (cr.set_tempo_f if path == "s10" else cr.set_tempo_d)(v)
            (m.set_tempo_f32 if path == "s10" else m.set_tempo)(v)
            pend_r, pend_m = cr.cm_d(0xe0), m.pending
            pd_before, m_pd_before = cr.pd_tempo(), m.tempo
            cr.cm_block(); m.process()
            a, b = cm_snapshot(cr), model_snapshot(m)
            sl = {"s6": cr.slot_d(6), "s7": cr.slot_d(7), "s11": cr.slot_d(11), "s12": cr.slot_f(12), "fx": cr.fx_tempo()}
            ok = (d2u(pend_r) == d2u(pend_m) and same_bits(a, b) and d2u(pd_before) == d2u(m_pd_before) and
                  d2u(sl["s6"]) == d2u(b["pd50"]) and d2u(sl["s7"]) == d2u(b["d8"]) and d2u(sl["s11"]) == d2u(b["d0"]) and
                  f2u(sl["s12"]) == f2u(seq_clock.f32(b["c8"])) and f2u(sl["fx"]) == f2u(seq_tempo.fx_tempo(b["d8"])))
            bad += 0 if ok else 1
            rows.append({"path": path, "request": v, "pending": pend_r, "pd_before_block": pd_before, "after": a, "slots": sl, "ok": ok})
    for r in rows[:4] + rows[13:16] + rows[20:24]:
        P("  %-3s req %-10r pending %-22r -> PD+0x50 %-22r +0xd0 %-22r +0xd8 %r" % (r["path"], r["request"], r["pending"],
                                                                                    r["after"]["pd50"], r["after"]["d0"], r["after"]["d8"]))
    check(bad == 0, "setTempo slot 10 (float) / slot 5 (double): %d requests each -> pending +0xe0 = clamp(f32(v) or v, 60, 220) "
          "(0 and negatives -> 60, 1e9 -> 220), PD+0x50 unchanged until the next CM processBlock, which writes it, clears +0xe0, "
          "sets +0xd0 = PD+0x50 and +0xd8 = +0xc8 = Nudger(PD); slots 6/7/11/12 and the FX provider read back; %d mismatches vs "
          "seq_clock.ClockManagerModel" % (len(reqs), bad))
    f97 = [r for r in rows if r["path"] == "s10" and r["request"] == 97.3][0]["after"]["pd50"]
    out["s10_97.3"] = f97; out["s10_120.1"] = [r for r in rows if r["path"] == "s10" and r["request"] == 120.1][0]["after"]["pd50"]
    check(f97 == float(struct.unpack("<f", struct.pack("<f", 97.3))[0]) and f97 != 97.3,
          "slot 10 stores the float-rounded tempo: request 97.3 -> PD+0x50 = %r, 120.1 -> %r (float32 resolution, not 0.1-BPM steps)"
          % (f97, out["s10_120.1"]))
    # two requests between blocks: the last one wins; pending is applied once
    cr.set_tempo_d(100.0); cr.set_tempo_d(150.0); cr.cm_block()
    two = (cr.pd_tempo(), cr.cm_d(0xe0)); cr.cm_block(); two2 = cr.pd_tempo()
    check(two == (150.0, 0.0) and two2 == 150.0, "two setTempo calls before one block: the last (150) is applied, pending cleared")
    # load / copy path: unclamped
    lrows = []
    for v in (250.0, 30.0, 0.0, 120.0):
        cr.copy_tempo(v); pd_c = cr.pd_tempo(); cr.cm_block()
        lrows.append({"copy": v, "pd50": pd_c, "d0": cr.cm_d(0xd0), "d8": cr.cm_d(0xd8), "s11": cr.slot_d(11), "s7": cr.slot_d(7),
                      "fx": cr.fx_tempo()})
    P("  copy path rows %s" % lrows)
    check([(r["pd50"], r["d0"], r["s11"], r["d8"], r["fx"]) for r in lrows] ==
          [(250.0, 250.0, 250.0, 220.0, 220.0), (30.0, 30.0, 30.0, 60.0, 60.0), (0.0, 0.0, 0.0, 60.0, 60.0), (120.0, 120.0, 120.0, 120.0, 120.0)],
          "the 'projectBpm' copy slot (same store form as load 0x336ef8) writes PD+0x50 unclamped: 250 / 30 / 0 reach CM+0xd0 and slot 11 "
          "(Sequencer +0x278) unchanged, while +0xd8 (slot 7, clock, FX) is clamped to 220 / 60 / 60 by the Nudger")
    out["copy_rows"] = lrows
    # ISectionSequencer::Listener (CM+0x88 slot 2): float bpm -> slot 5 unless sync mode 1..3
    srows = []
    for mode in (4, 0, 1, 2, 3):
        e.vcall(cr.cm, 2, mode)
        wr_d(e, cr.cm + 0xe0, 0.0)
        e.vcall(cr.cm + 0x88, 2, 7, f2u(130.7))
        srows.append((mode, cr.cm_d(0xe0)))
    e.vcall(cr.cm, 2, 4); wr_d(e, cr.cm + 0xe0, 0.0)
    P("  section listener (mode, pending) %s" % srows)
    f1307 = seq_clock.f32(130.7)
    check(srows == [(4, f1307), (0, f1307), (1, 0.0), (2, 0.0), (3, 0.0)],
          "ISectionSequencer::Listener 0x1a6194 (arrangement section fixed BPM): pending = (double)(float)130.7 via slot 5 in modes 4 / 0; "
          "ignored in sync modes 1 / 2 / 3")
    out["section"] = srows
    # ---- tap
    now = [0]
    def gtod(e_):
        ms = now[0]; e_.wr(e_.r(0), struct.pack("<ii", ms // 1000, (ms % 1000) * 1000)); e_.setr(0, 0)
    emu.STUBS["gettimeofday"] = (gtod, "H006: harness-controlled wall clock for TapBPMDetector (input)")
    cr2 = TempoClockRig(); e2 = cr2.e
    seqs = {
        "steady_500": [1000 + 500 * k for k in range(14)],
        "steady_517": [1000 + 517 * k for k in range(8)],
        "jitter": [1000, 1497, 2003, 2498, 3010, 3505, 3999, 4507, 5001, 5494],
        "dev_reset_167": [1000, 1500, 2000, 2600, 3200, 3800],         # 600 vs 500: dev 100 < 256 but 20% > 16.7% -> reset
        "dev_256": [1000, 2400, 3800, 5470, 7140],                     # 1400 vs 1670: 270 >= 256 -> reset (16.2% would pass)
        "gap_reset": [1000, 1500, 2000, 3600, 4100, 4600],             # 1600 > 1500 -> reset
        "short_ignored": [1000, 1500, 1540, 2000, 2500],               # 40 ms < 60 ignored (but becomes the new last tap)
        "slow_50": [1000, 2200, 3400, 4600],                           # 1200 ms = 50 BPM -> request clamped 60
        "fast_240": [1000, 1250, 1500, 1750, 2000],                    # 250 ms = 240 BPM -> 220
        "fast_1000": [1000, 1060, 1120, 1180],                         # 60 ms = 1000 BPM -> 220
        "equal_skip": [1000, 1500, 2000, 2500],                        # dev 0 -> no update
    }
    trows, tbad = [], 0
    for name, ts in seqs.items():
        tap, ctrl, sysb, hold = tap_rig(cr2)
        tm = seq_tempo.TapModel()
        for t in ts:
            wr_d(e2, cr2.cm + 0xe0, 0.0)
            now[0] = t
            e2.call(TAP_TAP, tap)
            tm.tap(t)
            got = (rd_d(e2, tap + 8), struct.unpack("<q", e2.rd(tap + 0x18, 8))[0], e2.u32(tap + 0x20), cr2.cm_d(0xe0))
            exp = (tm.bpm, tm.mean, tm.count)
            ok = d2u(got[0]) == d2u(exp[0]) and got[1] == exp[1] and got[2] == exp[2]
            tbad += 0 if ok else 1
            trows.append({"seq": name, "t": t, "bpm": got[0], "mean": got[1], "count": got[2], "pending": got[3], "ok": ok,
                          "notes": len(tm.notes)})
    # pending check: pending is set exactly in the taps where the model notified, with the clamped float request
    pbad = 0; last_notes = {}
    for r in trows:
        k = r["seq"]; prev = last_notes.get(k, 0)
        if r["notes"] > prev:
            want = seq_clock.clamp_tempo(float(seq_tempo.tap_to_request(r["bpm"])))
            pbad += 0 if d2u(r["pending"]) == d2u(want) else 1
        else:
            pbad += 0 if r["pending"] == 0.0 else 1
        last_notes[k] = r["notes"]
    for name in seqs:
        rr = [r for r in trows if r["seq"] == name]
        P("  tap %-14s bpm %s count %s pending %s" % (name, [round(r["bpm"], 4) for r in rr], [r["count"] for r in rr],
                                                     [round(r["pending"], 4) for r in rr]))
    check(tbad == 0 and pbad == 0 and len(trows) >= 60,
          "TapBPMDetector (real ctor / addListener / tap, gettimeofday = input): %d taps in %d sequences; detector bpm (+8), mean interval "
          "(+0x18) and count (+0x20) == seq_tempo.TapModel (window 60..1500 ms, dev < 256 ms and <= 16.7 %%, running mean truncated to "
          "ms, count cap 11, bpm = 60000 / mean); the real listener sets CM pending = clamp(f32(bpm), 60, 220) exactly on the notifying "
          "taps (%d / %d mismatches)" % (len(trows), len(seqs), tbad, pbad))
    out["tap"] = trows
    # ---- BPM encoder (real slot 18 0x1eb998 -> 0x1eb898 -> CM slot 10)
    cr3 = TempoClockRig(); e3 = cr3.e
    tap, ctrl, sysb, hold = tap_rig(cr3)
    view = e3.malloc(0x40); vvt = e3.malloc(0x40); e3.wr(view, b"\0" * 0x40); e3.wr(vvt, b"\0" * 0x40)
    e3.w32(vvt + 0x10, 4); e3.w32(view, vvt + 0x1c); e3.w32(view + 4, MAGIC)       # [vptr-0xc] = 4 -> magic at view+4 (RBX_EXISTS)
    e3.w32(ctrl + 0x50, view)
    enc = fake_obj(e3, "ENCODER", {2: lambda e_: e_.setr(0, 0)}, size=0x20)
    fine = [0]
    def ret_val(v):
        def f(e_): e_.setr(0, v() if callable(v) else v); h4.ret_now(e_)
        return f
    e3.add_watch(VIEW_A, ret_val(1)); e3.add_watch(VIEW_B, ret_val(1)); e3.add_watch(VIEW_C, ret_val(0))
    e3.add_watch(FINE_SEL, ret_val(lambda: fine[0]))
    erows, ebad = [], 0
    curs = [120.0, seq_clock.f32(120.1), seq_clock.f32(97.3), 60.0, 220.0, 133.33, 61.25, 219.95, 99.96, 100.04, 250.0, 30.0]
    for cur in curs:
        for d in (-10, -3, -1, 1, 2, 10):
            for fn in (0, 1):
                wr_d(e3, cr3.cm + 0xe0, 0.0)
                cr3.copy_tempo(cur); cr3.cm_block()
                fine[0] = fn
                e3.call(ENC_S18, ctrl, enc, d & 0xffffffff)
                got = cr3.cm_d(0xe0)
                want = seq_clock.clamp_tempo(float(seq_tempo.encoder_request(cr3.cm_d(0xd0), d, fn)))
                ok = d2u(got) == d2u(want); ebad += 0 if ok else 1
                erows.append({"cur": cur, "delta": d, "fine": fn, "pending": got, "model": want, "ok": ok})
    for r in erows[:6] + erows[24:30] + [x for x in erows if x["cur"] == 99.96][:6]:
        P("  encoder cur %-20r delta %3d fine %d -> pending %r" % (r["cur"], r["delta"], r["fine"], r["pending"]))
    check(ebad == 0, "BPM encoder (real slot 18 0x1eb998 -> step 0x1eb898 -> CM slot 10; page/view/fine selector stood in): %d cases "
          "(12 current tempos x 6 deltas x coarse/fine) == seq_tempo.encoder_request: coarse = whole BPM (floor for +, ceil for -, of the "
          "0.1-rounded float sum), fine = +-0.1 per detent rounded to 0.1 in float32, clamp [60, 220]; %d mismatches" % (len(erows), ebad))
    out["encoder"] = erows
    R["E1"] = {"setup": out, "rows": rows, "two_requests": two, "copy_rows": lrows}


# ============================================================================================================== E2 / E3 processBlock
def build_rig(tempo, steps, pattern, swing):
    rig = h4.build_rig(tempo, steps, pattern)                  # StepRig on TempoClockRig + real Swing owner
    if swing: rig.owner.set_swing(swing)
    return rig


def apply_op(rig, model, op, v):
    cr, cm = rig.cr, model.ch.cm
    if op == "s10": cr.set_tempo_f(v); cm.set_tempo_f32(v)
    elif op == "s5": cr.set_tempo_d(v); cm.set_tempo(v)
    elif op == "copy": cr.copy_tempo(v); cm.tempo = v
    elif op == "nud": cr.nudge(v); cm.nudger.mode = v
    else: raise ValueError(op)


def model_apply(model, op, v):
    cm = model.ch.cm
    if op == "s10": cm.set_tempo_f32(v)
    elif op == "s5": cm.set_tempo(v)
    elif op == "copy": cm.tempo = v
    elif op == "nud": cm.nudger.mode = v


def make_model(tempo, steps, pat, swing):
    m = seq_steps.SeqStepsModel(tempo=120.0, steps=steps, pattern=pat, swing_amount=seq_steps.clamp_swing(swing))
    m.ch.cm.set_tempo(tempo) if tempo != 120.0 else None       # the rig requests its initial tempo through slot 5 as well
    return m


def plan(tempo0, steps, swing, pat, init_ops, changes, pre, gap):
    """Place each change (kind, op, value) at the first block k >= previous + gap where the playhead position at the time of the change
    (end of block k-1, model) satisfies `kind`."""
    sched = list(init_ops); kinds = {k: "init" for (k, _, _) in init_ops}
    kmin = pre + gap
    L4 = steps * 0.25
    for (kind, op, v) in changes:
        m = make_model(tempo0, steps, pat, swing)
        by = {}
        for (k, o, x) in sched: by.setdefault(k, []).append((o, x))
        prev_end = None; found = None; k = 0
        while found is None and k < 200000:
            if k == pre: m.start()
            if k >= kmin and prev_end is not None and m.playing:
                f = math.fmod(prev_end * 4.0, 1.0); Lq = m.ch.phm.L[0]
                nxt = (math.floor(prev_end * 4.0) + 1) / 4.0
                ok = {"between": 0.35 < f < 0.65,
                      "loopend": L4 - prev_end < 1.5 * Lq,
                      "last16th": L4 - 0.25 + 0.03 < prev_end < L4 - 0.06,
                      "onstep": 0 < nxt - prev_end < 0.5 * Lq}[kind]
                if ok: found = k; break
            for (o, x) in by.get(k, []): model_apply(m, o, x)
            (rng, _, _) = m.block()
            prev_end = rng[1]; k += 1
        sched.append((found, op, v)); kinds[found] = kind; kmin = found + gap
    return sorted(sched, key=lambda x: x[0]), kinds


def run_case(args):
    (tag, tempo0, steps, nblocks, pre, sched, swing, pat_kind, seed, kinds) = args
    t0 = time.time()
    pat = h4.nudged_pattern(steps, seed) if pat_kind == "nudged" else h3.make_pattern(steps)
    rig = build_rig(tempo0, steps, pat, swing)
    model = make_model(tempo0, steps, pat, swing)
    cr, e = rig.cr, rig.e
    by = {}
    for (k, op, v) in sched: by.setdefault(k, []).append((op, v))
    ev_r, ev_m = [], []
    bad = {"range": 0, "cand": 0, "raw": 0, "L": 0, "cm": 0, "seq278": 0, "fx": 0, "ppq": 0, "stopL": 0, "continuity": 0}
    first_bad = {}
    lag, per_block = [], []
    prev_end = None; err = None
    for k in range(nblocks):
        if k == pre:
            rig.start(); model.start()
        clone = None
        if k in by:
            clone = copy.deepcopy(model)
            for (op, v) in by[k]: apply_op(rig, model, op, v)
        nd, ns, nr = len(rig.disp), len(rig.st), len(rig.raw)
        try:
            got = rig.block()
        except emu.EmuAbort as x:
            err = "block %d: %s" % (k, x); break
        rngm, cands, ev = model.block()
        # per-block comparisons
        def mark(key):
            bad[key] += 1; first_bad.setdefault(key, k)
        if any(d2u(a) != d2u(b) for a, b in zip(got[:3], rngm[:3])) or got[3] != rngm[3] or got[4] != rngm[4]: mark("range")
        if rd_d(e, rig.this + 0x258) != (rngm[2] if model.playing else rd_d(e, rig.this + 0x258)): mark("L")
        a, b = cm_snapshot(cr), model_snapshot(model.ch.cm)
        if not same_bits(a, b): mark("cm")
        s278 = rd_d(e, rig.this + 0x278)
        if d2u(s278) != d2u(model.ch.cm.tempo_copy): mark("seq278")
        fx = cr.fx_tempo()
        if f2u(fx) != f2u(seq_tempo.fx_tempo(model.ch.cm.clock_bpm)): mark("fx")
        if d2u(cr.ppq()) != d2u(model.ch.clock.inner.ppq): mark("ppq")
        if not model.playing:
            if d2u(rd_d(e, rig.this + 0x258)) != d2u(rd_d(e, rig.this + 0x260) * s278): mark("stopL")
        elif k > pre and prev_end is not None and d2u(got[0]) != d2u(prev_end) and not (got[1] < got[0] and False):
            mark("continuity")
        sr = [rig.where(sd) + (u,) for (_, sd, u) in rig.st[ns:]]
        sm = [(t, idx, d2u(tt)) for (t, idx, tt) in cands]
        if sr != sm: mark("cand")
        if [r for (_, r) in rig.raw[nr:]] != [raw for (*_, raw) in ev]: mark("raw")
        ev_r += [(k,) + d[1:] for d in rig.disp[nd:]]
        ev_m += [(k, t, stp, typ, off) for (t, stp, typ, off, dd, raw) in ev]
        if clone is not None:
            # the same block without the change (old tempo / nudge state) and with the change one block late
            (r_old, _, ev_old) = clone.block()
            eff = model.playing and k > pre and d2u(clone.ch.cm.clock_bpm) != d2u(model.ch.cm.clock_bpm)
            lag.append({"block": k, "ops": by[k], "pos_at_change": prev_end, "L_new": got[2], "L_old_model": r_old[2],
                        "effective": eff, "kind": kinds.get(k, "random"), "clock_bpm_old": clone.ch.cm.clock_bpm, "clock_bpm_new": model.ch.cm.clock_bpm,
                        "uses_new": d2u(got[2]) == d2u(rngm[2]) and (d2u(got[2]) != d2u(r_old[2]) or by[k][0][0] == "nud"),
                        "start": got[0], "start_old_model": r_old[0], "pd50": a["pd50"], "d0": a["d0"], "d8": a["d8"],
                        "seq278": s278, "fx": fx, "events_in_block": len(ev)})
        per_block.append((k, a["d0"], a["d8"], s278, fx, got[2]))
        prev_end = got[1]
    # alternative: one-block-lag model (every op applied one block later) — how many blocks / events would differ?
    m1 = make_model(tempo0, steps, pat, swing); ev1 = []; L_r = {k: L for (k, _, _, _, _, L) in per_block}; l1_bad = 0
    for k in range(len(per_block)):
        if k == pre: m1.start()
        for (op, v) in by.get(k - 1, []): model_apply(m1, op, v)
        rr, _, e1_ = m1.block()
        if d2u(rr[2]) != d2u(L_r[k]): l1_bad += 1
        ev1 += [(k, t, stp, typ, off) for (t, stp, typ, off, dd, raw) in e1_]
    d1 = sum(1 for x, y in zip(ev1, ev_r) if x != y) + abs(len(ev1) - len(ev_r))
    return {"tag": tag, "tempo0": tempo0, "steps": steps, "swing": swing, "pattern": pat_kind, "sched": sched,
            "blocks": rig.blk + 1, "abort": err, "events_rig": len(ev_r), "events_model": len(ev_m), "ordered_equal": ev_r == ev_m,
            "mismatch_blocks": bad, "first_bad": first_bad, "lag": lag, "lag1_L_mismatch_blocks": l1_bad,
            "lag1_event_diffs": d1, "stepTime_calls": len(rig.st), "logs": cr.logs[:5],
            "digest": hashlib.sha256(repr(ev_r).encode()).hexdigest(), "seconds": round(time.time() - t0, 1)}


def nb_for(steps, loops, tempo_min):
    return h3.qn_blocks(tempo_min, loops * steps * 0.25) + 8


def e2_cases():
    C = []
    pre, gap = 8, 300
    spec = [
        ("c1_t120_s16_a0", 120.0, 16, 0, "plain", None, [],
         [("between", "s10", 97.3), ("loopend", "s10", 120.0), ("onstep", "s5", 133.33), ("last16th", "s10", 60.5)], 5.5, 60.5),
        ("c2_limits_s13_a50", 120.0, 13, 50, "plain", None, [(0, "s10", 40.0)],
         [("between", "s10", 250.0), ("loopend", "s10", 59.0), ("onstep", "s10", 220.0), ("between", "s5", 60.0)], 5.0, 60.0),
        ("c3_t93.7_s16_a100_nudged", 93.7, 16, 100, "nudged", 7, [],
         [("loopend", "s10", 174.0), ("between", "s10", 120.1), ("last16th", "s5", 61.3), ("onstep", "s10", 219.9)], 5.0, 61.3),
        ("c4_t133.33_s64_a37", 133.33, 64, 37, "plain", None, [],
         [("between", "s5", 219.9), ("loopend", "s10", 60.5), ("onstep", "s10", 143.7)], 2.0, 60.5),
        ("c5_t120_s16_a23_random", 120.0, 16, 23, "plain", None, [], None, 6.0, 60.0),
    ]
    for (tag, t0, steps, sw, pk, seed, init, changes, loops, tmin) in spec:
        pat = h4.nudged_pattern(steps, seed) if pk == "nudged" else h3.make_pattern(steps)
        nbk = nb_for(steps, loops, tmin)
        if changes is None:
            rng = random.Random(6006); sched = []
            k = pre + 40
            while k < nbk - 50:
                op = "s10" if rng.random() < 0.7 else "s5"
                sched.append((k, op, round(rng.uniform(50.0, 235.0), rng.choice([0, 1, 2, 3])))); k += rng.randint(25, 160)
        else:
            sched, kinds = plan(t0, steps, sw, pat, init, changes, pre, gap)
            last = max(k for k, _, _ in sched)
            nbk = max(nbk, last + 600)
        C.append((tag, t0, steps, nbk, pre, sched, sw, pk, seed, kinds if changes is not None else {}))
    return C


def e3_cases():
    C = []
    pre, gap = 8, 260
    pat = h3.make_pattern(16)
    ch = [("between", "nud", 1), ("loopend", "nud", 0), ("onstep", "nud", -1), ("between", "nud", 0),
          ("between", "s10", 218.0), ("onstep", "nud", 1), ("loopend", "nud", 0),
          ("between", "s10", 62.0), ("last16th", "nud", -1), ("between", "nud", 0)]
    sched, kinds = plan(120.0, 16, 0, pat, [], ch, pre, gap)
    C.append(("n1_nudger_t120_s16", 120.0, 16, max(k for k, _, _ in sched) + 700, pre, sched, 0, "plain", None, kinds))
    pat13 = h3.make_pattern(13)
    ch2 = [("between", "copy", 30.0), ("loopend", "nud", 1), ("between", "nud", 0), ("onstep", "s10", 120.0)]
    sched2, kinds2 = plan(120.0, 13, 50, pat13, [(0, "copy", 250.0)], ch2, pre, gap)
    C.append(("n2_unclamped_copy_s13_a50", 120.0, 13, max(k for k, _, _ in sched2) + 700, pre, sched2, 50, "plain", None, kinds2))
    sched3 = [(0, "copy", 250.0), (3, "copy", 30.0), (5, "s10", 97.3)]
    C.append(("n3_stopped_raw_tempo", 120.0, 16, 300, 7, sched3, 0, "plain", None, {0: "stopped", 3: "stopped", 5: "stopped"}))
    return C


def pool_map(fn, cases, jobs):
    if jobs <= 1: return [fn(c) for c in cases]
    import multiprocessing as mp
    with mp.get_context("spawn").Pool(jobs) as pool:
        return pool.map(fn, cases, chunksize=1)


def summarize(res, label):
    tot = sum(r["events_rig"] for r in res)
    allok = all(r["abort"] is None and r["ordered_equal"] and all(v == 0 for v in r["mismatch_blocks"].values()) for r in res)
    for r in res:
        P("  %-28s blocks %5d events %5d/%5d equal %s mism %s lag1(L %d, ev %d) %.0fs %s" % (
            r["tag"], r["blocks"], r["events_rig"], r["events_model"], r["ordered_equal"],
            {k: v for k, v in r["mismatch_blocks"].items() if v} or 0, r["lag1_L_mismatch_blocks"], r["lag1_event_diffs"],
            r["seconds"], r["abort"] or ""))
    return tot, allok


def e2(R, jobs):
    P("== E2 SC3: mid-play tempo changes through ClockManager slot 10 / slot 5 in the real chain vs seq_clock + seq_steps")
    cases = e2_cases()
    res = pool_map(run_case, cases, jobs)
    tot, allok = summarize(res, "E2")
    changes = [l for r in res for l in r["lag"]]
    for r in res:
        for l in r["lag"][:6]:
            P("    %-26s %-8s before block %5d %-22s pos %.4f ev %2d L new %.6g / old %.6g uses new %s PD %r +0x278 %r fx %r" % (
                r["tag"], l["kind"], l["block"], l["ops"], l["pos_at_change"] or 0.0, l["events_in_block"], l["L_new"], l["L_old_model"],
                l["uses_new"], l["pd50"], l["seq278"], l["fx"]))
    eff = [l for l in changes if l["effective"]]
    lag0 = all(l["uses_new"] for l in eff) and all(d2u(l["L_new"]) == d2u(l["L_old_model"]) for l in changes if not l["effective"])
    cont = all(r["mismatch_blocks"]["continuity"] == 0 for r in res)
    per_kind = {}
    for l in eff: per_kind[l["kind"]] = per_kind.get(l["kind"], 0) + 1
    P("  effective changes by position kind: %s" % per_kind)
    check(allok and tot >= 3000,
          "SC3: %d cases, %d blocks, %d dispatch events identical in order to seq_steps (with the ClockManagerModel setter); every block "
          "range, candidate stepTime, raw offset, L, PD+0x50 / CM+0xd0 / +0xd8 / +0xc8 / +0xe0, Sequencer +0x278, FX tempo and the "
          "SCG ppq bit-exact" % (len(res), sum(r["blocks"] for r in res), tot))
    check(lag0 and len(eff) >= 12,
          "SC3 lag: all %d effective tempo changes (of %d setter calls; the others were pre-roll or clamped to the running tempo and left "
          "L unchanged) made between blocks k-1 and k are used by block k (L of block k = new-tempo model, != old-tempo model): 0-block "
          "lag through the CM pending cell and the SCG pending bpm" % (len(eff), len(changes)))
    check(all(r["lag1_L_mismatch_blocks"] > 0 for r in res),
          "alternative (1-block lag, change applied one block later) refuted: its L differs from the real code in %s blocks per case"
          % [r["lag1_L_mismatch_blocks"] for r in res])
    check(cont, "SC3 continuity: in every playing block start = previous end bitwise (no position jump at any change); the accumulated "
          "ppq continues (ppq_k = n * bps_new + ppq_{k-1}, bit-exact vs the model)")
    R["E2"] = [{k: v for k, v in r.items() if k != "seconds"} for r in res]      # timings only in the log (deterministic report)


def e3(R, jobs):
    P("== E3 SC4: Nudger and unclamped ProjectData tempo: what +0x278, CM slots, FX and L report, and when")
    res = pool_map(run_case, e3_cases(), jobs)
    tot, allok = summarize(res, "E3")
    for r in res:
        for l in r["lag"]:
            P("    %-26s before block %5d %-18s PD %-20r +0xd0 %-20r +0xd8 %-8r +0x278 %-20r fx %-10r L %.6g (old %.6g)" % (
                r["tag"], l["block"], l["ops"], l["pd50"], l["d0"], l["d8"], l["seq278"], l["fx"], l["L_new"], l["L_old_model"]))
    n1 = [r for r in res if r["tag"].startswith("n1")][0]
    nud = [l for l in n1["lag"] if l["ops"][0][0] == "nud"]
    exp_seen = all((l["d8"] == seq_clock.clamp_tempo(l["d0"] + {1: 5.0, -1: -5.0, 0: 0.0}[l["ops"][0][1]])) and l["seq278"] == l["d0"]
                   and l["fx"] == seq_clock.f32(l["d8"]) for l in nud)
    lim = [l for l in nud if l["d0"] in (218.0, 62.0) and l["ops"][0][1] != 0]
    check(allok and exp_seen and len(nud) >= 8 and {l["d8"] for l in lim} == {220.0, 60.0},
          "SC4 Nudger (real slots 3 / 4 / 5): in the block after the call +0xd8 = clamp(tempo +- 5, 60, 220) drives the clock (L) and the "
          "FX provider (f32), while CM+0xd0 / slot 11 / Sequencer +0x278 keep the un-nudged ProjectData tempo; at 218 + 5 and 62 - 5 the "
          "clock is clamped to 220 / 60; dispatches bit-exact (%d events)" % sum(r["events_rig"] for r in res))
    n2 = [r for r in res if r["tag"].startswith("n2")][0]
    c30 = [l for l in n2["lag"] if l["ops"] == [("copy", 30.0)]]
    check(c30 and c30[0]["seq278"] == 30.0 and c30[0]["d8"] == 60.0 and c30[0]["fx"] == 60.0,
          "SC4 unclamped ProjectData tempo (copy/load path): +0x278 = 30 while clock and FX run at 60")
    n3 = [r for r in res if r["tag"].startswith("n3")][0]
    check(n3["mismatch_blocks"]["stopL"] == 0 and n3["abort"] is None,
          "SC4 stopped state: Sequencer L (+0x258) = +0x260 x +0x278 uses the raw ProjectData tempo (250 / 30 / f32(97.3)) in the "
          "block after the change, bit-exact")
    R["E3"] = [{k: v for k, v in r.items() if k != "seconds"} for r in res]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=os.path.join(HERE, "out", "H006"))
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
