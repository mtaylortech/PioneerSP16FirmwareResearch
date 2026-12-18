"""Check tools/player/track_chain.py (A-H019: one sample track from the voice to the bus input, across a scene change)
against the real 1.60 routines.

S  static (recomputed from your app): the F095 call order in TrackUnit::processBlock 0x1ca58c (call sites), the member
   offsets it reads, MuteSmoother ctor/apply, the fader table 0x83e050 vs the closed form, the scene path:
   ScenePatternSwitcher::switchSync 0x18bbb8 listener calls (vt+0xc / vt+0x14), the interface defaults 0xc6e98 / 0xc6eb4,
   the TrackUnit listener (vtable 0x864ef4 slot 2 thunk 0x1cc1b8 -> 0x1cc1c0, RTTI base IScenePatternSwitchListener at
   +0x98) and its writer 0x1c8634 (TrackData +0x30/+0x34/+0x68[0]+0x28 -> TU+0x120/+0x11c/+0x124, offset at +0x10,
   useAlt 0), the per-block mute read 0x1ca3c8 (TrackData+0x39).
E  emulation (one unicorn instance): the A-H017 scene rig (published H011 PlayerRig: real PlayerUnit ctor/prepareToPlay/
   render, real PPM, real Amplifier and Scratch engine) with a TrackUnit object driven by the REAL TrackUnit::processBlock
   0x1ca58c (real Pan, VolumeFader, VolumeKnob, two Mutes and their smoothers, four REAL OutputSelectors, the REAL per-block
   mute update 0x1ca3c8); the real PlayerUnit sits at TU+0xcc and is rendered by processBlock.  A scene change runs the REAL
   switchSync 0x18bbb8 -> interface default 0xc6e98 -> both real listeners (TrackUnit 0x1cc1b8 and PPM 0x15a508), which
   read the new scene through SwitchableObjects sharing one scene cell.
   C2 grid: scene offsets {0, 21, 40} x new-scene pan {-64, 0, 37, 64} x fader {0, 64, 100, 127} x send {0, 100} x
   signals {impulse, sine, noise}; held-out set (seed pre-registered below).  C3 mute lifecycle (TrackData+0x39 written
   between blocks).  Every sample of ch0..ch5 (raw float32 bits) vs track_chain.run.
ALT rejected laws (each must fail): TrackUnit adds nothing at a scene (the original A-H019 claim), ramp starting at the
   swap point, ramp at block start, extra 128-sample fade-in after the swap, a 100-sample dip at the swap, constant-power
   pan, mute pauses the player (C3).
--plant a|b|c (constant-power pan / 127-sample mute fade / voice switch one frame early = Amplifier close 43) must exit 1.

Stand-ins (disclosed): TrackUnit object fields as written by its ctor and member ctors (no juce::AudioProcessor base ctor;
the OutputSelector ctor runs with the JUCE AudioProcessor ctor 0x5f9e00 and setPlayConfigDetails 0x5f9e90 skipped), LFO /
meter / renderer / MIDI formatter are logging fakes, no insert slots; prj::TrackData objects (two scenes) are plain memory
with the fields the real code reads (+0x24 type Identifier "Sample", +0x28 trigger mode Identifier, +0x2c choke group,
+0x30 volume, +0x34 pan, +0x39 mute, +0x68/+0x70 send array); the SwitchableObject<TrackData,17> and the PPM's
PlaybackData/AmpEnvelopeData switchables share one scene cell; the ScenePatternSwitcher is a stand-in object (its vt+0xc
thread test returns 1, config 16 scenes / 16 patterns, listener array [PPM+4, TU+0x98]); the PPM readers / data objects
are those of check_scene_xfade (A-H017).  A mute is a direct write of TrackData+0x39 between blocks (stand-in for the UI /
sequencer writer).  Not run: the Sequencer, SPM, MultiTrackUnit and the bus sum (F098, cited), LFO modulation, inserts.
Inputs: your own 1.60 EP085_Main_R (SP16_APP) and SP16_LIBDIR.  No emulator output is written unless --out FILE is given.

Run from the repository root:
  SP16_APP=... SP16_LIBDIR=... .venv/bin/python tools/player/verify/check_track_chain.py [--plant a|b|c] [--quick] [--out FILE]
"""
import argparse, hashlib, json, math, os, random, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
sys.path[:0] = [HERE, PLAYER]
sys.dont_write_bytecode = True

import check_scene_xfade as CSX                               # noqa: E402  (A-H017 rig; installs darwin_ctr_fix)
H = CSX.H
from standins import fake_obj, pyfn, THREAD                    # noqa: E402
from emu import f2u                                            # noqa: E402
import track_chain as TC                                       # noqa: E402
import scene_xfade as SX                                       # noqa: E402

N = H.N
FAILS = []


def check(ok, msg):
    print(("  ok    " if ok else "  FAIL  ") + msg)
    if not ok: FAILS.append(msg)


# ------------------------------------------------------------------------------------------------ addresses (1.60)
TU_VT, ITRACK_VT, ITMIX_VT, SPL_VT = 0x864cac, 0x864e50, 0x864eb4, 0x864ef4
TU_PB, TU_UPD, TU_SCENE, TU_APPLY = 0x1ca58c, 0x1ca3c8, 0x1cc1c0, 0x1c8634
SWITCH_SYNC = 0x18bbb8
AB_CTOR, AB_REFER, SMOOTH_CTOR, MUTE_SM_CTOR = 0x576998, 0x576afc, 0xe8900, 0xe7fd8
PARAM_CTOR, PAN_RANGE, VOL_RANGE = 0x1c3b70, 0x34877c, 0xe9b1c
VT_PAN, VT_PAN2, VT_FADER, VT_FADER2, VT_KNOB, VT_KNOB2, VT_MUTE = 0x83d540, 0x83d570, 0x83e380, 0x83e3c0, 0x83e4a0, 0x83e4e0, 0x83d1d8
SEL_CTOR, JUCE_AP_CTOR, JUCE_SETPLAY = 0xe6ee4, 0x5f9e00, 0x5f9e90
PAN_CTOR, FADER_CTOR, KNOB_CTOR, MUTE_CTOR = 0xe97e0, 0xe9e5c, 0xe9f10, 0xe7ec8
ID_CTOR = 0x666e84
STR_SAMPLE, STR_GATE = 0x859ac4, 0x859adc
FADER_TAB = 0x83e050


class ChainRig(CSX.SceneRig):
    """A-H017 SceneRig + a TrackUnit around its real PlayerUnit; scene changes through the real switchSync."""

    def __init__(self):
        super().__init__("A19S")
        r = self.r; e = self.e
        self.events = []

        def skip(em, setplay=False):
            if setplay: em.w32(em.r(0) + 0x2c, em.r(1)); em.w32(em.r(0) + 0x30, em.r(2))
            em.uc.reg_write(H.UA.UC_ARM_REG_PC, em.uc.reg_read(H.UA.UC_ARM_REG_LR))
        e.add_watch(JUCE_AP_CTOR, lambda em: skip(em)); e.add_watch(JUCE_SETPLAY, lambda em: skip(em, True))
        T = self.T = e.malloc(0x628); e.wr(T, b"\0" * 0x628)
        e.w32(T, TU_VT); e.w32(T + 0x80, ITRACK_VT); e.w32(T + 0x90, ITMIX_VT); e.w32(T + 0x98, SPL_VT); e.w32(T + 0xdc, T + 0x90)
        e.w32(T + 0xd8, r.ppm + 0x10); e.w32(T + 0xcc, r.pu)                 # the real PlayerUnit is the track source
        e.w32(T + 0xb4, fake_obj(e, "A19tuThread", {2: lambda em: em.setr(0, THREAD)}))
        for off in (0x144, 0x1dc, 0x274, 0x30c, 0x3a4, 0x43c, 0x4d4, 0x56c): e.call(AB_CTOR, T + off)
        self.ext = [self.abuf(2), self.abuf(2)]; e.w32(T + 0x604, self.ext[0][0]); e.w32(T + 0x608, self.ext[1][0])
        self.graph, self.gch = self.abuf(6)
        self.midi = e.malloc(0x10); e.wr(self.midi, b"\0" * 0x10)
        tmp = e.malloc(8)

        def smoother(n):
            s = e.malloc(0x24); e.call(SMOOTH_CTOR, s, n, f2u(1.0)); return s

        def pstruct(rf):
            ps = e.malloc(0x24); e.call(rf, tmp); e.call(PARAM_CTOR, ps, tmp); return ps
        # REAL member ctors with the TrackUnit ctor's arguments (0x1cd29c Pan(100), 0x1cd30c VolumeFader, 0x1cd340 VolumeKnob,
        # 0x1cd2d8 / 0x1cd4bc Mute(0, 0x80)); only their juce::AudioProcessor base ctor / setPlayConfigDetails are skipped.
        P = self.pan = e.malloc(0x98); e.wr(P, b"\0" * 0x98); e.call(PAN_CTOR, P, 100)
        V = self.fader = e.malloc(0x98); e.wr(V, b"\0" * 0x98); e.call(FADER_CTOR, V)
        K = self.knob = e.malloc(0x98); e.wr(K, b"\0" * 0x98); e.call(KNOB_CTOR, K)
        self.mutes = []
        for _ in range(2):
            m = e.malloc(0x88); e.wr(m, b"\0" * 0x88); e.call(MUTE_CTOR, m, 0, 0x80); self.mutes.append(m)
        self.member_vptrs = [e.u32(P), e.u32(P + 8), e.u32(V), e.u32(V + 8), e.u32(K), e.u32(K + 8), e.u32(self.mutes[0])]
        self.member_fields = (e.u32(V + 0x8c), e.u32(K + 0x8c), e.u32(self.mutes[0] + 0x84),
                              struct.unpack("<i", e.rd(e.u32(self.mutes[0] + 0x80), 4))[0])
        e.w32(T + 0x128, P); e.w32(T + 0x134, V); e.w32(T + 0x138, K); e.w32(T + 0x12c, self.mutes[0]); e.w32(T + 0x130, self.mutes[1])
        self.ps_pan, self.ps_fader, self.ps_knob = pstruct(PAN_RANGE), pstruct(VOL_RANGE), pstruct(VOL_RANGE)
        e.w32(T + 0x11c, self.ps_pan); e.w32(T + 0x120, self.ps_fader); e.w32(T + 0x124, self.ps_knob)
        self.sel = {}
        for off in (0x10c, 0x110, 0x114, 0x118):
            o = e.malloc(0xa0); e.wr(o, b"\0" * 0xa0); e.call(SEL_CTOR, o, 2, 0, 1, stack_args=(0x80,))
            e.w32(T + off, o); self.sel[off] = o
        ev = lambda tag: (lambda em: self.events.append(tag))
        e.w32(T + 0xd4, fake_obj(e, "A19lfo", {5: ev("lfo")}))
        wrap = e.malloc(0x10); e.wr(wrap, b"\0" * 0x10); e.w32(wrap + 8, fake_obj(e, "A19meter", {5: ev("meter")})); e.w32(T + 0x13c, wrap)
        for off in (0x108, 0xe4):
            hold = e.malloc(0x440); e.wr(hold, b"\0" * 0x440)          # 0x1ca3c8 / 0x1cb584 write holder +0x424 / +0x41c
            e.w32(hold + 8, e.u32(fake_obj(e, "A19h%x" % off, {5: ev("h%x" % off)}))); e.w32(T + off, hold)
        for off in (0xe8, 0xf4): a_ = e.malloc(4); e.w32(a_, 0); e.w32(T + off, a_)
        for off in (0xb8, 0xf0, 0xfc): e.w32(T + off, 0)
        e.w32(T + 0xbc, 0xffffffff); e.w32(T + 0xc0, 8)                # choke-group clamp range of 0x1c9e2c (-1 .. 7)
        e.w32(T + 0x618, 0xffffffff)
        e.wr(T + 0x60c, b"\x01"); e.w32(T + 0x61c, 0); e.w32(T + 0x614, 0)
        # one scene cell shared by every SwitchableObject (stand-in for ScenePatternDataSet+8)
        self.cell = e.u32(self.so_pb + 8)
        e.w32(self.so_amp + 8, self.cell)
        self.pcell = e.malloc(4); e.w32(self.pcell, 0)
        ids = e.malloc(8); e.wr(ids, b"\0" * 8); e.call(ID_CTOR, ids, STR_SAMPLE); e.call(ID_CTOR, ids + 4, STR_GATE)
        self.id_sample, self.id_gate = e.u32(ids), e.u32(ids + 4)
        self.td = {}
        so = e.malloc(0x100); e.wr(so, b"\0" * 0x100); e.w32(so + 8, self.cell)
        for j in range(17):
            if j < 2:
                td = e.malloc(0x80); e.wr(td, b"\0" * 0x80)
                arr = e.malloc(4); snd = e.malloc(0x30); e.wr(snd, b"\0" * 0x30); e.w32(arr, snd)
                e.w32(td + 0x24, self.id_sample); e.w32(td + 0x28, self.id_gate); e.w32(td + 0x2c, 0xffffffff)
                e.w32(td + 0x68, arr); e.w32(td + 0x70, 1)
                self.td[j] = (td, snd)
            e.w32(so + 0xc + 4 * j, self.td[min(j, 1)][0]); e.w32(so + 4 * (0x14 + j), j)
        e.w32(T + 0xc4, so)
        # ScenePatternSwitcher stand-in: vt+0xc -> 1, +8 config, +0xc / +0x10 cells, +0x24 listeners, +0x2c count
        sw = self.sw = fake_obj(e, "A19Switcher", {3: lambda em: em.setr(0, 1)}, size=0x40)
        cfg = e.malloc(0x20); e.wr(cfg, b"\0" * 0x20); e.w32(cfg + 8, 16); e.w32(cfg + 0x10, 16)
        lst = e.malloc(8); e.w32(lst, r.ppm + 4); e.w32(lst + 4, T + 0x98)
        e.w32(sw + 8, cfg); e.w32(sw + 0xc, self.cell); e.w32(sw + 0x10, self.pcell); e.w32(sw + 0x24, lst); e.w32(sw + 0x2c, 2)
        self.calls = {}
        for a in (TU_SCENE, TU_APPLY, CSX.LISTENER, TU_UPD):
            e.add_watch(a, lambda em, a=a: self.calls.__setitem__(a, self.calls.get(a, 0) + 1))
        r.snapshot("built")

    def abuf(self, nch):
        e = self.e; o = e.malloc(0x98); e.call(AB_CTOR, o)
        ptrs = [e.malloc(4 * N) for _ in range(nch)]; arr = e.malloc(4 * nch)
        for i, q in enumerate(ptrs): e.w32(arr + 4 * i, q)
        e.call(AB_REFER, o, arr, nch, N)
        return o, ptrs

    def set_track(self, tracks):
        """write the per-scene prj::TrackData and the TrackUnit's starting parameters (scene 0, as loaded)."""
        e = self.e
        for k, t in tracks.items():
            td, snd = self.td[k]
            e.wr(td + 0x30, struct.pack("<ii", t["fader"], t["pan"])); e.wr(td + 0x39, bytes([t.get("mute", 0)]))
            e.wr(snd + 0x28, struct.pack("<i", t["send"]))
        t0 = tracks[0]
        e.wr(self.ps_fader + 4, struct.pack("<i", t0["fader"])); e.wr(self.ps_pan + 4, struct.pack("<i", t0["pan"]))
        e.wr(self.ps_knob + 4, struct.pack("<i", t0["send"]))

    def scene(self, offset, new=1):
        e = self.e
        prev = e.u32(self.cell)
        e.call(SWITCH_SYNC, self.sw, prev, e.u32(self.pcell), new, stack_args=(e.u32(self.pcell), offset & 0xffffffff))

    def mute(self, scene, m):
        self.e.wr(self.td[scene][0] + 0x39, bytes([m]))

    def run_chain(self, sched, nblk, probe=None):
        r = self.r; e = self.e; r.restore("case"); self.calls.clear()
        out = []; probes = []
        for b in range(nblk):
            for ev in sched.get(b, []):
                if ev[0] == "scene": self.scene(ev[1], *(ev[2:]))
                elif ev[0] == "mute": self.mute(ev[1], ev[2])
                elif ev[0] == "stop": e.call(CSX.STOP_PU, r.pu, ev[1] & 0xffffffff, 0)
                else: r.dispatch(*ev)
            e.call(TU_PB, self.T, self.graph, self.midi)
            out.append(b"".join(e.rd(p, 4 * N) for p in self.gch))
            if probe: probes.append(probe(self))
        return out, probes


# ------------------------------------------------------------------------------------------------ static
S_INS = {
    # TrackUnit::processBlock 0x1ca58c call order (F095): member loaded into r0, then the call
    0x1ca6bc: "bl #0x1ca3c8", 0x1ca800: "ldr r0, [r5, #0xcc]", 0x1ca824: "blx r3", 0x1ca898: "blx r3", 0x1ca8c0: "bl #0x577d5c",
    0x1ca8e0: "bl #0x577d5c", 0x1caa34: "blx r3", 0x1caa54: "blx r3", 0x1caac4: "blx r3", 0x1caae8: "blx r3", 0x1cab08: "blx r3",
    0x1cab28: "bl #0x577d5c", 0x1cab48: "bl #0x577d5c", 0x1cab6c: "blx r3", 0x1cab90: "blx r3",
    # write-back of the current values into the current scene's TrackData when the gate is set (0x1cac48..)
    0x1ca6c0: "ldrb r3, [r5, #0x60c]", 0x1cac74: "str r1, [r2, #0x30]", 0x1cac9c: "str r1, [r2, #0x34]", 0x1cacd8: "str r2, [r3, #0x28]",
    # mute update 0x1ca3c8: current scene's TrackData +0x39, Mute#1/#2 +0x84
    0x1ca500: "ldrb r6, [r2, #0x39]", 0x1ca45c: "str r3, [r1, #0x84]", 0x1ca494: "str r3, [r2, #0x84]",
    # ScenePatternSwitcher::switchSync 0x18bbb8: cell writes, listener calls vt+0xc / vt+0x14 (newest first)
    0x18bc44: "str r7, [r2]", 0x18bc88: "ldr r0, [r5, #0x24]", 0x18bc98: "ldr ip, [ip, #0xc]", 0x18bc9c: "blx ip",
    0x18bd00: "ldr ip, [ip, #0x14]", 0x18bd04: "blx ip",
    # IScenePatternSwitchListener defaults: slot 3 -> slot 2 (this, prevScene, prevPattern, offset), slot 5 -> slot 4
    0xc6e98: "ldr ip, [r0]", 0xc6ea0: "ldr r3, [sp, #0xc]", 0xc6ea4: "ldr ip, [ip, #8]", 0xc6ea8: "blx ip", 0xc6ec0: "ldr r3, [ip, #0x10]",
    # TrackUnit listener thunk + body
    0x1cc1b8: "sub r0, r0, #0x98", 0x1cc1bc: "b #0x1cc1c0", 0x1cc1c8: "ldr r5, [r0, #0xc4]", 0x1cc1d8: "cmp r1, r3",
    0x1cc1dc: "popeq {r4, r5, r6, pc}", 0x1cc1e0: "ldrb r2, [r0, #0x60c]", 0x1cc20c: "bl #0x1cb034", 0x1cc21c: "bl #0x1cb584",
    0x1cc24c: "bl #0x1cb1e4", 0x1cc258: "bl #0x1c9a64", 0x1cc288: "bl #0x1c9e2c", 0x1cc29c: "mov r1, r6", 0x1cc2a4: "b #0x1c8634",
    # 0x1c8634: TrackData -> parameter structs (value +4, offset +0x10, useAlt +0 = 0)
    0x1c8644: "ldr r5, [r0, #0x120]", 0x1c8668: "ldr r1, [r2, #0x30]", 0x1c8688: "str r2, [r5, #4]", 0x1c8690: "str r7, [r5, #0x10]",
    0x1c8698: "strb r1, [r5]", 0x1c86a0: "ldr r5, [r6, #0x11c]", 0x1c86b8: "ldr r1, [r2, #0x34]", 0x1c86d8: "str r2, [r5, #4]",
    0x1c86e0: "str r7, [r5, #0x10]", 0x1c86f0: "ldr r5, [r6, #0x124]", 0x1c8714: "ldrgt r3, [r3, #0x68]", 0x1c8720: "ldr r2, [r3, #0x28]",
    0x1c873c: "str r3, [r5, #4]", 0x1c8744: "str r7, [r5, #0x10]", 0x1c8748: "strb r3, [r5]",
    # TrackUnit ctor: Mute(0, 0x80) x2, Pan(100); Mute ctor -> MuteSmoother(len, 1)
    0x1cd2d0: "mov r2, #0x80", 0x1cd2d8: "bl #0xe7ec8", 0x1cd4bc: "bl #0xe7ec8", 0x1cd294: "mov r1, #0x64", 0x1cd29c: "bl #0xe97e0",
    0xe7f28: "mov r2, #1", 0xe7f30: "bl #0xe7fd8",
}
# processBlock call site -> TrackUnit member that feeds r0 (searched backwards for `ldr r0, [r5, #off]` / `ldr rX, [r5, #off]; mov r0, rX`)
ORDER = [(0x1ca824, 0xcc, "PlayerUnit"), (0x1ca898, 0x10c, "OutputSelector"), (0x1caa34, 0x118, "OutputSelector"),
         (0x1caa54, 0x130, "Mute#2"), (0x1caac4, 0x114, "OutputSelector"), (0x1caae8, 0x128, "Pan"), (0x1cab08, 0x12c, "Mute#1"),
         (0x1cab6c, 0x138, "VolumeKnob"), (0x1cab90, 0x134, "VolumeFader")]


def static(im, R):
    import re, rtti
    print("== S static")
    bad = []
    for a, want in sorted(S_INS.items()):
        ins = im.disasm(a, a + 4)
        got = ("%s %s" % (ins[0].mnemonic, ins[0].op_str)) if ins else None
        if got != want: bad.append((hex(a), got, want))
    for b in bad: print("    mismatch %s: got %r want %r" % b)
    check(not bad, "S: %d instruction assertions (processBlock order, write-back, mute update, switchSync, listener defaults, "
          "TrackUnit listener 0x1cc1c0, writer 0x1c8634, member ctor args)" % len(S_INS))
    ob = []
    for site, off, nm in ORDER:
        regs = {}; hit = None
        for i in im.disasm(site - 0x30, site):
            m = re.match(r"(\w+), \[r5, #(0x[0-9a-f]+)\]$", i.op_str)
            if i.mnemonic == "ldr" and m: regs[m.group(1)] = int(m.group(2), 16)
            if i.mnemonic == "ldr" and m and m.group(1) == "r0": hit = int(m.group(2), 16)
            m2 = re.match(r"r0, (\w+)$", i.op_str)
            if i.mnemonic == "mov" and m2 and m2.group(1) in regs: hit = regs[m2.group(1)]
        if hit != off: ob.append((hex(site), nm, hit and hex(hit)))
    check(not ob and [s for s, o, n in ORDER] == sorted(s for s, o, n in ORDER),
          "S: F095 stage order in 0x1ca58c: %s %s" % (" -> ".join("%s(+0x%x)" % (n, o) for s, o, n in ORDER), ob))
    tab = [struct.unpack("<f", struct.pack("<I", im.u32(FADER_TAB + 4 * i)))[0] for i in range(128)]
    check(all(f2u(a) == f2u(b) for a, b in zip(tab, TC.VOLUME_TABLE)), "S: fader table 0x83e050 = track_chain.volume_table() (128/128 bit-equal)")
    Rt = rtti.Rtti(im)
    ti = [g for g in Rt.groups if g[3] == SPL_VT]
    tu_ti = ti[0][1] if ti else None
    bases = Rt.ti.get(tu_ti, {}).get("bases", [])
    spl = [b for b, o in bases if Rt.ti.get(b, {}).get("name", "").endswith("IScenePatternSwitchListener") and (o >> 8) == 0x98]
    check(bool(ti) and ti[0][2] == -0x98 and Rt.name(tu_ti) == "TrackUnit" and spl and im.u32(SPL_VT + 8) == 0x1cc1b8
          and im.u32(TU_VT - 4) == tu_ti,
          "S: TrackUnit (RTTI) has base IScenePatternSwitchListener at +0x98; its vtable 0x864ef4 slot 2 = 0x1cc1b8")
    impl = sorted(Rt.name(t) for t in Rt.closure(spl[0]) if t != spl[0]) if spl else []
    print("    IScenePatternSwitchListener implementors (%d): %s" % (len(impl), ", ".join(impl)))
    print("    rig: member vptrs %s; VolumeFader index %d, VolumeKnob index %d, Mute#1 +0x84 %d (real ctors)" %
          ([hex(x) for x in R.member_vptrs], R.member_fields[0], R.member_fields[1], R.member_fields[2]))
    print("    rig: parameter struct clamps vol (%d, %d) pan (%d, %d)" % (TC.VOL_RANGE + TC.PAN_RANGE))
    ok = all(struct.unpack("<ii", R.e.rd(ps + 0x1c, 8)) == rng for ps, rng in ((R.ps_fader, TC.VOL_RANGE), (R.ps_pan, TC.PAN_RANGE), (R.ps_knob, TC.VOL_RANGE)))
    check(ok, "rig: real parameter-struct clamp fields +0x1c/+0x20 = model VOL_RANGE %s / PAN_RANGE %s" % (TC.VOL_RANGE, TC.PAN_RANGE))
    return {"mismatches": bad, "order": ob}


# ------------------------------------------------------------------------------------------------ cases
SIGS = CSX.SIGS
T0 = dict(fader=90, pan=-20, send=60, mute=0)
HELDOUT_SEED, N_HELDOUT = 20261220, 30           # pre-registered before the first held-out run (A-H019 HANDOFF ## Worker)


def grid():
    C = []
    for sig in ("imp", "sin", "noise"):
        for o in (0, 21, 40):
            for pan in (-64, 0, 37, 64):
                for fader in (0, 64, 100, 127):
                    for send in (0, 100):
                        C.append(("C2_%s_o%d_p%d_f%d_s%d" % (sig, o, pan, fader, send),
                                  {0: CSX.env("hold", 100), 1: CSX.env("hold", 90)}, {0: SIGS[sig], 1: SIGS["noise2"]},
                                  {0: dict(T0), 1: dict(fader=fader, pan=pan, send=send, mute=0)},
                                  {0: [(0, 15)], 3: [("scene", o)], 4: [(9, 15)]}, 7))
    # clamp law of 0x1c8634 (TrackData values outside the struct range; not producible from the panel)
    C.append(("C2_clamp_hi", {0: CSX.env("hold", 100), 1: CSX.env("hold", 90)}, {0: SIGS["sin"], 1: SIGS["noise2"]},
              {0: dict(T0), 1: dict(fader=140, pan=90, send=200, mute=0)}, {0: [(0, 15)], 3: [("scene", 21)], 4: [(9, 15)]}, 7))
    C.append(("C2_clamp_lo", {0: CSX.env("hold", 100), 1: CSX.env("hold", 90)}, {0: SIGS["sin"], 1: SIGS["noise2"]},
              {0: dict(T0), 1: dict(fader=-5, pan=-90, send=-1, mute=0)}, {0: [(0, 15)], 3: [("scene", 21)], 4: [(9, 15)]}, 7))
    return C


def mute_cases():
    S = {0: SIGS["sin"], 1: SIGS["noise2"]}
    E = {0: CSX.env("hold", 100), 1: CSX.env("hold", 90)}
    T1 = dict(fader=64, pan=37, send=100, mute=0)
    return [
        ("C3_mute_hold", E, S, {0: dict(T0), 1: dict(T1)}, {0: [(0, 15)], 2: [("mute", 0, 1)], 6: [("mute", 0, 0)]}, 10),
        ("C3_mute_nomute", E, S, {0: dict(T0), 1: dict(T1)}, {0: [(0, 15)]}, 10),
        ("C3_mute_short", E, S, {0: dict(T0), 1: dict(T1)}, {0: [(0, 15)], 2: [("mute", 0, 1)], 3: [("mute", 0, 0)]}, 7),
        ("C3_mute_across_scene_unmuted_new", E, S, {0: dict(T0), 1: dict(T1)},
         {0: [(0, 15)], 2: [("mute", 0, 1)], 3: [("scene", 21)], 4: [(9, 15)]}, 8),
        ("C3_mute_across_scene_muted_new", E, S, {0: dict(T0), 1: dict(T1, mute=1)},
         {0: [(0, 15)], 2: [("mute", 0, 1)], 3: [("scene", 40)], 4: [(9, 15)], 6: [("mute", 1, 0)]}, 9),
        ("C3_scene_to_muted_scene", E, S, {0: dict(T0), 1: dict(T1, mute=1)}, {0: [(0, 15)], 3: [("scene", 40)], 4: [(9, 15)]}, 7),
        ("C3_scene_back_unmutes", E, S, {0: dict(T0), 1: dict(T1, mute=1)},
         {0: [(0, 15)], 3: [("scene", 40)], 5: [("scene", 10, 0)], 6: [(9, 15)]}, 9),
    ]


def heldout(seed=HELDOUT_SEED, n=N_HELDOUT):
    r = random.Random(seed); C = []
    for i in range(n):
        e0 = CSX.env(r.choice(["hold", "attack", "release"]), r.randrange(1, 128), attack=r.choice([0.0, 0.3]))
        e1 = CSX.env(r.choice(["hold", "attack"]), r.randrange(1, 128), start=r.choice([0, 777]))
        sg = {0: r.choice([("imp", r.randrange(3, 30), 0.8), ("sin", r.uniform(50, 5000), 0.7), ("noise", r.randrange(99), 0.6)]),
              1: r.choice([("dc", 0.3), ("noise", r.randrange(99), 0.5), ("sin", r.uniform(50, 5000), 0.5)])}
        tr = {k: dict(fader=r.randrange(128), pan=r.randrange(-64, 65), send=r.randrange(128), mute=int(r.random() < 0.15)) for k in (0, 1)}
        sched = {}
        add = lambda b, ev: sched.setdefault(b, []).append(ev)
        add(0, (r.randrange(64), 15))
        bs = r.randrange(1, 4); add(bs, ("scene", r.choice([r.randrange(64), r.randrange(64), 0, 63, 70, 130, -3])))
        if r.random() < 0.3: add(bs + 1, ("scene", r.randrange(64), 0))
        if r.random() < 0.4: add(r.randrange(1, 6), ("mute", r.randrange(2), r.randrange(2)))
        add(bs + r.randrange(1, 3), (r.randrange(64), r.choice([15, 15, 0])))
        C.append(("H%02d" % i, {0: e0, 1: e1}, sg, tr, sched, bs + 6))
    return C


def case_digest(C):
    return hashlib.sha256(json.dumps([[c[0], c[1], {str(k): list(v) for k, v in c[2].items()}, {str(k): v for k, v in c[3].items()},
                                       {str(b): [list(x) for x in v] for b, v in c[4].items()}, c[5]] for c in C],
                                     sort_keys=True).encode()).hexdigest()


def model(c, alt=None, sx_alt=None):
    name, envs, sigs, tracks, sched, nblk = c
    out, wr = TC.run({k: (envs[k], CSX.sig_of(sigs[k])) for k in envs}, tracks, sched, nblk, alt, sx_alt)
    return [b"".join(struct.pack("<%df" % N, *ch) for ch in blk) for blk in out]


def model_mute_pauses(c):
    """alternative C3(c): while Mute#1 is closed the player is paused (its blocks are not rendered); output = the track chain
    applied to the player stream with the fully-muted blocks skipped."""
    name, envs, sigs, tracks, sched, nblk = c
    raw, wr = SX.run({k: (envs[k], CSX.sig_of(sigs[k])) for k in envs}, {b: [e for e in v if e[0] != "mute"] for b, v in sched.items()},
                     nblk, None)
    fr = struct.unpack("<%df" % (len(raw) // 4), raw)
    T = TC.Track(tracks[0]["fader"], tracks[0]["pan"], tracks[0]["send"], True)
    mute = {k: v.get("mute", 0) for k, v in tracks.items()}; p = 0; out = []
    for b in range(nblk):
        for ev in sched.get(b, []):
            if ev[0] == "mute": mute[ev[1]] = ev[2]
        T.main_on = not mute[0]
        if T.mute_main.state == 2 and not T.main_on: L = R = [0.0] * N
        else:
            L = list(fr[2 * N * p:2 * N * (p + 1):2]); R = list(fr[2 * N * p + 1:2 * N * (p + 1):2]); p += 1
        out.append(b"".join(struct.pack("<%df" % N, *ch) for ch in T.process(L, R)))
    return out


def ndiff(real, mod):
    return sum(1 for b in range(len(real)) for k in range(6 * N) if real[b][4 * k:4 * k + 4] != mod[b][4 * k:4 * k + 4])


ALTS = {"no_scene_params (original A-H019 claim)": ({"no_scene_params": 1}, None), "ramp_from_swap_point": ({"ramp_at_swap": 1}, None),
        "ramp_at_block_start": ({"params_at_block_start": 1}, None), "fade_in_128_after_swap": ({"fade_in_128": 1}, None),
        "dip_100_at_swap": ({"dip_100": 1}, None), "constant_power_pan": ({"const_power": 1}, None),
        "mute_fade_127": ({"mute_len": 127}, None), "switch_one_frame_early (close 43)": (None, {"close_len": 43})}
PLANTS = {"a": ({"const_power": 1}, None), "b": ({"mute_len": 127}, None), "c": (None, {"close_len": 43})}


def pu_state(rg):
    return hashlib.sha256(rg.e.rd(rg.r.pu, 0x1f0)).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", choices=sorted(PLANTS)); ap.add_argument("--quick", action="store_true"); ap.add_argument("--out")
    A = ap.parse_args()
    app = os.environ.get("SP16_APP")
    im = SX.EV.load_tables(app) or __import__("sp16img").Image(app)
    print("app sha256 %s" % hashlib.sha256(open(app, "rb").read()).hexdigest())
    R = ChainRig()
    rep = {"static": static(im, R)}
    alt, sx_alt = PLANTS.get(A.plant, (None, None))
    if A.plant: print("PLANTED ERROR %s: %s %s" % (A.plant, alt, sx_alt))
    G = grid()
    if A.quick: G = G[::12] + G[-2:]
    H_ = heldout()
    print("held-out: seed %d, %d cases, case-list sha256 %s" % (HELDOUT_SEED, len(H_), case_digest(H_)))
    groups = [("C2 grid", G), ("C3 mute", mute_cases()), ("held-out", H_)]
    real = {}; res = {}; calls = {}
    for g, C in groups:
        print("== %s (%d cases)" % (g, len(C)))
        nok = 0; nsamp = 0
        for c in C:
            name, envs, sigs, tracks, sched, nblk = c
            R.setup(envs, {k: CSX.sig_of(v) for k, v in sigs.items()}); R.set_track(tracks); R.r.snapshot("case")
            out, pst = R.run_chain(sched, nblk, probe=pu_state)
            for k, v in R.calls.items(): calls[hex(k)] = calls.get(hex(k), 0) + v
            real[name] = (out, pst, c)
            d = ndiff(out, model(c, alt, sx_alt)); nok += d == 0; nsamp += 6 * N * nblk
            res[name] = {"diff": d, "sha": hashlib.sha256(b"".join(out)).hexdigest()[:16]}
            if d: print("    %s: %d samples differ" % (name, d))
            if name == "C3_mute_hold":
                mo = model(c, alt, sx_alt); late = ndiff(out[2:], mo[2:])
                res[name]["late"] = late
                print("    C3_mute_hold: %d samples differ in blocks 2..9 (the mute fade-out at block 2 and fade-in at block 6 only)" % late)
        check(nok == len(C), "%s: %d/%d cases bit-exact (ch0..ch5 raw float32, %d samples)" % (g, nok, len(C), nsamp))
    print("    real entry counts: %s" % calls)
    check(all(calls.get(hex(a), 0) > 0 for a in (TU_SCENE, TU_APPLY, CSX.LISTENER, TU_UPD)),
          "the real TrackUnit listener 0x1cc1c0, writer 0x1c8634, PPM listener 0x15a510 and mute update 0x1ca3c8 ran")
    # listener order: switchSync calls the newest listener first; swapping PPM / TrackUnit in the array changes nothing
    nm = "C2_sin_o40_p37_f127_s100"
    if nm in real:
        e = R.e; lst = e.u32(R.sw + 0x24); a0, a1 = e.u32(lst), e.u32(lst + 4)
        c = real[nm][2]; R.setup(c[1], {k: CSX.sig_of(v) for k, v in c[2].items()}); R.set_track(c[3])
        e.w32(lst, a1); e.w32(lst + 4, a0); R.r.snapshot("case")
        out, _ = R.run_chain(c[4], c[5])
        check(out == real[nm][0], "listener order [TrackUnit, PPM] gives the same output as [PPM, TrackUnit] (%s)" % nm)
        R.setup(c[1], {k: CSX.sig_of(v) for k, v in c[2].items()}); e.w32(lst, a0); e.w32(lst + 4, a1); R.r.snapshot("case")
    # C3(b): the voice keeps running while muted: PlayerUnit object bytes per block identical with and without the mute
    a, b = real.get("C3_mute_hold"), real.get("C3_mute_nomute")
    if a and b:
        check(a[1] == b[1], "C3(b): PlayerUnit state (0x1f0 bytes) identical every block, muted blocks 2..5 vs no mute (%d blocks)" % len(a[1]))
        tail = [k for k in range(8, 10)]
        check(all(a[0][k] == b[0][k] for k in tail), "C3(b): blocks 8..9 (after the 128-sample fade-in) identical to the unmuted run")
        check(any(a[0][k] != b[0][k] for k in range(2, 8)), "C3: the mute is audible in blocks 2..7 (control)")
        mp = ndiff(a[0], model_mute_pauses(a[2]))
        check(mp > 0, "C3(c): alternative 'mute pauses the player' fails (%d samples)" % mp)
    if not A.plant:
        print("== ALT alternative laws (each must fail >= 1 case)")
        for nm, (al, sxa) in ALTS.items():
            nf = sum(1 for name, (out, pst, c) in real.items() if ndiff(out, model(c, al, sxa)))
            res["alt:" + nm] = nf
            check(nf > 0, "alternative %-38s fails %d/%d cases" % (nm, nf, len(real)))
    rep["cases"] = res; rep["calls"] = calls
    if A.out: json.dump(rep, open(A.out, "w"), indent=1, default=str)
    print("RESULT: %s (%d failures)" % ("PASS" if not FAILS else "FAIL", len(FAILS)))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
