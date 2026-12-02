#!/usr/bin/env python3
"""H008 — ParamIndex 0-22 meanings and value laws (cycle 008). Own code; reads target/EP085_Main_R_fw160 read-only.

S1  static: consumer inventory (whole-.text direct-call scan of every StepData lock reader/writer with the idx argument
    resolved; word-by-word scan for direct lock-field extraction `sbfx #8,#22` outside the StepData cluster; stored-pointer
    scan; Sequencer wrapper slots; ModelInterface assert-string -> idx map), receiver identification (constructTrack
    stores, RTTI of the stored objects, receiver vtable slots), property names of the fallback fields (descriptor debug
    text), and instruction-text assertions for every address the meaning table relies on.
E1  real 1.60 dispatcher 0x199ae0 + real receiver methods (PlayerParameterManager s3/s4/s5, LfoProcessor+0x90 s2/s4/s5,
    TrackUnit+0xa0 s2/s4 on parameter structs built by the real ctor 0x1c3b70 from the real Pan/Volume ranges,
    MidiTrackOutputFormatter s2/s4 incl. its real reset loader 0x14d9a4) vs harness/models/paramlocks.dispatch():
    every receiver byte compared after each call.
E2  real PlayerParameterManager trigger-apply 0x15f5cc (+ FULL voice start 0x15edec) with the PlayerUnit setters
    intercepted at their entry vs paramlocks.ppm_apply(): the ordered setter calls and their arguments.
ALT alternative laws evaluated against the E1/E2 observations (must disagree).

Usage: .venv/bin/python harness/H008_paramlocks.py [--out DIR] [--n1 N] [--n2 N] [--seed S]
"""
import argparse, hashlib, json, os, random, re, struct, sys, collections

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
import darwin_ctr_fix                                          # noqa: E402
darwin_ctr_fix.install()
import emu                                                     # noqa: E402
from emu import d2u, u2d                                       # noqa: E402
import sp16img, rtti, armsweep, standins                       # noqa: E402
from standins import make_emu, fake_obj, ret_d                 # noqa: E402
import stepdata as SD                                          # noqa: E402
import paramlocks as PL                                        # noqa: E402
from unicorn import arm_const as UA                            # noqa: E402

DISPATCH = 0x199ae0
READERS = {0x3533bc: "getOnlyIndex", 0x353424: "getAsFloat", 0x353480: "getAsIndex", 0x35357c: "getFxAsFloat",
           0x3535dc: "getFxAsIndex"}
WRITERS = {0x351814: "setOnlyIndex", 0x3518d4: "setAsFloat", 0x351964: "setAsIndex", 0x351b94: "setFxAsFloat",
           0x351c70: "setFxAsIndex"}
VT_PPM, VT_LFO90, VT_TUA0, VT_MTOF = 0x84970c, 0x845440, 0x864f80, 0x848674
STRUCT_CTOR, PAN_RANGE, VOL_RANGE = 0x1c3b70, 0x34877c, 0xe9b1c
NOTE_DEFAULTS = 0x14d788
PPM_APPLY = 0x15f5cc

LOG = []
FAILS = []


def P(s=""):
    print(s); LOG.append(s)


def check(ok, msg):
    P(("  PASS " if ok else "  FAIL ") + msg)
    if not ok: FAILS.append(msg)


def ins_at(im, a):
    i = list(im.md.disasm(im.data[im.off(a):im.off(a) + 4], a))
    return ("%s %s" % (i[0].mnemonic, i[0].op_str)) if i else None


# ============================================================================================================ S1
ASSERT = {
    # dispatcher: track-type gate, receivers and idx arguments (getOnlyIndex 0x3533bc / getAsFloat 0x353424)
    0x199b08: "ldr r3, [r3, #0x40]", 0x199c0c: "cmp sl, #2", 0x199c18: "ldr r6, [r2, #0xc4]", 0x19a034: "ldr r6, [r8, #0x184]",
    0x199b34: "bl #0x353424", 0x199ba8: "bl #0x353424", 0x199bc8: "bl #0x3533bc", 0x19a140: "bl #0x3533bc",
    0x19a3a8: "bl #0x3533bc", 0x19a468: "bl #0x3533bc", 0x19a060: "bl #0x3533bc", 0x19a0c0: "bl #0x3533bc",
    # getOnlyIndex: 5..8 -> EMPTY, slot = idx & 0x7f, companion only for idx 1..3
    0x3533bc: "sub r3, r1, #5", 0x3533c0: "cmp r3, #3", 0x3533d0: "and r3, r1, #0x7f", 0x3533d8: "cmp r1, #2",
    # constructTrack 0x1bacec: receiver-table stores
    0x1bbcc8: "str r5, [lr, #0x44]", 0x1bbccc: "str r5, [r1, #0x84]", 0x1bbcd8: "str lr, [ip, #0x184]",
    0x1bbcdc: "str r7, [r2, #0x204]", 0x1bbce0: "str r7, [r0, #0x1c4]", 0x1bbce8: "str r7, [r3, #0x244]",
    0x1bb21c: "str r2, [r3, #0x144]", 0x1bb208: "add r2, r8, #0x90", 0x1bbcd0: "add lr, r6, #0xa0",
    0x1bb250: "mov r0, #0x450", 0x1bb26c: "bl #0x14d25c", 0x1bb574: "mov r0, #0x2d8", 0x1bb5a0: "bl #0x15bea0",
    0x1baf10: "mov r0, #0x188", 0x1baf28: "bl #0x135da0",
    # PPM slot 4 (int) 0x156f48: jump on idx 0..4; 1/2/3 clamp to +0x74 (signed gt)
    0x156f48: "cmp r2, #4", 0x156f78: "str r3, [r0, #0x48]", 0x156f8c: "str r3, [r0, #0x30]", 0x156f98: "strgt r2, [r0, #0x30]",
    0x156fa8: "str r3, [r0, #0x40]", 0x156fc4: "str r3, [r0, #0x38]", 0x156f68: "str r3, [r0, #0x68]",
    # PPM slot 5 (float) 0x156624
    0x156628: "streq r3, [r0, #0x58]", 0x15663c: "streq r3, [r0, #0x60]", 0x156650: "streq r3, [r0, #0x50]",
    # PPM slot 3 trigger latch -> PlayerUnit+0x149; PlayerUnit render 0x167c00 -> PPM 0x15f5cc
    0x156614: "str r1, [r0, #0x2c0]", 0x156618: "strb r2, [r3, #0x149]", 0x167e6c: "ldr r0, [r0, #0x88]",
    0x167e70: "bl #0x15f5cc",
    # LFO slots 4/5 (base = sub - 0x90)
    0x131738: "cmp r2, #9", 0x131740: "streq r3, [r0, #0xf4]", 0x131760: "cmp r2, #8", 0x131768: "streq r3, [r0, #0xf0]",
    # LFO lock block +0xf0 -> active +0xb0 (0x1358b8); data block +0xd0 <- LfoData +0x28 speed, +0x30 depth (0x135370)
    0x135b28: "addne ip, r4, #0xb0", 0x135b2c: "movne lr, r6", 0x135af8: "add r6, r4, #0xf0",
    0x1353d4: "vldr d16, [r1, #0x28]", 0x1353ec: "ldr r2, [r2, #0x30]",
    # TrackUnit slot 4 (thunk 0x1c8320 -> 0x1c8328): 13 -> +0x120, 14 -> +0x11c, 15 -> +0x124
    0x1c8320: "sub r0, r0, #0xa0", 0x1c8338: "cmp r2, #0xd", 0x1c8340: "ldr r2, [r0, #0x120]", 0x1c8374: "ldr r2, [r0, #0x124]",
    0x1c839c: "ldr r2, [r0, #0x11c]",
    # TrackUnit parameter structs: +0x11c from Pan (+0x128) range, +0x120 from VolumeFader (+0x134), +0x124 VolumeKnob (+0x138)
    0x1cd3b8: "ldr r1, [r4, #0x128]", 0x1cd408: "ldr r1, [r4, #0x134]", 0x1cd458: "ldr r1, [r4, #0x138]",
    # MidiTrackOutputFormatter slot 4: switch on idx + 0x80 (0..0x16)
    0x14bee8: "add r2, r2, #0x80", 0x14beec: "cmp r2, #0x16", 0x14c3d0: "ldr r3, [r3, #0x34]", 0x14c3d8: "str r5, [r4, #0xa4]",
    0x14c354: "strb r5, [r4, #0xb4]", 0x14c348: "str r5, [r4, #0xe8]", 0x14c32c: "str r5, [r4, #0xec]",
    # PPM trigger-apply: FULL + pitch lock -> 0x1648c4, else 0x1648d4; FULL voice start 0x15edec
    0x15f74c: "bl #0x1648c4", 0x15f798: "bl #0x15edec",
    # Sequencer processBlock: MIDI slot 6 (0x86) note-length lock read for the note-off record
    0x191bc8: "mvn r1, #0x79", 0x191bd4: "bl #0x3533bc",
}


def s1(im, Rt, out):
    P("== S1 static")
    bad = [(hex(a), t, ins_at(im, a)) for a, t in sorted(ASSERT.items()) if ins_at(im, a) != t]
    check(not bad, "%d instruction-text assertions at the meaning-table addresses: %d differ %s" % (len(ASSERT), len(bad), bad[:4]))
    # --- caller scan
    calls = im.direct_calls()
    S = armsweep.sweep(im, os.path.join(out, "cache"))
    sweep_ins = S["ins"]; pos = {a: k for k, (a, m, o) in enumerate(sweep_ins)}

    def r1_at(site):
        k = pos.get(site)
        for j in range(1, 16):
            if k is None or k - j < 0: return "?"
            a, m, o = sweep_ins[k - j]
            if a != site - 4 * j: return "?"
            if m in ("bl", "blx", "b", "bx", "pop", "ldm") or (m.startswith("b") and m not in ("bic", "bfi", "bfc")):
                return "?"
            if o.startswith("r1,"):
                mm = re.match(r"r1, #(-?0x[0-9a-f]+|-?\d+)$", o)
                if m == "mov" and mm: return int(mm.group(1), 0) & 0xffffffff
                if m == "mvn" and mm: return (~int(mm.group(1), 0)) & 0xffffffff
                return "%s %s" % (m, o)
        return "?"
    inv = collections.OrderedDict()
    for site, tgt, kind in calls:
        nm = READERS.get(tgt) or WRITERS.get(tgt)
        if not nm or kind not in ("bl", "b"): continue
        if not (ins_at(im, site) or "").startswith("b"): continue
        f = im.func_of(site)[0]
        inv.setdefault(nm, []).append({"site": hex(site), "func": hex(f) if f else None,
                                       "idx": (hex(r1_at(site)) if isinstance(r1_at(site), int) else r1_at(site)), "kind": kind})
    for nm in list(READERS.values()) + list(WRITERS.values()):
        P("  %-14s %3d direct call sites" % (nm, len(inv.get(nm, []))))
    by_idx = collections.defaultdict(set)
    for nm in READERS.values():
        for r in inv.get(nm, []):
            by_idx[r["idx"]].add("%s@%s" % (nm, r["func"]))
    const = {k: sorted(v) for k, v in by_idx.items() if k.startswith("0x")}
    P("  reader sites by constant idx: " + ", ".join("%s:%d" % (k, len(v)) for k, v in sorted(const.items(), key=lambda x: int(x[0], 16))))
    PARAM_READERS = ("getOnlyIndex", "getAsFloat", "getAsIndex")
    var = sorted(set(r["func"] for nm in PARAM_READERS for r in inv.get(nm, []) if not r["idx"].startswith("0x")))
    P("  ParamIndex reader sites with a non-constant idx, in functions: %s" % var)
    P("  FX reader sites (out of scope): %s" % sorted(set(r["func"] for nm in ("getFxAsFloat", "getFxAsIndex") for r in inv.get(nm, []))))
    exp_var = {"0x190e64", "0x1970c0", "0x196f50", "0x19700c", "0x19ee90", "0x199ae0"}
    check(set(var) <= exp_var, "non-constant-idx readers are only the Sequencer wrappers (slots 87/88/89/104/109), "
          "0x19ee90 (slot 104) and the dispatcher's r1 = sl (= 0) site")
    for k in range(0x13, 0x17):
        check(("0x%x" % k) not in const, "no reader call with constant idx %d (slot %d) anywhere in .text" % (k, k))
    check(set(const.get("0xd", [])) == {"getOnlyIndex@0x199ae0"} and set(const.get("0xe", [])) == {"getOnlyIndex@0x199ae0"}
          and set(const.get("0xf", [])) == {"getOnlyIndex@0x199ae0"}, "idx 13/14/15 are read only by the dispatcher")
    # --- direct field extraction outside the cluster
    lo, hi = im.sec[".text"]; n = (hi - lo) // 4
    W = struct.unpack_from("<%dI" % n, im.data, im.off(lo))
    sb = [lo + 4 * i for i, w in enumerate(W) if (w & 0x0fe00070) == 0x07a00050 and ((w >> 7) & 0x1f) == 8 and ((w >> 16) & 0x1f) == 21]
    ub = [lo + 4 * i for i, w in enumerate(W) if (w & 0x0fe00070) == 0x07e00050 and ((w >> 7) & 0x1f) == 8 and ((w >> 16) & 0x1f) == 21]
    outside = [hex(a) for a in sb if not (0x350000 <= a < 0x356000)]
    check(len(sb) == 66 and not outside and not ub, "lock-field extraction `sbfx #8,#22`: %d sites, all in the StepData cluster "
          "0x350000-0x356000 (outside: %s); `ubfx #8,#22`: %d" % (len(sb), outside, len(ub)))
    # --- stored pointers to readers/writers (vtables / function-pointer tables)
    fn = set(READERS) | set(WRITERS)
    stored = []
    for va, sz, off in im.segs:
        for k, w in enumerate(struct.unpack_from("<%dI" % (sz // 4), im.data, off)):
            if w in fn: stored.append((hex(va + 4 * k), hex(w)))
    check(not stored, "no stored pointer to any lock reader/writer in the image (%s)" % stored[:3])
    # --- receivers: class of the stored objects (vptrs written by their ctors) and their slots
    rec = {}
    for nm, ap, slots in (("PlayerParameterManager", VT_PPM, (3, 4, 5)), ("LfoProcessor@0x90", VT_LFO90, (2, 4, 5)),
                          ("TrackUnit@0xa0", VT_TUA0, (2, 4)), ("MidiTrackOutputFormatter", VT_MTOF, (2, 4))):
        g = [x for x in Rt.groups if x[3] == ap]
        cls = Rt.name(g[0][1]) if g else None
        sl = Rt.slots(ap)
        rec[nm] = {"vt": hex(ap), "class": cls, "ott": g[0][2] if g else None, **{"s%d" % s: hex(sl[s]) for s in slots}}
    P("  receivers: " + json.dumps(rec))
    check(rec["PlayerParameterManager"]["s4"] == "0x156f48" and rec["PlayerParameterManager"]["s5"] == "0x156624"
          and rec["PlayerParameterManager"]["s3"] == "0x1565f8" and rec["LfoProcessor@0x90"]["s4"] == "0x131730"
          and rec["LfoProcessor@0x90"]["s5"] == "0x131758" and rec["TrackUnit@0xa0"]["s4"] == "0x1c8320"
          and rec["MidiTrackOutputFormatter"]["s4"] == "0x14be70" and rec["LfoProcessor@0x90"]["ott"] == -0x90
          and rec["TrackUnit@0xa0"]["ott"] == -0xa0, "receiver classes (RTTI) and slot targets as in the meaning table")
    # --- ModelInterface assert strings -> constant idx used with the ISE lock accessors
    mi = modelinterface_map(im, sweep_ins, pos)
    P("  ModelInterface functions with constant lock idx: %s" % json.dumps(mi))
    expmi = {"getLfoSpeed": 8, "setLfoSpeed": 8, "getLfoDepth": 9, "setLfoDepth": 9, "getMidiNoteNoteNumValue": 0x80,
             "getMidiNoteNote2Value": 0x81, "getMidiNoteNote3Value": 0x82, "getMidiNoteNote4Value": 0x83,
             "getMidiNoteVelocityValue": 0x84, "getMidiNoteLengthValue": 0x86, "setMidiNoteLengthValue": 0x86,
             "setMidiNoteVelocityValue": 0x84, "setMidiNoteNoteNumValue": 0x80}
    check(all(expmi[k] in mi.get(k, []) for k in expmi), "ModelInterface getters/setters name idx 8, 9, 0x80-0x84, 0x86")
    # --- property names of the fallback fields (descriptor slot-6 debug text: 'name = ' then the field load)
    props = descriptor_names(im, Rt, ("PlaybackData", "AmpEnvelopeData", "LfoData", "MidiNoteData", "MidiCc1Data", "MidiCc2Data",
                                      "SequencerData", "TrackData"))
    want = {("PlaybackData", "pitchCent"): "0x34", ("PlaybackData", "startSample"): "0x24", ("PlaybackData", "loopStartSample"): "0x28",
            ("PlaybackData", "lengthSample"): "0x2c", ("AmpEnvelopeData", "attackNorm"): "0x28", ("AmpEnvelopeData", "holdNorm"): "0x30",
            ("AmpEnvelopeData", "releaseNorm"): "0x38", ("AmpEnvelopeData", "volumeIndex"): "0x40",
            ("AmpEnvelopeData", "bRetriggerMode"): "0x46", ("LfoData", "speed"): "0x28", ("LfoData", "depth"): "0x30",
            ("MidiCc1Data", "pitchBendValue"): "0x24", ("MidiCc1Data", "afterTouchValue"): "0x28", ("SequencerData", "transpose"): "0x34",
            ("MidiNoteData", "note1"): "0x24", ("MidiNoteData", "velocity"): "0x28", ("MidiNoteData", "length"): "0x2c"}
    got = {(c, nm): o for c, L in props.items() for nm, o in L}
    badp = {k: (v, got.get(k)) for k, v in want.items() if got.get(k) != v}
    check(not badp, "fallback-field property names (descriptor debug text): %d checked, mismatches %s" % (len(want), badp))
    # --- PlayerUnit setter names (assert strings)
    pu = {}
    for a in (0x163a84, 0x163ce4, 0x163f44, 0x165574, 0x1656a8):
        for l in sp16img.annotate(im, a, a + 0x60):
            m = re.search(r'"(void PlayerUnit::\w+)', l)
            if m: pu[hex(a)] = m.group(1); break
    P("  PlayerUnit asserts: %s" % pu)
    check(pu.get("0x163a84", "").endswith("setAttackIndex_proc") and pu.get("0x163ce4", "").endswith("setHoldIndex_proc")
          and pu.get("0x163f44", "").endswith("setReleaseIndex_proc"), "PlayerUnit setters for idx 5/6/7 named by their asserts")
    return {"assertions": len(ASSERT), "inventory": inv, "reader_const_idx": const, "reader_var_funcs": var,
            "sbfx_sites": len(sb), "stored_ptrs": stored, "receivers": rec, "modelinterface": mi,
            "props": {c: L for c, L in props.items()}, "playerunit_asserts": pu, "undecodable_words": S["undecodable"]}


def modelinterface_map(im, ins, pos):
    data = im.data; strs = {}
    for mm in re.finditer(rb"ModelInterface::[A-Za-z0-9_]+\(", data):
        s = mm.start()
        while s > 0 and data[s - 1] != 0: s -= 1
        e = data.find(b"\0", s)
        for va, sz, fo in im.segs:
            if fo <= s < fo + sz: strs[va + s - fo] = data[s:e].decode("latin1"); break
    fns = collections.defaultdict(set)
    for a, m, o in ins:
        if m == "ldr":
            mm = re.match(r"(\w+), \[pc, #(-?0x[0-9a-f]+|-?\d+)\]$", o)
            if mm:
                v = im.u32(a + 8 + int(mm.group(2), 0))
                if v in strs: fns[re.search(r"ModelInterface::(\w+)", strs[v]).group(1)].add(im.func_of(a)[0])
    VOFF = {0x2c, 0x30, 0x34, 0x40, 0x44, 0x48}           # IStepSequenceEditor lock set/get (Only/Float/Index)
    res = {}
    for nm, fs in fns.items():
        idxs = set()
        for f in fs:
            s, e = im.func_of(f)
            k = pos.get(s)
            while k is not None and k < len(ins) and ins[k][0] < e:
                a, m, o = ins[k]
                if m == "blx" and re.match(r"^(r\d+|ip|lr|sb|sl|fp)$", o):
                    voff = r3 = None
                    for j in range(k - 1, max(k - 16, 0), -1):
                        a2, m2, o2 = ins[j]
                        if m2.startswith("b") and m2 not in ("bic", "bics", "bfi", "bfc"): break
                        if voff is None and m2 == "ldr":
                            q = re.match(o + r", \[(\w+), #(0x[0-9a-f]+)\]$", o2)
                            if q: voff = int(q.group(2), 16)
                        if r3 is None and o2.startswith("r3, "):
                            q = re.match(r"r3, #(-?0x[0-9a-f]+|-?\d+)$", o2)
                            r3 = (int(q.group(1), 0) if m2 == "mov" else ~int(q.group(1), 0) if m2 == "mvn" else "var") if q else "var"
                    if voff in VOFF and isinstance(r3, int): idxs.add(r3 & 0xff)
                k += 1
        if idxs: res[nm] = sorted(idxs)
    return res


def descriptor_names(im, Rt, classes):
    res = {}
    for a, t in Rt.ti.items():
        m = re.match(r"ZN3prj(\d+)(\w+?)C[12]E.*E8Function(_\d+)?$", t["name"])
        if not m: continue
        cls = m.group(2)[:int(m.group(1))]
        if cls not in classes: continue
        gs = [g for g in Rt.groups if g[1] == a]
        if not gs: continue
        sl = Rt.slots(gs[0][3])
        if len(sl) < 7: continue
        name = off = None
        for i in im.disasm(sl[6], sl[6] + 0x80):
            mm = re.match(r"(\w+), \[pc, #(-?0x[0-9a-f]+|-?\d+)\]", i.op_str)
            if i.mnemonic == "ldr" and mm and name is None:
                v = im.u32(i.address + 8 + int(mm.group(2), 0)); s_ = im.cstr(v, 60) if v and im.off(v) else None
                if s_ and s_.endswith(" = "): name = s_[:-3]; continue
            if name and i.op_str.startswith("r3, [r5, #8]"): continue
            mo = re.match(r"(?:\w+, )+\[r[0-9], #(0x[0-9a-f]+)\]", i.op_str)
            if name and off is None and (i.mnemonic.startswith("ldr")) and mo and mo.group(1) != "0x8": off = mo.group(1)
            if off is not None: break
        res.setdefault(cls, []).append((name, off))
    return res


# ============================================================================================================ rigs
def stub_at(e, addr, rec, name, regs):
    def cb(em):
        args = [em.r(i) for i in regs]
        rec.append((name, args))
        em.uc.reg_write(UA.UC_ARM_REG_PC, em.uc.reg_read(UA.UC_ARM_REG_LR))
    e.add_watch(addr, cb)


def switchable(e, obj):
    """SwitchableObject<T,17> stand-in: +8 -> index cell (0), +0xc.. 17 object pointers, +0x50.. identity map."""
    so = e.malloc(0x100); e.wr(so, b"\0" * 0x100)
    cell = e.malloc(4); e.w32(cell, 0)
    e.w32(so + 8, cell)
    for j in range(17): e.w32(so + 0xc + 4 * j, obj); e.w32(so + 4 * (0x14 + j), j)
    return so


class DispatchRig:
    SIZES = {"ppm": 0x300, "pu": 0x200, "lfo": 0x200, "tu": 0x640, "mtof": 0x460}

    def __init__(self):
        self.e = e = make_emu()
        self.ttype = [0]
        self.itrack = fake_obj(e, "ITrack", {16: lambda em: em.setr(0, self.ttype[0])})
        self.buf = {k: e.malloc(v) for k, v in self.SIZES.items()}
        for k in ("pan", "vol", "send"): self.buf["tu_" + k] = e.malloc(0x24)
        self.T = e.malloc(0x284)
        # real ranges -> real struct ctor (TrackUnit ctor 0x1cceb0 does this from Pan/VolumeFader/VolumeKnob slot 5)
        rng = e.malloc(8)
        e.call(PAN_RANGE, rng); self.pan_rng = struct.unpack("<ii", e.rd(rng, 8))
        e.call(VOL_RANGE, rng); self.vol_rng = struct.unpack("<ii", e.rd(rng, 8))
        self.struct_init = {}
        for k, r in (("pan", self.pan_rng), ("vol", self.vol_rng), ("send", self.vol_rng)):
            e.wr(rng, struct.pack("<ii", *r)); e.call(STRUCT_CTOR, self.buf["tu_" + k], rng)
            self.struct_init[k] = e.rd(self.buf["tu_" + k], 0x24)
        # MIDI data objects
        self.mtd = e.malloc(0x40); self.note = e.malloc(0x40); self.cc1 = e.malloc(0x70); self.cc2 = e.malloc(0x70)
        self.seqd = e.malloc(0x40)
        e.w32(self.mtd + 0x24, self.note); e.w32(self.mtd + 0x28, self.cc1); e.w32(self.mtd + 0x2c, self.cc2)
        self.so_mtd = switchable(e, self.mtd); self.so_seq = switchable(e, self.seqd)
        self.side = []
        stub_at(e, NOTE_DEFAULTS, self.side, "note_defaults", (1,))

    def run(self, sd, ttrack, offset, stk, init, data):
        e = self.e; b = self.buf
        self.ttype[0] = ttrack; self.side.clear()
        for k in ("ppm", "pu", "lfo", "tu", "mtof"): e.wr(b[k], init[k])
        for k in ("pan", "vol", "send"): e.wr(b["tu_" + k], init["tu_" + k])
        e.w32(b["ppm"], VT_PPM); e.w32(b["ppm"] + 0x28, b["pu"])
        e.w32(b["lfo"] + 0x90, VT_LFO90)
        e.w32(b["tu"] + 0xa0, VT_TUA0)
        e.w32(b["tu"] + 0x11c, b["tu_pan"]); e.w32(b["tu"] + 0x120, b["tu_vol"]); e.w32(b["tu"] + 0x124, b["tu_send"])
        e.w32(b["mtof"], VT_MTOF); e.w32(b["mtof"] + 0x98, self.so_mtd); e.w32(b["mtof"] + 0x9c, self.so_seq)
        e.wr(self.cc1, b"".join(struct.pack("<I", data["cc1"].get(o, 0)) for o in range(0, 0x70, 4)))
        e.wr(self.cc2, b"".join(struct.pack("<I", data["cc2"].get(o, 0)) for o in range(0, 0x70, 4)))
        e.w32(self.seqd + 0x34, data["transpose"])
        t = struct.unpack_from("<i", sd, 0)[0]
        T = self.T; e.wr(T, b"\0" * 0x284)
        e.w32(T + 4 + 4 * t, self.itrack)
        e.w32(T + 0x44 + 4 * t, b["ppm"]); e.w32(T + 0x84 + 4 * t, b["ppm"]); e.w32(T + 0x144 + 4 * t, b["lfo"] + 0x90)
        e.w32(T + 0x184 + 4 * t, b["tu"] + 0xa0)
        for o in (0x1c4, 0x204, 0x244): e.w32(T + o + 4 * t, b["mtof"])
        sdp = getattr(self, "_sdp", None) or e.malloc(0x98); self._sdp = sdp
        e.wr(sdp, sd)
        e.call(DISPATCH, T, offset, sdp, 0, stack_args=stk)
        out = {k: bytearray(e.rd(b[k], self.SIZES[k])) for k in ("ppm", "pu", "lfo", "tu", "mtof")}
        for k in ("pan", "vol", "send"): out["tu_" + k] = bytearray(e.rd(b["tu_" + k], 0x24))
        return out, list(self.side)


EDGE_V = [0, 1, -1, 2, 63, 64, 100, 127, 128, 129, -64, -65, 64, 65, 255, 256, 1411199, 1411200, 2097151, -2097152, -32767, -32769,
          0x1fffff, -100, 2400, -2400, 44100]


def rnd_value(r):
    c = r.random()
    if c < 0.45: return r.choice(EDGE_V)
    if c < 0.75: return r.randint(-200, 200)
    return r.randint(-(1 << 21), (1 << 21) - 1)


def rnd_sd(r, ttrack):
    track = r.randint(0, 15)
    buf = bytearray(152)
    struct.pack_into("<iii", buf, 0, track, r.randint(0, 63), r.choice([0, 8, 9, 10, 11, 12, 15]))
    pe = r.choice([0.0, 0.3, 0.6, 0.9])
    for s in range(35):
        idx = (0x80 + s) if (ttrack == 2 and s < 23 and r.random() < 0.7) else s
        v = SD.EMPTY if r.random() < pe else rnd_value(r)
        SD.wr32(buf, SD.slot_off(s), SD.pack(idx, v, r.randint(0, 3)))
    return bytes(buf)


def rnd_init(r, rig):
    init = {k: bytearray(r.getrandbits(8) for _ in range(n)) for k, n in DispatchRig.SIZES.items()}
    for k in ("pan", "vol", "send"):
        s = bytearray(rig.struct_init[k])
        struct.pack_into("<ii", s, 8, r.randint(-99, 99), r.randint(0, 99)); s[0] = r.randint(0, 1)
        init["tu_" + k] = s
    ppm = init["ppm"]
    struct.pack_into("<i", ppm, 0x74, r.choice([0, 1, 100, 1411200, 3000000, 2097151, r.randint(-5, 5000000), 0x7fffffff]))
    lfo = init["lfo"]
    struct.pack_into("<ii", lfo, 0xc4, r.choice([0, 0, 1, 2, 2, 3]), r.choice([0, 0, 1, 1, 2]))
    lfo[0x111] = r.choice([0, 0, 1])
    m = init["mtof"]
    m[0x90] = r.choice([0, 0, 1]); m[0x91] = r.choice([0, 0, 1])
    for o in range(0x1bc, 0x1ec, 4): struct.pack_into("<I", m, o, r.choice([0, 1, 1, 0x100]))
    return init


def model_dispatch(sd, ttrack, offset, stk, init, data, rig):
    R = {k: bytearray(v) for k, v in init.items()}
    # fixture pointers written by the rig (identical in the emulator): model them as the rig does
    b = rig.buf
    struct.pack_into("<I", R["ppm"], 0, VT_PPM); struct.pack_into("<I", R["ppm"], 0x28, b["pu"])
    struct.pack_into("<I", R["lfo"], 0x90, VT_LFO90)
    struct.pack_into("<I", R["tu"], 0xa0, VT_TUA0)
    struct.pack_into("<III", R["tu"], 0x11c, b["tu_pan"], b["tu_vol"], b["tu_send"])
    struct.pack_into("<I", R["mtof"], 0, VT_MTOF); struct.pack_into("<II", R["mtof"], 0x98, rig.so_mtd, rig.so_seq)
    side = PL.dispatch(sd, ttrack, offset, stk, R, data)
    return R, side


def e1(rig, r, n, out):
    P("== E1 real dispatcher 0x199ae0 + real receivers vs models/paramlocks.dispatch (%d cases)" % n)
    P("  ranges from the real code: Pan %s, Volume/VolumeKnob %s; struct clamp = [lo, max(hi-1, lo)]" % (rig.pan_rng, rig.vol_rng))
    bad = []; cats = collections.Counter(); written = collections.Counter(); h = hashlib.sha256(); obs = []
    for i in range(n):
        ttrack = r.choice([0, 0, 1, 2, 2, 3])
        sd = rnd_sd(r, ttrack)
        offset = r.randint(0, 63)
        dd = d2u(r.choice([0.0, 0.125, 1.0 / 6, 0.25, 3.0]))
        stk = (dd & 0xffffffff, dd >> 32)
        data = {"transpose": r.choice([0, 12, -12, r.randint(-48, 48)]) & 0xffffffff,
                "cc1": {o: r.choice([0, 1, 64, 127, 0x7fffffff, r.randint(0, 200)]) for o in range(0x24, 0x64, 4)},
                "cc2": {o: r.choice([0, 1, 64, 127, r.randint(0, 200)]) for o in range(0x24, 0x6c, 4)}}
        init = rnd_init(r, rig)
        got, side = rig.run(sd, ttrack, offset, stk, init, data)
        exp, mside = model_dispatch(sd, ttrack, offset, stk, init, data, rig)
        diff = [k for k in got if bytes(got[k]) != bytes(exp[k])]
        if [s[0] for s in side] != [s[0] for s in mside]: diff.append("side:%s/%s" % (side, mside))
        cats["track%d" % ttrack] += 1
        for k in got:
            if bytes(got[k]) != bytes(init[k]): written[k] += 1
        if diff:
            dd2 = {}
            for k in diff:
                if k in got:
                    dd2[k] = [(hex(o), got[k][o], exp[k][o]) for o in range(len(got[k])) if got[k][o] != exp[k][o]][:6]
            bad.append({"case": i, "track": ttrack, "type": struct.unpack_from("<i", sd, 8)[0], "diff": diff, "bytes": dd2})
        for k in sorted(got): h.update(bytes(got[k]))
        obs.append((sd, ttrack, offset, stk, init, data, got))
    P("  cases per track type: %s; receivers changed (cases): %s" % (dict(cats), dict(written)))
    if bad: P("  first mismatches: %s" % json.dumps(bad[:3]))
    check(not bad, "E1: %d cases, every receiver byte equal to the model: %d mismatching cases" % (n, len(bad)))
    return {"cases": n, "mismatches": len(bad), "first": bad[:5], "digest": h.hexdigest(), "per_track": dict(cats),
            "ranges": {"pan": rig.pan_rng, "vol": rig.vol_rng}}, obs


# ------------------------------------------------------------------------------------------------------------ E2
class ApplyRig:
    def __init__(self):
        self.e = e = make_emu()
        self.calls = []
        for a, nm in PL.SETTERS.items():
            regs = {"tempo": (2, 3), "loop": (1, 2), "ampTrigger": (1, 2)}.get(nm, (1,))
            stub_at(e, a, self.calls, nm, regs)
        self.tempo = [120.0]
        self.prov = fake_obj(e, "TempoProvider", {11: lambda em: ret_d(em, self.tempo[0])})
        self.ppm = e.malloc(0x300); self.pu = e.malloc(0x200)
        self.pb = e.malloc(0x60); self.amp = e.malloc(0x60)
        self.so_pb = switchable(e, self.pb); self.so_amp = switchable(e, self.amp)

    def run(self, ppm_bytes, pb, amp, tempo):
        e = self.e; self.calls.clear(); self.tempo[0] = tempo
        e.wr(self.ppm, ppm_bytes)
        e.w32(self.ppm + 0x28, self.pu); e.w32(self.ppm + 0x7c, 0)
        e.w32(self.ppm + 0x80, self.so_pb); e.w32(self.ppm + 0x84, self.so_amp); e.w32(self.ppm + 0x8c, self.prov)
        e.wr(self.pb, b"\0" * 0x60); e.wr(self.amp, b"\0" * 0x60)
        e.wr(self.pb + 0x24, struct.pack("<iiiBB", pb["startSample"], pb["loopStartSample"], pb["lengthSample"], pb["bLoop"], pb["bReverse"]))
        e.wr(self.pb + 0x34, struct.pack("<i", pb["pitchCent"])); e.wr(self.pb + 0x48, struct.pack("<d", pb["bpm"]))
        e.wr(self.amp + 0x28, struct.pack("<ddd", amp["attack"], amp["hold"], amp["release"]))
        e.wr(self.amp + 0x40, struct.pack("<i", amp["volumeIndex"])); e.wr(self.amp + 0x46, bytes([amp["bRetriggerMode"]]))
        e.call(PPM_APPLY, self.ppm)
        return bytearray(e.rd(self.ppm, 0x300)), list(self.calls)


def norm_calls(calls):
    out = []
    for nm, a in calls:
        if nm == "tempo": out.append((nm, u2d(a[0] | (a[1] << 32))))
        elif nm in ("loop", "ampTrigger"): out.append((nm, (SD.s32(a[0]), SD.s32(a[1]))))
        elif nm in ("attack", "hold", "release_norm"): out.append((nm, a[0]))
        elif nm in ("bLoop", "bReverse"): out.append((nm, a[0] & 0xff))
        else: out.append((nm, SD.s32(a[0])))
    return out


def e2(rig, r, n):
    P("== E2 real PPM trigger-apply 0x15f5cc (+0x15edec) vs models/paramlocks.ppm_apply (%d cases, PPM+0x7c = 0)" % n)
    bad = []; h = hashlib.sha256(); cnt = collections.Counter(); obs = []
    for i in range(n):
        ppm = bytearray(r.getrandbits(8) for _ in range(0x300))
        t = r.choice([0, 8, 9, 10, 11, 12, 15, 15, 15])
        struct.pack_into("<IIQ", ppm, 0x2c0, r.randint(0, 63), t, d2u(r.choice([0.0, 0.125, 0.25, 1.0 / 6])))
        for o in (0x4c, 0x54, 0x5c, 0x64, 0x6c, 0x34, 0x3c, 0x44): ppm[o] = r.choice([0, 1])
        for o in (0x48, 0x30, 0x40, 0x38, 0x68): struct.pack_into("<i", ppm, o, r.choice([SD.EMPTY, rnd_value(r), r.randint(0, 3000000)]))
        for o in (0x50, 0x58, 0x60): struct.pack_into("<f", ppm, o, r.choice([0.0, 1.0, r.random(), 0.5]))
        struct.pack_into("<i", ppm, 0x74, r.choice([0, 100, 44100, 1411200, 3000000, r.randint(0, 5000000)]))
        ppm[0x2ba] = r.choice([0, 0, 0, 1]); ppm[0x2bb] = r.choice([0, 0, 0, 1])
        pb = {"startSample": r.choice([0, 10, 1000, r.randint(-100, 3000000)]), "loopStartSample": r.choice([0, 10, 1000, r.randint(0, 3000000)]),
              "lengthSample": r.choice([0, 127, 128, 44100, r.randint(0, 3000000)]), "bLoop": r.randint(0, 1), "bReverse": r.randint(0, 1),
              "pitchCent": r.choice([0, 100, -1200, r.randint(-2400, 2400)]), "bpm": r.choice([120.0, 93.7, 174.0, 60.0])}
        if r.random() < 0.3: pb["loopStartSample"] = pb["startSample"]
        amp = {"attack": r.random(), "hold": r.choice([0.0, 1.0, r.random()]), "release": r.random(),
               "volumeIndex": r.choice([0, 100, 127, r.randint(0, 127)]), "bRetriggerMode": r.randint(0, 1)}
        tempo = r.choice([120.0, 93.7, 133.33, 60.0])
        got_ppm, calls = rig.run(bytes(ppm), pb, amp, tempo)
        mppm = bytearray(ppm); struct.pack_into("<I", mppm, 0x28, rig.pu); struct.pack_into("<I", mppm, 0x7c, 0)
        struct.pack_into("<III", mppm, 0x80, rig.so_pb, rig.so_amp, struct.unpack_from("<I", mppm, 0x88)[0])
        struct.pack_into("<I", mppm, 0x8c, rig.prov)
        exp = PL.ppm_apply(mppm, pb, amp, tempo)
        gotc = norm_calls(calls)
        cnt["type%d" % t] += 1
        for nm, _ in gotc: cnt["call:" + nm] += 1
        if ppm[0x4c] and t & 8: cnt["pitch-lock:" + ("full" if t & 4 else "half/param")] += 1
        if t & 4 and ppm[0x34] and struct.unpack_from("<i", ppm, 0x30)[0] < 0: cnt["start-lock<0 (clamped to 0)"] += 1
        if t & 4 and ppm[0x6c] and struct.unpack_from("<i", ppm, 0x68)[0] == SD.EMPTY: cnt["vol flag set, value EMPTY -> default"] += 1
        okc = gotc == exp; okb = bytes(got_ppm) == bytes(mppm)
        if not (okc and okb):
            bad.append({"case": i, "type": t, "got": gotc[:14], "exp": exp[:14],
                        "ppm_diff": [(hex(o), got_ppm[o], mppm[o]) for o in range(0x300) if got_ppm[o] != mppm[o]][:6]})
        h.update(repr(gotc).encode())
        obs.append((bytes(ppm), pb, amp, tempo, gotc))
    P("  cases per trigger type / setter calls seen: %s" % dict(sorted(cnt.items())))
    if bad: P("  first mismatches: %s" % json.dumps(bad[:2], default=str))
    check(not bad, "E2: %d cases, setter call sequence + arguments + PPM bytes equal to the model: %d mismatching" % (n, len(bad)))
    return {"cases": n, "mismatches": len(bad), "first": [json.loads(json.dumps(b, default=str)) for b in bad[:3]],
            "digest": h.hexdigest(), "per_type": dict(cnt)}, obs


# ------------------------------------------------------------------------------------------------------------ ALT
def alternatives(obs1, obs2, rig1):
    P("== ALT alternative laws vs the E1/E2 observations")
    res = {}

    def run_alt(name, patch, restore):
        patch()
        try:
            nbad = 0
            for sd, ttrack, offset, stk, init, data, got in obs1:
                exp, _ = model_dispatch(sd, ttrack, offset, stk, init, data, rig1)
                if any(bytes(got[k]) != bytes(exp[k]) for k in got): nbad += 1
        finally:
            restore()
        res[name] = nbad
        check(nbad > 0, "alternative '%s' disagrees with the real code in %d of %d E1 cases" % (name, nbad, len(obs1)))

    # (a) 13 = pan, 14 = volume (swapped)
    orig_dispatch = PL.dispatch

    def swapped(sd, ttrack, offset, stk, R, data):
        R2 = dict(R); R2["tu_vol"], R2["tu_pan"] = R["tu_pan"], R["tu_vol"]
        return orig_dispatch(sd, ttrack, offset, stk, R2, data)
    run_alt("idx 13 = pan, 14 = volume", lambda: setattr(PL, "dispatch", swapped), lambda: setattr(PL, "dispatch", orig_dispatch))
    # (b) start/loop/length stored unclamped
    orig_int = PL._ppm_int

    def unclamped(ppm, idx, v):
        if idx in (1, 2, 3):
            off = {1: 0x30, 2: 0x40, 3: 0x38}[idx]; PL.w32(ppm, off, v); ppm[off + 4] = 1
        else: orig_int(ppm, idx, v)
    run_alt("idx 1/2/3 unclamped", lambda: setattr(PL, "_ppm_int", unclamped), lambda: setattr(PL, "_ppm_int", orig_int))
    # (c) MIDI ordinals 0x81-0x83 use the companion split like 1-3
    orig_get = PL.SD.get_index

    def comp_midi(buf, idx, comp):
        idx &= 0xffffffff
        if idx in (0x81, 0x82, 0x83): return orig_get(buf, idx - 0x80, comp)
        return orig_get(buf, idx, comp)
    run_alt("MIDI 0x81-0x83 read with the 1-3 companion split", lambda: setattr(PL.SD, "get_index", comp_midi),
            lambda: setattr(PL.SD, "get_index", orig_get))
    # (d) volume lock (idx 4) forwarded only when not empty
    def skip4(ppm, idx, v):
        if idx == 4 and PL.s32(v) == PL.EMPTY: return
        orig_int(ppm, idx, v)
    run_alt("idx 4 skipped when empty", lambda: setattr(PL, "_ppm_int", skip4), lambda: setattr(PL, "_ppm_int", orig_int))
    # (e) E2: a HALF/PARAM step with a pitch lock restarts the pitch like FULL (0x1648c4) instead of 0x1648d4
    nb = 0
    for ppm, pb, amp, tempo, gotc in obs2:
        m = bytearray(ppm); t = struct.unpack_from("<I", m, 0x2c4)[0]
        exp = PL.ppm_apply(bytearray(m), pb, amp, tempo)
        alt = [("pitchStart", a) if nm == "pitchChange" else (nm, a) for nm, a in exp]
        if alt != exp and alt != gotc: nb += 1
    res["HALF pitch lock = restart"] = nb
    check(nb > 0, "alternative 'HALF/PARAM pitch lock uses the FULL pitch setter' disagrees in %d E2 cases" % nb)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "out", "H008"))
    ap.add_argument("--n1", type=int, default=3000)
    ap.add_argument("--n2", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=8)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    im = sp16img.Image(); Rt = rtti.Rtti(im)
    rep = {"target_sha256": sp16img.SHA, "meaning": {hex(k): v for k, v in PL.MEANING.items()}}
    rep["S1"] = s1(im, Rt, a.out)
    r = random.Random(a.seed)
    rig1 = DispatchRig()
    rep["E1"], obs1 = e1(rig1, r, a.n1, a.out)
    rig2 = ApplyRig()
    rep["E2"], obs2 = e2(rig2, r, a.n2)
    rep["ALT"] = alternatives(obs1, obs2, rig1)
    rep["fails"] = FAILS
    P("== meaning table (model MEANING)")
    for k, v in sorted(PL.MEANING.items()): P("  %-5s %s" % (hex(k), " | ".join(v)))
    js = json.dumps(rep, indent=1, sort_keys=True, default=str).encode()
    open(os.path.join(a.out, "report.json"), "wb").write(js)
    open(os.path.join(a.out, "log.txt"), "w").write("\n".join(LOG) + "\n")
    P("report sha256 %s" % hashlib.sha256(js).hexdigest())
    P("RESULT: %d failed checks" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
