#!/usr/bin/env python3
"""H007 — StepData layout in 1.60 = 1.50?  (cycle 007)

Own code. Static (capstone over the 1.60 target and the read-only 1.50 baseline ELF) plus unicorn emulation of the real
1.60 (and, for comparison, 1.50) StepData code on our own buffers. Model: harness/models/stepdata.py (independent; table
data — companion slots, FX sub-slot table T, juce::Range per parameter — are passed in, read from the binary).

Sections (each writes into the report):
  S1  static 1.60 instruction assertions (record size/stride, header constants, packing, value-law constants).
  S2  SC3 re-location table 1.50 -> 1.60: unique masked-hash match over all function starts (relocation-insensitive
      tokens: branch targets, pc-relative offsets, movw/movt, pointer literals masked; other literals compared),
      callee-pair check (each external callee pair masked-identical, so juce::Range constants are compared), pointer
      literal strings, data tables, Sequencer trigger-type setter by vtable slot + unique code-shape search.
  E1  SC1: ctors (write footprint), StepSequence ctor allocations, isProgrammed/isEmpty grid, checkValidity grid.
  E2  SC2: every writer/reader vs the model (1.60), and the same cases through the 1.50 code (1.50 == 1.60).
  E3  SC4: matrix address law through real Sequencer-level code (trigger-type setter 0x19bfc4 with its real slot-77
      gate 0x19c560, FX reader 0x196dd0, Steps save 0x35dae0, v3 record reader 0x354f7c) on our stand-in objects.

Usage: .venv/bin/python -B harness/H007_stepdata_layout.py [--out DIR] [--quick]
"""
import argparse, collections, hashlib, json, math, os, random, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
import darwin_ctr_fix  # noqa: E402
darwin_ctr_fix.install()
import emu as EM  # noqa: E402
import sp16img, xver  # noqa: E402
import stepdata as M  # noqa: E402
from unicorn import UC_HOOK_MEM_WRITE  # noqa: E402
from unicorn import arm_const as UA  # noqa: E402

# ---------------------------------------------------------------------------------------------------------------
# 1.60 addresses (found in this cycle; S2 re-derives the 1.50 counterparts by code shape, not by offset)
F160 = dict(
    ctor0=0x350010, ctorT=0x350600, isProg=0x351128, isEmpty=0x35114c, isSame=0x351174, copyFlags=0x351538,
    only=0x351814, asFloat=0x3518d4, asIndex=0x351964, tLookup=0x351b5c, compLookup=0x351b78, fxAsFloat=0x351b94,
    fxAsIndex=0x351c70, getIdx=0x3533bc, getFloat=0x353424, getAsIndex=0x353480, fxGetFloat=0x35357c,
    fxGetIndex=0x3535dc, checkValidity=0x3546d8, stepSeqCtor=0x353bc4, lockAssign=0x3503e8, lockAssignFx=0x350544,
    copyCtor=0x350960, assign=0x350e28, setLength=0x35428c, configCtor=0x359284, stepsSave=0x35dae0, stepsLoad=0x35606c,
    readV3=0x354f7c, readV2=0x35518c, readV1=0x355324, matrixValidate=0x3547cc)
SEQ160 = dict(trigSetter=0x19bfc4, isStepProg=0x19c560, setStep=0x19bb7c, fxReader=0x196dd0, collect=0x19386c,
              getTid=0x6472f0)
TABLE160 = 0x8ab188               # +0: companion slots (3 ints), +0x10: T (72 signed bytes)
LOG160, ASSERT160 = 0x4f7534, 0x4f782c
BUFSZ = 640                        # record + room for the unchecked out-of-range slot writes (idx & 0x7f <= 127)

# 1.50 anchors to re-locate (REFERENCE.md, 1.50 addresses)
ANCH150 = [("ParamIndex OnlyIndex writer", 0x34ef94, "only"), ("ParamIndex AsFloat writer", 0x34f054, "asFloat"),
           ("ParamIndex AsIndex writer", 0x34f0e4, "asIndex"), ("FX AsFloat writer", 0x34f314, "fxAsFloat"),
           ("FX AsIndex writer (switch 0x34f410)", 0x34f3f0, "fxAsIndex"),
           ("FX reader (switch 0x350d98)", None, "fxGetIndex"),
           ("validator checkValidity", 0x351e58, "checkValidity"), ("isProgrammed", 0x34e8a8, "isProg"),
           ("initialiser StepData(type)", 0x34dd80, "ctorT"), ("initialiser StepData()", 0x34d790, "ctor0")]

OUT = {}
FAILS = []
LOGF = None


def P(s=""):
    print(s); LOGF.write(s + "\n"); LOGF.flush()


def check(ok, msg):
    P(("  PASS " if ok else "  FAIL ") + msg)
    if not ok: FAILS.append(msg)
    return ok


def sx(v): return v - (1 << 32) if v & 0x80000000 else v


# ===============================================================================================================
# S1 static assertions (1.60)
def ins_at(im, a):
    x = list(im.md.disasm(im.data[im.off(a):im.off(a) + 4], a))
    return ("%s %s" % (x[0].mnemonic, x[0].op_str)) if x else "?"


def s1(im):
    P("== S1 static 1.60 instruction assertions")
    exp = {
        # StepData() / StepData(type): header pair from a pool double, type, 23 ParamIndex slots then 12 FX slots
        0x350604: "vldr d16, [pc, #0x34c]", 0x35061c: "str r1, [r3, #8]", 0x350620: "vst1.32 {d16}, [r3]",
        0x350840: "cmp r2, #0x17", 0x350850: "bfc r5, #6, #2", 0x3507e4: "strb r1, [r3, #0x94]",
        0x35085c: "strb ip, [r3, #0x70]", 0x350860: "mov sl, #5", 0x350880: "mov sb, #0xa",
        # isProgrammed: track != -127 && step != -126
        0x35112c: "cmn r3, #0x7f", 0x351138: "adds r0, r0, #0x7e",
        # checkValidity: track (unsigned <= 15), step (unsigned <= 63), type mask 0x9f01, default 15
        0x3546e8: "cmn r3, #0x7f", 0x3546f0: "cmp r3, #0xf", 0x354718: "mvn r3, #0x7e", 0x35472c: "cmp r3, #0x3f",
        0x354754: "mvn r3, #0x7d", 0x354760: "cmp r3, #0xf", 0x35476c: "movw r2, #0x9f01", 0x354794: "mov r3, #0xf",
        # OnlyIndex: 5-8 return; 1-3 split at 0x158880 = 1,411,200 into companion table 0x8ab188; else idx & 0x7f
        0x351818: "cmp ip, #3", 0x35184c: "movw r7, #0x8880", 0x351850: "movt r7, #0x15", 0x351870: "moveq sl, #0x8000",
        0x3518b4: "and ip, r1, #0x7f", 0x3518c4: "bfi r5, r2, #8, #0x16", 0x3518a0: "strb r1, [r0, #4]",
        0x3518a4: "bfi r2, r3, #6, #2",
        # AsFloat (5-8): trunc == -32768 -> empty; f32 mul 2097151; f64 + 1.5*2^52; clamp
        0x3518ec: "vcvt.s32.f32 s14, s15", 0x351900: "vmul.f32 s15, s15, s14", 0x35190c: "vadd.f64 d18, d17, d16",
        0x351914: "cmn r2, #0x400000", 0x351918: "movlt r2, #0", 0x351924: "sbfxlt r2, r2, #0, #0x16",
        0x351928: "mvnge r2, #0",
        # AsIndex: (i - lo) / (hi - 1 - lo)
        0x3519d8: "sub r2, r2, #1", 0x3519f8: "vdiv.f32 s14, s14, s15",
        # T / companion lookups; FX slot = 23 + 6*unit + T  (word index T + 6u + 26 from the record start)
        0x351b5c: "cmp r0, #0x47", 0x351b6c: "ldrsbls r0, [r0, #0x10]", 0x351bf0: "add r5, r5, #0x1a",
        0x351c38: "ldr r6, [r5, #0x64]", 0x351c8c: "cmp r2, #0x47", 0x351c90: "ldrls pc, [pc, r2, lsl #2]",
        # readers
        0x3533c4: "movls r3, #0x8000", 0x3533d0: "and r3, r1, #0x7f", 0x3533e4: "sbfx r3, r3, #8, #0x16",
        0x353414: "mlane r3, r1, r2, r3", 0x353450: "vldr s14, [pc, #0x20]", 0x35346c: "vmul.f32 s15, s15, s14",
        0x35351c: "vmla.f32 s15, s13, s14", 0x353618: "ldrls pc, [pc, r2, lsl #2]", 0x35377c: "vmla.f32 s15, s13, s14",
        # step matrix: StepSequence ctor (PatternData+0x24): stride 0x98, records built by StepData() 0x350010
        0x353c34: "mov r8, #0x98", 0x353c38: "mul r3, r8, r5", 0x353c58: "bl #0x10d98", 0x353c74: "mlas r0, r8, r7, r0",
        0x353c7c: "bl #0x350010", 0x353bec: "strb r1, [r4]", 0x353bf4: "strb r2, [r4, #1]",
        # Config: +4 = 16 tracks, +0x14 = 64 max steps
        0x3592ac: "str r2, [r0, #4]", 0x3592c0: "mov r2, #0x40", 0x3592c8: "str r2, [r4, #0x14]",
        # PatternData ctor passes Config+4 / Config+0x14 to the StepSequence ctor at PatternData+0x24
        0x35e04c: "ldrb r1, [r6, #4]", 0x35e054: "ldrb r2, [r6, #0x14]", 0x35e05c: "str r0, [sl], #0x24",
        0x35e068: "bl #0x353bc4",
        # Steps save: per track, write(tracks[t], 0x98 * maxSteps) -> track-major raw blob
        0x35db34: "mov r6, #0x98", 0x35db40: "ldrb r2, [r5, #0x25]", 0x35db44: "ldr r1, [r3, r4, lsl #2]",
        0x35db48: "mul r2, r6, r2", 0x35db4c: "bl #0x642548",
        # Steps load: outer t < +0x24, inner s < +0x25, record += 0x98, version-indexed reader
        0x356250: "ldr r2, [r4, #0x2c]", 0x35625c: "ldr r8, [r2, sb]", 0x3562c0: "add r6, r6, #0x98",
        0x3562a8: "blx ip", 0x3562dc: "cmp r2, r1",
        # readStepDataForVer: kTotalBytes 0x98 (v3) / 0xb8 / 0x70
        0x354f9c: "mov r2, #0x98", 0x3551ac: "mov r2, #0xb8", 0x355344: "mov r2, #0x70",
        # Sequencer users of the matrix law: rec = [[PatternData+0x2c] + 4*track] + 0x98*step
        0x19c198: "ldr r3, [r3, #0x2c]", 0x19c19c: "mov r2, #0x98", 0x19c1a4: "mla r5, r2, r5, r3",
        0x19c1a8: "str r7, [r5, #8]", 0x19c154: "ldr ip, [ip, #0x134]",
        0x196e20: "add r3, r3, #0x24", 0x196e24: "mov ip, #0x98", 0x196e3c: "mla r0, ip, r8, r0", 0x196e44: "b #0x3535dc",
        0x19c5a4: "mov r0, #0x98", 0x19c5b0: "mla r0, r0, r5, r3", 0x19c5b8: "b #0x351128",
        0x19d2fc: "mov ip, #0x98", 0x19d300: "mla r0, ip, r5, r0", 0x19d30c: "b #0x351c70",
        0x193a64: "ldr r2, [r2, #0x2c]", 0x193a68: "mov sl, #0x98", 0x193a6c: "ldr r2, [r2, r6]",
        0x193a70: "mla sl, sl, r3, r2", 0x193a78: "bl #0x351128",
        0x19bcdc: "mov r0, #0x98", 0x19bce0: "mla r0, r0, r2, r3", 0x19bce8: "b #0x350e28",
        # realtime recording: header step := quantised step, then placed at (header track, header step)
        0x190674: "str r7, [r5, #4]", 0x190684: "ldr r1, [r5]", 0x19068c: "ldr ip, [ip, #0x128]",
    }
    n = 0
    for a, t in sorted(exp.items()):
        got = ins_at(im, a)
        if got != t:
            check(False, "0x%x: expected %r, got %r" % (a, t, got))
        n += 1
    check(not [f for f in FAILS if f.startswith("0x")], "%d instruction assertions" % n)
    hp = struct.unpack("<ii", im.data[im.off(0x350958):im.off(0x350958) + 8])
    check(hp == (-127, -126), "StepData(type) header pool @0x350958 = (track, step) = %s" % (hp,))
    hp0 = struct.unpack("<ii", im.data[im.off(0x350010 + 4 + 8 + 0x34c):im.off(0x350010 + 4 + 8 + 0x34c) + 8])
    check(ins_at(im, 0x350014) == "vldr d16, [pc, #0x34c]" and hp0 == (-127, -126),
          "StepData() header pool @0x%x = %s" % (0x350010 + 12 + 0x34c, hp0))
    k = struct.unpack("<f", struct.pack("<I", im.u32(0x351960)))[0]
    mg = struct.unpack("<d", im.data[im.off(0x351958):im.off(0x351958) + 8])[0]
    kr = im.u32(0x35347c); e = im.u32(0x353478)
    check(k == 2097151.0 and mg == 6755399441055744.0, "writer constants: f32 %r (0x%x), magic double %r" % (k, im.u32(0x351960), mg))
    check(kr == M.K_READ_BITS and e == 0xc7000000, "reader constants: f32 0x%x (=%r), empty float 0x%x (-32768.0)" %
          (kr, struct.unpack("<f", struct.pack("<I", kr))[0], e))
    comp = [im.u32(TABLE160 + 4 * i) for i in range(3)]
    T = list(struct.unpack("<72b", im.data[im.off(TABLE160 + 0x10):im.off(TABLE160 + 0x10) + 72]))
    check(im.u32(0x351844 + 8 + 0x84) == TABLE160 or im.u32(0x3518cc + 4) == TABLE160, "OnlyIndex pool -> table 0x%x" % TABLE160)
    check(comp == [16, 17, 18], "companion slots for ordinals 1-3 @0x%x = %s" % (TABLE160, comp))
    P("  T @0x%x (72 signed bytes): %s" % (TABLE160 + 0x10, T))
    P("  T == -1 at fxIdx %s (-> slot 22 + 6*unit)" % [i for i, t in enumerate(T) if t == -1])
    vt = 0x85e4dc
    P("  Sequencer primary vt 0x%x: slot 73 = 0x%x, 74 = 0x%x, 77 = 0x%x, 80 = 0x%x" %
      (vt, im.u32(vt + 4 * 73), im.u32(vt + 4 * 74), im.u32(vt + 4 * 77), im.u32(vt + 4 * 80)))
    check(im.u32(vt + 4 * 80) == SEQ160["trigSetter"] and im.u32(vt + 4 * 77) == SEQ160["isStepProg"],
          "slot 80 = trigger-type setter 0x19bfc4, slot 77 = isStepProgrammed 0x19c560 (its gate)")
    OUT["S1"] = dict(assertions=n, comp=comp, T=T, K=k, K_read=hex(kr))
    return comp, T


# ===============================================================================================================
# S2 cross-version (SC3)
def callees(I, s, e):
    return I.norm(s, e)[1]


_PLT = {}


def plt_names(I):
    """{PLT stub va: import name} for an xver.Img (same decode as sp16img.Image.plt)."""
    if I.tag in _PLT: return _PLT[I.tag]
    import lief
    e = lief.parse(xver.T150 if I.tag == "1.50" else xver.T160)
    got2name = {r.address: (r.symbol.name if r.has_symbol else "?") for r in e.pltgot_relocations}
    rot = lambda w: ((w & 0xff) >> (2 * ((w >> 8) & 0xf)) | (w & 0xff) << (32 - 2 * ((w >> 8) & 0xf))) & 0xffffffff \
        if (w >> 8) & 0xf else w & 0xff
    lo, hi = I.sec[".plt"]; res = {}
    for va in range(lo, hi - 8, 4):
        a, b, c = I.u32(va), I.u32(va + 4), I.u32(va + 8)
        if (a & 0xfffff000) == 0xe28fc000 and (b & 0xfffff000) == 0xe28cc000 and (c & 0xfffff000) == 0xe5bcf000:
            v = (va + 8 + rot(a) + rot(b) + (c & 0xfff)) & 0xffffffff
            if v in got2name: res[va] = got2name[v]
    _PLT[I.tag] = res
    return res


def callee_same(A, B, x, y):
    ta, tb = A.sec[".text"], B.sec[".text"]
    inA, inB = ta[0] <= x < ta[1], tb[0] <= y < tb[1]
    if inA != inB: return False
    if not inA: return plt_names(A).get(x, "?a") == plt_names(B).get(y, "?b")
    return A.mhash(x, A.func_of(x)[1]) == B.mhash(y, B.func_of(y)[1])


def ptr_strings(I, s, e):
    return [I.cstr(p) for p in I.norm(s, e)[2]]


def shape_search(A, B, b160):
    """Offset-free reverse match: every 1.50 .text position whose first word equals the 1.60 function's first word and
    whose masked token hash over the same length equals the 1.60 function's."""
    s, e = B.func_of(b160); L = e - s; h = B.mhash(s, e); w0 = B.u32(s)
    t0, t1 = A.sec[".text"]; n = (t1 - t0) // 4
    W = A.__dict__.setdefault("_W", struct.unpack_from("<%dI" % n, A.data, A.off(t0)))
    return [t0 + 4 * i for i in range(n) if W[i] == w0 and A.mhash(t0 + 4 * i, t0 + 4 * i + L) == h]


REV_KEYS = ("fxGetIndex", "isEmpty", "isSame", "copyFlags", "tLookup", "compLookup", "getIdx", "getFloat", "getAsIndex",
            "fxGetFloat", "stepSeqCtor", "lockAssign", "lockAssignFx", "copyCtor", "assign", "setLength", "configCtor",
            "stepsSave", "stepsLoad", "readV3", "readV2", "readV1", "matrixValidate")


def s2(A, B):
    P("== S2 SC3 re-location 1.50 -> 1.60 (masked code shape)")
    extra160 = list(F160.values()) + list(SEQ160.values())
    B.refine(extra160)
    A.refine([a for _, a, _ in ANCH150 if a] + [0x190500])
    rev = {}
    for key in REV_KEYS:
        rev[key] = shape_search(A, B, F160[key])
    ends = [p + (B.func_of(F160[k])[1] - F160[k]) for k, v in rev.items() for p in v]
    A.refine([a for _, a, _ in ANCH150 if a] + [0x190500] + [p for v in rev.values() for p in v] + ends)
    idxA = collections.defaultdict(list); idxB = collections.defaultdict(list)
    for s in A.starts[:-1]: idxA[A.mhash(s, A.func_of(s)[1])].append(s)
    for s in B.starts[:-1]: idxB[B.mhash(s, B.func_of(s)[1])].append(s)
    P("  function starts: 1.50 %d, 1.60 %d (exidx + bl targets + anchors)" % (len(A.starts) - 1, len(B.starts) - 1))
    rows = []; pairs = {}

    def pair_row(label, a150, key):
        b160 = F160[key]
        if a150 is None:   # locate the 1.50 counterpart from the 1.60 function (offset-free reverse shape search)
            fwd = rev[key]
            a150 = fwd[0] if len(fwd) == 1 else None
            method = "reverse shape search (first word + masked hash) of 1.60 0x%x over all 1.50 .text" % b160
            ok = len(fwd) == 1
        else:
            fwd = idxB.get(A.mhash(a150, A.func_of(a150)[1]), [])
            method = "unique masked-hash match over all 1.60 starts"
            ok = len(fwd) == 1 and fwd[0] == b160
        if a150 is None:
            check(False, "%s: no unique 1.50 counterpart (%s)" % (label, [hex(x) for x in fwd])); return
        cls = xver.classify(A, B, a150, b160)
        ca, cb = callees(A, *A.func_of(a150)), callees(B, *B.func_of(b160))
        csame = len(ca) == len(cb) and all(callee_same(A, B, x, y) for x, y in zip(ca, cb))
        sa, sb = ptr_strings(A, *A.func_of(a150)), ptr_strings(B, *B.func_of(b160))
        ssame = [x for x in sa if x] == [y for y in sb if y]
        r = dict(anchor=label, a150=hex(a150), a160=hex(b160), method=method, matches=[hex(x) for x in fwd],
                 unique=ok, cls=cls[0], words=(B.func_of(b160)[1] - b160) // 4, callees=len(cb), callees_same=csame,
                 strings_same=ssame)
        rows.append(r); pairs[key] = a150
        P("  %-40s 1.50 %-9s -> 1.60 0x%x  %s  unique=%s  body=%s  %d words  callees %d same=%s  strings same=%s" %
          (label, r["a150"], b160, "fwd" if "all 1.60" in method else "rev", ok, cls[0], r["words"], len(cb), csame, ssame))
        check(ok and cls[0] == "same" and csame and ssame, "%s: identical body (modulo addresses), callees and strings" % label)

    for label, a, key in ANCH150:
        pair_row(label, a, key)
    # the remaining 1.60 StepData-cluster functions, reverse-matched (needed for the 1.50 emulation replay)
    for key in REV_KEYS[1:]:
        pair_row("(1.60 cluster) " + key, None, key)
    # switch instruction positions inside the matched FX writer/reader
    for nm, a150, key, off_b in (("FX AsIndex switch", 0x34f410, "fxAsIndex", 0x351c90),
                                 ("FX reader switch", 0x350d98, "fxGetIndex", 0x353618)):
        d = a150 - pairs[key]
        ok = F160[key] + d == off_b and "ldrls pc" in ins_at(B, off_b) and "ldrls pc" in ins_at(A, a150)
        check(ok, "%s: 1.50 0x%x is at +0x%x in its function; 1.60 0x%x at the same position" % (nm, a150, d, off_b))
        rows.append(dict(anchor=nm, a150=hex(a150), a160=hex(off_b), method="same position inside matched function",
                         unique=ok, cls="same"))
    # jump tables: same case set, each case body calls a masked-identical range function
    for nm, jt_a, jt_b in (("FX AsIndex", 0x34f410 + 8, 0x351c98), ("FX reader", 0x350d98 + 8, 0x353620)):
        ta = [A.u32(jt_a + 4 * k) - A.u32(jt_a) for k in range(72)]
        tb = [B.u32(jt_b + 4 * k) - B.u32(jt_b) for k in range(72)]
        dfl = collections.Counter(tb).most_common(1)[0][0]
        nd = [k for k in range(72) if tb[k] != dfl]
        check(ta == tb, "%s jump table (72 entries, relative): 1.50 == 1.60; non-default cases %d: %s" % (nm, len(nd), nd))
    # data tables
    ca = [A.u32(0x8a8f90 + 4 * i) for i in range(4)]; cb = [B.u32(TABLE160 + 4 * i) for i in range(4)]
    tA = A.data[A.off(0x8a8fa0):A.off(0x8a8fa0) + 72]; tB = B.data[B.off(TABLE160 + 0x10):B.off(TABLE160 + 0x10) + 72]
    ra = A.norm(*A.func_of(0x34ef94))[2]; rb = B.norm(*B.func_of(F160["only"]))[2]
    check(ra == [0x8a8f90] and rb == [TABLE160], "table re-location: the matched OnlyIndex writers' only pointer literal is "
          "1.50 %s / 1.60 %s" % ([hex(x) for x in ra], [hex(x) for x in rb]))
    check(ca == cb and tA == tB, "companion table 1.50 0x8a8f90 %s == 1.60 0x%x %s; T 1.50 0x8a8fa0 == 1.60 0x%x (72 B) %s"
          % (ca, TABLE160, cb, TABLE160 + 0x10, tA == tB))
    rows.append(dict(anchor="companion table", a150="0x8a8f90", a160=hex(TABLE160), method="pointer literal of matched OnlyIndex",
                     unique=True, cls="same" if ca == cb else "changed"))
    rows.append(dict(anchor="FX sub-slot table T", a150="0x8a8fa0", a160=hex(TABLE160 + 0x10),
                     method="matched T lookup (ldrsb [table, #0x10])", unique=True, cls="same" if tA == tB else "changed"))
    # Sequencer trigger-type setter: vtable slot + unique code-shape tail search
    vtA, vtB = 0x85b78c, 0x85e4dc
    slotA = (0x85b8cc - vtA) // 4
    check(A.u32(vtA + 4 * slotA) == 0x190500 and B.u32(vtB + 4 * slotA) == SEQ160["trigSetter"],
          "trigger-type setter: 1.50 Sequencer vt 0x%x slot %d = 0x190500; 1.60 vt 0x%x slot %d = 0x%x" %
          (vtA, slotA, vtB, slotA, B.u32(vtB + 4 * slotA)))
    tail = [A.u32(0x1906d8 + 4 * k) for k in range(4)]
    t0, t1 = B.sec[".text"]; n = (t1 - t0) // 4
    W = struct.unpack_from("<%dI" % n, B.data, B.off(t0))
    hits = [t0 + 4 * i for i in range(n - 4) if W[i] == tail[0] and W[i + 1:i + 4] == tuple(tail[1:])]
    check(hits == [0x19c19c], "code-shape: 1.50 store tail @0x1906d8 (4 words) occurs once in 1.60 .text at %s" % [hex(h) for h in hits])
    B.refine([SEQ160["trigSetter"]]); A.refine([0x190500])
    cls = xver.classify(A, B, 0x190500, SEQ160["trigSetter"])
    ta = A.norm(*A.func_of(0x190500))[0]; tb = B.norm(*B.func_of(SEQ160["trigSetter"]))[0]
    la = A.listing(*A.func_of(0x190500)); lb = B.listing(*B.func_of(SEQ160["trigSetter"]))
    diffs = ["%s -> %s" % ("%s %s" % (la[k].mnemonic, la[k].op_str), "%s %s" % (lb[k].mnemonic, lb[k].op_str))
             for k, (p, q) in enumerate(zip(ta, tb)) if p != q and p[0] == "I"]
    check(cls[0] == "imm" and len(ta) == len(tb), "trigger-type setter body class %s; differing instructions: %s" % (cls[0], diffs))
    rows.append(dict(anchor="trigger-type setter (Sequencer)", a150="0x190500", a160=hex(SEQ160["trigSetter"]),
                     method="vtable slot %d + unique code-shape tail" % slotA, unique=True, cls=cls[0], diffs=diffs))
    OUT["S2"] = rows
    return pairs


# ===============================================================================================================
# emulation rig
class Rig:
    def __init__(self, version, pairs=None):
        self.version = version
        if version == "1.60":
            self.e = EM.Emu(libs=())
            self.f = dict(F160); log_targets = [LOG160, ASSERT160]
        else:
            old = (EM.TARGET, EM.SHA)
            EM.TARGET, EM.SHA = xver.T150, xver.SHA150       # read-only 1.50 baseline; restored immediately
            try: self.e = EM.Emu(libs=())
            finally: EM.TARGET, EM.SHA = old
            self.f = {k: v for k, v in pairs.items() if v}
            s = self.f["checkValidity"]
            log_targets = sorted(set(t for t in _bl_targets(self.e, s, s + 0xf4)))
        self.logs = []
        for a in log_targets:
            self.e.add_watch(a, self._log)
        self.buf = self.e.malloc(BUFSZ)
        self.scratch = self.e.malloc(64)
        self.wlog = None
        self.e.uc.hook_add(UC_HOOK_MEM_WRITE, self._wr, begin=self.buf - 0x100, end=self.buf + BUFSZ + 0x100)

    def _log(self, em):
        self.logs.append(em.uc.reg_read(UA.UC_ARM_REG_LR))
        em.uc.reg_write(UA.UC_ARM_REG_PC, em.uc.reg_read(UA.UC_ARM_REG_LR))

    def _wr(self, uc, access, addr, size, value, _):
        if self.wlog is not None: self.wlog.update(range(addr, addr + size))

    def put(self, b): self.e.wr(self.buf, bytes(b))
    def get(self): return bytearray(self.e.rd(self.buf, BUFSZ))

    def call(self, key, *args, stack=()):
        r0, _ = self.e.call(self.f[key], *[a & 0xffffffff for a in args], stack_args=[s & 0xffffffff for s in stack])
        return r0


def _bl_targets(e, s, end):
    out = []
    for a in range(s, end, 4):
        w = struct.unpack("<I", e.uc.mem_read(a, 4))[0]
        if (w >> 24) == 0xeb:
            imm = w & 0xffffff; imm = imm - 0x1000000 if imm & 0x800000 else imm
            out.append((a + 8 + imm * 4) & 0xffffffff)
    return out


def range_of(rig, fn):
    rig.e.call(fn, rig.scratch)
    return struct.unpack("<ii", rig.e.rd(rig.scratch, 8))


def decode_case(im, blk, breg):
    """(range fn if bool != 0, range fn if bool == 0) for one switch case block (bool tested by `cmp breg, #0; beq X`)."""
    ins = [ins_at(im, blk + 4 * k) for k in range(12)]
    first_bl = lambda a: next(int(ins_at(im, a + 4 * k).split("#")[1], 16) for k in range(12) if ins_at(im, a + 4 * k).startswith("bl #"))
    if ins[0] == "cmp %s, #0" % breg:
        j = next(k for k in range(1, 4) if ins[k].startswith("beq #"))
        alt = int(ins[j].split("#")[1], 16)
        return first_bl(blk + 4 * (j + 1)), first_bl(alt)
    f = first_bl(blk)
    return f, f


def ranges_tables(im, rig):
    """Writer/reader juce::Range per (idx, bool), from the real range functions (emulated), mapped by static decode."""
    # ParamIndex writer 0x351964 / reader 0x353480: if-chain on idx 7, 8, 6, else 5 (static read, asserted in S1x)
    pw = {(5, 1): 0x348a50, (5, 0): 0x348878, (6, 1): 0x348dc0, (6, 0): 0x348bec,
          (7, 1): 0x349138, (7, 0): 0x348f64, (8, 1): 0x34cd70, (8, 0): 0x34ccb0}
    pr = {(5, 1): 0x348878, (5, 0): 0x348a50, (6, 1): 0x348bec, (6, 0): 0x348dc0,
          (7, 1): 0x348f64, (7, 0): 0x349138, (8, 1): 0x34cd70, (8, 0): 0x34cd70}
    sites = {0x3519b0: 0x348a50, 0x351ad4: 0x348878, 0x351a8c: 0x348dc0, 0x351aec: 0x348bec, 0x351a70: 0x349138,
             0x351aa4: 0x348f64, 0x3519cc: 0x34cd70, 0x351abc: 0x34ccb0,
             0x3534d4: 0x348878, 0x35353c: 0x348a50, 0x35354c: 0x348bec, 0x353564: 0x348dc0, 0x3534e4: 0x348f64,
             0x35355c: 0x349138, 0x353554: 0x34cd70}
    bad = [hex(a) for a, f in sites.items() if ins_at(im, a) != "bl #0x%x" % f]
    check(not bad, "ParamIndex range call sites (17 bl, writer if-chain 7/8/6/else-5 on the bool r3, reader on r2) %s" % bad)
    fxw, fxr = {}, {}
    for nm, jt, breg, dst in (("w", 0x351c98, "r5", fxw), ("r", 0x353620, "r3", fxr)):
        t = [im.u32(jt + 4 * k) for k in range(72)]
        dfl = collections.Counter(t).most_common(1)[0][0]
        for k in range(72):
            if t[k] == dfl: continue
            f1, f0 = decode_case(im, t[k], breg)
            dst[(k, 1)] = f1; dst[(k, 0)] = f0
    cache = {}
    R = lambda f: cache.setdefault(f, range_of(rig, f))
    tabs = dict(pw={k: R(f) for k, f in pw.items()}, pr={k: R(f) for k, f in pr.items()},
                fw={k: R(f) for k, f in fxw.items()}, fr={k: R(f) for k, f in fxr.items()})
    inv = sorted(set(k for (k, b) in fxw if fxw[(k, 1)] != fxw[(k, 0)]))
    inv_r = sorted(set(k for (k, b) in fxr if fxr[(k, 1)] != fxr[(k, 0)]))
    P("  range functions emulated: %d; FX cases with a bool-dependent range: writer %s, reader %s" % (len(cache), inv, inv_r))
    for k in inv:
        P("    FX %d: writer b=1 %s b=0 %s | reader b=1 %s b=0 %s" % (k, tabs["fw"][(k, 1)], tabs["fw"][(k, 0)],
                                                                   tabs["fr"][(k, 1)], tabs["fr"][(k, 0)]))
    for i in (5, 6, 7, 8):
        P("    ParamIndex %d: writer b=1 %s b=0 %s | reader b=1 %s b=0 %s" % (i, tabs["pw"][(i, 1)], tabs["pw"][(i, 0)],
                                                                          tabs["pr"][(i, 1)], tabs["pr"][(i, 0)]))
    OUT["ranges"] = {k: {"%d/%d" % kk: list(v) for kk, v in d.items()} for k, d in tabs.items()}
    return tabs


# ===============================================================================================================
# E1 (SC1)
def e1(rig, rig150):
    P("== E1 SC1: record size, header, programmed test, valid types (real 1.60 code)")
    res = {}
    # ctors: write footprint on a 0xA5-filled buffer
    for nm, key, args in (("StepData()", "ctor0", ()), ("StepData(15)", "ctorT", (15,))):
        rig.put(b"\xa5" * BUFSZ); rig.wlog = set()
        rig.call(key, rig.buf, *args)
        foot = sorted(a - rig.buf for a in rig.wlog); rig.wlog = None
        got = rig.get(); exp = M.ctor(M.new_buffer(BUFSZ, 0xa5), 15)
        check(foot[0] == 0 and foot[-1] == 151 and len(foot) == 152 and got == exp,
              "%s writes exactly bytes [0, %d] (%d bytes) and equals the model record" % (nm, foot[-1], len(foot)))
        res[nm] = dict(footprint=[foot[0], foot[-1], len(foot)], record_hex=bytes(got[:M.RECORD]).hex())
    dump = rig.get()[:M.RECORD]
    hdr = struct.unpack_from("<iii", dump, 0)
    words = [M.unpack(M.rd32(dump, M.slot_off(s))) for s in range(M.NSLOTS)]
    P("  default record: header %s; slot (idx, value22, vct): 0-22 idx %s; 23-34 idx %s; all value %s, vct %s" %
      (hdr, [w[0] for w in words[:23]], [w[0] for w in words[23:]], sorted(set(w[1] for w in words)), sorted(set(w[2] for w in words))))
    P("  slot 0 word 0x%08x, slot 10 word 0x%08x, slot 23 word 0x%08x" % (M.rd32(dump, 12), M.rd32(dump, 52), M.rd32(dump, 104)))
    res["default_header"] = hdr
    # StepData(type) for every type
    bad = 0; types = list(range(-1, 17)) + [255, 0x7fffffff, -0x80000000, -127]
    for t in types:
        rig.put(b"\x5a" * BUFSZ); rig.call("ctorT", rig.buf, t)
        if rig.get() != M.ctor(M.new_buffer(BUFSZ, 0x5a), t): bad += 1
    check(bad == 0, "StepData(type) for %d types (-1..16, 255, INT_MAX, INT_MIN, -127): +8 = type verbatim, rest default (%d bad)" % (len(types), bad))
    # StepSequence ctor: allocation sizes and stride
    for nt, ns in ((16, 64), (3, 5)):
        e = rig.e; obj = e.malloc(0x40); e.wr(obj, b"\0" * 0x40); a0 = len(e.allocs)
        e.call(F160["stepSeqCtor"], obj, nt, ns, 4, stack_args=[16])
        al = [(a, n) for a, n, k in e.allocs[a0:]]
        arr = e.u32(obj + 8)
        tracks = [e.u32(arr + 4 * t) for t in range(nt)]
        sizes = [n for a, n in al if a in tracks]
        recs_ok = all(bytes(e.rd(tracks[t] + 152 * s, 152)) == bytes(M.ctor(M.new_buffer(), 15)) for t in range(nt) for s in range(ns))
        hdrb = list(e.rd(obj, 5))
        check(al[0][1] == 4 * nt and sizes == [152 * ns] * nt and recs_ok,
              "StepSequence ctor(%d, %d): pointer array malloc(%d), %d track arrays malloc(%d = 152 x %d), all %d records = "
              "StepData() default; bytes +0..+4 = %s" % (nt, ns, al[0][1], len(sizes), sizes[0], ns, nt * ns, hdrb))
        res["stepseq_%dx%d" % (nt, ns)] = dict(allocs=[n for a, n in al], bytes=hdrb)
    # isProgrammed / isEmpty grid (all types)
    tr = [-128, -127, -126, -1, 0, 7, 15, 16, 127]; st = [-127, -126, -125, -1, 0, 63, 64]; n = bad = 0
    for t in tr:
        for s in st:
            for ty in range(-1, 17):
                b = M.ctor(M.new_buffer(BUFSZ)); struct.pack_into("<iii", b, 0, t, s, ty); rig.put(b)
                p = rig.call("isProg", rig.buf); q = rig.call("isEmpty", rig.buf); n += 1
                if p != M.is_programmed(b) or q != M.is_empty(b): bad += 1
    check(bad == 0, "isProgrammed 0x351128 / isEmpty 0x35114c: %d header x type cases = model (track != -127 && step != -126)" % n)
    # checkValidity grid
    tr2 = [-128, -127, -126, -1, 0, 15, 16, 127, 0x7fffffff]; st2 = [-127, -126, -125, -1, 0, 63, 64, 255]
    ty2 = list(range(-1, 17)) + [255, 0x7fffffff, -127]; n = bad = 0; valid = []
    for t in tr2:
        for s in st2:
            for ty in ty2:
                for c0 in (0, 1, 5):
                    b = M.ctor(M.new_buffer(BUFSZ)); struct.pack_into("<iii", b, 0, t, s, ty); rig.put(b)
                    cnt = rig.scratch; rig.e.w32(cnt, c0); rig.logs = []
                    rig.call("checkValidity", rig.buf, cnt)
                    c1, nl = M.check_validity(b, c0); n += 1
                    if rig.get() != b or rig.e.u32(cnt) != c1 or len(rig.logs) != nl: bad += 1
                    if t == 0 and s == 0 and c0 == 0 and rig.e.u32(cnt) == 0: valid.append(ty)
    check(bad == 0, "checkValidity 0x3546d8: %d (track, step, type, counter) cases = model (header + counter + log calls)" % n)
    check(valid == [0, 8, 9, 10, 11, 12, 15], "valid trigger types among -1..16, 255, INT_MAX, -127: %s (invalid -> 15)" % valid)
    res["valid_types"] = valid
    OUT["E1"] = res


# ===============================================================================================================
# E2 (SC2)
EDGE_I = [0, 1, -1, 2, -2, 127, 128, 255, 256, 0x1fffff, 0x200000, -0x200000, -0x200001, 0x3fffff, 0x400000, -0x400000,
          -0x400001, 0x7fffffff, -0x80000000, -32768, -32767, -32769, 1411199, 1411200, 1411201, -1411199, -1411200,
          -1411201, 2822400, 2822399, -2822400, 1411200 * 1000 + 7, -1411200 * 1521, 1411200 * 1521, 0x3fffff * 1411200 // 1411200]


def f2b(x): return M.f32_bits(x)


EDGE_F = [0, 0x80000000, f2b(1.0), f2b(-1.0), f2b(0.5), f2b(-0.5), f2b(1.0 / 2097151), f2b(0.5 / 2097151), f2b(1.5 / 2097151),
          f2b(2.5 / 2097151), f2b(1.0000001), f2b(0.99999994), f2b(1.5), f2b(-1.5), f2b(2.0), f2b(-2.0), f2b(1.9999999),
          f2b(2.0000002), f2b(1e10), f2b(-1e10), f2b(3e38), f2b(-3e38), 0x7f800000, 0xff800000, 0x7fc00000, 0x7fc00001,
          0x7f800001, 0xffc12345, 0x7fbfffff, 1, 0x80000001, 0x00800000, f2b(-32768.0), f2b(-32768.9), f2b(-32767.5),
          f2b(-32769.0), f2b(-32767.0), f2b(0.25), f2b(1 / 3), f2b(127 / 127.0), f2b(64 / 127.0), f2b(4194304 / 2097151),
          f2b(2097152 / 2097151), f2b(-4194304 / 2097151), f2b(-4194305 / 2097151)]


def rnd_f(r):
    k = r.random()
    if k < 0.45: return f2b(r.uniform(-1.2, 1.2))
    if k < 0.6: return f2b(r.randint(-2097160, 2097160) / 2097151 + r.choice([0, 0.5 / 2097151]))
    if k < 0.8: return f2b(r.uniform(-3, 3))
    return r.getrandbits(32)


def rnd_i(r):
    k = r.random()
    if k < 0.3: return r.randint(-300, 300)
    if k < 0.6: return r.randint(-0x400010, 0x400010)
    if k < 0.8: return r.randint(-0x80000000, 0x7fffffff)
    return r.randint(-1411200 * 3000, 1411200 * 3000)


def raw_random(r):
    b = M.new_buffer(BUFSZ)
    for o in range(0, BUFSZ, 4): M.wr32(b, o, r.getrandbits(32))
    for s in r.sample(range(M.NSLOTS), r.randint(0, 12)):     # some EMPTY fields
        M.set_field(b, s, M.EMPTY)
    return b


class Runner:
    def __init__(self, rigs, comp, T, tabs):
        self.rigs = rigs; self.comp = comp; self.T = T; self.t = tabs
        self.counts = collections.Counter(); self.bad = collections.Counter(); self.badx = collections.defaultdict(list)
        self.x150 = collections.Counter()
        self.base = M.ctor(M.new_buffer(BUFSZ))
        self.rec = []

    def op(self, fam, start, real_args, model_fn, ret=False, stack=()):
        """Run one real call on every rig from `start`; compare buffer (and r0 if ret) with the model and with each other."""
        mb = bytearray(start); mret = model_fn(mb)
        outs = []
        for rig in self.rigs:
            rig.put(start)
            r0 = rig.call(fam[0], rig.buf, *real_args, stack=stack)
            outs.append((rig.get(), r0 & 0xffffffff))
        self.counts[fam[1]] += 1
        got, r0 = outs[0]
        if fam[1] in ("AsFloat", "FxAsFloat"):
            self.rec.append((fam[1],) + tuple(real_args[:2]) + (got,) if fam[1] == "FxAsFloat" else
                            (fam[1], real_args[0], real_args[1], got))
        ok = got == mb and (not ret or r0 == (mret & 0xffffffff))
        if not ok:
            self.bad[fam[1]] += 1
            if len(self.badx[fam[1]]) < 5:
                self.badx[fam[1]].append(dict(args=[hex(a & 0xffffffff) for a in real_args], stack=list(stack), r0=hex(r0),
                                              model=hex(mret & 0xffffffff) if ret else None,
                                              diff=[(i, got[i], mb[i]) for i in range(BUFSZ) if got[i] != mb[i]][:8]))
        for g, rr in outs[1:]:
            if g != got or (ret and rr != r0): self.x150[fam[1]] += 1
        return got

    # writer + reads
    def only(self, start, idx, v, vct):
        self.op(("only", "OnlyIndex"), start, (idx, v, vct), lambda b: M.only_index(b, idx, v, vct, self.comp))

    def get_idx(self, start, idx):
        self.op(("getIdx", "getAsIndex(raw)"), start, (idx,), lambda b: M.get_index(b, idx, self.comp), ret=True)

    def as_float(self, start, idx, vb, vct):
        self.op(("asFloat", "AsFloat"), start, (idx, vb, vct), lambda b: M.as_float(b, idx, vb, vct))

    def get_float(self, start, idx):
        self.op(("getFloat", "getAsFloat"), start, (idx,), lambda b: M.get_float(b, idx), ret=True)

    def as_index(self, start, idx, i, bb, vct):
        self.op(("asIndex", "AsIndex"), start, (idx, i, bb), lambda b: M.as_index(b, idx, i, bb, vct, self.t["pw"]), stack=(vct,))

    def get_as_index(self, start, idx, bb):
        self.op(("getAsIndex", "getIndex(norm)"), start, (idx, bb), lambda b: M.get_as_index(b, idx, bb, self.t["pr"]), ret=True)

    def fx_as_float(self, start, u, k, vb, vct):
        self.op(("fxAsFloat", "FxAsFloat"), start, (u, k, vb), lambda b: M.fx_as_float(b, u, k, vb, vct, self.T), stack=(vct,))

    def fx_get_float(self, start, u, k):
        self.op(("fxGetFloat", "FxGetFloat"), start, (u, k), lambda b: M.fx_get_float(b, u, k, self.T), ret=True)

    def fx_as_index(self, start, u, k, i, bb, vct):
        self.op(("fxAsIndex", "FxAsIndex"), start, (u, k, i), lambda b: M.fx_as_index(b, u, k, i, bb, vct, self.T, self.t["fw"]),
                stack=(bb, vct))

    def fx_get_index(self, start, u, k, bb):
        self.op(("fxGetIndex", "FxGetIndex"), start, (u, k, bb), lambda b: M.fx_get_index(b, u, k, bb, self.T, self.t["fr"]), ret=True)


def e2(rn, quick):
    P("== E2 SC2: lock-word packing and value laws, real writers/readers vs model%s" %
      (" (and the same cases through 1.50)" if len(rn.rigs) > 1 else ""))
    r = random.Random(7)
    base = rn.base
    mult = 1 if quick else 12
    # --- OnlyIndex + getAsIndex(raw) --------------------------------------------------------------------------
    idxs = list(range(0, 35)) + [35, 40, 63, 64, 100, 127, 128, 129, 200, 255]
    for idx in idxs:
        for v in EDGE_I + [rnd_i(r) for _ in range(6 * mult)]:
            vct = r.choice([0, 1, 2, 3, 7, 0xffffffff])
            st = base if r.random() < 0.7 else raw_random(r)
            rn.only(st, idx, v, vct)
            mb = bytearray(st); M.only_index(mb, idx, v, vct, rn.comp)
            rn.get_idx(mb, idx)
            if 1 <= idx <= 3: rn.get_idx(mb, rn.comp[idx - 1])
    for _ in range(300 * mult):
        rn.get_idx(raw_random(r), r.choice(idxs))
    # explicit round trip summary (model-free check of the value law on in-range values)
    # --- AsFloat + getAsFloat ---------------------------------------------------------------------------------
    for idx in (4, 5, 6, 7, 8, 9, 0, 22):
        for vb in EDGE_F + [rnd_f(r) for _ in range(30 * mult)]:
            vct = r.choice([0, 1, 2, 3])
            st = base if r.random() < 0.7 else raw_random(r)
            rn.as_float(st, idx, vb, vct)
            mb = bytearray(st); M.as_float(mb, idx, vb, vct)
            rn.get_float(mb, idx)
    for _ in range(200 * mult):
        rn.get_float(raw_random(r), r.choice([0, 4, 5, 6, 7, 8, 9, 22]))
    # --- AsIndex + getIndex(norm) -----------------------------------------------------------------------------
    for idx in (4, 5, 6, 7, 8, 9):
        for bb in (0, 1):
            lo, hi = rn.t["pw"].get((idx, bb), (0, 128))
            vals = list(range(lo - 3, hi + 3)) + [-32768, -0x80000000, 0x7fffffff, 1000, -1000] + [rnd_i(r) for _ in range(4 * mult)]
            for i in vals:
                vct = r.choice([0, 1, 2, 3])
                rn.as_index(base, idx, i, bb, vct)
                mb = bytearray(base); M.as_index(mb, idx, i, bb, vct, rn.t["pw"])
                rn.get_as_index(mb, idx, bb); rn.get_as_index(mb, idx, 1 - bb)
    for _ in range(200 * mult):
        rn.get_as_index(raw_random(r), r.choice([4, 5, 6, 7, 8, 9]), r.choice([0, 1]))
    # --- FX AsFloat + FxGetFloat ------------------------------------------------------------------------------
    for k in list(range(0, 76)) + [100, 255, 0xffffffff]:
        for u in (0, 1):
            for vb in r.sample(EDGE_F, 6) + [rnd_f(r) for _ in range(2 * mult)]:
                vct = r.choice([0, 1, 2, 3])
                rn.fx_as_float(base, u, k, vb, vct)
                mb = bytearray(base); M.fx_as_float(mb, u, k, vb, vct, rn.T)
                rn.fx_get_float(mb, u, k)
    for u in (2, 0xffffffff):
        for k in (0, 5, 56, 71, 80):
            rn.fx_as_float(base, u, k, f2b(0.3), 1)
    for _ in range(200 * mult):
        rn.fx_get_float(raw_random(r), r.choice([0, 1]), r.choice(list(range(0, 76))))
    # --- FX AsIndex + FxGetIndex ------------------------------------------------------------------------------
    for k in list(range(0, 76)) + [255]:
        for bb in (0, 1):
            lo, hi = rn.t["fw"].get((k, bb), (0, 10))
            span = list(range(lo - 2, lo + 3)) + list(range(hi - 3, hi + 2)) + [r.randint(lo, hi) for _ in range(3 * mult)]
            for i in span + [-32768, 0x7fffffff, -0x80000000]:
                u = r.choice([0, 1]); vct = r.choice([0, 1, 2, 3])
                rn.fx_as_index(base, u, k, i, bb, vct)
                mb = bytearray(base); M.fx_as_index(mb, u, k, i, bb, vct, rn.T, rn.t["fw"])
                rn.fx_get_index(mb, u, k, bb); rn.fx_get_index(mb, u, k, 1 - bb)
    for _ in range(200 * mult):
        rn.fx_get_index(raw_random(r), r.choice([0, 1]), r.choice(list(range(0, 76))), r.choice([0, 1]))
    tot = sum(rn.counts.values()); badt = sum(rn.bad.values())
    for fam in rn.counts:
        P("  %-18s %6d calls, %d mismatches vs model%s" % (fam, rn.counts[fam], rn.bad[fam],
                                                         (", 1.50 differs in %d" % rn.x150[fam]) if len(rn.rigs) > 1 else ""))
        for x in rn.badx.get(fam, []): P("     e.g. %s" % x)
    check(badt == 0, "E2: %d real 1.60 accessor calls, %d mismatches vs harness/models/stepdata.py" % (tot, badt))
    if len(rn.rigs) > 1:
        check(sum(rn.x150.values()) == 0, "E2: the same %d calls through the 1.50 code give identical records/returns" % tot)
    OUT["E2"] = dict(counts=dict(rn.counts), mismatches=dict(rn.bad), differ_150=dict(rn.x150), examples=dict(rn.badx))
    # value-law illustrations (model == real is already established above; these are derived from the model)
    ill = {}
    for v in (1.0, 0.5, -1.0, 1.0000001, 1.5, 2.0, -2.0, float("nan"), float("inf")):
        b = M.ctor(M.new_buffer(BUFSZ)); M.as_float(b, 5, f2b(v), 0)
        ill["AsFloat(%r)" % v] = (M.get_field(b, 5), struct.unpack("<f", struct.pack("<I", M.get_float(b, 5)))[0])
    for v in (1411200 * 3 + 5, -1411205, 1411200, 5):
        b = M.ctor(M.new_buffer(BUFSZ)); M.only_index(b, 2, v, 0, rn.comp)
        ill["OnlyIndex(2, %d)" % v] = (M.get_field(b, 2), M.get_field(b, 17), M.get_index(b, 2, rn.comp))
    for i in (0, 64, 127):
        b = M.ctor(M.new_buffer(BUFSZ)); M.as_index(b, 5, i, 1, 0, rn.t["pw"])
        ill["AsIndex(5, %d, b=1)" % i] = (M.get_field(b, 5), M.get_as_index(b, 5, 1, rn.t["pr"]), M.get_as_index(b, 5, 0, rn.t["pr"]))
    for i in (0, 6, 11):
        b = M.ctor(M.new_buffer(BUFSZ)); M.as_index(b, 8, i, 1, 0, rn.t["pw"])
        ill["AsIndex(8, %d, b=1)" % i] = (M.get_field(b, 8), M.get_as_index(b, 8, 1, rn.t["pr"]), M.get_as_index(b, 8, 0, rn.t["pr"]))
    for i in (0, 64, 127):
        b = M.ctor(M.new_buffer(BUFSZ)); M.as_index(b, 8, i, 0, 0, rn.t["pw"])
        ill["AsIndex(8, %d, b=0)" % i] = (M.get_field(b, 8), M.get_as_index(b, 8, 0, rn.t["pr"]))
    for k, v in ill.items(): P("  law: %-24s -> %s" % (k, v))
    OUT["E2"]["illustrations"] = {k: list(v) for k, v in ill.items()}


# ===============================================================================================================
# E3 (SC4)
def e3(rig):
    P("== E3 SC4: step matrix address law through real Sequencer-level code")
    e = rig.e; res = {}
    TID = 0x7777
    e.add_watch(SEQ160["getTid"], lambda em: (em.setr(0, TID), em.uc.reg_write(UA.UC_ARM_REG_PC, em.uc.reg_read(UA.UC_ARM_REG_LR))))
    # PatternData stand-in with the REAL StepSequence object at +0x24 (16 x 64)
    pd = e.malloc(0x60); e.wr(pd, b"\0" * 0x60)
    e.call(F160["stepSeqCtor"], pd + 0x24, 16, 64, 4, stack_args=[16])
    tracks = [e.u32(e.u32(pd + 0x2c) + 4 * t) for t in range(16)]
    # SwitchableObject<PatternData,17> chain as read by 0x19c164..0x19c198 (F022 structure): [seq+0x1b8] -> [X] = per-pattern
    # array; [seq+0xb4]+0x68 = current pattern index; entry: +8 cell (scene idx), +0x50 map, +0xc objects
    P_IDX, SCENE = 3, 5
    ss = e.malloc(0x100); e.wr(ss, b"\0" * 0x100)
    cell = e.malloc(4); e.w32(cell, SCENE)
    e.w32(ss + 8, cell)
    for k in range(17): e.w32(ss + 0x50 + 4 * k, k); e.w32(ss + 0xc + 4 * k, 0)
    e.w32(ss + 0xc + 4 * SCENE, pd)
    parr = e.malloc(4 * 17); e.wr(parr, b"\0" * 68); e.w32(parr + 4 * P_IDX, ss)
    x = e.malloc(4); e.w32(x, parr)
    y = e.malloc(0x80); e.wr(y, b"\0" * 0x80); e.w32(y + 0x68, P_IDX)
    seq = e.malloc(0x1900); e.wr(seq, b"\0" * 0x1900)
    vt = e.malloc(4 * 160)
    for k in range(160): e.w32(vt + 4 * k, e._trap("UNMODELLED Sequencer vt+0x%x" % (4 * k)))
    e.w32(vt + 4 * 77, SEQ160["isStepProg"])        # the real slot 77 (isStepProgrammed) as the setter's gate
    e.w32(seq, vt); e.w32(seq + 0x1b8, x); e.w32(seq + 0xb4, y); e.w32(seq + 0x1850 + 0x18, TID)
    # (a) trigger-type setter on unprogrammed steps: must write nothing
    snap = [bytes(e.rd(t, 152 * 64)) for t in tracks]
    for t in range(16):
        for s in range(64):
            e.call(SEQ160["trigSetter"], seq, t, s, 1000 + 64 * t + s)
    same = all(bytes(e.rd(tracks[t], 152 * 64)) == snap[t] for t in range(16))
    check(same, "slot 80 setter on 1024 unprogrammed steps: real gate slot 77 (isProgrammed of [t][s]) -> no write")
    # (b) programme every step with header (t, s) through the model-independent memory, then set the type
    for t in range(16):
        for s in range(64):
            e.wr(tracks[t] + 152 * s, struct.pack("<ii", t, s))
    bad = 0
    for t in range(16):
        for s in range(64):
            e.call(SEQ160["trigSetter"], seq, t, s, 1000 + 64 * t + s)
    for t in range(16):
        blk = e.rd(tracks[t], 152 * 64)
        for s in range(64):
            rec = blk[152 * s:152 * s + 152]
            exp = bytearray(M.ctor(M.new_buffer(), 1000 + 64 * t + s)); struct.pack_into("<ii", exp, 0, t, s)
            if bytes(rec) != bytes(exp): bad += 1
    check(bad == 0, "slot 80 setter(t, s, type) on 1024 programmed steps: exactly +8 of tracks[t] + 152*s changed (%d bad)" % bad)
    # (c) FX reader 0x196dd0(seq, t, s, unit, fxIdx, bool, patternIdx): plant raw values, read back (fxIdx 11 has no range case)
    for t in range(16):
        for s in range(64):
            e.w32(tracks[t] + 152 * s + M.slot_off(23), M.pack(11, 64 * t + s + 1, 0))
            e.w32(tracks[t] + 152 * s + M.slot_off(29), M.pack(11, -(64 * t + s + 1), 0))
    bad = 0; n = 0
    for t in range(16):
        for s in range(64):
            for u, sign in ((0, 1), (1, -1)):
                for pidx in (-1, P_IDX):
                    r0, _ = e.call(SEQ160["fxReader"], seq, t, s, u, stack_args=[11, 0, pidx & 0xffffffff])
                    n += 1
                    if sx(r0) != sign * (64 * t + s + 1): bad += 1
    check(bad == 0, "FX reader 0x196dd0 (current and explicit pattern): %d reads = value planted at tracks[t] + 152*s (%d bad)" % (n, bad))
    # (d) Steps save 0x35dae0: capture the stream writes (stream ctors stubbed), stop after the track loop
    writes = []
    def stub(em): em.setr(0, 0); em.uc.reg_write(UA.UC_ARM_REG_PC, em.uc.reg_read(UA.UC_ARM_REG_LR))
    for a in (0x625498, 0x64c124, 0x64c21c): e.add_watch(a, stub)
    def wr(em):
        writes.append((em.r(1), em.r(2))); em.setr(0, 1); em.uc.reg_write(UA.UC_ARM_REG_PC, em.uc.reg_read(UA.UC_ARM_REG_LR))
    e.add_watch(0x642548, wr)
    e.uc.reg_write(UA.UC_ARM_REG_SP, EM.STACK_BASE + EM.STACK_SIZE - 0x400)
    e.setr(0, pd); e.setr(1, 0); e.uc.reg_write(UA.UC_ARM_REG_LR, EM.SENTINEL); e.error = None
    e.uc.emu_start(F160["stepsSave"], 0x35db60, count=200000)
    order_ok = [w[0] for w in writes] == tracks and all(w[1] == 152 * 64 for w in writes)
    total = sum(w[1] for w in writes)
    check(e.error is None and order_ok and total == M.blob_size(),
          "Steps save: %d writes, write k = (tracks[k], %d B) in track order; blob = %d B = 16 x 64 x 152, offset (t*64+s)*152"
          % (len(writes), writes[0][1] if writes else -1, total))
    res["save_writes"] = [[hex(a), n] for a, n in writes[:2]] + ["..."]
    # (e) v3 record reader 0x354f7c(rec, stream): stream slot 4 (vt+0x10) read(buf, n) supplies one 152-byte record
    src = M.new_buffer(152)
    rr = random.Random(11)
    struct.pack_into("<iii", src, 0, 7, 33, 11)
    for k in range(M.NSLOTS): M.wr32(src, M.slot_off(k), rr.getrandbits(32))
    stream = e.malloc(0x20); svt = e.malloc(0x40)
    reads = []
    def rd(em):
        reads.append(em.r(2)); em.wr(em.r(1), bytes(src[:em.r(2)])); em.setr(0, em.r(2))
    for k in range(16): e.w32(svt + 4 * k, e._trap("UNMODELLED stream vt+0x%x" % (4 * k)))
    EM.STUBS["H007 stream read"] = (rd, "stand-in InputStream::read")
    e.w32(svt + 0x10, e._trap("H007 stream read")); e.served["H007 stream read"] = "stand-in"
    e.w32(stream, svt)
    rec = e.malloc(160); e.wr(rec, b"\0" * 160)
    e.call(F160["readV3"], rec, stream)
    check(reads == [152] and bytes(e.rd(rec, 152)) == bytes(src),
          "readStepDataForVer v3 0x354f7c: one read of %s bytes; record = the 152 serialised bytes (header + 35 words)" % reads)
    # (f) StepData copy-ctor 0x350960 / operator= 0x350e28 (used by set-step slot 73 0x19bb7c and the realtime path):
    #     the header comes from the source verbatim, nothing re-derives it from the matrix position
    rr = random.Random(12); okc = 0; N = 200
    for k in range(N):
        src = M.new_buffer(152)
        for o in range(0, 152, 4): M.wr32(src, o, rr.getrandbits(32))
        a = e.malloc(160); b = e.malloc(160)
        e.wr(a, bytes(src)); e.wr(b, b"\x33" * 160)
        e.call(F160["copyCtor"] if k % 2 else F160["assign"], b, a)
        okc += bytes(e.rd(b, 152)) == bytes(src) and bytes(e.rd(b + 152, 8)) == b"\x33" * 8
    check(okc == N, "copy-ctor 0x350960 / operator= 0x350e28: %d/%d random records copied bit-exactly (header incl.), "
          "nothing written past +152" % (okc, N))
    OUT["E3"] = res


# ===============================================================================================================
# alternatives (explicitly tested): variants of the value law that the E2 cases must be able to tell apart
def alternatives(rn):
    P("== ALT alternative value laws, replayed on the recorded E2 writer cases (real results)")
    def v_sat(r):        # saturating clamp to the signed 22-bit range (the 'R001 round(v*2097151)' reading)
        return max(-0x200000, min(0x1fffff, r))
    def v_trunc(fb):     # round toward zero instead of the magic round-half-even
        x = struct.unpack("<f", struct.pack("<I", M.f32_mul(fb, M.f32_bits(M.K_WRITE))))[0]
        return M.clamp22(int(x)) if math.isfinite(x) else 0
    def v_double(fb):    # product in double, no f32 rounding
        x = struct.unpack("<f", struct.pack("<I", fb))[0] * 2097151.0
        if not math.isfinite(x): return 0
        return M.clamp22(int(round(x)))
    alts = {
        "saturating clamp": lambda fb: v_sat(M.magic_low(M.f32_mul(fb, M.f32_bits(M.K_WRITE)))),
        "truncation instead of round-half-even": v_trunc,
        "double-precision product": v_double,
    }
    res = {}
    cases = [c for c in rn.rec if c[0] == "AsFloat" and M.f2i_trunc(c[2]) != M.EMPTY and 5 <= c[1] <= 8]
    for nm, f in alts.items():
        miss = sum(1 for (_, idx, vb, got) in cases if f(vb) != M.sext22(M.rd32(got, M.slot_off(idx)) >> 8))
        res[nm] = miss
        check(miss > 0, "alternative '%s' disagrees with the real AsFloat writer in %d of %d cases (refuted)" % (nm, miss, len(cases)))
    exact = sum(1 for (_, idx, vb, got) in cases if M._norm_write(vb) == M.sext22(M.rd32(got, M.slot_off(idx)) >> 8))
    check(exact == len(cases), "the model law agrees in %d of %d" % (exact, len(cases)))
    # FX slot law alternative: T maps every fxIdx 0..71 to a sub-slot 0..5 (i.e. no -1 entry)
    T = rn.T
    alt_slot = lambda u, k: 23 + 6 * u + (T[k] if T[k] >= 0 else 0)
    fx = [c for c in rn.rec if c[0] == "FxAsFloat" and c[1] in (0, 1) and 0 <= c[2] <= 71 and T[c[2]] < 0]
    miss = 0
    for (_, u, k, got) in fx:
        if M.rd32(got, M.slot_off(alt_slot(u, k))) == M.rd32(M.ctor(M.new_buffer(BUFSZ)), M.slot_off(alt_slot(u, k))):
            miss += 1
    check(fx and miss == len(fx), "alternative 'every fxIdx 0..71 has a sub-slot 0..5' refuted: fxIdx 56 writes slot 22+6u (%d cases)" % len(fx))
    OUT["ALT"] = dict(asfloat_cases=len(cases), misses=res, fx56_cases=len(fx))


# ===============================================================================================================
def main():
    global LOGF
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "out", "H007"))
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--no150", action="store_true", help="skip the 1.50 replay in E2")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    LOGF = open(os.path.join(a.out, "log.txt"), "w")
    t0 = time.time()
    im = sp16img.Image()
    A, B = xver.load()
    P("H007 StepData layout — 1.60 %s…, 1.50 baseline %s… (read-only)" % (xver.SHA160[:12], xver.SHA150[:12]))
    comp, T = s1(im)
    pairs = s2(A, B)
    rig = Rig("1.60")
    tabs = ranges_tables(im, rig)
    e1(rig, None)
    rigs = [rig] if a.no150 else [rig, Rig("1.50", pairs)]
    rn = Runner(rigs, comp, T, tabs)
    e2(rn, a.quick)
    alternatives(rn)
    e3(Rig("1.60"))
    OUT["fails"] = FAILS
    js = json.dumps(OUT, indent=1, sort_keys=True, default=str)
    open(os.path.join(a.out, "report.json"), "w").write(js)
    P("report sha256 %s" % hashlib.sha256(js.encode()).hexdigest())
    P("RESULT: %d failed checks (%.0f s)" % (len(FAILS), time.time() - t0))
    for f in FAILS: P("  FAILED: " + f)


if __name__ == "__main__":
    main()
