"""Check tools/player/scene_xfade.py (A-H017: scene change on a sample track's voice) against the real 1.60 routines.

S  static: instruction assertions recomputed from your app along the scene path: PPM::onSceneAndPatternSwitched 0x15a510
   (PPM vtable 0x84970c slot 19, thunk 0x15a508 in vtable 0x849870 slot 2, typeinfo 22PlayerParameterManager) ->
   0x165ef8 (PU +0x1b4/+0x1b8 clamp/payload) -> render 0x167c00 (0x167e34: close c9bc0 at +0x1b8, +0x1bc = +0x1c0 = c9c10;
   idle gate 0x167d14; no-source gate 0x167f24; stop end -> 0x1632c8 reset) -> voice render 0x167710 / 0x167088 (swap:
   clearSource, setSource, stretch apply, pending voice at the swap point) -> Amplifier stage 0x167924 (re-apply without
   trigger, +0x80 rewrite, mixer flag c9c3c) -> Amplifier mixer ca288/ca478.  Negative scans with positive controls:
   PlayerUnit-code stores to +0x1b4/+0x1bc/+0x1c0 are exactly the expected set; 0x165ef8 has one direct caller and no
   data word.  Rig constants read from the real objects: Amplifier close +0x130 = 44, mixer ramp +0x120+0x10 = 132.
E  emulation (published rig tools/seq/verify H011 PlayerRig: real PlayerUnit ctor/prepareToPlay/render, real PPM ctor,
   latch and apply, real Amplifier and Scratch engine) with the scene change driven through the real PPM listener
   0x15a510: C2 grid (impulse / sine / noise x scene offsets 0, 10, 19, 20, 21, 40, 63), C3 lifecycle sequences (idle
   track, stale HALF retrigger H038, FULL and scene in one block, stop + scene, volume set before the scene, curves and
   the envelope-bypass flag carried to the new scene, same scene, out-of-range offsets, new region start, two scenes),
   and held-out random sequences: v1 (HELDOUT_SEED, post hoc since the fix it exposed) and v2 (HELDOUT2_SEED,
   pre-registered); the case-list digests are printed.  Every frame (L and R,
   raw float32 bits) and the per-block written flag vs scene_xfade.run.
ALT alternative laws (each must fail at least one case): instantaneous change (the deliberately failing case), a real
   crossfade into the new sample, close from frame 0 (as a choke), close 43 / 45, a full Amplifier retrigger at the swap
   point, the voice_trigger idle rule that drops a stale +0x18c, stop keeps the pending scene, pending voice at its own
   +0x154, counters always counted down, no idle gate, no Amplifier mixer, mixer ramp 131, any latch (also RELEASE)
   reloading a deferred trigger's parameters from the new scene.
--plant a|b|c|d  (close 43 / close from frame 0 / idle gate ignored / instantaneous change) must exit 1.

Stand-ins (disclosed): the two per-scene readers PPM+0xc8 (scene 0) / PPM+0xe8 (scene 1) are Python reader objects
(slot 6 isLoaded = 1, slot 7 length 2,000,000 frames, slot 9 reads a quantised synthetic sample); the PlaybackData /
AmpEnvelopeData switchables get a second object for scene 1 and their objectIndex cells are written directly before the
listener call (stand-in for ScenePatternSwitcher::switchSync, S-F046; the listener's arg 1 is the previous scene, its
offset argument is the scene offset in the block); the PlayerUnit+0xf8 dispatcher stand-in returns the caller's thread
(setters take their direct path); tempo provider and sys+0x5c4 as in H011.  stop = stop_PUnit 0x16392c(PU, o, 0)
called directly (as the choke resolver does).  Not run: the Sequencer / ScenePatternSwitcher, TrackUnit::processBlock,
stretch worker threads (mode 0 only, none needed).  Inputs: your own 1.60 EP085_Main_R (SP16_APP) and SP16_LIBDIR.
No emulator output is written unless --out FILE is given (JSON report).

Run from the repository root:
  SP16_APP=... SP16_LIBDIR=... .venv/bin/python tools/player/verify/check_scene_xfade.py [--plant a|b|c|d] [--no-heldout]
      [--out FILE]
"""
import argparse, hashlib, json, math, os, random, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
SEQV = os.path.join(os.path.dirname(PLAYER), "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.dirname(SEQV), SEQV, PLAYER]
sys.dont_write_bytecode = True

import H011_voice_trigger as H                                 # noqa: E402  (installs darwin_ctr_fix)
from standins import fake_obj, pyfn, THREAD                    # noqa: E402
import sp16img                                                 # noqa: E402
import scene_xfade as SX                                       # noqa: E402

LONG = 2_000_000
H.LEN = LONG
f32 = SX.f32
FAILS = []
HELDOUT_SEED = 20261218          # v1, pre-registered before the first held-out run (A-H017 HANDOFF); 3/30 failed before
N_HELDOUT = 30                   # the trigger-parameter fix in scene_xfade._apply, so v1 is post hoc since then
HELDOUT2_SEED, N_HELDOUT2 = 20261219, 40   # v2, pre-registered after that fix, before its first run


def check(ok, msg):
    print(("  ok    " if ok else "  FAIL  ") + msg)
    if not ok: FAILS.append(msg)


# ------------------------------------------------------------------------------------------------ static
S_INS = {
    # PPM::onSceneAndPatternSwitched 0x15a510
    0x15a520: "ldrb r0, [r0, #0x2ba]", 0x15a53c: "ldrb r3, [r4, #0x2bb]", 0x15a560: "cmp r1, r2", 0x15a564: "beq #0x15a554",
    0x15a568: "lsl r8, r2, #5", 0x15a7dc: "ldr r0, [r8, #0xc8]", 0x15a7e4: "ldr r3, [r3, #0x18]", 0x15a7f4: "ldr r1, [r8, #0xc8]",
    0x15a854: "ldr r0, [r4, #0x28]", 0x15a7f8: "mov r2, r7", 0x15a82c: "bl #0x165ef8", 0x15a6e0: "ldr r2, [r2, #0x34]",
    0x15a72c: "ldrb r2, [sl, #0x44]", 0x15a738: "ldrb ip, [sl, #0x45]", 0x15a740: "ldrb r3, [r3, #0x50]",
    0x15a768: "ldr sb, [sl, #0x48]", 0x15a7bc: "ldr sl, [sl, #0x4c]", 0x15ac00: "mov r6, #0", 0x15a6b0: "moveq r6, #1",
    0x15a508: "sub r0, r0, #4", 0x15a50c: "b #0x15a510",
    # 0x165ef8 setNextScene: flag, offset clamp to [0, PU+0x10c), payload
    0x165f00: "strb ip, [r0, #0x1b4]", 0x165f04: "movlt r2, #0", 0x165f0c: "ldr ip, [r0, #0x10c]", 0x165f10: "cmp ip, r2",
    0x165f14: "movle r2, #0", 0x165f20: "str r2, [r0, #0x1b8]", 0x165f34: "str r1, [r0, #0x1c4]", 0x165f18: "str r3, [r0, #0x1c8]",
    0x165f30: "str r2, [r0, #0x1cc]", 0x165f28: "str r3, [r0, #0x1d0]", 0x165f38: "strb r3, [r0, #0x1d4]",
    0x165f48: "strb r3, [r0, #0x1d6]", 0x165f50: "str r3, [r0, #0x1d8]", 0x165f58: "str r3, [r0, #0x1dc]",
    # render 0x167c00
    0x167cec: "ldrb r3, [r4, #0x1b4]", 0x167cf4: "bne #0x167e34", 0x167e0c: "strb r3, [r4, #0x14c]",
    0x167e28: "str r0, [r4, #0x154]", 0x167e2c: "str r0, [r4, #0x18c]", 0x167e3c: "ldr r1, [r4, #0x1b8]",
    0x167e40: "strb r3, [r4, #0x1b4]", 0x167e44: "bl #0xc9bc0", 0x167e4c: "bl #0xc9c10", 0x167e50: "str r0, [r4, #0x1bc]",
    0x167e54: "str r0, [r4, #0x1c0]", 0x167e58: "b #0x167cf8", 0x167d14: "ldr r3, [r4, #0x1bc]", 0x167d1c: "beq #0x167e8c",
    0x167f18: "ldrb r7, [r4, #0x1b4]", 0x167f24: "ldr r3, [r4, #0x1bc]", 0x167f2c: "bne #0x167cd4",
    0x167d9c: "ble #0x167edc", 0x167f00: "bl #0x1632c8", 0x1632d0: "strb r3, [r0, #0x1b4]", 0x1632d4: "str r2, [r0, #0x1bc]",
    0x1632d8: "str r2, [r0, #0x1c0]",
    # voice render 0x167710 -> 0x167088
    0x167748: "ldr r3, [r4, #0x1bc]", 0x16774c: "cmp r3, r5", 0x16776c: "bl #0x167088", 0x167774: "ldr r3, [r4, #0x154]",
    0x1670bc: "str r0, [r4, #0x1bc]", 0x167144: "bl #0x163634", 0x16714c: "ldr r1, [r4, #0x1c4]", 0x167150: "bl #0x163570",
    0x167168: "str ip, [r4, #0xb8]", 0x167178: "bl #0x164ca4", 0x16717c: "ldr r3, [r4, #0x154]", 0x167184: "cmp r3, r7",
    0x167188: "bge #0x1672a4", 0x16719c: "str r3, [r4, #0x154]", 0x1671ac: "bl #0x166948", 0x167248: "rsb r7, r6, r7",
    0x16369c: "strb r5, [r4, #0x94]", 0x1674f0: "ldr r1, [r4, #0x1bc]", 0x167500: "str r1, [r4, #0x1bc]",
    # Amplifier stage 0x167924
    0x16792c: "ldr r6, [r0, #0x1c0]", 0x167948: "ldr r7, [r4, #0x18c]", 0x167978: "ldrb r2, [r4, #0x1d4]",
    0x167980: "strb r2, [r3, #0xa8]", 0x167984: "ldrb r1, [r4, #0x1d6]", 0x167988: "bl #0xc9c3c", 0x1679c0: "str r1, [sl, #0x98]",
    0x1679d8: "str r1, [sl, #0x9c]", 0x1679dc: "strb r2, [sl, #0x11b]", 0x1679e4: "strb r2, [sl, #0x11c]",
    0x167a10: "bl #0x16435c", 0x167a18: "str r0, [sl, #0x80]", 0x167a1c: "str r7, [r4, #0x1c0]", 0x167a20: "bne #0x167af4",
    0x167b68: "bl #0xc97dc", 0x167b84: "ldr r1, [r4, #0x1c0]", 0x167b94: "str r1, [r4, #0x1c0]",
    # Amplifier: close request / close end / mixer flag / mixer
    0xc9bc0: "ldr r2, [r0, #0x130]", 0xc9bd8: "str r1, [r0, #0x10c]", 0xc9c14: "cmp r3, #4", 0xc9c18: "ldreq r0, [r0, #0xd0]",
    0xc9c34: "addne r0, r2, r3", 0xc9c44: "ldrb r3, [r0, #0xa9]", 0xc9c70: "bl #0xca644", 0xc9774: "bl #0xca288",
    0xc978c: "bl #0xca478", 0xca2bc: "str r3, [r0, #0xc]", 0xca4dc: "vadd.f32 d16, d17, d16",
}
STRS = {0x84a01c: "PPM::onSceneAndPatternSwitched(", 0x934a48: "Off", 0x849fcc: "Resample", 0x87cf90: "Curve",
        0x84bee0: "PlayerUnit::processFloat2Block_Amp( ERROR!!!::NextScene_Amp", 0x84bd68: "PlayerUnit::CloseSample_Renew( ERROR!!!::NextScene"}
WRITERS = {0x1b4: {0x16314c, 0x1632d0, 0x165f00, 0x167e40}, 0x1bc: {0x163154, 0x1632d4, 0x166644, 0x166694, 0x1670bc, 0x167500,
           0x167630, 0x167e50}, 0x1c0: {0x163158, 0x1632d8, 0x167a1c, 0x167b94, 0x167bf0, 0x167e54}}
PU_CODE = (0x162f10, 0x168100)


def static(im):
    print("== S static")
    bad = []
    for a, want in sorted(S_INS.items()):
        ins = im.disasm(a, a + 4)
        got = ("%s %s" % (ins[0].mnemonic, ins[0].op_str)) if ins else None
        if got != want: bad.append((hex(a), got, want))
    for b in bad: print("    mismatch %s: got %r want %r" % b)
    check(not bad, "S: %d instruction assertions on the scene path" % len(S_INS))
    sb = []
    for a, s in STRS.items():
        b = im.data[im.off(a):im.off(a) + len(s)].decode("latin1")
        if b != s: sb.append((hex(a), b))
    check(not sb, "S: %d strings (listener, \"Off\"/\"Resample\"/\"Curve\", NextScene error texts) %s" % (len(STRS), sb))
    vt, vt2 = 0x84970c, 0x849870
    ti = im.u32(vt - 4); nm = im.u32(ti + 4)
    name = im.data[im.off(nm):im.off(nm) + 24].decode("latin1")
    check(im.u32(vt + 4 * 19) == 0x15a510 and im.u32(vt2 + 8) == 0x15a508 and name == "22PlayerParameterManager"
          and im.u32(vt2 - 8) == 0xfffffffc and im.u32(vt2 - 4) == ti,
          "S: listener 0x15a510 = PPM vtable 0x84970c slot 19; thunk 0x15a508 = secondary vtable 0x849870 slot 2 (this-4)")
    found = {k: set() for k in WRITERS}
    for a in range(PU_CODE[0], PU_CODE[1], 4):
        ins = im.disasm(a, a + 4)
        if not ins or not ins[0].mnemonic.startswith("str"): continue
        m = re.search(r"\[(\w+), #(0x[0-9a-f]+)\]", ins[0].op_str)
        if m and m.group(1) != "pc" and int(m.group(2), 16) in found: found[int(m.group(2), 16)].add(a)
    check(found == WRITERS and 0x167e50 in found[0x1bc],
          "S: stores to +0x1b4/+0x1bc/+0x1c0 in PlayerUnit code 0x%x..0x%x are exactly the expected %d (positive control "
          "0x167e50 found)" % (PU_CODE[0], PU_CODE[1], sum(len(v) for v in WRITERS.values())))
    calls = im.direct_calls()
    cw = sorted(s for s, t, k in calls if t == 0x165ef8)
    cc = sorted(s for s, t, k in calls if t == 0x167088)
    words = [va + k for va, sz, o in im.segs for k in range(0, sz - 3, 4) if struct.unpack_from("<I", im.data, o + k)[0] in (0x165ef8, 0x165ef9)]
    check(cw == [0x15a82c] and cc == [0x16776c] and not words,
          "S: 0x165ef8 direct callers %s, data words %s (control: 0x167088 <- %s)" % ([hex(x) for x in cw], words, [hex(x) for x in cc]))
    return {"assertions": len(S_INS), "mismatches": bad}


# ------------------------------------------------------------------------------------------------ rig
LISTENER, ID_CTOR, OFF_STR, CURVE_STR = 0x15a510, 0x666e84, 0x934a48, 0x87cf90
STOP_PU, SET_VOLIDX, SET_A9 = 0x16392c, 0x1642a4, 0x164744


class SceneRig:
    """H011 PlayerRig (real PlayerUnit + PPM) with a second scene; scene changes through the real PPM listener."""

    def __init__(self, tag="A17C"):
        self.r = r = H.PlayerRig()
        self.e = e = r.e
        e.w32(r.pu + 0xf8, fake_obj(e, tag + "Disp", {2: lambda em: em.setr(0, THREAD)}))
        self.sig = {0: H.VT.src_sample, 1: H.VT.src_sample}
        vt = e.u32(r.reader)
        e.w32(vt + 4 * 9, pyfn(e, tag + "RdA.9", self._mkread(0)))
        nop = lambda em: None
        rb = fake_obj(e, tag + "RdB", {4: lambda em: em.setr(0, 1), 5: lambda em: em.setr(0, 0), 6: lambda em: em.setr(0, 1),
                                       7: lambda em: em.setr(0, LONG), 9: self._mkread(1), 22: lambda em: em.setr(0, 1),
                                       17: nop, 18: nop, 19: nop, 20: nop, 21: nop}, size=0x40, nslots=40)
        self.readers = {0: r.reader, 1: rb}
        e.w32(r.ppm + 0xc8, r.reader); e.w32(r.ppm + 0xe8, rb)
        self.so_pb, self.so_amp = e.u32(r.ppm + 0x80), e.u32(r.ppm + 0x84)
        self.pb = {0: r.pb, 1: e.malloc(0x60)}; self.amp = {0: r.amp, 1: e.malloc(0x60)}
        for d in (self.pb, self.amp): e.wr(d[1], b"\0" * 0x60)
        e.w32(self.so_pb + 0xc + 4, self.pb[1]); e.w32(self.so_amp + 0xc + 4, self.amp[1])
        tmp = e.malloc(8); e.wr(tmp, b"\0" * 8)
        e.call(ID_CTOR, tmp, OFF_STR); e.call(ID_CTOR, tmp + 4, CURVE_STR)
        self.id_off, self.id_curve = e.u32(tmp), e.u32(tmp + 4)
        amp = e.u32(r.pu + 0x100)
        self.close_len = struct.unpack("<i", e.rd(amp + 0x130, 4))[0]
        self.xf_len = struct.unpack("<i", e.rd(e.u32(amp + 0x120) + 0x10, 4))[0]
        r.snapshot("built")

    def _mkread(self, k):
        def rread(em):
            st = em.r(1); st = st - (1 << 32) if st & 0x80000000 else st
            n, dst = em.r(2), em.r(3); f = self.sig[k]; buf = []
            for i in range(n):
                j = st + i
                buf += [f(j, 0), f(j, 1)] if 0 <= j < LONG else [0.0, 0.0]
            em.wr(dst, struct.pack("<%df" % (2 * n), *buf)); em.setr(0, 1)
        return rread

    def setup(self, envs, sigs):
        e = self.e; r = self.r
        r.restore("built")
        for s in (0, 1):
            env = envs[s]; pb = self.pb[s]; amp = self.amp[s]
            start = env.get("start", 0)
            e.wr(pb + 0x24, struct.pack("<iiiBB", start, start, LONG - start, 0, 0))
            e.wr(pb + 0x34, struct.pack("<i", 0)); e.w32(pb + 0x38, self.id_off)
            e.wr(pb + 0x48, struct.pack("<d", 120.0))
            e.wr(amp + 0x28, struct.pack("<ddd", env["attack"], env.get("hold", 1.0), env["release"]))
            e.wr(amp + 0x40, struct.pack("<i", env["volume"]))
            e.wr(amp + 0x44, bytes([0, 0, env.get("bRetriggerMode", 1)]))
            e.w32(amp + 0x48, self.id_curve if env.get("acurve") else 0)
            e.w32(amp + 0x4c, self.id_curve if env.get("rcurve") else 0)
            e.wr(amp + 0x50, bytes([env.get("b50", 0)]))
            self.sig[s] = sigs[s]
        e.w32(e.u32(self.so_pb + 8), 0); e.w32(e.u32(self.so_amp + 8), 0)
        e.call(0x1643ac, r.pu, envs[0].get("acurve", 0) & 0xffffffff)
        e.call(0x16450c, r.pu, envs[0].get("rcurve", 0) & 0xffffffff)
        r.snapshot("case")

    def scene(self, offset, new=1):
        e = self.e
        prev = e.u32(e.u32(self.so_pb + 8))
        e.w32(e.u32(self.so_pb + 8), new); e.w32(e.u32(self.so_amp + 8), new)
        e.call(LISTENER, self.r.ppm, prev, 0, offset & 0xffffffff)

    def run(self, sched, nblk):
        r = self.r; e = self.e; r.restore("case")
        raw = b""; written = []
        for b in range(nblk):
            for ev in sched.get(b, []):
                if ev[0] == "scene": self.scene(ev[1], *(ev[2:]))
                elif ev[0] == "stop": e.call(STOP_PU, r.pu, ev[1] & 0xffffffff, 0)
                elif ev[0] == "setvol": e.call(SET_VOLIDX, r.pu, ev[1] & 0xffffffff)
                elif ev[0] == "a9": e.call(SET_A9, r.pu, ev[1])
                else: r.dispatch(*ev)
            f, _ = r.render(); raw += H.bits(f); written.append(r.written_log[-1])
        return raw, written, list(r.logs)


# ------------------------------------------------------------------------------------------------ signals and cases
Q = 65536.0


def quant(x): return f32(round(x * Q) / Q)


def impulse(period, amp, ph=0):
    a, b = quant(amp), quant(-0.5 * amp)
    return lambda j, ch: (a if ch == 0 else b) if (j + ph) % period == 0 else 0.0


def sine(freq, amp):
    return lambda j, ch: quant(amp * (math.sin if ch == 0 else math.cos)(2 * math.pi * freq * j / 44100.0))


def noise(seed, amp):
    def f(j, ch):
        h = hashlib.blake2b(struct.pack("<qii", j, ch, seed), digest_size=4).digest()
        return quant(amp * (struct.unpack("<I", h)[0] / 2 ** 31 - 1.0))
    return f


def dc(v): return lambda j, ch: quant(v if ch == 0 else -0.5 * v)


def sig_of(spec):
    k = spec[0]
    return {"imp": impulse, "sin": sine, "noise": noise, "dc": dc}[k](*spec[1:])


SIGS = {"imp": ("imp", 7, 0.75), "sin": ("sin", 440.0, 0.7), "noise": ("noise", 1, 0.6), "dc": ("dc", 0.25),
        "noise2": ("noise", 2, 0.5)}
ENVS = {"hold": {"attack": 0.0, "release": 0.0, "hold": 1.0}, "attack": {"attack": 0.7, "release": 0.0, "hold": 1.0},
        "release": {"attack": 0.0, "release": 0.8, "hold": 0.0}}


def env(name, vol, **kw):
    d = dict(ENVS[name]); d["volume"] = vol; d.update(kw); return d


def cases():
    C = []
    for sig in ("imp", "sin", "noise"):
        for o in (0, 10, 19, 20, 21, 40, 63):
            C.append(("C2_%s_o%d" % (sig, o), {0: env("hold", 100), 1: env("hold", 90)}, {0: SIGS[sig], 1: SIGS["dc"]},
                      {0: [(0, 15)], 3: [("scene", o)]}, 7))
    HOLD = env("hold", 100); ATK = env("attack", 100, bRetriggerMode=1); S = {0: SIGS["sin"], 1: SIGS["noise"]}
    L = [("attack_stage", {0: env("attack", 100), 1: HOLD}, {0: SIGS["sin"], 1: SIGS["dc"]}, {0: [(5, 15)], 1: [("scene", 30)]}, 5),
         ("release_stage", {0: env("release", 80), 1: HOLD}, {0: SIGS["noise"], 1: SIGS["dc"]}, {0: [(5, 15)], 2: [("scene", 12)]}, 6),
         ("idle", {0: HOLD, 1: env("hold", 90)}, S, {1: [("scene", 30)], 3: [(9, 15)]}, 6),
         ("h038_half_scene", {0: ATK, 1: ATK}, S, {1: [(11, 11)], 2: [("scene", 5)], 4: [(9, 15)]}, 6),
         ("h038_fresh", {0: ATK, 1: ATK}, S, {2: [("scene", 5)], 4: [(9, 15)]}, 6),
         ("h038_half_straddle", {0: ATK, 1: ATK}, S, {1: [(11, 11)], 2: [("scene", 40)], 5: [(9, 15)]}, 7),
         ("scene_then_full_same", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [("scene", 10), (20, 15)]}, 6),
         ("full_then_scene_same", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [(5, 15), ("scene", 30)]}, 6),
         ("full50_scene10_same", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [(50, 15), ("scene", 10)]}, 7),
         ("full50_alone", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [(50, 15)]}, 7),
         ("scene_in_full_close", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [(50, 15)], 4: [("scene", 5)]}, 7),
         ("full5_scene40_same", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [(5, 15), ("scene", 40)]}, 7),
         ("stop_scene40_same", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [("stop", 0), ("scene", 40)], 5: [(9, 15)]}, 7),
         ("stop_scene10_same", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [("stop", 0), ("scene", 10)], 5: [(9, 15)]}, 7),
         ("scene40_stop_next", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [("scene", 40)], 4: [("stop", 0)], 6: [(9, 15)]}, 8),
         ("setvol_then_scene", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 2: [("setvol", 30)], 3: [("scene", 10)], 5: [(9, 15)]}, 7),
         ("curves_to_new_scene", {0: env("attack", 100), 1: env("attack", 100, acurve=1, rcurve=1)}, S, {0: [(0, 15)], 3: [("scene", 10)], 5: [(9, 15)]}, 9),
         ("same_scene", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [("scene", 10, 0)]}, 5),
         ("offset_64", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [("scene", 64)]}, 5),
         ("offset_neg5", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [("scene", -5)]}, 5),
         ("new_region_start", {0: HOLD, 1: env("hold", 90, start=1000)}, S, {0: [(0, 15)], 3: [("scene", 10)], 5: [(9, 15)]}, 7),
         ("two_scenes", {0: HOLD, 1: env("hold", 90)}, S, {0: [(0, 15)], 3: [("scene", 40, 1)], 4: [("scene", 10, 0)], 6: [(9, 15)]}, 8),
         ("bypass_to_new_scene", {0: HOLD, 1: env("hold", 90, b50=1)}, S, {0: [(0, 15)], 3: [("scene", 10)], 5: [(9, 15)]}, 9),
         ("bypass_on_then_off", {0: HOLD, 1: env("hold", 90, b50=1)}, S, {0: [(0, 15)], 3: [("scene", 10)], 5: [(9, 15)], 8: [("scene", 20, 0)], 10: [(9, 15)]}, 12),
         ("bypass_scene_cut", {0: HOLD, 1: env("hold", 90, b50=1)}, S, {0: [("a9", 1), (0, 15)], 5: [("scene", 10)], 7: [(9, 15)]}, 9)]
    return C + [("C3_" + c[0],) + c[1:] for c in L]


def heldout_cases(seed=HELDOUT_SEED, n=N_HELDOUT):
    r = random.Random(seed); C = []
    names = ["hold", "attack", "release"]
    for i in range(n):
        e0 = env(r.choice(names), r.randrange(1, 128), attack=r.choice([0.0, 0.3, 0.7]), bRetriggerMode=r.randrange(2))
        e1 = env(r.choice(names), r.randrange(1, 128), attack=r.choice([0.0, 0.5]), start=r.choice([0, 0, 777]),
                 acurve=r.randrange(2), rcurve=r.randrange(2), b50=r.choice([0, 0, 0, 1]), bRetriggerMode=r.randrange(2))
        sg = {0: r.choice([("imp", r.randrange(3, 30), 0.8), ("sin", r.uniform(50, 5000), 0.7), ("noise", r.randrange(99), 0.6)]),
              1: r.choice([("dc", 0.3), ("noise", r.randrange(99), 0.5), ("sin", r.uniform(50, 5000), 0.5)])}
        sched = {}
        add = lambda b, ev: sched.setdefault(b, []).append(ev)
        if r.random() < 0.8: add(0, (r.randrange(64), 15))
        elif r.random() < 0.6: add(1, (r.randrange(64), 11))          # HALF only on an idle track (stale +0x18c, H038)
        if 0 in sched and r.random() < 0.25: add(1, (r.randrange(64), 0))
        bs = r.randrange(1, 4); add(bs, ("scene", r.choice([r.randrange(64), r.randrange(64), 0, 63, 70, -3])))
        if r.random() < 0.3: add(bs, (r.randrange(64), 15)) if r.random() < 0.5 else sched[bs].insert(0, (r.randrange(64), 15))
        if r.random() < 0.15: sched[bs].insert(0, ("stop", 0))
        if r.random() < 0.2: add(bs + 1, ("scene", r.randrange(64), 0))
        add(bs + r.randrange(1, 4), (r.randrange(64), r.choice([15, 15, 12, 0])))
        C.append(("H%02d" % i, {0: e0, 1: e1}, sg, sched, bs + 6))
    return C


def case_digest(C):
    return hashlib.sha256(json.dumps([[c[0], c[1], {str(k): list(v) for k, v in c[2].items()},
                                       {str(b): [list(x) for x in v] for b, v in c[3].items()}, c[4]] for c in C],
                                     sort_keys=True).encode()).hexdigest()


def diff(a, b):
    n = min(len(a), len(b)) // 8
    return [k for k in range(n) if a[8 * k:8 * k + 8] != b[8 * k:8 * k + 8]] + ([n] if len(a) != len(b) else [])


def model(c, alt=None):
    name, envs, sigs, sched, nblk = c
    return SX.run({k: (envs[k], sig_of(sigs[k])) for k in envs}, sched, nblk, alt)


ALTS = {"instant": {"instant": 1}, "fade_in": {"fade_in": 1}, "close_from_frame0": {"at_block_start": 1},
        "close43": {"close_len": 43}, "close45": {"close_len": 45}, "retrigger_at_swap": {"scene_retrigger": 1},
        "drop_stale_18c": {"drop_stale": 1}, "stop_keeps_scene": {"stop_keeps_scene": 1}, "voice_at_own_154": {"start_at_ic": 1},
        "count_always": {"count_always": 1}, "no_idle_gate": {"no_gate": 1}, "no_mixer": {"no_mixer": 1},
        "mixer_ramp_131": {"xf_len": 131}, "any_latch_reloads_trigger": {"any_latch_reloads": 1}}
PLANTS = {"a": {"close_len": 43}, "b": {"at_block_start": 1}, "c": {"no_gate": 1}, "d": {"instant": 1}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", choices=sorted(PLANTS)); ap.add_argument("--no-heldout", action="store_true")
    ap.add_argument("--out")
    A = ap.parse_args()
    app = os.environ.get("SP16_APP")
    im = SX.EV.load_tables(app)
    print("app sha256 %s" % hashlib.sha256(open(app, "rb").read()).hexdigest())
    rep = {"static": static(im)}
    R = SceneRig()
    check(R.close_len == SX.CLOSE and R.xf_len == SX.XF_LEN,
          "rig: Amplifier close +0x130 = %d (model %d), mixer ramp +0x120+0x10 = %d (model %d)" % (R.close_len, SX.CLOSE, R.xf_len, SX.XF_LEN))
    alt = PLANTS.get(A.plant)
    if A.plant: print("PLANTED ERROR %s: %s" % (A.plant, alt))
    groups = [("E", cases())]
    if not A.no_heldout:
        for g, sd, nn, tag in (("H1", HELDOUT_SEED, N_HELDOUT, "v1, post hoc"), ("H2", HELDOUT2_SEED, N_HELDOUT2, "v2")):
            hc = [(g + c[0][1:],) + c[1:] for c in heldout_cases(sd, nn)]
            print("held-out %s (%s): seed %d, %d cases, case-list sha256 %s" % (g, tag, sd, len(hc), case_digest(hc)))
            groups.append((g, hc))
    real = {}; res = {}
    for g, C in groups:
        print("== %s (%d cases)" % (g, len(C)))
        nok = 0; nfr = 0
        for c in C:
            name, envs, sigs, sched, nblk = c
            R.setup(envs, {k: sig_of(v) for k, v in sigs.items()})
            raw, wr, logs = R.run(sched, nblk)
            real[name] = (raw, wr, c)
            mraw, mwr = model(c, alt)
            d = diff(raw, mraw); ok = not d and wr == mwr
            nok += ok; nfr += len(raw) // 8
            res[name] = {"ok": ok, "diff": len(d), "first": d[:4], "written": wr, "logs": logs[:2],
                         "sha": hashlib.sha256(raw).hexdigest()[:16]}
            if not ok:
                print("    %s: %d frames differ (first %s), written %s vs %s" % (name, len(d), d[:3], wr, mwr))
        check(nok == len(C), "%s: %d/%d cases bit-exact (raw float32 L/R, %d frames) incl. written flags" % (g, nok, len(C), nfr))
    # H038 real vs real: the stale HALF retrigger fired through the scene path changes the next FULL
    a, b = real.get("C3_h038_half_scene"), real.get("C3_h038_fresh")
    if a and b: check(diff(a[0], b[0]) != [], "H038: idle HALF then scene vs scene only differ in the real output (%d frames)" % len(diff(a[0], b[0])))
    a, b = real.get("C3_full50_scene10_same"), real.get("C3_full50_alone")
    if a and b: check(diff(a[0], b[0]) != [], "FULL straddling + scene in one block differs from the FULL alone (%d frames)" % len(diff(a[0], b[0])))
    if not A.plant:
        print("== ALT alternative laws (each must fail >= 1 case)")
        for nm, al in ALTS.items():
            nf = 0
            for name, (raw, wr, c) in real.items():
                mraw, mwr = model(c, al)
                if diff(raw, mraw) or wr != mwr: nf += 1
            res["alt:" + nm] = nf
            check(nf > 0, "alternative %-18s fails %d/%d cases%s" % (nm, nf, len(real), "  (deliberately failing case)" if nm == "instant" else ""))
    rep["cases"] = res
    if A.out:
        json.dump(rep, open(A.out, "w"), indent=1, default=str)
    print("RESULT: %s (%d failures)" % ("PASS" if not FAILS else "FAIL", len(FAILS)))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
