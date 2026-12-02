#!/usr/bin/env python3
"""H012 — parameter locks at trigger time: where each receiver family stores a lock, when it acts, and when it reverts (1.60).

S1  (SC1) static: instruction assertions for every store / consume / revert site (dispatcher FX lock calls vt+0x18, IFPM s6/s2/s10,
    LFO s4/s5/s2 + process 0x1358b8, TrackUnit s2/s4/processBlock/setVolume, PPM apply flag clears, MIDI formatter), plus
    censuses: writers of the TrackUnit useAlt byte, readers of IFPM +0x88, stores of PPM stop/pause slots 12/13, stop slot 0x198558.
E1  (SC2) persistent sequences (3..9 dispatches each) through the REAL dispatcher 0x199ae0 into REAL receivers that keep their
    state: PPM s3/s4/s5 + PPM apply 0x15f5cc (PlayerUnit setters recorded), LfoProcessor s2/s4/s5 + REAL process 0x1358b8
    (oscillator calls recorded), REAL TrackUnit::processBlock 0x1ca58c with REAL Pan / VolumeFader / VolumeKnob (Effects rig
    harness/lib/trackrig.py) and TrackUnit s2/s4, two REAL InsertFxParameterManagers (ctor 0x12864c, s2, s6, s10 called by
    the real processBlock) with recording processor stand-ins, MidiTrackOutputFormatter s2/s4. Every receiver byte after each
    dispatch and every consumer call after each block vs harness/models/lock_persist.py.
E2  (SC3) in-block timing: (a) REAL TrackUnit processBlock output, volume (13) / pan (14) lock apply at offset o and revert by the
    next unlocked dispatch, 16 offsets each; (b) REAL PPM + PlayerUnit render (cycle-011 rig) with attack (5) / volume-index (4)
    locks on FULL steps, apply and revert, 16 offsets, vs models/voice_trigger.py (bit-exact output); (c) FX: order of the s10
    value calls vs the processor's processBlock inside the real TrackUnit block.
E3  (SC4) REAL Sequencer processBlock (cycle-003 StepRig) dispatching a programmed pattern with locks on some steps into the E1
    receivers of track 0, 2 tempos, vs seq_steps + lock_persist; then transport stop -> start and a pattern switch after a
    locked step.
E4  (round 2) same-block lock-then-unlocked / unlocked-then-lock / two-lock / deferred-LFO cases for every family (sample and
    MIDI tracks) on the E1 receivers: real vs models/lock_persist, plus the restated prose rules checked on the real
    observations alone, plus two alternative prose rules (round-1 LFO/FX rule; TU lock survives) that must fail.
E5  (round 2) the REAL Sequencer stop 0x198558 (StepRig) with the REAL PPM + PlayerUnit (cycle-011 PlayerRig) behind ITrack
    vt+0xc (= PPM + 0xc, IPlayer); PPM bytes across stop, onProjectDataReplaced / onLoadComplete hit counts, setStart argument
    of the first FULL after start; static assertions of the stop -> IPlayer -> PlayerUnit chain.
E6  (round 2) scene switch: REAL LfoProcessor scene slot 0x131590 + REAL process (data reload 0x135370 recorded, not run) after
    an active / pending lock; static store census of the PPM / TrackUnit / InsertFx scene handlers and the FX reload path.
ALT alternative rules run against the E1/E2 observations (must disagree).
Outputs only to --out (default harness/out/H012/). Run: .venv/bin/python harness/H012_lock_persist.py --out DIR [--n1 N] [--seed S]
"""
import argparse, collections, hashlib, json, os, random, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import darwin_ctr_fix                                          # noqa: E402
darwin_ctr_fix.install()
import emu                                                     # noqa: E402
from emu import f2u, u2f, d2u, u2d                             # noqa: E402
import sp16img, rtti                                           # noqa: E402
from standins import make_emu, fake_obj, ret_d, dargs          # noqa: E402
from unicorn import arm_const as UA                            # noqa: E402
import trackrig as TR                                          # noqa: E402
import stepdata as SD                                          # noqa: E402
import paramlocks as PL                                        # noqa: E402
import trigtypes as TT                                         # noqa: E402
import lock_persist as LP                                      # noqa: E402

DISPATCH, PPM_APPLY, IFPM_CTOR, LFO_PROC = 0x199ae0, 0x15f5cc, 0x12864c, 0x1358b8
VT_PPM, VT_LFO_AP, VT_LFO90, VT_TU_A0, VT_MTOF = 0x84970c, 0x845380, 0x845440, 0x864f80, 0x848674
OSC_PARAMS, OSC_RETRIG, OSC_RENDER = 0x134e14, 0x134fc4, 0x1025d4
NOTE_DEFAULTS = 0x14d788
T_TABLE, TS_TABLE = 0x8ab198, 0x843e58
N = 64
LOG, FAILS = [], []


def P(s=""):
    print(s, flush=True); LOG.append(s)


def check(ok, msg):
    P(("  PASS " if ok else "  FAIL ") + msg)
    if not ok: FAILS.append(msg)


def ins_at(im, a):
    i = list(im.md.disasm(im.data[im.off(a):im.off(a) + 4], a))
    return ("%s %s" % (i[0].mnemonic, i[0].op_str)) if i else None


def s32(v): return SD.s32(v)


# ============================================================================================================ S1
ASSERT = {
    # dispatcher: FX unit 0 table +0xc4+8t, unit 1 +0xc8+8t; idx byte of slot 23+6u+j; manager vt+0x18 (s6) then vt+8 (s2)
    0x199c18: "ldr r6, [r2, #0xc4]",
    # IFPM s6 0x1263c0 (store, flag) / s2 0x1263f4 (+0x88 offset, +0x86 armed for every type) / s56 0x126304 (TS table)
    0x1263d0: "ldr r3, [r2, #0xe0]", 0x1263e8: "strb r2, [r3, #0x80]", 0x1263ec: "str r5, [r4, #0x68]",
    0x126420: "str r5, [r4, #0x88]", 0x126424: "strb r3, [r4, #0x86]", 0x126304: "cmp r1, #0x47", 0x126314: "ldrsbls r0, [r1, #0xc0]",
    # IFPM s10 0x129b34 trigger branch: test/clear +0x86, processor s48 == -1 -> exit, per-sub lock-or-EffectData, flag clear
    0x129eb4: "ldrb r3, [r4, #0x86]", 0x129f48: "strb r5, [r4, #0x86]", 0x129f50: "ldr r3, [r3, #0xc0]", 0x129f58: "cmn r0, #1",
    0x129f5c: "beq #0x129f38", 0x129f60: "ldrb r3, [r4, #0x80]", 0x129f74: "ldr r6, [r4, #0x68]", 0x129f80: "ldr r3, [r3, #0x74]",
    0x129f8c: "strb r5, [r4, #0x80]", 0x12a060: "ldrb r3, [r4, #0x85]", 0x12a098: "ldr r5, [r3, #0x60]", 0x12a394: "strb r3, [r4, #0x85]",
    # LFO s4/s5 (base = +0x90 sub-object - 0x90): lock -> +0xf4 / +0xf0, +0x111 = 1, +0x110 = 0; s2 tail: +0x111 == 0 -> +0x110 = 1
    0x131740: "streq r3, [r0, #0xf4]", 0x131748: "strbeq r3, [r0, #0x111]", 0x131750: "strbeq r3, [r0, #0x110]",
    0x131768: "streq r3, [r0, #0xf0]", 0x131690: "ldrb r2, [r0, #0x111]", 0x1316a0: "strbeq r2, [r0, #0x110]",
    # LFO process 0x1358b8: switch at +0x114 if inside the block, data block +0xd0 / lock block +0xf0 -> active +0xb0, reset
    0x135908: "ldrb r3, [r4, #0x110]", 0x135924: "blt #0x135ae8", 0x13595c: "str r1, [r4, #0x114]",
    0x135aec: "add r5, r4, #0xd0", 0x135b00: "addne ip, r4, #0xb0", 0x135b0c: "strbne r3, [r4, #0x110]",
    0x135af8: "add r6, r4, #0xf0", 0x135b34: "strbne r3, [r4, #0x111]", 0x135bc4: "strb r6, [r4, #0x118]",
    0x135bc8: "str r6, [r4, #0x114]", 0x135ac4: "add r5, r4, #0xf0", 0x135acc: "str sl, [r4, #0x114]",
    0x135b68: "bne #0x135c90", 0x135c90: "bl #0x134fc4", 0x135b6c: "bl #0x134e14",
    # TrackUnit s2 0x1c7a68 clears the three useAlt bytes; s4 0x1c8328 alt +8, offset +0x10, useAlt +0
    0x1c7a78: "strb r3, [ip]", 0x1c7a7c: "strb r3, [r1]", 0x1c7a80: "strb r3, [r2]",
    0x1c8364: "str r0, [r2, #8]", 0x1c8368: "str r1, [r2, #0x10]", 0x1c836c: "strb r3, [r2]",
    # TrackUnit::processBlock: (useAlt ? alt : value) with the offset to Pan / VolumeFader / VolumeKnob slot 3, then offset := 0
    0x1ca6fc: "ldrb r3, [r4]", 0x1ca708: "ldrne r1, [r4, #8]", 0x1ca70c: "ldreq r1, [r4, #4]", 0x1ca73c: "ldr r2, [r4, #0x10]",
    0x1ca740: "ldr r3, [r3, #0xc]", 0x1ca754: "str r3, [r4, #0x10]", 0x1ca764: "ldrne r1, [r6, #8]", 0x1ca7b0: "str r3, [r6, #0x10]",
    0x1ca7c0: "ldrne r1, [r4, #8]", 0x1ca6cc: "ldr r0, [r5, #0xd4]", 0x1ca970: "ldr r3, [r5, #0xe8]",
    # TrackUnit setVolume slot 66 (0x1c8988), in-thread branch: value +4, offset +0x10, useAlt := 0 (a fader move cancels a lock)
    0x1c8b20: "str r2, [r3, #4]", 0x1c8b28: "str sb, [r3, #0x10]", 0x1c8b2c: "strb r2, [r3]",
    # Volume / Pan slot 3: store (value, offset) unconditionally
    0xe86f4: "add r0, r0, #0x8c", 0xe8700: "vst1.32 {d16}, [r0]", 0xe98e0: "vstr d16, [r0, #0x90]",
    # TrackData write-back path uses the base value +4, never the lock
    0x1cac70: "ldr r1, [r1, #4]", 0x1cac98: "ldr r1, [r1, #4]",
    # MIDI formatter s2 0x14bdf4: 15 consumes the note flag +0x91 (else note defaults 0x14d788) and the CC flag +0x90 (else the
    # default CC block +0x290 -> +0x1ec); other types leave both flags set. s4 0x14be70: first lock with both flags 0 -> reset
    0x14be10: "cmp r2, #0xf", 0x14be2c: "strbne r3, [r0, #0x91]", 0x14be44: "strbne r3, [r4, #0x90]", 0x14be58: "bl #0x1078c",
    0x14be68: "bl #0x14d788", 0x14be88: "ldrb r3, [r0, #0x90]", 0x14be94: "ldrb r3, [r0, #0x91]", 0x14bee0: "bl #0x14d9a4",
    # PPM render gate and latch (F049)
    0x156618: "strb r2, [r3, #0x149]", 0x167e70: "bl #0x15f5cc",
}
IFPM_VT = 0x84407c


def s1(im, Rt):
    P("== S1 (SC1) static map")
    bad = [(hex(a), t, ins_at(im, a)) for a, t in sorted(ASSERT.items()) if ins_at(im, a) != t]
    check(not bad, "%d instruction assertions at the store/consume/revert sites: %d differ %s" % (len(ASSERT), len(bad), bad[:4]))
    res = {"assertions": len(ASSERT)}
    # dispatcher FX lock call sites (manager vt+0x18) and FX trigger (vt+8)
    s, e = im.func_of(DISPATCH)
    L = list(im.disasm(s, e))
    v18 = [hex(i.address) for i in L if i.mnemonic == "ldr" and re.match(r"\w+, \[\w+, #0x18\]$", i.op_str)]
    res["dispatch_vt18_sites"] = v18
    check(len(v18) == 12, "dispatcher 0x199ae0 loads manager vt+0x18 at %d sites (6 per FX unit): %s" % (len(v18), v18))
    # writers of the TrackUnit parameter-struct useAlt byte (ldr rX,[rY,#0x11c|0x120|0x124] -> strb [rX])
    import armsweep
    S = armsweep.sweep(im, os.path.join(OUT, "cache")); ins = S["ins"]
    w = []
    for k, (a, m, o) in enumerate(ins):
        mm = re.match(r"(\w+), \[(\w+), #(0x11c|0x120|0x124)\]$", o)
        if m != "ldr" or not mm: continue
        r = mm.group(1)
        for j in range(1, 12):
            if k + j >= len(ins): break
            a2, m2, o2 = ins[k + j]
            if re.match(r"strb\w*$", m2) and re.match(r"\w+, \[" + r + r"\]$", o2):
                f = im.func_of(a2)[0]; w.append((hex(a2), mm.group(3), hex(f) if f else None))
            if o2.startswith(r + ",") or o2.startswith(r + " "): break
    tu_fns = sorted(set(x[2] for x in w if x[2] and 0x1c0000 <= int(x[2], 16) < 0x1d0000))
    res["useAlt_writers"] = w
    P("  useAlt byte writers (site, struct, function): %s" % w)
    check(set(tu_fns) == {"0x1c7a68", "0x1c8328", "0x1c87bc", "0x1c8988", "0x1c8b54"},
          "TrackUnit useAlt writers = s2 clear 0x1c7a68, s4 set 0x1c8328, setPan/setVolume/setSend 0x1c87bc/0x1c8988/0x1c8b54 "
          "(clear): %s" % tu_fns)
    # IFPM: which vtable functions read +0x88 (the s2 offset)
    sl = Rt.slots(IFPM_VT)
    r88 = []
    for k, fa in enumerate(sl[:80]):
        if not (0x100000 <= fa < 0x140000): continue
        fs, fe = im.func_of(fa)
        if not fs: continue
        for i in im.disasm(fs, min(fe, fs + 0x2000)):
            if i.mnemonic.startswith("ldr") and re.search(r"\[r\d+, #0x88\]", i.op_str): r88.append((k, hex(fs), hex(i.address), i.op_str))
    res["ifpm_0x88_reads"] = r88
    check(not any(x[1] == "0x129b34" for x in r88), "IFPM s10 0x129b34 never reads the trigger offset +0x88 (reads in vtable "
          "functions: %s) -> FX values are sent at block granularity" % r88[:6])
    # PPM stop / pause slots 13 / 12 (called by Sequencer stop 0x198558 / pause through ITrack vt+0xc = TrackUnit+0xc8)
    st = {}
    for nm, fa, base in (("s13_stop", 0x1571a8, "r6"), ("s12_pause", 0x157358, "r4")):
        fs, fe = im.func_of(fa)
        st[nm] = sorted(set(re.search(r"#(0x[0-9a-f]+)\]", i.op_str).group(1) for i in im.disasm(fs, fe)
                            if i.mnemonic.startswith("str") and re.search(r"\[" + base + r", #0x[0-9a-f]+\]", i.op_str)))
    res["ppm_stop_pause_stores"] = st
    s79 = Rt.slots(VT_PPM)[79]; fs, fe = im.func_of(s79)
    st79 = [hex(i.address) for i in im.disasm(fs, fe) if i.mnemonic.startswith("str")]
    calls79 = [i.op_str for i in im.disasm(fs, fe) if i.mnemonic == "bl"]
    res["ppm_slot79"] = {"addr": hex(s79), "stores": st79, "calls": calls79}
    check(s79 == 0x156a34 and not st79 and calls79 == ["#0x1648b0"],
          "PPM slot 79 0x156a34 (called by 0x1571a8 through vt+0x13c) is a pure query: no store, one call to getter 0x1648b0")
    lockf = {"0x30", "0x34", "0x38", "0x3c", "0x40", "0x44", "0x48", "0x4c", "0x50", "0x54", "0x58", "0x5c", "0x60", "0x64", "0x68",
             "0x6c", "0x2c0", "0x2c4", "0x2c8"}
    check(not (set(st["s13_stop"]) | set(st["s12_pause"])) & lockf,
          "PPM primary slots 13 0x1571a8 (onProjectDataReplaced; round-1 label 'stop' was wrong, see E5) / 12 0x157358 store no lock "
          "field or latch (this-relative stores: %s)" % st)
    # PlayerUnit envelope norms (+0x190 attack, +0x194 hold, +0x198 release; setters 0x163a84/0x163ce4/0x163f44) are read only
    # by the Amplifier render 0x167924, i.e. at the next amp trigger -> a lock on a step without a voice/amp trigger never acts
    rd = sorted(set(hex(im.func_of(a_)[0] or 0) for a_, m_, o_ in ins
                    if 0x150000 <= a_ < 0x170000 and m_ in ("ldr", "vldr") and re.search(r"\[r\d+, #0x19[048]\]", o_)))
    res["pu_env_norm_readers"] = rd
    check(rd == ["0x167924"], "PlayerUnit +0x190/+0x194/+0x198 envelope norms read only in Amplifier render 0x167924: %s" % rd)
    # Sequencer stop 0x198558: ITrack walk +0x1d4 -> vt+0xc -> vt+0x34; no receiver-table (+0x1d0) entry is called
    fs, fe = im.func_of(0x198558)
    txt = ["%s %s" % (i.mnemonic, i.op_str) for i in im.disasm(fs, fe)]
    res["stop_calls"] = [t for t in txt if t.startswith(("bl", "blx"))]
    check(any("#0x34]" in t for t in txt) and not any(re.search(r"#0x(44|84|144|184|1c4|c4|c8)\]", t) for t in txt),
          "stop 0x198558 calls ITrack->vt+0xc->vt+0x34 (= PPM IPlayer slot 13 0x156adc, see E5) and reads no receiver-table entry")
    return res


# ============================================================================================================ rig
def switchable(e, obj):
    so = e.malloc(0x100); e.wr(so, b"\0" * 0x100)
    cell = e.malloc(4); e.w32(cell, 0); e.w32(so + 8, cell)
    for j in range(17): e.w32(so + 0xc + 4 * j, obj); e.w32(so + 4 * (0x14 + j), j)
    return so


def stub(e, addr, rec, name, regs, sp_word=False):
    def cb(em):
        args = [em.r(i) for i in regs]
        if sp_word: args.append(em.u32(em.uc.reg_read(UA.UC_ARM_REG_SP)))
        rec.append((name, args))
        em.uc.reg_write(UA.UC_ARM_REG_PC, em.uc.reg_read(UA.UC_ARM_REG_LR))
    e.add_watch(addr, cb)


def norm_pu(calls):
    out = []
    for nm, a in calls:
        if nm == "tempo": out.append((nm, u2d(a[0] | (a[1] << 32))))
        elif nm in ("loop", "ampTrigger"): out.append((nm, (s32(a[0]), s32(a[1]))))
        elif nm == "release": out.append((nm, (s32(a[0]), a[1] & 0xff)))
        elif nm in ("attack", "hold", "release_norm"): out.append((nm, a[0]))
        elif nm in ("bLoop", "bReverse"): out.append((nm, a[0] & 0xff))
        else: out.append((nm, s32(a[0])))
    return out


class LockRig:
    """Receivers of one track, all with persistent state (see module doc E1)."""
    SZ = {"ppm": 0x300, "pu": 0x200, "lfo": 0x188, "mtof": 0x460}

    def __init__(self, e=None):
        self.e = e = e or make_emu()
        self.fk = TR.Fakes(e)
        self.tr = tr = TR.TrackRig(e, self.fk, n_inserts=2, src=([1.0] * N, [1.0] * N))
        e.w32(tr.T + 0xa0, VT_TU_A0)
        self.ps = {"tu_pan": tr.ps_pan, "tu_vol": tr.ps_fader, "tu_send": tr.ps_knob}
        self.ps_ctor = {k: e.rd(a, 0x24) for k, a in self.ps.items()}
        # ---- Insert managers (real) + recording processor stand-ins
        self.fxcalls = []; self.ptype = [0, 0]
        self.proc, self.mgr, self.ed = [], [], []
        for u in (0, 1):
            p = fake_obj(e, "H12Proc%d" % u, {
                5: lambda em, u=u: self.fxcalls.append(("proc", u)),
                29: lambda em, u=u: self.fxcalls.append(("s29", u, em.r(1), em.r(2))),
                48: lambda em, u=u: em.setr(0, self.ptype[u]),
                54: lambda em, u=u: self.fxcalls.append(("fx54", u, em.r(1), em.r(2)))}, size=0x100)
            ed = e.malloc(0x100); e.wr(ed, b"\0" * 0x100)
            m = e.malloc(0x98); e.wr(m, b"\0" * 0x98)
            e.call(IFPM_CTOR, m, u, 0, switchable(e, ed), stack_args=(p,))
            self.proc.append(p); self.mgr.append(m); self.ed.append(ed)
        self.ifpm_ctor = [e.rd(m, 0x98) for m in self.mgr]
        mg = e.u32(tr.T + 0xe8); pr = e.u32(tr.T + 0xf4)
        for u in (0, 1): e.w32(mg + 4 * u, self.mgr[u]); e.w32(pr + 4 * u, self.proc[u])
        # ---- LFO stand-in object with the real vtables; real s2/s4/s5 and process 0x1358b8, oscillator recorded
        self.lfo = lfo = e.malloc(0x188); self.lbuf = e.malloc(4 * N)
        e.w32(tr.T + 0xd4, lfo + 0x10)
        self.lfocalls = []
        stub(e, OSC_PARAMS, self.lfocalls, "params", (1, 2, 3), True)
        stub(e, OSC_RETRIG, self.lfocalls, "retrig", (1, 2, 3), True)
        stub(e, OSC_RENDER, self.lfocalls, "render", (1, 2))
        # ---- PPM bytes + PlayerUnit flag buffer; apply 0x15f5cc with the PlayerUnit setters recorded (cycle-008/009 ApplyRig)
        self.ppm = e.malloc(0x300); self.pu = e.malloc(0x200)
        self.pb = e.malloc(0x60); self.amp = e.malloc(0x60)
        self.so_pb = switchable(e, self.pb); self.so_amp = switchable(e, self.amp)
        self.tempo = [120.0]
        self.prov = fake_obj(e, "H12Tempo", {11: lambda em: ret_d(em, self.tempo[0])})
        self.pucalls = []
        for a, nm in PL.SETTERS.items():
            stub(e, a, self.pucalls, nm, {"tempo": (2, 3), "loop": (1, 2), "ampTrigger": (1, 2), "release": (1, 2)}.get(nm, (1,)))
        # ---- MIDI formatter (cycle-008 fixture)
        self.mtof = e.malloc(0x460)
        self.mtd = e.malloc(0x40); self.note = e.malloc(0x40); self.cc1 = e.malloc(0x70); self.cc2 = e.malloc(0x70)
        self.seqd = e.malloc(0x40); e.wr(self.seqd, b"\0" * 0x40)
        e.w32(self.mtd + 0x24, self.note); e.w32(self.mtd + 0x28, self.cc1); e.w32(self.mtd + 0x2c, self.cc2)
        self.so_mtd = switchable(e, self.mtd); self.so_seq = switchable(e, self.seqd)
        self.side = []
        stub(e, NOTE_DEFAULTS, self.side, "note_defaults", (1,))
        # ---- ITrack (type vt+0x40, mixer vt+0x30 -> mute vt+0x30) and receiver table
        self.ttype = [0]; self.mute = [0]
        self.mixer = fake_obj(e, "H12Mixer", {12: lambda em: em.setr(0, self.mute[0])}, size=0x40, nslots=40)
        self.itrack = fake_obj(e, "H12ITrack", {16: lambda em: em.setr(0, self.ttype[0]), 12: lambda em: em.setr(0, self.mixer)},
                               size=0x40, nslots=40)
        self.T = e.malloc(0x284)
        self.sdp = e.malloc(0x98)

    # ------------------------------------------------------------------------------------------------ fixture
    def setup(self, fx, R, t, T=None, zero=True):
        """Write the fixture (both sides use the same bytes) and the receiver-table entries of track t."""
        e = self.e
        self.ttype[0] = fx["ttrack"]; self.mute[0] = 1 if fx["muted"] else 0; self.tempo[0] = fx["tempo"]
        for u in (0, 1):
            self.ptype[u] = fx["ptype"][u] & 0xffffffff
            for k in range(6): e.w32(self.ed[u] + 0x38 + 8 * k, fx["ed"][u][k])
        e.wr(self.ppm, R["ppm"]); e.wr(self.pu, R["pu"]); e.wr(self.lfo, R["lfo"]); e.wr(self.mtof, R["mtof"])
        for k, a in self.ps.items(): e.wr(a, R[k])
        for u in (0, 1): e.wr(self.mgr[u], R["fx%d" % u])
        pb, amp = fx["pb"], fx["amp"]
        e.wr(self.pb, b"\0" * 0x60); e.wr(self.amp, b"\0" * 0x60)
        e.wr(self.pb + 0x24, struct.pack("<iiiBB", pb["startSample"], pb["loopStartSample"], pb["lengthSample"], pb["bLoop"], pb["bReverse"]))
        e.wr(self.pb + 0x34, struct.pack("<i", pb["pitchCent"])); e.wr(self.pb + 0x48, struct.pack("<d", pb["bpm"]))
        e.wr(self.amp + 0x28, struct.pack("<ddd", amp["attack"], amp["hold"], amp["release"]))
        e.wr(self.amp + 0x40, struct.pack("<i", amp["volumeIndex"])); e.wr(self.amp + 0x46, bytes([amp["bRetriggerMode"]]))
        d = fx["data"]
        e.wr(self.cc1, b"".join(struct.pack("<I", d["cc1"].get(o, 0)) for o in range(0, 0x70, 4)))
        e.wr(self.cc2, b"".join(struct.pack("<I", d["cc2"].get(o, 0)) for o in range(0, 0x70, 4)))
        e.w32(self.seqd + 0x34, d["transpose"])
        T = T if T is not None else self.T
        if zero: e.wr(T, b"\0" * 0x284)
        e.w32(T + 4 + 4 * t, self.itrack)
        e.w32(T + 0x44 + 4 * t, self.ppm); e.w32(T + 0x84 + 4 * t, self.ppm); e.w32(T + 0x144 + 4 * t, self.lfo + 0x90)
        e.w32(T + 0x184 + 4 * t, self.tr.T + 0xa0)
        e.w32(T + 0xc4 + 8 * t, self.mgr[0]); e.w32(T + 0xc8 + 8 * t, self.mgr[1])
        for o in (0x1c4, 0x204, 0x244): e.w32(T + o + 4 * t, self.mtof)

    def fixed(self):
        """Pointer / vptr fields the rig owns (written into the fixture so both sides start from the same bytes)."""
        return {"ppm": {0: VT_PPM, 0x28: self.pu, 0x7c: 0, 0x80: self.so_pb, 0x84: self.so_amp, 0x8c: self.prov},
                "lfo": {0x10: VT_LFO_AP, 0x90: VT_LFO90, 0xa4: N, 0xa8: self.lbuf},
                "mtof": {0: VT_MTOF, 0x98: self.so_mtd, 0x9c: self.so_seq}}

    def state(self):
        e = self.e
        s = {k: bytes(e.rd(getattr(self, k), n)) for k, n in self.SZ.items()}
        for k, a in self.ps.items(): s[k] = bytes(e.rd(a, 0x24))
        for u in (0, 1): s["fx%d" % u] = bytes(e.rd(self.mgr[u], 0x98))
        return s

    # ------------------------------------------------------------------------------------------------ actions
    def dispatch(self, sd, off, stk, T=None):
        e = self.e; self.fxcalls.clear(); self.side.clear()
        e.wr(self.sdp, sd)
        e.call(DISPATCH, T if T is not None else self.T, off & 0xffffffff, self.sdp, 0, stack_args=stk)
        return [("fx54", c[1], s32(c[2]), s32(c[3])) for c in self.fxcalls if c[0] == "fx54"] + [("note_defaults", None)
                                                                                                  for _ in self.side]

    def block(self, ttrack):
        e = self.e
        self.lfocalls.clear(); self.fxcalls.clear(); self.pucalls.clear()
        obs = {}
        if ttrack == 2:
            e.call(LFO_PROC, self.lfo)
        else:
            if e.rd(self.pu + 0x149, 1)[0]:                 # PlayerUnit render 0x167c00 @0x167e64..0x167e78 (F049)
                e.call(PPM_APPLY, self.ppm); e.wr(self.pu + 0x149, b"\0")
            obs["ppm"] = norm_pu(self.pucalls)
            self.tr.block()
            tr = self.tr
            obs["mix"] = [("pan", s32(e.u32(tr.pan + 0x90)), s32(e.u32(tr.pan + 0x94))),
                          ("vol", s32(e.u32(tr.fader + 0x8c)), s32(e.u32(tr.fader + 0x90))),
                          ("send", s32(e.u32(tr.knob + 0x8c)), s32(e.u32(tr.knob + 0x90)))]
            fx = [[], []]; order_ok = True; seen_proc = [False, False]
            for c in self.fxcalls:
                if c[0] == "s29":
                    fx[c[1]].append(("s29", s32(c[2]), c[3]))
                    if seen_proc[c[1]]: order_ok = False
                elif c[0] == "proc": seen_proc[c[1]] = True
            obs["fx"] = fx; self.fx_order_ok = order_ok
        lc = []
        for nm, a in self.lfocalls:
            if nm == "render": lc.append(("render", (a[0] - self.lbuf) // 4, s32(a[1])))
            else: lc.append((nm, a[0], a[1], a[2], a[3]))
        obs["lfo"] = lc
        return obs


# ============================================================================================================ fixtures
def rnd_fixture(r, rig, ttrack, T, TS):
    R = {}
    ppm = bytearray(r.getrandbits(8) for _ in range(0x300))
    for o in (0x34, 0x3c, 0x44, 0x4c, 0x54, 0x5c, 0x64, 0x6c): ppm[o] = 1 if r.random() < 0.25 else 0
    for o in (0x48, 0x30, 0x40, 0x38, 0x68): struct.pack_into("<i", ppm, o, r.choice([SD.EMPTY, r.randint(-2400, 2400), r.randint(0, 3000000)]))
    for o in (0x50, 0x58, 0x60): struct.pack_into("<f", ppm, o, r.random())
    struct.pack_into("<i", ppm, 0x74, r.choice([100, 44100, 1411200, 3000000, r.randint(0, 5000000)]))
    ppm[0x2ba] = 1 if r.random() < 0.05 else 0; ppm[0x2bb] = 0
    struct.pack_into("<IIQ", ppm, 0x2c0, r.randint(0, 63), r.choice([0, 8, 11, 15]), d2u(0.0))
    R["ppm"] = ppm
    R["pu"] = bytearray(0x200)
    lfo = bytearray(0x188)
    blk = bytearray(0x20)
    struct.pack_into("<fiIii", blk, 0, r.random(), r.randint(0, 127), r.getrandbits(32), 0, r.randint(0, 3))
    struct.pack_into("<ii", blk, 0x14, r.choice([0, 0, 1, 2, 3]), r.choice([0, 0, 1, 2]))
    lfo[0xb0:0xd0] = blk; lfo[0xd0:0xf0] = blk; lfo[0xf0:0x110] = blk
    if r.random() < 0.3:                                    # data changed since the last block (UI edit), active is stale
        struct.pack_into("<f", lfo, 0xd0, r.random())
    R["lfo"] = lfo
    for k in ("tu_pan", "tu_vol", "tu_send"):
        s = bytearray(rig.ps_ctor[k]); lo, hi = struct.unpack_from("<ii", s, 0x1c)
        struct.pack_into("<i", s, 4, r.randint(lo, hi)); struct.pack_into("<i", s, 8, r.randint(lo, hi))
        s[0] = 1 if r.random() < 0.3 else 0; s[1] = 0; struct.pack_into("<i", s, 0x10, r.choice([0, 0, r.randint(1, 63)]))
        R[k] = s
    for u in (0, 1):
        m = bytearray(rig.ifpm_ctor[u])
        for k in range(6):
            struct.pack_into("<f", m, 0x68 + 4 * k, r.random()); m[0x80 + k] = 1 if r.random() < 0.2 else 0
            struct.pack_into("<f", m, 0x44 + 4 * k, r.random())
        m[0x86] = 1 if r.random() < 0.2 else 0; struct.pack_into("<i", m, 0x88, r.randint(0, 63))
        R["fx%d" % u] = m
    mt = bytearray(r.getrandbits(8) for _ in range(0x460))
    mt[0x90] = r.choice([0, 0, 1]); mt[0x91] = r.choice([0, 0, 1])
    for o in range(0x1bc, 0x1ec, 4): struct.pack_into("<I", mt, o, r.choice([0, 1, 1, 0x100]))
    R["mtof"] = mt
    for k, fields in rig.fixed().items():
        for o, v in fields.items(): struct.pack_into("<I", R[k], o, v & 0xffffffff)
    fx = {"ttrack": ttrack, "muted": r.random() < 0.15, "T": T, "TS": TS, "tempo": r.choice([120.0, 93.7, 174.0]),
          "ptype": [r.choice([-1, 0, 3, 7, 9, 9]) for _ in (0, 1)],
          "ed": [[f2u(r.random()) for _ in range(6)] for _ in (0, 1)],
          "pb": {"startSample": r.choice([0, 10, 1000, r.randint(-100, 3000000)]), "loopStartSample": r.choice([0, 1000, r.randint(0, 3000000)]),
                 "lengthSample": r.choice([127, 128, 44100, r.randint(0, 3000000)]), "bLoop": r.randint(0, 1), "bReverse": r.randint(0, 1),
                 "pitchCent": r.choice([0, 100, -1200, r.randint(-2400, 2400)]), "bpm": r.choice([120.0, 93.7, 174.0])},
          "amp": {"attack": r.random(), "hold": r.choice([0.0, 1.0, r.random()]), "release": r.random(),
                  "volumeIndex": r.choice([0, 100, 127, r.randint(0, 127)]), "bRetriggerMode": r.randint(0, 1)},
          "data": {"transpose": r.choice([0, 12, -12, r.randint(-48, 48)]) & 0xffffffff,
                   "cc1": {o: r.choice([0, 1, 64, 127, 0x7fffffff, r.randint(0, 200)]) for o in range(0x24, 0x64, 4)},
                   "cc2": {o: r.choice([0, 1, 64, 127, r.randint(0, 200)]) for o in range(0x24, 0x6c, 4)}}}
    return fx, R


SAMPLE_LOCKS = {0: lambda r: r.choice([r.randint(-2400, 2400), 0, 1200]), 1: lambda r: r.choice([0, 1000, r.randint(-50, 2000000)]),
                2: lambda r: r.choice([0, 500, r.randint(0, 2000000)]), 3: lambda r: r.choice([128, 44100, r.randint(0, 2000000)]),
                4: lambda r: r.randint(0, 127),
                5: lambda r: r.randint(0, 2097151), 6: lambda r: r.randint(0, 2097151), 7: lambda r: r.randint(0, 2097151),
                8: lambda r: r.randint(0, 2097151), 9: lambda r: r.randint(0, 127),
                13: lambda r: r.randint(-20, 150), 14: lambda r: r.randint(-80, 80), 15: lambda r: r.randint(-20, 150)}
MIDI_LOCKS = list(range(0, 10)) + list(range(13, 23))


def gen_sd(r, ttrack, t, typ, T, cov, plock=0.35):
    b = bytearray(152)
    struct.pack_into("<iii", b, 0, t, r.randint(0, 63), typ)
    for s in range(35):
        idx = s if s < 23 else 5 + (s - 23) % 6
        SD.wr32(b, SD.slot_off(s), SD.pack(idx, SD.EMPTY, 0))
    if ttrack == 2:
        for s in MIDI_LOCKS:
            if r.random() < plock * 0.6:
                v = SAMPLE_LOCKS[s](r) if s in (8, 9) else r.randint(0, 127)
                SD.wr32(b, SD.slot_off(s), SD.pack((0x80 + s) if s not in (8, 9) else s, v, r.randint(0, 3)))
                cov["midi" if s not in (8, 9) else "lfo"].add(s if s in (8, 9) else 0x80 + s)
        return bytes(b)
    for s, g in SAMPLE_LOCKS.items():
        if r.random() < plock:
            SD.wr32(b, SD.slot_off(s), SD.pack(s, g(r), r.randint(0, 3)))
            cov["sample"].add(s)
            if s in (1, 2, 3) and r.random() < 0.15:
                SD.wr32(b, SD.slot_off(15 + s), SD.pack(15 + s, r.randint(1, 2), 0))
    for u in (0, 1):
        for j in range(6):
            c = r.random()
            if c < plock:
                rows = [f for f in range(72) if T[f] == j]
                f = r.choice(rows)
                SD.wr32(b, SD.slot_off(23 + 6 * u + j), SD.pack(f, r.randint(-100, 2097151), r.randint(0, 3)))
                cov["fx"].add((u, j, f))
            elif c < plock + 0.05:
                b[SD.slot_off(23 + 6 * u + j)] = 0xff
    return bytes(b)


TYPES = [15, 15, 15, 11, 11, 8, 8, 8, 0, 0, 9, 10, 12]
STKS = [0.0, 0.125, 0.25]


def diff_state(a, b):
    return {k: [(hex(o), a[k][o], b[k][o]) for o in range(len(a[k])) if a[k][o] != b[k][o]][:4] for k in a if a[k] != b[k]}


def shash(st): return hashlib.sha256(b"".join(st[k] for k in sorted(st))).hexdigest()


def e1_record(rig, r, nseq, T, TS):
    """Real side only: per sequence (ttrack, fixture, initial bytes, steps); steps = ("d", sd, off, stk, side, state-hash, state)
    or ("b", obs, state-hash, state). Full states are kept only for the first 40 sequences (diagnostics)."""
    cov = {"sample": set(), "lfo": set(), "midi": set(), "fx": set()}
    traces = []; fx_order_bad = 0; per = collections.Counter(); events = collections.Counter()
    for i in range(nseq):
        ttrack = r.choice([0] * 7 + [1, 2, 2])
        t = r.randint(0, 15)
        fx, R = rnd_fixture(r, rig, ttrack, T, TS)
        rig.setup(fx, R, t)
        plan = [r.choice([0, 1, 1, 1, 1, 1, 1, 2, 2]) for _ in range(r.randint(3, 6))]
        while sum(plan) < 3: plan[r.randrange(len(plan))] += 1
        per["track%d" % ttrack] += 1
        steps = []
        for b, nd in enumerate(plan):
            for _ in range(nd):
                typ = r.choice(TYPES)
                sd = gen_sd(r, ttrack, t, typ, T, cov)
                off = r.randint(0, 63); stk = dargs(r.choice(STKS))
                side = rig.dispatch(sd, off, stk); st = rig.state()
                steps.append(("d", sd, off, stk, side, shash(st), st if i < 40 else None))
            go = rig.block(ttrack); st = rig.state()
            if ttrack != 2 and not rig.fx_order_ok: fx_order_bad += 1
            steps.append(("b", go, shash(st), st if i < 40 else None))
        traces.append((ttrack, fx, {k: bytes(v) for k, v in R.items()}, steps))
    return traces, cov, fx_order_bad, per


def replay(traces, events=None):
    """Model side: run models/lock_persist over every recorded sequence; returns (#bad sequences, first mismatches, digest)."""
    bad = []; nbad = 0; h = hashlib.sha256()
    for i, (ttrack, fx, R0, steps) in enumerate(traces):
        M = LP.Track({k: bytearray(v) for k, v in R0.items()}, fx)
        ok = True
        for stp in steps:
            if stp[0] == "d":
                _, sd, off, stk, side, sh, st = stp
                if events is not None and ttrack != 2:
                    if any(M.R[k][0] for k in ("tu_pan", "tu_vol", "tu_send")): events["TU lock in effect, cleared by this dispatch"] += 1
                    typ = struct.unpack_from("<i", sd, 8)[0]
                    if ttrack == 0 and typ & 4 and M.R["ppm"][0x34] and SD.get_field(sd, 1) == SD.EMPTY:
                        events["start lock of an earlier non-voice step used by this FULL/12"] += 1
                    if any(M.R["fx%d" % u][0x80 + k] for u in (0, 1) for k in range(6)) and not M.R["fx0"][0x86]:
                        events["FX lock stored, waiting for an armed s10"] += 1
                if events is not None:
                    typ = struct.unpack_from("<i", sd, 8)[0]
                    L = M.R["lfo"]
                    if L[0xb0:0xd0] != L[0xd0:0xf0] and SD.get_field(sd, 8) == SD.EMPTY and SD.get_field(sd, 9) == SD.EMPTY:
                        events["LFO lock in effect, reverted by this unlocked dispatch"] += 1
                    if ttrack == 2 and typ == 15 and M.R["mtof"][0x91] and all(SD.get_field(sd, k) == SD.EMPTY for k in range(5)):
                        events["MIDI note/velocity lock of an earlier non-FULL step used by this FULL"] += 1
                ms = M.dispatch(sd, off, stk)
                mst = {k: bytes(v) for k, v in M.R.items()}
                good = ms == side and shash(mst) == sh
                where = ("dispatch", ms, side)
            else:
                _, go, sh, st = stp
                if events is not None:
                    L = M.R["lfo"]
                    if L[0x110] or L[0x111]:
                        o_ = s32(struct.unpack_from("<I", L, 0x114)[0])
                        events["LFO switch %s" % ("deferred to a later block (+0x114 >= 64)" if o_ >= N else
                                                  "in this block at +0x114 (%s)" % ("o+44, LFO retrigger" if L[0x118] else "o"))] += 1
                    if ttrack != 2:
                        for u in (0, 1):
                            fm = M.R["fx%d" % u]
                            if fm[0x86] and fx["ptype"][u] == -1 and any(fm[0x80:0x86]):
                                events["FX lock flags kept: armed s10 with no pending effect (s48 = -1)"] += 1
                mo = M.block()
                mst = {k: bytes(v) for k, v in M.R.items()}
                good = mo == go and shash(mst) == sh
                where = ("block", mo if mo != go else None, go if mo != go else None)
                h.update(repr(mo).encode())
            if not good:
                ok = False
                if len(bad) < 4:
                    bad.append({"seq": i, "where": where, "state": diff_state(st, mst) if st else "hash differs"})
                break
        nbad += not ok
    return nbad, bad, h.hexdigest()


def e1(rig, r, nseq, T, TS):
    P("== E1 (SC2) persistent sequences: real dispatcher + real receivers + real consumers vs models/lock_persist (%d sequences)" % nseq)
    traces, cov, fx_order_bad, per = e1_record(rig, r, nseq, T, TS)
    events = collections.Counter()
    nbad, bad, dig = replay(traces, events)
    ndisp = sum(1 for tr in traces for s_ in tr[3] if s_[0] == "d"); nblk = sum(1 for tr in traces for s_ in tr[3] if s_[0] == "b")
    types = collections.Counter(struct.unpack_from("<i", s_[1], 8)[0] for tr in traces for s_ in tr[3] if s_[0] == "d")
    P("  sequences per track type %s; %d dispatches (types %s), %d blocks" % (dict(per), ndisp, dict(sorted(types.items())), nblk))
    P("  persist/revert census (model state before each dispatch): %s" % dict(events))
    P("  lock coverage: sample/thru slots %s; LFO on MIDI %s; MIDI ordinals %s; FX (unit, sub) %d pairs, rows %d"
      % (sorted(cov["sample"]), sorted(cov["lfo"]), sorted(hex(x) for x in cov["midi"]),
         len(set((u, j) for u, j, f in cov["fx"])), len(set(f for _, _, f in cov["fx"]))))
    if bad: P("  first mismatches: %s" % json.dumps(bad[:2], default=str)[:3000])
    need = set(range(8)) | {8, 9, 13, 14, 15}
    check(nbad == 0 and nseq >= 500 and need <= cov["sample"] and {0x80, 0x84, 0x8d} <= cov["midi"]
          and len(set((u, j) for u, j, f in cov["fx"])) >= 4,
          "E1: %d sequences (%d dispatches, %d blocks) incl. PPM 0-7, LFO 8/9, TrackUnit 13-15, FX subs, MIDI 0x80/0x84/0x8d: every "
          "receiver byte and consumer call equal to the model; %d mismatching sequences" % (nseq, ndisp, nblk, nbad))
    check(fx_order_bad == 0, "E1/SC3-FX: in every block the manager's s29 value calls precede that processor's processBlock "
          "(%d blocks out of order)" % fx_order_bad)
    return {"sequences": nseq, "dispatches": ndisp, "blocks": nblk, "types": dict(types), "mismatching_sequences": nbad,
            "first": bad[:3], "obs_digest": dig, "per_track": dict(per), "events": dict(events),
            "coverage": {"sample": sorted(cov["sample"]), "midi": sorted(cov["midi"]), "fx_pairs": sorted(set((u, j) for u, j, f in cov["fx"])),
                         "fx_rows": sorted(set(f for _, _, f in cov["fx"]))}}, traces


# ============================================================================================================ E2 timing
OFFSETS = [0, 1, 2, 5, 9, 10, 15, 19, 20, 21, 31, 32, 40, 47, 55, 63]


def mk_sd(t, typ, locks=None, fx=None):
    b = bytearray(152)
    struct.pack_into("<iii", b, 0, t, 0, typ)
    for s in range(35):
        SD.wr32(b, SD.slot_off(s), SD.pack(s if s < 23 else 5 + (s - 23) % 6, SD.EMPTY, 0))
    for s, v in (locks or {}).items(): SD.wr32(b, SD.slot_off(s), SD.pack(s, v, 0))
    for (u, j), (f, v) in (fx or {}).items(): SD.wr32(b, SD.slot_off(23 + 6 * u + j), SD.pack(f, v, 0))
    return bytes(b)


def e2a():
    """TrackUnit volume/pan lock: first output sample affected (real processBlock with real Pan/Volume)."""
    P("== E2a (SC3) TrackUnit lock timing in the real TrackUnit::processBlock output (DC source)")
    e = make_emu(); fk = TR.Fakes(e)
    mix = fake_obj(e, "E2Mix", {12: lambda em: em.setr(0, 0)}, size=0x40, nslots=40)
    it = fake_obj(e, "E2IT", {16: lambda em: em.setr(0, 0), 12: lambda em: em.setr(0, mix)}, size=0x40, nslots=40)
    T = e.malloc(0x284); sdp = e.malloc(0x98)

    def run(sched, nblk=8):
        tr = TR.TrackRig(e, fk, n_inserts=0, src=([1.0] * N, [1.0] * N))
        e.w32(tr.T + 0xa0, VT_TU_A0)
        e.wr(T, b"\0" * 0x284); e.w32(T + 4, it); e.w32(T + 0x184, tr.T + 0xa0)
        out = []
        for b in range(nblk):
            for off, sd in sched.get(b, []):
                e.wr(sdp, sd); e.call(DISPATCH, T, off, sdp, 0, stack_args=(0, 0))
            ch = tr.block(); out += [struct.pack("<ff", x, y) for x, y in zip(ch[0], ch[1])]
        return out

    def first(a, b):
        for k, (x, y) in enumerate(zip(a, b)):
            if x != y: return k
        return None
    rows = []; bad = 0
    for slot, val in ((13, 50), (14, 40)):
        for o in OFFSETS:
            # apply: FULL with the lock at (block 2, o) vs the same step without it
            a = run({2: [(o, mk_sd(0, 15, {slot: val}))]}); b_ = run({2: [(o, mk_sd(0, 15))]})
            k = first(a, b_); pred = 2 * N + o + 1
            rows.append(("apply", slot, o, k, pred)); bad += k != pred
            # revert: lock at (2, 7); unlocked PARAM step at (5, o) vs a run whose step at (5, o) repeats the lock
            a = run({2: [(7, mk_sd(0, 15, {slot: val}))], 5: [(o, mk_sd(0, 8))]})
            b_ = run({2: [(7, mk_sd(0, 15, {slot: val}))], 5: [(o, mk_sd(0, 8, {slot: val}))]})
            k = first(a, b_); pred = 5 * N + 1
            rows.append(("revert", slot, o, k, pred)); bad += k != pred
    P("  (kind, slot, offset, first affected sample, model) first rows: %s" % rows[:6])
    check(bad == 0 and len(rows) >= 50, "E2a: %d cases (13 volume / 14 pan x 16 offsets x apply/revert): apply = 64b + o + 1 "
          "(ramp from the step offset), revert = 64b + 1 (block start of the next dispatch, its offset ignored); %d mismatches"
          % (len(rows), bad))
    return {"cases": len(rows), "mismatches": bad, "rows": rows}


def e2b():
    """PlayerUnit attack (5) / volume-index (4) lock on FULL steps: real PPM + PlayerUnit render (cycle-011 rig) vs voice_trigger."""
    import H011_voice_trigger as H11
    import voice_trigger as VT
    P("== E2b (SC3) PlayerUnit lock timing: real dispatcher -> real PPM -> real PlayerUnit render vs models/voice_trigger")
    VT.load_tables(None)
    pr = H11.PlayerRig()
    e = pr.e
    mix = fake_obj(e, "E2bMix", {12: lambda em: em.setr(0, 0)}, size=0x40, nslots=40)
    it = fake_obj(e, "E2bIT", {16: lambda em: em.setr(0, 0), 12: lambda em: em.setr(0, mix)}, size=0x40, nslots=40)
    T = e.malloc(0x284); e.wr(T, b"\0" * 0x284); sdp = e.malloc(0x98)
    e.w32(T + 4, it); e.w32(T + 0x44, pr.ppm); e.w32(T + 0x84, pr.ppm)
    env = dict(H11.ENVS["E0"])
    pr.set_env(env)

    def real(sched, nblk):
        pr.restore()
        fr = []
        for b in range(nblk):
            for off, sd in sched.get(b, []):
                e.wr(sdp, sd); e.call(DISPATCH, T, off, sdp, 0, stack_args=(0, 0))
            f, _ = pr.render(); fr += f
        return fr

    def model(sched, nblk):
        p = VT.Player(dict(env), env.get("start", 0)); fr = []
        for b in range(nblk):
            for off, sd in sched.get(b, []):
                e2 = dict(env)
                a5 = SD.get_field(sd, 5); v4 = SD.get_field(sd, 4)
                if a5 != SD.EMPTY: e2["attack"] = SD.bits_f32(SD.get_float(sd, 5))
                if v4 != SD.EMPTY: e2["volume"] = v4
                p.env = e2                                 # the locked value replaces the track value at this voice start
                p.dispatch(off, struct.unpack_from("<i", sd, 8)[0])
            fr += p.render()
        return fr

    rows = []; bad = 0; badout = 0
    LOCKS = [(5, 381300), (4, 40)]                         # attack norm 0.1818 (index 23), volume index 40
    for slot, val in LOCKS:
        for o in OFFSETS:
            for kind in ("apply", "revert"):
                if kind == "apply":
                    sa = {2: [(o, mk_sd(0, 15, {slot: val}))]}; sb = {2: [(o, mk_sd(0, 15))]}; nb = 5
                else:
                    sa = {1: [(3, mk_sd(0, 15, {slot: val}))], 4: [(o, mk_sd(0, 15))]}
                    sb = {1: [(3, mk_sd(0, 15, {slot: val}))], 4: [(o, mk_sd(0, 15, {slot: val}))]}; nb = 7
                ra, rb = real(sa, nb), real(sb, nb)
                ma, mb = model(sa, nb), model(sb, nb)
                k = VT.first_diff(ra, rb); km = VT.first_diff(ma, mb)
                if H11.bits(ra) != H11.bits(ma) or H11.bits(rb) != H11.bits(mb): badout += 1
                onset = (2 if kind == "apply" else 4) * N + o + 44
                rows.append((kind, slot, o, k, km, onset)); bad += (k != km)
    P("  (kind, slot, offset, first affected sample real, model, onset 64b+o+44) first rows: %s" % rows[:4])
    nonset = sum(1 for x in rows if x[3] == x[5])
    check(bad == 0 and badout == 0 and len(rows) >= 50,
          "E2b: %d cases (attack 5 / volume 4 x 16 offsets x apply/revert): first affected sample real == model in every case, "
          "full output bit-exact (%d output mismatches); first affected sample == voice onset 64b+o+44 in %d/%d"
          % (len(rows), badout, nonset, len(rows)))
    return {"cases": len(rows), "mismatches": bad, "output_mismatches": badout, "at_onset": nonset, "rows": rows}


def e2c():
    """Observation (no model): when does a lock on a PARAM (8) step act on an already sounding voice? Real PPM + PlayerUnit."""
    import H011_voice_trigger as H11
    import voice_trigger as VT
    P("== E2c (SC3, observation) PARAM-step locks on a sounding voice: pitch (0) and release (7)")
    pr = H11.PlayerRig()
    e = pr.e
    mix = fake_obj(e, "E2cMix", {12: lambda em: em.setr(0, 0)}, size=0x40, nslots=40)
    it = fake_obj(e, "E2cIT", {16: lambda em: em.setr(0, 0), 12: lambda em: em.setr(0, mix)}, size=0x40, nslots=40)
    T = e.malloc(0x284); e.wr(T, b"\0" * 0x284); sdp = e.malloc(0x98)
    e.w32(T + 4, it); e.w32(T + 0x44, pr.ppm); e.w32(T + 0x84, pr.ppm)
    pr.set_env(dict(H11.ENVS["E0"]))

    def real(sched, nblk):
        pr.restore(); fr = []
        for b in range(nblk):
            for off, sd in sched.get(b, []):
                e.wr(sdp, sd); e.call(DISPATCH, T, off, sdp, 0, stack_args=(0, 0))
            f, _ = pr.render(); fr += f
        return fr
    rows = []
    for o in (0, 9, 20, 40, 63):
        base = {1: [(0, mk_sd(0, 15))]}
        a = real({**base, 3: [(o, mk_sd(0, 8, {0: 700}))]}, 6); b_ = real(base, 6)
        k = VT.first_diff(a, b_); rows.append(("pitch +700 on PARAM", o, k, None if k is None else (k // N, k % N)))
        rel = {1: [(0, mk_sd(0, 15))], 6: [(10, mk_sd(0, 0))]}
        a = real({**rel, 3: [(o, mk_sd(0, 8, {7: 1500000}))]}, 12); b_ = real(rel, 12)
        k = VT.first_diff(a, b_); rows.append(("release lock on PARAM, RELEASE at (6,10)", o, k, None if k is None else (k // N, k % N)))
    for r_ in rows: P("  %s offset %d: first affected sample %s (block, index) %s" % r_)
    return {"rows": rows}


# ============================================================================================================ E3 end to end
def e3(T_, TS, tempos=(220.0, 180.0), ndisp=32):
    import H003_step_time as H3
    import seq_steps
    P("== E3 (SC4) real Sequencer processBlock -> dispatcher -> E1 receivers of track 0, programmed locks on some steps")
    types = [15, 8, 15, 11, 15, 0, 8, 15, 12, 15, 9, 8, 15, 11, 10, 15]
    LK = {0: {13: 40, 5: 600000, 8: 1500000}, 1: {1: 1000, 0: 300}, 3: {14: -30}, 4: {15: 90, 9: 33},
          6: {0: -700, 6: 900000}, 8: {4: 77, 2: 400}, 11: {7: 1200000}, 13: {13: 120}}
    FXL = {3: {(0, 0): (61, 1048575)}, 7: {(1, 2): (2, 2000000), (0, 5): (10, 500000)}, 12: {(0, 1): (62, 300000)}}
    res = {}; allok = True; total = 0

    def program(rig, pat_types, locks, fxl):
        sds = {}
        for i in range(16):
            sd = bytearray(mk_sd(0, pat_types[i], locks.get(i), fxl.get(i))); struct.pack_into("<i", sd, 4, i)
            rig.e.wr(rig.arr[0] + 0x98 * i, bytes(sd)); sds[i] = bytes(sd)
        return sds

    def build(tempo):
        pat = {(0, i): (i, types[i], seq_steps.EMPTY_LOCK) for i in range(16)}
        rig = H3.StepRig(tempo=tempo, steps=16, pattern=pat)
        lr = LockRig(rig.e)
        Tq = rig.e.u32(rig.this + 0x1d0)
        r = random.Random(int(tempo * 10))
        fx, R = rnd_fixture(r, lr, 0, T_, TS)
        fx["muted"] = False; fx["pb"]["bLoop"] = 0
        R["ppm"][0x2ba] = 0
        lr.setup(fx, R, 0, T=Tq, zero=False)
        M = LP.Track({k: bytearray(v) for k, v in R.items()}, fx)
        disp = []
        # StepRig already hooks the dispatcher entry; replace its callback (emu keeps one callback per address)
        rig.e.watch[DISPATCH] = lambda em: disp.append((rig.blk, s32(em.r(1)), em.rd(em.r(2), 0x98),
                                                        em.u32(em.uc.reg_read(UA.UC_ARM_REG_SP)),
                                                        em.u32(em.uc.reg_read(UA.UC_ARM_REG_SP) + 4)))
        return rig, lr, M, pat, disp, fx

    for tempo in tempos:
        rig, lr, M, pat, disp, fx = build(tempo)
        sds = program(rig, types, LK, FXL)
        model = seq_steps.SeqStepsModel(tempo=tempo, steps=16, pattern=pat)
        b = 0; mism = 0; evs = []; stk_seen = set(); hist = []
        while len(disp) < ndisp and b < 20000:
            if b == 8: rig.start(); model.start()
            rig.block()
            _, _, ev = model.block()
            for (t, stp, typ, off, d, raw) in ev:
                if t == 0:
                    evs.append((b, off, typ)); M.dispatch(sds[stp], off, (0, 0))
            go = lr.block(0); mo = M.block(); hist.append(mo)
            gs = lr.state(); ms = {k: bytes(v) for k, v in M.R.items() if k in gs}
            if go != mo or gs != ms: mism += 1
            b += 1
        for x in disp: stk_seen.add((x[3], x[4]))
        same_ev = [(x[0], x[1], struct.unpack_from("<i", x[2], 8)[0]) for x in disp] == evs
        ok = same_ev and mism == 0 and stk_seen <= {(0, 0)}
        allok &= ok; total += len(disp)
        eff = LP.effective(hist)
        vols = [row.get("tu.vol") for row in eff]
        P("  tempo %.1f: %d blocks, %d dispatches; dispatch list == seq_steps: %s; stack arg %s; blocks with any receiver/consumer "
          "mismatch: %d; distinct TrackUnit volumes used: %s" % (tempo, b, len(disp), same_ev, stk_seen, mism, sorted(set(vols) - {None})))
        res["%.1f" % tempo] = {"blocks": b, "dispatches": len(disp), "same_events": same_ev, "mismatch_blocks": mism,
                               "first_dispatches": [(x[0], x[1], struct.unpack_from("<i", x[2], 8)[0]) for x in disp[:8]]}
    check(allok and total >= 50, "E3: %d dispatched steps at %d tempos through the real Sequencer: dispatch list == seq_steps and every "
          "receiver byte / consumer call per block == lock_persist" % (total, len(tempos)))

    # ---- transport stop -> start and pattern switch after a locked step (220 BPM)
    def transport_run(kind):
        rig, lr, M, pat, disp, fx = build(220.0)
        tps = [15, 15, 8, 15] + [15] * 12
        sds = program(rig, tps, {2: {13: 30, 1: 777, 14: 25}, 0: {}}, {2: {(0, 0): (61, 1500000)}})
        if kind == "switch":
            sdsB = {i: mk_sd(0, 15) for i in range(16)}
        b = 0; seen = 0; mism = 0; marks = {}; nd_model = 0
        while b < 4000:
            if b == 8: rig.start()
            rig.block()
            while nd_model < len(disp):                       # feed the model the observed dispatches (timing laws: F014/F046/F047)
                x = disp[nd_model]; nd_model += 1
                M.dispatch(x[2], x[1], (0, 0))
                if kind == "switch" and "switched" in marks and "first_after" not in marks: marks["first_after"] = (b, x[1], struct.unpack_from("<i", x[2], 4)[0])
                if kind == "stop" and "started" in marks and "first_after" not in marks: marks["first_after"] = (b, x[1], struct.unpack_from("<i", x[2], 4)[0])
            go = lr.block(0); mo = M.block()
            gs = lr.state(); ms = {k: bytes(v) for k, v in M.R.items() if k in gs}
            if go != mo or gs != ms: mism += 1
            if "first_after" in marks and b == marks["first_after"][0] and "after_obs" not in marks:
                marks["after_obs"] = {"start_arg": [a_ for nm_, a_ in go["ppm"] if nm_ == "start"], "vol": go["mix"][1][1:],
                                      "fx0_s29": go["fx"][0][:1], "lfo": go["lfo"]}
            if "locked" not in marks and any(struct.unpack_from("<i", x[2], 4)[0] == 2 for x in disp):
                marks["locked"] = b; marks["state_after_lock"] = None
            if "locked" in marks and b == marks["locked"] + 3 and "acted" not in marks:
                marks["acted"] = b
                marks["vol_before"] = go["mix"][1][1]; marks["ppm_start_flag"] = gs["ppm"][0x34]
                marks["state_before"] = gs
                if kind == "stop":
                    rig.e.vcall(rig.this + 0x8c, 5, 0); marks["stopped"] = b
                else:
                    for i in range(16): rig.e.wr(rig.arr[0] + 0x98 * i, sdsB[i])
                    rig.e.call(0x196340, rig.this, 0, 1); marks["switched"] = b
            if kind == "stop" and "stopped" in marks and b == marks["stopped"] + 20 and "started" not in marks:
                marks["state_stopped"] = gs; marks["vol_stopped"] = go["mix"][1][1]
                rig.start(); marks["started"] = b
            if "first_after" in marks and b > marks["first_after"][0] + 2: break
            b += 1
        sb = marks.get("state_stopped" if kind == "stop" else "state_before")
        return marks, mism, b

    out = {}
    for kind in ("stop", "switch"):
        marks, mism, b = transport_run(kind)
        sb = marks.get("state_before"); ss = marks.get("state_stopped")
        info = {"mismatch_blocks": mism, "locked_block": marks.get("locked"), "action_block": marks.get("acted"),
                "first_dispatch_after": marks.get("first_after"), "vol_before": marks.get("vol_before"),
                "vol_while_stopped": marks.get("vol_stopped"), "ppm_start_flag_before": marks.get("ppm_start_flag"),
                "first_block_after": marks.get("after_obs")}
        if kind == "stop" and sb and ss:
            info["receiver_bytes_changed_by_stop"] = sorted(k for k in sb if sb[k] != ss[k])
        out[kind] = info
        P("  %s: %s" % (kind, json.dumps(info, default=str)))
    ok2 = all(v["mismatch_blocks"] == 0 and v["first_dispatch_after"] for v in out.values())
    check(ok2, "E3 transport: stop -> 20 stopped blocks -> start, and a pattern switch, after a locked step: every block equal to the "
          "model fed with the observed dispatches (no receiver call besides those dispatches)")
    res["transport"] = out
    return res


# ============================================================================================================ E4 (round 2)
LOCK_TYPES = [15, 8, 11, 12, 9, 0, 10]
FREE_TYPES = [15, 8, 11, 12, 0]


def clean_fixture(r, rig, ttrack, T, TS, lfo_mode=1):
    """rnd_fixture with every lock flag cleared, not muted, both FX processors with a pending effect (s48 = 0), LFO trigger mode
    lfo_mode (+0xc4; 1 = never retrigger, 0 = retrigger at o + 44 on FULL), trigger-on +0xc8 = 0, PPM start data 10."""
    fx, R = rnd_fixture(r, rig, ttrack, T, TS)
    fx["muted"] = False; fx["ptype"] = [0, 0]
    fx["pb"].update(startSample=10, bLoop=0, bReverse=0, lengthSample=44100)
    for k in ("tu_pan", "tu_vol", "tu_send"): R[k][0] = 0; struct.pack_into("<i", R[k], 0x10, 0)
    for u in (0, 1): R["fx%d" % u][0x80:0x87] = b"\0" * 7
    L = R["lfo"]; L[0x110] = L[0x111] = L[0x118] = L[0x120] = 0
    struct.pack_into("<ii", L, 0xc4, lfo_mode, 0)
    L[0xd0:0xf0] = L[0xb0:0xd0]; L[0xf0:0x110] = L[0xb0:0xd0]
    for o in (0x34, 0x3c, 0x44, 0x4c, 0x54, 0x5c, 0x64, 0x6c): R["ppm"][o] = 0
    R["ppm"][0x2ba] = 0; struct.pack_into("<i", R["ppm"], 0x74, 3000000)
    R["mtof"][0x90] = R["mtof"][0x91] = 0
    return fx, R


def mk_midi(t, typ, locks):
    """MIDI-track step: locks {slot: value}; slots 8/9 keep idx 8/9 (LFO), others carry ordinal 0x80 + slot."""
    b = bytearray(mk_sd(t, typ))
    for s, v in locks.items(): SD.wr32(b, SD.slot_off(s), SD.pack(s if s in (8, 9) else 0x80 + s, v, 0))
    return bytes(b)


def e4_cases(r, T, TS, n_rand=200):
    """Same-block and pending-window cases for every family (critic round-1 objection 1). Each case: (name, ttrack, lfo_mode,
    schedule {block: [(offset, sd, locks-dict)]}, nblk). Locks dict keys: TU 13/14/15, PPM 1 (start) / 0 (pitch), LFO 8/9,
    ('fx', u, k), MIDI ('m', slot)."""
    rows = {k: [f for f in range(72) if T[f] == k and TS[f] >= 0] for k in range(6)}   # the manager stores at sub TS[f] (s56)
    cases = []

    def lockset(kind, r):
        if kind == "A":   # TU volume + pan, PPM start + pitch, LFO speed, FX unit 0 sub 0 and unit 1 sub 3
            return {13: r.randint(-20, 150), 14: r.randint(-80, 80), 1: 777, 0: r.choice([300, -700]), 8: r.randint(900000, 2000000),
                    ("fx", 0, 0): (r.choice(rows[0]), r.randint(1000, 2000000)), ("fx", 1, 3): (r.choice(rows[3]), r.randint(1000, 2000000))}
        return {14: r.randint(-80, 80), 15: r.randint(-20, 150), 9: r.randint(1, 120), 3: 50000,
                ("fx", 0, 1): (r.choice(rows[1]), r.randint(1000, 2000000)), ("fx", 1, 3): (r.choice(rows[3]), r.randint(1000, 2000000))}

    def sd_of(typ, lk):
        b = bytearray(mk_sd(0, typ, {k: v for k, v in lk.items() if isinstance(k, int)}))
        for k, v in lk.items():
            if isinstance(k, tuple): SD.wr32(b, SD.slot_off(23 + 6 * k[1] + k[2]), SD.pack(v[0], v[1], 0))
        return bytes(b)
    pairs = [(lt, ut) for lt in LOCK_TYPES for ut in FREE_TYPES]
    for i in range(n_rand):
        lt, ut = pairs[i % len(pairs)]
        pat = ["LU", "UL", "LL", "LUU"][(i // len(pairs)) % 4]
        o1 = r.randint(0, 40); o2 = r.randint(o1 + 1, 63); o3 = r.randint(0, 63)
        L1 = lockset("A", r); L2 = lockset("B", r)
        if pat == "LU": b0 = [(o1, sd_of(lt, L1), L1), (o2, sd_of(ut, {}), {})]
        elif pat == "UL": b0 = [(o1, sd_of(ut, {}), {}), (o2, sd_of(lt, L1), L1)]
        elif pat == "LL": b0 = [(o1, sd_of(lt, L1), L1), (o2, sd_of(r.choice(LOCK_TYPES), L2), L2)]
        else: b0 = [(o1, sd_of(lt, L1), L1), (o2, sd_of(ut, {}), {}), (o2, sd_of(r.choice(FREE_TYPES), {}), {})]
        sched = {0: b0, 2: [(o3, sd_of(r.choice(FREE_TYPES), {}), {})], 4: [(r.randint(0, 63), sd_of(15, {}), {})]}
        cases.append(("sample/%s/%d-%d" % (pat, lt, ut), 0, 1, sched, 6))
    # LFO lock deferred past the block end (mode 0, FULL at o >= 20 -> +0x114 = o + 44 >= 64), unlocked dispatch before the switch
    for i in range(24):
        o1 = r.randint(20, 63); L1 = lockset("A", r)
        nxt = (o1 + 44) - 64
        o2 = r.randint(0, 63)
        same = i % 2 == 0          # unlocked dispatch in the same block as the lock, or in the next block (still pending)
        sched = {0: [(o1, sd_of(15, L1), L1)] + ([(r.randint(o1, 63), sd_of(r.choice([8, 11, 0]), {}), {})] if same else []),
                 1: [] if same else [(o2, sd_of(r.choice([8, 11, 0]), {}), {})], 3: [(5, sd_of(8, {}), {})]}
        cases.append(("lfo-deferred/%s/o=%d" % ("same" if same else "next", o1), 0, 0, sched, 5))
    # MIDI tracks: note / velocity / CC ordinals and LFO 8 on a non-FULL step, then unlocked steps in the same block
    for i in range(60):
        lt = r.choice([8, 11, 0, 9, 10, 12, 15]); ut = r.choice([8, 11, 0, 12, 15])
        lk = {0: r.randint(0, 127), 4: r.randint(1, 127), 13: r.randint(0, 127), 8: r.randint(900000, 2000000)}
        o1 = r.randint(0, 40); o2 = r.randint(o1 + 1, 63)
        sched = {0: [(o1, mk_midi(0, lt, lk), {("m", s): v for s, v in lk.items()}), (o2, mk_midi(0, ut, {}), {})],
                 2: [(r.randint(0, 63), mk_midi(0, r.choice([8, 0, 11]), {}), {})], 3: [(10, mk_midi(0, 15, {}), {})]}
        cases.append(("midi/LU/%d-%d" % (lt, ut), 2, 1, sched, 5))
    return cases


def e4_rules(case, fx, R0, trace, variant=None, cnt=None):
    """Check the round-2 prose rules on the REAL observations (independent of models/lock_persist). Returns a list of failures.
    trace: [("d", side, state) | ("b", obs, state)] in order; R0 initial bytes."""
    name, ttrack, mode, sched, nblk = case
    fails = []; cnt = cnt if cnt is not None else collections.Counter()
    base_vol = s32(struct.unpack_from("<I", R0["tu_vol"], 4)[0]); base_pan = s32(struct.unpack_from("<I", R0["tu_pan"], 4)[0])
    d_speed = struct.unpack_from("<I", R0["lfo"], 0xd0)[0]; d_depth = struct.unpack_from("<I", R0["lfo"], 0xd4)[0]
    ed = fx["ed"]
    # prose-rule state
    tu = {13: [False, 0, 0], 14: [False, 0, 0]}          # useAlt, alt, offset
    lfo = {"lock": {}, "pend": False, "rev": False}
    fxs = {(u, k): None for u in (0, 1) for k in range(6)}; fx_armed = False
    ppm_start = None; last_type = None
    midi_pending = False
    ti = 0
    for b in range(nblk):
        for off, sd, lk in sched.get(b, []):
            typ = struct.unpack_from("<i", sd, 8)[0]
            kind, side, st = trace[ti]; ti += 1
            # TU: every dispatch clears useAlt, a lock sets alt + offset (offset survives a later unlocked dispatch in the block)
            for k in (13, 14):
                if variant == "TU lock survives a later unlocked dispatch": tu[k][0] = tu[k][0] or k in lk
                else: tu[k][0] = k in lk
                if k in lk:                                   # value law F037: clamped to the struct's range +0x1c/+0x20
                    lo, hi = struct.unpack_from("<ii", R0["tu_vol" if k == 13 else "tu_pan"], 0x1c)
                    tu[k][1] = min(max(lk[k], lo), hi); tu[k][2] = off
            # LFO: a lock makes the switch target the lock block; an unlocked dispatch only requests a revert if no lock is pending
            if 8 in lk or 9 in lk or ("m", 8) in lk:
                lfo["pend"] = True; lfo["rev"] = False
                if 8 in lk or ("m", 8) in lk: lfo["lock"]["speed"] = True
                if 9 in lk: lfo["lock"]["depth"] = lk[9]
            elif not lfo["pend"] or variant == "round-1 rule: any unlocked dispatch reverts LFO/FX":
                lfo["rev"] = True; lfo["pend"] = False; lfo["lock"] = {}
            if variant == "round-1 rule: any unlocked dispatch reverts LFO/FX" and not any(isinstance(k, tuple) and k[0] == "fx" for k in lk):
                for kk in fxs: fxs[kk] = None
            # FX: locks are stored (latest per sub) and every dispatch arms the next s10
            for kk, v in lk.items():                      # dispatcher value from slot 23+6u+T[f], manager sub = TS[f]
                if isinstance(kk, tuple) and kk[0] == "fx": fxs[(kk[1], fx["TS"][v[0]])] = v[1]
            fx_armed = True
            # PPM start: stored until a voice-start (15/12) or RELEASE (0) apply; the apply uses the LAST dispatch's type
            if 1 in lk: ppm_start = 777
            last_type = typ
            # MIDI: flags accumulate until a FULL consumes them (locks are stored before the trigger)
            if ttrack == 2:
                if any(isinstance(k, tuple) and k[0] == "m" and k[1] != 8 for k in lk): midi_pending = True
                if typ == 15: midi_pending = False
                got = bool(st["mtof"][0x90] or st["mtof"][0x91]); cnt["midi flag checks"] += 1
                if got != midi_pending: fails.append(("midi flags", b, off, typ, got, midi_pending))
        kind, obs, st = trace[ti]; ti += 1
        # ---- LFO switch: target block lock (speed != data) iff a lock is pending
        sw = [c for c in obs["lfo"] if c[0] in ("params", "retrig")]
        if len(sw) == 2:
            is_lock = sw[1][1] != d_speed or (sw[1][2] != d_depth)
            want = lfo["pend"]; cnt["lfo switch checks (lock)" if want else "lfo switch checks (data)"] += 1
            if is_lock != want: fails.append(("lfo target", b, is_lock, want))
            if want and "depth" in lfo["lock"] and sw[1][2] != lfo["lock"]["depth"]: fails.append(("lfo depth accumulate", b))
            if want and lfo["lock"].get("speed") and sw[1][1] == d_speed: fails.append(("lfo speed accumulate", b))
            lfo = {"lock": {}, "pend": False, "rev": False}
        elif len(sw) == 1 and (lfo["pend"] or lfo["rev"]):
            if not any(c[0] == "render" and c[2] == N for c in obs["lfo"]): fails.append(("lfo no switch", b))
        if ttrack == 2: continue
        # ---- TU: value (alt if the LAST dispatch locked it) with the offset of the last locked dispatch of the block
        for k, nm, basev in ((13, "vol", base_vol), (14, "pan", base_pan)):
            got = [x for x in obs["mix"] if x[0] == nm][0]
            want = (nm, tu[k][1] if tu[k][0] else basev, tu[k][2])
            if got != want: fails.append(("tu", b, got, want))
            cnt["tu checks (alt)" if tu[k][0] else "tu checks (base)"] += 1
            tu[k][2] = 0
        # ---- FX: an armed block sends all 6 subs: lock (latest since the last send) or EffectData
        for u in (0, 1):
            got = obs["fx"][u]
            if not fx_armed:
                if got: fails.append(("fx sent unarmed", b, u))
                continue
            for _, k, v in got:
                lv = fxs[(u, k)]; cnt["fx sub checks (lock)" if lv is not None else "fx sub checks (EffectData)"] += 1
                if lv is None and v != ed[u][k]: fails.append(("fx not EffectData", b, u, k))
                if lv is not None and v == ed[u][k]: fails.append(("fx lock lost", b, u, k))
            for k in range(6): fxs[(u, k)] = None
        fx_armed = False
        # ---- PPM: a voice-start apply uses the carried start lock
        starts = [a for nm_, a in obs["ppm"] if nm_ == "start"]
        if obs["ppm"] and last_type is not None:
            if last_type in (15, 12):
                if not starts: fails.append(("ppm no start on voice apply", b, last_type))
                elif (starts[0] == 777) != (ppm_start == 777): fails.append(("ppm start", b, starts[0], ppm_start))
                cnt["ppm voice-start checks (carried lock)" if ppm_start == 777 else "ppm voice-start checks (data)"] += 1
                ppm_start = None
            elif last_type == 0:
                ppm_start = None
            last_type = None
    return fails


ALT_E4 = ("round-1 rule: any unlocked dispatch reverts LFO/FX", "TU lock survives a later unlocked dispatch")


def e4(T, TS, seed=1212, n_rand=200):
    P("== E4 (round 2, objection 1) same-block lock-then-unlocked / pending-window cases, every family: real vs model + prose rules")
    rig = LockRig(); r = random.Random(seed)
    cases = e4_cases(r, T, TS, n_rand)
    traces = []; rule_fail = []; per = collections.Counter(); census = collections.Counter(); rcnt = collections.Counter()
    alt_fail = collections.Counter()
    for ci, case in enumerate(cases):
        name, ttrack, mode, sched, nblk = case
        fx, R = clean_fixture(r, rig, ttrack, T, TS, mode)
        rig.setup(fx, R, 0)
        steps = []; tr = []
        for b in range(nblk):
            for off, sd, lk in sched.get(b, []):
                side = rig.dispatch(sd, off, (0, 0)); st = rig.state()
                steps.append(("d", sd, off, (0, 0), side, shash(st), None)); tr.append(("d", side, st))
            go = rig.block(ttrack); st = rig.state()
            steps.append(("b", go, shash(st), None)); tr.append(("b", go, st))
        traces.append((ttrack, fx, {k: bytes(v) for k, v in R.items()}, steps))
        f = e4_rules(case, fx, R, tr, cnt=rcnt)
        for vn in ALT_E4: alt_fail[vn] += bool(e4_rules(case, fx, R, tr, variant=vn))
        per[name.split("/")[0] + "/" + name.split("/")[1]] += 1
        if f: rule_fail.append((name, f[:3]))
        # census of the within-block outcomes on the real observations
        if name.startswith("sample/LU"):
            go0 = tr[len(sched[0])][1]
            vol = [x for x in go0["mix"] if x[0] == "vol"][0]
            census["LU: TU lock lost in its block (base value, lock offset kept)"] += vol[2] == sched[0][0][0]
            sub = fx["TS"][sched[0][0][2][("fx", 0, 0)][0]]
            census["LU: FX lock sent in its block"] += any(v != fx["ed"][0][sub] for _, k, v in go0["fx"][0] if k == sub)
            sw = [c for c in go0["lfo"] if c[0] == "render" and c[1] == 0 and c[2] < N]
            census["LU: LFO switch at the unlocked dispatch's offset o2"] += bool(sw and sw[0][2] == sched[0][1][0])
    nbad, bad, dig = replay(traces)
    nd = sum(1 for t_ in traces for s_ in t_[3] if s_[0] == "d"); nb = sum(1 for t_ in traces for s_ in t_[3] if s_[0] == "b")
    P("  cases per pattern %s; %d dispatches, %d blocks" % (dict(sorted(per.items())), nd, nb))
    P("  real-observation census: %s" % dict(census))
    if bad: P("  first model mismatches: %s" % json.dumps(bad[:2], default=str)[:2000])
    if rule_fail: P("  first prose-rule failures: %s" % rule_fail[:4])
    P("  prose-rule checks made: %s" % dict(sorted(rcnt.items())))
    for vn in ALT_E4:
        check(alt_fail[vn] > 0, "E4 alternative '%s' fails on %d of %d cases" % (vn, alt_fail[vn], len(cases)))
    check(nbad == 0, "E4: %d cases (%d dispatches, %d blocks): every receiver byte and consumer call == models/lock_persist; "
          "%d mismatching cases" % (len(cases), nd, nb, nbad))
    check(not rule_fail, "E4: the restated per-family prose rules (TU last-dispatch-wins with the lock offset kept; LFO/FX/PPM/MIDI "
          "accumulate until consumed) hold on the real observations in every case; %d cases fail" % len(rule_fail))
    nlu = per.get("sample/LU", 0)
    return {"cases": len(cases), "dispatches": nd, "blocks": nb, "mismatching_cases": nbad, "first": bad[:2], "digest": dig,
            "rule_failures": rule_fail[:10], "n_rule_fail": len(rule_fail), "per_pattern": dict(per), "census": dict(census),
            "n_LU": nlu, "rule_checks": dict(rcnt), "alternatives": dict(alt_fail)}


# ============================================================================================================ E5 (round 2)
def e5():
    """Objection 2: the real Sequencer stop 0x198558 with the real PPM + real PlayerUnit wired in (ITrack vt+0xc -> PPM+0xc, the
    IPlayer sub-object, as TrackUnit_setPlayer 0x1c9834 stores it, called from 0x1bb65c with r1 = PPM + 0xc)."""
    import H003_step_time as H3
    import H011_voice_trigger as H11
    P("== E5 (round 2, objection 2) stop -> start with the real PPM / PlayerUnit behind the real Sequencer stop")
    res = {}
    # ---- static: which PPM function the stop reaches (corrects the round-1 S1 label "PPM slot 13 0x1571a8")
    im = sp16img.Image(); Rt = rtti.Rtti(im)
    A = {0x1ce864: "sub r0, r0, #0x80", 0x1ce86c: "ldr r0, [r0, #0xc8]",          # TrackUnit ITrack slot 3: return TU+0xc8
         0x1c9834: "str r1, [r0, #0xc8]", 0x1c983c: "str r2, [r0, #0xd8]",          # TrackUnit_setPlayer(IPlayer*, IAmplifier*, ..)
         0x1bb644: "add r1, r5, #0x14", 0x1bb648: "bl #0x33d900", 0x1bb64c: "add r1, r5, #0xc", 0x1bb650: "add r2, r5, #0x10",
         0x1bb65c: "bl #0x1c9834",                                                  # caller: r1 = PPM + 0xc (IPlayer sub-object)
         0x156adc: "sub r0, r0, #0xc", 0x156ae4: "ldr r0, [r0, #0x28]", 0x156ae8: "mov r2, #0", 0x156aec: "b #0x16392c",
         0x16393c: "str r2, [r0, #0x1a4]", 0x163954: "str r1, [r0, #0x1ac]",        # PlayerUnit release/stop: mode + offset only
         0x1571f0: "strb r3, [r6, #0x2ba]", 0x1601fc: "strbeq sl, [r7, #0x2ba]", 0x160880: "str r2, [r7, #0x7c]"}
    bad = [(hex(k), v, ins_at(im, k)) for k, v in A.items() if ins_at(im, k) != v]
    ppm_ti = [a_ for a_, t in Rt.ti.items() if t["name"] == "22PlayerParameterManager"][0]
    grp = {g[2]: Rt.slots(g[3]) for g in Rt.groups if g[1] == ppm_ti}
    tu_ti = [a_ for a_, t in Rt.ti.items() if t["name"] == "9TrackUnit"][0]
    tu_itrack = [Rt.slots(g[3]) for g in Rt.groups if g[1] == tu_ti and g[2] == -0x80][0]
    lit = lambda a_: im.cstr(im.u32(a_), 60)
    st = {"IPlayer(-0xc) s12/s13": (hex(grp[-0xc][12]), hex(grp[-0xc][13])), "primary s13": hex(grp[0][13]),
          "ProjectDataObserver(-0x14) s4": hex(grp[-0x14][4]), "TrackUnit ITrack s3": hex(tu_itrack[3]),
          "log 0x1571a8 busy branch": lit(0x157344), "log 0x15ff74 state-3 branch": lit(0x160b80)}
    res["static"] = {"assertions": len(A), "bad": bad, **st}
    P("  static: %s" % json.dumps(res["static"], default=str))
    check(not bad and grp[-0xc][13] == 0x156adc and grp[-0xc][12] == 0x156af0 and grp[-0x14][4] == 0x1571a0
          and tu_itrack[3] == 0x1ce864 and "onProjectDataReplaced" in st["log 0x1571a8 busy branch"]
          and "onLoadComplete" in st["log 0x15ff74 state-3 branch"],
          "E5 static (%d assertions): stop -> ITrack vt+0xc = TrackUnit+0xc8 = PPM+0xc (IPlayer, set by 0x1c9834 from 0x1bb65c) -> "
          "IPlayer slot 13 0x156adc -> PlayerUnit 0x16392c(0, 0); 0x1571a8 is ProjectDataObserver slot 4 "
          "(onProjectDataReplaced), 0x15ff74 is onLoadComplete" % len(A))
    for kind in ("stop", "nostop"):
        types = [15, 15, 8, 15] + [15] * 12
        pat = {(0, i): (i, types[i], 0) for i in range(16)}
        import seq_steps
        pat = {(0, i): (i, types[i], seq_steps.EMPTY_LOCK) for i in range(16)}
        rig = H3.StepRig(tempo=220.0, steps=16, pattern=pat)
        e = rig.e
        pr = H11.PlayerRig(e=e)
        pr.set_env(dict(H11.ENVS["E0"], start=10))
        hits = collections.Counter()
        for a, nm in ((0x16392c, "PU_release_stop 0x16392c"), (0x156adc, "PPM IPlayer s13 0x156adc"), (0x1571a8, "PPM onProjectDataReplaced 0x1571a8"),
                      (0x15ff74, "PPM onLoadComplete 0x15ff74"), (0x160840, "PPM lock reset 0x160840")):
            prev = e.watch.get(a)
            def cb(em, nm=nm, prev=prev):
                hits[nm] += 1
                if prev: prev(em)
            if prev: e.watch[a] = cb
            else: e.add_watch(a, cb)
        starts = []
        e.add_watch(0x16556c, lambda em: starts.append((pr.blk, s32(em.r(1)))))     # PlayerUnit setStart (PL.SETTERS)
        mix = fake_obj(e, "E5Mix", {12: lambda em: em.setr(0, 0)}, size=0x40, nslots=40)
        it = fake_obj(e, "E5IT", {16: lambda em: em.setr(0, 0), 12: lambda em: em.setr(0, mix), 3: lambda em: em.setr(0, pr.ppm + 0xc)},
                      size=0x40, nslots=40)
        Tq = e.u32(rig.this + 0x1d0)
        e.w32(Tq + 4, it); e.w32(Tq + 0x44, pr.ppm); e.w32(Tq + 0x84, pr.ppm)
        e.w32(rig.this + 0x1d4, it)                      # the stop walks Sequencer+0x1d4 (F001), the dispatcher [+0x1d0]+4
        sds = {}
        for i in range(16):
            sd = bytearray(mk_sd(0, types[i], {1: 777, 4: 60} if i == 2 else None)); struct.pack_into("<i", sd, 4, i)
            e.wr(rig.arr[0] + 0x98 * i, bytes(sd))
        disp = []
        e.watch[DISPATCH] = lambda em: disp.append((rig.blk, s32(em.r(1)), struct.unpack_from("<i", em.rd(em.r(2), 12), 4)[0]))
        LOCKF = list(range(0x30, 0x70)) + [0x2ba, 0x2bb, 0x7c]
        marks = {}; b = 0; nd0 = 0
        while b < 1200:
            if b == 8: rig.start()
            rig.block()
            for x in disp[nd0:]:
                marks.setdefault("disp", []).append(x)
            nd0 = len(disp)
            pr.render()
            if "lock_blk" not in marks and any(x[2] == 2 for x in disp): marks["lock_blk"] = b
            if kind == "stop" and "lock_blk" in marks and b == marks["lock_blk"] + 3 and "stop_blk" not in marks:
                marks["ppm_before"] = bytes(e.rd(pr.ppm, 0x2d8)); marks["stop_blk"] = b
                n0 = len(pr.vstarts)
                e.vcall(rig.this + 0x8c, 5, 0)          # Sequencer transport slot 5 = stop 0x198558 (F004)
                marks["pu_1a4"] = e.u32(pr.pu + 0x1a4)
            if kind == "stop" and "stop_blk" in marks and b == marks["stop_blk"] + 20 and "start_blk" not in marks:
                marks["ppm_stopped"] = bytes(e.rd(pr.ppm, 0x2d8)); marks["start_blk"] = b
                rig.start()
            after = marks.get("start_blk", marks.get("lock_blk", 10 ** 9) if kind == "nostop" else 10 ** 9)
            if len([x for x in disp if x[0] > after]) >= 1 and b > [x for x in disp if x[0] > after][0][0] + 2: break
            b += 1
        info = {"lock_block": marks.get("lock_blk"), "voice_onsets_(block,index)": pr.vstarts[:8], "setStart_(block,arg)": starts[:8],
                "hits": dict(hits)}
        if kind == "stop":
            pb_, ps_ = marks["ppm_before"], marks["ppm_stopped"]
            info["ppm_lock_bytes_changed_by_stop"] = [hex(o) for o in LOCKF if pb_[o] != ps_[o]]
            info["ppm_any_bytes_changed"] = [hex(o) for o in range(0x2d8) if pb_[o] != ps_[o]][:12]
            info["start_flag_0x34_before_after"] = (pb_[0x34], ps_[0x34])
            info["start_value_0x30"] = (struct.unpack_from("<i", pb_, 0x30)[0], struct.unpack_from("<i", ps_, 0x30)[0])
            info["busy_2ba"] = (pb_[0x2ba], ps_[0x2ba]); info["pu_1a4_after_stop"] = marks["pu_1a4"]
            info["stop_block"] = marks["stop_blk"]; info["start_block"] = marks["start_blk"]
            first_after = [x for x in disp if x[0] > marks["start_blk"]][:1]
            info["first_dispatch_after_start"] = first_after
            info["voice_start_after_restart"] = [v for v in starts if v[0] > marks["start_blk"]][:1]
        else:
            info["voice_start_after_lock"] = [v for v in starts if v[0] > marks["lock_blk"]][:1]
        res[kind] = info
        P("  %s: %s" % (kind, json.dumps(info, default=str)))
    # transport listeners at Sequencer+0x90 are not wired in this rig: the PPM is not one (RTTI), so they cannot store into it
    im = sp16img.Image(); Rt = rtti.Rtti(im)
    lti = [a for a, t in Rt.ti.items() if t["name"] == "N19ISequencerTransport8ListenerE"]
    ppm_ti = [a for a, t in Rt.ti.items() if t["name"] == "22PlayerParameterManager"]
    clos = Rt.closure(lti[0]) if lti else {}
    res["transport_listener_classes"] = sorted(Rt.name(a) for a in clos)
    res["ppm_is_transport_listener"] = bool(ppm_ti and ppm_ti[0] in clos)
    P("  ISequencerTransport::Listener implementers (RTTI closure): %s; PPM among them: %s"
      % (res["transport_listener_classes"], res["ppm_is_transport_listener"]))
    s = res["stop"]
    ok = (bool(lti) and not res["ppm_is_transport_listener"] and s["ppm_lock_bytes_changed_by_stop"] == [] and s["hits"].get("PU_release_stop 0x16392c", 0) >= 1
          and s["hits"].get("PPM IPlayer s13 0x156adc", 0) >= 1 and not s["hits"].get("PPM onProjectDataReplaced 0x1571a8")
          and not s["hits"].get("PPM onLoadComplete 0x15ff74") and s["voice_start_after_restart"]
          and s["voice_start_after_restart"][0][1] == 777 and res["nostop"]["voice_start_after_lock"][0][1] == 777)
    check(ok, "E5: real stop 0x198558 -> ITrack vt+0xc -> PPM IPlayer s13 0x156adc -> PlayerUnit 0x16392c(0, 0); PPM lock fields "
          "+0x30..+0x6f, +0x7c, +0x2ba/+0x2bb unchanged over stop + 20 blocks; onProjectDataReplaced / onLoadComplete never run; the "
          "first FULL after start starts its voice at the carried start lock 777 (as without the stop)")
    return res


def e6(T, TS):
    """Objection 3: scene switch. LFO listener slot 3 (vt+0xc) 0x131590 emulated on the LockRig LFO after locked steps; the
    PPM / TrackUnit / FX scene handlers are checked statically for stores to their lock fields."""
    P("== E6 (round 2, objection 3) scene switch after locked steps")
    rig = LockRig(); r = random.Random(66); res = {"lfo": []}
    e = rig.e
    reload = []                                       # 0x135370 = reload of the data block +0xd0 from the (new) scene's LfoData
    stub(e, 0x135370, reload, "lfo_reload_data", (1, 2))   # (switchable +0x154); stand-in: keeps the old +0xd0, records the call
    for case in ("active", "pending", "same-scene"):
        fx, R = clean_fixture(r, rig, 0, T, TS, 1)
        rig.setup(fx, R, 0)
        lk = mk_sd(0, 15, {8: 1500000, 9: 33})
        d_speed = struct.unpack_from("<I", R["lfo"], 0xd0)[0]
        rig.dispatch(lk, 10, (0, 0))
        if case != "pending": rig.block(0)          # lock switched in (active) before the switch
        L0 = bytes(e.rd(rig.lfo, 0x188))
        old, new = (0, 1) if case != "same-scene" else (0, 0)
        # broadcast 0x18bc6c..0x18bc9c: vt+0xc(listener, old, r2, new, [sp] = r6, [sp+4] = sb); listener = LFO + 4 (thunk sub #4)
        e.call(0x131590, rig.lfo + 4, old, 0, new, stack_args=(0, 37))
        L1 = bytes(e.rd(rig.lfo, 0x188))
        ch = {hex(o): (L0[o], L1[o]) for o in (0x110, 0x111, 0x114, 0x158, 0x168) if L0[o] != L1[o]}
        reload.clear(); obs = [rig.block(0) for _ in range(3)]
        L2 = bytes(e.rd(rig.lfo, 0x188))
        sw = [[c for c in o["lfo"] if c[0] in ("params", "retrig")] for o in obs]
        speed_after = [s[-1][1] for s in sw if s]
        row = {"case": case, "bytes_changed_by_switch": ch, "speed_args_next_blocks": [hex(x) for x in speed_after],
               "data_speed": hex(d_speed), "lfo_calls_block0": obs[0]["lfo"][:5], "reload_calls": len(reload),
               "active_eq_data_after": L2[0xb0:0xd0] == L2[0xd0:0xf0], "flags_after": (L2[0x110], L2[0x111], L2[0x168])}
        res["lfo"].append(row)
        P("  LFO %s: %s" % (case, json.dumps(row, default=str)))
    # FX: the InsertFx manager scene handler 0x11cc3c needs the real effect processor on its reload path (processor vt+0xbc,
    # per-type jump table 0x129d50, helpers 0x112924 / 0x1129b4 on the processor object), which the recording stand-in lacks:
    # static only. Handler -> vt+0xcc 0x126394 (+0x25 = 1); reload path 0x129b4c..0x129eb0 stores (this-relative):
    im0 = sp16img.Image()
    rl = sorted(set(re.search(r"#(0x[0-9a-f]+)\]", i_.op_str).group(1) for i_ in im0.disasm(0x129b4c, 0x129eb4)
                    if i_.mnemonic.startswith("str") and re.search(r"\[r[04], #0x[0-9a-f]+\]", i_.op_str)))
    fs_, fe_ = im0.func_of(0x126394)
    s51 = sorted(set(re.search(r"#(0x[0-9a-f]+)\]", i_.op_str).group(1) for i_ in im0.disasm(fs_, fe_) if i_.mnemonic.startswith("str")))
    res["fx_static"] = {"reload_path_stores": rl, "vt_0xcc_0x126394_stores": s51}
    P("  FX static: reload path 0x129b4c..0x129eb0 this-relative stores %s; vt+0xcc 0x126394 stores %s" % (rl, s51))
    # static: stores by the scene handlers (and the slot-2 bodies they forward to) to the lock fields
    im = sp16img.Image()
    st = {}
    for nm, fa, base in (("PPM 0x15a510", 0x15a510, "r4"), ("TrackUnit 0x1cc1c0", 0x1cc1c0, "r4"), ("IFPM 0x11cc3c", 0x11cc3c, "r0")):
        fs, fe = im.func_of(fa)
        L = list(im.disasm(fs, fe))
        stores = sorted(set(re.search(r"#(0x[0-9a-f]+)\]", i.op_str).group(1) for i in L
                            if i.mnemonic.startswith("str") and re.search(r"\[" + base + r", #0x[0-9a-f]+\]", i.op_str)))
        calls = sorted(set(i.op_str for i in L if i.mnemonic in ("bl", "blx", "b") and i.op_str.startswith("#")
                           and not (fs <= int(i.op_str[1:], 16) < fe)))
        st[nm] = {"range": (hex(fs), hex(fe)), "this_stores": stores, "direct_calls": calls[:20]}
        P("  static %s: %s" % (nm, st[nm]))
    res["static"] = st
    lf = [x for x in res["lfo"]]
    ok = (lf[0]["bytes_changed_by_switch"].get("0x110") == (0, 1) and lf[1]["bytes_changed_by_switch"].get("0x111") == (1, 0)
          and "0x110" not in lf[2]["bytes_changed_by_switch"] and lf[0]["active_eq_data_after"] and lf[1]["active_eq_data_after"]
          and lf[0]["reload_calls"] == 1 and any(c == ("render", 0, 37) for c in lf[0]["lfo_calls_block0"]))
    check(not set(res["fx_static"]["reload_path_stores"]) & {"0x80", "0x81", "0x82", "0x83", "0x84", "0x85", "0x86"}
          and res["fx_static"]["vt_0xcc_0x126394_stores"] == ["0x25"],
          "E6 static: the FX scene switch only requests a reload (+0x25); the reload path stores no lock flag +0x80..+0x86")
    ppm = res["static"]["PPM 0x15a510"]["this_stores"]
    check({"0x34", "0x3c", "0x44", "0x4c", "0x54", "0x5c", "0x64"} <= set(ppm) and "0x6c" not in ppm
          and res["static"]["TrackUnit 0x1cc1c0"]["this_stores"] == [],
          "E6 static: PPM scene handler 0x15a510 clears lock flags +0x34/+0x3c/+0x44/+0x4c/+0x54/+0x5c/+0x64 (not +0x6c); "
          "TrackUnit scene handler 0x1cc1c0 stores nothing this-relative")
    check(ok, "E6: LFO scene-switch slot 0x131590: scene changed -> +0x110 = 1, +0x111 = 0 (a pending lock is dropped), "
          "+0x114 = switch offset; the next process reloads the data block (0x135370) and switches to it at the switch offset 37 "
          "(active == data block, lock dropped) for an active and a pending lock; same scene -> no revert request")
    return res


# ============================================================================================================ ALT
def alternatives(traces, e2a_res, e2b_res):
    P("== ALT alternative rules vs the observations")
    res = {}
    # ---- E1 model mutants (each is a plausible alternative persist/revert rule)
    def mut(name, obj, attr, fn):
        orig = getattr(obj, attr); setattr(obj, attr, fn(orig))
        try:
            nb, _, _ = replay(traces)
        finally:
            setattr(obj, attr, orig)
        res[name] = nb
        check(nb > 0, "alternative '%s' disagrees with the real code in %d of %d E1 sequences" % (name, nb, len(traces)))
    if traces:
        mut("TrackUnit lock kept until the next lock (dispatch does not clear useAlt)", TT, "tu_trigger", lambda o: (lambda R: None))
        def fx_keep(o):
            def f(m, ed, pt, out):
                fl = bytes(m[0x80:0x86]); o(m, ed, pt, out); m[0x80:0x86] = fl
            return f
        mut("FX lock kept until the next lock (s10 does not clear the flags)", LP, "ifpm_s10", fx_keep)
        mut("FX values re-sent only on FULL/HALF (s2 arms +0x86 only for 11/15)", TT, "ifpm_trigger",
            lambda o: (lambda m, u, off, t, c: o(m, u, off, t, c) if t in (11, 15) else None))
        def lfo_keep(o):
            def f(lfo, off, t):
                o(lfo, off, t); lfo[0x110] = 0
            return f
        mut("LFO lock kept until the next lock (no revert to the data block)", TT, "lfo_trigger", lfo_keep)
        def ppm_drop(o):
            def f(ppm, pb, amp, tempo):
                c = o(ppm, pb, amp, tempo)
                for k in (0x34, 0x3c, 0x44): ppm[k] = 0
                return c
            return f
        mut("PPM start/loop/length lock dropped by any apply (not carried to the next FULL)", TT, "ppm_apply", ppm_drop)
        def midi_any(o):
            def f(m, t, calls):
                o(m, t, calls)
                if t not in (0, 15): m[0x90] = 0; m[0x91] = 0
            return f
        mut("MIDI note/CC locks consumed by any trigger type", TT, "mtof_trigger", midi_any)
        def lfo_now(o):
            def f(L, n=N):
                if L[0x110] or L[0x111]: w = struct.unpack_from("<I", L, 0x114)[0]; struct.pack_into("<I", L, 0x114, 0)
                return o(L, n)
            return f
        mut("LFO lock switches at the block start (not at +0x114)", LP, "lfo_process", lfo_now)
    n1 = sum(1 for r in e2a_res["rows"] if r[0] == "revert" and r[3] is not None)
    res["TU lock kept until the next lock"] = n1
    check(n1 > 0, "alternative 'TrackUnit lock persists until the next lock' is refuted: the unlocked dispatch changed the output in "
          "%d/%d revert cases" % (n1, sum(1 for r in e2a_res["rows"] if r[0] == "revert")))
    # (2) lock acts at the block start (TrackUnit): predicts 64b + 1 for apply
    n2 = sum(1 for r in e2a_res["rows"] if r[0] == "apply" and r[3] != 2 * N + 1)
    res["TU lock at block start"] = n2
    check(n2 > 0, "alternative 'TrackUnit lock acts from the block start' disagrees in %d apply cases" % n2)
    # (3) revert at the next step's offset (TrackUnit): predicts 64b + o + 1
    n3 = sum(1 for r in e2a_res["rows"] if r[0] == "revert" and r[3] != 5 * N + r[2] + 1)
    res["TU revert at the next step offset"] = n3
    check(n3 > 0, "alternative 'TrackUnit revert at the next step's offset' disagrees in %d revert cases" % n3)
    # (4) PlayerUnit lock acts at the dispatched offset (not with the voice, + 44)
    n4 = sum(1 for r in e2b_res["rows"] if r[3] is not None and r[3] == (2 if r[0] == "apply" else 4) * N + r[2])
    res["PU lock at the step offset o"] = len(e2b_res["rows"]) - n4
    check(n4 < len(e2b_res["rows"]), "alternative 'PlayerUnit lock acts at the step offset o' disagrees in %d/%d cases"
          % (len(e2b_res["rows"]) - n4, len(e2b_res["rows"])))
    return res


def main():
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "out", "H012"))
    ap.add_argument("--n1", type=int, default=600)
    ap.add_argument("--seed", type=int, default=12)
    ap.add_argument("--skip", default="")
    a = ap.parse_args()
    OUT = a.out
    os.makedirs(a.out, exist_ok=True)
    im = sp16img.Image(); Rt = rtti.Rtti(im)
    T = [struct.unpack("<b", im.data[im.off(T_TABLE) + k:im.off(T_TABLE) + k + 1])[0] for k in range(72)]
    TS = [struct.unpack("<b", im.data[im.off(TS_TABLE) + k:im.off(TS_TABLE) + k + 1])[0] for k in range(72)]
    rep = {"target_sha256": sp16img.SHA, "T_vs_TS_rows_differ": [f for f in range(72) if T[f] != TS[f]]}
    P("StepData FX table T and manager table TS differ on rows %s" % rep["T_vs_TS_rows_differ"])
    rep["S1"] = s1(im, Rt)
    r = random.Random(a.seed)
    traces = []
    if "e1" not in a.skip:
        rig = LockRig()
        rep["E1"], traces = e1(rig, r, a.n1, T, TS)
    e2a_res = rep["E2a"] = e2a() if "e2a" not in a.skip else {"rows": []}
    e2b_res = rep["E2b"] = e2b() if "e2b" not in a.skip else {"rows": []}
    if "e2c" not in a.skip:
        rep["E2c"] = e2c()
    if "e3" not in a.skip:
        rep["E3"] = e3(T, TS)
    if "e4" not in a.skip:
        rep["E4"] = e4(T, TS)
    if "e5" not in a.skip:
        rep["E5"] = e5()
    if "e6" not in a.skip:
        rep["E6"] = e6(T, TS)
    rep["ALT"] = alternatives(traces, e2a_res, e2b_res)
    rep["fails"] = FAILS
    js = json.dumps(rep, indent=1, sort_keys=True, default=str).encode()
    open(os.path.join(a.out, "report.json"), "wb").write(js)
    open(os.path.join(a.out, "log.txt"), "w").write("\n".join(LOG) + "\n")
    P("report sha256 %s" % hashlib.sha256(js).hexdigest())
    P("RESULT: %d failed checks" % len(FAILS))
    return 1 if FAILS else 0


OUT = os.path.join(HERE, "out", "H012")
if __name__ == "__main__":
    sys.exit(main())
