#!/usr/bin/env python3
"""H005 — per-step nudge (lock 10), the per-track default nudge (prj::SequencerData 'offset' +0x2c), the nudge x candidate-window
law, and whether 1.60 has any per-track length / scale / polymeter on the sequencer timing path (kb/cycles/005.md).

Target: target/EP085_Main_R_fw160 (1.60, SHA-256 3d1392a6...5464), read-only. Our own code; firmware bytes are read at run time and
never written to the outputs (outputs hold addresses, offsets, values, counts and instruction text only).

Sections
  S1  static: lock-10 storage (getAsIndex 0x3533bc / setAsIndex 0x351814, 22-bit field, no clamp); prj::SequencerData (RTTI, its 5
      property descriptors and their names/offsets, 'offset' = +0x2c: load 0x36379c (Identifier "offset", unclamped int), save
      0x369e00, reset 0x366800 -> 0x34ff68 = 0, copy 0x361ccc, debug 0x36bca8); ISequenceParameter (Sequencer+0x80, vt 0x85e72c)
      slots 2/3/4/5 = set / get / text / range of track params 10 (offset) / 11 / 12, range 0x34ff50 = juce::Range(-47, 48); the UI
      range dispatcher 0x304554 (case 6 -> 0x34ff50, max = end - 1); the UI step readers 0x2fb874 / 0x2fc740 (lock 10, else track
      default); stepTime's lock-vs-default branch and the SwitchableObject current-object selection; who installs
      Sequencer+0x178+4t (HTAS 0x1bd870 <- ScenePatternDataSet::getTrackDataSet<SequencerData> 0x18329c) and the SwitchableObject
      layout built by the ScenePatternDataSet ctor 0x183504 (+8 = the set's index cell, +0xc = 17 objects, +0x50 = identity map).
      SC3 census: every prj:: property descriptor name/offset in the image; every SequencerData field access in the Sequencer;
      the direct callees of processBlock / collect / stepTime / in-block / delta; the Sequencer's four per-track tables; the
      timing-related strings; the closed-form window (models/seq_steps.window_fires) == collect's candidate_indices for N 4..64.
  E1  SC1 emulation: real 'offset' reset / copy slots, real ISequenceParameter slots 2 (set) / 3 (get) / 5 (range) and the UI range
      dispatcher; real stepTime 0x19401c output after each real set (nudge -47..47 and out-of-range values), priority lock 10 vs
      track default (incl. lock 0 and a written -32768), lock-10 storage round trip at the 22-bit extremes, and per-scene selection
      (17-object SwitchableObject, index cell 0..16 and an out-of-range 17).
  E2  SC2 nudge x window law: the real chain CM -> PHM -> Sequencer with lock-10 sweeps (-47..47 plus storage-only values) and
      track-default sweeps (set through ISequenceParameter slot 2) at 3 tempos (incl. 219.9 > 215.33), lengths 4 / 13 / 16 / 64,
      swing 0 / 37 / 100 (set through setSwing); every dispatch vs models/seq_steps.py AND vs the closed-form rule (rule_predict),
      per (track, step): times reached, times fired; a dedicated case for the high-tempo -47 loss.
  E3  SC3 alternative: per-track SequencerData stepShiftArea (+0x30) and transpose (+0x34) set to different values per track through
      the real descriptor copy slots; dispatch list identical to the baseline and to the model (no per-track timing input).
  E4  SC4 bit-exact: mixed lock-10 and track-default nudges on several tracks, tempos 120 / 133.33 / 174 / 93.7, lengths 4 / 13 / 16
      / 64, swing 0 / 37 / 64 / 100, and two mid-play cases that change track defaults through slot 2 (double fire / drop and the
      first block of effect).
Run: .venv/bin/python -B harness/H005_nudge_track_timing.py --out harness/out/H005   [--jobs 8] [--only s1,e1,e2,e3,e4]
"""
import argparse, bisect, hashlib, json, math, os, random, re, struct, sys, time
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
import darwin_ctr_fix                                          # noqa: E402
darwin_ctr_fix.install()
import emu                                                     # noqa: E402
from emu import d2u, u2d                                       # noqa: E402
import sp16img, rtti                                           # noqa: E402
from standins import rd_d                                      # noqa: E402
import seq_clock, seq_steps                                    # noqa: E402
import H003_step_time as h3                                    # noqa: E402
import H004_swing as h4                                        # noqa: E402

LOG, FAILS = [], []
EMPTY = seq_steps.EMPTY_LOCK
STEP_CTOR, SET_AS_INDEX, GET_AS_INDEX, STEP_TIME = 0x350600, 0x351814, 0x3533bc, 0x19401c
ISP_VT, ISP_RANGE_THUNK, UI_RANGE = 0x85e72c, 0x19e1c0, 0x304554
SD_TI = 0x8ac924
SD_DESC_VT = {"retriggerCount": 0x8ab860, "retriggerSpeed": 0x8ab888, "offset": 0x8ab8b0, "stepShiftArea": 0x8ab8d8,
              "transpose": 0x8ab900}
SO_SD_VT = 0x859d98
SWEEP_UI = list(range(seq_steps.NUDGE_UI_MIN, seq_steps.NUDGE_UI_MAX + 1))
EXTRA = [-2097152, -1000, -96, -90, -84, -78, -72, -66, -60, -54, -48, 48, 54, 60, 66, 72, 78, 84, 90, 96, 1000, 2097151]


def P(s=""):
    print(s, flush=True); LOG.append(s)


def check(ok, msg):
    P(("  PASS " if ok else "  FAIL ") + msg)
    if not ok: FAILS.append(msg)


def assert_ins(im, exp, label):
    bad = [(hex(a), t, h4.ins_at(im, a)) for a, t in sorted(exp.items()) if h4.ins_at(im, a) != t]
    check(not bad, "%s: %d instruction assertions%s" % (label, len(exp), (" BAD %s" % bad) if bad else ""))


def s32(v):
    v &= 0xffffffff
    return v - (1 << 32) if v & 0x80000000 else v


# ============================================================================================================== S1 static
def s1(im, R):
    P("== S1 static: lock 10 storage, prj::SequencerData 'offset', ISequenceParameter, UI range, owner chain, SC3 census")
    assert_ins(im, {
        # getAsIndex(sd, idx): idx 5..8 -> -32768; else word sd+0xc+4*(idx&0x7f), signed 22-bit field bits 8..29
        0x3533bc: "sub r3, r1, #5", 0x3533c0: "cmp r3, #3", 0x3533c4: "movls r3, #0x8000", 0x3533d0: "and r3, r1, #0x7f",
        0x3533dc: "add r3, r0, r3, lsl #2", 0x3533e0: "ldr r3, [r3, #0xc]", 0x3533e4: "sbfx r3, r3, #8, #0x16",
        # setAsIndex(sd, idx, value, vct): idx 10 takes the generic path (bhi 0x3518b4), no range test on the value
        0x351814: "sub ip, r1, #5", 0x351824: "sub ip, r1, #1", 0x351828: "cmp ip, #2", 0x35182c: "bhi #0x3518b4",
        # stepTime: lock 10, empty (-32768) -> SwitchableObject<SequencerData,17> at this+0x178+4*track -> current object +0x2c
        0x1940a0: "mov r1, #0xa", 0x1940a4: "bl #0x3533bc", 0x1940a8: "cmn r0, #0x8000", 0x1940ac: "beq #0x1940c8",
        0x1940c0: "vmla.f64 d8, d17, d16", 0x1940c8: "ldr r3, [r4]", 0x1940cc: "add r3, r3, #0x5e",
        0x1940d0: "ldr r7, [r5, r3, lsl #2]", 0x1940d4: "ldr r3, [r7, #8]", 0x1940d8: "ldr r3, [r3]", 0x1940dc: "cmp r3, #0x10",
        0x1940e0: "bhi #0x1940fc", 0x1940e4: "add r3, r3, #0x14", 0x1940e8: "ldr r3, [r7, r3, lsl #2]",
        0x1940ec: "add r7, r7, r3, lsl #2", 0x1940f0: "ldr r3, [r7, #0xc]", 0x1940f4: "ldr r0, [r3, #0x2c]",
        # 'offset' descriptor (Function_1): reset -> guarded static of 0x34ff68 (= 0) -> +0x2c; load (Identifier "offset") ->
        # 0x355858 fromVar<int> (no clamp); save 0x369e00 reads +0x2c; copy 0x361ccc; debug 0x36bca8
        0x366808: "ldr r4, [r0, #8]", 0x366820: "str r3, [r4, #0x2c]", 0x366838: "bl #0x34ff68", 0x366850: "str r3, [r4, #0x2c]",
        0x34ff68: "mov r0, #0", 0x34ff6c: "bx lr",
        0x3637a8: "ldr r4, [r0, #8]", 0x3637bc: "add r1, r4, #0x2c", 0x3637c8: "b #0x355858", 0x3558b8: "bl #0x61f7c4",
        0x3558bc: "str r0, [r4]", 0x369e20: "add r1, r4, #0x2c", 0x369e2c: "b #0x3557a0",
        0x361cd4: "ldr r2, [r1, #0x2c]", 0x361cd8: "ldr r3, [r0, #8]", 0x361cdc: "str r2, [r3, #0x2c]", 0x36bccc: "ldr r1, [r3, #0x2c]",
        # ISequenceParameter slot 2 (set track param): 10 -> +0x2c, 11 -> +0x24, 12 -> +0x28/+0x2a (index -> fraction); no clamp
        0x19dd7c: "sub r0, r0, #0x80", 0x19dd84: "cmp r2, #0xa", 0x19dd8c: "mov r4, r3", 0x19dd90: "beq #0x19de18",
        0x19de18: "add r1, r1, #0x5e", 0x19de1c: "ldr r5, [r0, r1, lsl #2]", 0x19de28: "cmp r3, #0x10",
        0x19de40: "str r4, [r3, #0x2c]", 0x19de10: "str r4, [r3, #0x24]", 0x19ddd4: "bl #0x34fcc0",
        # slot 3 (get): 10 -> +0x2c, other -> -32768 ; slot 5 (range): 10 -> 0x34ff50, 11 -> 0x34fc7c, 12 -> 0x34fca0
        0x19de9c: "sub r0, r0, #0x80", 0x19df2c: "ldr r0, [r3, #0x2c]", 0x19dec4: "mov r0, #0x8000",
        0x19e1c0: "sub r1, r1, #0x80", 0x19e1cc: "cmp r2, #0xa", 0x19e1e0: "beq #0x19e23c", 0x19e240: "bl #0x34ff50",
        0x19e224: "bl #0x34fc7c", 0x19e208: "bl #0x34fca0", 0x34ff50: "vldr d16, [pc, #8]",
        # UI range dispatcher: id - 1 switch; case 6 -> 0x34ff50, inclusive max = end - 1
        0x304554: "sub r1, r1, #1", 0x304568: "cmp r1, #0x88", 0x304ec8: "bl #0x34ff50", 0x304ecc: "ldr r3, [sp, #0x2c]",
        0x304ed4: "sub r3, r3, #1", 0x304ed8: "b #0x3047ac", 0x3047ac: "str r2, [r4]", 0x3047b0: "str r3, [r5]",
        # UI step readers: track default (ISequenceParameter slot 3, param 10) overridden by lock 10 if not empty
        0x2fb8e0: "mov r2, #0xa", 0x2fb8e8: "ldr r3, [r3, #0xc]", 0x2fb950: "bl #0x3533bc", 0x2fb964: "cmp r0, r5",
        0x2fb968: "movne r8, r0", 0x2fc7b0: "mov r2, #0xa", 0x2fc7b8: "ldr r3, [r3, #0xc]", 0x2fc814: "mov r1, #0xa",
        0x2fc818: "bl #0x3533bc",
        # owner: HTAS slot 55 loop: Sequencer(+0x598)[0x5e + t] = ScenePatternDataSet(+0x590 -> +0x98)::getTrackDataSet<SequencerData>(t)
        0x1bd830: "bl #0x18329c", 0x1bd850: "ldr r3, [r7, #0x598]", 0x1bd858: "add r1, r4, #0x5e", 0x1bd870: "str r8, [r3, r1, lsl #2]",
        0x1bd868: "str r5, [r3, lr, lsl #2]", 0x1bd86c: "str r6, [r3, ip, lsl #2]", 0x1bd874: "str r0, [r3, r2, lsl #2]",
        0x1832c4: "ldr r2, [r0, #0x90]", 0x1832c8: "ldr r2, [r2, r1, lsl #2]",
        # ScenePatternDataSet ctor: this+8 = arg r3 (index cell); SwitchableObject<SequencerData,17>: vptr, +8 = set's cell,
        # 17 object pointers from +0xc (memset 0x44), +0x50.. identity index map 0..16
        0x18351c: "str r3, [r4, #8]", 0x184cdc: "ldr r3, [r4, #8]", 0x184cec: "str r3, [r0, #8]", 0x184cf8: "mov r2, #0x44",
        0x184cfc: "str r3, [r0], #0xc", 0x184d18: "str r2, [r0, #0x50]", 0x184d24: "str r3, [r0, #0x54]",
    }, "S1 lock-10 storage / stepTime default branch / 'offset' descriptor / ISequenceParameter / UI range / owner chain")
    rng = struct.unpack("<ii", struct.pack("<II", im.u32(0x34ff60), im.u32(0x34ff64)))
    r11 = struct.unpack("<ii", struct.pack("<II", im.u32(0x34fc88), im.u32(0x34fc8c)))
    r12 = struct.unpack("<ii", struct.pack("<II", im.u32(0x34fcb0), im.u32(0x34fcb4)))
    check(rng == (-47, 48) and r11 == (1, 65) and r12 == (0, 9),
          "range constants: offset (param 10) 0x34ff60 = %s, retriggerCount (11) 0x34fc88 = %s, retriggerSpeed (12) 0x34fcb0 = %s "
          "(juce::Range start/end, end exclusive: the UI dispatcher subtracts 1; 12's indexToFraction 0x34fcc0 asserts index <= 8)"
          % (rng, r11, r12))
    tab = [im.u32(0x304574 + 4 * k) for k in range(0x89)]
    check(tab[5] == 0x304ec4 and tab[6] == 0x304eac and tab[7] == 0x304e94,
          "UI range dispatcher 0x304554 jump table: case 6 -> 0x304ec4 (0x34ff50, offset), 7 -> 0x304eac (0x34fc7c), 8 -> 0x304e94 "
          "(0x34fca0): the same three range helpers as ISequenceParameter slot 5 for params 10/11/12")
    check(im.cstr(im.u32(0x3637e0 + 8 + 0x30), 20) == "offset" and im.u32(0x3637c0 + 8 + 0x4c) == 0xf62574,
          "'offset' load: Identifier 0xf62574 built from the string \"offset\" (pool 0x363818)")
    check([im.u32(ISP_VT + 4 * k) for k in range(6)][2:] == [0x19dd7c, 0x19de9c, 0x19dfb8, 0x19e1c0] and
          im.u32(ISP_VT - 8) == 0xffffff80,
          "ISequenceParameter vt 0x85e72c (offset-to-top -0x80 in Sequencer) slots 2..5 = 0x19dd7c / 0x19de9c / 0x19dfb8 / 0x19e1c0")
    check(im.cstr(im.u32(0x1832fc + 8 + 0x38), 80) == "RBX_EXISTS (this->switchableSequencerDatas[i_track])" and
          im.u32(0x184cf0 + 8 - 0x9c0) == SO_SD_VT,
          "0x18329c = ScenePatternDataSet::getTrackDataSet<prj::SequencerData>(i_track) (assert text); SwitchableObject vptr 0x859d98 "
          "installed @0x184cfc")
    # SequencerData RTTI and its property descriptors
    Rt = rtti.Rtti(im)
    props = descriptor_census(im, Rt)
    sdp = props.get("SequencerData")
    check(Rt.ti[SD_TI]["name"] == "N3prj13SequencerDataE" and
          sorted((n, o) for _, n, o in sdp) == sorted([("offset", "0x2c"), ("retriggerCount", "0x24"), ("retriggerSpeed", "0x2a"),
                                                       ("stepShiftArea", "0x30"), ("transpose", "0x34")]),
          "prj::SequencerData (typeinfo 0x8ac924) has exactly 5 project properties: %s (retriggerSpeed is the u16 pair +0x28/+0x2a)"
          % sorted((n, o) for _, n, o in sdp))
    for nm, vt in SD_DESC_VT.items():
        g = [x for x in Rt.groups if x[3] == vt]
        check(len(g) == 1 and Rt.ti[g[0][1]]["name"].startswith("ZN3prj13SequencerDataC1ERKNS_6ConfigEE8Function"),
              "descriptor vt %#x (%s): slots %s" % (vt, nm, [hex(x) for x in Rt.slots(vt)]))
    # ---- SC3 census
    allnames = sorted({n for c in props.values() for _, n, _ in c if n})
    timing_words = [n for n in allnames if re.search(r"(?i)length|scale|speed|rate|resolution|step|offset|shift|swing|quant|timing|"
                                                      r"polymeter|triplet|division|bpm|tempo", n)]
    P("  all prj:: property names with a timing-like word: %s" % timing_words)
    R["S1_props"] = {c: v for c, v in sorted(props.items())}
    exp_timing = ["bRetriggerMode", "length", "lengthSample", "loopStartSample", "offset", "padQuantizeUnit", "patternQuantizeUnit",
                  "phaseOffset", "projectBpm", "retriggerSpeed", "scalePosition", "speed", "startSample", "stepShiftArea", "swingRate",
                  "windowOffset", "bpm", "keyShift", "scaleType", "scaleTypeMidi"]
    check(set(timing_words) <= set(exp_timing),
          "every timing-like project property and its owner: ArrangementData.length (section), MidiNoteData.length (MIDI note), "
          "PlaybackData *Sample (sample region), LfoData speed/phaseOffset (LFO), ScaleData/ScaleDataMidi/SliceData windowOffset/"
          "scalePosition / keyShift / scaleType (pitch scale / slice view), ProjectData swingRate / projectBpm / pattern- and padQuantizeUnit, SceneData bpm, "
          "SequencerData offset / retriggerSpeed / stepShiftArea: no per-track step length, step count, step scale or loop length")
    # PatternData has no property descriptors (steps + the single length object +0x24, F016)
    check("PatternData" not in props and "TrackData" in props and
          sorted(n for _, n, _ in props["TrackData"] if n) == sorted(["trackMode", "triggerMode", "instrument", "chokeGroup", "volume",
                                                                      "pan", "soloSetting", "muteSetting", "colourIndex"]),
          "prj::TrackData properties (named ones): %s; PatternData has no descriptor (length object +0x24 + per-track StepData "
          "arrays, F016)" % sorted(n for _, n, _ in props["TrackData"] if n))
    # every SequencerData field access through the +0x178 table in the Sequencer code
    acc = sd_field_census(im)
    R["S1_sd_access"] = acc
    P("  SequencerData accesses via Sequencer+0x178+4t: %s" % acc)
    readers = {a["func"]: a["fields"] for a in acc}
    check(readers.get("0x19401c") == ["ldr 0x2c"] and readers.get("0x19412c") and
          set(f for f in readers["0x19412c"]) <= {"ldr 0x24", "ldr 0x28"} and
          all(not any(x in f for x in ("0x30", "0x34")) for fn, fs in readers.items() if fn in ("0x19401c", "0x19412c")
              for f in fs),
          "timing path reads only offset (+0x2c, stepTime) and retriggerCount/Speed (+0x24/+0x28, processStep); stepShiftArea "
          "(+0x30: 0x196884 slot 100, 0x19e474 set, 0x19e654) and transpose (+0x34: 0x196828 slot 103, 0x19ec8c set) are read only "
          "outside it")
    C = im.direct_calls()
    path = {"processBlock": (0x191218, 0x1923b8), "collect": (0x19386c, 0x193e68), "stepTime": (0x19401c, 0x19412c),
            "inblock": (0x1936dc, 0x1937a0), "delta": (0x1937a0, 0x1937c8)}
    callees = {nm: sorted(set(hex(t) for s, t, k in C if a <= s < b and k == "bl")) for nm, (a, b) in path.items()}
    R["S1_callees"] = callees
    check(callees["stepTime"] == ["0x3533bc", "0x4f782c"] and callees["inblock"] == ["0x100f0"] and callees["delta"] == [] and
          not any(t in callees["collect"] for t in ("0x196884", "0x196828", "0x19e654", "0x18329c", "0x182f54")),
          "direct callees: stepTime %s, in-block %s, delta %s, collect %s (only libc, isProgrammed, assert) — none reads a "
          "per-track length/scale" % (callees["stepTime"], callees["inblock"], callees["delta"], callees["collect"]))
    tabs = {}
    for f in (0x182f54, 0x182ffc, 0x18329c, 0x1833ec):
        for i in im.disasm(f, f + 0xa8):
            m = re.match(r"(\w+), \[pc, #(-?0x[0-9a-f]+|-?\d+)\]", i.op_str)
            if i.mnemonic == "ldr" and m:
                v = im.u32(i.address + 8 + int(m.group(2), 0)); s_ = im.cstr(v, 90) if im.off(v) else None
                if s_ and s_.startswith("RBX_EXISTS"): tabs[hex(f)] = s_; break
    check(tabs == {"0x182f54": "RBX_EXISTS (this->switchablePlaybackDatas[i_track])",
                   "0x182ffc": "RBX_EXISTS (this->switchableAmpEnvelopeDatas[i_track])",
                   "0x18329c": "RBX_EXISTS (this->switchableSequencerDatas[i_track])",
                   "0x1833ec": "RBX_EXISTS (this->switchableMidiDatas[i_track])"},
          "the Sequencer's four per-track tables (HTAS 0x1bd868..0x1bd874): +0xb8 PlaybackData, +0xf8 AmpEnvelopeData, +0x138 "
          "MidiData, +0x178 SequencerData")
    strs = {}
    for pat in (rb"[Pp]olymeter", rb"[Tt]riplet", rb"[Rr]esolution", rb"[Mm]icro[Tt]", rb"[Tt]rack[Ll]ength", rb"[Ss]tep[Ll]ength",
                rb"[Tt]ime[Ss]ig", rb"[Ss]tepScale|[Tt]rackScale|[Tt]imeScale"):
        strs[pat.decode()] = [m.group().decode() for m in re.finditer(rb"[\x20-\x7e]*(?:" + pat + rb")[\x20-\x7e]*", im.data)]
    R["S1_strings"] = strs
    check(strs["[Pp]olymeter"] == [] and strs["[Tt]riplet"] == [] and strs["[Mm]icro[Tt]"] == [] and
          strs["[Tt]rack[Ll]ength"] == [] and strs["[Ss]tep[Ll]ength"] == [] and
          strs["[Tt]ime[Ss]ig"] == ["void SimpleClockGenerator::setTimeSigniture(infra::Fraction<short unsigned int>)"] and
          strs["[Ss]tepScale|[Tt]rackScale|[Tt]imeScale"] == [] and strs["[Rr]esolution"] == ["N4juce19HighResolutionTimerE"],
          "whole-file printable strings: no polymeter / triplet / micro-timing / track- or step-length / step or track scale name; "
          "'resolution' only in juce::HighResolutionTimer; 'time signature' only in SimpleClockGenerator::setTimeSigniture")
    ts_refs = h4.word_refs(im, 0x1a5a04); ts_calls = [hex(s_) for s_, t_, k_ in C if t_ == 0x1a5a04]
    check(ts_refs == [] and ts_calls == [] and h4.ins_at(im, 0x1a5a2c) == "add r0, r0, #0x46",
          "SimpleClockGenerator::setTimeSigniture 0x1a5a04 (pending time signature -> SCG+0x46) has no direct caller and no stored "
          "pointer (%s / %s): the clock's time signature stays the ctor value (FCG built with 0x00040004 = 4/4, H003)" % (ts_calls, ts_refs))
    # closed-form window == collect's candidate set for every N 4..64, i 0..N-1, both halves
    bad = 0
    for N in range(4, 65):
        for i in range(N):
            for f in (0.0, 0.25, 0.4999, 0.5, 0.75):
                cand = set(x for x in seq_steps.candidate_indices(i, f / 4.0, N) if x != -1)
                if cand != {s for s in range(N) if seq_steps.window_fires(s, i, f, N)}: bad += 1
    check(bad == 0, "models/seq_steps.window_fires (k = (s - i) mod N in {N-1, 0, 1} if f < 0.5 else {0, 1, 2}) == the candidate set "
          "of candidate_indices (collect 0x19386c, F010/F014) for all N 4..64, i 0..N-1: %d mismatches" % bad)


def descriptor_census(im, Rt):
    """{class: [(variant, property name, field offset)]} from every prj::<Class>::<Class>(...)::Function_N descriptor vtable (slot 6 =
    debug text 'name = ' then the first object-field load)."""
    res = {}
    for a, t in Rt.ti.items():
        m = re.match(r"ZN3prj(\d+)(\w+?)C[12]E.*E8Function(_\d+)?$", t["name"])
        if not m: continue
        cls = m.group(2)[:int(m.group(1))]
        gs = [g for g in Rt.groups if g[1] == a]
        if not gs: continue
        sl = Rt.slots(gs[0][3])
        if len(sl) < 7: continue
        name = off = None
        for i in im.disasm(sl[6], sl[6] + 0x60):
            mm = re.match(r"(\w+), \[pc, #(-?0x[0-9a-f]+|-?\d+)\]", i.op_str)
            if i.mnemonic == "ldr" and mm and name is None:
                v = im.u32(i.address + 8 + int(mm.group(2), 0)); s_ = im.cstr(v, 60) if v and im.off(v) else None
                if s_ and s_.endswith(" = "): name = s_[:-3]
            mo = re.match(r"\w+, \[r\d, #(0x[0-9a-f]+)\]", i.op_str)
            if name and off is None and i.mnemonic.startswith("ldr") and mo: off = mo.group(1)
            if off is not None: break
        res.setdefault(cls, []).append((m.group(3) or "_", name, off))
    for c in res: res[c].sort(key=lambda x: (x[2] or "", x[1] or ""))
    return res


def sd_field_census(im):
    """Every `add rX, rY, #0x5e` (index into Sequencer+0x178) in 0x18f000..0x1a0000 followed by the SwitchableObject walk; the
    accesses made through the resulting object register (first 3)."""
    out = []
    for i0 in im.disasm(0x18f000, 0x1a0000):
        if i0.mnemonic != "add" or not re.search(r", #0x5e$", i0.op_str): continue
        objreg = None; acc = []
        for i in im.disasm(i0.address, i0.address + 0x90):
            t = "%s %s" % (i.mnemonic, i.op_str)
            m = re.match(r"ldr (\w+), \[(\w+), #0xc\]$", t)
            if m and objreg is None: objreg = m.group(1); continue
            if objreg:
                m2 = re.match(r"(ldr\w*|str\w*) \w+, \[" + objreg + r", #(0x[0-9a-f]+)\]", t)
                if m2: acc.append("%s %s" % (m2.group(1), m2.group(2)))
                if len(acc) >= 2 or i.mnemonic in ("pop", "bx") or (i.mnemonic.startswith("b") and i.mnemonic not in ("bic", "bfi")):
                    break
        f = im.func_of(i0.address)[0]
        e_ = next((x for x in out if x["func"] == hex(f)), None)
        if e_ is None: out.append({"func": hex(f), "sites": [hex(i0.address)], "fields": acc})
        else:
            e_["sites"].append(hex(i0.address)); e_["fields"] = sorted(set(e_["fields"]) | set(acc))
    for x in out: x["fields"] = sorted(set(x["fields"]))
    return out


# ============================================================================================================== rig
class NudgeRig:
    """H004's rig (H003 StepRig + real Swing on the ProjectData owner path) with every track's SequencerData 'offset' reset by the
    real descriptor slot (0x366800) and set only through the real ISequenceParameter slot 2 (thunk 0x19dd7c, Sequencer+0x80)."""
    def __init__(self, tempo, steps, pattern, swing=0, defaults=None):
        self.r = r = h4.build_rig(tempo, steps, pattern, track_nudge={})
        self.e = e = r.e; self.this = r.this
        self.desc = {}
        for t in range(16):
            d = self.sd(t)
            e.wr(d + 0x2c, b"\xa5" * 4)
            for nm in ("offset", "stepShiftArea", "transpose"):
                ds = e.malloc(0xc); e.w32(ds, SD_DESC_VT[nm]); e.w32(ds + 4, 1); e.w32(ds + 8, d)
                self.desc[(t, nm)] = ds
            e.vcall(self.desc[(t, "offset")], 4)                        # real reset -> default
        if swing: r.owner.set_swing(swing)
        for t, v in sorted((defaults or {}).items()):
            self.set_default(t, v)

    def sd(self, t, scene=None):
        e = self.e
        so = e.u32(self.this + 0x178 + 4 * t)
        idx = e.u32(e.u32(so + 8)) if scene is None else scene
        j = e.u32(so + 4 * (0x14 + idx))
        return e.u32(so + 4 * j + 0xc)

    def set_default(self, t, v):
        self.e.vcall(self.this + 0x80, 2, t, 10, v & 0xffffffff)        # ISequenceParameter slot 2 (track, param 10, value)

    def get_default(self, t):
        return s32(self.e.vcall(self.this + 0x80, 3, t, 10)[0])         # slot 3

    def step_time(self, t, step, lock=EMPTY, f2=1, f3=1):
        e = self.e
        sd = getattr(self, "_sd", None) or e.malloc(0x98); self._sd = sd
        e.call(STEP_CTOR, sd, 15); e.wr(sd, struct.pack("<iii", t, step, 15))
        if lock != EMPTY: e.call(SET_AS_INDEX, sd, 10, lock & 0xffffffff, 0)
        r0, r1 = e.call(STEP_TIME, self.this, sd, f2, f3)
        return u2d((r1 << 32) | r0)


# ============================================================================================================== E1 SC1
def e1(R):
    P("== E1 SC1: real 'offset' reset/copy, ISequenceParameter set/get/range, UI range, stepTime after each set, priority, scenes")
    out = {}
    nr = NudgeRig(120.0, 16, {})
    e = nr.e
    dflt = [s32(e.u32(nr.sd(t) + 0x2c)) for t in range(16)]
    nb = [e.rd(nr.sd(t) + 0x24, 8).hex() + e.rd(nr.sd(t) + 0x30, 8).hex() for t in range(2)]
    check(dflt == [0] * 16 and nb == ["00" * 16] * 2,
          "real 'offset' reset (descriptor slot 4 0x366800 -> 0x34ff68) writes 0 to SequencerData+0x2c only, on all 16 tracks")
    rr = {}
    for p in (10, 11, 12, 5):
        ret = e.malloc(8); e.wr(ret, b"\xee" * 8)
        e.call(ISP_RANGE_THUNK, ret, nr.this + 0x80, p)
        rr[p] = struct.unpack("<ii", e.rd(ret, 8))
    ui = {}
    for cid in (6, 7, 8):
        mn = e.malloc(4); mx = e.malloc(4)
        e.call(UI_RANGE, 0, cid, mn, mx)
        ui[cid] = (s32(e.u32(mn)), s32(e.u32(mx)))
    out["isp_range"] = {str(k): v for k, v in rr.items()}; out["ui_range"] = {str(k): v for k, v in ui.items()}
    check(rr[10] == (-47, 48) and rr[11] == (1, 65) and rr[12] == (0, 9) and rr[5] == (0, 0) and
          ui == {6: (-47, 47), 7: (1, 64), 8: (0, 8)},
          "real ISequenceParameter slot 5 range(param): 10 -> %s, 11 -> %s, 12 -> %s, other -> %s; real UI range dispatcher 0x304554 "
          "(min, inclusive max): case 6 -> %s, 7 -> %s, 8 -> %s" % (rr[10], rr[11], rr[12], rr[5], ui[6], ui[7], ui[8]))
    # set through slot 2 -> get (slot 3) -> stepTime == model, for every UI value and storage-only values
    seq_len = rd_d(e, nr.this + 0x230)
    tot = bad = gbad = 0; ex = []
    for amt in (0, 100, 37):
        nr.r.owner.set_swing(amt)
        for v in SWEEP_UI + EXTRA:
            t = (v + 1000) % 16
            nr.set_default(t, v)
            if nr.get_default(t) != v or s32(e.u32(nr.sd(t) + 0x2c)) != v: gbad += 1
            for step in (0, 1, 2, 7, 15, 63):
                for f2, f3 in ((1, 1), (1, 0), (0, 1)):
                    got = nr.step_time(t, step, EMPTY, f2, f3)
                    exp = seq_steps.step_time(step, EMPTY, v, seq_len, amt, bool(f2), bool(f3))
                    tot += 1
                    if d2u(got) != d2u(exp):
                        bad += 1
                        if len(ex) < 4: ex.append((amt, t, v, step, f2, f3, got, exp))
    nr.r.owner.set_swing(0)
    check(gbad == 0 and bad == 0 and tot > 3000,
          "for every value set through the real slot 2 (-47..47 and %s): slot 3 and SequencerData+0x2c read it back unclamped, and "
          "the real stepTime with an empty lock 10 == step_time(step, default = v) bit-exactly in %d calls (swing 0/100/37, flags "
          "(1,1)/(1,0)/(0,1)); 0 mismatches %s" % (EXTRA, tot, ex))
    # priority: lock 10 (any non-empty value, incl. 0) beats the track default; a written -32768 reads back as empty
    pr = []; pbad = 0
    for dv in (-47, 0, 13, 47):
        nr.set_default(4, dv)
        for lk in (EMPTY, -47, -1, 0, 1, 47, 96):
            for step in (0, 3, 8):
                got = nr.step_time(4, step, lk)
                exp = seq_steps.step_time(step, lk, dv, seq_len, 0)
                use = lk if lk != EMPTY else dv
                ok = d2u(got) == d2u(exp) == d2u(seq_steps.step_time(step, use, 999, seq_len, 0))
                pbad += not ok
        pr.append((dv, nr.step_time(4, 3, 0), nr.step_time(4, 3, EMPTY)))
    sd = e.malloc(0x98); e.call(STEP_CTOR, sd, 15); e.call(SET_AS_INDEX, sd, 10, (-32768) & 0xffffffff, 0)
    w_sentinel = s32(e.call(GET_AS_INDEX, sd, 10)[0])
    nr.set_default(4, 13)
    e.call(STEP_CTOR, sd, 15); e.wr(sd, struct.pack("<iii", 4, 3, 15)); e.call(SET_AS_INDEX, sd, 10, (-32768) & 0xffffffff, 0)
    r0, r1 = e.call(STEP_TIME, nr.this, sd, 1, 1); st_sent = u2d((r1 << 32) | r0)
    check(pbad == 0 and pr[2][1] == 0.75 and pr[2][2] == 0.75 + 13 / 192.0 and w_sentinel == -32768 and
          st_sent == seq_steps.step_time(3, EMPTY, 13, seq_len, 0),
          "priority (real stepTime, 84 cases): a non-empty lock 10 is used whatever the track default (lock 0 with default 13: t = "
          "%r), an empty lock uses the default (%r); writing -32768 to lock 10 reads back as the empty sentinel and the default is "
          "used (t = %r)" % (pr[2][1], pr[2][2], st_sent))
    out["priority_rows"] = pr
    # lock-10 storage round trip
    rt = {}
    for v in (-2097152, -2097151, -32769, -32767, -48, -47, -1, 0, 1, 47, 48, 2097151, 2097152, 4194303):
        e.call(STEP_CTOR, sd, 15); e.call(SET_AS_INDEX, sd, 10, v & 0xffffffff, 0)
        rt[v] = s32(e.call(GET_AS_INDEX, sd, 10)[0])
    exp_rt = {v: ((v & 0x3fffff) ^ 0x200000) - 0x200000 for v in rt}
    out["lock10_roundtrip"] = {str(k): v for k, v in rt.items()}
    check(rt == exp_rt and rt[2097152] == -2097152 and rt[4194303] == -1,
          "lock 10 storage = signed 22-bit field (setAsIndex keeps value & 0x3fffff, getAsIndex sbfx): -2097152..2097151 round-trip, "
          "2097152 -> -2097152, 4194303 -> -1 (no clamp, wraps)")
    # copy slot
    src = e.malloc(0x40); e.wr(src, b"\0" * 0x40); e.w32(src + 0x2c, (-31) & 0xffffffff)
    e.vcall(nr.desc[(6, "offset")], 5, src)
    check(nr.get_default(6) == -31 and nr.step_time(6, 2) == seq_steps.step_time(2, EMPTY, -31, seq_len, 0),
          "real 'offset' copy slot 0x361ccc copies +0x2c (-31) and stepTime uses it")
    # per-scene selection: a 17-object SwitchableObject laid out as the ScenePatternDataSet ctor builds it
    so = e.malloc(0xb8); e.wr(so, b"\0" * 0xb8)
    cell = e.malloc(4); e.w32(so, SO_SD_VT); e.w32(so + 8, cell)
    objs = []
    for k in range(17):
        d = e.malloc(0x40); e.wr(d, b"\xa5" * 0x40); objs.append(d)
        e.w32(so + 0xc + 4 * k, d); e.w32(so + 0x50 + 4 * k, k)
        ds = e.malloc(0xc); e.w32(ds, SD_DESC_VT["offset"]); e.w32(ds + 4, 1); e.w32(ds + 8, d); e.vcall(ds, 4)
    e.w32(nr.this + 0x178 + 4 * 3, so)
    vals = {k: 5 * k - 40 for k in range(17)}
    for k in range(17):
        e.w32(cell, k); nr.set_default(3, vals[k])
    sc_bad = 0; rows = []
    for k in list(range(17))[::-1]:
        e.w32(cell, k)
        g = nr.get_default(3); t_ = nr.step_time(3, 5)
        rows.append((k, g, t_))
        if g != vals[k] or t_ != seq_steps.step_time(5, EMPTY, vals[k], seq_len, 0) or s32(e.u32(objs[k] + 0x2c)) != vals[k]: sc_bad += 1
    nl = len(nr.r.owner.logs)
    e.w32(cell, 17); t17 = nr.step_time(3, 5); logs17 = nr.r.owner.logs[nl:]
    out["scene_rows"] = rows; out["scene17"] = (t17, logs17)
    check(sc_bad == 0 and t17 == seq_steps.step_time(5, EMPTY, vals[0], seq_len, 0) and logs17 and "isPositiveAndBelow" in logs17[0],
          "per scene: with the SwitchableObject's index cell = k (0..16) slot 2 writes object k and slot 3 / stepTime read object k "
          "(17 distinct values, 0 mismatches); cell 17 -> assertion '%s' and object 0" % (logs17[0][:60] if logs17 else None))
    # step 0 with a negative nudge plus swing: swing is added after the vaddmi wrap; for an odd step count (len = N/4 has fraction
    # 0.25 / 0.75) the wrapped time len - x (x = |v|/192) gets w = (0.25 - x)/3, so t >= len iff (a/100)(0.25 - x)/3 >= x, i.e.
    # |v| <= 48a/(300 + a); for an even step count w = x/3 and t < len always. Checked on the real stepTime for every UI value.
    s0 = {}; s0bad = 0
    for N in (13, 15, 16, 4):
        rN = NudgeRig(120.0, N, {})
        lnN = rd_d(rN.e, rN.this + 0x230)
        for a_ in (0, 1, 37, 50, 100):
            rN.r.owner.set_swing(a_)
            past = []
            for v in range(-47, 0):
                rN.set_default(0, v)
                t_ = rN.step_time(0, 0)
                if t_ != seq_steps.step_time(0, EMPTY, v, lnN, a_): s0bad += 1
                if t_ >= lnN: past.append(v)
            pred = [v for v in range(-47, 0) if N % 2 == 1 and -v <= 48.0 * a_ / (300.0 + a_)]
            s0["N%d_a%d" % (N, a_)] = past
            if past != pred: s0bad += 1
    out["step0_swing_past_end"] = s0
    check(s0bad == 0 and s0["N13_a100"] == list(range(-12, 0)) and s0["N16_a100"] == [] and s0["N13_a37"] == list(range(-5, 0)),
          "step 0 with a negative nudge and swing (real stepTime, N 13/15/16/4, swing 0/1/37/50/100, v -47..-1): t >= len (the step "
          "can never fire) exactly for odd N and |v| <= 48a/(300+a): %s" % {k: (v[0], v[-1]) if v else None for k, v in s0.items()})
    R["E1"] = out


# ============================================================================================================== rule (SC2)
def rule_predict(tempo, N, pattern, tn, amt, pre, nblocks, n=64):
    """Closed-form nudge x window rule, evaluated per step (inverse of the block loop): for each programmed step compute its time tau
    (stepTime law, F012), find the block of the clock (seq_clock, F008/F009) whose interval [P, P+L) (wrap-aware, P re-wrapped if
    len < P) contains tau; it fires there iff window_fires(s, i(P), fmod(4*E, 1), N). Returns (events, reached-count per step)."""
    ch = seq_clock.Chain(tempo=tempo); ln = float(N) * 0.25
    ch.phm.set_length(0, ln)
    taus = sorted((seq_steps.step_time(stp, lock, tn.get(t, 0), ln, amt), t, stp, typ) for (t, idx), (stp, typ, lock) in pattern.items())
    keys = [x[0] for x in taus]
    ev, reach = [], Counter()
    for k in range(nblocks):
        if k == pre: ch.phm.set_state(0, 1)
        ch.cm.process(); ch.phm.process(n); ch.phm.set_length(0, ln)
        if k < pre: continue
        p = ch.phm
        Pq, E, L, i = p.start[0], p.end[0], p.L[0], p.idx_start
        if ln - Pq < 0: Pq = math.fmod(Pq, ln)
        f = math.fmod(E * 4.0, 1.0)
        hi = Pq + L
        if not ln <= hi:
            sel = taus[bisect.bisect_left(keys, Pq):bisect.bisect_left(keys, hi)]
        else:
            sel = taus[bisect.bisect_left(keys, Pq):bisect.bisect_left(keys, ln)] + \
                  taus[bisect.bisect_left(keys, 0.0):bisect.bisect_left(keys, hi - ln)]
        for (tau, t, s, typ) in sel:
            reach[(t, s)] += 1
            if seq_steps.window_fires(s, i, f, N):
                ev.append((k, t, s, typ, seq_clock.sample_offset(n, seq_clock.delta(Pq, tau, ln), L)))
    return ev, reach, {(t, s): tau for (tau, t, s, typ) in taus}


def d_class(tau, s, N, L):
    """Continuum corollary: d = 4*tau - s (16ths, step 0's wrapped time taken as negative); fires iff -1.5 <= d < 1.5, except within
    4L (one block, in 16ths) of the boundaries -1 (block may start in 16th s-2: lost), +-1.5 (decided at the block end) and 2 / -2."""
    if not (0.0 <= tau < N * 0.25): return "unreachable", None
    d = 4.0 * tau - s
    d = math.fmod(d + N / 2.0, float(N))
    d = (d + N if d < 0 else d) - N / 2.0                    # the window is taken mod N: reduce d into [-N/2, N/2)
    zone = any(abs(d - z) < 4.0 * L + 1e-12 or (z == -1.0 and -1.0 <= d < -1.0 + 4.0 * L) for z in (-2.0, -1.5, -1.0, 1.5, 2.0))
    return ("zone" if zone else ("fires" if -1.5 <= d < 1.5 else "never")), d


# ============================================================================================================== emulation driver
def run_case(args):
    (tag, tempo, N, nblocks, pre, pattern, defaults, sched, swing, swing_sched, do_rule) = args
    t0 = time.time()
    nr = NudgeRig(tempo, N, pattern, swing=swing, defaults=defaults)
    rig = nr.r
    dsched = {}
    for (k, t, v) in sched: dsched.setdefault(k, []).append((t, v))
    ssched = dict(swing_sched or [])
    tn_at, cur = [], dict(defaults)
    sw_at, csw = [], seq_steps.clamp_swing(swing)
    for k in range(nblocks):
        for (t, v) in dsched.get(k, []): cur = dict(cur); cur[t] = v
        if k in ssched: csw = seq_steps.clamp_swing(ssched[k])
        tn_at.append(cur); sw_at.append(csw)
    model = seq_steps.SeqStepsModel(tempo=tempo, steps=N, pattern=pattern, track_nudge=lambda k: tn_at[k], swing_amount=lambda k: sw_at[k])
    ev_r, ev_m, st_r, rng_bad, cand_bad, raw_bad, err = [], [], {}, 0, 0, 0, None
    wrapk = []
    for k in range(nblocks):
        if k == pre: rig.start(); model.start()
        for (t, v) in dsched.get(k, []): nr.set_default(t, v)
        if k in ssched: rig.owner.set_swing(ssched[k])
        nd, ns, nrw = len(rig.disp), len(rig.st), len(rig.raw)
        try:
            got = rig.block()
        except emu.EmuAbort as x:
            err = "block %d: %s" % (k, x); break
        rngm, cands, ev = model.block()
        if k >= pre and rngm[1] < rngm[0]: wrapk.append(k)
        if any(d2u(a) != d2u(b) for a, b in zip(got[:3], rngm[:3])) or got[3] != rngm[3] or got[4] != rngm[4]: rng_bad += 1
        sr = [rig.where(sd) + (u,) for (_, sd, u) in rig.st[ns:]]
        sm = [(t, idx, d2u(tt)) for (t, idx, tt) in cands]
        if sr != sm: cand_bad += 1
        st_r[k] = sr
        if [r for (_, r) in rig.raw[nrw:]] != [raw for (*_, raw) in ev]: raw_bad += 1
        ev_r += [(k,) + d[1:] for d in rig.disp[nd:]]
        ev_m += [(k, t, stp, typ, off) for (t, stp, typ, off, d, raw) in ev]
    res = {"tag": tag, "tempo": tempo, "steps": N, "swing": swing, "blocks": nblocks, "abort": err, "events_rig": len(ev_r),
           "events_model": len(ev_m), "ordered_equal": ev_r == ev_m, "range_mismatch_blocks": rng_bad,
           "candidate_mismatch_blocks": cand_bad, "raw_mismatch_blocks": raw_bad, "stepTime_calls": len(rig.st),
           "digest": hashlib.sha256(repr(ev_r).encode()).hexdigest(), "logs": rig.owner.logs[:4],
           "defaults_readback": {t: nr.get_default(t) for t in sorted(cur)}}
    fired = Counter((t, s) for (k, t, s, typ, off) in ev_r)
    if do_rule:
        evp, reach, taus = rule_predict(tempo, N, pattern, defaults, swing, pre, nblocks)
        L0 = 64.0 * tempo / (60.0 * 44100.0)
        cls = Counter(); cls_bad = []; per = {}
        for (t, s), tau in taus.items():
            c, d = d_class(tau, s, N, L0)
            nf, nre = fired.get((t, s), 0), reach.get((t, s), 0)
            v = pattern[(t, s)][2] if pattern[(t, s)][2] != EMPTY else defaults.get(t, 0)
            src = "lock" if pattern[(t, s)][2] != EMPTY else "default"
            outcome = "never" if nf == 0 else ("always" if nf == nre else "sometimes")
            per[(t, s)] = (v, src, round(d, 6) if d is not None else None, nre, nf, c)
            cls[(c, outcome)] += 1
            if (c == "fires" and outcome != "always") or (c in ("never", "unreachable") and outcome != "never"):
                cls_bad.append(((t, s), v, d, nre, nf, c))
        firstfire = {}
        for (k, t, s_, ty, o) in ev_r: firstfire.setdefault((t, s_), k)
        lastb = max(k for (k, *_ ) in ev_r) if ev_r else nblocks
        win = int(math.ceil(0.25 / (64.0 * tempo / (60.0 * 44100.0)))) + 2
        edge0 = sorted((per[(t, s_)][0], per[(t, s_)][3], per[(t, s_)][4], firstfire.get((t, s_)), wrapk[0] if wrapk else None,
                        round(taus[(t, s_)] - N * 0.25, 6), win)
                       for (t, s_) in per if s_ == 0 and per[(t, s_)][0] < 0)
        ui_unreached = sorted((ts, x[0], round(taus[ts] - N * 0.25, 6)) for ts, x in per.items() if x[3] == 0 and x[0] in SWEEP_UI)
        edgeN = sorted((per[(t, s_)][0], per[(t, s_)][3], per[(t, s_)][4], round(taus[(t, s_)] - N * 0.25, 6))
                       for (t, s_) in per if s_ == N - 1 and per[(t, s_)][0] > 0)
        ui_lost = [(ts, v_) for (ts, v_, *_r) in [(ts, x[0]) for ts, x in per.items() if x[4] < x[3]] if v_ in SWEEP_UI]
        res.update({"edge_step0_neg": edge0, "edge_last_pos": edgeN, "ui_lost": ui_lost, "ui_unreached": ui_unreached, "first_wrap_block": wrapk[0] if wrapk else None,
                    "L_nominal": 64.0 * tempo / (60.0 * 44100.0)})
        res.update({"rule_equal_set": sorted(evp) == sorted(ev_r), "rule_events": len(evp),
                    "rule_missing": len(set(evp) - set(ev_r)), "rule_extra": len(set(ev_r) - set(evp)),
                    "fired_gt_reached": sum(1 for ts, nf in fired.items() if nf > reach.get(ts, 0)),
                    "rule_fires_equal_fired": all(sum(1 for x in evp if (x[1], x[2]) == ts) == fired.get(ts, 0) for ts in taus),
                    "d_class": {"%s/%s" % k: v for k, v in sorted(cls.items())}, "d_class_violations": cls_bad[:10],
                    "n_d_class_violations": len(cls_bad), "lost": sorted([(ts, x[0], x[2], x[3], x[4]) for ts, x in per.items()
                                                                          if x[5] == "fires" and x[4] < x[3]] +
                                                                         [(ts, x[0], x[2], x[3], x[4]) for ts, x in per.items()
                                                                          if x[5] == "zone" and x[4] < x[3]])[:40],
                    "values_lock": sorted({x[0] for x in per.values() if x[1] == "lock"}),
                    "values_default": sorted({x[0] for x in per.values() if x[1] == "default"}),
                    "outcome_by_value": outcome_table(per)})
    # mid-play: first block where the change shows in a stepTime / a dispatch (vs the model without that change)
    firsts = []
    for kc in sorted(dsched):
        if kc <= pre: continue
        alt = [dict(x) for x in tn_at]
        later = [k for k in dsched if k > kc]
        for k in range(kc, min(later) if later else nblocks): alt[k] = tn_at[kc - 1]
        m2 = seq_steps.SeqStepsModel(tempo=tempo, steps=N, pattern=pattern, track_nudge=lambda k, a=alt: a[k],
                                     swing_amount=lambda k: sw_at[k])
        f_st = None; ev2 = []
        for k in range(nblocks):
            if k == pre: m2.start()
            _, c2, e2_ = m2.block()
            if k >= kc and f_st is None and [(t, idx, d2u(tt)) for (t, idx, tt) in c2] != st_r.get(k): f_st = k
            ev2 += [(k, t, stp, typ, off) for (t, stp, typ, off, d, raw) in e2_]
        a_ = [x for x in ev_r if x[0] >= kc]; b_ = [x for x in ev2 if x[0] >= kc]
        f_ev = next((min(x[0], y[0]) for x, y in zip(a_, b_) if x != y), None)
        pc = sum(1 for w in wrapk if w < kc)
        lo_b = wrapk[pc - 1] if pc >= 1 else pre; hi_b = wrapk[pc] if pc < len(wrapk) else nblocks
        tch = {t for (t, v) in dsched[kc]}
        cr = Counter((t, s) for (k, t, s, ty, o) in ev_r if lo_b < k < hi_b and t in tch)
        cu = Counter((t, s) for (k, t, s, ty, o) in ev2 if lo_b < k < hi_b and t in tch)
        pass_diff = sorted((ts, cr.get(ts, 0), cu.get(ts, 0)) for ts in set(cr) | set(cu) if cr.get(ts, 0) != cu.get(ts, 0)
                           or cr.get(ts, 0) != 1)
        firsts.append({"set_before_block": kc, "change": dsched[kc], "first_block_stepTime_differs": f_st,
                       "first_block_dispatch_differs": f_ev, "pass": pc, "pass_blocks": (lo_b, hi_b),
                       "pass_count_real_vs_unchanged": pass_diff, "extra_vs_unchanged": sorted(set(a_) - set(b_))[:6],
                       "missing_vs_unchanged": sorted(set(b_) - set(a_))[:6]})
    res["firsts"] = firsts
    res["per_step_fire_counts_max"] = max(fired.values()) if fired else 0
    res["seconds"] = round(time.time() - t0, 1)
    return res


def r_wrap_ok(x):
    """first fire of a negatively nudged step 0 lies within 90 blocks (> 0.25 QN at 219.9 BPM) before or at the first wrap block."""
    v, nre, nf, ff, fw, dlen, win = x
    if nre == 0: return nf == 0 and dlen >= 0.0             # swing pushed the wrapped time to or past len: unreachable
    return nf >= 1 and ff is not None and fw is not None and fw - win <= ff <= fw


def outcome_table(per):
    """value -> {outcome: count} over (track, step) entries (outcome: always / sometimes / never fired when reached)."""
    tab = {}
    for (t, s), (v, src, d, nre, nf, c) in per.items():
        o = "unreached" if nre == 0 else ("never" if nf == 0 else ("always" if nf == nre else "sometimes"))
        tab.setdefault(str(v), Counter())[o] += 1
    return {k: dict(v) for k, v in sorted(tab.items(), key=lambda kv: int(kv[0]))}


def pool_map(fn, cases, jobs):
    if jobs <= 1: return [fn(c) for c in cases]
    import multiprocessing as mp
    with mp.get_context("spawn").Pool(jobs) as pool:
        return pool.map(fn, cases, chunksize=1)


def nblk(tempo, N, passes):
    return h3.qn_blocks(tempo, passes * N * 0.25) + 8


def types_of(t, s):
    return h3.TYPES[(t + s) % 4]


# ============================================================================================================== E2 SC2
SWEEP_L = SWEEP_UI + EXTRA


def sweep_case(c, tempo, N, swing, passes):
    """Tracks 0..7: every step programmed with a lock-10 value from SWEEP_L (rotated per case); tracks 8..15: every step programmed,
    lock empty, a track default from SWEEP_D (rotated per case) set through slot 2."""
    pat = {}
    for t in range(8):
        for s in range(N):
            pat[(t, s)] = (s, types_of(t, s), SWEEP_L[(c * 37 + t * N + s) % len(SWEEP_L)])
    sweep_d = SWEEP_UI + [-96, -72, -48, 48, 72, 96]
    dfl = {}
    for t in range(8, 16):
        dfl[t] = sweep_d[(c * 8 + t - 8) % len(sweep_d)]
        for s in range(N):
            pat[(t, s)] = (s, types_of(t, s), EMPTY)
    return ("sw%02d_t%g_s%d_a%d" % (c, tempo, N, swing), tempo, N, nblk(tempo, N, passes), 8, pat, dfl, [], swing, [], True)


def e2_cases():
    spec = [(120.0, 16, 0), (120.0, 16, 100), (93.7, 13, 0), (93.7, 13, 37), (219.9, 16, 0), (219.9, 16, 100), (120.0, 4, 0),
            (219.9, 4, 37), (219.9, 64, 0), (120.0, 16, 37), (93.7, 16, 100), (219.9, 13, 0), (120.0, 13, 100), (219.9, 16, 37)]
    C = [sweep_case(c, tp, N, a, 2.2 if N > 4 else 6.0) for c, (tp, N, a) in enumerate(spec)]
    # dedicated high-tempo case: every step of track 0 lock -47, track 1 default -47, track 2 lock -46, 3 passes of 64 steps
    pat = {}
    for s in range(64):
        pat[(0, s)] = (s, 15, -47); pat[(1, s)] = (s, 11, EMPTY); pat[(2, s)] = (s, 8, -46)
    C.append(("hi_t219.9_s64_m47", 219.9, 64, nblk(219.9, 64, 3.0), 8, pat, {1: -47}, [], 0, [], True))
    pat2 = {(0, s): (s, 15, -47) for s in range(16)}
    pat2.update({(1, s): (s, 15, -47) for s in range(16)})
    C.append(("lo_t215_s16_m47", 215.0, 16, nblk(215.0, 16, 8.0), 8, pat2, {}, [], 0, [], True))
    return C


def e2(R, jobs):
    P("== E2 SC2: nudge x window law over the full range, real processBlock vs models/seq_steps.py vs the closed-form rule")
    res = pool_map(run_case, e2_cases(), jobs)
    hdr = "  %-22s %6s %6s %6s %5s %5s %5s %5s %5s %5s %6s %6s" % ("case", "blocks", "ev_rig", "ev_mod", "same", "rngmm", "candm",
                                                                 "rawmm", "rule", "dviol", "lost", "secs")
    P(hdr)
    for r in res:
        P("  %-22s %6d %6d %6d %5s %5d %5d %5d %5s %5d %6d %6.0f%s" % (r["tag"], r["blocks"], r["events_rig"], r["events_model"],
          r["ordered_equal"], r["range_mismatch_blocks"], r["candidate_mismatch_blocks"], r["raw_mismatch_blocks"],
          r["rule_equal_set"] and r["rule_fires_equal_fired"], r["n_d_class_violations"], len(r["lost"]), r["seconds"],
          ("  ABORT " + r["abort"]) if r["abort"] else ""))
    tot = sum(r["events_rig"] for r in res)
    ok = all(r["abort"] is None and r["ordered_equal"] and r["range_mismatch_blocks"] == 0 and r["candidate_mismatch_blocks"] == 0
             and r["raw_mismatch_blocks"] == 0 for r in res)
    check(ok, "E2: %d dispatch events over %d blocks (%d cases): ordered lists, every candidate stepTime and every block range "
          "identical to seq_steps; 0 mismatches" % (tot, sum(r["blocks"] for r in res), len(res)))
    check(all(r["rule_equal_set"] and r["rule_fires_equal_fired"] and r["fired_gt_reached"] == 0 for r in res),
          "E2: the closed-form rule (rule_predict) gives exactly the real (block, track, step, type, offset) set in every case, and "
          "no step fires more often than its time is reached (never twice per pass with static settings)")
    vl = sorted(set().union(*[set(r["values_lock"]) for r in res])); vd = sorted(set().union(*[set(r["values_default"]) for r in res]))
    check(set(SWEEP_UI) <= set(vl) and set(SWEEP_UI) <= set(vd),
          "coverage: lock-10 values %d (all of -47..47 plus %s), track-default values %d (all of -47..47 plus storage-only)"
          % (len(vl), [v for v in vl if v not in SWEEP_UI], len(vd)))
    check(all(r["n_d_class_violations"] == 0 for r in res),
          "continuum corollary: outside one block of the boundaries d = -2, -1.5, -1, 1.5, 2 (16ths), a step fires on every pass iff "
          "-1.5 <= d < 1.5 and never otherwise (0 violations); classes %s"
          % dict(sum((Counter(r["d_class"]) for r in res), Counter())))
    # merge outcome by value over all sweep cases (UI range)
    merged = {}
    for r in res:
        for v, oc in r["outcome_by_value"].items():
            m = merged.setdefault(v, Counter()); m.update(oc)
    ui_bad = {v: dict(oc) for v, oc in merged.items() if int(v) in SWEEP_UI and set(oc) - {"always", "unreached"}}
    P("  UI-range values that did not always fire: %s" % ui_bad)
    for r in res: P("    %-22s UI-range lost: %s" % (r["tag"], r["ui_lost"][:10]))
    check(all((not r["ui_lost"]) if r["L_nominal"] <= 1 / 192.0 else all(v == -47 for _, v in r["ui_lost"]) for r in res),
          "UI-range losses occur only at L > 1/192 QN (tempo > 215.33) and only for -47")
    e0 = [x for r in res for x in r["edge_step0_neg"] if x[0] in SWEEP_UI]
    e0u = [x for x in e0 if x[1] == 0]
    check(e0 and all(r_wrap_ok(x) for x in e0),
          "step 0 with a negative nudge (UI range, %d entries): its time is wrapped to len + v/192 (vaddmi), so it fires at the END of "
          "each pass, first within 0.25 QN before or in the first loop-wrap block, never at transport start (v, reached, fired, first "
          "block, first wrap block, t - len, window) e.g. %s; %d entries were never reached because swing (added after the wrap) "
          "moved t to or past len: %s" % (len(e0), [x for x in e0 if x[1]][:2], len(e0u), e0u[:4]))
    for r in res:
        if r["ui_unreached"]: P("    %-22s UI-range never reached (track, step), v, t - len: %s" % (r["tag"], r["ui_unreached"][:8]))
    eN = [x for r in res for x in r["edge_last_pos"]]
    check(all((x[2] == x[1] and x[1] >= 1) if x[0] <= 47 else (x[1] == 0 and x[2] == 0 and x[3] >= 0) for x in eN if -2097152 < x[0] < 2097151),
          "last step N-1 with a positive nudge: v <= 47 stays before the pattern end and fires every pass; v >= 48 puts it at or past "
          "the end (t >= len, no wrap for steps != 0) and it never fires (%d entries)" % len(eN))
    hi = [r for r in res if r["tag"].startswith("hi_")][0]; lo = [r for r in res if r["tag"].startswith("lo_")][0]
    P("  high-tempo case lost (track, step), v, d, reached, fired: %s" % hi["lost"][:12])
    hi_tr = Counter(ts[0] for ts, *_ in hi["lost"])
    check(set(ui_bad) <= {"-47"} and hi["lost"] and set(hi_tr) <= {0, 1} and hi_tr.get(0) == hi_tr.get(1) and not lo["lost"],
          "within the UI range -47..47 every reached step fires, except nudge -47 above 215.33 BPM (block length L > 1/192 QN): at "
          "219.9 BPM %d of the lock -47 and %d of the default -47 steps were lost on one pass each (identical: same time), none "
          "with -46; at 215 BPM none of %d" % (hi_tr.get(0, 0), hi_tr.get(1, 0), lo["events_rig"]))
    out_ui = {v: merged[v] for v in merged}
    R["E2"] = {"cases": res, "events": tot, "outcome_by_value": out_ui}
    for r in res: r.pop("seconds", None)


# ============================================================================================================== E3 SC3 alternative
def run_sc3(args):
    (tag, tempo, N, nblocks, mode) = args
    rng = random.Random(55)
    pat = {}
    for t in range(16):
        for s in range(N):
            if rng.random() < 0.7: pat[(t, s)] = (s, types_of(t, s), rng.choice([EMPTY, EMPTY, rng.randint(-47, 47)]))
    dfl = {t: rng.randint(-47, 47) for t in range(16)}
    nr = NudgeRig(tempo, N, pat, swing=50, defaults=dfl)
    e = nr.e; set_ok = True
    if mode == "fields":
        for t in range(16):
            src = e.malloc(0x40); e.wr(src, b"\0" * 0x40); e.w32(src + 0x30, (t * 3 - 20) & 0xffffffff); e.w32(src + 0x34, (12 - t) & 0xffffffff)
            e.vcall(nr.desc[(t, "stepShiftArea")], 5, src); e.vcall(nr.desc[(t, "transpose")], 5, src)
            set_ok &= s32(e.u32(nr.sd(t) + 0x30)) == t * 3 - 20 and s32(e.u32(nr.sd(t) + 0x34)) == 12 - t
    rig = nr.r
    model = seq_steps.SeqStepsModel(tempo=tempo, steps=N, pattern=pat, track_nudge=dfl, swing_amount=50)
    evr, evm = [], []
    for k in range(nblocks):
        if k == 8: rig.start(); model.start()
        nd = len(rig.disp); rig.block(); _, _, ev = model.block()
        evr += [(k,) + d[1:] for d in rig.disp[nd:]]; evm += [(k, t, s, ty, o) for (t, s, ty, o, d, raw) in ev]
    return {"tag": tag, "mode": mode, "set_ok": set_ok, "events": len(evr), "equal_model": evr == evm,
            "digest": hashlib.sha256(repr(evr).encode()).hexdigest()}


def e3(R, jobs):
    P("== E3 SC3 alternative: per-track stepShiftArea / transpose (real copy slots) leave the dispatch list unchanged")
    cases = [("base_t133.33_s16", 133.33, 16, nblk(133.33, 16, 2.0), "base"), ("fields_t133.33_s16", 133.33, 16, nblk(133.33, 16, 2.0), "fields"),
             ("base_t93.7_s13", 93.7, 13, nblk(93.7, 13, 2.0), "base"), ("fields_t93.7_s13", 93.7, 13, nblk(93.7, 13, 2.0), "fields")]
    res = pool_map(run_sc3, cases, jobs)
    for r in res: P("  %-20s set_ok %s events %d equal_model %s digest %s" % (r["tag"], r["set_ok"], r["events"], r["equal_model"], r["digest"][:12]))
    d = {r["tag"]: r for r in res}
    check(all(r["equal_model"] and r["set_ok"] for r in res) and d["base_t133.33_s16"]["digest"] == d["fields_t133.33_s16"]["digest"]
          and d["base_t93.7_s13"]["digest"] == d["fields_t93.7_s13"]["digest"],
          "E3: per-track SequencerData stepShiftArea (+0x30) and transpose (+0x34) set to 16 different values each through the real "
          "descriptor copy slots: identical dispatch digests to the baseline and to the model (which has no such input)")
    R["E3"] = {"cases": res}


# ============================================================================================================== E4 SC4
def mixed_pattern(N, seed):
    rng = random.Random(seed); pat = {}; dfl = {}
    for t in range(16):
        for s in range(N):
            if t in (3, 9) and s % 3 == 2: continue                       # holes
            if t <= 5: lk = rng.randint(-47, 47) if rng.random() < 0.6 else EMPTY      # per-step locks, default 0
            elif t <= 11: lk = EMPTY                                                  # track default only
            else: lk = rng.randint(-47, 47) if rng.random() < 0.4 else EMPTY          # both
            pat[(t, s)] = (s, types_of(t, s), lk)
        if t >= 6: dfl[t] = rng.randint(-47, 47)
    return pat, dfl


def mid_sched(tempo, N, pre):
    """Block indices (from the model clock only) where the playhead start first passes chosen QN positions."""
    ch = seq_clock.Chain(tempo=tempo); ch.phm.set_length(0, N * 0.25)
    marks = {}
    targets = {"dbl": N * 0.25 + 1.0, "drop": N * 0.25 + 2.0, "dbl_odd": 2 * N * 0.25 + 1.25, "late": 2 * N * 0.25 + 3.0}
    acc = 0.0
    for k in range(200000):
        if k == pre: ch.phm.set_state(0, 1)
        ch.cm.process(); ch.phm.process(64); ch.phm.set_length(0, N * 0.25)
        if k >= pre:
            acc += ch.phm.L[0]
            for nm, q in targets.items():
                if nm not in marks and acc >= q: marks[nm] = k + 1
        if len(marks) == len(targets): break
    return marks


def e4_cases():
    C = []
    for (tag, tempo, N, swing, seed, passes) in [("mix_t120_s16_a0", 120.0, 16, 0, 1, 2.5), ("mix_t133.33_s4_a64", 133.33, 4, 64, 2, 8.0),
                                                 ("mix_t174_s64_a100", 174.0, 64, 100, 3, 1.3), ("mix_t93.7_s13_a37", 93.7, 13, 37, 4, 2.5),
                                                 ("mix_t120_s64_a0", 120.0, 64, 0, 5, 1.2)]:
        pat, dfl = mixed_pattern(N, seed)
        C.append((tag, tempo, N, nblk(tempo, N, passes), 8, pat, dfl, [], swing, [], False))
    # mid-play: track 2 default -47 -> +47 between the old and new time of step 4 (double fire), +47 -> -47 at step 8 (drop),
    # track 9 default changes on an odd step at swing 100, and a late change of several tracks
    for (tag, tempo, swing) in (("mid_t120_s16_a0", 120.0, 0), ("mid_t133.33_s16_a100", 133.33, 100)):
        N = 16
        pat = {(t, s): (s, types_of(t, s), EMPTY) for t in (2, 9, 12) for s in range(N)}
        pat.update({(0, s): (s, 15, (s * 7) % 95 - 47) for s in range(N)})
        m = mid_sched(tempo, N, 8)
        sched = [(m["dbl"], 2, 47), (m["drop"], 2, -47), (m["dbl_odd"], 9, 40), (m["late"], 12, -30), (m["late"], 9, -10)]
        C.append((tag, tempo, N, nblk(tempo, N, 3.2), 8, pat, {2: -47, 9: -40, 12: 20}, sched, swing, [], False))
    return C


def e4(R, jobs):
    P("== E4 SC4: mixed lock-10 / track-default nudges through real setters, bit-exact vs models/seq_steps.py; mid-play changes")
    res = pool_map(run_case, e4_cases(), jobs)
    for r in res:
        P("  %-22s blocks %6d ev_rig %5d ev_mod %5d same %s rngmm %d candm %d rawmm %d" % (r["tag"], r["blocks"], r["events_rig"],
          r["events_model"], r["ordered_equal"], r["range_mismatch_blocks"], r["candidate_mismatch_blocks"], r["raw_mismatch_blocks"]))
        for f in r["firsts"]: P("     mid-play %s" % f)
    tot = sum(r["events_rig"] for r in res)
    ok = all(r["abort"] is None and r["ordered_equal"] and r["range_mismatch_blocks"] == 0 and r["candidate_mismatch_blocks"] == 0
             and r["raw_mismatch_blocks"] == 0 for r in res)
    check(ok and tot >= 3000, "E4: %d dispatch events over %d blocks (%d cases; tempos 120/133.33/174/93.7, lengths 4/13/16/64, swing "
          "0/37/64/100; locks on tracks 0-5, defaults via slot 2 on 6-11, both on 12-15): 0 mismatches"
          % (tot, sum(r["blocks"] for r in res), len(res)))
    mids = [r for r in res if r["tag"].startswith("mid")]
    fs = [f for r in mids for f in r["firsts"]]
    check(all(f["first_block_stepTime_differs"] == f["set_before_block"] for f in fs),
          "mid-play: every slot-2 change made between blocks k-1 and k changes the real stepTime values already in block k (no lag "
          "block): %s" % [(f["set_before_block"], f["change"], f["first_block_dispatch_differs"]) for f in fs])
    d0 = [f for f in mids[0]["firsts"] if f["change"] == [(2, 47)]][0]; dr = [f for f in mids[0]["firsts"] if f["change"] == [(2, -47)]][0]
    dd = [(ts, a_, b_) for (ts, a_, b_) in d0["pass_count_real_vs_unchanged"] if a_ == 2]
    dp = [(ts, a_, b_) for (ts, a_, b_) in dr["pass_count_real_vs_unchanged"] if a_ == 0 and b_ == 1]
    check(dd == [((2, 4), 2, 1)] and dp == [((2, 8), 0, 1)],
          "mid-play (120 BPM, 16 steps): track 2 default -47 -> +47 set when the playhead is at 1.0 QN of pass %d (between step 4's "
          "old time 0.755 and new time 1.245) makes step 4 fire twice in that pass %s; +47 -> -47 at 2.0 QN (step 8: old 2.245 not yet "
          "reached, new 1.755 already passed) drops step 8 for that pass %s; real code == model" % (d0["pass"], dd, dp))
    for r in res: r.pop("seconds", None)
    R["E4"] = {"cases": res, "events": tot}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=os.path.join(HERE, "out", "H005"))
    ap.add_argument("--only", default=""); ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    im = sp16img.Image()
    R = {"target_sha256": sp16img.SHA}
    only = a.only.split(",") if a.only else ["s1", "e1", "e2", "e3", "e4"]
    if "s1" in only: s1(im, R)
    if "e1" in only: e1(R)
    if "e2" in only: e2(R, a.jobs)
    if "e3" in only: e3(R, a.jobs)
    if "e4" in only: e4(R, a.jobs)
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
