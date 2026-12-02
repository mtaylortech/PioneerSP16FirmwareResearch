#!/usr/bin/env python3
"""H009 — trigger types 0, 8, 9, 10, 11, 12, 15 (cycle 009). Own code; reads target/EP085_Main_R_fw160 read-only.

S1  consumer inventory (static, method-backed):
    a) every `ldr rX,[rY,#8]` inside the step-path functions (setRealTimeSequenceData, processBlock incl. the retrigger loop,
       collect, stepTime, processStep, dispatcher) and the StepData cluster, classified (type / SwitchableObject cell / vtable
       slot / container or record field / frame);
    b) a flow-sensitive taint of the type value through every receiver body and every Sequencer function that loads it:
       each instruction that tests, derives, stores or passes it is listed and compared with the expected list;
    c) whole-.text scans: loads of the PPM latched type +0x2c4 in the player/MIDI/LFO code; every `+8` load that is compared,
       tested or jump-tabled with a type-like immediate; the 9/10/12 subset classified;
    d) instruction-text assertions at every address the behaviour table relies on.
S2  producer inventory: StepData(type) ctor 0x350600 call sites with r1 resolved; stores of a type into the step matrix;
    constant 9-12 -> [r,#8] stores; armflow census of the step editor (root -> vt+0x30) over every function (setter ISE 9 =
    vt+0x24 / getter ISE 10 = vt+0x28 / setStep), escapes of that pointer, primary vt+0x140 (slot 80) calls; realtime handler
    and Sequencer sites that build types 0/8/15.
E1  real dispatcher 0x199ae0 + real receivers (PPM s3/s4/s5, LfoProcessor s2/s4/s5, TrackUnit s2/s4, MIDI formatter s2/s4,
    two InsertFxParameterManager slot 2 = real 0x1263f4 with recorded processor slot 54 and lock slot vt+0x18, ITrack mute chain)
    vs models/trigtypes.dispatch: every receiver byte + every recorded call.
E2  real PPM trigger-apply 0x15f5cc (+0x15edec) with the PlayerUnit setters intercepted vs trigtypes.ppm_apply.
E3  real Sequencer::processStep 0x19412c on a real Sequencer (real ctor + prepareToPlay, stopped) vs trigtypes.process_step:
    retrigger record, last-step copies, flags words, the +0x1cc track vector, and the dispatch.
E4  real processBlock with one step of each type (lock 11 = 4) on seven tracks: which steps produce retrigger repeats, and
    the type the repeats carry.
ALT alternative type laws evaluated against the E1-E3 observations (each must disagree).

Usage: .venv/bin/python harness/H009_trigger_types.py [--out DIR] [--n1 N] [--n2 N] [--n3 N] [--seed S]
"""
import argparse, collections, hashlib, json, math, os, random, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
sys.path.insert(0, HERE)
import darwin_ctr_fix                                          # noqa: E402
darwin_ctr_fix.install()
import emu                                                     # noqa: E402
from emu import d2u, u2d                                       # noqa: E402
import sp16img, armsweep, armflow                              # noqa: E402
from standins import make_emu, fake_obj, pyfn, rd_d, wr_d, dargs    # noqa: E402
import stepdata as SD                                          # noqa: E402
import paramlocks as PL                                        # noqa: E402
import trigtypes as TT                                         # noqa: E402
import H008_paramlocks as H8                                   # noqa: E402  (our cycle-008 rig: DispatchRig, random fixtures)
import H003_step_time as H3                                    # noqa: E402  (our cycle-003 rig: real Sequencer, StepRig)

DISPATCH, PROCSTEP, PPM_APPLY, IFPM_S2 = 0x199ae0, 0x19412c, 0x15f5cc, 0x1263f4
T_TABLE = 0x8ab198
VALID = TT.VALID
LOG, FAILS = [], []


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
    # dispatcher: type loaded once, passed verbatim; FX managers get 8 when muted (ITrack vt+0x30 -> vt+0x30)
    0x199b00: "ldr sb, [r2, #8]", 0x199d7c: "moveq r2, sb", 0x199d80: "movne r2, #8", 0x199efc: "movne r2, #8",
    # processStep: t == 0 clears the record; bit 4 (lsl #29 sign) starts it; pattern/realtime/note-off/repeat flags
    0x194140: "ldr r1, [r2, #8]", 0x191554: "mov ip, #0xf", 0x19155c: "str ip, [sp, #0x190]", 0x191524: "mov r1, #0xb",
    0x191528: "mov r2, #1", 0x191540: "ldr r3, [r5, #0xc]", 0x191ee0: "mov r3, #2", 0x191c98: "mov r3, #0",
    0x1904a4: "mov r3, #1", 0x190768: "mov r3, #3",
    # processBlock MIDI note-off: static StepData(0) at 0xf5371c, step = +0x280, track = t, flags 0
    0x191b00: "ldr r5, [r1]", 0x191b04: "ands r5, r5, #1", 0x191b08: "beq #0x192084", 0x1920a0: "mov r1, r5",
    0x1920a4: "bl #0x350600", 0x191b20: "str r1, [r3, #8]", 0x191c60: "str r6, [sl, #4]", 0x191ca0: "bl #0x19412c",
    0x191b68: "cmp r0, #2", 0x191bd4: "bl #0x3533bc",
    # setRealTimeSequenceData: type 0 = release, type 8 does not overwrite a stored 15
    0x1903dc: "ldr sb, [r5, #8]", 0x1903e0: "cmp sb, #0", 0x190b9c: "ldr r3, [r6, #8]", 0x190ba0: "cmp r3, #0xf",
    # PPM latch / apply
    0x15660c: "str r2, [r0, #0x2c4]", 0x15f5e0: "ldr r5, [r0, #0x2c4]", 0x15f5ec: "cmp r5, #0", 0x15f604: "bl #0x16392c",
    0x15f66c: "ands r6, r5, #8", 0x15f670: "andeq sb, r5, #4", 0x15f6b8: "tst r5, #1", 0x15f6ac: "ldrb r3, [r3, #0x46]",
    0x15f738: "ands sb, r5, #4", 0x15f798: "bl #0x15edec", 0x15f718: "bl #0x1641a4",
    # LFO, MIDI formatter, FX managers, TrackUnit, no-op bases
    0x13163c: "tst r2, #2", 0x131660: "cmp r2, #0xf", 0x1316bc: "cmp r2, #0xb", 0x131714: "cmp r2, #0xb",
    0x131694: "strb r3, [r0, #0x14c]", 0x14bdf4: "cmp r2, #0", 0x14be08: "strbeq r3, [r0, #0x92]", 0x14be10: "cmp r2, #0xf",
    0x14be18: "strbne r3, [r0, #0x94]", 0x1263f4: "cmp r2, #0xb", 0x1263f8: "cmpne r2, #0xf", 0x126414: "ldr r3, [r3, #0xd8]",
    0x1c7a68: "ldr ip, [r0, #0x120]", 0x11fcd0: "bx lr", 0x11fc44: "bx lr",
    # slot 80 setter stores verbatim; slot 81 getter; checkValidity
    0x19c1a8: "str r7, [r5, #8]", 0x1971c8: "ldr r0, [r5, #8]", 0x35476c: "movw r2, #0x9f01",
    # UI readers: 0x3115c4 colour (15->0, 11->1, 8->2), 0x31166c 2-bit LED (15->1, 11->2, 8->3), 0x2fb874 edit index
    0x311634: "cmp r3, #0xb", 0x311640: "cmp r3, #0xf", 0x31164c: "cmp r3, #8", 0x311724: "cmp r3, #0xb",
    0x31172c: "cmp r3, #0xf", 0x311734: "cmp r3, #8", 0x2fb928: "cmp r3, #0xf", 0x2fb934: "cmp r3, #0xb", 0x2fb93c: "cmp r3, #8",
    # slot 109 (pitch offset on lock 0): only 15 vs other
    0x190e88: "ldr r1, [r1, #8]", 0x190e8c: "cmp r1, #0xf",
    # realtime handler type constants (ctor 0x350600 r1)
    0x16b778: "mov r1, #0xf", 0x16bda4: "mov r1, #0", 0x1985b8: "mov r0, sp",
}

# (function, start, end) ranges for the step-path +8 inventory (ends = .ARM.exidx extents)
STEP_FUNCS = [("setRealTimeSequenceData", 0x1901b8, 0x190e5c), ("slot109_pitchOffset", 0x190e64, 0x190f58),
              ("processBlock", 0x191218, 0x1923b8), ("collect", 0x19386c, 0x193e68), ("stepTime", 0x19401c, 0x19412c),
              ("processStep", 0x19412c, 0x1947cc), ("dispatcher", 0x199ae0, 0x19a6b0)]
TYPE_LOADS = {0x1903dc: "setRealTime: incoming step type (== 0 release; == 8 test later)",
              0x190b9c: "setRealTime: stored step type == 15 (8 does not overwrite FULL)",
              0x190e88: "slot 109: type == 15 (pitch base)",
              0x194140: "processStep: type (== 0, bit 4)", 0x199b00: "dispatcher: type, passed verbatim"}
# +8 loads in those ranges that are not the step type, classified by the following instructions (rules) or by hand (MANUAL)
MANUAL_NONTYPE = {
    0x19143c: "retrigger record count (+0x2a0) via r5 = record+0x298", 0x191570: "retrigger record count decrement",
    0x191d24: "juce::Array size (pending list)", 0x191db0: "juce::Array size (candidate vector)",
    0x191e10: "frame", 0x191e34: "frame", 0x191ea0: "frame", 0x191f60: "juce::Array size (push)", 0x192018: "juce::Array size (push)",
    0x1922a0: "juce::Array size (push)", 0x19235c: "juce::Array size (push)", 0x192440: "static guard word (tst #1)",
    0x1903dc: None, 0x194404: "juce::Array size (+0x1cc vector)", 0x1944a4: "juce::Array size (+0x1cc vector)",
    0x194788: "juce::Array size (+0x1cc vector)", 0x19268c: "AsyncTaskBox listener pointer", 0x1902d4: "AsyncTaskBox listener pointer",
}


def classify_load(S, k, base):
    """rule-based class of `ldr rX,[base,#8]` at S[k]."""
    a, m, o = S[k]
    rx = o.split(",")[0].strip()
    if base == "sp": return "frame"
    n1 = S[k + 1][1:]; n2 = S[k + 2][1:]
    if n1 == ("ldr", "%s, [%s]" % (rx, rx)) and re.match(r"cmp %s, #0x10" % rx, " ".join(n2)):
        return "SwitchableObject index cell"
    for j in range(k + 1, k + 7):
        if S[j][1] == "blx" and S[j][2].strip() == rx: return "vtable slot 2 (vt+8) call"
        if S[j][2].split(",")[0].strip() == rx: break
    return None


def taint(im, S, A, start, end, seeds, max_iter=40000):
    """Flow-sensitive taint of a value through [start,end). seeds: {pc: reg} (taint reg *after* pc executes; pc == start with a
    reg seeds the entry). Returns sorted list of (addr, text, kind) for every instruction that reads a tainted location."""
    REGS = {"r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "sb", "sl", "fp", "ip", "lr"}
    work = []; seen = {}; uses = {}
    for pc, reg in seeds.items():
        if pc == start and reg.startswith("entry:"):
            work.append((start, frozenset([reg[6:]])))
    entry_seeds = {pc: reg for pc, reg in seeds.items() if not reg.startswith("entry:")}
    if not work: work.append((start, frozenset()))
    it = 0
    while work and it < max_iter:
        it += 1
        a, st = work.pop()
        if a not in A or not (start <= a < end): continue
        if seen.get(a) is not None and st <= seen[a]: continue
        st = st | (seen.get(a) or frozenset()); seen[a] = st
        _, m, o = S[A[a]]
        w = struct.unpack_from("<I", im.data, im.off(a))[0]; cond = (w >> 28) not in (0xe, 0xf)
        base = m[:-2] if cond and len(m) > 2 and m[-2:] in ("eq", "ne", "hi", "ls", "ge", "lt", "gt", "le", "mi", "pl", "cs", "cc", "vs", "vc", "hs", "lo") else m
        ops = [x.strip() for x in re.split(r",(?![^\[]*\])(?![^{]*\})", o)] if o else []
        regs_read = set(re.findall(r"\b(r\d+|sb|sl|fp|ip|lr)\b", o))
        dst = ops[0] if ops else None
        new = set(st)
        kind = None
        mem = re.search(r"\[sp, #(0x[0-9a-f]+|\d+)\]", o)
        slot = ("sp#%s" % mem.group(1)) if mem else None
        if base.startswith(("cmp", "cmn", "tst", "teq")):
            if regs_read & st: kind = "test"
        elif base.startswith("str"):
            if dst in st: kind = "store"; (new.add(slot) if slot else None)
            elif slot and not cond: new.discard(slot)
        elif base.startswith(("ldr", "ldm", "pop", "push", "stm", "vldr", "vstr")):
            if base.startswith("ldr") and dst in REGS:
                if slot and slot in st: kind = "reload"; new.add(dst)
                elif not cond: new.discard(dst)
            if base.startswith(("ldm", "pop")):
                for r_ in re.findall(r"\b(r\d+|sb|sl|fp|ip|lr)\b", o.split("{")[-1]): new.discard(r_)
        elif base in ("bl", "blx"):
            used = [r_ for r_ in ("r0", "r1", "r2", "r3") if r_ in st]
            if used: kind = "call-arg %s -> %s" % (",".join(used), o)
            for r_ in ("r0", "r1", "r2", "r3", "ip", "lr"): new.discard(r_)
        elif base in ("b", "bx"):
            if base == "bx" and regs_read & st: kind = "branch-reg"
        elif base.startswith("vmov") or base.startswith("vcvt"):
            if regs_read & st: kind = "fp-move"
        elif dst in REGS or dst == "pc":
            src = set(re.findall(r"\b(r\d+|sb|sl|fp|ip|lr)\b", ",".join(ops[1:])))
            if src & st:
                kind = "derive"
                if dst == "pc": kind = "jump-table"
                new.add(dst)
            elif not cond and dst in new: new.discard(dst)
            if m.endswith("s") and src & st and base not in ("mov", "movs"): kind = "derive+flags"
        if a in entry_seeds: new.add(entry_seeds[a])
        if kind: uses[a] = (a, "%s %s" % (m, o), kind)
        new = frozenset(new)
        nxt = a + 4
        term = False
        if base == "b":
            t_ = int(ops[0][1:], 16)
            work.append((t_, new)); term = not cond
        elif base == "bx" or (base.startswith("pop") and "pc" in o) or (base.startswith("ldm") and "pc" in o) or dst == "pc":
            term = not cond
        if not term: work.append((nxt, new))
    return sorted(uses.values())


TAINTS = [  # (name, start, end, seeds, expected tests/derives (address -> text substring))
    ("PPM_s3_latch", 0x1565f8, 0x156624, {0x1565f8: "entry:r2"}, {0x15660c: "store"}),
    ("PPM_apply", 0x15f5cc, 0x15f9b8, {0x15f5e0: "r5"}, {0x15f5ec: "test", 0x15f66c: "derive+flags", 0x15f670: "derive",
                                                       0x15f6b8: "test", 0x15f730: "derive", 0x15f738: "derive+flags"}),
    ("LFO_s2", 0x13163c, 0x131730, {0x13163c: "entry:r2"}, {0x13163c: "test", 0x131660: "test", 0x131684: "derive",
                                                            0x1316a8: "test", 0x1316bc: "test", 0x1316ec: "test",
                                                            0x131700: "derive", 0x131714: "test"}),
    ("MTOF_s2", 0x14bdf4, 0x14be70, {0x14bdf4: "entry:r2"}, {0x14bdf4: "test", 0x14be04: "store", 0x14be10: "test"}),
    ("IFPM_s2", 0x1263f4, 0x12642c, {0x1263f4: "entry:r2"}, {0x1263f4: "test", 0x1263f8: "test"}),
    ("TrackUnit_s2", 0x1c7a68, 0x1c7a88, {0x1c7a68: "entry:r2"}, {}),
    ("processStep", 0x19412c, 0x1947cc, {0x194140: "r1"}, {}),
    ("dispatcher", 0x199ae0, 0x19a6b0, {0x199b00: "sb"}, {}),
    ("setRealTime_incoming", 0x1901b8, 0x190e5c, {0x1903dc: "sb"}, {}),
]


def s1(im, out):
    P("== S1 consumer inventory (static)")
    bad = [(hex(a), t, ins_at(im, a)) for a, t in sorted(ASSERT.items()) if ins_at(im, a) != t]
    check(not bad, "%d instruction-text assertions: %d differ %s" % (len(ASSERT), len(bad), bad[:4]))
    S = armsweep.sweep(im, os.path.join(out, "cache"))["ins"]
    A = {a: k for k, (a, m, o) in enumerate(S)}
    res = {"asserts": len(ASSERT)}
    # ---- a) step-path +8 loads
    inv = []; unclassified = []
    for nm, s, e in STEP_FUNCS:
        for k in range(A[s], len(S)):
            a, m, o = S[k]
            if a >= e: break
            mm = re.match(r"ldr\w*$", m) and re.match(r"(\w+), \[(\w+), #8\]$", o)
            if not mm: continue
            if a in TYPE_LOADS: cls = "TYPE: " + TYPE_LOADS[a]
            else:
                cls = classify_load(S, k, mm.group(2)) or MANUAL_NONTYPE.get(a)
            if not cls: unclassified.append((hex(a), nm, o))
            inv.append((hex(a), nm, "%s %s" % (m, o), cls))
    ntype = sum(1 for x in inv if x[3] and x[3].startswith("TYPE"))
    P("  a) step-path +8 loads: %d, of which step-type loads %d: %s" % (len(inv), ntype, [x[0] for x in inv if x[3] and x[3].startswith("TYPE")]))
    for x in inv: P("     %s %-24s %-24s %s" % x)
    check(not unclassified and ntype == len(TYPE_LOADS),
          "every +8 load in the step-path functions is classified (unclassified %s); the type is loaded only at %s"
          % (unclassified, sorted(hex(a) for a in TYPE_LOADS)))
    clu = []
    for k in range(A[0x350010], len(S)):
        a, m, o = S[k]
        if a >= 0x356000: break
        if re.match(r"ldr\w*$", m) and re.match(r"\w+, \[(r\d+|sb|sl|fp|ip), #8\]$", o):
            clu.append((hex(a), hex(im.func_of(a)[0]), "%s %s" % (m, o), "; ".join("%s %s" % S[j][1:] for j in range(k + 1, k + 3))))
    known = {"0x350b6c": "copy-ctor copies", "0x350e40": "operator= copies", "0x351358": "isSameTrigger equality",
             "0x35135c": "isSameTrigger equality", "0x351560": "copyWithFlags copies", "0x35475c": "checkValidity mask"}
    stepdata_fns = {0x34ff50, 0x3546d8}
    sd_loads = [c for c in clu if int(c[1], 16) in stepdata_fns]
    P("  a') StepData-record +8 loads in the cluster (record functions): %s" % [(c[0], known.get(c[0], "?")) for c in sd_loads])
    check(all(c[0] in known for c in sd_loads),
          "cluster: the type field is only copied (copy-ctor/operator=/copyWithFlags), compared for equality (isSameTrigger) "
          "or masked (checkValidity) — no per-type branch")
    res["inventory"] = inv; res["cluster"] = clu
    # ---- b) taints
    P("  b) taint of the type value through each consumer (every instruction that reads it):")
    tres = {}
    for nm, s, e, seeds, exp in TAINTS:
        u = taint(im, S, A, s, e, seeds)
        tres[nm] = [(hex(a), t_, k_) for a, t_, k_ in u]
        P("     %-22s %s" % (nm, [(hex(a), t_, k_) for a, t_, k_ in u]))
        missing = [hex(a) for a, kd in exp.items() if not any(x[0] == a and x[2].startswith(kd) for x in u)]
        check(not missing, "%s: expected uses present (missing %s)" % (nm, missing))
    res["taint"] = tres
    # processStep / dispatcher: the only tests on the type
    ps = [x for x in tres["processStep"] if x[2].startswith(("test", "derive"))]
    check(sorted(x[1] for x in ps if x[2] != "test" or "r1" in x[1]) == ["cmp r1, #0", "ubfx r7, r1, #2, #1"]
          and all(x[1] == "cmp r7, #0" for x in ps if x[2] == "test" and "r1" not in x[1]),
          "processStep reads the type only as t == 0 (cmp r1,#0) and bit 4 (ubfx r7,r1,#2,#1; r7 tested 3x): %s" % ps)
    dp = [x for x in tres["dispatcher"] if x[2].startswith(("test", "derive+flags", "jump-table"))]
    check(not dp, "dispatcher never tests the type (only moves/passes it): %s" % dp)
    tu = tres["TrackUnit_s2"]
    check(not tu, "TrackUnit slot 2 never reads the type: %s" % tu)
    # ---- c) whole-.text scans
    lo, hi = 0x12f000, 0x170000
    l2c4 = [(hex(a), "%s %s" % (m, o)) for a, m, o in S if lo <= a < hi and re.match(r"ldr\w*$", m)
            and re.match(r"\w+, \[(r\d+|sb|sl|fp|ip|lr), #0x2c4\]$", o)]
    check([x[0] for x in l2c4] == ["0x15f5e0"], "PPM latched type +0x2c4 is read only by 0x15f5cc in 0x12f000-0x170000: %s" % l2c4)
    REG = r"(r\d+|sb|sl|fp|ip|lr)"
    hits = []
    for k, (a, m, o) in enumerate(S):
        mm = m == "ldr" and re.match(REG + r", \[" + REG + r", #8\]$", o)
        if not mm: continue
        rx = mm.group(1)
        for j in range(k + 1, min(k + 9, len(S))):
            aj, mj, oj = S[j]
            if aj - S[j - 1][0] != 4: break
            p = [x.strip() for x in oj.split(",")]
            uses = rx in [q.strip("[]") for q in p[1:]] or (mj.startswith(("cmp", "cmn", "tst", "teq")) and p[0] == rx)
            if uses and (re.match(r"(cmp|cmn|tst|teq|ubfx|and|lsl|sub|rsb|bic)", mj) or (p[0] == "pc")):
                c = re.search(r"#(0x[0-9a-f]+|\d+)$", oj)
                hits.append((a, aj, mj, oj, int(c.group(1), 0) if c else None))
            if p and p[0] == rx and not mj.startswith(("cmp", "cmn", "tst", "teq", "str")): break
            if mj in ("bl", "blx", "bx") or mj.startswith("pop"): break
    jt = [h for h in hits if h[3].startswith("pc")]
    sel = [h for h in hits if h[2].startswith(("cmp", "cmn", "sub", "rsb")) and h[4] in (9, 10, 12)]
    fn = collections.defaultdict(list)
    for h in sel: fn[im.func_of(h[0])[0]].append(h)
    cls = {}
    for f, L in fn.items():
        paired = all(any(re.search(r"#0xc\]$", S[A[h[0]] - q][2]) for q in range(1, 5)) for h in L)
        if paired: cls[hex(f)] = "struct field pair (+0xc and +8 both compared with 12) - not StepData"
        elif hex(f) == "0x1feff8": cls[hex(f)] = "load before a function boundary (0x1ff000 starts the next function) - false hit"
        elif f >= 0x700000: cls[hex(f)] = "library code (>= 0x700000), no StepData API call"
        else: cls[hex(f)] = None
    P("  c) +8 loads compared with 9/10/12 anywhere in .text: %d sites in %d functions: %s" % (len(sel), len(fn), cls))
    check(all(cls.values()), "no StepData consumer compares the type with 9, 10 or 12 (all %d hits classified as non-StepData)" % len(sel))
    ftypes = collections.defaultdict(set)
    for h in hits:
        if h[2].startswith("cmp") and h[4] in (8, 11, 15): ftypes[hex(im.func_of(h[0])[0])].add(h[4])
    stepfns = {k: sorted(v) for k, v in ftypes.items() if {11, 15} <= v or {8, 15} <= v}
    P("     functions comparing a +8 load with 15 and 11/8 (StepData consumers): %s" % stepfns)
    jtc = {}
    for h in jt:
        prev = S[A[h[1]] - 1][2]
        mm = re.match(r"\w+, #(0x[0-9a-f]+|\d+)$", prev)
        jtc[hex(h[1])] = ("%d-case switch (%s) - cannot separate types 8..15" % (int(mm.group(1), 0) + 1, prev)
                          if mm and int(mm.group(1), 0) < 8 else None)
    P("     jump tables fed by a +8 load (ldr/add pc within 8 instructions): %s" % jtc)
    check(all(jtc.values()), "no jump table can dispatch on the step type (every +8-fed table has < 8 cases)")
    res["scan"] = {"cmp_9_10_12": cls, "type_consumers_15_11_8": stepfns, "ppm_2c4": l2c4, "jt": [hex(h[1]) for h in jt]}
    # pool constant used by processStep's stopped-path record time
    v60 = struct.unpack_from("<d", im.data, im.off(0x194544 + 8 + 0x25c))[0]
    check(v60 == 60.0, "processStep stopped-path constant @0x%x = %r" % (0x194544 + 8 + 0x25c, v60))
    return res, S, A


# ============================================================================================================ S2
def back_r1(im, site, n=24):
    """r1 at a bl site by backward scan (mov/mvn #imm; mov r1, rX chases rX)."""
    reg = "r1"; a = site - 4
    for _ in range(n):
        t = ins_at(im, a) or ""
        mm = re.match(r"(\w+) (\w+), (.*)$", t)
        if t.startswith(("bl ", "blx ")): return ("call-before", hex(a))
        if mm and mm.group(2) == reg:
            if mm.group(1) in ("mov", "mvn") and mm.group(3).startswith("#"):
                v = int(mm.group(3)[1:], 0); return (~v if mm.group(1) == "mvn" else v, hex(a))
            if mm.group(1) == "mov" and re.match(r"^(r\d+|sb|sl|fp|ip)$", mm.group(3)): reg = mm.group(3)
            else: return (t, hex(a))
        a -= 4
    return ("?", None)


MANUAL_CTOR = {0x1920a4: (0, "processBlock: r5 = guard & 1 == 0 on this path (beq @0x191b08) -> static MIDI note-off step"),
               0x1985c0: (0, "stop slot 0x198558: r5 = 0 (@0x198564); the local step is never passed on (only sp use is the ctor)"),
               0x194c98: (15, "Sequencer ctor: r1 = 15 @0x194ac8"), 0x19570c: (None, "unused twin ctor 0x195294"),
               0x1d3aec: (15, "r1 = 15 @0x1d3a90"), 0x1d93ec: (15, "r1 = 15 @0x1d9388"), 0x1da854: (15, "r1 = 15 @0x1da7f0"),
               0x1db0c8: (15, "r1 = 15 @0x1db080")}
REALTIME = {0x16b768: "RealtimeTriggerHandler::triggerSoundInternal", 0x16bbd4: "RealtimeTriggerHandler::stopSound",
            0x16bf3c: "RealtimeTriggerHandler::holdParameters (1)", 0x16c294: "RealtimeTriggerHandler::holdParameters (2)",
            0x16b030: "RealtimeTriggerHandler::resetParameters"}


def s2(im, S, A, out):
    P("== S2 producer inventory (static)")
    res = {}
    rows = []
    for site, tgt, kind in im.direct_calls():
        if tgt == 0x350600 and kind == "bl":
            v, at = back_r1(im, site)
            if site in MANUAL_CTOR: v, note = MANUAL_CTOR[site]
            else: note = REALTIME.get(im.func_of(site)[0], "")
            rows.append((hex(site), hex(im.func_of(site)[0]), v, note))
    cnt = collections.Counter(str(r[2]) for r in rows)
    P("  StepData(type) ctor 0x350600: %d direct calls, type argument counts %s" % (len(rows), dict(cnt)))
    for r in rows:
        if r[2] != 15: P("     %s in %s: type %s  %s" % r)
    check(len(rows) == 125 and set(cnt) <= {"15", "8", "0", "None"} and all(isinstance(r[2], int) or r[2] is None for r in rows),
          "every ctor call site resolved; type arguments only 15 / 8 / 0 (no 9, 10, 11, 12)")
    # stores into the step matrix (record = tracks[t] + 0x98*s via mla/mul)
    mat = []
    for k, (a, m, o) in enumerate(S):
        mm = re.match(r"str\w*$", m) and re.match(r"(\w+), \[(\w+), #8\]$", o)
        if not mm: continue
        for j in range(k - 1, max(k - 24, 0), -1):
            if S[j][2].startswith(mm.group(2) + ","):
                if S[j][1] in ("mla", "mul", "mlas"): mat.append((hex(a), hex(im.func_of(a)[0]), o, S[j][1], S[j][2]))
                break
    P("  +8 stores into mla/mul-addressed records: %s" % mat)
    check([x[0] for x in mat if x[1] != "0x5b3ca0"] == ["0x19c1a8"],
          "the only store of a type into the step matrix is slot 80 0x19c1a8 (0x5b3d40 is a strb in non-Sequencer code)")
    # constant 9..12 stored at [r,#8]
    REG = r"(r\d+|sb|sl|fp|ip|lr)"
    cst = []
    for k, (a, m, o) in enumerate(S):
        mm = re.match(r"(mov|movw)\w*$", m) and re.match(REG + r", #(0x[0-9a-f]+|\d+)$", o)
        if not mm or int(mm.group(2), 0) not in (9, 10, 11, 12): continue
        for j in range(k + 1, min(k + 9, len(S))):
            aj, mj, oj = S[j]
            if aj - S[j - 1][0] != 4: break
            if re.match(r"str\w*$", mj) and re.match(mm.group(1) + r", \[" + REG + r", #8\]$", oj):
                cst.append((hex(aj), hex(im.func_of(aj)[0]), int(mm.group(2), 0))); break
            if oj.split(",")[0].strip() == mm.group(1): break
    P("  constant 9..12 -> [r,#8] stores: %s (0xe1edc DSP object init, 0x1d0028 0x10-byte heap node, 0x5b0ce4 library memcpy)" % cst)
    check(sorted(x[1] for x in cst) == ["0x1d0028", "0x5b0ce4", "0xe1edc"], "no constant 9/10/11/12 is stored into a StepData")
    # armflow census of the step editor (root getter -> vt+0x30) and of primary slot 80/81 calls
    F = armflow.Flow(im); st = im.starts(); lo, hi = im.sec[".text"]
    vc = collections.Counter(); esc = []; prim = []; nf = 0
    for k in range(len(st) - 1):
        s, e = st[k], st[k + 1]
        if not (lo <= s < hi) or e - s > 0x6000: continue
        nf += 1
        for v in F.analyse(s, e):
            o = v.get("obj") or ""
            if v["kind"] == "vcall" and o == "R.0x30": vc[v["off"]] += 1
            if v["kind"] == "escape" and "R.0x30" in o.split(","): esc.append(hex(v["site"]))
            if v["kind"] == "vcall" and v["off"] in (0x140, 0x144): prim.append((hex(v["site"]), hex(s), hex(v["off"]), o))
    P("  armflow over %d functions: step-editor (root vt+0x30) vcall offsets %s; escapes %s; primary vt+0x140/0x144 calls %s"
      % (nf, sorted((hex(a), b) for a, b in vc.items()), esc, prim))
    check(vc.get(0x24, 0) == 0 and vc.get(0x8, 0) == 0 and not esc and [p for p in prim if p[2] == "0x140"] == [("0x19a714", "0x19a6f4", "0x140", "r0+0x14")],
          "no tracked call of ISE 9 (setTriggerType, vt+0x24) or ISE 2 (setStep, vt+8); the editor pointer never escapes; the only "
          "primary slot-80 call is the setter's own task run 0x19a714")
    res.update({"ctor_sites": rows, "matrix_stores": mat, "const_9_12": cst, "ise_census": {hex(a): b for a, b in vc.items()},
                "escapes": esc, "primary_80_81": prim})
    return res


# ============================================================================================================ E1
class TypeRig(H8.DispatchRig):
    """cycle-008 rig + ITrack mute chain + two FX managers whose slot 2 is the real 0x1263f4."""
    def __init__(self):
        super().__init__()
        e = self.e
        self.mute = [0]
        self.mixer = fake_obj(e, "H9Mixer", {12: lambda em: em.setr(0, self.mute[0])}, size=0x40)
        self.itrack = fake_obj(e, "H9ITrack", {16: lambda em: em.setr(0, self.ttype[0]), 12: lambda em: em.setr(0, self.mixer)},
                               size=0x40)
        self.calls = []
        self.mgr, self.proc = [], []
        for u in (0, 1):
            pr = fake_obj(e, "H9Proc%d" % u, {54: (lambda uu: lambda em: self.calls.append(("fx54", uu, em.r(1), em.r(2))))(u)},
                          size=0x40)
            vt = e.malloc(4 * 40)
            for k in range(40): e.w32(vt + 4 * k, e._trap("UNMODELLED H9IFPM%d.vt+0x%x" % (u, 4 * k)))
            e.w32(vt + 8, IFPM_S2)
            e.w32(vt + 0x18, pyfn(e, "H9IFPM%d.vt+0x18" % u,
                                  (lambda uu: lambda em: self.calls.append(("fxlock", uu, em.r(1), em.r(2), em.r(3))))(u)))
            self.mgr.append((e.malloc(0x100), vt)); self.proc.append(pr)

    def run9(self, sd, ttrack, offset, stk, init, data, mute):
        e = self.e; b = self.buf
        self.ttype[0] = ttrack; self.mute[0] = mute; self.side.clear(); self.calls.clear()
        for k in ("ppm", "pu", "lfo", "tu", "mtof"): e.wr(b[k], init[k])
        for k in ("pan", "vol", "send"): e.wr(b["tu_" + k], init["tu_" + k])
        e.w32(b["ppm"], H8.VT_PPM); e.w32(b["ppm"] + 0x28, b["pu"]); e.w32(b["lfo"] + 0x90, H8.VT_LFO90)
        e.w32(b["tu"] + 0xa0, H8.VT_TUA0)
        e.w32(b["tu"] + 0x11c, b["tu_pan"]); e.w32(b["tu"] + 0x120, b["tu_vol"]); e.w32(b["tu"] + 0x124, b["tu_send"])
        e.w32(b["mtof"], H8.VT_MTOF); e.w32(b["mtof"] + 0x98, self.so_mtd); e.w32(b["mtof"] + 0x9c, self.so_seq)
        e.wr(self.cc1, b"".join(struct.pack("<I", data["cc1"].get(o, 0)) for o in range(0, 0x70, 4)))
        e.wr(self.cc2, b"".join(struct.pack("<I", data["cc2"].get(o, 0)) for o in range(0, 0x70, 4)))
        e.w32(self.seqd + 0x34, data["transpose"])
        for u in (0, 1):
            mg, vt = self.mgr[u]; e.wr(mg, init["fx%d" % u]); e.w32(mg, vt); e.w32(mg + 0x1c, self.proc[u])
        t = struct.unpack_from("<i", sd, 0)[0]
        T = self.T; e.wr(T, b"\0" * 0x284)
        e.w32(T + 4 + 4 * t, self.itrack)
        e.w32(T + 0x44 + 4 * t, b["ppm"]); e.w32(T + 0x84 + 4 * t, b["ppm"]); e.w32(T + 0x144 + 4 * t, b["lfo"] + 0x90)
        e.w32(T + 0x184 + 4 * t, b["tu"] + 0xa0)
        e.w32(T + 0xc4 + 8 * t, self.mgr[0][0]); e.w32(T + 0xc8 + 8 * t, self.mgr[1][0])
        for o in (0x1c4, 0x204, 0x244): e.w32(T + o + 4 * t, b["mtof"])
        sdp = getattr(self, "_sdp", None) or e.malloc(0x98); self._sdp = sdp
        e.wr(sdp, sd)
        e.call(DISPATCH, T, offset, sdp, 0, stack_args=stk)
        out = {k: bytearray(e.rd(b[k], self.SIZES[k])) for k in ("ppm", "pu", "lfo", "tu", "mtof")}
        for k in ("pan", "vol", "send"): out["tu_" + k] = bytearray(e.rd(b["tu_" + k], 0x24))
        for u in (0, 1): out["fx%d" % u] = bytearray(e.rd(self.mgr[u][0], 0x100))
        return out, [s[0] for s in self.side], list(self.calls)


def model9(sd, ttrack, offset, stk, init, data, mute, rig, T, ttmod=TT):
    R = {k: bytearray(v) for k, v in init.items()}
    b = rig.buf
    struct.pack_into("<I", R["ppm"], 0, H8.VT_PPM); struct.pack_into("<I", R["ppm"], 0x28, b["pu"])
    struct.pack_into("<I", R["lfo"], 0x90, H8.VT_LFO90); struct.pack_into("<I", R["tu"], 0xa0, H8.VT_TUA0)
    struct.pack_into("<III", R["tu"], 0x11c, b["tu_pan"], b["tu_vol"], b["tu_send"])
    struct.pack_into("<I", R["mtof"], 0, H8.VT_MTOF); struct.pack_into("<II", R["mtof"], 0x98, rig.so_mtd, rig.so_seq)
    for u in (0, 1):
        struct.pack_into("<I", R["fx%d" % u], 0, rig.mgr[u][1]); struct.pack_into("<I", R["fx%d" % u], 0x1c, rig.proc[u])
    calls = ttmod.dispatch(sd, ttrack, offset, stk, R, data, bool(mute), T)
    side = [c[0] for c in calls if c[0] == "note_defaults"]
    fx = [c for c in calls if c[0] != "note_defaults"]
    return R, side, fx


def rnd_sd9(r, ttrack, t):
    sd = bytearray(H8.rnd_sd(r, ttrack))
    struct.pack_into("<i", sd, 8, t)
    for j in range(12):                         # FX lock idx bytes: keep (23..34), -1, or a random FxParamIndex 0..71 / > 71
        c = r.random()
        if c < 0.3: sd[0x68 + 4 * j] = 0xff
        elif c < 0.6: sd[0x68 + 4 * j] = r.randint(0, 71)
        elif c < 0.65: sd[0x68 + 4 * j] = r.randint(72, 127)
    return bytes(sd)


def e1(rig, r, n, T):
    P("== E1 real dispatcher 0x199ae0 + real receivers incl. FX managers (real 0x1263f4) vs trigtypes.dispatch (%d cases)" % n)
    bad = []; cats = collections.Counter(); h = hashlib.sha256(); obs = []
    eff = collections.defaultdict(collections.Counter)
    for i in range(n):
        t = VALID[i % 7]; ttrack = (i // 7) % 4
        sd = rnd_sd9(r, ttrack, t)
        offset = r.randint(0, 63)
        dd = d2u(r.choice([0.0, 0.125, 1.0 / 6, 0.25, 3.0])); stk = (dd & 0xffffffff, dd >> 32)
        data = {"transpose": r.choice([0, 12, -12]) & 0xffffffff,
                "cc1": {o: r.choice([0, 1, 64, 127, 0x7fffffff]) for o in range(0x24, 0x64, 4)},
                "cc2": {o: r.choice([0, 1, 64, 127]) for o in range(0x24, 0x6c, 4)}}
        init = H8.rnd_init(r, rig)
        struct.pack_into("<ii", init["lfo"], 0xc4, r.choice([0, 0, 1, 2, 2, 3]), r.choice([0, 1, 1, 2]))
        for u in (0, 1): init["fx%d" % u] = bytearray(r.getrandbits(8) for _ in range(0x100))
        mute = r.choice([0, 0, 1, 0x100])
        got, side, calls = rig.run9(sd, ttrack, offset, stk, init, data, mute)
        exp, mside, mcalls = model9(sd, ttrack, offset, stk, init, data, mute, rig, T)
        diff = [k for k in got if bytes(got[k]) != bytes(exp[k])]
        if side != mside: diff.append("side")
        if calls != mcalls: diff.append("calls:%s/%s" % (calls[:4], mcalls[:4]))
        cats["type%d/track%d" % (t, ttrack)] += 1
        # observed effects (from the real run) for the behaviour table
        lfo0, lfo1 = init["lfo"], got["lfo"]
        mode, on = struct.unpack_from("<ii", init["lfo"], 0xc4)
        e_ = eff[(t, ttrack)]
        e_["cases"] += 1
        e_["lfo_full_flag(+0x14c)"] += got["lfo"][0x14c]
        e_["lfo_retrig(+0x118/+0x120 set, mode %d on %d)" % (mode, on)] += int((lfo1[0x118] == 1 and lfo0[0x118] != 1) or (lfo1[0x120] == 1 and lfo0[0x120] != 1))
        e_["fx_slot54_calls"] += sum(1 for c in calls if c[0] == "fx54")
        e_["fx_slot54_calls_when_muted"] += sum(1 for c in calls if c[0] == "fx54") if mute else 0
        e_["ppm_latched"] += int(ttrack == 0 and struct.unpack_from("<I", got["ppm"], 0x2c4)[0] == t and got["pu"][0x149] == 1)
        e_["midi_noteoff_req(+0x92)"] += int(ttrack == 2 and got["mtof"][0x92] == 1 and init["mtof"][0x92] != 1)
        e_["midi_no_note(+0x94=1)"] += int(ttrack == 2 and got["mtof"][0x94] == 1)
        e_["midi_note_defaults_or_flag_clear"] += int(ttrack == 2 and (bool(side) or (init["mtof"][0x91] and not got["mtof"][0x91])))
        if diff:
            bad.append({"case": i, "type": t, "track": ttrack, "mute": mute, "diff": diff[:4],
                        "bytes": {k: [(hex(o), got[k][o], exp[k][o]) for o in range(len(got[k])) if got[k][o] != exp[k][o]][:6]
                                  for k in diff if k in got}})
        for k in sorted(got): h.update(bytes(got[k]))
        h.update(repr(calls).encode())
        obs.append((sd, ttrack, offset, stk, init, data, mute, got, side, calls))
    if bad: P("  first mismatches: %s" % json.dumps(bad[:3]))
    check(not bad, "E1: %d cases (7 types x 4 track types, %d per cell), every receiver byte and every FX call equal to the model: "
          "%d mismatching" % (n, n // 28, len(bad)))
    return {"cases": n, "mismatches": len(bad), "first": bad[:5], "digest": h.hexdigest(),
            "effects": {"%d/%d" % k: dict(v) for k, v in sorted(eff.items())}}, obs


# ============================================================================================================ E2
class ApplyRig9(H8.ApplyRig):
    def __init__(self):
        self.e = e = make_emu()
        self.calls = []
        for a, nm in PL.SETTERS.items():
            regs = {"tempo": (2, 3), "loop": (1, 2), "ampTrigger": (1, 2), "release": (1, 2)}.get(nm, (1,))
            H8.stub_at(e, a, self.calls, nm, regs)
        self.tempo = [120.0]
        self.prov = fake_obj(e, "H9TempoProvider", {11: lambda em: H8.ret_d(em, self.tempo[0])})
        self.ppm = e.malloc(0x300); self.pu = e.malloc(0x200)
        self.pb = e.malloc(0x60); self.amp = e.malloc(0x60)
        self.so_pb = H8.switchable(e, self.pb); self.so_amp = H8.switchable(e, self.amp)


def norm9(calls):
    out = []
    for nm, a in calls:
        if nm == "tempo": out.append((nm, u2d(a[0] | (a[1] << 32))))
        elif nm in ("loop", "ampTrigger"): out.append((nm, (SD.s32(a[0]), SD.s32(a[1]))))
        elif nm == "release": out.append((nm, (SD.s32(a[0]), a[1] & 0xff)))
        elif nm in ("attack", "hold", "release_norm"): out.append((nm, a[0]))
        elif nm in ("bLoop", "bReverse"): out.append((nm, a[0] & 0xff))
        else: out.append((nm, SD.s32(a[0])))
    return out


def e2(rig, r, n):
    P("== E2 real PPM trigger-apply 0x15f5cc (+0x15edec) per type vs trigtypes.ppm_apply (%d cases, PPM+0x7c = 0)" % n)
    bad = []; h = hashlib.sha256(); obs = []
    eff = collections.defaultdict(collections.Counter)
    for i in range(n):
        t = VALID[i % 7]
        ppm = bytearray(r.getrandbits(8) for _ in range(0x300))
        struct.pack_into("<IIQ", ppm, 0x2c0, r.randint(0, 63), t, d2u(r.choice([0.0, 0.125, 0.25, 1.0 / 6])))
        for o in (0x4c, 0x54, 0x5c, 0x64, 0x6c, 0x34, 0x3c, 0x44): ppm[o] = r.choice([0, 1])
        for o in (0x48, 0x30, 0x40, 0x38, 0x68): struct.pack_into("<i", ppm, o, r.choice([SD.EMPTY, H8.rnd_value(r), r.randint(0, 3000000)]))
        for o in (0x50, 0x58, 0x60): struct.pack_into("<f", ppm, o, r.choice([0.0, 1.0, r.random(), 0.5]))
        struct.pack_into("<i", ppm, 0x74, r.choice([0, 100, 44100, 1411200, 3000000, r.randint(0, 5000000)]))
        ppm[0x2ba] = r.choice([0, 0, 0, 1]); ppm[0x2bb] = r.choice([0, 0, 0, 1])
        pb = {"startSample": r.choice([0, 10, 1000, r.randint(-100, 3000000)]), "loopStartSample": r.choice([0, 10, r.randint(0, 3000000)]),
              "lengthSample": r.choice([0, 127, 128, 44100, r.randint(0, 3000000)]), "bLoop": r.randint(0, 1), "bReverse": r.randint(0, 1),
              "pitchCent": r.choice([0, 100, -1200, r.randint(-2400, 2400)]), "bpm": r.choice([120.0, 93.7, 174.0])}
        if r.random() < 0.3: pb["loopStartSample"] = pb["startSample"]
        amp = {"attack": r.random(), "hold": r.choice([0.0, 1.0, r.random()]), "release": r.random(),
               "volumeIndex": r.choice([0, 100, 127, r.randint(0, 127)]), "bRetriggerMode": (i // 7) % 2}
        tempo = r.choice([120.0, 93.7, 133.33])
        got_ppm, calls = rig.run(bytes(ppm), pb, amp, tempo)
        mppm = bytearray(ppm); struct.pack_into("<I", mppm, 0x28, rig.pu); struct.pack_into("<I", mppm, 0x7c, 0)
        struct.pack_into("<II", mppm, 0x80, rig.so_pb, rig.so_amp); struct.pack_into("<I", mppm, 0x8c, rig.prov)
        exp = TT.ppm_apply(mppm, pb, amp, tempo)
        gotc = norm9(calls)
        names = [c[0] for c in gotc]
        k_ = (t, amp["bRetriggerMode"]); eff[k_]["cases"] += 1
        eff[k_]["release(0x16392c)"] += names.count("release")
        eff[k_]["voiceStart(0x1637c8)"] += names.count("voiceStart")
        eff[k_]["sample start set(0x16556c)"] += names.count("start")
        eff[k_]["ampTrigger(off,1)"] += sum(1 for c in gotc if c[0] == "ampTrigger" and c[1][1] == 1)
        eff[k_]["ampTrigger(off,0) env-only"] += sum(1 for c in gotc if c[0] == "ampTrigger" and c[1][1] == 0)
        eff[k_]["pitchStart"] += names.count("pitchStart"); eff[k_]["pitchChange"] += names.count("pitchChange")
        eff[k_]["tempo"] += names.count("tempo")
        if gotc != exp or bytes(got_ppm) != bytes(mppm):
            bad.append({"case": i, "type": t, "got": gotc[:12], "exp": exp[:12],
                        "ppm_diff": [(hex(o), got_ppm[o], mppm[o]) for o in range(0x300) if got_ppm[o] != mppm[o]][:6]})
        h.update(repr(gotc).encode())
        obs.append((bytes(ppm), pb, amp, tempo, gotc, bytes(got_ppm)))
    if bad: P("  first mismatches: %s" % json.dumps(bad[:2], default=str))
    check(not bad, "E2: %d cases (7 types x bRetriggerMode 0/1), setter sequence + arguments + PPM bytes equal to the model: %d mismatching"
          % (n, len(bad)))
    return {"cases": n, "mismatches": len(bad), "first": [json.loads(json.dumps(b, default=str)) for b in bad[:3]],
            "digest": h.hexdigest(), "effects": {"%d/retrig%d" % k: dict(v) for k, v in sorted(eff.items())}}, obs


# ============================================================================================================ E3
def seq_fields(e, this, t):
    g = e.u32(this + 0x1cc); data, size = e.u32(g), e.u32(g + 8)
    return {"rec": bytearray(e.rd(this + TT.REC + 0x18 * t, 0x18)), "last": bytearray(e.rd(this + TT.LAST + 0x98 * t, 0x98)),
            "rt": bytearray(e.rd(this + TT.RT + 0xa0 * t, 0x98)), "rtflags": bytearray(e.rd(this + 0xe28 + 0xa0 * t, 4)),
            "vec": [e.u32(data + 4 * k) for k in range(size)] if data else [],
            "w17d0": bytearray(e.rd(this + 0x17d0 + 4 * t, 4)), "w1810": bytearray(e.rd(this + 0x1810 + 4 * t, 4))}


def hook_assert(e, sink):
    """assertion logger 0x4f782c(fmt, where, what): record (caller, what) and return."""
    def f(em):
        lr = em.uc.reg_read(H8.UA.UC_ARM_REG_LR)
        try: txt = em.rd(em.r(2), 48).split(b"\0")[0].decode("latin1")
        except Exception: txt = "r2=0x%x" % em.r(2)
        sink.append((hex(lr), txt))
        em.uc.reg_write(H8.UA.UC_ARM_REG_PC, lr)
    e.add_watch(0x4f782c, f)


def e3(r, n):
    P("== E3 real Sequencer::processStep 0x19412c (real Sequencer, stopped) vs trigtypes.process_step (%d cases)" % n)
    rig = H3.StepRig(tempo=120.0, steps=16)
    e = rig.e; this = rig.this
    logs = []; hook_assert(e, logs)
    sdp = e.malloc(0x98)
    bad = []; h = hashlib.sha256(); obs = []
    eff = collections.defaultdict(collections.Counter)
    fs = rd_d(e, this + 0x248); ln = rd_d(e, this + 0x230)
    for i in range(n):
        t_ = VALID[i % 7]
        flags = r.choice([0, 1, 2, 3, 6, 7])
        track = r.randint(0, 15)
        tempo = r.choice([120.0, 93.7, 174.0, 60.5])
        pos = r.choice([0.0, 1.0, 3.9, r.random() * ln])
        wr_d(e, this + 0x278, tempo); wr_d(e, this + 0x268, pos)
        rec0 = struct.pack("<ddii", r.choice([0.0, 0.125, 0.5]), r.random() * ln, r.choice([0, 0, 3, -1, 1]), r.choice([-1, 3]))
        e.wr(this + TT.REC + 0x18 * track, rec0)
        e.wr(this + 0xe2c + 0xa0 * track, b"\x01")                     # bypass the realtime same-trigger dedupe (E-F196)
        d = e.u32(e.u32(this + 0x178 + 4 * track) + 0xc)
        cdef = r.choice([1, 2, 4, 64]); hi_, lo_ = r.choice([(8, 1), (6, 1), (4, 3), (0, 5), (16, 1)])
        e.w32(d + 0x24, cdef); e.w32(d + 0x28, (hi_ << 16) | lo_)
        sd = bytearray(H8.rnd_sd(r, 0))
        struct.pack_into("<iii", sd, 0, track, r.randint(0, 15), t_)
        l11 = r.choice([SD.EMPTY, 0, 1, 2, 5, 64])
        SD.wr32(sd, SD.slot_off(11), SD.pack(11, l11, 0))
        SD.wr32(sd, SD.slot_off(12), SD.pack(12, SD.EMPTY, 0))
        offset = r.randint(0, 63)
        before = seq_fields(e, this, track)
        e.wr(sdp, sd)
        nd = len(rig.disp)
        e.call(PROCSTEP, this, offset, sdp, flags)
        after = seq_fields(e, this, track)
        disp = rig.disp[nd:]
        M = {k: (bytearray(v) if isinstance(v, (bytes, bytearray)) else list(v)) for k, v in before.items()}
        cfg = {"tempo": tempo, "fs": fs, "pos": pos, "len": ln, "count_default": cdef, "speed": (hi_ << 16) | lo_, "track": track}
        mdisp = TT.process_step(M, bytes(sd), offset, flags, cfg)
        okd = (len(disp) == 1 and disp[0][1:4] == (track, sd and struct.unpack_from("<i", sd, 4)[0], t_) and disp[0][4] == offset) == mdisp
        diff = [k for k in after if after[k] != M[k]]
        k_ = t_; eff[k_]["cases"] += 1
        c1 = struct.unpack_from("<ddii", after["rec"]); c0 = struct.unpack_from("<ddii", before["rec"])
        eff[k_]["record started (kind 3/-1 -> 6/7)"] += int(c1[3] in (6, 7) and c0[3] not in (6, 7))
        eff[k_]["record cleared to (0, 0, 0, -1)"] += int(c1 == (0.0, 0.0, 0, -1) and c0 != c1)
        eff[k_]["record time written"] += int(after["rec"][8:16] != before["rec"][8:16])
        eff[k_]["record interval written"] += int(after["rec"][0:8] != before["rec"][0:8])
        eff[k_]["last-step copy updated"] += int(after["last"] != before["last"])
        eff[k_]["bit-4 copy +0xd90 updated"] += int(after["rt"] != before["rt"])
        eff[k_]["running count re-armed"] += int(struct.unpack_from("<i", before["rec"], 0x10)[0] > 0 and not (t_ & 4) and t_ != 0
                                                and c1[2] == (l11 if l11 != SD.EMPTY else cdef))
        eff[k_]["dispatched"] += len(disp)
        if diff or not okd:
            bad.append({"case": i, "type": t_, "flags": flags, "diff": diff, "disp": disp, "rec": [struct.unpack_from("<ddii", after["rec"]),
                        struct.unpack_from("<ddii", M["rec"])]})
        for k in sorted(after): h.update(bytes(after[k]) if not isinstance(after[k], list) else repr(after[k]).encode())
        obs.append((t_, flags, l11, cdef, before, after, sd, offset, cfg))
    lc = collections.Counter(logs)
    P("  assertion-logger calls (stubbed): %s" % dict(lc))
    if bad: P("  first mismatches: %s" % json.dumps(bad[:3], default=str))
    check(all(0x34fd1c <= int(c[0], 16) < 0x34ff50 for c in lc),
          "E3: the only assertion calls come from the retrigger-speed validator 0x34fd1c (static fraction table not initialised in "
          "the rig; its result is not used by processStep)")
    check(not bad, "E3: %d cases (7 types x flags {0,1,2,3,6,7} x count/lock 11/initial record), record + copies + vector + "
          "dispatch equal to the model: %d mismatching" % (n, len(bad)))
    return {"cases": n, "mismatches": len(bad), "first": bad[:3], "digest": h.hexdigest(), "fs": fs, "len": ln,
            "effects": {str(k): dict(v) for k, v in sorted(eff.items())}}, obs


# ============================================================================================================ E4
def e4():
    P("== E4 real processBlock: one step of each type at step 0 on tracks 0..6, lock 11 = 4, interval 1/8 QN")
    pat = {(k, 0): (0, VALID[k], H3.seq_steps.EMPTY_LOCK) for k in range(7)}
    rig = H3.StepRig(tempo=120.0, steps=16, pattern=pat)
    e = rig.e
    logs = []; hook_assert(e, logs)
    for k in range(7):
        e.call(H3.SET_AS_INDEX, rig.arr[k] + 0x98 * 0, 11, 4, 0)
        d = e.u32(e.u32(rig.this + 0x178 + 4 * k) + 0xc); e.w32(d + 0x28, (8 << 16) | 1)
    for b in range(240):
        if b == 8: rig.start()
        rig.block()
    per = collections.defaultdict(list)
    for (blk, tr, stp, typ, off) in rig.disp:
        if tr < 7: per[tr].append((blk, stp, typ, off))
    first_pass = {VALID[k]: [x for x in per[k] if x[0] < 8 + 172] for k in range(7)}
    summ = {t: {"dispatches": len(v), "types": [x[2] for x in v]} for t, v in first_pass.items()}
    P("  dispatches in the first pass per stored type: %s" % summ)
    ok = all(summ[t]["types"] == ([t, 15, 15, 15] if t in (12, 15) else [t]) for t in VALID)
    check(ok, "E4: types 12 and 15 produce 3 retrigger repeats (lock 11 = 4), all typed 15; 0/8/9/10/11 produce none")
    return {"first_pass": {str(k): v for k, v in summ.items()}, "all": {str(VALID[k]): per[k] for k in range(7)}}



# ============================================================================================================ E5
def e5(rig1, rig2, obs1, obs2, obs3):
    """Real-code differential: re-run the same E1/E2/E3 inputs with type a replaced by type b and list which receiver state
    differs (the PPM latch word +0x2c4 and the copied type field are excluded: they hold the type itself)."""
    P("== E5 real-code differential between type pairs (same inputs, type replaced)")
    res = {}
    for a_, b_ in ((10, 8), (9, 8), (11, 9), (12, 15), (0, 8)):
        dk = collections.Counter(); n1 = 0
        for (sd, ttrack, offset, stk, init, data, mute, got, side, calls) in obs1:
            if struct.unpack_from("<i", sd, 8)[0] != a_: continue
            n1 += 1
            b = bytearray(sd); struct.pack_into("<i", b, 8, b_)
            got2, side2, calls2 = rig1.run9(bytes(b), ttrack, offset, stk, init, data, mute)
            for k in got:
                g1, g2 = bytearray(got[k]), bytearray(got2[k])
                if k == "ppm": g1[0x2c4:0x2c8] = g2[0x2c4:0x2c8]
                if g1 != g2: dk["%s(track %d)" % (k, ttrack)] += 1
            if side != side2: dk["midi note_defaults(track %d)" % ttrack] += 1
            if [c for c in calls if c[0] == "fx54"] != [c for c in calls2 if c[0] == "fx54"]: dk["fx slot54(track %d)" % ttrack] += 1
        n2 = 0
        for ppm, pb, amp, tempo, gotc, gppm in obs2:
            if struct.unpack_from("<I", ppm, 0x2c4)[0] != a_: continue
            n2 += 1
            m_ = bytearray(ppm); struct.pack_into("<I", m_, 0x2c4, b_)
            gp2, c2 = rig2.run(bytes(m_), pb, amp, tempo)
            if norm9(c2) != gotc: dk["PPM apply calls (bRetriggerMode %d)" % amp["bRetriggerMode"]] += 1
        res["%d vs %d" % (a_, b_)] = {"E1 cases": n1, "E2 cases": n2, "differences": dict(dk)}
        P("  %2d vs %2d: E1 %d / E2 %d cases; receivers that differ (cases): %s" % (a_, b_, n1, n2, dict(dk) or "none"))
    d108 = res["10 vs 8"]["differences"]
    check(not d108, "10 and 8 leave identical receiver state at every dispatcher receiver and in PPM apply (except the latched value)")
    d98 = res["9 vs 8"]["differences"]
    check(set(d98) == {"PPM apply calls (bRetriggerMode 1)"}, "9 differs from 8 only in PPM apply with bRetriggerMode: %s" % d98)
    # processStep: 10 vs 8 and 9 vs 8 from the E3 before-states, via the model's verified law (types without bit 4 share a path)
    same = sum(1 for o in obs3 if o[0] in (8, 9, 10, 11)); res["processStep non-bit-4 cases"] = same
    return res


# ============================================================================================================ ALT
def alternatives(obs1, obs2, obs3, rig1, T):
    P("== ALT alternative type laws vs the observations (each must disagree)")
    res = {}

    FN = ("lfo_trigger", "ifpm_trigger", "mtof_trigger", "ppm_latch")
    ORIG = {k: getattr(TT, k) for k in FN}

    class Mod:                     # a variant of trigtypes with one law replaced
        def __init__(self, **over):
            for k in FN: setattr(self, k, over.get(k, ORIG[k]))

        def dispatch(self, sd, ttrack, offset, stk, R, data, muted, T_):
            old = dict(ORIG)
            for k in FN: setattr(TT, k, getattr(self, k))
            try: return TT.dispatch(self.remap(sd), ttrack, offset, stk, R, data, muted, T_)
            finally:
                for k, v in old.items(): setattr(TT, k, v)

        def remap(self, sd): return sd

    def remapper(src, dst):
        def f(sd):
            t = struct.unpack_from("<i", sd, 8)[0]
            if t != src: return sd
            b = bytearray(sd); struct.pack_into("<i", b, 8, dst); return bytes(b)
        return f

    def run1(name, mod, sel):
        nb = 0; nsel = 0
        for (sd, ttrack, offset, stk, init, data, mute, got, side, calls) in obs1:
            if not sel(sd, ttrack): continue
            nsel += 1
            exp, ms, mc = model9(sd, ttrack, offset, stk, init, data, mute, rig1, T, ttmod=mod)
            # keep the true type in the PPM latch comparison only where the alternative claims identical behaviour
            if any(bytes(got[k]) != bytes(exp[k]) for k in got if k != "ppm") or calls != mc or side != ms: nb += 1
        res[name] = (nb, nsel)
        check(nb > 0, "alternative '%s' disagrees with the real code in %d of %d E1 cases" % (name, nb, nsel))

    typ = lambda sd: struct.unpack_from("<i", sd, 8)[0]
    m = Mod(); m.remap = remapper(12, 15)
    run1("12 = FULL at the dispatcher receivers", m, lambda sd, tt: typ(sd) == 12 and tt != 2)
    m = Mod(); m.remap = remapper(10, 11)
    run1("10 = HALF at the dispatcher receivers", m, lambda sd, tt: typ(sd) == 10 and tt != 2)
    m = Mod(); m.remap = remapper(0, 8)
    run1("0 = PARAM-only at the dispatcher receivers (MIDI)", m, lambda sd, tt: typ(sd) == 0 and tt == 2)

    def lfo_bits(lfo, offset, t):                 # retrigger on bit 2 in Full & Half mode (would include 10)
        ORIG["lfo_trigger"](lfo, offset, 11 if (t & 2) and t != 15 else t)
        lfo[0x14c] = 1 if t == 15 else 0
    m = Mod(lfo_trigger=lfo_bits)
    run1("LFO 'Full & Half' fires on bit 2 (10 too)", m, lambda sd, tt: typ(sd) == 10)

    def ifpm_voice(mgr, unit, offset, t, calls):  # FX trigger on bit 4 (12 and 15) instead of {11, 15}
        if t & 4: calls.append(("fx54", unit, offset, t))
        struct.pack_into("<I", mgr, 0x88, offset & 0xffffffff); mgr[0x86] = 1
    m = Mod(ifpm_trigger=ifpm_voice)
    run1("FX managers trigger on bit 4 (12/15)", m, lambda sd, tt: typ(sd) in (11, 12) and tt != 2)

    # E2 alternatives on the PPM apply
    def run2(name, f):
        nb = nsel = 0
        for ppm, pb, amp, tempo, gotc, gppm in obs2:
            t = struct.unpack_from("<I", ppm, 0x2c4)[0]
            alt = f(t, amp)
            if alt is None: continue
            nsel += 1
            m_ = bytearray(ppm); struct.pack_into("<I", m_, 0x2c4, alt)
            struct.pack_into("<I", m_, 0x7c, 0)
            if TT.ppm_apply(m_, pb, amp, tempo) != gotc: nb += 1
        res[name] = (nb, nsel)
        check(nb > 0, "alternative '%s' disagrees with the real code in %d of %d E2 cases" % (name, nb, nsel))
    run2("PPM: 9 = 8 (no envelope retrigger)", lambda t, a: 8 if t == 9 and a["bRetriggerMode"] else None)
    run2("PPM: 12 = 8 (no voice start)", lambda t, a: 8 if t == 12 else None)
    run2("PPM: 0 = no-op (like 8)", lambda t, a: 8 if t == 0 else None)
    run2("PPM: 10 = 11 (HALF)", lambda t, a: 11 if t == 10 and a["bRetriggerMode"] else None)

    # E3 alternative: only 15 starts a retrigger record (12 = HALF-like)
    nb = nsel = 0
    for (t_, flags, l11, cdef, before, after, sd, offset, cfg) in obs3:
        if t_ != 12: continue
        nsel += 1
        M = {k: (bytearray(v) if isinstance(v, (bytes, bytearray)) else list(v)) for k, v in before.items()}
        b = bytearray(sd); struct.pack_into("<i", b, 8, 11)
        TT.process_step(M, bytes(b), offset, flags, cfg)
        M["last"][8:12] = after["last"][8:12]; M["rt"][8:12] = after["rt"][8:12]
        if any(after[k] != M[k] for k in after): nb += 1
    res["processStep: 12 does not start a retrigger"] = (nb, nsel)
    check(nb > 0, "alternative 'only 15 starts a retrigger record' disagrees in %d of %d E3 type-12 cases" % (nb, nsel))
    return res


# ============================================================================================================ main
def table(R):
    P("== SC4 behaviour table (model effects(); every cell backed by E1-E4 counts in the report)")
    rows = {}
    for t in VALID:
        rows[t] = {"name": TT.NAMES[t], "sample track": TT.effects(t, 0, retrig_mode=False),
                   "sample track, bRetriggerMode": TT.effects(t, 0, retrig_mode=True)["ppm"],
                   "midi track": TT.effects(t, 2)["midi"]}
        P("  %2d %-44s %s" % (t, "%s (%s)" % TT.NAMES[t][:2], json.dumps(rows[t]["sample track"])))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "out", "H009"))
    ap.add_argument("--n1", type=int, default=2800)
    ap.add_argument("--n2", type=int, default=2100)
    ap.add_argument("--n3", type=int, default=1400)
    ap.add_argument("--seed", type=int, default=9)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    im = sp16img.Image()
    T = [struct.unpack("<b", im.data[im.off(T_TABLE) + k:im.off(T_TABLE) + k + 1])[0] for k in range(72)]
    rep = {"target_sha256": sp16img.SHA}
    rep["S1"], S, A = s1(im, a.out)
    rep["S2"] = s2(im, S, A, a.out)
    r = random.Random(a.seed)
    rig1 = TypeRig()
    rep["E1"], obs1 = e1(rig1, r, a.n1, T)
    rig2 = ApplyRig9()
    rep["E2"], obs2 = e2(rig2, r, a.n2)
    rep["E3"], obs3 = e3(r, a.n3)
    rep["E4"] = e4()
    rep["E5"] = e5(rig1, rig2, obs1, obs2, obs3)
    rep["ALT"] = alternatives(obs1, obs2, obs3, rig1, T)
    rep["table"] = table(rep)
    rep["fails"] = FAILS
    js = json.dumps(rep, indent=1, sort_keys=True, default=str).encode()
    open(os.path.join(a.out, "report.json"), "wb").write(js)
    open(os.path.join(a.out, "log.txt"), "w").write("\n".join(LOG) + "\n")
    P("report sha256 %s" % hashlib.sha256(js).hexdigest())
    P("RESULT: %d failed checks" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
