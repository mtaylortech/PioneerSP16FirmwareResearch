#!/usr/bin/env python3
"""H001 — the 1.60 Sequencer object: classes/vtables (RTTI), sizeof + constructor (emulated, object dumped), the named fields with
writers and readers, and one alternative explanation (transport state held by another object).

Target: target/EP085_Main_R_fw160 (1.60, SHA-256 3d1392a6…5464), read-only. Our own code; firmware bytes are read at run time and
never written to the outputs (the outputs hold addresses, offsets, values and instruction text only).

Sections
  S1  RTTI of class `9Sequencer` (typeinfo 0x85e96c): bases + sub-object offsets, every vtable group with its slots; asserts
      IAudioProcessor slot 5 = 0x191218 and IRealTimeSequenceEditor slot 5 = thunk 0x1901b0 -> 0x1901b8.
  S2  construction site in HTAS slot 55 (new 0x1890, ctor 0x19484c, store sys+0x598), the classes of the ctor's object arguments
      (vptrs their ctors store), then E1 = unicorn emulation of the REAL ctor 0x19484c with stand-in argument objects; the
      0x1890-byte object is dumped (offset -> initial value / kind) and the 9 vptrs checked against S1.
  S3  `this`-field census over the Sequencer's method closure (lib/thiscensus.py, heuristic) and instruction assertions at every
      cited writer/reader; emulations:
        E2 prepareToPlay (slot 3 0x191130): fs -> +0x248, n -> +0x250 and T[0], +0x260 = n/(60*fs), +0x22c/+0x230 from PatternData.
        E3 processBlock 0x191218 prologue, run to 0x1913dc (state != 1, 4 tempos x 300 blocks): +0x278 = ClockManager vt+0x2c,
           +0x258 = (+0x260)*(+0x278), +0x268 = fmod(+0x268 + L, +0x230), +0x280 = PlayHeadManager vt+0x28; bit-exact vs Python.
        E3b processBlock with state 1, run to 0x191844: +0x258 = PlayHeadManager vt+0x1c(0); +0x268 not written.
        E4 ISequencerTransport getters through the secondary vtable (this+0x8c): slots 7, 10, 12, 17, 20, 24, 25, 27, 31, 36.
        E5 ISequencerTransport slot 3 (start) / slot 5 (stop): +0x23c 0 -> 1 and -> 0, PlayHeadManager calls recorded.
  S4  alternative: transport (play state, position, tempo) lives in a separate object the Sequencer points to.
Run: .venv/bin/python -B harness/H001_sequencer_object.py --out harness/out/H001
"""
import argparse, hashlib, json, math, os, re, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(HERE, "lib"))
import darwin_ctr_fix                                          # noqa: E402
darwin_ctr_fix.install()
import emu                                                     # noqa: E402
from emu import SENTINEL, d2u, u2d                             # noqa: E402
import sp16img, rtti, thiscensus                               # noqa: E402
from unicorn import UcError, UC_HOOK_MEM_WRITE                 # noqa: E402
from unicorn import arm_const as A                             # noqa: E402

SEQ_TI, CTOR, PB, PREP, SIZE = 0x85e96c, 0x19484c, 0x191218, 0x191130, 0x1890
VT = {"primary": 0x85e4dc}
LOG = []
FAILS = []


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


# ============================================================================================================== S1 RTTI
def s1(im, rt, R):
    P("== S1 RTTI / vtables of class Sequencer")
    t = rt.ti[SEQ_TI]
    check(t["name"] == "9Sequencer" and t["kind"] == "vmi", "typeinfo 0x85e96c = vmi '9Sequencer'")
    bases = [(rt.name(b), (o >> 8), o & 3) for b, o in t["bases"]]
    exp_bases = [("IAudioProcessor", 0x0), ("ISequenceParameter", 0x80), ("IStepSequenceEditor", 0x84),
                 ("IRealTimeSequenceEditor", 0x88), ("ISequencerTransport", 0x8c), ("IScenePatternSwitchListener", 0x9c),
                 ("ISceneEditListener", 0xa0), ("ITrackListener", 0xa4), ("ILfoProcessor21ListenerOnFullTriggerE", 0xa8)]
    check([o for _, o, _ in bases] == [o for _, o in exp_bases] and all(f == 2 for _, _, f in bases) and
          all(en in n for (n, _, _), (en, _) in zip(bases, exp_bases)),
          "9 public non-virtual bases at the expected offsets: %s" % [(n, hex(o)) for n, o, _ in bases])
    groups = [g for g in rt.groups if g[1] == SEQ_TI]
    base_at = {o: n for n, o, _ in bases}
    R["vtables"] = []
    for ott_a, _ti, ott, ap in groups:
        sl = rt.slots(ap)
        R["vtables"].append({"address_point": hex(ap), "offset_to_top": ott, "subobject": hex(-ott),
                             "interface": base_at.get(-ott), "n_slots": len(sl), "slots": [hex(x) for x in sl]})
        P("  vtable ap=0x%x  this-adjust %-5d  %-40s %3d slots" % (ap, ott, base_at.get(-ott), len(sl)))
    check(len(groups) == 9 and sorted(-g[2] for g in groups) == sorted(base_at), "one vtable group per base sub-object (9)")
    prim = rt.slots(0x85e4dc)
    check(prim[5] == PB, "IAudioProcessor (primary vt 0x85e4dc) slot 5 = 0x%x (processBlock)" % prim[5])
    rtse = [g for g in groups if g[2] == -0x88][0]
    s5 = rt.slots(rtse[3])[5]
    check(rtse[3] == 0x85e7dc and s5 == 0x1901b0 and ins_at(im, 0x1901b0) == "sub r0, r0, #0x88" and
          ins_at(im, 0x1901b4) == "b #0x1901b8",
          "IRealTimeSequenceEditor vt 0x85e7dc slot 5 = 0x%x = thunk (this-0x88) -> 0x1901b8 setRealTimeSequenceData" % s5)
    check(prim[116] == 0x1963fc and prim[121] == 0x19645c and prim[3] == PREP,
          "primary slot 3 = 0x191130 (prepareToPlay), slot 116 (vt+0x1d0) = 0x1963fc, slot 121 (vt+0x1e4) = 0x19645c")
    # thunk -> implementation map (for later sections)
    impl = {}
    for g in groups:
        for k, s in enumerate(rt.slots(g[3])):
            a, b = ins_at(im, s), ins_at(im, s + 4)
            m = re.match(r"sub r0, r0, #(0x[0-9a-f]+)$", a or "")
            tgt = int(b[3:], 16) if (m and b and b.startswith("b #")) else s
            impl[(g[2], k)] = (s, tgt, int(m.group(1), 16) if m else 0)
    return groups, impl


# ============================================================================================================== S2 ctor
def s2_static(im, rt, R):
    P("== S2 construction site, sizeof, ctor arguments")
    assert_ins(im, {
        0x1bd0dc: "ldr r3, [r3, #0xc4]", 0x1bd0e0: "blx r3", 0x1bd0e8: "mov r6, r0",          # r1 = sys->vt+0xc4() = sys+0x204
        0x1bd0e4: "ldr r4, [r7, #0x5e8]", 0x1bd100: "addne r4, r4, #0x80",                   # [sp+8] = MetroPlayer+0x80 or 0
        0x1bd0ec: "ldr r5, [r7, #0x5c8]", 0x1bd108: "str r5, [sp, #0x24]",                   # [sp+4] = sys+0x5c8 (Swing)
        0x1bd0f0: "movw r0, #0x1890", 0x1bd10c: "bl #0x102e8",                                # operator new(0x1890)
        0x1bd0f8: "ldr sl, [r7, #0x58c]", 0x1bd0fc: "ldr sb, [r7, #0x588]", 0x1bd104: "ldr fp, [r7, #0x578]",
        0x1bd114: "mov r1, r6", 0x1bd118: "mov r2, sl", 0x1bd11c: "mov r3, sb", 0x1bd124: "str fp, [sp]",
        0x1bd128: "str ip, [sp, #4]", 0x1bd12c: "ldr ip, [sp, #0x28]", 0x1bd130: "str r4, [sp, #8]",
        0x1bd134: "str ip, [sp, #0xc]", 0x1bd138: "bl #0x19484c", 0x1bd14c: "str r5, [r7, #0x598]",
        0x1b5738: "add r0, r0, #0x204",                                                       # HTAS slot 49 (vt+0xc4)
        # classes of the argument objects: their ctors store these vptrs
        0x1bd00c: "bl #0x1a8308", 0x1bd020: "str r5, [r7, #0x588]", 0x1a8310: "ldr fp, [pc, #0x258]",
        0x1a8360: "sub r3, fp, #0x118", 0x1a8368: "str r3, [r4]",                             # 0x86142c-0x118 = 0x861314
        0x1bcf20: "bl #0x1a6590", 0x1bcf34: "str r5, [r7, #0x578]", 0x1a6598: "ldr r6, [pc, #0x23c]",
        0x1a65d4: "sub r0, r6, #0x128", 0x1a65dc: "str r0, [r4]",                             # 0x860fe4-0x128 = 0x860ebc
        0x1bd0ac: "bl #0x1a8d70", 0x1bd0c0: "str r5, [r7, #0x5c8]", 0x1a8d7c: "ldr r2, [pc, #8]", 0x1a8d84: "str r2, [r0]",
        0x1bcde4: "bl #0x1685a4", 0x1bcdf8: "str r4, [r7, #0x5e8]", 0x1685c0: "ldr r5, [pc, #0xa0]",
        0x1685dc: "sub r2, r5, #0x20", 0x1685e8: "str r2, [r4, #0x80]",                       # 0x84c0dc-0x20 = 0x84c0bc
        0x1bd290: "str r0, [r3, #0x1b8]", 0x1bd280: "ldr r3, [r7, #0x598]", 0x1bd27c: "bl #0x1834fc",
    }, "construction site / argument classes")
    lit = lambda a: im.u32(a + 8 + int(re.search(r"#(0x[0-9a-f]+|\d+)\]", ins_at(im, a)).group(1), 0))
    cls = {}
    for nm, ldr, sub in (("PlayHeadManager", 0x1a8310, 0x118), ("ClockManager", 0x1a6598, 0x128), ("Swing", 0x1a8d7c, 0),
                         ("MetroPlayer.IMetroPlayer", 0x1685c0, 0x20)):
        vp = lit(ldr) - sub
        g = [x for x in rt.groups if x[3] == vp]
        cls[nm] = (hex(vp), rt.name(g[0][1]) if g else None, g[0][2] if g else None)
    P("  argument object vptrs: %s" % cls)
    check(cls["PlayHeadManager"][:2] == ("0x861314", "PlayHeadManager") and cls["ClockManager"][:2] == ("0x860ebc", "ClockManager")
          and cls["Swing"][:2] == ("0x861564", "Swing") and cls["MetroPlayer.IMetroPlayer"] == ("0x84c0bc", "MetroPlayer", -128),
          "sys+0x588 = PlayHeadManager, sys+0x578 = ClockManager, sys+0x5c8 = Swing, sys+0x5e8+0x80 = MetroPlayer's IMetroPlayer")
    calls = [s for s, t, k in im.direct_calls() if t == CTOR and k == "bl"]
    words = sum(1 for va, sz, off in im.segs for w in struct.unpack_from("<%dI" % (sz // 4), im.data, off) if w in (CTOR, 0x195294))
    c2 = [s for s, t, k in im.direct_calls() if t == 0x195294]
    check(calls == [0x1bd138] and not c2 and words == 0,
          "ctor 0x19484c has exactly one caller (0x1bd138 in HTAS slot 55 0x1bc8d4); the second ctor body 0x195294 has none")
    R["construction"] = {"site": "0x1bd138", "new_size": "0x1890", "stored_at": "sys+0x598", "arg_classes": cls,
                         "args": ["this", "r1 = sys+0x204 (HTAS config, via vt+0xc4)", "r2 = sys+0x58c", "r3 = sys+0x588 PlayHeadManager",
                                  "[sp] = sys+0x578 ClockManager", "[sp+4] = sys+0x5c8 Swing",
                                  "[sp+8] = sys+0x5e8+0x80 (MetroPlayer IMetroPlayer) or 0", "[sp+0xc] = caller [sp+0x28]"]}


THREAD = 0x7777


def make_emu():
    emu.STUBS["pthread_self"] = (lambda e: e.setr(0, THREAD), "fixed thread id 0x7777")
    for nm in ("pthread_mutexattr_init", "pthread_mutexattr_settype", "pthread_mutexattr_setprotocol", "pthread_mutex_init",
               "pthread_mutexattr_destroy", "pthread_mutex_lock", "pthread_mutex_unlock"):
        emu.STUBS[nm] = (lambda e: e.setr(0, 0), "returns 0 (JUCE CriticalSection; no threads emulated)")
    return emu.Emu()


def pyfn(e, name, f):
    """Executable trap slot running Python f(e) before `bx lr` (stand-in virtual method)."""
    emu.STUBS[name] = (f, "harness stand-in")
    a = e._trap(name); e.served[name] = "harness stand-in"
    return a


def fake_obj(e, name, slots, size=0x400):
    """Object whose vptr points at a table of Python stand-in methods {slot_index: f}; other slots trap."""
    o = e.malloc(size); e.wr(o, b"\0" * size)
    vt = e.malloc(4 * 160)
    for k in range(160):
        f = slots.get(k)
        e.w32(vt + 4 * k, pyfn(e, "%s.vt+0x%x" % (name, 4 * k), f) if f else e._trap("UNMODELLED %s.vt+0x%x" % (name, 4 * k)))
    e.w32(o, vt)
    return o


class Rig:
    """The real Sequencer object (constructed by the real ctor) with stand-in collaborators."""
    def __init__(self, im, pat_len_byte=16, cfg_len=16, ntracks=16):
        self.e = e = make_emu()
        self.calls = []
        self.tempo = 120.0; self.phm_l = 0.0; self.phm_344 = 0; self.phm_348 = 0; self.phm_pos = (0.0, 0.0)
        rec = lambda tag: (lambda e_: self.calls.append((tag, e_.r(1), e_.r(2), e_.r(3))))

        def phm_get_pos(e_):           # slot 6: (this, idx, double *start, double *end)
            self.calls.append(("PHM.s6", e_.r(1)))
            e_.wr(e_.r(2), struct.pack("<d", self.phm_pos[0])); e_.wr(e_.r(3), struct.pack("<d", self.phm_pos[1]))

        def ret_d(v):
            u = d2u(v); e.setr(0, u & 0xffffffff); e.setr(1, u >> 32)
        self.ret_d = ret_d
        self.phm = fake_obj(e, "PHM", {2: rec("PHM.s2"), 3: rec("PHM.s3"), 4: rec("PHM.s4"), 6: phm_get_pos,
                                       7: lambda e_: (self.calls.append(("PHM.s7", e_.r(1))), ret_d(self.phm_l)),
                                       10: lambda e_: (self.calls.append(("PHM.s10",)), e_.setr(0, self.phm_344)),
                                       11: lambda e_: (self.calls.append(("PHM.s11",)), e_.setr(0, self.phm_348))})
        self.clock = fake_obj(e, "CLK", {11: lambda e_: (self.calls.append(("CLK.s11",)), ret_d(self.tempo))})
        self.swing = fake_obj(e, "SWING", {})
        self.metro = fake_obj(e, "METRO", {})
        self.arg2 = fake_obj(e, "SYS58C", {})
        self.arg8 = e.malloc(0x100); e.wr(self.arg8, b"\0" * 0x100)       # [sp+0xc]: +0x68 pattern index, +0x5c/+0x5e u16 ratio
        self.cfg = e.malloc(0x60); e.wr(self.cfg, b"\0" * 0x60)
        for k, v in enumerate([4, 0xc, 16, ntracks, 16, 1, 999, 4, cfg_len, 64, 2]):   # HTAS config as built @0x5713fc (likely)
            e.w32(self.cfg + 4 * k, v)
        # pattern data chain read by prepareToPlay / processBlock: [[+0x1b8]][arg8+0x68] -> SwitchableObject<PatternData,17>
        self.pd = e.malloc(0x100); e.wr(self.pd, b"\0" * 0x100); e.wr(self.pd + 0x28, bytes([pat_len_byte]))
        so = e.malloc(0x100); e.wr(so, b"\0" * 0x100)
        idx = e.malloc(4); e.w32(idx, 0); e.w32(so + 8, idx); e.w32(so + 0x50, 0); e.w32(so + 0xc, self.pd)
        vec = e.malloc(0x10); e.w32(vec, so)
        self.sodata = e.malloc(0x10); e.w32(self.sodata, vec)
        self.this = e.malloc(SIZE + 0x100)
        e.wr(self.this, b"\xa5" * (SIZE + 0x100))
        self.maxw = 0
        e.uc.hook_add(UC_HOOK_MEM_WRITE, self._hw, begin=self.this, end=self.this + SIZE + 0xff)
        self.allocs_before = len(e.allocs)

    def _tag(self, o):
        k = self.rcv.get(o, 0)
        return ("ITrack[%d]" % (k - 0x10000)) if k >= 0x10000 else ("T+0x%x" % k)

    def _hw(self, uc, access, addr, size, value, _):
        self.maxw = max(self.maxw, addr + size - self.this)

    def construct(self, fill_receivers=False):
        e = self.e
        e.call(CTOR, self.this, self.cfg, self.arg2, self.phm,
               stack_args=(self.clock, self.swing, self.metro + 0x80, self.arg8))
        e.w32(self.this + 0x1b8, self.sodata)           # as HTAS slot 55 does @0x1bd290 (value = 0x1834fc result)
        if fill_receivers:                               # receiver table words 1..160: recording stand-ins (every slot records and returns its own this)
            T = self.w(0x1d0)
            first = fake_obj(e, "RCV", {s: (lambda s_: (lambda e_: (self.calls.append(
                (self._tag(e_.r(0)) + ".vt+0x%x" % (4 * s_), e_.r(1), e_.r(2))), None)))(s)
                for s in range(40)}, size=0x40)
            vt = e.u32(first)
            self.rcv = {}
            for k in range(1, 0x284 // 4):
                o = first if k == 1 else e.malloc(0x40)
                if k > 1: e.wr(o, b"\0" * 0x40); e.w32(o, vt)
                self.rcv[o] = 4 * k
                e.w32(T + 4 * k, o)
            for t in range(16):                          # Sequencer +0x1d4 + 4t: ITrack* per track (setTrack 0x193570)
                o = e.malloc(0x40); e.wr(o, b"\0" * 0x40); e.w32(o, vt)
                self.rcv[o] = 0x10000 + t                # tag 'T+0x1000t' = ITrack of track t
                e.w32(self.this + 0x1d4 + 4 * t, o)

    def call_until(self, addr, until, *args, stack_args=()):
        e, uc = self.e, self.e.uc
        sp = emu.STACK_BASE + emu.STACK_SIZE - 0x100
        if stack_args:
            sp -= 4 * len(stack_args); sp &= ~7
            for k, v in enumerate(stack_args): e.w32(sp + 4 * k, v)
        for i, v in enumerate(args): e.setr(i, v)
        uc.reg_write(A.UC_ARM_REG_SP, sp); uc.reg_write(A.UC_ARM_REG_LR, SENTINEL)
        e.error = None
        try:
            uc.emu_start(addr, until, count=e.insn_limit)
        except UcError as ex:
            if e.error is None: e.error = "UcError %s pc=0x%x" % (ex, uc.reg_read(A.UC_ARM_REG_PC))
        pc = uc.reg_read(A.UC_ARM_REG_PC)
        if e.error is None and pc != until: e.error = "stopped at 0x%x, expected 0x%x" % (pc, until)
        if e.error: raise emu.EmuAbort("call 0x%x: %s" % (addr, e.error))

    def d(self, off): return u2d(struct.unpack("<Q", self.e.rd(self.this + off, 8))[0])
    def w(self, off): return self.e.u32(self.this + off)
    def b(self, off): return self.e.rd(self.this + off, 1)[0]


def s2_emulate(im, rt, groups, R):
    P("== S2/E1 emulation of the real ctor 0x19484c")
    rig = Rig(im)
    rig.construct()
    e, T = rig.e, rig.this
    check(rig.maxw <= SIZE, "ctor writes stay inside 0x%x bytes (highest byte written: +0x%x)" % (SIZE, rig.maxw - 1))
    names = {rig.phm: "PlayHeadManager*", rig.clock: "ClockManager*", rig.swing: "Swing*", rig.metro + 0x80: "IMetroPlayer*",
             rig.arg2: "sys+0x58c obj*", rig.arg8: "arg8 obj*", rig.cfg: "cfg",
             rig.sodata: "harness-set after ctor (role of HTAS 0x1bd290): PatternData switchable vector"}
    allocs = {a: (n, k) for a, n, k in e.allocs[rig.allocs_before:]}
    vps = {g[3]: "vptr %s (this-adjust %d)" % (rt.ti[g[1]]["name"], g[2]) for g in rt.groups}
    obj = e.rd(T, SIZE)
    # vptrs at base sub-objects
    vp_ok = all(struct.unpack_from("<I", obj, -g[2])[0] == g[3] for g in groups)
    check(vp_ok, "the 9 vptrs at +0x0/+0x80/+0x84/+0x88/+0x8c/+0x9c/+0xa0/+0xa4/+0xa8 equal the S1 address points")
    rows = []
    for off in range(0, SIZE, 4):
        w = struct.unpack_from("<I", obj, off)[0]
        if obj[off:off + 4] == b"\xa5" * 4: kind = "untouched"
        elif w in vps: kind = vps[w]
        elif w in names: kind = names[w]
        elif w in allocs: kind = "heap new(0x%x) %s" % (allocs[w][0], allocs[w][1])
        elif w == 0: kind = "0"
        elif b"\xa5" in obj[off:off + 4]: kind = "partial bytes %s" % obj[off:off + 4].hex()
        else: kind = "0x%08x" % w
        rows.append((off, kind))
    # merge runs
    runs = []
    for off, k in rows:
        if runs and runs[-1][2] == k and k in ("0", "untouched"): runs[-1][1] = off
        else: runs.append([off, off, k])
    dump = ["+0x%04x%s  %s" % (a, ("..+0x%04x" % (b + 3)) if b != a else "", k) for a, b, k in runs]
    R["ctor_dump_runs"] = len(dump)
    # doubles of interest
    dbl = {o: rig.d(o) for o in (0x230, 0x248, 0x258, 0x260, 0x268, 0x270, 0x278)}
    P("  doubles after ctor: %s" % {hex(k): v for k, v in dbl.items()})
    check(dbl[0x248] == 44100.0 and dbl[0x278] == 120.0 and dbl[0x270] == 0.25 and dbl[0x230] == 16 * 0.25 and
          dbl[0x258] == 0.0 and dbl[0x268] == 0.0 and dbl[0x260] == 0.0,
          "ctor: +0x248 = 44100.0, +0x278 = 120.0, +0x270 = 0.25, +0x230 = cfg+0x20 * 0.25 = 4.0, +0x258/+0x260/+0x268 = 0")
    ints = {o: rig.w(o) for o in (0xac, 0xb0, 0xb4, 0x1b8, 0x1bc, 0x1c0, 0x1c4, 0x1c8, 0x1cc, 0x1d0, 0x214, 0x22c, 0x23c, 0x250,
                                  0x280, 0x284, 0x288, 0x28c, 0x1888, 0x188c)}
    check(ints[0xac] == 16 and ints[0xb0] == 16 and ints[0x22c] == 16 and ints[0xb4] == rig.arg8 and ints[0x1bc] == rig.arg2 and
          ints[0x1c0] == rig.phm and ints[0x1c4] == rig.clock and ints[0x1c8] == rig.swing and ints[0x214] == rig.metro + 0x80,
          "ctor: +0xac = cfg+0x20, +0xb0 = cfg+0xc (tracks), +0x22c = cfg+0x20, +0xb4/+0x1bc/+0x1c0/+0x1c4/+0x1c8/+0x214 = args")
    check(allocs.get(ints[0x1cc], (0,))[0] == 0x4c and allocs.get(ints[0x1d0], (0,))[0] == 0x284 and e.u32(ints[0x1d0]) == 0,
          "ctor: +0x1cc = new(0x4c) (ctor 0x1c3bd4), +0x1d0 = new(0x284) receiver table (ctor 0x1995b4, T[0] = 0)")
    check(ints[0x23c] == 0 and ints[0x250] == 0 and ints[0x280] == 0 and ints[0x188c] == 0x5e715e28,
          "ctor: play state +0x23c = 0, block size +0x250 = 0, +0x280 = 0, +0x188c = 0x5e715e28 (constant)")
    # per-track embedded arrays
    st_ok = all(struct.unpack_from("<iii", obj, 0x410 + 0x98 * t) == (-127, -126, 15) for t in range(17))
    lr_ok = all(struct.unpack_from("<iii", obj, 0xd90 + 0xa0 * t) == (-127, -126, 15) and
                struct.unpack_from("<i", obj, 0xd90 + 0xa0 * t + 0x98)[0] == -1 and obj[0xd90 + 0xa0 * t + 0x9c] == 1
                for t in range(16))
    rr_ok = all(struct.unpack_from("<6i", obj, 0x290 + 0x18 * t) == (0, 0, 0, 0, 0, -1) for t in range(16))
    sent_ok = all(struct.unpack_from("<i", obj, 0x1790 + 4 * t)[0] == -32768 for t in range(16))
    check(st_ok, "17 StepData(15) records (152 bytes) at +0x410 + 0x98*k (k = 0..16), header (-127, -126, 15)")
    check(lr_ok, "16 per-track records of 0xa0 at +0xd90 + 0xa0*t: StepData(15) + int -1 at +0x98 + byte 1 at +0x9c")
    check(rr_ok, "16 per-track records of 0x18 at +0x290 + 0x18*t = {0,0,0,0,0,-1}")
    check(sent_ok, "16 per-track ints at +0x1790 + 4t = -32768")
    untouched = sum(1 for o, k in rows if k == "untouched")
    P("  words not written by the ctor: %d of %d" % (untouched, SIZE // 4))
    R["ctor"] = {"doubles": {hex(k): v for k, v in dbl.items()}, "ints": {hex(k): hex(v) for k, v in ints.items()},
                 "untouched_words": untouched, "imports": e.import_report(), "bss_read_before_write": {hex(a): hex(p) for a, p in e.bss_rbw.items()}}
    return rig, dump


# ============================================================================================================== S3 fields
def closure(im, rt, groups):
    seeds = set()
    for g in groups:
        for s in rt.slots(g[3]):
            a, b = ins_at(im, s), ins_at(im, s + 4)
            if (a or "").startswith("sub r0, r0, #") and (b or "").startswith("b #"): s = int(b[3:], 16)
            if 0x18e000 <= s < 0x1a0000: seeds.add(s)
    seeds |= {CTOR, PB}
    done, work = {}, sorted(seeds)
    import bisect
    while work:
        f = work.pop()
        if f in done: continue
        st, en = im.func_of(f)
        if st != f: en = im.starts()[bisect.bisect_right(im.starts(), f)]
        acc, calls = thiscensus.walk(im, f, en)
        done[f] = acc
        for site, t, k in calls:
            if k == 0 and 0x18e000 <= t < 0x1a0000 and t not in done and t not in (0x1995b4, 0x199ae0, 0x350600, 0x350e28):
                work.append(t)
    return done


def s3(im, rt, groups, impl, rig0, R):
    P("== S3 field census (heuristic, method closure) + instruction assertions at cited sites")
    done = closure(im, rt, groups)
    by_off = {}
    for f, acc in done.items():
        for site, rw, off, sz, txt in acc:
            by_off.setdefault(off, []).append((site, rw, sz, txt, f))
    P("  closure: %d functions, %d distinct this-offsets accessed" % (len(done), len(by_off)))
    census = {hex(o): {"r": sorted(hex(s) for s, rw, *_ in v if rw == "r"), "w": sorted(hex(s) for s, rw, *_ in v if rw == "w")}
              for o, v in sorted(by_off.items())}
    R["census_offsets"] = len(by_off)
    # cited writer/reader sites (each asserted by instruction text)
    assert_ins(im, {
        # n, fs, minutes-per-block (prepareToPlay slot 3)
        0x191150: "str r6, [r0, #0x248]", 0x191170: "str r5, [r4, #0x250]", 0x19116c: "ldr r1, [r4, #0x1d0]",
        0x191178: "str r5, [r1]", 0x1911c8: "vdiv.f64 d16, d17, d16", 0x1911d0: "vstr d16, [r4, #0x260]",
        0x1911b8: "str r3, [r4, #0x22c]", 0x1911dc: "vstr d16, [r4, #0x230]",
        # processBlock: tempo, L, position, PHM counter, state
        0x191340: "ldr r0, [r4, #0x1c4]", 0x191348: "ldr r3, [r3, #0x2c]", 0x19135c: "str r0, [r4, #0x278]",
        0x191360: "str r1, [r4, #0x27c]", 0x191358: "ldr r3, [r3, #0x28]", 0x191378: "str r0, [r4, #0x280]",
        0x191388: "ldr r3, [r3, #0x1d0]", 0x191398: "cmp r0, #1", 0x1913a0: "beq #0x1917f0",
        0x1913a4: "vldr d17, [r4, #0x260]", 0x1913b0: "vldr d16, [r4, #0x278]", 0x1913b4: "vmul.f64 d16, d17, d16",
        0x1913b8: "vldr d17, [r4, #0x268]", 0x1913c0: "vstr d16, [r4, #0x258]", 0x1913c8: "bl #0x100f0",
        0x1913d4: "str r0, [r4, #0x268]", 0x191330: "blx ip", 0x19132c: "ldr ip, [ip, #0x18]",
        0x191804: "ldr r3, [r3, #0x1c]", 0x19183c: "str r0, [r4, #0x258]", 0x191414: "movne r8, sb",
        0x1913f8: "add sb, r4, #0x268",
        0x191e44: "ldr r7, [r4, #0x250]", 0x191e54: "vldr d16, [r4, #0x258]", 0x1918cc: "ldr r3, [r4, #0x280]",
        0x1912a4: "ldr r3, [r4, #0x1b8]", 0x1912a8: "ldr r2, [r4, #0xb4]", 0x1912b0: "ldr r2, [r2, #0x68]",
        # play state writers / readers
        0x1963fc: "ldr r0, [r0, #0x23c]", 0x19640c: "ldr r0, [r0, #0x23c]", 0x1981d4: "str sl, [r5, #0x23c]",
        0x1981cc: "mov sl, #1", 0x1981c0: "cmp r7, #0", 0x198580: "str r5, [r4, #0x23c]", 0x198564: "mov r5, #0",
        0x1981a4: "str r2, [r0, #0x268]", 0x1985b0: "str sl, [r4, #0x268]", 0x1985ac: "str r5, [r4, #0x280]",
        # receiver table (ctor writer, processStep reader)
        0x1951b4: "mov r0, #0x284", 0x1951c4: "str r5, [r4, #0x1d0]", 0x194184: "ldr r0, [r5, #0x1d0]",
        # per-track ITrack* +0x1d4+4t: setTrack 0x193570 (writer, called from constructTrack 0x1bbaf0), stop slot 5 (reader)
        0x193574: "add r3, r0, r1, lsl #2", 0x193580: "str r2, [r3, #0x1d4]", 0x1bbae0: "ldr r0, [r4, #0x598]",
        0x1bbae4: "add r6, sl, #0x80", 0x1bbaf0: "bl #0x193570", 0x1985d0: "add r6, r4, #0x1d0", 0x198610: "ldr r0, [r6, #4]!",
        # per-track retrigger record +0x290+0x18t reset by stop
        0x1985f4: "str sl, [r3, #0x290]", 0x198604: "str r7, [r3, #0x2a0]", 0x198608: "str r8, [r3, #0x2a4]",
        # per-track embedded step state: processStep writes (StepData copy 0x350e28), processBlock reads
        0x194160: "add r6, r6, #0x290", 0x19140c: "add r5, r4, #0x298", 0x19429c: "add r0, r0, #0x410", 0x1942a0: "bl #0x350e28",
        0x1914f8: "add r1, r1, #0x410", 0x1943e8: "add r0, r0, #0xd90", 0x1943ec: "bl #0x350e28", 0x1943fc: "str sl, [r3, #0xe28]",
        0x191b78: "add r4, r4, #0xd90", 0x191b80: "bl #0x351128", 0x1965f8: "add r1, r1, r1, lsl #2", 0x1965fc: "add r0, r0, r1, lsl #5", 0x196600: "add r0, r0, #0xd90",
        # ctor constants
        0x194ab4: "str r0, [r4, #0x278]", 0x194b00: "str r3, [r4, #0x23c]",
        # ClockManager slot 11 = tempo double at +0xd0; PlayHeadManager slots 6/7/10/11
        0x1a6b28: "ldrd r0, r1, [r0, #0xd0]", 0x1a8630: "add r1, r0, r1, lsl #3", 0x1a8638: "ldrd r4, r5, [r1, #0xa8]",
        0x1a8640: "add r1, r1, #0x138", 0x1a8674: "add r1, r1, #0x1c8", 0x1a8680: "ldr r0, [r0, #0x344]",
        0x1a8688: "ldr r0, [r0, #0x348]", 0x1a8770: "vldr d17, [r3, #0x258]",
    }, "field writer/reader sites")
    check(rt.slots(0x860ebc)[11] == 0x1a6b28 and rt.slots(0x861314)[6] == 0x1a8630 and rt.slots(0x861314)[7] == 0x1a8670 and
          rt.slots(0x861314)[10] == 0x1a8680 and rt.slots(0x861314)[11] == 0x1a8688 and rt.slots(0x861314)[2] == 0x1a8768,
          "ClockManager vt 0x860ebc slot 11 = 0x1a6b28; PlayHeadManager vt 0x861314 slots 2/6/7/10/11 = 0x1a8768/0x1a8630/0x1a8670/0x1a8680/0x1a8688")
    # census-based writer list for the named fields
    named = {0x23c: "play state", 0x268: "free-run position", 0x278: "tempo copy", 0x250: "n", 0x258: "L", 0x1d0: "receiver table",
             0x1b8: "pattern data ptr", 0x280: "PHM counter copy", 0x248: "fs", 0x260: "n/(60 fs)", 0x230: "pattern length QN",
             0x22c: "pattern length steps", 0x270: "step length QN"}
    for o, nm in named.items():
        v = by_off.get(o, [])
        P("  +0x%03x %-22s writers %s | readers %s" % (o, nm, sorted(hex(s) for s, rw, *_ in v if rw == "w")[:6],
                                                      sorted(hex(s) for s, rw, *_ in v if rw == "r")[:6]))
    w268 = sorted(s for s, rw, *_ in by_off.get(0x268, []) if rw == "w")
    check(set(w268) == {0x1913d4, 0x194a94, 0x1981a4, 0x1985b0},
          "census: +0x268 written only by ctor, processBlock 0x1913d4 (state != 1 path), transport slot 3 / slot 5 (zero)")
    w23c = sorted(s for s, rw, *_ in by_off.get(0x23c, []) if rw == "w")
    check(set(w23c) == {0x194b00, 0x1981d4, 0x198580}, "census: +0x23c written only by ctor, transport slot 3 (start), slot 5 (stop)")
    w1b8 = sorted(s for s, rw, *_ in by_off.get(0x1b8, []) if rw == "w")
    check(w1b8 == [0x194a04], "census: +0x1b8 written inside the closure only by the ctor (0); the live writer is HTAS 0x1bd290")
    return census


def e2_prepare(im, R):
    P("== S3/E2 prepareToPlay (primary slot 3 0x191130), real code")
    rig = Rig(im, pat_len_byte=48); rig.construct()
    fs, n = 44100.0, 64
    u = d2u(fs)
    rig.e.call(PREP, rig.this, 0, u & 0xffffffff, u >> 32, stack_args=(n,))
    T = rig.w(0x1d0)
    ok = (rig.d(0x248) == fs and rig.w(0x250) == n and rig.e.u32(T) == n and rig.d(0x260) == n / (fs * 60.0)
          and rig.w(0x22c) == 48 and rig.d(0x230) == 48 * 0.25)
    check(ok, "prepareToPlay(44100.0, 64): +0x248 = 44100.0, +0x250 = 64 = T[0], +0x260 = 64/(44100*60) = %r, +0x22c = PatternData+0x28 = 48,"
              " +0x230 = 48*0.25" % rig.d(0x260))
    R["E2"] = {"fs": rig.d(0x248), "n": rig.w(0x250), "T0": rig.e.u32(T), "m_per_block": rig.d(0x260), "len_steps": rig.w(0x22c),
               "len_qn": rig.d(0x230)}
    return rig


def e3_block(im, R):
    P("== S3/E3 processBlock 0x191218 prologue (state 0), run to 0x1913dc, 4 tempos x 300 blocks")
    res = {}; bad = 0; tot = 0
    for tempo in (120.0, 97.3, 174.99, 60.0):
        rig = Rig(im, pat_len_byte=16); rig.construct()
        u = d2u(44100.0)
        rig.e.call(PREP, rig.this, 0, u & 0xffffffff, u >> 32, stack_args=(64,))
        rig.tempo = tempo
        pos = rig.d(0x268); L0 = rig.d(0x260) * tempo
        for blk in range(300):
            rig.phm_344 = 1000 + blk
            rig.calls.clear()
            rig.call_until(PB, 0x1913dc, rig.this, 0, 0)
            exp_L = rig.d(0x260) * tempo
            exp_pos = math.fmod(pos + exp_L, rig.d(0x230))
            tot += 1
            ok = (rig.d(0x278) == tempo and rig.d(0x258) == exp_L and rig.d(0x268) == exp_pos and rig.w(0x280) == 1000 + blk
                  and ("CLK.s11",) in rig.calls and ("PHM.s10",) in rig.calls)
            if not ok: bad += 1
            pos = exp_pos
        res[tempo] = {"L": L0, "L_formula": 64 * tempo / (60 * 44100.0), "pos_after_300": pos,
                      "wraps": int((300 * L0) // rig.d(0x230))}
    check(bad == 0, "%d blocks: +0x278 = ClockManager vt+0x2c() exactly, +0x258 = (+0x260)*(+0x278), +0x268 = fmod(+0x268 + L, +0x230), "
                    "+0x280 = PHM vt+0x28() (%d mismatches)" % (tot, bad))
    P("  L per tempo (quarter notes per 64-sample block): %s" % {k: v["L"] for k, v in res.items()})
    check(all(abs(v["L"] - v["L_formula"]) <= 1e-15 for v in res.values()), "L = n*BPM/(60*fs) quarter notes (to 1e-15)")
    R["E3"] = {str(k): v for k, v in res.items()}
    R["E3"]["blocks"] = tot; R["E3"]["mismatches"] = bad

    P("== S3/E3b processBlock with state 1 (+0x23c = 1), run to 0x191844")
    rig = Rig(im); rig.construct()
    u = d2u(44100.0)
    rig.e.call(PREP, rig.this, 0, u & 0xffffffff, u >> 32, stack_args=(64,))
    rig.e.w32(rig.this + 0x23c, 1)
    rig.e.wr(rig.this + 0x268, struct.pack("<d", 1.234))
    rig.phm_l = 0.0123456789; rig.tempo = 133.0; rig.phm_pos = (2.5, 2.5 + 0.0123456789)
    rig.call_until(PB, 0x191844, rig.this, 0, 0)
    ok = rig.d(0x258) == 0.0123456789 and rig.d(0x268) == 1.234 and ("PHM.s7", 0) in rig.calls and ("PHM.s6", 0) in rig.calls
    check(ok, "state 1: +0x258 = PlayHeadManager vt+0x1c(0) (= %r), +0x268 untouched (%r); block start/end read via PHM vt+0x18(0)"
          % (rig.d(0x258), rig.d(0x268)))
    R["E3b"] = {"L": rig.d(0x258), "pos268": rig.d(0x268), "phm_calls": [c[0] for c in rig.calls]}


def e4_getters(im, impl, R):
    P("== S3/E4 ISequencerTransport getters via the secondary vtable (this + 0x8c)")
    rig = Rig(im); rig.construct()
    e, T = rig.e, rig.this
    sub = T + 0x8c
    out = {}
    for state in (0, 1, 2):
        e.w32(T + 0x23c, state)
        out[state] = (e.vcall(sub, 7)[0], e.vcall(sub, 10)[0])
    check(out == {0: (0, 0), 1: (1, 1), 2: (2, 0)}, "slot 7 returns +0x23c; slot 10 returns (+0x23c == 1): %s" % out)
    e.wr(T + 0x240, b"\x01"); e.wr(T + 0x218, b"\x01"); e.wr(T + 0x219, b"\x00"); e.wr(T + 0x22b, b"\x01")
    e.w32(T + 0x280, 0xffffffff)
    a = (e.vcall(sub, 12)[0], e.vcall(sub, 24)[0], e.vcall(sub, 25)[0], e.vcall(sub, 31)[0], e.vcall(sub, 17)[0],
         e.vcall(sub, 27)[0], e.vcall(sub, 36)[0])
    e.w32(T + 0x280, 37)
    b = (e.vcall(sub, 17)[0], e.vcall(sub, 20)[0])
    check(a == (1, 1, 0, 1, 0, 16, 16) and b == (37, 37 % 16 + 1),
          "slots 12/24/25/31 = bytes +0x240/+0x218/+0x219/+0x22b; 17 = max(+0x280, 0); 27 = +0xac; 36 = +0x22c; 20 = (+0x280 %% +0xac) + 1: %s %s" % (a, b))
    R["E4"] = {"state": out, "bytes_and_ints": a, "pos_getters": b}


def e5_startstop(im, R):
    P("== S3/E5 ISequencerTransport slot 3 (start, arg 0) and slot 5 (stop), real code")
    rig = Rig(im); rig.construct(fill_receivers=True)
    e, T = rig.e, rig.this
    sub = T + 0x8c
    e.wr(T + 0x268, struct.pack("<d", 3.0))
    for t in range(16):                                   # dirty the per-track retrigger records so the reset is visible
        e.wr(T + 0x290 + 0x18 * t, struct.pack("<ddii", 1.5, 2.5, 7, 3))
    note = {}
    try:
        e.vcall(sub, 3, 0)
        note["start"] = (e.u32(T + 0x23c), rig.d(0x268), [c for c in rig.calls if c[0].startswith("PHM")])
    except emu.EmuAbort as x:
        note["start"] = ("abort", str(x)[:160], e.u32(T + 0x23c))
    P("  start: %s" % (note["start"],))
    rig.calls.clear()
    try:
        e.vcall(sub, 5)
        note["stop"] = (e.u32(T + 0x23c), rig.d(0x268), e.u32(T + 0x280), [c for c in rig.calls if c[0].startswith("PHM")])
    except emu.EmuAbort as x:
        note["stop"] = ("abort", str(x)[:160], e.u32(T + 0x23c), rig.d(0x268))
    P("  stop: %s" % (note["stop"],))
    st, sp = note["start"], note["stop"]
    check(st[0] == 1 and st[1] == 0.0 and ("PHM.s3", 0, 1, st[2][0][3]) == st[2][0],
          "start (state 0, arg 0): +0x23c 0 -> 1, +0x268 := 0, PlayHeadManager slot 3 (idx 0, 1)")
    recs = [struct.unpack("<ddii", e.rd(T + 0x290 + 0x18 * t, 0x18)) for t in range(16)]
    ok_stop = sp[0] == 0 and sp[1] == 0.0 and sp[2] == 0 and all(r == (0.0, 0.0, 0, -1) for r in recs)
    check(ok_stop, "stop ran to return: +0x23c -> 0, +0x268 -> 0, +0x280 -> 0, every +0x290+0x18t record -> {0.0, 0.0, 0, -1} %s"
          % ("" if sp[0] != "abort" else "(aborted: " + sp[1] + ")"))
    tcalls = sorted(set(c[0] for c in rig.calls if c[0].startswith(("T+", "ITrack["))))
    P("  stop called receiver-table stand-ins: %s" % tcalls[:12])
    note["stop_receiver_calls"] = tcalls
    R["E5"] = {k: [str(x) for x in v] for k, v in note.items()}


# ============================================================================================================== S4 alternative
def s4(im, R):
    P("== S4 alternative: is the transport state held by a separate object?")
    lines = [
        "play state +0x23c: in the Sequencer (written only by its own transport slots 3/5 + ctor; slot 7/10/116 read it) -> NOT elsewhere",
        "tempo: authoritative value in ClockManager (+0xd0, its slot 11); Sequencer +0x278 is a per-block copy (E3) -> copy, as hypothesised",
        "position while playing (state 1): block start/end and L come from PlayHeadManager (sys+0x588) slots 6/7 every block (E3b); "
        "the Sequencer's own +0x268 is not written in that path -> position is held ELSEWHERE (alternative holds for position)",
        "UI musical position: ISequencerTransport slots 14/15/18/19 and primary slot 121 forward to PlayHeadManager vt+0x20/+0x24",
    ]
    for l in lines: P("  " + l)
    assert_ins(im, {0x19645c: "ldr r0, [r0, #0x1c0]", 0x19646c: "ldr r3, [r3, #0x20]", 0x196480: "ldr r0, [r0, #0x1c0]",
                    0x196490: "ldr r3, [r3, #0x24]", 0x1964c0: "ldr r3, [r3, #0x1e4]", 0x196428: "ldr r0, [r0, #0x1c0]"},
               "UI position getters forward to PlayHeadManager")
    R["S4"] = lines


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=os.path.join(HERE, "out", "H001"))
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    im = sp16img.Image(); rt = rtti.Rtti(im)
    R = {"target_sha256": sp16img.SHA}
    groups, impl = s1(im, rt, R)
    s2_static(im, rt, R)
    rig0, dump = s2_emulate(im, rt, groups, R)
    census = s3(im, rt, groups, impl, rig0, R)
    e2_prepare(im, R)
    e3_block(im, R)
    e4_getters(im, impl, R)
    e5_startstop(im, R)
    s4(im, R)
    R["fails"] = FAILS
    open(os.path.join(a.out, "ctor_dump.txt"), "w").write("\n".join(dump) + "\n")
    json.dump(census, open(os.path.join(a.out, "census.json"), "w"), indent=0)
    rep = json.dumps(R, indent=1, sort_keys=True, default=str)
    open(os.path.join(a.out, "report.json"), "w").write(rep)
    open(os.path.join(a.out, "log.txt"), "w").write("\n".join(LOG) + "\n")
    P("report sha256 %s" % hashlib.sha256(rep.encode()).hexdigest())
    P("RESULT: %d failed checks" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
