"""Check tools/player/volume_cc.py (A-H018: MIDI CC 7 VOLUME vs CC 26 VELOCITY) against the real 1.60 routines.

S  static: instruction assertions on the MIDI-in CC path (dispatcher 0x14689c, CC table builder 0x145990, CC 7 handler 0x145250,
   CC 26 handler 0x145014), the ITrack / ITrackMixer / PPM interface vtables, TrackUnit::setVolume 0x1c8988, PPM setVelocity
   0x1582ac, TrackUnit::processBlock fader hand-off, VolumeFader slot 13 0xe9e48, Volume::processBlock 0xe9b70, and scans:
   every code reference to table 0x83e050 (none in the player / Amplifier) and every direct caller of 0x3492f8 (Amplifier only).
E  emulation (one unicorn instance): the published PlayerRig (real PlayerUnit, PPM, Amplifier, Scratch engine) plus a TrackUnit
   stand-in object driven by the REAL TrackUnit::processBlock 0x1ca58c with real Pan / VolumeFader / VolumeKnob / Mute / smoother
   code, real ITrack / ITrackMixer vtables, the real HexaTrackAudioSystem::getTrack 0x1b90f4 and the REAL CC handlers taken from a
   CC table built by the real 0x145990. The real PlayerUnit sits at TU+0xcc and is rendered by TrackUnit::processBlock itself.
   E1 all 128 CC 7 values: stored TrackParam value, VolumeFader slot 13 gain bits, steady main-output gain bits (DC source).
   E2 all 128 CC 26 values: AmpEnvelopeData +0x40, real 0x3492f8 gain bits.
   E3 owner's unit numbers (physical-unit evidence supplied by the owner, embedded as text) vs the emulated gains, +-0.05 dB
      (VOLUME 5/3/2/1 vs 100 +-1 dB); the swapped tables must fail.
   E4 a running voice: CC 7 changes mid-voice (ramp from the next block), CC 26 mid-voice (no effect until the next trigger),
      retrigger; output compared bit for bit with tools/player/volume.py (voice) x volume_cc.Fader (fader).
Stand-ins (disclosed): TrackUnit object fields as written by its ctor and member ctors (no juce::AudioProcessor base ctor), the
per-block mute update 0x1ca3c8 skipped (main Mute on, pre Mute off), LFO / OutputSelectors / meter / renderer / MIDI formatter
are logging fakes, no insert slots; MIDI-in translator object = 0x208 zero bytes + CC table (real builder) + HTAS stand-in at
+0x15c; the CC handlers are called the way dispatcher 0x146dec..0x146e1c calls them (table[cc] pointer-to-member, r1 = track,
r2 = value); thread id check uses the stubbed pthread_self (audio-thread path). The UI/scene paths are not run.
--plant a|b|c: a = VOLUME through the Amplifier law 0x3492f8; b = table index off by one; c = entries read as f64 instead of f32.
Each must make the check exit non-zero.

Run from the repository root:
  SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib .venv/bin/python tools/player/verify/check_volume_cc.py [--plant a|b|c] [--out r.json]
"""
import argparse, json, math, os, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
SEQV = os.path.join(os.path.dirname(PLAYER), "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.dirname(SEQV), SEQV, PLAYER]
sys.dont_write_bytecode = True

import H011_voice_trigger as H                                 # noqa: E402  (installs darwin_ctr_fix)
from standins import fake_obj, THREAD                          # noqa: E402
import sp16img                                                 # noqa: E402
import volume as VO                                            # noqa: E402
import volume_cc as VC                                         # noqa: E402
from emu import f2u, u2f                                       # noqa: E402

FAILS = []
N = H.N


def check(ok, msg):
    print(("  ok    " if ok else "  FAIL  ") + msg)
    if not ok: FAILS.append(msg)


# ------------------------------------------------------------------------------------------------ addresses (1.60)
DISPATCH, CC_BUILD, CC7_H, CC26_H = 0x14689c, 0x145990, 0x145250, 0x145014
TU_VT, ITRACK_VT, ITMIX_VT, HTAS_IF_VT, PPM_IF_VT = 0x864cac, 0x864e50, 0x864eb4, 0x863f74, 0x8499b0
TU_PB, TU_UPD = 0x1ca58c, 0x1ca3c8
AB_CTOR, AB_REFER, SMOOTH_CTOR, MUTE_SM_CTOR = 0x576998, 0x576afc, 0xe8900, 0xe7fd8
PARAM_CTOR, PAN_RANGE, VOL_RANGE = 0x1c3b70, 0x34877c, 0xe9b1c
VT_PAN, VT_PAN2, VT_FADER, VT_FADER2, VT_KNOB, VT_KNOB2, VT_MUTE = 0x83d540, 0x83d570, 0x83e380, 0x83e3c0, 0x83e4a0, 0x83e4e0, 0x83d1d8
VEL_LAW, FADER_S13 = 0x3492f8, 0xe9e48

S_INS = {
    # dispatcher: CC status, cc <= 0x77, table[cc] (8-byte pointer-to-member), call (this+adj, track, value)
    0x146a20: "cmp r3, #0xb0", 0x146da4: "cmp r2, #0x77", 0x146db8: "ldr r1, [r5, #0x16c]", 0x146dc0: "ldr r2, [r1, r2, lsl #3]",
    0x146dfc: "ldr r0, [r1, #4]", 0x146e00: "mov r1, r4", 0x146e18: "ldrb r2, [sp, #0x42]", 0x146e1c: "blx r3",
    # table builder: entry 7 (+0x38) and 26 (+0xd0)
    0x1459f4: "str lr, [ip, #0x38]", 0x145aa4: "str lr, [ip, #0xd0]",
    # CC 7 handler: getTrack, track type, ITrack vt+0x30 -> ITrackMixer, range vt+0x20, scale /127, setVolume vt+0x08
    0x14526c: "ldr r3, [r3, #0x10]", 0x145278: "ldr r3, [r3, #0x40]", 0x1452a8: "ldr r3, [r3, #0x30]", 0x1452c8: "ldr r3, [r3, #0x20]",
    0x1452d4: "movw r1, #0x409", 0x1452d8: "movt r1, #0x8102", 0x1452f0: "mul r7, lr, r7", 0x1452f4: "ldr r3, [r3, #8]",
    # CC 26 handler: ITrack vt+0x10 -> PPM interface, range vt+0x40, setVelocity vt+0x14
    0x145064: "ldr r3, [r3, #0x10]", 0x14507c: "ldr r3, [r3, #0x40]", 0x1450a0: "mul r6, ip, r6", 0x1450a4: "ldr r3, [r3, #0x14]",
    # receivers
    0x1b90f4: "ldr r3, [r0, #0x628]", 0x1b910c: "addne r0, r0, #0x80",
    0x1ce8bc: "ldr r0, [r0, #0xdc]", 0x1ce87c: "ldr r0, [r0, #0xd8]", 0x1ce8ec: "ldr r0, [r0, #0x614]",
    0x1c79f0: "ldr r3, [r1, #0x120]", 0x1c8b00: "ldr r3, [r4, #0x120]", 0x1c8b20: "str r2, [r3, #4]", 0x1c8b28: "str sb, [r3, #0x10]",
    0x1582d8: "str r5, [r3, #0x40]", 0x156acc: "ldr r1, [r1, #0x28]",
    # TrackUnit::processBlock: TrackParam -> VolumeFader set (vt+0xc), fader process (IAudioProcessor vt+0x14)
    0x1ca748: "ldr r6, [r5, #0x120]", 0x1ca768: "ldreq r1, [r6, #4]", 0x1ca798: "ldr r2, [r6, #0x10]", 0x1ca7a0: "blx r3",
    0x1cab70: "ldr r0, [r5, #0x134]", 0x1cab8c: "ldr r3, [r3, #0x14]",
    # VolumeFader slot 13, Volume::processBlock -> setTarget -> applyStereo (per-sample multiply in the ramp)
    0xe9e48: "movw r3, #0xe050", 0xe9e4c: "movt r3, #0x83", 0xe9e50: "add r3, r3, r1, lsl #2", 0xe9e54: "ldr r0, [r3]",
    0xe9b94: "ldr r3, [ip, #0x34]", 0xe9bb8: "bl #0xe895c", 0xe9bd0: "bl #0xe89f0", 0xe8a70: "vmul.f32 s14, s14, s16",
    0xe8a88: "vadd.f32 s16, s16, s15", 0xe89b4: "vmul.f32 s15, s13, s14",
    # Amplifier trigger: the only use of the velocity law
    0xc97f4: "ldr r0, [r0, #0x80]", 0xc97f8: "bl #0x3492f8",
}
VT_SLOTS = {ITRACK_VT + 0x10: 0x1ce874, ITRACK_VT + 0x30: 0x1ce8b4, ITRACK_VT + 0x40: 0x1ce8e4, ITMIX_VT + 0x08: 0x1c8980,
            ITMIX_VT + 0x20: 0x1c79d0, PPM_IF_VT + 0x14: 0x1582a4, PPM_IF_VT + 0x40: 0x156abc, HTAS_IF_VT + 0x10: 0x1b90ec,
            TU_VT + 0x108: 0x1c8988, VT_FADER + 0x34: FADER_S13, VT_FADER2 + 0x14: 0xe9b68}


def static(im):
    print("== S static (%d instruction assertions, %d vtable slots)" % (len(S_INS), len(VT_SLOTS)))
    bad = []
    for a, t in S_INS.items():
        i = im.disasm(a, a + 4)
        got = ("%s %s" % (i[0].mnemonic, i[0].op_str)) if i else "?"
        if got != t: bad.append("0x%x: %r != %r" % (a, got, t))
    check(not bad, "instruction assertions %s" % (bad[:4] if bad else "all match"))
    vb = ["0x%x" % a for a, v in VT_SLOTS.items() if im.u32(a) != v]
    check(not vb, "interface vtable slots (ITrack 4/12/16, ITrackMixer 2/8, PPM if 5/16, HTAS if 4, TU 66, fader 13/IAP 5) %s" % (vb or "match"))
    lit = {7: im.u32(0x145c48), 26: im.u32(0x145c74)}             # pools of ldr lr,[pc,#] before 0x1459f4 / 0x145aa4
    check(lit == {7: CC7_H, 26: CC26_H}, "builder literals: CC 7 -> 0x%x, CC 26 -> 0x%x" % (lit[7], lit[26]))
    rng = (struct.unpack("<ii", im.data[im.off(0xe9b28):im.off(0xe9b28) + 8]), struct.unpack("<ii", im.data[im.off(0x348888):im.off(0x348888) + 8]))
    check(rng == ((0, 128), (0, 128)), "receiver ranges: volume %s, velocity (0x348878) %s" % rng)
    # scans (C1c): code references to the table, direct callers of the velocity law; known positives must be found
    cs = sp16img.const_sites(im, [VC.TABLE_VA])[VC.TABLE_VA]
    fns = sorted({im.func_of(b)[0] for _, b in cs})
    check(FADER_S13 in fns and not [f for f in fns if 0x155000 <= f < 0x16c000 or 0xc8000 <= f < 0xca000],
          "table 0x83e050 movw/literal sites in %d functions %s (positive control 0xe9e48 found; none in PPM/PlayerUnit "
          "0x155000-0x16c000 or Amplifier 0xc8000-0xca000)" % (len(fns), [hex(f) for f in fns]))
    callers = sorted({im.func_of(s)[0] for s, t, k in im.direct_calls() if t == VEL_LAW})
    check(callers and all(0xc8000 <= c < 0xca000 for c in callers),
          "direct callers of 0x3492f8: %s (Amplifier only; positive control 0xc97dc)" % [hex(c) for c in callers])
    tabw = sorted(hex(s) for s, t, k in im.direct_calls() if t in (CC7_H, CC26_H))
    check(not tabw and sp16img.const_sites(im, [CC7_H, CC26_H]) == {CC7_H: [("lit", 0x145c48)], CC26_H: [("lit", 0x145c74)]},
          "CC 7 / CC 26 handlers referenced only by the builder's literal pool (no direct calls %s)" % tabw)


# ------------------------------------------------------------------------------------------------ rig
class Rig:
    def __init__(self):
        H.LEN = 2_000_000                                      # stand-in reader length (disclosed, as in check_volume)
        self.p = p = H.PlayerRig(); e = self.e = p.e
        e.w32(p.pu + 0xf8, fake_obj(e, "VCDispChk", {2: lambda em: em.setr(0, THREAD)}))
        self.events = []
        T = self.T = e.malloc(0x628); e.wr(T, b"\0" * 0x628)
        e.w32(T, TU_VT); e.w32(T + 0x80, ITRACK_VT); e.w32(T + 0x90, ITMIX_VT); e.w32(T + 0xdc, T + 0x90)
        e.w32(T + 0xd8, p.ppm + 0x10); e.w32(T + 0x614, 0)
        e.w32(T + 0xb4, fake_obj(e, "VCtuThread", {2: lambda em: em.setr(0, THREAD)}))
        for off in (0x144, 0x1dc, 0x274, 0x30c, 0x3a4, 0x43c, 0x4d4, 0x56c): e.call(AB_CTOR, T + off)
        self.ext = [self.abuf(2), self.abuf(2)]; e.w32(T + 0x604, self.ext[0][0]); e.w32(T + 0x608, self.ext[1][0])
        self.graph, self.gch = self.abuf(6)
        self.midi = e.malloc(0x10); e.wr(self.midi, b"\0" * 0x10)
        tmp = e.malloc(8)

        def smoother(n):
            s = e.malloc(0x24); e.call(SMOOTH_CTOR, s, n, f2u(1.0)); return s

        def pstruct(rf):
            ps = e.malloc(0x24); e.call(rf, tmp); e.call(PARAM_CTOR, ps, tmp); return ps
        P = e.malloc(0x98); e.wr(P, b"\0" * 0x98); e.w32(P, VT_PAN); e.w32(P + 8, VT_PAN2)
        e.w32(P + 0x88, smoother(100)); e.w32(P + 0x8c, smoother(100))
        V = self.fader = e.malloc(0x98); e.wr(V, b"\0" * 0x98); e.w32(V, VT_FADER); e.w32(V + 8, VT_FADER2)
        e.w32(V + 0x88, smoother(100)); e.w32(V + 0x8c, 100)
        K = e.malloc(0x98); e.wr(K, b"\0" * 0x98); e.w32(K, VT_KNOB); e.w32(K + 8, VT_KNOB2); e.w32(K + 0x88, smoother(100))
        self.mutes = []
        for _ in range(2):
            m = e.malloc(0x88); e.wr(m, b"\0" * 0x88); e.w32(m, VT_MUTE)
            s = e.malloc(0x20); e.call(MUTE_SM_CTOR, s, 0x80, 1); e.w32(m + 0x80, s); e.w32(m + 0x84, 0); self.mutes.append(m)
        e.w32(T + 0x128, P); e.w32(T + 0x134, V); e.w32(T + 0x138, K); e.w32(T + 0x12c, self.mutes[0]); e.w32(T + 0x130, self.mutes[1])
        self.ps_pan, self.ps_fader, self.ps_knob = pstruct(PAN_RANGE), pstruct(VOL_RANGE), pstruct(VOL_RANGE)
        e.w32(T + 0x11c, self.ps_pan); e.w32(T + 0x120, self.ps_fader); e.w32(T + 0x124, self.ps_knob)
        e.w32(self.ps_fader + 4, 100)                         # TrackData "volume" default 100 (ctor state)
        ev = lambda tag: (lambda em: self.events.append(tag))
        self.dc = fake_obj(e, "VCdc", {5: self._dc})
        e.w32(T + 0xd4, fake_obj(e, "VClfo", {5: ev("lfo")}))
        for off in (0x10c, 0x110, 0x114, 0x118): e.w32(T + off, fake_obj(e, "VCsel%x" % off, {5: ev("sel")}))
        wrap = e.malloc(0x10); e.wr(wrap, b"\0" * 0x10); e.w32(wrap + 8, fake_obj(e, "VCmeter", {5: ev("meter")})); e.w32(T + 0x13c, wrap)
        for off in (0x108, 0xe4):
            hold = e.malloc(0x40); e.wr(hold, b"\0" * 0x40)
            e.w32(hold + 8, e.u32(fake_obj(e, "VCh%x" % off, {5: ev("h%x" % off)}))); e.w32(T + off, hold)
        for off in (0xe8, 0xf4): a_ = e.malloc(4); e.w32(a_, 0); e.w32(T + off, a_)
        for off in (0xb8, 0xf0, 0xfc): e.w32(T + off, 0)

        def upd(em):
            if em.r(0) != T: return
            em.w32(self.mutes[0] + 0x84, 1); em.w32(self.mutes[1] + 0x84, 0)
            em.uc.reg_write(H.UA.UC_ARM_REG_PC, em.uc.reg_read(H.UA.UC_ARM_REG_LR))
        e.add_watch(TU_UPD, upd)
        # HexaTrackAudioSystem stand-in (only the +0x200 interface, +0x620 track array, +0x628 count are used)
        S = e.malloc(0x700); e.wr(S, b"\0" * 0x700); arr = e.malloc(4); e.w32(arr, T)
        e.w32(S + 0x200, HTAS_IF_VT); e.w32(S + 0x620, arr); e.w32(S + 0x628, 1)
        # MIDI-in translator stand-in: +0x15c = IAudioSystem, +0x16c = CC table built by the real 0x145990
        X = self.X = e.malloc(0x208); e.wr(X, b"\0" * 0x208); e.w32(X + 0x15c, S + 0x200)
        tab = e.malloc(0x3c0); e.wr(tab, b"\0" * 0x3c0); e.w32(X + 0x16c, tab)
        e.call(CC_BUILD, X)
        self.table = {cc: (e.u32(tab + 8 * cc), e.u32(tab + 8 * cc + 4)) for cc in range(0x78)}

    def abuf(self, nch):
        e = self.e; o = e.malloc(0x98); e.call(AB_CTOR, o)
        ptrs = [e.malloc(4 * N) for _ in range(nch)]; arr = e.malloc(4 * nch)
        for i, q in enumerate(ptrs): e.w32(arr + 4 * i, q)
        e.call(AB_REFER, o, arr, nch, N)
        return o, ptrs

    def _dc(self, em):
        buf = em.r(1); n = em.u32(buf); arr = em.u32(buf + 0xc)
        for i in range(min(n, 2)): em.set_floats(em.u32(arr + 4 * i), [1.0] * N)

    def cc(self, num, value, track=0):
        """What dispatcher 0x146dec..0x146e1c does for a matching channel: table[cc] = (fn, adj), call fn(X + adj>>1, track, value)."""
        fn, adj = self.table[num]
        assert fn and not (adj & 1)
        self.e.call(fn, self.X + (adj >> 1), track, value)

    def source(self, which):
        self.e.w32(self.T + 0xcc, self.dc if which == "dc" else self.p.pu)

    def block(self):
        self.events = []
        self.e.call(TU_PB, self.T, self.graph, self.midi)
        return self.e.floats(self.gch[0], N), self.e.floats(self.gch[1], N)


# ------------------------------------------------------------------------------------------------ owner numbers (text)
OWNER_VOL_50 = {127: 18.02, 100: 12.04, 75: 7.04, 25: -12.04, 10: -27.97}      # dB vs CC 7 = 50, +-0.05
OWNER_VOL_100 = {5: -45.0, 3: -48.0, 2: -50.0, 1: -54.0}                        # dB vs CC 7 = 100, +-1 (given to ~1 dB)
OWNER_VEL_127 = {100: -2.33, 75: -5.25, 50: -9.67, 25: -19.13, 10: -35.85}     # dB vs CC 26 = 127, +-0.05


def compare_owner(vol, vel, tag):
    bad = []
    for v, d in OWNER_VOL_50.items():
        if not abs(VC.db(vol[v], vol[50]) - d) <= 0.05: bad.append("VOL %d: %.3f vs %.2f" % (v, VC.db(vol[v], vol[50]), d))
    for v, d in OWNER_VOL_100.items():
        if not abs(VC.db(vol[v], vol[100]) - d) <= 1.0: bad.append("VOL %d: %.3f vs %.2f" % (v, VC.db(vol[v], vol[100]), d))
    if not (vol[0] == 0.0 or VC.db(vol[0], vol[100]) < -100): bad.append("VOL 0 not silent")
    for v, d in OWNER_VEL_127.items():
        if not abs(VC.db(vel[v], vel[127]) - d) <= 0.05: bad.append("VEL %d: %.3f vs %.2f" % (v, VC.db(vel[v], vel[127]), d))
    return bad


# ------------------------------------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", choices=["a", "b", "c"]); ap.add_argument("--out")
    a = ap.parse_args()
    im = sp16img.Image(os.environ.get("SP16_APP") or sp16img.TARGET)        # asserts the 1.60 SHA-256
    VO.load_tables()
    rb = lambda va, n: im.data[im.off(va):im.off(va) + n]
    table = VC.table_from_app(rb)
    vel_model = [VO.volume(v) for v in range(128)]
    VC.Fader.plant_vel = staticmethod(lambda i: vel_model[i])
    VC.Fader.plant_f64 = staticmethod(lambda i: VC.f32_sat(struct.unpack("<d", rb(VC.TABLE_VA + 8 * i, 8))[0]))
    static(im)
    tf = VC.table_formula()
    nd = [i for i in range(128) if VC.u32(tf[i]) != VC.u32(table[i])]
    check(not nd, "model closed form vs table 0x83e050 read from your app: %d of 128 entries differ %s" % (len(nd), nd[:8]))
    J = {"plant": a.plant, "table_bits": ["%08x" % VC.u32(x) for x in table]}
    mf = VC.Fader(table, plant=a.plant)
    print("== E emulation%s" % ((" with PLANTED error " + a.plant) if a.plant else ""))
    t0 = time.time(); r = Rig(); e = r.e
    check(r.table[7][0] == CC7_H and r.table[26][0] == CC26_H and sum(1 for v in r.table.values() if v[0]) == 36,
          "E0: real builder 0x145990: CC 7 -> 0x%x, CC 26 -> 0x%x, %d non-null entries" % (
              r.table[7][0], r.table[26][0], sum(1 for v in r.table.values() if v[0])))
    J["cc_table"] = {cc: "0x%x" % fn for cc, (fn, adj) in r.table.items() if fn}
    # warm-up: DC source, fader 100, main Mute fade-in
    r.source("dc")
    for _ in range(4): r.block()
    # E1 VOLUME: all 128 values through the real CC 7 handler, fader slot 13 and the whole TrackUnit
    stored, s13, steady = [], [], []
    for v in range(128):
        r.cc(7, v)
        stored.append(struct.unpack("<i", e.rd(r.ps_fader + 4, 4))[0])
        e.call(e.u32(e.u32(r.fader) + 0x34), r.fader, stored[-1]); s13.append(e.r(0))
        for _ in range(3): L, R = r.block()
        steady.append((f2u(L[-1]), f2u(R[-1]), f2u(L[40]), all(f2u(x) == f2u(L[-1]) for x in L + R)))
    off = struct.unpack("<i", e.rd(r.ps_fader + 0x10, 4))[0]
    check(stored == list(range(128)) and off == 0, "E1: CC 7 v -> TrackParam TU+0x120 +4 == v for v = 0..127 (offset +0x10 = %d)" % off)
    mg = [VC.u32(mf.gain(i)) for i in range(128)]
    check(s13 == [VC.u32(x) for x in table], "E1: real VolumeFader slot 13 0xe9e48 gain bits == table 0x83e050 entry, 128/128")
    bad = [v for v in range(128) if not (steady[v][0] == steady[v][1] == s13[v] and steady[v][3])]
    check(not bad, "E1: steady main output (DC 1.0, 3rd block after the CC) L = R = table[v] bit-exact, whole block, 128/128 %s" % bad[:6])
    bad = [v for v in range(128) if mg[v] != s13[v]]
    check(not bad, "E1: model fader gain == emulated gain, 128/128 (first diffs %s)" % bad[:6])
    J["vol_gain_bits"] = ["%08x" % x for x in s13]
    # E2 VELOCITY: all 128 values through the real CC 26 handler, real 0x3492f8
    amp40, velg = [], []
    for v in range(128):
        r.cc(26, v); amp40.append(struct.unpack("<i", e.rd(r.p.amp + 0x40, 4))[0])
        e.call(VEL_LAW, v); velg.append(e.r(0))
    check(amp40 == list(range(128)), "E2: CC 26 v -> AmpEnvelopeData +0x40 == v for v = 0..127 (PPM+0x10 slot 5 0x1582ac)")
    check(velg == [VC.u32(x) for x in vel_model], "E2: real 0x3492f8 gain bits == volume.py/voice_trigger law, 128/128")
    J["vel_gain_bits"] = ["%08x" % x for x in velg]
    # cross-effects (C1c alternative): CC 7 must not touch +0x40 / PU+0x19c, CC 26 must not touch the TrackParam
    pre = (e.rd(r.p.amp + 0x40, 4), e.rd(r.p.pu + 0x19c, 4), e.rd(r.ps_fader, 0x24))
    r.cc(7, 33); mid = (e.rd(r.p.amp + 0x40, 4), e.rd(r.p.pu + 0x19c, 4))
    r.cc(26, 44); post = e.rd(r.ps_fader, 0x24)
    check(mid == pre[:2] and struct.unpack("<i", post[4:8])[0] == 33 and post[8:] == e.rd(r.ps_fader, 0x24)[8:],
          "E2: CC 7 leaves AmpEnvelopeData +0x40 and PU+0x19c unchanged; CC 26 leaves the TrackParam unchanged")
    # E3 owner's unit numbers
    vol = [u2f(x) for x in s13]; vel = [u2f(x) for x in velg]
    for v in sorted(OWNER_VOL_50): print("    VOLUME %3d vs 50: %+8.3f dB (owner %+.2f)" % (v, VC.db(vol[v], vol[50]), OWNER_VOL_50[v]))
    for v in sorted(OWNER_VOL_100): print("    VOLUME %3d vs 100: %+8.3f dB (owner %+.2f, +-1)" % (v, VC.db(vol[v], vol[100]), OWNER_VOL_100[v]))
    for v in sorted(OWNER_VEL_127): print("    VELOCITY %3d vs 127: %+8.3f dB (owner %+.2f)" % (v, VC.db(vel[v], vel[127]), OWNER_VEL_127[v]))
    b0 = compare_owner(vol, vel, "emulated")
    check(not b0, "E3: emulated VOLUME (table) and VELOCITY (0x3492f8) vs owner unit numbers: %s" % (b0 or "all within tolerance"))
    bm = compare_owner([mf.gain(i) for i in range(128)], vel_model, "model")
    check(not bm, "E3: model laws vs owner unit numbers: %s" % (bm or "all within tolerance"))
    bs = compare_owner(vel, vol, "swapped")
    check(len(bs) >= 8, "E3 deliberately failing case: tables swapped (0x3492f8 for VOLUME, 0x83e050 for VELOCITY) fail on %d of 15 "
          "numbers, e.g. %s" % (len(bs), bs[:2]))
    J["owner"] = {"emulated_fail": b0, "swapped_fail": bs}
    # E4 running voice: real PlayerUnit at TU+0xcc; events between blocks; model = volume.py voice x Fader
    r.cc(7, 100)
    for _ in range(3): r.block()                                 # fader settled at 100 with the DC source
    p = r.p
    sched = {0: [("cc26", 90), ("trig", 0, 15)], 2: [("cc7", 50)], 4: [("cc26", 30)], 5: [("cc7", 127)], 6: [("cc7", 10)],
             8: [("trig", 5, 15)], 10: [("cc7", 0)], 12: [("cc7", 75)]}
    nblk = 14
    env = {"attack": 0, "hold": 127, "release": 0, "volume": 100}
    p.set_env({"attack": 0.0, "release": 0.0, "volume": 100, "bRetriggerMode": 1, "start": 0})
    e.wr(p.amp + 0x30, struct.pack("<d", 1.0)); e.wr(p.amp + 0x45, b"\x01")
    e.call(0x1643ac, p.pu, 0); e.call(0x16450c, p.pu, 0)
    r.source("pu")
    def model_e4(plant=None, alt=None):
        alt = alt or {}
        vm = VO.Player(VO.model_env(env), 0, alt={"per_block": True} if alt.get("vel_live") else None)
        fm = VC.Fader(table, index=100, plant=plant)
        fm.sm = VC.GainSmoother(alt.get("ramp", VC.RAMP_LEN), table[100])
        bits_, voice_ = [], []
        for b in range(nblk):
            for ev in sched.get(b, []):
                if ev[0] == "cc7": fm.cc7(ev[1])
                elif ev[0] == "cc26":
                    vm.event(["amp40", ev[1]])
                    if alt.get("vel_live"): vm.event(["pu19c", ev[1]])
                elif ev[0] == "trig": vm.event(["trig", ev[1], ev[2]])
            fr = vm.render(); vl = [x for x, _ in fr]; vr = [y for _, y in fr]
            oL, oR = fm.process(vl, vr, 0)
            bits_ += [VC.u32(x) for x in oL + oR]; voice_ += vl
        return bits_, voice_

    emu_bits, emuL = [], []
    for b in range(nblk):
        for ev in sched.get(b, []):
            if ev[0] == "cc7": r.cc(7, ev[1])
            elif ev[0] == "cc26": r.cc(26, ev[1])
            elif ev[0] == "trig": p.dispatch(ev[1], ev[2])
        L, R = r.block()
        emu_bits += [f2u(x) for x in L + R]; emuL += L
    mod_bits, voiceL = model_e4(a.plant)
    # fader gain seen on the running voice around the CC 7 at block 2 (emulated output / unfaded voice model)
    tr = [(k, emuL[k] / voiceL[k]) for k in (127, 128, 129, 178, 227, 228, 229) if voiceL[k]]
    print("    gain on the voice, CC 7 100 -> 50 before block 2 (sample 128): " + ", ".join("s%d %.6f" % kv for kv in tr))
    d = next((k for k in range(len(emu_bits)) if emu_bits[k] != mod_bits[k]), None)
    nz = sum(1 for x in emu_bits if x & 0x7fffffff)
    check(d is None and nz > 0, "E4: running voice, %d blocks, CC 7 at blocks 2/5/6/10/12, CC 26 at 0/4, retrigger at 8: emulator == "
          "model bit for bit (%d samples, %d non-zero)%s" % (nblk, len(emu_bits), nz, "" if d is None else " first diff at word %d" % d))
    if not a.plant:
        alts = {"fader applied as a step at the block start (no ramp)": {"ramp": 1},
                "fader ramp of one block (64 samples)": {"ramp": 64},
                "VELOCITY (CC 26) applied live, every block": {"vel_live": True}}
        for nm, al in alts.items():
            mb, _ = model_e4(None, al)
            dd = next((k for k in range(len(emu_bits)) if emu_bits[k] != mb[k]), None)
            check(dd is not None, "E4 ALT %-55s fails (first diff at word %s)" % (nm, dd))
    J["e4_first_diff"] = d
    J["e4_sha256"] = __import__("hashlib").sha256(struct.pack("<%dI" % len(emu_bits), *emu_bits)).hexdigest()
    print("  (%.0f s)" % (time.time() - t0))
    if a.out: json.dump(dict(J, fails=FAILS), open(a.out, "w"), indent=1)
    print("RESULT: %s (%d failures)" % ("PASS" if not FAILS else "FAIL", len(FAILS)))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
